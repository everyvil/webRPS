"""Antarmuka web Streamlit bertema Neo-Brutalism untuk AI RPS Study Planner."""

from __future__ import annotations

import html
from datetime import date, timedelta

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from ai_engine import (
    AIExtractionError,
    AIRateLimitError,
    InvalidAPIKeyError,
    create_sample_rps_course,
    extract_rps_with_gemini,
)
from database import (
    delete_saved_course,
    delete_saved_plan,
    get_plan_completion_map,
    get_saved_courses_by_ids,
    get_saved_plan,
    init_db,
    list_saved_courses,
    list_saved_plans,
    save_course,
    save_study_plan,
    set_session_completion,
)
from exporter import (
    export_to_csv,
    export_to_excel,
    export_to_ics,
    sessions_to_dataframe,
)
from models import (
    HARI_INDONESIA,
    MetodeBelajar,
    PertemuanRPS,
    RPSCourse,
    ScheduleResult,
    StudySession,
    UserPreferences,
    WaktuFavorit,
)
from parser import (
    DocumentParsingError,
    ScannedOrEmptyDocumentError,
    UnsupportedFileFormatError,
    parse_rps_document,
)
from scheduler import generate_study_schedule


load_dotenv(override=True)

st.set_page_config(
    page_title="AI RPS Study Planner",
    page_icon="■",
    layout="wide",
    initial_sidebar_state="expanded",
)

NEOBRUTAL_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@500;700&family=Space+Grotesk:wght@500;700;800&display=swap');

:root {
    --nb-bg: #F4F1EA;
    --nb-surface: #FFFFFF;
    --nb-ink: #111111;
    --nb-yellow: #FFE500;
    --nb-lime: #A3E635;
    --nb-coral: #FF5A36;
    --nb-cobalt: #2D5BFF;
    --nb-shadow: 5px 5px 0px #111111;
    --nb-shadow-sm: 3px 3px 0px #111111;
}

