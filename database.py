"""Lapisan persistensi SQLite lokal untuk menyimpan RPS, riwayat jadwal, dan progres belajar."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator

from models import RPSCourse, ScheduleResult, UserPreferences


DEFAULT_DB_PATH = Path(__file__).resolve().parent / "rps_planner.db"


@dataclass(frozen=True)
class SavedCourseRecord:
    """Ringkasan metadata RPS yang tersimpan di SQLite."""

    id: int
    kode_mk: str
    nama_mk: str
    sks: int
    dosen_pengampu: str
    sumber_file: str
    updated_at: str


@dataclass(frozen=True)
class SavedPlanRecord:
    """Ringkasan riwayat jadwal belajar yang tersimpan di SQLite."""

    id: int
    title: str
    tanggal_mulai: str
    total_sessions: int
    completed_sessions: int
    total_jam: float
    created_at: str


@contextmanager
def _connect(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    path = Path(db_path if db_path is not None else DEFAULT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str | None = None) -> None:
    """Inisialisasi tabel SQLite jika belum tersedia."""
    with _connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kode_mk TEXT NOT NULL,
                nama_mk TEXT NOT NULL,
                sks INTEGER NOT NULL,
                dosen_pengampu TEXT NOT NULL,
                sumber_file TEXT NOT NULL DEFAULT '',
                rps_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(kode_mk, nama_mk)
            );

            CREATE TABLE IF NOT EXISTS study_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                tanggal_mulai TEXT NOT NULL,
                preferences_json TEXT NOT NULL,
                schedule_json TEXT NOT NULL,
                total_sessions INTEGER NOT NULL,
                total_jam REAL NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS session_progress (
                plan_id INTEGER NOT NULL,
                session_id TEXT NOT NULL,
                is_completed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (plan_id, session_id),
                FOREIGN KEY (plan_id) REFERENCES study_plans(id) ON DELETE CASCADE
            );
            """
        )


def save_course(course: RPSCourse, db_path: Path | str | None = None) -> int:
    """Simpan atau perbarui data RPS mata kuliah ke database (upsert by kode_mk & nama_mk)."""
    init_db(db_path)
    now = datetime.now().isoformat(timespec="seconds")
    payload = course.model_dump_json()

    with _connect(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM courses WHERE kode_mk = ? AND nama_mk = ?",
            (course.kode_mk, course.nama_mk),
        ).fetchone()

        if existing is not None:
            course_id = int(existing["id"])
            conn.execute(
                """
                UPDATE courses
                SET sks = ?, dosen_pengampu = ?, sumber_file = ?, rps_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (course.sks, course.dosen_pengampu, course.sumber_file, payload, now, course_id),
            )
            return course_id

        cur = conn.execute(
            """
            INSERT INTO courses (kode_mk, nama_mk, sks, dosen_pengampu, sumber_file, rps_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                course.kode_mk,
                course.nama_mk,
                course.sks,
                course.dosen_pengampu,
                course.sumber_file,
                payload,
                now,
                now,
            ),
        )
        return int(cur.lastrowid)


