"""Mesin ekstraksi RPS cerdas menggunakan Google Gemini API & Structured Outputs."""

from __future__ import annotations

import os
from typing import Optional

from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from models import PertemuanRPS, RPSCourse, RPSExtractionSchema


DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
FALLBACK_GEMINI_MODELS = ("gemini-3.5-flash-lite", "gemini-3.5-flash")
MAX_RPS_CHARS = 90_000


class AIEngineError(Exception):
    """Kesalahan umum pada proses ekstraksi berbasis LLM."""


class InvalidAPIKeyError(AIEngineError):
    """API Key Gemini tidak tersedia, kosong, atau ditolak oleh server."""


class AIRateLimitError(AIEngineError):
    """Kuota atau batas kecepatan API Gemini terlampaui."""


class AIExtractionError(AIEngineError):
    """Respons LLM gagal divalidasi menjadi skema RPSCourse."""


_EXTRACTION_SYSTEM_PROMPT = """Anda adalah pakar kurikulum perguruan tinggi Indonesia (Document AI untuk RPS / Rencana Pembelajaran Semester).
Tugas Anda adalah mengekstrak seluruh informasi penting dari teks RPS mentah menjadi data JSON terstruktur yang akurat.

Aturan ekstraksi:
1. Identitas Mata Kuliah:
   - Ambil nama mata kuliah (`nama_mk`), kode mata kuliah (`kode_mk`), jumlah SKS (`sks` sebagai integer), dan dosen pengampu (`dosen_pengampu`).
   - Jika salah satu identitas tidak ditemukan, gunakan '-' untuk teks dan 3 untuk `sks`.
2. Daftar Pertemuan (Minggu 1 hingga Minggu 16):
   - Ekstrak semua pertemuan dari minggu 1 sampai minggu 16.
   - Jika RPS menggabungkan beberapa minggu (misal "Minggu 2-3" atau "Pertemuan 4 & 5"), pecah menjadi entri minggu terpisah agar setiap minggu 1..16 terwakili dengan topik yang relevan.
   - `topik`: ringkas dan jelas (bahan kajian/materi pokok).
   - `sub_cpmk`: capaian pembelajaran khusus minggu tersebut (atau '-' jika tidak tercantum).
   - `bentuk_tugas`: metode asesmen/tugas/kuis/praktikum minggu tersebut (atau '-' jika tidak ada).
   - `bobot_penilaian`: angka persentase bobot penilaian (0.0 - 100.0). Jika RPS hanya mencantumkan bobot per kelompok (misal UTS 30%, UAS 35%, Tugas 35%), distribusikan secara wajar ke minggu terkait atau berikan bobot pada minggu asesmen/UTS/UAS tersebut.
   - Tandai `is_uts = true` pada Minggu ke-8 (atau minggu UTS yang eksplisit), dan `is_uas = true` pada Minggu ke-16 (atau minggu UAS yang eksplisit).
"""


def resolve_api_key(explicit_key: Optional[str] = None) -> str:
    """Ambil Gemini API key dari input pengguna atau environment (.env)."""
    load_dotenv(override=False)
    key = (explicit_key or os.getenv("GEMINI_API_KEY") or "").strip()
    if not key or key == "masukkan_api_key_gemini_anda_di_sini":
        raise InvalidAPIKeyError(
            "GEMINI_API_KEY belum diatur. Isi pada sidebar aplikasi atau file .env."
        )
    return key


