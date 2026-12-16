"""Pengujian unit terpadu untuk parser, ai_engine, scheduler, dan exporter."""

from __future__ import annotations

import io
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pymupdf as fitz
import pandas as pd
import pytest
from docx import Document

from ai_engine import (
    InvalidAPIKeyError,
    create_sample_rps_course,
    extract_rps_with_gemini,
    normalize_rps_course,
    resolve_api_key,
)
from database import (
    delete_saved_course,
    delete_saved_plan,
    get_plan_completion_map,
    get_saved_courses_by_ids,
    get_saved_plan,
    list_saved_courses,
    list_saved_plans,
    save_course,
    save_study_plan,
    set_session_completion,
)
from exporter import export_to_csv, export_to_excel, export_to_ics
from models import (
    MetodeBelajar,
    PertemuanRPS,
    RPSExtractionSchema,
    UserPreferences,
    WaktuFavorit,
)
from parser import (
    ScannedOrEmptyDocumentError,
    UnsupportedFileFormatError,
    parse_rps_document,
)
from scheduler import generate_study_schedule


def _make_sample_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    if text:
        page.insert_text((50, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_sample_docx_bytes() -> bytes:
    doc = Document()
    doc.add_heading("Rencana Pembelajaran Semester (RPS)", level=1)
    doc.add_paragraph("Mata Kuliah: Algoritma dan Struktur Data | Kode: IF2010 | SKS: 3")
    table = doc.add_table(rows=2, cols=4)
    headers = ["Minggu", "Topik", "Sub-CPMK", "Bobot"]
    for i, h in enumerate(headers):
        table.rows[0].cells[i].text = h
    row_vals = ["1", "Kompleksitas Waktu & Big-O", "Menganalisis efisiensi algoritma", "5%"]
    for i, v in enumerate(row_vals):
        table.rows[1].cells[i].text = v
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_parse_valid_pdf_and_docx() -> None:
    pdf_bytes = _make_sample_pdf_bytes(
        "RENCANA PEMBELAJARAN SEMESTER\n"
        "Mata Kuliah: Pemrograman Berorientasi Objek\n"
        "Kode MK: IF2020 | SKS: 3 | Dosen: Budi Santoso, M.T.\n"
        "Minggu 1: Pengantar OOP dan Encapsulation. Bobot 5%."
    )
    parsed_pdf = parse_rps_document(pdf_bytes, "rps_oop.pdf")
    assert parsed_pdf.file_type == "pdf"
    assert "Pemrograman Berorientasi Objek" in parsed_pdf.text

    docx_bytes = _make_sample_docx_bytes()
    parsed_docx = parse_rps_document(docx_bytes, "rps_asd.docx")
    assert parsed_docx.file_type == "docx"
    assert "Kompleksitas Waktu" in parsed_docx.text


def test_parse_errors_for_scanned_pdf_and_unsupported_format() -> None:
    empty_pdf = _make_sample_pdf_bytes("")
    with pytest.raises(ScannedOrEmptyDocumentError):
        parse_rps_document(empty_pdf, "scan.pdf")

    with pytest.raises(UnsupportedFileFormatError):
        parse_rps_document(b"hello world", "catatan.txt")


def test_normalize_rps_course_fills_16_weeks_and_exam_flags() -> None:
    partial = RPSExtractionSchema(
        nama_mk="Basis Data",
        kode_mk="IF2050",
        sks=3,
        dosen_pengampu="Siti Aminah",
        pertemuan=[
            PertemuanRPS(minggu=1, topik="Model Relasional"),
            PertemuanRPS(minggu=2, topik="Normalisasi", bobot_penilaian=10.0),
        ],
    )
    normalized = normalize_rps_course(partial, source_filename="bd.pdf")
    assert len(normalized.pertemuan) == 16
    assert [p.minggu for p in normalized.pertemuan] == list(range(1, 17))
    assert normalized.pertemuan[7].is_uts is True  # Minggu 8
    assert normalized.pertemuan[15].is_uas is True  # Minggu 16
    assert normalized.sumber_file == "bd.pdf"


def test_resolve_api_key_validation_and_mocked_gemini() -> None:
    with patch.dict("os.environ", {"GEMINI_API_KEY": ""}, clear=False):
        with pytest.raises(InvalidAPIKeyError):
            resolve_api_key("")

    fake_schema = RPSExtractionSchema(
        nama_mk="Jaringan Komputer",
        kode_mk="IF3010",
        sks=3,
        dosen_pengampu="Dr. Andi",
        pertemuan=[PertemuanRPS(minggu=i, topik=f"Topik {i}") for i in range(1, 17)],
    )
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(parsed=fake_schema, text="")

    with patch("ai_engine.genai.Client", return_value=mock_client):
        course = extract_rps_with_gemini("teks rps contoh", "jarkom.pdf", api_key="test-key-123")

    assert course.nama_mk == "Jaringan Komputer"
    assert len(course.pertemuan) == 16
    assert course.pertemuan[7].is_uts is True
    assert course.pertemuan[15].is_uas is True


def test_scheduler_respects_anti_burnout_and_h7_exam_prep() -> None:
    course = create_sample_rps_course()
    start_date = date(2026, 9, 7)  # Senin
    prefs = UserPreferences(
        tanggal_mulai=start_date,
        hari_tersedia=[0, 1, 2, 3, 4, 5],  # Senin-Sabtu
        jam_per_hari={0: 2.0, 1: 2.0, 2: 2.0, 3: 2.0, 4: 2.0, 5: 4.0},
        waktu_favorit=WaktuFavorit.MALAM,
        metode_belajar=MetodeBelajar.POMODORO,
    )

    result = generate_study_schedule([course], prefs)
    assert len(result.sessions) > 0
    assert result.sesi_tidak_teralokasi == 0

    # Verifikasi anti-burnout: tidak melebihi batas harian & tidak dijadwalkan di hari Minggu (6)
    per_day_minutes: dict[date, int] = {}
    for s in result.sessions:
        wd = s.tanggal.weekday()
        assert wd in prefs.hari_tersedia
        per_day_minutes[s.tanggal] = per_day_minutes.get(s.tanggal, 0) + s.durasi_menit

    for day, mins in per_day_minutes.items():
        assert mins <= int(prefs.jam_per_hari[day.weekday()] * 60)

    # Verifikasi H-7 Persiapan Intensif UTS (Minggu 8) dan UAS (Minggu 16)
    uts_week_start = start_date + timedelta(days=7 * 7)
    uas_week_start = start_date + timedelta(days=15 * 7)
    uts_preps = [s for s in result.sessions if s.jenis_sesi == "Persiapan Intensif UTS"]
    uas_preps = [s for s in result.sessions if s.jenis_sesi == "Persiapan Intensif UAS"]

    assert len(uts_preps) >= 1
    assert len(uas_preps) >= 1
    for s in uts_preps:
        assert uts_week_start - timedelta(days=7) <= s.tanggal <= uts_week_start - timedelta(days=1)
    for s in uas_preps:
        assert uas_week_start - timedelta(days=7) <= s.tanggal <= uas_week_start - timedelta(days=1)


def test_scheduler_overload_emits_warning_without_breaking_cap() -> None:
    courses = [create_sample_rps_course() for _ in range(3)]
    prefs = UserPreferences(
        tanggal_mulai=date(2026, 9, 7),
        hari_tersedia=[5],  # Hanya Sabtu
        jam_per_hari={5: 0.5},  # Hanya 30 menit/minggu (terlalu padat)
        waktu_favorit=WaktuFavorit.PAGI,
        metode_belajar=MetodeBelajar.DEEP_WORK,
    )
    result = generate_study_schedule(courses, prefs)
    assert result.sesi_tidak_teralokasi > 0
    assert any(w.level == "error" for w in result.warnings)


def test_exporters_produce_valid_ics_csv_xlsx() -> None:
    course = create_sample_rps_course()
    prefs = UserPreferences(
        tanggal_mulai=date(2026, 9, 7),
        hari_tersedia=[0, 2, 4, 5],
        jam_per_hari={0: 2.0, 2: 2.0, 4: 2.0, 5: 3.0},
        waktu_favorit=WaktuFavorit.MALAM,
        metode_belajar=MetodeBelajar.SPACED_REVIEW,
    )
    result = generate_study_schedule([course], prefs)

    ics_bytes = export_to_ics(result.sessions)
    ics_text = ics_bytes.decode("utf-8")
    assert "BEGIN:VCALENDAR" in ics_text
    assert "BEGIN:VEVENT" in ics_text
    assert "END:VCALENDAR" in ics_text

    csv_bytes = export_to_csv(result.sessions)
    df_csv = pd.read_csv(io.BytesIO(csv_bytes))
    assert len(df_csv) == len(result.sessions)
    assert "Mata Kuliah" in df_csv.columns

    xlsx_bytes = export_to_excel(result.sessions)
    df_xlsx = pd.read_excel(io.BytesIO(xlsx_bytes), sheet_name="Jadwal Belajar")
    assert len(df_xlsx) == len(result.sessions)


def test_database_crud_courses_plans_and_progress(tmp_path) -> None:
    db_file = tmp_path / "test_planner.db"
    course = create_sample_rps_course()

    # Simpan & upsert RPS
    cid1 = save_course(course, db_path=db_file)
    updated_course = course.model_copy(update={"sks": 4})
    cid2 = save_course(updated_course, db_path=db_file)
    assert cid1 == cid2

    saved_list = list_saved_courses(db_path=db_file)
    assert len(saved_list) == 1
    assert saved_list[0].sks == 4

    loaded = get_saved_courses_by_ids([cid1], db_path=db_file)
    assert len(loaded) == 1
    assert loaded[0].nama_mk == course.nama_mk
    assert len(loaded[0].pertemuan) == 16

    # Simpan riwayat jadwal & progres sesi
    prefs = UserPreferences(
        tanggal_mulai=date(2026, 9, 7),
        hari_tersedia=[0, 1, 2, 3, 4, 5],
        jam_per_hari={0: 2.0, 1: 2.0, 2: 2.0, 3: 2.0, 4: 2.0, 5: 4.0},
        waktu_favorit=WaktuFavorit.MALAM,
        metode_belajar=MetodeBelajar.POMODORO,
    )
    result = generate_study_schedule(loaded, prefs)
    plan_id = save_study_plan("Semester Ganjil 2026", prefs, result, db_path=db_file)

    first_sid = result.sessions[0].session_id
    set_session_completion(plan_id, first_sid, True, db_path=db_file)
    prog_map = get_plan_completion_map(plan_id, db_path=db_file)
    assert prog_map[first_sid] is True

    plans = list_saved_plans(db_path=db_file)
    assert len(plans) == 1
    assert plans[0].completed_sessions == 1
    assert plans[0].total_sessions == len(result.sessions)

    loaded_plan = get_saved_plan(plan_id, db_path=db_file)
    assert loaded_plan is not None
    assert loaded_plan[0] == "Semester Ganjil 2026"

    # Hapus jadwal & RPS
    assert delete_saved_plan(plan_id, db_path=db_file) is True
    assert list_saved_plans(db_path=db_file) == []
    assert delete_saved_course(cid1, db_path=db_file) is True
    assert list_saved_courses(db_path=db_file) == []
