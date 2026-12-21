# -*- coding: utf-8 -*-
"""Utilitas waktu & tanggal: zona waktu, label hari, fase bulan.

Semua fungsi murni kecuali `now_in` (butuh jam sistem).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

DAY_ID = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
DAY_ID_SHORT = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
DAY_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
DAY_EN_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTH_ID = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]
MONTH_ID_SHORT = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
MONTH_EN_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

COMMON_TZ = [
    "Asia/Jakarta", "Asia/Pontianak", "Asia/Makassar", "Asia/Jayapura",
    "Asia/Singapore", "Asia/Kuala_Lumpur", "Asia/Bangkok", "Asia/Manila",
    "Asia/Tokyo", "Asia/Shanghai", "Asia/Dubai", "Europe/London",
    "Europe/Paris", "America/New_York", "America/Los_Angeles",
    "Australia/Sydney", "UTC",
]

TZ_LABEL = {
    "Asia/Jakarta": "WIB",
    "Asia/Pontianak": "WITA",
    "Asia/Makassar": "WITA",
    "Asia/Jayapura": "WIT",
    "UTC": "UTC",
}


def tz(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "Asia/Jakarta")
    except Exception:  # noqa: BLE001 - nama zona tidak valid
        return ZoneInfo("Asia/Jakarta")


def now_in(name: str | None) -> datetime:
    return datetime.now(tz(name))


def tz_abbrev(name: str | None) -> str:
    if not name:
        return "WIB"
    if name in TZ_LABEL:
        return TZ_LABEL[name]
    try:
        return datetime.now(ZoneInfo(name)).strftime("%Z") or name
    except Exception:  # noqa: BLE001
        return name


def parse_iso(value: str | None, assume_tz: ZoneInfo | None = None) -> Optional[datetime]:
    """Parse ISO string. String NAIVE dianggap berada di `assume_tz` (default
    UTC) — penting karena Open-Meteo `timezone=auto` mengembalikan waktu lokal
    TANPA offset, sedangkan BMKG/MET Norway pakai UTC ber-offset."""
    if not value:
        return None
    raw = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=assume_tz or timezone.utc)
    return dt


def to_local(dt: datetime | str | None, tz_name: str | None) -> Optional[datetime]:
    if dt is None:
        return None
    zi = tz(tz_name)
    if isinstance(dt, str):
        dt = parse_iso(dt, assume_tz=zi)
        if dt is None:
            return None
    try:
        return dt.astimezone(zi)
    except Exception:  # noqa: BLE001
        return dt


def fmt_time(dt: datetime | str | None, tz_name: str | None, with_tz: bool = False) -> str:
    local = to_local(dt, tz_name)
    if local is None:
        return "–"
    out = local.strftime("%H:%M")
    if with_tz:
        out += f" {tz_abbrev(tz_name)}"
    return out


def fmt_datetime(dt: datetime | str | None, tz_name: str | None, lang: str = "id") -> str:
    local = to_local(dt, tz_name)
    if local is None:
        return "–"
    day = DAY_ID[local.weekday()] if lang == "id" else DAY_EN[local.weekday()]
    month = MONTH_ID[local.month - 1] if lang == "id" else MONTH_EN_SHORT[local.month - 1]
    return f"{day}, {local.day} {month} {local.year} · {local.strftime('%H:%M')} {tz_abbrev(tz_name)}"


def fmt_day(date_str: str, lang: str = "id") -> str:
    try:
        d = datetime.strptime(date_str[:10], "%Y-%m-%d")
    except (ValueError, TypeError):
        return date_str or "–"
    return DAY_ID[d.weekday()] if lang == "id" else DAY_EN[d.weekday()]


def fmt_day_short(date_str: str, lang: str = "id") -> str:
    try:
        d = datetime.strptime(date_str[:10], "%Y-%m-%d")
    except (ValueError, TypeError):
        return date_str or "–"
    return DAY_ID_SHORT[d.weekday()] if lang == "id" else DAY_EN_SHORT[d.weekday()]


def fmt_date_short(date_str: str, lang: str = "id") -> str:
    try:
        d = datetime.strptime(date_str[:10], "%Y-%m-%d")
    except (ValueError, TypeError):
        return date_str or "–"
    month = MONTH_ID_SHORT[d.month - 1] if lang == "id" else MONTH_EN_SHORT[d.month - 1]
    return f"{d.day} {month}"


def relative_time(dt: datetime | str | None, lang: str = "id", now: datetime | None = None) -> str:
    """'3 menit lalu', 'in 2 hours'."""
    parsed = parse_iso(dt) if isinstance(dt, str) else dt
    if parsed is None:
        return "–"
    now = now or datetime.now(timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    delta = (parsed - now).total_seconds()
    past = delta < 0
    secs = abs(delta)
    if secs < 60:
        value, unit = int(secs), ("detik", "second")
    elif secs < 3600:
        value, unit = int(secs // 60), ("menit", "minute")
    elif secs < 86400:
        value, unit = int(secs // 3600), ("jam", "hour")
    else:
        value, unit = int(secs // 86400), ("hari", "day")
    if lang == "id":
        suffix = "yang lalu" if past else "lagi"
        return f"{value} {unit[0]} {suffix}"
    suffix = "ago" if past else "from now"
    return f"{value} {unit[1]}{'s' if value != 1 else ''} {suffix}"


def duration_label(seconds: float | None, lang: str = "id") -> str:
    if seconds is None:
        return "–"
    total_min = int(seconds // 60)
    h, m = divmod(total_min, 60)
    if lang == "id":
        return f"{h}j {m}m" if h else f"{m}m"
    return f"{h}h {m}m" if h else f"{m}m"


def moon_phase(date: datetime | None = None, lang: str = "id") -> str:
    """Fase bulan perkiraan (akurasi ±1 hari) via siklus sinodik sederhana."""
    date = date or datetime.now(timezone.utc)
    # Referensi new moon: 2000-01-06 18:14 UTC
    ref = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    days = (date - ref).total_seconds() / 86400
    phase = (days % 29.530588853) / 29.530588853
    names_id = [
        "Bulan Baru", "Bulan Sabit Muda", "Kuartal Pertama", "Bulan Cembung Awal",
        "Bulan Purnama", "Bulan Cembung Akhir", "Kuartal Akhir", "Bulan Sabit Tua",
    ]
    names_en = [
        "New Moon", "Waxing Crescent", "First Quarter", "Waxing Gibbous",
        "Full Moon", "Waning Gibbous", "Last Quarter", "Waning Crescent",
    ]
    idx = int((phase * 8) + 0.5) % 8
    return (names_id if lang == "id" else names_en)[idx]


def daylight_label(seconds: float | None, lang: str = "id") -> str:
    return duration_label(seconds, lang)


def week_ahead(days: int = 7) -> list[str]:
    today = datetime.now().date()
    return [(today + timedelta(days=i)).isoformat() for i in range(days)]


def hour_bucket(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H")