/* Global canvas & typography */
[data-testid="stAppViewContainer"] {
    background-color: var(--nb-bg);
    background-image: radial-gradient(#CFC8B8 1.2px, transparent 1.2px);
    background-size: 20px 20px;
    color: var(--nb-ink);
    font-family: 'Space Grotesk', -apple-system, BlinkMacSystemFont, sans-serif;
}

[data-testid="stHeader"] {
    background: transparent;
}

html, body, p, div, span, label, input, textarea, select {
    font-family: 'Space Grotesk', -apple-system, BlinkMacSystemFont, sans-serif;
}

code, pre, .nb-mono {
    font-family: 'IBM Plex Mono', Consolas, monospace !important;
}

/* Sidebar Neo-Brutalist panel */
[data-testid="stSidebar"] {
    background-color: var(--nb-surface);
    border-right: 3px solid var(--nb-ink);
}

[data-testid="stSidebar"] hr {
    border: none;
    border-top: 2px solid var(--nb-ink);
    margin: 1rem 0;
}

/* Force zero border radius across controls */
.stButton > button,
.stDownloadButton > button,
[data-baseweb="input"],
[data-baseweb="input"] > div,
[data-baseweb="select"] > div,
[data-baseweb="tag"],
[data-testid="stFileUploaderDropzone"],
[data-testid="stExpander"],
[data-testid="stAlert"],
[data-testid="stDataFrame"],
[data-testid="stDataEditor"] {
    border-radius: 0px !important;
}

/* Tactile buttons */
.stButton > button,
.stDownloadButton > button {
    border: 3px solid var(--nb-ink) !important;
    box-shadow: 4px 4px 0px var(--nb-ink) !important;
    font-family: 'IBM Plex Mono', monospace !important;
    font-weight: 700 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.04em !important;
    font-size: 0.82rem !important;
    padding: 0.65rem 1rem !important;
    transition: transform 0.08s ease, box-shadow 0.08s ease !important;
}

.stButton > button[kind="primary"] {
    background-color: var(--nb-yellow) !important;
    color: var(--nb-ink) !important;
}

.stButton > button[kind="secondary"] {
    background-color: var(--nb-surface) !important;
    color: var(--nb-ink) !important;
}

.stDownloadButton > button {
    background-color: var(--nb-lime) !important;
    color: var(--nb-ink) !important;
}

.stButton > button:hover,
.stDownloadButton > button:hover {
    transform: translate(2px, 2px) !important;
    box-shadow: 2px 2px 0px var(--nb-ink) !important;
}

.stButton > button:active,
.stDownloadButton > button:active {
    transform: translate(4px, 4px) !important;
    box-shadow: 0px 0px 0px var(--nb-ink) !important;
}

/* Inputs, selectboxes, uploader */
[data-baseweb="input"] > div,
[data-baseweb="select"] > div {
    border: 2.5px solid var(--nb-ink) !important;
    background-color: var(--nb-surface) !important;
    box-shadow: var(--nb-shadow-sm) !important;
}

[data-baseweb="tag"] {
    background-color: var(--nb-yellow) !important;
    color: var(--nb-ink) !important;
    border: 2px solid var(--nb-ink) !important;
    font-weight: 700 !important;
}

[data-testid="stFileUploaderDropzone"] {
    border: 2.5px dashed var(--nb-ink) !important;
    background-color: #FFFDF7 !important;
    box-shadow: var(--nb-shadow-sm) !important;
}

/* Tabs */
[data-baseweb="tab-list"] {
    gap: 8px;
    border-bottom: 3px solid var(--nb-ink);
    padding-bottom: 8px;
}

[data-baseweb="tab"] {
    border-radius: 0px !important;
    border: 2.5px solid var(--nb-ink) !important;
    background-color: var(--nb-surface) !important;
    color: var(--nb-ink) !important;
    font-family: 'IBM Plex Mono', monospace !important;
    font-weight: 700 !important;
    font-size: 0.82rem !important;
    padding: 0.45rem 0.9rem !important;
}

[data-baseweb="tab"][aria-selected="true"] {
    background-color: var(--nb-yellow) !important;
    box-shadow: 3px 3px 0px var(--nb-ink) !important;
}

[data-baseweb="tab-highlight"] {
    display: none !important;
}

/* Expanders & Data tables */
[data-testid="stExpander"] {
    border: 3px solid var(--nb-ink) !important;
    background-color: var(--nb-surface) !important;
    box-shadow: var(--nb-shadow) !important;
    margin-bottom: 0.85rem !important;
}

[data-testid="stDataFrame"],
[data-testid="stDataEditor"] {
    border: 3px solid var(--nb-ink) !important;
    box-shadow: var(--nb-shadow) !important;
    background-color: var(--nb-surface) !important;
}

[data-testid="stAlert"] {
    border: 3px solid var(--nb-ink) !important;
    box-shadow: 4px 4px 0px var(--nb-ink) !important;
}

/* Custom Neo-Brutalist Components */
.nb-hero {
    background: var(--nb-surface);
    border: 3px solid var(--nb-ink);
    box-shadow: 7px 7px 0px var(--nb-ink);
    padding: 1.4rem 1.6rem;
    margin-bottom: 1.5rem;
}

.nb-hero-top {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 0.75rem;
    margin-bottom: 0.75rem;
}

.nb-badge {
    display: inline-block;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    padding: 0.25rem 0.6rem;
    border: 2px solid var(--nb-ink);
    background: var(--nb-yellow);
    color: var(--nb-ink);
}

.nb-badge-dark {
    background: var(--nb-ink);
    color: var(--nb-surface);
}

.nb-badge-lime {
    background: var(--nb-lime);
    color: var(--nb-ink);
}

.nb-badge-coral {
    background: var(--nb-coral);
    color: var(--nb-surface);
}

.nb-badge-cobalt {
    background: var(--nb-cobalt);
    color: var(--nb-surface);
}

.nb-hero h1 {
    font-size: clamp(1.8rem, 3.2vw, 2.7rem);
    font-weight: 800;
    line-height: 1.05;
    letter-spacing: -0.03em;
    margin: 0 0 0.5rem 0;
    text-transform: uppercase;
}

.nb-hero p {
    margin: 0;
    font-size: 0.98rem;
    line-height: 1.45;
    max-width: 72ch;
}

.nb-section-header {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    margin: 1.6rem 0 0.6rem 0;
    padding-bottom: 0.45rem;
    border-bottom: 3px solid var(--nb-ink);
}

.nb-section-num {
    font-family: 'IBM Plex Mono', monospace;
    font-weight: 700;
    font-size: 0.85rem;
    background: var(--nb-ink);
    color: var(--nb-yellow);
    padding: 0.25rem 0.55rem;
}

.nb-section-title {
    font-size: 1.25rem;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: -0.01em;
    margin: 0;
}

.nb-sidebar-tag {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    background: var(--nb-ink);
    color: var(--nb-yellow);
    padding: 0.25rem 0.55rem;
    display: inline-block;
    margin-bottom: 0.5rem;
}

.nb-kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 14px;
    margin: 0.9rem 0 1.2rem 0;
}

@media (max-width: 900px) {
    .nb-kpi-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
}

.nb-kpi-card {
    background: var(--nb-surface);
    border: 3px solid var(--nb-ink);
    box-shadow: 5px 5px 0px var(--nb-ink);
    padding: 0.9rem 1rem;
    position: relative;
}

.nb-kpi-bar {
    height: 7px;
    margin: -0.9rem -1rem 0.7rem -1rem;
    border-bottom: 2.5px solid var(--nb-ink);
}

.nb-kpi-label {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #333333;
    margin-bottom: 0.25rem;
}

.nb-kpi-value {
    font-size: 1.75rem;
    font-weight: 800;
    line-height: 1.1;
    letter-spacing: -0.02em;
}

.nb-steps-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 16px;
    margin-top: 1rem;
}

@media (max-width: 900px) {
    .nb-steps-grid {
        grid-template-columns: 1fr;
    }
}

.nb-step-card {
    background: var(--nb-surface);
    border: 3px solid var(--nb-ink);
    box-shadow: 5px 5px 0px var(--nb-ink);
    padding: 1.1rem 1.15rem;
}

.nb-step-card h3 {
    font-size: 1.05rem;
    font-weight: 800;
    text-transform: uppercase;
    margin: 0.55rem 0 0.35rem 0;
}

