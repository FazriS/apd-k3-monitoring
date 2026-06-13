"""
app/dashboard.py – Dashboard Monitoring APD K3 (Integrated AI Camera)
Jalankan: streamlit run app/dashboard.py

Edisi Modernisasi SaaS (Bento Grid & Cinematic Slate Theme)
Kelompok 04 – Universitas Brawijaya 2026
"""

import os
import sys
import json
import datetime
import time
from pathlib import Path

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import cv2
import psutil

# Tambahkan root project ke sys.path agar bisa import utils dan model
sys.path.insert(0, str(Path(__file__).parent.parent))
from ultralytics import YOLO
from utils.violation_handler import ViolationHandler
from utils.notifier import send_notification
from utils.ai_integration_client import K3IntegrationClient

# Inisialisasi klien integrasi backend API
client = K3IntegrationClient()

# ──────────────────────────────────────────────────────────────
# CONFIGURATION MANIFEST
# ──────────────────────────────────────────────────────────────
CAPTURE_DIR   = os.getenv("CAPTURE_DIR", "captures")
CLASS_NAMES   = ['boots', 'helmet', 'no boots', 'no helmet', 'no vest', 'person', 'vest']
VIOLATION_CLS = ["no helmet", "no vest", "no boots"]
APD_LABELS    = {
    "no helmet" : "Tanpa Helm",
    "no vest"   : "Tanpa Rompi",
    "no boots"  : "Tanpa Sepatu",
}

COLORS = {
    'boots'     : (34, 197, 94),    # Emerald Green Hex
    'helmet'    : (34, 197, 94),
    'vest'      : (34, 197, 94),
    'no boots'  : (239, 68, 68),    # Crimson Red Hex
    'no helmet' : (239, 68, 68),
    'no vest'   : (239, 68, 68),
    'person'    : (249, 115, 22),   # Amber Orange Hex
}

st.set_page_config(
    page_title = "K3In APD Monitor PRO",
    page_icon  = "🦺",
    layout     = "wide",
)

# ──────────────────────────────────────────────────────────────
# AUTHENTICATION GUARD SHIELD
# ──────────────────────────────────────────────────────────────
DASHBOARD_PASS = os.getenv("DASHBOARD_PASS", "admin123")

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if not st.session_state.authenticated:
    st.markdown("""
    <style>
        .stApp { background: #09090b !important; color: #f4f4f5; }
        .login-box { max-width: 420px; margin: 100px auto; padding: 40px; background: #121214; border-radius: 24px; border: 1px solid rgba(255,255,255,0.06); text-align: center; box-shadow: 0 20px 50px rgba(0,0,0,0.5); }
        .login-box h1 { font-size: 32px; font-weight: 800; color: white; margin-bottom: 8px; }
        .login-box p { color: #a1a1aa; font-size: 14px; margin-bottom: 24px; }
    </style>
    <div class="login-box">
        <h1>🦺 K3In CONTROL</h1>
        <p>Sistem Pengawas Kepatuhan APD Terintegrasi</p>
    </div>
    """, unsafe_allow_html=True)
    
    with st.form("login_form"):
        pwd = st.text_input("Administrator Access Key", type="password", placeholder="••••••••")
        submit = st.form_submit_button("Masuk Ke Control Panel", use_container_width=True)
        if submit:
            if pwd == DASHBOARD_PASS:
                st.session_state.authenticated = True
                st.rerun()
            else:
                st.error("Akses ditolak! Kata sandi salah.")
    st.stop()


