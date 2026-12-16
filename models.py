"""Model data Pydantic dan konstanta domain untuk AI RPS Study Planner."""

from __future__ import annotations

from datetime import date, datetime, time
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator


HARI_INDONESIA: dict[int, str] = {
    0: "Senin",
    1: "Selasa",
    2: "Rabu",
    3: "Kamis",
    4: "Jumat",
    5: "Sabtu",
    6: "Minggu",
}


class WaktuFavorit(str, Enum):
    """Preferensi rentang waktu belajar utama mahasiswa."""

    PAGI = "Pagi (07:00 - 11:00)"
    SIANG = "Siang (12:00 - 15:00)"
    SORE = "Sore (15:30 - 18:30)"
    MALAM = "Malam (19:00 - 22:30)"


WAKTU_FAVORIT_WINDOWS: dict[WaktuFavorit, tuple[time, time]] = {
    WaktuFavorit.PAGI: (time(7, 0), time(11, 0)),
    WaktuFavorit.SIANG: (time(12, 0), time(15, 0)),
    WaktuFavorit.SORE: (time(15, 30), time(18, 30)),
    WaktuFavorit.MALAM: (time(19, 0), time(22, 30)),
}


class MetodeBelajar(str, Enum):
    """Strategi belajar yang memengaruhi struktur blok waktu dan sesi review."""

    POMODORO = "Blok Fokus 50 menit + Istirahat 10 menit"
    SPACED_REVIEW = "Blok Fokus + Sesi Review Berkala"
    DEEP_WORK = "Sesi Mendalam Berkelanjutan"


class PertemuanRPS(BaseModel):
    """Representasi satu minggu pertemuan pada dokumen RPS."""

    minggu: int = Field(..., ge=1, le=16, description="Nomor minggu perkuliahan (1 s.d. 16)")
    topik: str = Field(..., min_length=1, description="Topik atau bahan kajian utama")
    sub_cpmk: str = Field(default="-", description="Sub-CPMK atau capaian pembelajaran")
    bentuk_tugas: str = Field(default="-", description="Bentuk tugas, kuis, praktikum, atau asesmen")
    bobot_penilaian: float = Field(
        default=0.0,
        ge=0.0,
        le=100.0,
        description="Bobot penilaian pertemuan dalam persen (0-100)",
    )
    is_uts: bool = Field(default=False, description="Penanda minggu Ujian Tengah Semester (Minggu 8)")
    is_uas: bool = Field(default=False, description="Penanda minggu Ujian Akhir Semester (Minggu 16)")

    @field_validator("topik", "sub_cpmk", "bentuk_tugas", mode="before")
    @classmethod
    def _clean_text(cls, value: object) -> str:
        if value is None:
            return "-"
        text = str(value).strip()
        return text if text else "-"


class RPSCourse(BaseModel):
    """Data terstruktur hasil ekstraksi dokumen RPS satu mata kuliah."""

    nama_mk: str = Field(..., min_length=1, description="Nama mata kuliah")
    kode_mk: str = Field(default="-", description="Kode mata kuliah")
    sks: int = Field(default=3, ge=1, le=12, description="Jumlah SKS mata kuliah")
    dosen_pengampu: str = Field(default="-", description="Nama dosen pengampu")
    pertemuan: list[PertemuanRPS] = Field(
        default_factory=list,
        description="Daftar pertemuan Minggu ke-1 hingga Minggu ke-16",
    )
    sumber_file: str = Field(default="", description="Nama file sumber RPS")

    @field_validator("nama_mk", "kode_mk", "dosen_pengampu", mode="before")
    @classmethod
    def _clean_header(cls, value: object) -> str:
        if value is None:
            return "-"
        text = str(value).strip()
        return text if text else "-"


class RPSExtractionSchema(BaseModel):
    """Skema khusus untuk Structured Output LLM (tanpa metadata file lokal)."""

    nama_mk: str = Field(..., description="Nama lengkap mata kuliah")
    kode_mk: str = Field(default="-", description="Kode mata kuliah jika tercantum, atau '-'")
    sks: int = Field(default=3, ge=1, le=12, description="Jumlah SKS (integer 1-12)")
    dosen_pengampu: str = Field(default="-", description="Nama dosen pengampu atau '-'")
    pertemuan: list[PertemuanRPS] = Field(
        ...,
        description="Daftar lengkap 16 minggu pertemuan (Minggu 1 hingga Minggu 16)",
    )


class UserPreferences(BaseModel):
    """Konfigurasi semester dan preferensi belajar mandiri mahasiswa."""

    tanggal_mulai: date = Field(..., description="Tanggal mulai perkuliahan (Minggu ke-1)")
    hari_tersedia: list[int] = Field(
        default_factory=lambda: [0, 1, 2, 3, 4, 5],
        description="Indeks hari belajar tersedia (0=Senin .. 6=Minggu)",
    )
    jam_per_hari: dict[int, float] = Field(
        default_factory=lambda: {0: 2.0, 1: 2.0, 2: 2.0, 3: 2.0, 4: 2.0, 5: 4.0, 6: 0.0},
        description="Batas maksimal jam belajar per hari untuk mencegah burnout",
    )
    waktu_favorit: WaktuFavorit = Field(default=WaktuFavorit.MALAM)
    metode_belajar: MetodeBelajar = Field(default=MetodeBelajar.POMODORO)

    @field_validator("hari_tersedia")
    @classmethod
    def _validate_days(cls, days: list[int]) -> list[int]:
        valid = sorted({d for d in days if 0 <= d <= 6})
        if not valid:
            raise ValueError("Pilih minimal 1 hari belajar yang tersedia.")
        return valid


JenisSesi = Literal[
    "Materi Reguler",
    "Review Berkala",
    "Persiapan Intensif UTS",
    "Persiapan Intensif UAS",
]


class StudySession(BaseModel):
    """Satu blok sesi belajar mandiri terjadwal."""

    session_id: str
    tanggal: date
    waktu_mulai: datetime
    waktu_selesai: datetime
    durasi_menit: int = Field(..., gt=0)
    minggu_rps: int = Field(..., ge=1, le=16)
    nama_mk: str
    kode_mk: str
    topik: str
    sub_cpmk: str
    jenis_sesi: JenisSesi
    aktivitas_disarankan: str
    catatan_metode: str
    bobot_penilaian: float = 0.0
    sks: int = 3


class ScheduleWarning(BaseModel):
    """Peringatan kapasitas atau kepadatan jadwal dari mesin penjadwalan."""

    level: Literal["info", "warning", "error"]
    pesan: str


class ScheduleResult(BaseModel):
    """Output lengkap mesin penjadwalan beserta metrik beban belajar."""

    sessions: list[StudySession] = Field(default_factory=list)
    warnings: list[ScheduleWarning] = Field(default_factory=list)
    total_jam_terjadwal: float = 0.0
    total_kapasitas_jam: float = 0.0
    utilisasi_persen: float = 0.0
    sesi_tidak_teralokasi: int = 0