def normalize_rps_course(
    extracted: RPSExtractionSchema,
    source_filename: str = "",
) -> RPSCourse:
    """Normalisasi hasil ekstraksi agar lengkap Minggu 1-16 dengan penanda UTS/UAS."""
    by_week: dict[int, PertemuanRPS] = {}
    for item in extracted.pertemuan:
        week = item.minggu
        is_uts = item.is_uts or (week == 8)
        is_uas = item.is_uas or (week == 16)
        by_week[week] = item.model_copy(update={"is_uts": is_uts, "is_uas": is_uas})

    normalized_meetings: list[PertemuanRPS] = []
    for week in range(1, 17):
        if week in by_week:
            normalized_meetings.append(by_week[week])
        else:
            if week == 8:
                normalized_meetings.append(
                    PertemuanRPS(
                        minggu=8,
                        topik="Ujian Tengah Semester (UTS)",
                        sub_cpmk="Evaluasi capaian pembelajaran Minggu 1-7",
                        bentuk_tugas="Ujian Tengah Semester",
                        bobot_penilaian=25.0,
                        is_uts=True,
                        is_uas=False,
                    )
                )
            elif week == 16:
                normalized_meetings.append(
                    PertemuanRPS(
                        minggu=16,
                        topik="Ujian Akhir Semester (UAS)",
                        sub_cpmk="Evaluasi capaian pembelajaran Minggu 9-15",
                        bentuk_tugas="Ujian Akhir Semester",
                        bobot_penilaian=30.0,
                        is_uts=False,
                        is_uas=True,
                    )
                )
            else:
                normalized_meetings.append(
                    PertemuanRPS(
                        minggu=week,
                        topik=f"Pendalaman Materi Minggu {week}",
                        sub_cpmk="-",
                        bentuk_tugas="Belajar mandiri & latihan",
                        bobot_penilaian=0.0,
                        is_uts=False,
                        is_uas=False,
                    )
                )

    return RPSCourse(
        nama_mk=extracted.nama_mk,
        kode_mk=extracted.kode_mk,
        sks=extracted.sks,
        dosen_pengampu=extracted.dosen_pengampu,
        pertemuan=normalized_meetings,
        sumber_file=source_filename,
    )


def extract_rps_with_gemini(
    raw_text: str,
    source_filename: str = "",
    api_key: Optional[str] = None,
    model_name: str = DEFAULT_GEMINI_MODEL,
) -> RPSCourse:
    """Ekstrak RPS mentah menjadi RPSCourse menggunakan Gemini Structured Outputs."""
    resolved_key = resolve_api_key(api_key)
    trimmed_text = raw_text[:MAX_RPS_CHARS]

    client = genai.Client(api_key=resolved_key)
    user_prompt = (
        f"Nama file sumber: {source_filename or 'RPS'}\n\n"
        "Berikut adalah teks hasil ekstraksi dokumen RPS:\n"
        "====================\n"
        f"{trimmed_text}\n"
        "====================\n\n"
        "Ekstrak identitas mata kuliah dan seluruh pertemuan Minggu 1 s.d. 16."
    )

    candidate_models = [model_name] + [m for m in FALLBACK_GEMINI_MODELS if m != model_name]
    response = None
    last_api_error: Exception | None = None

    for candidate in candidate_models:
        try:
            response = client.models.generate_content(
                model=candidate,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=_EXTRACTION_SYSTEM_PROMPT,
                    temperature=0.1,
                    response_mime_type="application/json",
                    response_schema=RPSExtractionSchema,
                ),
            )
            break
        except genai_errors.APIError as exc:
            status = getattr(exc, "code", None)
            msg = str(exc)
            upper_msg = msg.upper()
            if status in (401, 403) or "API_KEY_INVALID" in upper_msg or "API KEY" in upper_msg:
                raise InvalidAPIKeyError(
                    "API Key Gemini tidak valid atau tidak memiliki izin akses."
                ) from exc
            if status == 429 or "RESOURCE_EXHAUSTED" in upper_msg or "QUOTA" in upper_msg:
                raise AIRateLimitError(
                    "Batas kuota / rate limit Gemini API terlampaui. Coba lagi beberapa saat lagi."
                ) from exc
            last_api_error = exc
            if status in (404, 503) or "UNAVAILABLE" in upper_msg or "NOT_FOUND" in upper_msg:
                continue
            raise AIExtractionError(f"Kesalahan komunikasi dengan Gemini API: {msg}") from exc
        except Exception as exc:
            raise AIExtractionError(
                f"Gagal menghubungi layanan Gemini AI untuk '{source_filename}': {exc}"
            ) from exc

    if response is None:
        raise AIExtractionError(
            f"Seluruh model Gemini ({', '.join(candidate_models)}) gagal merespons: {last_api_error}"
        )

    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, RPSExtractionSchema):
        return normalize_rps_course(parsed, source_filename=source_filename)

    raw_json = (getattr(response, "text", None) or "").strip()
    if not raw_json:
        raise AIExtractionError(
            f"Gemini mengembalikan respons kosong saat memproses '{source_filename}'."
        )

    try:
        validated = RPSExtractionSchema.model_validate_json(raw_json)
    except Exception as exc:
        raise AIExtractionError(
            f"Format JSON dari Gemini tidak sesuai skema RPS pada '{source_filename}': {exc}"
        ) from exc

    return normalize_rps_course(validated, source_filename=source_filename)


