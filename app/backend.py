"""
app/backend.py – REST API Backend untuk Sistem Monitoring APD
Proyek Capstone: Deteksi APD Otomatis
Kelompok 04 – Universitas Brawijaya 2026

Optimized: Multi-SQL Dialect Compatibility & Seamless .env Sync
"""

import os
import json
import uuid
import datetime
import shutil
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Query, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# Library Tambahan untuk PostgreSQL & Environment
from dotenv import load_dotenv
from sqlalchemy import create_engine, Column, String, Float, desc
from sqlalchemy.orm import sessionmaker, declarative_base, Session

# Load variabel lingkungan dari file .env
load_dotenv()

# ──────────────────────────────────────────────────────────────
# CONFIG & STORAGE TOGGLE DETECTOR
# ──────────────────────────────────────────────────────────────
CAPTURE_DIR  = Path(os.getenv("CAPTURE_DIR", "captures"))
LOG_PATH     = CAPTURE_DIR / "violation_log.json"
CAPTURE_DIR.mkdir(parents=True, exist_ok=True)

VIOLATION_CLASSES = {"no helmet", "no vest", "no boots"}
API_KEY = os.getenv("API_KEY", "K3_SecretKey_2026")

# Saklar Otomatis Storage: Membaca dari .env
USE_POSTGRES = os.getenv("USE_POSTGRES", "False").lower() == "true"

# Konfigurasi Database PostgreSQL jika USE_POSTGRES=True
if USE_POSTGRES:
    DB_USER     = os.getenv("DB_USER", "postgres")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "postgres")  # Sinkron dengan .env lokalku
    DB_HOST     = os.getenv("DB_HOST", "db")
    DB_PORT     = os.getenv("DB_PORT", "5432")
    DB_NAME     = os.getenv("DB_NAME", "apd_monitor")
    
    DATABASE_URL = f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    
    engine = create_engine(DATABASE_URL)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base = declarative_base()
    
    # Skema Tabel Database yang Dioptimalkan untuk Kompatibilitas Lintas Mesin SQL
    class ViolationTable(Base):
        __tablename__ = "violations"
        id         = Column(String, primary_key=True, index=True)
        timestamp  = Column(String, nullable=False)  
        violations = Column(String, nullable=False) # Menggunakan String (JSON text) agar aman di SQLite/Postgres
        image_path = Column(String, nullable=True)
        confidence = Column(Float, nullable=True)
        area       = Column(String, default="Area Tidak Diketahui")
        camera     = Column(String, default="Kamera 1")

    # Otomatis buat tabel jika belum ada saat FastAPI dinyalakan
    Base.metadata.create_all(bind=engine)

    def get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()
else:
    def get_db():
        yield None


async def verify_api_key(x_api_key: str = Header(None)):
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="API Key tidak valid atau tidak ditemukan")
    return x_api_key


# ──────────────────────────────────────────────────────────────
# APP INITIALIZATION
# ──────────────────────────────────────────────────────────────
app = FastAPI(
    title       = "K3In APD Monitor Rest-API",
    description = f"REST API Core Engine (Active Storage Backend: {'PostgreSQL Engine' if USE_POSTGRES else 'JSON File Model'})",
    version     = "1.0.0",
    docs_url    = "/docs",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins  = ["*"],
    allow_methods  = ["*"],
    allow_headers  = ["*"],
)

app.mount("/captures", StaticFiles(directory=str(CAPTURE_DIR)), name="captures")


# ──────────────────────────────────────────────────────────────
# MODELS & HELPERS (Data Marshalling)
# ──────────────────────────────────────────────────────────────
class ViolationRecord(BaseModel):
    id          : str
    timestamp   : str
    violations  : List[str]
    image_path  : Optional[str] = None
    image_url   : Optional[str] = None
    confidence  : Optional[float] = None
    area        : Optional[str] = "Area Tidak Diketahui"
    camera      : Optional[str] = "Kamera 1"

class StatsSummary(BaseModel):
    total_violations    : int
    today_violations    : int
    no_helmet_count     : int
    no_vest_count       : int
    no_boots_count      : int
    compliance_rate     : float
    last_violation_time : Optional[str]