def list_saved_courses(db_path: Path | str | None = None) -> list[SavedCourseRecord]:
    """Ambil daftar seluruh RPS tersimpan urut dari yang terbaru diperbarui."""
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, kode_mk, nama_mk, sks, dosen_pengampu, sumber_file, updated_at
            FROM courses
            ORDER BY updated_at DESC, id DESC
            """
        ).fetchall()

    return [
        SavedCourseRecord(
            id=int(r["id"]),
            kode_mk=str(r["kode_mk"]),
            nama_mk=str(r["nama_mk"]),
            sks=int(r["sks"]),
            dosen_pengampu=str(r["dosen_pengampu"]),
            sumber_file=str(r["sumber_file"]),
            updated_at=str(r["updated_at"]),
        )
        for r in rows
    ]


def get_saved_courses_by_ids(
    course_ids: list[int],
    db_path: Path | str | None = None,
) -> list[RPSCourse]:
    """Muat daftar RPSCourse lengkap berdasarkan ID dari database."""
    if not course_ids:
        return []
    init_db(db_path)
    placeholders = ",".join("?" for _ in course_ids)
    with _connect(db_path) as conn:
        rows = conn.execute(
            f"SELECT rps_json FROM courses WHERE id IN ({placeholders}) ORDER BY id ASC",
            tuple(course_ids),
        ).fetchall()

    return [RPSCourse.model_validate_json(r["rps_json"]) for r in rows]


def delete_saved_course(course_id: int, db_path: Path | str | None = None) -> bool:
    """Hapus satu RPS tersimpan berdasarkan ID."""
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM courses WHERE id = ?", (course_id,))
        return cur.rowcount > 0


def save_study_plan(
    title: str,
    preferences: UserPreferences,
    result: ScheduleResult,
    db_path: Path | str | None = None,
) -> int:
    """Simpan riwayat rencana jadwal belajar ke database."""
    init_db(db_path)
    now = datetime.now().isoformat(timespec="seconds")
    clean_title = title.strip() or f"Jadwal Belajar ({preferences.tanggal_mulai.isoformat()})"

    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO study_plans (
                title, tanggal_mulai, preferences_json, schedule_json,
                total_sessions, total_jam, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                clean_title,
                preferences.tanggal_mulai.isoformat(),
                preferences.model_dump_json(),
                result.model_dump_json(),
                len(result.sessions),
                float(result.total_jam_terjadwal),
                now,
            ),
        )
        return int(cur.lastrowid)


def list_saved_plans(db_path: Path | str | None = None) -> list[SavedPlanRecord]:
    """Ambil daftar riwayat jadwal belajar beserta jumlah sesi yang sudah selesai."""
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                p.id,
                p.title,
                p.tanggal_mulai,
                p.total_sessions,
                p.total_jam,
                p.created_at,
                COALESCE(SUM(CASE WHEN sp.is_completed = 1 THEN 1 ELSE 0 END), 0) AS completed_sessions
            FROM study_plans p
            LEFT JOIN session_progress sp ON sp.plan_id = p.id
            GROUP BY p.id
            ORDER BY p.created_at DESC, p.id DESC
            """
        ).fetchall()

    return [
        SavedPlanRecord(
            id=int(r["id"]),
            title=str(r["title"]),
            tanggal_mulai=str(r["tanggal_mulai"]),
            total_sessions=int(r["total_sessions"]),
            completed_sessions=int(r["completed_sessions"]),
            total_jam=float(r["total_jam"]),
            created_at=str(r["created_at"]),
        )
        for r in rows
    ]


def get_saved_plan(
    plan_id: int,
    db_path: Path | str | None = None,
) -> tuple[str, UserPreferences, ScheduleResult] | None:
    """Muat judul, preferensi, dan ScheduleResult lengkap dari riwayat jadwal."""
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT title, preferences_json, schedule_json FROM study_plans WHERE id = ?",
            (plan_id,),
        ).fetchone()
    if row is None:
        return None
    prefs = UserPreferences.model_validate_json(row["preferences_json"])
    result = ScheduleResult.model_validate_json(row["schedule_json"])
    return str(row["title"]), prefs, result


def delete_saved_plan(plan_id: int, db_path: Path | str | None = None) -> bool:
    """Hapus riwayat jadwal belajar beserta progres sesinya."""
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM study_plans WHERE id = ?", (plan_id,))
        return cur.rowcount > 0


def set_session_completion(
    plan_id: int,
    session_id: str,
    completed: bool,
    db_path: Path | str | None = None,
) -> None:
    """Tandai status selesai/belum pada satu sesi belajar dalam jadwal tersimpan."""
    init_db(db_path)
    now = datetime.now().isoformat(timespec="seconds")
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO session_progress (plan_id, session_id, is_completed, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(plan_id, session_id) DO UPDATE SET
                is_completed = excluded.is_completed,
                updated_at = excluded.updated_at
            """,
            (plan_id, session_id, 1 if completed else 0, now),
        )


def get_plan_completion_map(
    plan_id: int,
    db_path: Path | str | None = None,
) -> dict[str, bool]:
    """Ambil peta status selesai (`session_id -> bool`) untuk satu rencana belajar."""
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT session_id, is_completed FROM session_progress WHERE plan_id = ?",
            (plan_id,),
        ).fetchall()
    return {str(r["session_id"]): bool(r["is_completed"]) for r in rows}
