"""Mesin penyusunan jadwal belajar mandiri proporsional & anti-burnout."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from models import (
    HARI_INDONESIA,
    JenisSesi,
    MetodeBelajar,
    PertemuanRPS,
    RPSCourse,
    ScheduleResult,
    ScheduleWarning,
    StudySession,
    UserPreferences,
    WAKTU_FAVORIT_WINDOWS,
)


@dataclass
class _StudyTask:
    """Unit tugas internal sebelum dialokasikan ke slot tanggal & jam."""

    course: RPSCourse
    pertemuan: PertemuanRPS
    jenis_sesi: JenisSesi
    topik: str
    sub_cpmk: str
    aktivitas: str
    durasi_menit: int
    window_start: date
    window_end: date
    priority: int  # Nilai lebih kecil = prioritas penempatan lebih tinggi


def _round_to_15(minutes: float, minimum: int = 45) -> int:
    """Bulatkan durasi ke kelipatan 15 menit terdekat dengan batas bawah aman."""
    rounded = int(round(minutes / 15.0) * 15)
    return max(minimum, rounded)


def _suggest_activity(pertemuan: PertemuanRPS, jenis_sesi: JenisSesi) -> str:
    """Hasilkan saran aktivitas belajar konkret sesuai konteks pertemuan."""
    if jenis_sesi == "Persiapan Intensif UTS":
        return (
            "Review intensif rangkuman Minggu 1-7, kerjakan bank soal UTS, "
            "dan uji pemahaman tiap Sub-CPMK."
        )
    if jenis_sesi == "Persiapan Intensif UAS":
        return (
            "Review intensif materi pasca-UTS, latihan studi kasus komprehensif, "
            "dan finalisasi persiapan UAS."
        )
    if jenis_sesi == "Review Berkala":
        return (
            f"Sesi active recall & pengulangan berkala untuk '{pertemuan.topik}' "
            "dengan membuat ringkasan singkat tanpa melihat catatan."
        )

    tugas_lower = pertemuan.bentuk_tugas.lower()
    if any(k in tugas_lower for k in ("praktikum", "lab", "coding", "proyek", "project", "demo")):
        return (
            f"Implementasi praktik / pengerjaan draf '{pertemuan.bentuk_tugas}' "
            f"terkait {pertemuan.topik}."
        )
    if any(k in tugas_lower for k in ("kuis", "quiz", "tes", "latihan", "ujian")):
        return (
            f"Pelajari konsep inti '{pertemuan.topik}', lalu kerjakan latihan soal "
            f"berbatas waktu sebagai persiapan {pertemuan.bentuk_tugas}."
        )
    if any(k in tugas_lower for k in ("makalah", "paper", "presentasi", "diskusi", "studi kasus")):
        return (
            f"Riset referensi '{pertemuan.topik}', susun kerangka/draf tugas "
            f"({pertemuan.bentuk_tugas}), dan catat poin penting."
        )

    return (
        f"Baca bahan kajian '{pertemuan.topik}', buat catatan ringkas untuk "
        f"Sub-CPMK, dan tandai bagian yang perlu didiskusikan."
    )


def _format_method_note(durasi_menit: int, metode: MetodeBelajar) -> str:
    """Susun panduan eksekusi metode belajar sesuai durasi sesi."""
    if metode == MetodeBelajar.POMODORO:
        cycles = max(1, durasi_menit // 60)
        rem = durasi_menit % 60
        note = f"{cycles} siklus × (50m fokus + 10m istirahat)"
        if rem >= 25:
            note += f" + {rem}m penguatan"
        return note
    if metode == MetodeBelajar.SPACED_REVIEW:
        return "70% pendalaman materi + 30% active recall & catatan ringkas"
    return "Blok deep work fokus penuh tanpa distraksi (jeda singkat di tengah sesi)"


def _compute_weekly_minutes(course: RPSCourse, pertemuan: PertemuanRPS) -> int:
    """Hitung durasi belajar mingguan secara proporsional terhadap SKS & bobot penilaian."""
    base_minutes = max(45, course.sks * 30)
    bobot_multiplier = 1.0 + min(1.5, pertemuan.bobot_penilaian / 20.0)
    raw_minutes = base_minutes * bobot_multiplier
    return _round_to_15(raw_minutes, minimum=45)


def _split_duration_into_blocks(total_minutes: int, max_block: int = 120) -> list[int]:
    """Pecah durasi panjang menjadi beberapa blok agar realistis dan tidak melelahkan."""
    if total_minutes <= max_block:
        return [total_minutes]
    num_blocks = (total_minutes + max_block - 1) // max_block
    base = _round_to_15(total_minutes / num_blocks, minimum=45)
    blocks = [base] * (num_blocks - 1)
    remainder = max(45, _round_to_15(total_minutes - sum(blocks), minimum=45))
    blocks.append(remainder)
    return blocks


def _daily_capacity_minutes(target_date: date, preferences: UserPreferences) -> int:
    """Kapasitas belajar maksimal pada tanggal tertentu (anti-burnout constraint)."""
    wd = target_date.weekday()
    if wd not in preferences.hari_tersedia:
        return 0
    hours = max(0.0, float(preferences.jam_per_hari.get(wd, 0.0)))
    return int(round(hours * 60))


def _build_study_tasks(courses: list[RPSCourse], preferences: UserPreferences) -> list[_StudyTask]:
    """Konversi seluruh pertemuan mata kuliah menjadi daftar tugas belajar terprioritas."""
    tasks: list[_StudyTask] = []
    start_date = preferences.tanggal_mulai

    for course in courses:
        for pertemuan in sorted(course.pertemuan, key=lambda p: p.minggu):
            week_start = start_date + timedelta(days=(pertemuan.minggu - 1) * 7)
            week_end = week_start + timedelta(days=6)

            # 1. Sesi Persiapan & Review Intensif H-7 sebelum UTS & UAS
            if pertemuan.is_uts or pertemuan.is_uas:
                prep_type: JenisSesi = (
                    "Persiapan Intensif UTS" if pertemuan.is_uts else "Persiapan Intensif UAS"
                )
                h7_start = week_start - timedelta(days=7)
                h7_end = week_start - timedelta(days=1)
                prep_total = _round_to_15(max(90, course.sks * 45), minimum=90)
                for idx, block_min in enumerate(_split_duration_into_blocks(prep_total, max_block=90), start=1):
                    tasks.append(
                        _StudyTask(
                            course=course,
                            pertemuan=pertemuan,
                            jenis_sesi=prep_type,
                            topik=f"{prep_type} (Bagian {idx}) - {course.nama_mk}",
                            sub_cpmk=pertemuan.sub_cpmk,
                            aktivitas=_suggest_activity(pertemuan, prep_type),
                            durasi_menit=block_min,
                            window_start=h7_start,
                            window_end=h7_end,
                            priority=1,  # Prioritas tertinggi agar H-7 terlindungi
                        )
                    )
                continue

            # 2. Sesi Materi Reguler Mingguan (proporsional terhadap SKS & bobot)
            weekly_minutes = _compute_weekly_minutes(course, pertemuan)
            blocks = _split_duration_into_blocks(weekly_minutes, max_block=120)
            for idx, block_min in enumerate(blocks, start=1):
                suffix = f" (Sesi {idx}/{len(blocks)})" if len(blocks) > 1 else ""
                tasks.append(
                    _StudyTask(
                        course=course,
                        pertemuan=pertemuan,
                        jenis_sesi="Materi Reguler",
                        topik=f"{pertemuan.topik}{suffix}",
                        sub_cpmk=pertemuan.sub_cpmk,
                        aktivitas=_suggest_activity(pertemuan, "Materi Reguler"),
                        durasi_menit=block_min,
                        window_start=week_start,
                        window_end=week_end,
                        priority=2 if pertemuan.bobot_penilaian >= 5.0 else 3,
                    )
                )

            # 3. Tambahan sesi Review Berkala jika metode SPACED_REVIEW dipilih
            if preferences.metode_belajar == MetodeBelajar.SPACED_REVIEW and pertemuan.minggu in (4, 12):
                review_start = week_start + timedelta(days=2)
                review_end = week_end + timedelta(days=3)
                tasks.append(
                    _StudyTask(
                        course=course,
                        pertemuan=pertemuan,
                        jenis_sesi="Review Berkala",
                        topik=f"Review Berkala: {pertemuan.topik}",
                        sub_cpmk=pertemuan.sub_cpmk,
                        aktivitas=_suggest_activity(pertemuan, "Review Berkala"),
                        durasi_menit=45,
                        window_start=review_start,
                        window_end=review_end,
                        priority=4,
                    )
                )

    return sorted(
        tasks,
        key=lambda t: (t.priority, t.window_start, -t.pertemuan.bobot_penilaian, -t.course.sks),
    )


def generate_study_schedule(
    courses: list[RPSCourse],
    preferences: UserPreferences,
) -> ScheduleResult:
    """Susun jadwal belajar mandiri yang proporsional dan mematuhi batas anti-burnout."""
    if not courses:
        return ScheduleResult(
            warnings=[ScheduleWarning(level="warning", pesan="Belum ada data RPS untuk dijadwalkan.")]
        )

    semester_start = preferences.tanggal_mulai - timedelta(days=7)
    semester_end = preferences.tanggal_mulai + timedelta(days=16 * 7 - 1)

    # Hitung kapasitas total sepanjang 16 minggu aktif (+ H-7 UTS/UAS)
    active_start = preferences.tanggal_mulai
    total_capacity_minutes = 0
    cursor = active_start
    while cursor <= semester_end:
        total_capacity_minutes += _daily_capacity_minutes(cursor, preferences)
        cursor += timedelta(days=1)

    if total_capacity_minutes == 0:
        return ScheduleResult(
            warnings=[
                ScheduleWarning(
                    level="error",
                    pesan=(
                        "Total jam belajar yang tersedia adalah 0 jam. "
                        "Tambahkan durasi jam belajar pada hari yang dipilih."
                    ),
                )
            ]
        )

    tasks = _build_study_tasks(courses, preferences)
    used_minutes: dict[date, int] = {}
    sessions: list[StudySession] = []
    unscheduled_count = 0
    delayed_count = 0

    window_start_time, _ = WAKTU_FAVORIT_WINDOWS[preferences.waktu_favorit]

    def _try_place_on_candidates(task: _StudyTask, candidates: list[date]) -> date | None:
        # Pilih hari dengan sisa kapasitas terbanyak terlebih dahulu untuk meratakan beban (anti-burnout)
        ranked = sorted(
            candidates,
            key=lambda d: (
                used_minutes.get(d, 0),  # Utamakan hari yang masih lebih kosong
                d,
            ),
        )
        for day in ranked:
            cap = _daily_capacity_minutes(day, preferences)
            used = used_minutes.get(day, 0)
            if cap - used >= task.durasi_menit:
                return day
        return None

    for idx, task in enumerate(tasks, start=1):
        # Kandidat utama dalam jendela target
        primary_days: list[date] = []
        d = task.window_start
        while d <= task.window_end:
            if _daily_capacity_minutes(d, preferences) > 0:
                primary_days.append(d)
            d += timedelta(days=1)

        chosen_day = _try_place_on_candidates(task, primary_days)

        # Fallback: perluas hingga +7 hari setelah window_end (tanpa melanggar batas harian)
        if chosen_day is None:
            overflow_days: list[date] = []
            ext_start = max(semester_start, task.window_end + timedelta(days=1))
            ext_end = min(semester_end + timedelta(days=7), task.window_end + timedelta(days=7))
            d_ext = ext_start
            while d_ext <= ext_end:
                if _daily_capacity_minutes(d_ext, preferences) > 0:
                    overflow_days.append(d_ext)
                d_ext += timedelta(days=1)
            chosen_day = _try_place_on_candidates(task, overflow_days)
            if chosen_day is not None:
                delayed_count += 1

        if chosen_day is None:
            unscheduled_count += 1
            continue

        prev_used = used_minutes.get(chosen_day, 0)
        start_dt = datetime.combine(chosen_day, window_start_time) + timedelta(minutes=prev_used)
        end_dt = start_dt + timedelta(minutes=task.durasi_menit)
        used_minutes[chosen_day] = prev_used + task.durasi_menit

        sessions.append(
            StudySession(
                session_id=f"SES-{idx:04d}",
                tanggal=chosen_day,
                waktu_mulai=start_dt,
                waktu_selesai=end_dt,
                durasi_menit=task.durasi_menit,
                minggu_rps=task.pertemuan.minggu,
                nama_mk=task.course.nama_mk,
                kode_mk=task.course.kode_mk,
                topik=task.topik,
                sub_cpmk=task.sub_cpmk,
                jenis_sesi=task.jenis_sesi,
                aktivitas_disarankan=task.aktivitas,
                catatan_metode=_format_method_note(task.durasi_menit, preferences.metode_belajar),
                bobot_penilaian=task.pertemuan.bobot_penilaian,
                sks=task.course.sks,
            )
        )

    sessions.sort(key=lambda s: (s.waktu_mulai, s.nama_mk))

    total_scheduled_minutes = sum(s.durasi_menit for s in sessions)
    total_jam_terjadwal = round(total_scheduled_minutes / 60.0, 2)
    total_kapasitas_jam = round(total_capacity_minutes / 60.0, 2)
    utilisasi = round((total_scheduled_minutes / total_capacity_minutes) * 100.0, 1)

    warnings: list[ScheduleWarning] = []
    if unscheduled_count > 0:
        warnings.append(
            ScheduleWarning(
                level="error",
                pesan=(
                    f"Jadwal terlalu padat: {unscheduled_count} sesi belajar tidak dapat dimuat "
                    "tanpa melanggar batas jam harian anti-burnout. Tambahkan hari belajar atau "
                    "naikkan durasi jam per hari."
                ),
            )
        )
    if delayed_count > 0:
        warnings.append(
            ScheduleWarning(
                level="warning",
                pesan=(
                    f"{delayed_count} sesi digeser ke hari tersedia berikutnya di luar minggu "
                    "target karena slot minggu tersebut sudah mencapai batas harian."
                ),
            )
        )
    if utilisasi >= 85.0 and unscheduled_count == 0:
        warnings.append(
            ScheduleWarning(
                level="warning",
                pesan=(
                    f"Utilisasi waktu belajar mencapai {utilisasi}% dari total kapasitas semester. "
                    "Pertimbangkan menyisakan ruang cadangan untuk tugas mendadak."
                ),
            )
        )
    elif unscheduled_count == 0 and delayed_count == 0:
        warnings.append(
            ScheduleWarning(
                level="info",
                pesan=(
                    f"Seluruh {len(sessions)} sesi belajar berhasil dijadwalkan seimbang "
                    f"(utilisasi {utilisasi}% dari kapasitas, termasuk persiapan H-7 UTS & UAS)."
                ),
            )
        )

    # Ringkas distribusi hari aktif
    active_days_names = ", ".join(HARI_INDONESIA[d] for d in preferences.hari_tersedia)
    if active_days_names:
        warnings.append(
            ScheduleWarning(
                level="info",
                pesan=f"Hari belajar aktif: {active_days_names} | Preferensi: {preferences.waktu_favorit.value}.",
            )
        )

    return ScheduleResult(
        sessions=sessions,
        warnings=warnings,
        total_jam_terjadwal=total_jam_terjadwal,
        total_kapasitas_jam=total_kapasitas_jam,
        utilisasi_persen=utilisasi,
        sesi_tidak_teralokasi=unscheduled_count,
    )