# ──────────────────────────────────────────────────────────────
# CORE DATA TRANSFORMATION LAYER
# ──────────────────────────────────────────────────────────────
@st.cache_data(ttl=5)
def load_violations():
    import requests
    
    # 🔥 AMAN: Ambil URL internal docker backend, jika di luar docker fallback ke localhost
    backend_url = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")
    
    try:
        # Hubungi backend untuk memohon data dari kluster database PostgreSQL
        response = requests.get(f"{backend_url}/api/v1/violations?limit=100", timeout=5)
        if response.status_code == 200:
            data = response.json()
            if not data:
                return pd.DataFrame()
            
            # Konversi data JSON API menjadi DataFrame Pandas secara dinamis
            df = pd.DataFrame(data)
            df["timestamp"] = pd.to_datetime(df["timestamp"])
            df["date"]      = df["timestamp"].dt.date
            df["hour"]      = df["timestamp"].dt.hour
            return df
    except Exception as e:
        # Tampilkan notifikasi error di sidebar jika backend tidak merespon
        st.sidebar.error(f"⚠️ Gagal sinkronisasi API PostgreSQL: {e}")
        return pd.DataFrame()
        
    return pd.DataFrame()


# ──────────────────────────────────────────────────────────────
# GRAPHIC INFRASTRUCTURE AI OVERLAY
# ──────────────────────────────────────────────────────────────
def draw_overlay_live(frame, detections, fps: float, cpu_usage: float):
    # 🔥 INDIKATOR DIAGNOSTIK: Cetak status deteksi di pojok kiri atas video browser
    status_text = f"FPS: {fps:.1f} | CPU: {cpu_usage}% | Total Objek: {len(detections)}"
    cv2.putText(frame, status_text, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
    
    if len(detections) == 0:
        cv2.putText(frame, "STATUS: AI BLIND (NO OBJECTS)", (20, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)

    for det in detections:
        cls_name = det["class"]
        if cls_name == "person":
            continue

        x1, y1, x2, y2 = det["bbox"]
        conf     = det["conf"]
        color    = COLORS.get(cls_name, (200, 200, 200))
        is_viol  = cls_name in VIOLATION_CLS

        thickness = 3 if is_viol else 2
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, thickness)

        label = f"{cls_name} {conf:.2f}"
        (lw, lh), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        cv2.rectangle(frame, (x1, y1 - lh - 6), (x1 + lw, y1), color, -1)
        cv2.putText(frame, label, (x1, y1 - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

        if is_viol:
            cv2.putText(frame, "CRITICAL ERROR", (x1, y2 + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 255), 2)
    return frame


# ──────────────────────────────────────────────────────────────
# SaaS WORKSPACE STYLING (CSS INJECTION)
# ──────────────────────────────────────────────────────────────
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
    
    /* Layout Reset */
    .stApp { background: #09090b !important; color: #f4f4f5 !important; font-family: 'Plus Jakarta Sans', sans-serif !important; }
    .block-container { padding-top: 1.5rem !important; padding-bottom: 2rem !important; padding-left: 2rem !important; padding-right: 2rem !important; max-width: 100%; }
    
    /* Premium Topbar Header Banner */
    .header-banner { 
        background: rgba(24, 24, 27, 0.7); 
        backdrop-filter: blur(20px); 
        -webkit-backdrop-filter: blur(20px);
        border: 1px solid rgba(255, 255, 255, 0.06); 
        padding: 20px 28px; 
        border-radius: 20px; 
        margin-bottom: 24px;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }
    
    /* Bento Grid Layout System */
    .bento-card { 
        background: rgba(24, 24, 27, 0.6); 
        backdrop-filter: blur(16px); 
        border-radius: 20px; 
        padding: 24px; 
        border: 1px solid rgba(255, 255, 255, 0.06); 
        box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.3);
        transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
        margin-bottom: 16px;
    }
    .bento-card:hover { transform: translateY(-2px); border-color: rgba(229, 9, 20, 0.3); }
    .k3-card-title { font-size: 12px; color: #a1a1aa; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; }
    .k3-card-value { font-size: 36px; font-weight: 800; color: #ffffff; margin-top: 4px; }
    
    /* Modern Adaptive Tab Panel */
    .stTabs [data-baseweb="tab-list"] { gap: 10px; }
    .stTabs [data-baseweb="tab"] { background-color: rgba(39, 39, 42, 0.5); border-radius: 12px; color: #a1a1aa; font-weight: 600; padding: 10px 20px; border: 1px solid rgba(255,255,255,0.03); transition: 0.2s; }
    .stTabs [aria-selected="true"] { background-color: #E50914 !important; color: #ffffff !important; border-color: #E50914 !important; box-shadow: 0 0 15px rgba(229,9,20,0.3); }
    
    /* Interactive Component Overrides */
    .stButton > button { background: rgba(39, 39, 42, 0.6) !important; color: white !important; border-radius: 12px !important; border: 1px solid rgba(255, 255, 255, 0.08) !important; min-height: 44px !important; font-weight: 600 !important; transition: 0.2s; text-align: left; padding-left: 16px; }
    .stButton > button:hover { background: #E50914 !important; border-color: #E50914 !important; box-shadow: 0 0 20px rgba(229, 9, 20, 0.35) !important; transform: translateY(-1px); }
    [data-testid="stSidebar"] { background: #09090b !important; border-right: 1px solid rgba(255,255,255,0.06) !important; }
    [data-testid="stDataFrame"] { border-radius: 16px; overflow: hidden; border: 1px solid rgba(255,255,255,0.06); }
    
    /* Badge Evidence Aesthetic */
    .badge { display: inline-block; padding: 4px 10px; font-size: 10px; font-weight: 700; border-radius: 50px; margin-right: 6px; text-transform: uppercase; }
    .badge-viol { background-color: rgba(239, 68, 68, 0.1); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.2); }
    
    /* Video Box Frame */
    .responsive-video-frame { border-radius: 20px; overflow: hidden; border: 1px solid rgba(255,255,255,0.08); box-shadow: 0 20px 40px rgba(0,0,0,0.5); }
</style>
""", unsafe_allow_html=True)

st.markdown("""
<div class="header-banner">
    <div>
        <h1 style="color: white; margin: 0; font-size: 26px; font-weight: 800; letter-spacing: -0.5px;">K3<span style="color:#E50914;">In</span> APD Control Hub</h1>
        <p style="color: #a1a1aa; margin: 4px 0 0 0; font-size: 13px;">PT Indonesia Epson Industry | Monitoring Kepatuhan Real-Time</p>
    </div>
    <div style="background: rgba(16, 185, 129, 0.1); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.2); padding: 6px 16px; border-radius: 50px; font-size: 11px; font-weight: 700; text-transform: uppercase;">🟢 CORE AI READY</div>
</div>
""", unsafe_allow_html=True)

if "current_page" not in st.session_state:
    st.session_state.current_page = "Dashboard Utama"

# ──────────────────────────────────────────────────────────────
# DYNAMIC DATA PRE-PROCESSING LAYER
# ──────────────────────────────────────────────────────────────
df_all = load_violations()

# Inisialisasi awal mutasi data untuk menangani kuncian filter global secara aman
if "date_range" not in st.session_state:
    date_range = (datetime.date.today() - datetime.timedelta(days=7), datetime.date.today())

# ──────────────────────────────────────────────────────────────
# MODERN WORKSPACE SIDEBAR PANEL
# ──────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown('<div style="padding: 10px 4px 20px 4px;"><h3 style="color: #ffffff; font-size: 12px; font-weight:700; letter-spacing:1px; color:#a1a1aa;">WORKSPACE MENU</h3></div>', unsafe_allow_html=True)
    
    btn1_active = "primary" if st.session_state.current_page == "Dashboard Utama" else "secondary"
    btn2_active = "secondary" if st.session_state.current_page == "Dashboard Utama" else "primary"
        
    if st.button("📊   Dashboard Monitoring", type=btn1_active, use_container_width=True):
        st.session_state.current_page = "Dashboard Utama"
        st.rerun()
        
    if st.button("📋   Riwayat Audit Log", type=btn2_active, use_container_width=True):
        st.session_state.current_page = "Riwayat Pelanggaran"
        st.rerun()
    
    st.divider()
    st.markdown('<h4 style="color:#ffffff; font-size:12px; font-weight:700; color:#a1a1aa;">⚙️ AI CAMERA PARAMETER</h4>', unsafe_allow_html=True)
    run_live_camera = st.checkbox("Nyalakan Perangkat Kamera", value=False)
    conf_threshold  = st.slider("Confidence Threshold", 0.0, 1.0, 0.60)
    
    st.divider()
    st.markdown('<h4 style="color:#ffffff; font-size:12px; font-weight:700; color:#a1a1aa;">🔍 FILTER DATA LOG</h4>', unsafe_allow_html=True)
    auto_refresh = st.toggle("Auto Refresh UI (5s)", value=True if not run_live_camera else False)
    date_range   = st.date_input("Rentang Tanggal", value=date_range)
    viol_filter  = st.multiselect("Komponen Pelanggaran", options=VIOLATION_CLS, default=VIOLATION_CLS, format_func=lambda x: APD_LABELS.get(x, x))
    
    st.markdown("<br><br><br><div style='text-align:center; color:#52525b; font-size:11px; font-weight:600;'>Kelompok 04 • UB 2026</div>", unsafe_allow_html=True)

# Execute Data Filters safely
if df_all.empty:
    df = pd.DataFrame()
else:
    if len(date_range) == 2:
        start, end = date_range
        df = df_all[(df_all["date"] >= start) & (df_all["date"] <= end)].copy()
    else:
        df = df_all.copy()

    if viol_filter and not df.empty:
        mask = df["violations"].apply(lambda v: any(vt in viol_filter for vt in v) if isinstance(v, list) else False)
        df = df[mask]

# ──────────────────────────────────────────────────────────────
# CORE ROUTING ROUTE ENGINE
# ──────────────────────────────────────────────────────────────
if st.session_state.current_page == "Dashboard Utama":
    
    # RENDER JENDELA LIVE CAMERA DI ATAS DASHBOARD JIKA DIAKTIFKAN
    if run_live_camera:
        # Pemisahan Grid Kamera Proporsional agar Video Tidak Terlalu Besar
        col_cam_frame, col_cam_telemetry = st.columns([7, 3])
        
        with col_cam_telemetry:
            st.markdown("<div class='bento-card' style='height:100%;'><h4>⚙️ Stream Metrics</h4><hr style='margin:10px 0; border-color:rgba(255,255,255,0.05);'></div>", unsafe_allow_html=True)
            fps_metric = st.metric("Inference Speed", "0.0 FPS")
            cpu_metric = st.metric("AI Core Load", "0.0%")
            st.caption("🟢 Perangkat webcam laptop internal aktif beroperasi.")
            
        with col_cam_frame:
            st.markdown("<div class='responsive-video-frame'>", unsafe_allow_html=True)
            frame_placeholder = st.empty()
            st.markdown("</div>", unsafe_allow_html=True)
        
        # Inisialisasi Handler & Model di dalam Streamlit
        os.makedirs(CAPTURE_DIR, exist_ok=True)
        model_ai = YOLO("best.pt")
        handler  = ViolationHandler(capture_dir=CAPTURE_DIR)
        cap      = cv2.VideoCapture(0)  # Gunakan webcam lokal
        
        # 🔥 CONFIGURATION COOLDOWN FAIL-SAFE SYSTEM
        fps_calc           = 0.0
        prev_time          = time.time()
        notified_track_ids = set()
        last_sent_time     = 0.0  # Menyimpan waktu penyerahan log terakhir
        cooldown_delay     = 4.0  # Jeda minimal antar-pengiriman kasus (dalam detik)
        
        while cap.isOpened() and run_live_camera:
            ret, frame = cap.read()
            if not ret:
                st.error("Gagal membaca hardware webcam.")
                break
            
            # Inferensi YOLOv8 Tracking Mode
            results = model_ai.track(source=frame, conf=conf_threshold, iou=0.45, imgsz=640, persist=True, verbose=False)[0]
            
            detections = []
            has_new_violation = False
            current_timestamp = time.time()
            
            if results.boxes is not None:
                for box in results.boxes:
                    cls_id   = int(box.cls[0])
                    conf     = float(box.conf[0])
                    cls_name = CLASS_NAMES[cls_id] if cls_id < len(CLASS_NAMES) else "unknown"
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    track_id = int(box.id[0]) if box.id is not None else None
                    
                    detections.append({"class": cls_name, "conf": conf, "bbox": (x1, y1, x2, y2), "track_id": track_id})
                    
                    # Logika Evaluasi Status Keamanan APD
                    if cls_name in VIOLATION_CLS:
                        # Strategi Utama: Deteksi via Tracking ID Baru
                        if track_id is not None and track_id not in notified_track_ids:
                            has_new_violation = True
                            notified_track_ids.add(track_id)
                        # Strategi Cadangan: Jika Tracking ID bernilai None, gunakan Interval Cooldown
                        elif track_id is None and (current_timestamp - last_sent_time > cooldown_delay):
                            has_new_violation = True
            
            # Kalkulasi performa sistem
            cpu_perc  = psutil.cpu_percent()
            curr_time = time.time()
            fps_calc  = 0.9 * fps_calc + 0.1 * (1.0 / max(curr_time - prev_time, 1e-6))
            prev_time = curr_time
            
            # Update Telemetri Widget Metrics secara dinamis
            fps_metric.metric("Inference Speed", f"{fps_calc:.1f} FPS")
            cpu_metric.metric("AI Core Load", f"{cpu_perc}%")
            
            # Gambar Bounding Box Overlay
            annotated_frame = draw_overlay_live(frame.copy(), detections, fps_calc, cpu_perc)
            
            # 🔥 PROSES TRANSAKSI INTERKONEKSI DATA KE POSTGRESQL VIA FASTAPI
            if has_new_violation:
                viol_types = [d["class"] for d in detections if d["class"] in VIOLATION_CLS]
                
                # Memastikan array memiliki muatan objek sebelum menembak gerbang API
                if viol_types:
                    conf_max = max([d["conf"] for d in detections if d["class"] in VIOLATION_CLS])
                    last_sent_time = current_timestamp  # Mengunci waktu pengiriman terbaru
                    
                    # Amankan snapshot gambar ke volume bersama Docker (/app/captures)
                    capture_path = handler.capture_only(annotated_frame)
                    
                    # 🚀 SINKRONISASI TOTAL: Pastikan tipe data dikonversi ke format List unik
                    unique_violations = list(set(viol_types))
                    
                    # Eksekusi pengiriman via HTTP POST Client
                    res = client.send_violation(
                        violation_types = unique_violations, # Tetap kirim list, biarkan client melakukan json.dumps
                        confidence      = conf_max, 
                        image_path      = capture_path or "", 
                        area            = "Area Kontrol Utama", 
                        camera          = "Kamera Live Dashboard"
                    )
                    
                    # Tampilkan feedback visual di UI jika respons transaksi bernilai sukses (201)
                    if res:
                        send_notification(unique_violations, capture_path)
                        st.toast(f"🚨 Log Pelanggaran Baru Tersimpan! ID: {res.get('id')}", icon="🔥")
            
            # Konversi warna dari BGR ke RGB khusus untuk Render Browser Web
            frame_rgb = cv2.cvtColor(annotated_frame, cv2.COLOR_BGR2RGB)
            frame_placeholder.image(frame_rgb, channels="RGB", use_container_width=True)
            time.sleep(0.01)
            
        cap.release()
        st.rerun()

    # ──────────────────────────────────────────────────────────────
    # BRANDING PANEL & GRAFIK TRANSFORMS
    # ──────────────────────────────────────────────────────────────
    if df_all.empty:
        st.warning("⚠️ Belum ada data log yang terekam. Aktifkan sakelar kamera di sidebar kiri untuk memicu log data baru!")
        st.stop()

    # RENDER BENTO KPI METRICS CARDS
    total_viol = len(df)
    today_viol = len(df[df["date"] == datetime.date.today()]) if not df.empty else 0
    helm_cnt   = df["violations"].apply(lambda v: "no helmet" in v if isinstance(v, list) else False).sum() if not df.empty else 0
    vest_cnt   = df["violations"].apply(lambda v: "no vest"   in v if isinstance(v, list) else False).sum() if not df.empty else 0
    boots_cnt  = df["violations"].apply(lambda v: "no boots"  in v if isinstance(v, list) else False).sum() if not df.empty else 0

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown(f'<div class="bento-card"><div class="k3-card-title">📊 Total Kasus Audit</div><div class="k3-card-value" style="color: #f87171;">{total_viol}</div></div>', unsafe_allow_html=True)
    with col2:
        st.markdown(f'<div class="bento-card"><div class="k3-card-title">📅 Hari Ini</div><div class="k3-card-value" style="color: #fb923c;">{today_viol}</div></div>', unsafe_allow_html=True)
    with col3:
        st.markdown(f'<div class="bento-card"><div class="k3-card-title">⛑️ Tanpa Helm</div><div class="k3-card-value" style="color: #facc15;">{int(helm_cnt)}</div></div>', unsafe_allow_html=True)
    with col4:
        st.markdown(f'<div class="bento-card"><div class="k3-card-title">🦺 Tanpa Rompi / Sepatu</div><div class="k3-card-value" style="color: #c084fc;">{int(vest_cnt + boots_cnt)}</div></div>', unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)
    tab1, tab2, tab3 = st.tabs(["📊 Tren Analitik", "🧩 Proporsi Komponen", "🖼️ Galeri Bukti Visual"])

    with tab1:
        if not df.empty:
            daily = df.groupby("date").size().reset_index(name="jumlah")
            chart_col1, chart_col2 = st.columns(2)
            
            with chart_col1:
                with st.container(border=True):
                    fig = px.bar(daily, x="date", y="jumlah", color="jumlah", color_continuous_scale="Reds")
                    fig.update_layout(showlegend=False, coloraxis_showscale=False, height=340, margin=dict(l=15, r=15, t=45, b=15), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(color="#a1a1aa"), title=dict(text="Pelanggaran Per Hari", font=dict(family="'Plus Jakarta Sans', sans-serif", size=15, color="#ffffff")))
                    st.plotly_chart(fig, use_container_width=True)
                    
            with chart_col2:
                with st.container(border=True):
                    hourly = df.groupby("hour").size().reset_index(name="jumlah")
                    fig2 = px.line(hourly, x="hour", y="jumlah", markers=True)
                    fig2.update_traces(line_color="#E50914", marker=dict(size=6))
                    fig2.update_layout(height=340, margin=dict(l=15, r=15, t=45, b=15), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(color="#a1a1aa"), title=dict(text="Frekuensi Fluktuasi Kasus per Jam", font=dict(family="'Plus Jakarta Sans', sans-serif", size=15, color="#ffffff")))
                    st.plotly_chart(fig2, use_container_width=True)
        else:
            st.info("Tidak ada data tren untuk saringan rentang tanggal ini.")

    with tab2:
        with st.container(border=True):
            counts = {"Tanpa Helm": int(helm_cnt), "Tanpa Rompi": int(vest_cnt), "Tanpa Sepatu": int(boots_cnt)}
            pie_df = pd.DataFrame(list(counts.items()), columns=["APD", "Jumlah"])
            pie_df = pie_df[pie_df["Jumlah"] > 0]
            
            if not pie_df.empty:
                fig = px.pie(pie_df, names="APD", values="Jumlah", hole=0.45, color_discrete_sequence=["#E50914", "#f97316", "#eab308"])
                fig.update_layout(height=340, margin=dict(l=15, r=15, t=45, b=15), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(color="#a1a1aa"), title=dict(text="Proporsi Komponen Pelanggaran APD K3", font=dict(family="'Plus Jakarta Sans', sans-serif", size=15, color="#ffffff")))
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("Belum ada sebaran klasifikasi spesifik komponen.")

    with tab3:
        st.markdown("<div style='padding: 10px 0 15px 0;'><h4 style='margin:0; font-size:16px;'>Bukti Bukti Dokumen Lapangan</h4></div>", unsafe_allow_html=True)
        if not df.empty:
            recent = df.tail(12).iloc[::-1]
            cols = st.columns(3)
            
            for idx, (_, row) in enumerate(recent.iterrows()):
                col_target = cols[idx % 3]
                img_path   = row.get("image_path", "")
                viol_list  = row["violations"]
                ts_str     = row["timestamp"].strftime("%Y-%m-%d %H:%M:%S")
                
                with col_target:
                    st.markdown("<div class='image-card'>", unsafe_allow_html=True)
                    with st.container(border=True):
                        if img_path and Path(img_path).exists():
                            st.image(img_path, use_container_width=True)
                        else:
                            st.markdown('<div style="background-color: rgba(39, 39, 42, 0.4); height: 160px; display: flex; align-items: center; justify-content: center; border-radius: 12px; border: 1px dashed rgba(255,255,255,0.08); margin-bottom: 10px;"><span style="color: #71717a; font-size: 13px;">📷 Snapshot Bukti Hilang</span></div>', unsafe_allow_html=True)
                        
                        badges_html = "".join([f'<span class="badge badge-viol">{APD_LABELS.get(v, v)}</span>' for v in viol_list])
                        st.markdown(f"""
                        <div style="padding-top: 4px;">
                            <div style="font-size: 13px; font-weight: 700; color: #ffffff; margin-bottom: 4px;">🕒 {ts_str}</div>
                            <div style="margin: 6px 0 8px 0;">{badges_html}</div>
                            <div style="font-size: 11px; color: #a1a1aa; font-weight: 600;">Akurasi AI Model: <span style="color:#f87171;">{row.get("confidence", 0.0)*100:.1f}%</span></div>
                        </div>
                        """, unsafe_allow_html=True)
                    st.markdown("</div>", unsafe_allow_html=True)
        else:
            st.info("Belum ada rekaman arsip bukti visual.")

else:
    # ──────────────────────────────────────────────────────────────
    # TABEL LOG LENGKAP AUDIT
    # ──────────────────────────────────────────────────────────────
    st.markdown("<div style='padding: 10px 0 15px 0;'><h3 style='margin:0; font-size:20px; font-family:\"Outfit\",sans-serif;'>📋 Log Riwayat Pelanggaran Lengkap</h3></div>", unsafe_allow_html=True)
    if not df.empty:
        with st.container(border=True):
            display_df = df[["timestamp", "violations", "image_path"]].copy()
            display_df["timestamp"]  = display_df["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
            display_df["violations"] = display_df["violations"].apply(lambda v: ", ".join([APD_LABELS.get(vt, vt) for vt in v]) if isinstance(v, list) else str(v))
            display_df = display_df.rename(columns={"timestamp": "Waktu Kejadian", "violations": "Komponen Pelanggaran", "image_path": "Lokasi File Snapshot"})
            
            st.dataframe(display_df.iloc[::-1].reset_index(drop=True), use_container_width=True, height=450)
            
            st.markdown("<br>", unsafe_allow_html=True)
            csv = display_df.to_csv(index=False).encode("utf-8")
            st.download_button(label="📥 Unduh CSV Laporan Lengkap", data=csv, file_name=f"laporan_k3_ub_{datetime.date.today()}.csv", mime="text/csv", use_container_width=True)
    else:
        st.info("Tidak ada data log audit transaksi yang terfilter.")

# ──────────────────────────────────────────────────────────────
# SYSTEM REFRESH MECHANISM
# ──────────────────────────────────────────────────────────────
if auto_refresh and not run_live_camera:
    time.sleep(5)
    st.rerun()