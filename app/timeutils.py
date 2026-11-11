"""Helper waktu: database menyimpan UTC naive, laporan memakai WITA (UTC+8)."""

from datetime import date, datetime, time, timedelta, timezone

WITA = timezone(timedelta(hours=8))


def now_wita() -> datetime:
    """Waktu sekarang dalam zona WITA (timezone-aware)."""
    return datetime.now(WITA)


def today_wita() -> date:
    return now_wita().date()


def utc_naive(value: datetime) -> datetime:
    """Ubah datetime aware menjadi UTC naive agar konsisten dengan kolom DB."""
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def wita_day_start_utc(day: date) -> datetime:
    """Awal hari WITA dalam representasi UTC naive (batas bawah query)."""
    return utc_naive(datetime.combine(day, time.min, tzinfo=WITA))


def wita_range_utc(start_day: date, end_day_exclusive: date) -> tuple[datetime, datetime]:
    """Rentang [start, end) hari WITA dalam UTC naive."""
    return wita_day_start_utc(start_day), wita_day_start_utc(end_day_exclusive)


def wita_datetime(value: datetime) -> datetime:
    """Ubah datetime UTC naive dari database menjadi datetime WITA."""
    return value.replace(tzinfo=timezone.utc).astimezone(WITA)


def wita_day_of(value: datetime | None) -> date | None:
    """Tanggal WITA dari datetime UTC naive yang tersimpan di database."""
    if value is None:
        return None
    return wita_datetime(value).date()
