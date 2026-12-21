# -*- coding: utf-8 -*-
"""Kode cuaca WMO 4677 → emoji, label ID/EN, dan kategori keparahan.

Satu sumber kebenaran untuk semua provider: Open-Meteo, MET Norway, BMKG
(konversi kode internal BMKG), dan wttr.in semuanya dipetakan ke tabel ini
supaya tampilan konsisten dan bisa dibandingkan antar-model.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class WeatherCode:
    emoji_day: str
    emoji_night: str
    id: str
    en: str
    severity: int  # 0 tenang .. 4 ekstrem


# severity dipakai untuk alert & pemilihan ikon "kondisi terburuk"
WMO: dict[int, WeatherCode] = {
    0: WeatherCode("☀️", "🌙", "Cerah", "Clear sky", 0),
    1: WeatherCode("🌤️", "🌙", "Cerah Berawan", "Mainly clear", 0),
    2: WeatherCode("⛅", "☁️", "Berawan", "Partly cloudy", 0),
    3: WeatherCode("☁️", "☁️", "Mendung", "Overcast", 0),
    45: WeatherCode("🌫️", "🌫️", "Kabut", "Fog", 1),
    48: WeatherCode("🌫️", "🌫️", "Kabut Beku", "Depositing rime fog", 1),
    51: WeatherCode("🌦️", "🌧️", "Gerimis Ringan", "Light drizzle", 1),
    53: WeatherCode("🌦️", "🌧️", "Gerimis Sedang", "Moderate drizzle", 1),
    55: WeatherCode("🌧️", "🌧️", "Gerimis Lebat", "Dense drizzle", 2),
    56: WeatherCode("🌧️", "🌧️", "Gerimis Beku Ringan", "Light freezing drizzle", 2),
    57: WeatherCode("🌧️", "🌧️", "Gerimis Beku Lebat", "Dense freezing drizzle", 3),
    61: WeatherCode("🌦️", "🌧️", "Hujan Ringan", "Slight rain", 1),
    63: WeatherCode("🌧️", "🌧️", "Hujan Sedang", "Moderate rain", 2),
    65: WeatherCode("🌧️", "🌧️", "Hujan Lebat", "Heavy rain", 3),
    66: WeatherCode("🌧️", "🌧️", "Hujan Beku Ringan", "Light freezing rain", 3),
    67: WeatherCode("🌧️", "🌧️", "Hujan Beku Lebat", "Heavy freezing rain", 4),
    71: WeatherCode("🌨️", "🌨️", "Salju Ringan", "Slight snow", 1),
    73: WeatherCode("🌨️", "🌨️", "Salju Sedang", "Moderate snow", 2),
    75: WeatherCode("❄️", "❄️", "Salju Lebat", "Heavy snow", 3),
    77: WeatherCode("🌨️", "🌨️", "Butir Salju", "Snow grains", 1),
    80: WeatherCode("🌦️", "🌧️", "Hujan Lokal Ringan", "Slight rain showers", 1),
    81: WeatherCode("🌧️", "🌧️", "Hujan Lokal Sedang", "Moderate rain showers", 2),
    82: WeatherCode("⛈️", "⛈️", "Hujan Lokal Sangat Lebat", "Violent rain showers", 4),
    85: WeatherCode("🌨️", "🌨️", "Hujan Salju Ringan", "Slight snow showers", 2),
    86: WeatherCode("❄️", "❄️", "Hujan Salju Lebat", "Heavy snow showers", 3),
    95: WeatherCode("⛈️", "⛈️", "Badai Petir", "Thunderstorm", 3),
    96: WeatherCode("⛈️", "⛈️", "Badai Petir + Hujan Es", "Thunderstorm with slight hail", 4),
    99: WeatherCode("⛈️", "⛈️", "Badai Petir + Hujan Es Lebat", "Thunderstorm with heavy hail", 4),
}

UNKNOWN = WeatherCode("🌡️", "🌡️", "Tidak diketahui", "Unknown", 0)


def code_info(code: int | None, lang: str = "id", is_day: bool = True) -> WeatherCode:
    if code is None:
        return UNKNOWN
    info = WMO.get(int(code))
    if info is None:
        return UNKNOWN
    return info


def emoji(code: int | None, is_day: bool = True) -> str:
    info = code_info(code)
    return info.emoji_day if is_day else info.emoji_night


# Emoji yang didukung font DejaVu Sans (default matplotlib). Emoji berwarna
# (🌧️, ⛈️, ⛅, 🌨️, …) tidak punya glyph di DejaVu dan memunculkan peringatan
# "Glyph missing from font" + kotak kosong di grafik PNG.
CHART_EMOJI: dict[int, str] = {
    0: "\u2600",    # ☀
    1: "\u2600",    # ☀
    2: "\u2601",    # ☁
    3: "\u2601",    # ☁
    45: "\u2248",   # ≈ (kabut)
    48: "\u2248",
    51: "\u2602",   # ☂
    53: "\u2602",
    55: "\u2602",
    56: "\u2602",
    57: "\u2602",
    61: "\u2602",
    63: "\u2602",
    65: "\u2602",
    66: "\u2602",
    67: "\u2602",
    71: "\u2744",   # ❄
    73: "\u2744",
    75: "\u2744",
    77: "\u2744",
    80: "\u2602",
    81: "\u2602",
    82: "\u26a1",   # ⚡
    85: "\u2744",
    86: "\u2744",
    95: "\u26a1",
    96: "\u26a1",
    99: "\u26a1",
}


def chart_emoji(code: int | None, is_day: bool = True) -> str:
    """Ikon cuaca yang aman untuk grafik matplotlib (tanpa emoji berwarna)."""
    if code is None:
        return ""
    return CHART_EMOJI.get(int(code), "\u2601" if not is_day else "\u2600")


def label(code: int | None, lang: str = "id") -> str:
    info = code_info(code)
    return info.id if lang == "id" else info.en


def severity(code: int | None) -> int:
    return code_info(code).severity


# ---------------------------------------------------------------- BMKG mapping --
# Kode cuaca BMKG (field `weather` di api.bmkg.go.id) berbeda dari WMO.
# Pemetaan ini hasil pembacaan dokumentasi + deskripsi resmi BMKG.
BMKG_TO_WMO: dict[int, int] = {
    0: 0,     # Cerah
    1: 1,     # Cerah Berawan
    2: 2,     # Berawan
    3: 3,     # Berawan Tebal / Mostly Cloudy
    4: 3,     # Berawan
    5: 45,    # Udara Kabur / Haze
    10: 45,   # Asap
    45: 45,   # Kabut
    60: 61,   # Hujan Ringan
    61: 63,   # Hujan Sedang
    63: 65,   # Hujan Lebat
    80: 80,   # Hujan Lokal
    95: 95,   # Hujan Petir
    97: 95,   # Hujan Petir
}


def bmkg_to_wmo(bmkg_code: int | None) -> int | None:
    if bmkg_code is None:
        return None
    if bmkg_code in BMKG_TO_WMO:
        return BMKG_TO_WMO[bmkg_code]
    # Rentang kode BMKG untuk hujan bertingkat
    if 60 <= bmkg_code <= 69:
        return 61
    if 70 <= bmkg_code <= 79:
        return 71
    if 90 <= bmkg_code <= 99:
        return 95
    return None


# ------------------------------------------------------------------ wttr.in --
# wttr.in memakai deskripsi teks bebas; petakan ke WMO lewat kata kunci.
_WTTR_KEYWORDS: list[tuple[tuple[str, ...], int]] = [
    (("thunder", "petir"), 95),
    (("heavy rain", "hujan lebat"), 65),
    (("moderate rain", "hujan sedang"), 63),
    (("light rain", "hujan ringan"), 61),
    (("patchy rain", "hujan lokal"), 80),
    (("drizzle", "gerimis"), 53),
    (("heavy snow", "salju lebat"), 75),
    (("snow", "salju"), 71),
    (("freezing", "beku"), 66),
    (("fog", "kabut"), 45),
    (("mist",), 45),
    (("overcast", "mendung"), 3),
    (("cloud", "berawan"), 2),
    (("clear", "sunny", "cerah"), 0),
]


def wttr_to_wmo(desc: str | None) -> int:
    if not desc:
        return 2
    d = desc.lower()
    for keywords, code in _WTTR_KEYWORDS:
        if any(k in d for k in keywords):
            return code
    return 2


# ------------------------------------------------------------ MET Norway --
def metno_to_wmo(symbol: str | None) -> int:
    """Konversi simbol MET Norway (mis. 'rainandthunder', 'partlycloudy_day')."""
    if not symbol:
        return 2
    s = symbol.lower().replace("_day", "").replace("_night", "").replace("_polartwilight", "")
    if "thunder" in s:
        return 95
    if "heavyrain" in s:
        return 65
    if "rain" in s:
        return 63 if "light" not in s else 61
    if "drizzle" in s:
        return 53
    if "heavysnow" in s:
        return 75
    if "snow" in s:
        return 71
    if "sleet" in s:
        return 66
    if "fog" in s:
        return 45
    if "cloudy" in s:
        return 3 if "partly" not in s else 2
    if "fair" in s:
        return 1
    if "clear" in s:
        return 0
    return 2