def load_log() -> List[dict]:
    if not LOG_PATH.exists(): return []
    try: return json.loads(LOG_PATH.read_text(encoding="utf-8"))
    except: return []

def save_log(data: List[dict]):
    LOG_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

def record_to_model(r: dict, base_url: str = "") -> ViolationRecord:
    img_path = r.get("image_path", "")
    img_url  = f"{base_url}/captures/{Path(img_path).name}" if img_path and Path(img_path).exists() else None
    
    # Amankan konversi data violations dari string SQL kembali menjadi List Pydantic
    v_raw = r.get("violations", [])
    if isinstance(v_raw, str):
        try: v_list = json.loads(v_raw)
        except: v_list = [v_raw]
    else:
        v_list = v_raw

    return ViolationRecord(
        id=r.get("id", str(uuid.uuid4())), timestamp=r.get("timestamp", ""),
        violations=v_list, image_path=img_path, image_url=img_url,
        confidence=r.get("confidence"), area=r.get("area", "Area Tidak Diketahui"),
        camera=r.get("camera", "Kamera 1"),
    )


# ──────────────────────────────────────────────────────────────
# ENDPOINTS PIPELINE
# ──────────────────────────────────────────────────────────────

@app.get("/", tags=["Info"])
def root():
    return {
        "service" : "K3In REST-API Core Engine",
        "storage_mode": "PostgreSQL" if USE_POSTGRES else "JSON File Fallback",
        "status"  : "online",
    }

# 1. POST VIOLATION (Dipanggil oleh Skrip Deteksi YOLOv8 Zidan)
@app.post("/api/v1/violations", tags=["Violations"], status_code=201, dependencies=[Depends(verify_api_key)])
async def create_violation(
    violations : str        = Form(..., description="JSON array, contoh: '[\"no helmet\"]'"),
    confidence : float      = Form(None),
    area       : str        = Form("Area Tidak Diketahui"),
    camera     : str        = Form("Kamera 1"),
    image      : UploadFile = File(None),
    db         : Session    = Depends(get_db)
):
    try:
        viol_list = json.loads(violations)
        if not isinstance(viol_list, list): raise ValueError
    except:
        raise HTTPException(status_code=422, detail="Format violations harus berupa JSON array string.")

    invalid = [v for v in viol_list if v not in VIOLATION_CLASSES]
    if invalid: raise HTTPException(status_code=422, detail=f"Kelas tidak valid: {invalid}")

    # Simpan File Gambar ke Disk Lokal secara Aman
    image_path = None
    if image and image.filename:
        ts_str     = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
        fname      = f"violation_{ts_str}{Path(image.filename).suffix or '.jpg'}"
        image_path = str(CAPTURE_DIR / fname)
        with open(image_path, "wb") as f:
            shutil.copyfileobj(image.file, f)

    # Konstruksi struktur record data tunggal
    record = {
        "id"         : str(uuid.uuid4()),
        "timestamp"  : datetime.datetime.now().isoformat(),
        "violations" : json.dumps(viol_list) if USE_POSTGRES else viol_list, # Menjaga kompabilitas database
        "image_path" : image_path,
        "confidence" : confidence,
        "area"       : area,
        "camera"     : camera,
    }

    # SELEKSI STRATEGI PENYIMPANAN DATA
    if USE_POSTGRES:
        new_row = ViolationTable(**record)
        db.add(new_row)
        db.commit()
    else:
        data = load_log()
        data.append(record)
        save_log(data)

    return {"status": "created", "id": record["id"], "message": "Transaksi data kasus berhasil dicatat."}


