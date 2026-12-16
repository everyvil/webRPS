"""Ekspor jadwal belajar mandiri ke format .ics (Kalender), .csv, dan .xlsx."""

from __future__ import annotations

import io
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd
from ics import Calendar, Event

from models import HARI_INDONESIA, StudySession


def _get_jakarta_tz():
    """Ambil zona waktu Asia/Jakarta dengan fallback aman untuk Windows."""
    try:
        return ZoneInfo("Asia/Jakarta")
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=7), name="WIB")


def sessions_to_dataframe(sessions: list[StudySession]) -> pd.DataFrame:
    """Konversi daftar StudySession menjadi DataFrame siap tampil & ekspor."""
    if not sessions:
        return pd.DataFrame(
            columns=[
                "ID Sesi",
                "Tanggal",
                "Hari",
                "Waktu Mulai",
                "Waktu Selesai",
                "Durasi (Menit)",
                "Minggu RPS",
                "Kode MK",
                "Mata Kuliah",
                "Jenis Sesi",
                "Topik",
                "Sub-CPMK",
                "Aktivitas Disarankan",
                "Metode Belajar",
                "Bobot (%)",
                "SKS",
            ]
        )

    rows = [
        {
            "ID Sesi": s.session_id,
            "Tanggal": s.tanggal.isoformat(),
            "Hari": HARI_INDONESIA[s.tanggal.weekday()],
            "Waktu Mulai": s.waktu_mulai.strftime("%H:%M"),
            "Waktu Selesai": s.waktu_selesai.strftime("%H:%M"),
            "Durasi (Menit)": s.durasi_menit,
            "Minggu RPS": s.minggu_rps,
            "Kode MK": s.kode_mk,
            "Mata Kuliah": s.nama_mk,
            "Jenis Sesi": s.jenis_sesi,
            "Topik": s.topik,
            "Sub-CPMK": s.sub_cpmk,
            "Aktivitas Disarankan": s.aktivitas_disarankan,
            "Metode Belajar": s.catatan_metode,
            "Bobot (%)": s.bobot_penilaian,
            "SKS": s.sks,
        }
        for s in sessions
    ]
    return pd.DataFrame(rows)


def export_to_ics(sessions: list[StudySession]) -> bytes:
    """Ekspor daftar sesi belajar ke file iCalendar (.ics) kompatibel Google/Apple Calendar."""
    cal = Calendar()
    tz = _get_jakarta_tz()

    for s in sessions:
        event = Event()
        prefix = f"[{s.kode_mk}] " if s.kode_mk and s.kode_mk != "-" else ""
        event.name = f"{prefix}{s.jenis_sesi}: {s.topik}"[:180]
        event.begin = s.waktu_mulai.replace(tzinfo=tz)
        event.end = s.waktu_selesai.replace(tzinfo=tz)
        event.uid = f"{s.session_id}-{s.tanggal.isoformat()}@ai-rps-study-planner"
        event.categories = {s.jenis_sesi, s.nama_mk}
        event.description = (
            f"Mata Kuliah: {s.nama_mk} ({s.kode_mk}) - {s.sks} SKS\n"
            f"Minggu RPS: Minggu ke-{s.minggu_rps}\n"
            f"Jenis Sesi: {s.jenis_sesi}\n"
            f"Sub-CPMK: {s.sub_cpmk}\n"
            f"Aktivitas Disarankan: {s.aktivitas_disarankan}\n"
            f"Panduan Metode: {s.catatan_metode}\n"
            f"Bobot Penilaian Terkait: {s.bobot_penilaian}%"
        )
        cal.events.add(event)

    return cal.serialize().encode("utf-8")


def export_to_csv(sessions: list[StudySession]) -> bytes:
    """Ekspor jadwal ke CSV UTF-8 dengan BOM agar rapi saat dibuka di Excel."""
    df = sessions_to_dataframe(sessions)
    return df.to_csv(index=False).encode("utf-8-sig")


def export_to_excel(sessions: list[StudySession]) -> bytes:
    """Ekspor jadwal ke file Excel (.xlsx) dengan lebar kolom otomatis."""
    df = sessions_to_dataframe(sessions)
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Jadwal Belajar")
        ws = writer.sheets["Jadwal Belajar"]
        for column_cells in ws.columns:
            max_len = max(
                (len(str(cell.value)) for cell in column_cells if cell.value is not None),
                default=10,
            )
            col_letter = column_cells[0].column_letter
            ws.column_dimensions[col_letter].width = min(max_len + 4, 48)
    buffer.seek(0)
    return buffer.getvalue()