.nb-step-card p {
    font-size: 0.9rem;
    margin: 0;
    line-height: 1.45;
}

.nb-session-card {
    background: #FFFDF7;
    border: 2.5px solid var(--nb-ink);
    box-shadow: 4px 4px 0px var(--nb-ink);
    padding: 0.85rem 1rem;
    margin-bottom: 0.75rem;
}

.nb-session-card.is-exam {
    background: #FFF4EF;
    border-color: var(--nb-ink);
}

.nb-session-head {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.45rem;
}

.nb-session-time {
    font-family: 'IBM Plex Mono', monospace;
    font-weight: 700;
    font-size: 0.8rem;
    background: var(--nb-ink);
    color: var(--nb-surface);
    padding: 0.18rem 0.5rem;
}

.nb-session-title {
    font-size: 1rem;
    font-weight: 800;
    margin: 0.25rem 0;
}

.nb-session-meta {
    font-size: 0.86rem;
    line-height: 1.45;
    margin-top: 0.25rem;
}

.nb-notice {
    border: 3px solid var(--nb-ink);
    box-shadow: 4px 4px 0px var(--nb-ink);
    padding: 0.75rem 1rem;
    margin-bottom: 0.65rem;
    font-size: 0.9rem;
    font-weight: 600;
}

.nb-notice-info { background: #FFFFFF; }
.nb-notice-warning { background: #FFE500; }
.nb-notice-error { background: #FF5A36; color: #FFFFFF; }
</style>
"""


def _inject_theme() -> None:
    st.markdown(NEOBRUTAL_CSS, unsafe_allow_html=True)


def _init_session_state() -> None:
    init_db()
    if "courses" not in st.session_state:
        st.session_state.courses: list[RPSCourse] = []
    if "schedule_result" not in st.session_state:
        st.session_state.schedule_result: ScheduleResult | None = None
    if "active_view" not in st.session_state:
        st.session_state.active_view: str = "workspace"
    if "active_plan_id" not in st.session_state:
        st.session_state.active_plan_id: int | None = None
    if "active_plan_title" not in st.session_state:
        st.session_state.active_plan_title: str = ""


def _render_hero(
    courses: list[RPSCourse],
    result: ScheduleResult | None,
    saved_course_count: int,
    saved_plan_count: int,
) -> None:
    course_count = len(courses)
    session_count = len(result.sessions) if result else 0
    status_badge = (
        f'<span class="nb-badge nb-badge-lime">{course_count} MK AKTIF // {session_count} SESI</span>'
        if course_count > 0
        else '<span class="nb-badge nb-badge-dark">SIAP MEMPROSES RPS</span>'
    )
    db_badge = (
        f'<span class="nb-badge nb-badge-cobalt">DB: {saved_course_count} RPS · {saved_plan_count} RIWAYAT</span>'
    )
    st.markdown(
        f"""
        <div class="nb-hero">
            <div class="nb-hero-top">
                <div>
                    <span class="nb-badge">EDTECH // STUDY PLANNER</span>
                    {db_badge}
                </div>
                {status_badge}
            </div>
            <h1>AI RPS STUDY PLANNER</h1>
            <p>
                Ekstrak dokumen Rencana Pembelajaran Semester (<b>.pdf</b> / <b>.docx</b>) menjadi rencana
                belajar mandiri 16 minggu yang proporsional, terlindungi batas anti-burnout, otomatis menyiapkan
                review intensif H-7 UTS &amp; UAS, dan siap ekspor ke kalender.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_section_header(num: str, title: str) -> None:
    st.markdown(
        f"""
        <div class="nb-section-header">
            <span class="nb-section-num">{html.escape(num)}</span>
            <h2 class="nb-section-title">{html.escape(title)}</h2>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_onboarding_blueprint() -> None:
    st.markdown(
        """
        <div class="nb-steps-grid">
            <div class="nb-step-card">
                <span class="nb-badge">LANGKAH 01</span>
                <h3>Unggah Dokumen RPS</h3>
                <p>Masukkan satu atau beberapa file RPS (.pdf berbasis teks atau .docx) beserta batas jam belajar harian pada panel kiri.</p>
            </div>
            <div class="nb-step-card" style="background:#FFFDF0;">
                <span class="nb-badge nb-badge-cobalt">LANGKAH 02</span>
                <h3>Ekstraksi &amp; Koreksi</h3>
                <p>Sistem memetakan Minggu 1-16, Sub-CPMK, bobot nilai, serta UTS/UAS. Anda tetap bisa menyunting tabel secara langsung.</p>
            </div>
            <div class="nb-step-card">
                <span class="nb-badge nb-badge-lime">LANGKAH 03</span>
                <h3>Ekspor ke Kalender</h3>
                <p>Sistem menyusun slot anti-burnout plus sesi intensif H-7 ujian, siap diunduh ke format .ICS, .CSV, dan .XLSX.</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _course_to_df(course: RPSCourse) -> pd.DataFrame:
    rows = [
        {
            "Minggu": p.minggu,
            "Topik / Bahan Kajian": p.topik,
            "Sub-CPMK": p.sub_cpmk,
            "Bentuk Tugas": p.bentuk_tugas,
            "Bobot (%)": float(p.bobot_penilaian),
            "UTS": bool(p.is_uts),
            "UAS": bool(p.is_uas),
        }
        for p in sorted(course.pertemuan, key=lambda item: item.minggu)
    ]
    return pd.DataFrame(rows)


def _df_to_pertemuan(df: pd.DataFrame) -> list[PertemuanRPS]:
    pertemuan_list: list[PertemuanRPS] = []
    for _, row in df.iterrows():
        minggu = int(row["Minggu"])
        bobot = float(row["Bobot (%)"]) if pd.notna(row["Bobot (%)"]) else 0.0
        bobot = max(0.0, min(100.0, bobot))
        pertemuan_list.append(
            PertemuanRPS(
                minggu=minggu,
                topik=str(row["Topik / Bahan Kajian"] or f"Materi Minggu {minggu}"),
                sub_cpmk=str(row["Sub-CPMK"] or "-"),
                bentuk_tugas=str(row["Bentuk Tugas"] or "-"),
                bobot_penilaian=bobot,
                is_uts=bool(row["UTS"]),
                is_uas=bool(row["UAS"]),
            )
        )
    return sorted(pertemuan_list, key=lambda p: p.minggu)


def _render_sidebar() -> tuple[list, UserPreferences, bool, bool]:
    """Render sidebar konfigurasi unggahan dokumen, semester, dan preferensi belajar."""
    with st.sidebar:
        st.markdown('<div class="nb-sidebar-tag">01 // DOKUMEN RPS</div>', unsafe_allow_html=True)

        uploaded_files = st.file_uploader(
            "Dokumen RPS (.pdf / .docx)",
            type=["pdf", "docx"],
            accept_multiple_files=True,
            help="Unggah 1 atau beberapa file RPS mata kuliah sekaligus.",
        )

        st.divider()
        st.markdown('<div class="nb-sidebar-tag">02 // KALENDER SEMESTER</div>', unsafe_allow_html=True)
        today = date.today()
        default_monday = today - timedelta(days=today.weekday())
        tanggal_mulai = st.date_input(
            "Tanggal Mulai Minggu ke-1",
            value=default_monday,
        )

        st.divider()
        st.markdown('<div class="nb-sidebar-tag">03 // PREFERENSI BELAJAR</div>', unsafe_allow_html=True)

        day_options = list(HARI_INDONESIA.keys())
        hari_tersedia = st.multiselect(
            "Hari Belajar Tersedia",
            options=day_options,
            default=[0, 1, 2, 3, 4, 5],
            format_func=lambda d: HARI_INDONESIA[d],
        )

        st.markdown("**Batas Jam Maksimal / Hari (Anti-Burnout)**")
        jam_per_hari: dict[int, float] = {}
        if hari_tersedia:
            cols = st.columns(2)
            for idx, day_idx in enumerate(sorted(hari_tersedia)):
                default_hours = 4.0 if day_idx >= 5 else 2.0
                with cols[idx % 2]:
                    jam_per_hari[day_idx] = st.number_input(
                        f"{HARI_INDONESIA[day_idx]} (jam)",
                        min_value=0.5,
                        max_value=10.0,
                        value=default_hours,
                        step=0.5,
                        key=f"hours_day_{day_idx}",
                    )
        else:
            st.warning("Pilih minimal 1 hari belajar.")

        waktu_favorit = st.selectbox(
            "Waktu Favorit Belajar",
            options=list(WaktuFavorit),
            index=3,
            format_func=lambda w: w.value,
        )

        metode_belajar = st.selectbox(
            "Metode Belajar",
            options=list(MetodeBelajar),
            index=0,
            format_func=lambda m: m.value,
        )

        st.divider()
        extract_clicked = st.button(
            "EKSTRAK RPS & SUSUN JADWAL",
            type="primary",
            width="stretch",
        )
        demo_clicked = st.button(
            "MUAT CONTOH RPS (DEMO OFFLINE)",
            type="secondary",
            width="stretch",
            help="Uji editor RPS, mesin jadwal, dan ekspor dengan data contoh.",
        )

    prefs = UserPreferences(
        tanggal_mulai=tanggal_mulai,
        hari_tersedia=hari_tersedia if hari_tersedia else [0],
        jam_per_hari=jam_per_hari if jam_per_hari else {0: 2.0},
        waktu_favorit=waktu_favorit,
        metode_belajar=metode_belajar,
    )
    return uploaded_files or [], prefs, extract_clicked, demo_clicked


def _process_uploaded_files(uploaded_files: list) -> list[RPSCourse]:
    """Parse seluruh file RPS dan ekstrak secara terstruktur dengan pelaporan error granular."""
    extracted_courses: list[RPSCourse] = []
    progress = st.progress(0, text="Membaca dokumen RPS...")

    total = len(uploaded_files)
    for idx, uploaded in enumerate(uploaded_files, start=1):
        filename = uploaded.name
        progress.progress(
            (idx - 1) / total,
            text=f"Memproses [{idx}/{total}]: {filename}",
        )
        try:
            raw_bytes = uploaded.getvalue()
            parsed = parse_rps_document(raw_bytes, filename)
            course = extract_rps_with_gemini(
                raw_text=parsed.text,
                source_filename=filename,
            )
            extracted_courses.append(course)
        except UnsupportedFileFormatError as exc:
            st.error(f"Format tidak didukung ({filename}): {exc}")
        except ScannedOrEmptyDocumentError as exc:
            st.error(f"Dokumen kosong / hasil scan ({filename}): {exc}")
        except DocumentParsingError as exc:
            st.error(f"Gagal membaca dokumen ({filename}): {exc}")
        except InvalidAPIKeyError as exc:
            st.error(f"Masalah API Key Gemini: {exc}")
            break
        except AIRateLimitError as exc:
            st.warning(f"Rate limit Gemini API ({filename}): {exc}")
        except AIExtractionError as exc:
            st.error(f"Gagal ekstraksi AI ({filename}): {exc}")
        except Exception as exc:
            st.error(f"Kesalahan tak terduga ({filename}): {exc}")

    progress.progress(1.0, text="Ekstraksi selesai.")
    return extracted_courses


def _render_rps_editor(courses: list[RPSCourse], prefs: UserPreferences) -> None:
    """Tampilkan ringkasan & tabel ekstraksi RPS yang dapat diedit mahasiswa."""
    _render_section_header("01", "Hasil Ekstraksi RPS (Dapat Diedit)")
    st.caption(
        "Verifikasi topik, Sub-CPMK, bobot penilaian, serta penanda UTS (Minggu 8) / UAS (Minggu 16). "
        "Sunting sel tabel langsung bila ada penyesuaian sebelum menyusun ulang jadwal."
    )

    tabs = st.tabs([f"[{c.kode_mk}] {c.nama_mk}" for c in courses])
    updated_courses: list[RPSCourse] = []

    for idx, (tab, course) in enumerate(zip(tabs, courses)):
        with tab:
            col1, col2, col3, col4 = st.columns([3, 1.5, 1, 2.5])
            nama_mk = col1.text_input("Nama Mata Kuliah", value=course.nama_mk, key=f"mk_name_{idx}")
            kode_mk = col2.text_input("Kode MK", value=course.kode_mk, key=f"mk_code_{idx}")
            sks = col3.number_input("SKS", min_value=1, max_value=12, value=int(course.sks), key=f"mk_sks_{idx}")
            dosen = col4.text_input("Dosen Pengampu", value=course.dosen_pengampu, key=f"mk_dosen_{idx}")

            edited_df = st.data_editor(
                _course_to_df(course),
                width="stretch",
                hide_index=True,
                num_rows="fixed",
                key=f"rps_editor_{idx}",
                column_config={
                    "Minggu": st.column_config.NumberColumn(disabled=True, width="small"),
                    "Topik / Bahan Kajian": st.column_config.TextColumn(width="large", required=True),
                    "Sub-CPMK": st.column_config.TextColumn(width="medium"),
                    "Bentuk Tugas": st.column_config.TextColumn(width="medium"),
                    "Bobot (%)": st.column_config.NumberColumn(min_value=0.0, max_value=100.0, step=0.5, format="%.1f%%"),
                    "UTS": st.column_config.CheckboxColumn(width="small"),
                    "UAS": st.column_config.CheckboxColumn(width="small"),
                },
            )

            updated_courses.append(
                RPSCourse(
                    nama_mk=nama_mk.strip() or course.nama_mk,
                    kode_mk=kode_mk.strip() or "-",
                    sks=int(sks),
                    dosen_pengampu=dosen.strip() or "-",
                    pertemuan=_df_to_pertemuan(edited_df),
                    sumber_file=course.sumber_file,
                )
            )

    act1, act2 = st.columns([1.4, 1])
    if act1.button("TERAPKAN PERUBAHAN & SUSUN ULANG JADWAL", type="secondary", width="stretch"):
        st.session_state.courses = updated_courses
        st.session_state.schedule_result = generate_study_schedule(updated_courses, prefs)
        st.session_state.active_plan_id = None
        st.session_state.active_plan_title = ""
        st.success("Jadwal belajar diperbarui sesuai revisi RPS dan preferensi Anda.")

    if act2.button("SIMPAN SEMUA RPS KE DATABASE", type="primary", width="stretch"):
        st.session_state.courses = updated_courses
        saved_ids = [save_course(c) for c in updated_courses]
        st.success(f"{len(saved_ids)} RPS mata kuliah berhasil disimpan ke database lokal (`rps_planner.db`).")


def _render_session_card(session: StudySession) -> str:
    """Bangun HTML kartu sesi Neo-Brutalist dengan escaping aman."""
    is_exam = "Intensif" in session.jenis_sesi
    is_review = session.jenis_sesi == "Review Berkala"
    if is_exam:
        badge_cls = "nb-badge-coral"
        card_cls = "nb-session-card is-exam"
    elif is_review:
        badge_cls = "nb-badge-cobalt"
        card_cls = "nb-session-card"
    else:
        badge_cls = "nb-badge-lime"
        card_cls = "nb-session-card"

    hari = HARI_INDONESIA[session.tanggal.weekday()]
    jam_str = f"{hari}, {session.tanggal.strftime('%d %b %Y')} // {session.waktu_mulai.strftime('%H:%M')}-{session.waktu_selesai.strftime('%H:%M')} ({session.durasi_menit}m)"

    return (
        f'<div class="{card_cls}">'
        f'  <div class="nb-session-head">'
        f'    <span class="nb-session-time">{html.escape(jam_str)}</span>'
        f'    <div>'
        f'      <span class="nb-badge {badge_cls}">{html.escape(session.jenis_sesi)}</span>'
        f'      <span class="nb-badge nb-badge-dark">{html.escape(session.kode_mk)} · {session.sks} SKS</span>'
        f'    </div>'
        f'  </div>'
        f'  <div class="nb-session-title">{html.escape(session.nama_mk)} — {html.escape(session.topik)}</div>'
        f'  <div class="nb-session-meta"><b>Aktivitas:</b> {html.escape(session.aktivitas_disarankan)}</div>'
        f'  <div class="nb-session-meta nb-mono"><b>Metode:</b> {html.escape(session.catatan_metode)} | <b>Bobot Terkait:</b> {session.bobot_penilaian:.1f}%</div>'
        f'</div>'
    )


def _render_schedule_dashboard(result: ScheduleResult, prefs: UserPreferences) -> None:
    """Tampilkan dashboard jadwal belajar mingguan, filter MK, progres, dan tombol ekspor."""
    _render_section_header("02", "Dashboard Jadwal Belajar Mandiri")

    for warn in result.warnings:
        css_cls = (
            "nb-notice-error"
            if warn.level == "error"
            else ("nb-notice-warning" if warn.level == "warning" else "nb-notice-info")
        )
        prefix = "PERINGATAN KRITIS" if warn.level == "error" else ("CATATAN KAPASITAS" if warn.level == "warning" else "INFO JADWAL")
        st.markdown(
            f'<div class="nb-notice {css_cls}"><span class="nb-mono">[{prefix}]</span> {html.escape(warn.pesan)}</div>',
            unsafe_allow_html=True,
        )

    if not result.sessions:
        return

    # Bar simpan jadwal ke riwayat database
    save_c1, save_c2 = st.columns([2.5, 1.2])
    default_plan_name = (
        st.session_state.active_plan_title
        or f"Rencana Belajar ({prefs.tanggal_mulai.strftime('%d %b %Y')})"
    )
    plan_title_input = save_c1.text_input(
        "Nama Rencana Jadwal (untuk Riwayat Database)",
        value=default_plan_name,
        key="plan_title_input",
    )
    if save_c2.button("SIMPAN JADWAL KE RIWAYAT DB", type="secondary", width="stretch"):
        new_plan_id = save_study_plan(plan_title_input, prefs, result)
        st.session_state.active_plan_id = new_plan_id
        st.session_state.active_plan_title = plan_title_input.strip() or default_plan_name
        st.success("Jadwal tersimpan ke riwayat DB! Anda kini bisa mencentang progres belajar per sesi.")

    active_plan_id: int | None = st.session_state.active_plan_id
    completion_map: dict[str, bool] = (
        get_plan_completion_map(active_plan_id) if active_plan_id is not None else {}
    )
    if active_plan_id is not None:
        done_count = sum(1 for s in result.sessions if completion_map.get(s.session_id, False))
        total_count = len(result.sessions)
        pct = round((done_count / total_count) * 100.0, 1) if total_count else 0.0
        st.markdown(
            f'<div class="nb-notice nb-notice-warning">'
            f'<span class="nb-mono">[TRACKER PROGRES AKTIF // {html.escape(st.session_state.active_plan_title)}]</span> '
            f'Selesai: <b>{done_count}/{total_count} sesi ({pct}%)</b>'
            f'</div>',
            unsafe_allow_html=True,
        )

    st.markdown(
        f"""
        <div class="nb-kpi-grid">
            <div class="nb-kpi-card">
                <div class="nb-kpi-bar" style="background:#FFE500;"></div>
                <div class="nb-kpi-label">Total Sesi Belajar</div>
                <div class="nb-kpi-value">{len(result.sessions)} SESI</div>
            </div>
            <div class="nb-kpi-card">
                <div class="nb-kpi-bar" style="background:#A3E635;"></div>
                <div class="nb-kpi-label">Jam Terjadwal</div>
                <div class="nb-kpi-value">{result.total_jam_terjadwal:.1f} JAM</div>
            </div>
            <div class="nb-kpi-card">
                <div class="nb-kpi-bar" style="background:#2D5BFF;"></div>
                <div class="nb-kpi-label">Kapasitas Semester</div>
                <div class="nb-kpi-value">{result.total_kapasitas_jam:.1f} JAM</div>
            </div>
            <div class="nb-kpi-card">
                <div class="nb-kpi-bar" style="background:#FF5A36;"></div>
                <div class="nb-kpi-label">Utilisasi Beban</div>
                <div class="nb-kpi-value">{result.utilisasi_persen:.1f}%</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Tetap sediakan widget metric tersembunyi/opsional? Tidak perlu, kita gunakan komponen KPI Neo-Brutalist di atas.
    f1, f2 = st.columns(2)
    mk_options = sorted({s.nama_mk for s in result.sessions})
    selected_mk = f1.multiselect(
        "Filter per Mata Kuliah",
        options=mk_options,
        default=mk_options,
    )
    jenis_options = sorted({s.jenis_sesi for s in result.sessions})
    selected_jenis = f2.multiselect(
        "Filter Jenis Sesi",
        options=jenis_options,
        default=jenis_options,
    )

    filtered_sessions = [
        s
        for s in result.sessions
        if s.nama_mk in selected_mk and s.jenis_sesi in selected_jenis
    ]

    tab_weekly, tab_table = st.tabs(["DAFTAR MINGGUAN (KARTU)", "TABEL REKAP LENGKAP"])

    with tab_weekly:
        if not filtered_sessions:
            st.info("Tidak ada sesi yang cocok dengan filter saat ini.")
        else:
            by_week: dict[int, list[StudySession]] = {}
            for s in filtered_sessions:
                by_week.setdefault(s.minggu_rps, []).append(s)

            for week_num in sorted(by_week.keys()):
                week_sessions = by_week[week_num]
                has_exam_prep = any("Intensif" in s.jenis_sesi for s in week_sessions)
                tag = " // [PRIORITAS H-7 UJIAN]" if has_exam_prep else ""
                with st.expander(
                    f"MINGGU RPS #{week_num:02d} — {len(week_sessions)} SESI{tag}",
                    expanded=(week_num in (1, 8, 16)),
                ):
                    for s in week_sessions:
                        st.markdown(_render_session_card(s), unsafe_allow_html=True)
                        if active_plan_id is not None:
                            is_done = completion_map.get(s.session_id, False)
                            checked = st.checkbox(
                                f"Tandai selesai: [{s.kode_mk}] {s.topik}",
                                value=is_done,
                                key=f"chk_prog_{active_plan_id}_{s.session_id}",
                            )
                            if checked != is_done:
                                set_session_completion(active_plan_id, s.session_id, checked)
                                st.rerun()

    with tab_table:
        df_all = sessions_to_dataframe(filtered_sessions)
        st.dataframe(df_all, width="stretch", hide_index=True)

    _render_section_header("03", "Ekspor Jadwal ke Kalender & Spreadsheet")
    dl1, dl2, dl3 = st.columns(3)

    ics_bytes = export_to_ics(filtered_sessions)
    csv_bytes = export_to_csv(filtered_sessions)
    xlsx_bytes = export_to_excel(filtered_sessions)

    dl1.download_button(
        label="DOWNLOAD JADWAL (.ICS)",
        data=ics_bytes,
        file_name="jadwal_belajar_rps.ics",
        mime="text/calendar",
        width="stretch",
        help="Impor langsung ke Google Calendar, Apple Calendar, atau Outlook.",
    )
    dl2.download_button(
        label="DOWNLOAD REKAP (.CSV)",
        data=csv_bytes,
        file_name="rekap_jadwal_rps.csv",
        mime="text/csv",
        width="stretch",
    )
    dl3.download_button(
        label="DOWNLOAD REKAP (.XLSX)",
        data=xlsx_bytes,
        file_name="rekap_jadwal_rps.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        width="stretch",
    )


def _render_course_library_view(prefs: UserPreferences) -> None:
    """Tampilkan daftar RPS tersimpan di SQLite untuk dimuat ulang atau dihapus."""
    _render_section_header("DB", "Pustaka RPS Tersimpan")
    saved = list_saved_courses()

    if not saved:
        st.info(
            "Belum ada RPS tersimpan di database. Ekstrak dokumen RPS atau muat contoh RPS, "
            "lalu klik 'SIMPAN SEMUA RPS KE DATABASE'."
        )
        return

    st.caption(
        "Pilih satu atau beberapa mata kuliah untuk digabungkan ke workspace aktif dan disusun jadwalnya, "
        "atau hapus RPS yang sudah tidak dipakai."
    )

    label_by_id = {
        rec.id: f"[{rec.kode_mk}] {rec.nama_mk} ({rec.sks} SKS) — {rec.dosen_pengampu}"
        for rec in saved
    }
    selected_ids = st.multiselect(
        "Pilih RPS yang ingin dimuat ke Workspace",
        options=[rec.id for rec in saved],
        default=[saved[0].id],
        format_func=lambda cid: label_by_id[cid],
    )

    if st.button("MUAT RPS TERPILIH & SUSUN JADWAL", type="primary"):
        if not selected_ids:
            st.warning("Pilih minimal 1 RPS terlebih dahulu.")
        else:
            loaded_courses = get_saved_courses_by_ids(selected_ids)
            st.session_state.courses = loaded_courses
            st.session_state.schedule_result = generate_study_schedule(loaded_courses, prefs)
            st.session_state.active_plan_id = None
            st.session_state.active_plan_title = ""
            st.session_state.active_view = "workspace"
            st.rerun()

    st.markdown("---")
    for rec in saved:
        c1, c2 = st.columns([4.5, 1])
        c1.markdown(
            f'<div class="nb-session-card">'
            f'  <div class="nb-session-head">'
            f'    <span class="nb-session-time">ID #{rec.id} // DIPERBARUI {html.escape(rec.updated_at)}</span>'
            f'    <span class="nb-badge nb-badge-dark">{html.escape(rec.kode_mk)} · {rec.sks} SKS</span>'
            f'  </div>'
            f'  <div class="nb-session-title">{html.escape(rec.nama_mk)}</div>'
            f'  <div class="nb-session-meta"><b>Dosen:</b> {html.escape(rec.dosen_pengampu)} | <b>Sumber:</b> {html.escape(rec.sumber_file or "-")}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        if c2.button("HAPUS RPS", key=f"del_course_{rec.id}", type="secondary", width="stretch"):
            delete_saved_course(rec.id)
            st.rerun()


def _render_plan_history_view() -> None:
    """Tampilkan riwayat jadwal belajar tersimpan beserta status progres mahasiswa."""
    _render_section_header("DB", "Riwayat Jadwal & Progres Belajar")
    plans = list_saved_plans()

    if not plans:
        st.info(
            "Belum ada riwayat jadwal tersimpan. Setelah menyusun jadwal di Workspace, "
            "klik 'SIMPAN JADWAL KE RIWAYAT DB'."
        )
        return

    for plan in plans:
        pct = (
            round((plan.completed_sessions / plan.total_sessions) * 100.0, 1)
            if plan.total_sessions > 0
            else 0.0
        )
        col_info, col_open, col_del = st.columns([4, 1.1, 1])
        col_info.markdown(
            f'<div class="nb-session-card">'
            f'  <div class="nb-session-head">'
            f'    <span class="nb-session-time">MULAI {html.escape(plan.tanggal_mulai)} // DISIMPAN {html.escape(plan.created_at)}</span>'
            f'    <span class="nb-badge nb-badge-lime">PROGRES: {plan.completed_sessions}/{plan.total_sessions} ({pct}%)</span>'
            f'  </div>'
            f'  <div class="nb-session-title">{html.escape(plan.title)}</div>'
            f'  <div class="nb-session-meta nb-mono">Total Sesi: {plan.total_sessions} | Total Durasi: {plan.total_jam:.1f} jam</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        if col_open.button("BUKA JADWAL", key=f"open_plan_{plan.id}", type="primary", width="stretch"):
            loaded = get_saved_plan(plan.id)
            if loaded is not None:
                loaded_title, _loaded_prefs, loaded_result = loaded
                st.session_state.schedule_result = loaded_result
                st.session_state.active_plan_id = plan.id
                st.session_state.active_plan_title = loaded_title
                st.session_state.active_view = "workspace"
                st.rerun()
        if col_del.button("HAPUS", key=f"del_plan_{plan.id}", type="secondary", width="stretch"):
            delete_saved_plan(plan.id)
            if st.session_state.active_plan_id == plan.id:
                st.session_state.active_plan_id = None
                st.session_state.active_plan_title = ""
            st.rerun()


def main() -> None:
    _inject_theme()
    _init_session_state()

    uploaded_files, prefs, extract_clicked, demo_clicked = _render_sidebar()

    if demo_clicked:
        demo_course = create_sample_rps_course()
        st.session_state.courses = [demo_course]
        st.session_state.schedule_result = generate_study_schedule([demo_course], prefs)
        st.session_state.active_plan_id = None
        st.session_state.active_plan_title = ""
        st.session_state.active_view = "workspace"

    if extract_clicked:
        if not uploaded_files:
            st.warning("Unggah minimal 1 file RPS (.pdf atau .docx) di sidebar terlebih dahulu.")
        elif not prefs.hari_tersedia:
            st.warning("Pilih minimal 1 hari belajar di sidebar.")
        else:
            courses = _process_uploaded_files(uploaded_files)
            if courses:
                st.session_state.courses = courses
                st.session_state.schedule_result = generate_study_schedule(courses, prefs)
                st.session_state.active_plan_id = None
                st.session_state.active_plan_title = ""
                st.session_state.active_view = "workspace"

    saved_courses = list_saved_courses()
    saved_plans = list_saved_plans()
    _render_hero(
        st.session_state.courses,
        st.session_state.schedule_result,
        len(saved_courses),
        len(saved_plans),
    )

    nav1, nav2, nav3 = st.columns(3)
    if nav1.button(
        "WORKSPACE AKTIF",
        type="primary" if st.session_state.active_view == "workspace" else "secondary",
        width="stretch",
    ):
        st.session_state.active_view = "workspace"
        st.rerun()
    if nav2.button(
        f"PUSTAKA RPS ({len(saved_courses)})",
        type="primary" if st.session_state.active_view == "library" else "secondary",
        width="stretch",
    ):
        st.session_state.active_view = "library"
        st.rerun()
    if nav3.button(
        f"RIWAYAT JADWAL ({len(saved_plans)})",
        type="primary" if st.session_state.active_view == "history" else "secondary",
        width="stretch",
    ):
        st.session_state.active_view = "history"
        st.rerun()

    if st.session_state.active_view == "library":
        _render_course_library_view(prefs)
    elif st.session_state.active_view == "history":
        _render_plan_history_view()
    else:
        if st.session_state.courses:
            _render_rps_editor(st.session_state.courses, prefs)
        if st.session_state.schedule_result is not None:
            _render_schedule_dashboard(st.session_state.schedule_result, prefs)
        elif not st.session_state.courses:
            _render_onboarding_blueprint()


if __name__ == "__main__":
    main()