def create_sample_rps_course() -> RPSCourse:
    """Membuat contoh data RPS terstruktur untuk pengujian cepat antarmuka."""
    sample_topics = [
        (1, "Pengantar & Arsitektur Sistem Cerdas", "Memahami konsep dasar AI & agent", "Kuis diagnostik", 2.0),
        (2, "Pencarian Heuristik & State Space", "Menerapkan BFS, DFS, dan A*", "Latihan algoritma", 3.0),
        (3, "Representasi Pengetahuan & Logika", "Menyusun basis pengetahuan proposisional", "Tugas terstruktur 1", 4.0),
        (4, "Ketidakpastian & Teorema Bayes", "Menghitung probabilitas bersyarat", "Studi kasus probabilistik", 4.0),
        (5, "Supervised Learning: Regresi & Klasifikasi", "Membangun model prediksi dasar", "Praktikum Python 1", 5.0),
        (6, "Evaluasi Model & Cross-Validation", "Menganalisis metrik akurasi, presisi, recall", "Praktikum Python 2", 5.0),
        (7, "Decision Tree & Ensemble Learning", "Mengimplementasikan Random Forest", "Tugas proyek mini", 7.0),
        (8, "Ujian Tengah Semester (UTS)", "Evaluasi komprehensif Minggu 1-7", "Ujian Tertulis UTS", 25.0),
        (9, "Unsupervised Learning & Clustering", "Menerapkan K-Means dan DBSCAN", "Praktikum klastering", 4.0),
        (10, "Reduksi Dimensi & PCA", "Menyederhanakan fitur berdimensi tinggi", "Latihan soal", 3.0),
        (11, "Pengantar Jaringan Saraf Tiruan", "Memahami arsitektur MLP dan backpropagation", "Tugas terstruktur 2", 5.0),
        (12, "Deep Learning untuk Visi Komputer (CNN)", "Merancang arsitektur konvolusi dasar", "Praktikum CNN", 5.0),
        (13, "Natural Language Processing & Transformer", "Memahami mekanisme attention & LLM", "Review paper", 4.0),
        (14, "Etika AI, Bias, dan Keamanan Model", "Mengevaluasi dampak etis sistem AI", "Diskusi & makalah", 4.0),
        (15, "Presentasi Proyek Akhir & Integrasi", "Menyajikan prototipe solusi AI", "Presentasi kelompok", 5.0),
        (16, "Ujian Akhir Semester (UAS)", "Evaluasi komprehensif Minggu 9-15", "Ujian Akhir / Demo Proyek", 30.0),
    ]
    pertemuan = [
        PertemuanRPS(
            minggu=w,
            topik=topik,
            sub_cpmk=cpmk,
            bentuk_tugas=tugas,
            bobot_penilaian=bobot,
            is_uts=(w == 8),
            is_uas=(w == 16),
        )
        for w, topik, cpmk, tugas, bobot in sample_topics
    ]
    return RPSCourse(
        nama_mk="Kecerdasan Buatan Terapan",
        kode_mk="IF3042",
        sks=3,
        dosen_pengampu="Dr. Eng. Ratna Sari, M.Kom.",
        pertemuan=pertemuan,
        sumber_file="Contoh_RPS_IF3042.pdf",
    )