# 2. GET ALL VIOLATIONS (Dipanggil oleh Interface Dashboard Aqilah / Doni)
@app.get("/api/v1/violations", tags=["Violations"], response_model=List[ViolationRecord])
def get_violations(
    limit: int = Query(50), offset: int = Query(0),
    type_filter: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None), date_to: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    raw_records = []

    if USE_POSTGRES:
        query = db.query(ViolationTable)
        if type_filter:
            query = query.filter(ViolationTable.violations.like(f"%{type_filter}%"))
        if date_from:
            query = query.filter(ViolationTable.timestamp >= date_from)
        if date_to:
            query = query.filter(ViolationTable.timestamp <= date_to + "T23:59:59")
        
        results = query.order_by(desc(ViolationTable.timestamp)).offset(offset).limit(limit).all()
        raw_records = [{c.name: getattr(row, c.name) for c in row.__table__.columns} for row in results]
    else:
        data = load_log()
        if type_filter:
            data = [r for r in data if type_filter in r.get("violations", [])]
        if date_from:
            data = [r for r in data if r.get("timestamp", "") >= date_from]
        if date_to:
            data = [r for r in data if r.get("timestamp", "") <= date_to + "T23:59:59"]
        data = sorted(data, key=lambda r: r.get("timestamp", ""), reverse=True)
        raw_records = data[offset : offset + limit]

    return [record_to_model(r) for r in raw_records]


# 3. GET VIOLATION BY ID
@app.get("/api/v1/violations/{violation_id}", tags=["Violations"], response_model=ViolationRecord)
def get_violation_by_id(violation_id: str, db: Session = Depends(get_db)):
    record = None

    if USE_POSTGRES:
        row = db.query(ViolationTable).filter(ViolationTable.id == violation_id).first()
        if row:
            record = {c.name: getattr(row, c.name) for c in row.__table__.columns}
    else:
        data = load_log()
        record = next((r for r in data if r.get("id") == violation_id), None)

    if not record:
        raise HTTPException(status_code=404, detail="Pelanggaran tidak ditemukan.")
    return record_to_model(record)


# 4. DELETE VIOLATION
@app.delete("/api/v1/violations/{violation_id}", tags=["Violations"], dependencies=[Depends(verify_api_key)])
def delete_violation(violation_id: str, db: Session = Depends(get_db)):
    img_path = None

    if USE_POSTGRES:
        row = db.query(ViolationTable).filter(ViolationTable.id == violation_id).first()
        if not row: raise HTTPException(status_code=404, detail="Data tidak ditemukan.")
        img_path = row.image_path
        db.delete(row)
        db.commit()
    else:
        data = load_log()
        row = next((r for r in data if r.get("id") == violation_id), None)
        if not row: raise HTTPException(status_code=404, detail="Data tidak ditemukan.")
        img_path = row.get("image_path")
        data = [r for r in data if r.get("id") != violation_id]
        save_log(data)

    if img_path and Path(img_path).exists():
        Path(img_path).unlink()

    return {"status": "deleted", "id": violation_id}


# 5. GET STATS SUMMARY
@app.get("/api/v1/stats/summary", tags=["Statistics"], response_model=StatsSummary)
def get_stats_summary(db: Session = Depends(get_db)):
    if USE_POSTGRES:
        rows = db.query(ViolationTable).all()
        data = [{c.name: getattr(row, c.name) for c in row.__table__.columns} for row in rows]
    else:
        data = load_log()

    today = datetime.date.today().isoformat()
    today_data = [r for r in data if r.get("timestamp", "").startswith(today)]

    total      = len(data)
    today_tot  = len(today_data)
    
    # Amankan parsing teks log data agar kalkulasi counter tidak keliru
    def check_viol(item, keyword):
        v = item.get("violations", [])
        if isinstance(v, str): return keyword in v
        return keyword in v

    no_helmet  = sum(1 for r in data if check_viol(r, "no helmet"))
    no_vest    = sum(1 for r in data if check_viol(r, "no vest"))
    no_boots   = sum(1 for r in data if check_viol(r, "no boots"))

    base       = max(today_tot + 10, 10)
    compliance = max(0.0, min(100.0, round((1 - today_tot / base) * 100, 1)))

    last_time = None
    if data:
        last_time = sorted(data, key=lambda r: r.get("timestamp", ""), reverse=True)[0].get("timestamp")

    return StatsSummary(
        total_violations=total, today_violations=today_tot,
        no_helmet_count=no_helmet, no_vest_count=no_vest, no_boots_count=no_boots,
        compliance_rate=compliance, last_violation_time=last_time
    )

# ──────────────────────────────────────────────────────────────
# SYSTEM SERVICE RUNNER
# ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.backend:app", host="0.0.0.0", port=8000, reload=True)