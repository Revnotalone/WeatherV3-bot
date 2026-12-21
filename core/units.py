# -*- coding: utf-8 -*-
"""Konversi & format satuan. Semua murni, mudah dites."""
from __future__ import annotations


def c_to_f(c: float) -> float:
    return c * 9 / 5 + 32


def f_to_c(f: float) -> float:
    return (f - 32) * 5 / 9


def kmh_to_ms(v: float) -> float:
    return v / 3.6


def ms_to_kmh(v: float) -> float:
    return v * 3.6


def kmh_to_knots(v: float) -> float:
    return v / 1.852


def km_to_miles(v: float) -> float:
    return v * 0.621371


def mm_to_inch(v: float) -> float:
    return v / 25.4


def fmt_temp(c: float | None, unit: str = "c", decimals: int = 0) -> str:
    if c is None:
        return "–"
    if unit == "f":
        return f"{c_to_f(c):.{decimals}f}°F"
    return f"{c:.{decimals}f}°C"


def fmt_temp_val(c: float | None, unit: str = "c", decimals: int = 0) -> str:
    """Tanpa simbol satuan (untuk label sumbu grafik)."""
    if c is None:
        return "–"
    if unit == "f":
        return f"{c_to_f(c):.{decimals}f}"
    return f"{c:.{decimals}f}"


def fmt_wind(kmh: float | None, unit: str = "kmh") -> str:
    if kmh is None:
        return "–"
    if unit == "ms":
        return f"{kmh_to_ms(kmh):.1f} m/s"
    if unit == "knots":
        return f"{kmh_to_knots(kmh):.0f} kn"
    return f"{kmh:.0f} km/h"


def fmt_rain(mm: float | None, unit: str = "mm") -> str:
    if mm is None:
        return "–"
    if unit == "inch":
        return f'{mm_to_inch(mm):.2f}"'
    return f"{mm:.1f} mm"


def fmt_distance(km: float | None, unit: str = "km") -> str:
    if km is None:
        return "–"
    if unit == "miles":
        return f"{km_to_miles(km):.0f} mi"
    return f"{km:.0f} km"


def fmt_visibility(meters: float | None, unit: str = "km") -> str:
    if meters is None:
        return "–"
    km = meters / 1000
    if unit == "miles":
        return f"{km_to_miles(km):.1f} mi"
    if km >= 10:
        return f"{km:.0f} km"
    return f"{km:.1f} km"


def fmt_pressure(hpa: float | None) -> str:
    if hpa is None:
        return "–"
    return f"{hpa:.0f} hPa"


def fmt_percent(v: float | None) -> str:
    if v is None:
        return "–"
    return f"{v:.0f}%"


def uv_label(uv: float | None, lang: str = "id") -> str:
    if uv is None:
        return "–"
    if uv < 3:
        return "Rendah" if lang == "id" else "Low"
    if uv < 6:
        return "Sedang" if lang == "id" else "Moderate"
    if uv < 8:
        return "Tinggi" if lang == "id" else "High"
    if uv < 11:
        return "Sangat Tinggi" if lang == "id" else "Very High"
    return "Ekstrem" if lang == "id" else "Extreme"


def aqi_category(aqi: float | None, standard: str = "us") -> tuple[str, str, str, str]:
    """Return (label_id, label_en, emoji, advice_id, ) — dipisah advicenya.

    Standar US EPA (us_aqi) dan European (european_aqi) punya ambang berbeda.
    """
    if aqi is None:
        return ("Tidak tersedia", "Unavailable", "⚪", "")
    v = float(aqi)
    if standard == "eu":
        bands = [
            (20, "Baik", "Good", "🟢"),
            (40, "Cukup Baik", "Fair", "🟡"),
            (60, "Sedang", "Moderate", "🟠"),
            (80, "Buruk", "Poor", "🔴"),
            (100, "Sangat Buruk", "Very Poor", "🟣"),
            (10_000, "Ekstrem", "Extremely Poor", "🟤"),
        ]
    else:
        bands = [
            (50, "Baik", "Good", "🟢"),
            (100, "Sedang", "Moderate", "🟡"),
            (150, "Tidak Sehat (Sensitif)", "Unhealthy for Sensitive", "🟠"),
            (200, "Tidak Sehat", "Unhealthy", "🔴"),
            (300, "Sangat Tidak Sehat", "Very Unhealthy", "🟣"),
            (10_000, "Berbahaya", "Hazardous", "🟤"),
        ]
    for upper, id_label, en_label, icon in bands:
        if v <= upper:
            return (id_label, en_label, icon, "")
    return ("Berbahaya", "Hazardous", "🟤", "")


AQI_ADVICE = {
    "id": {
        "Baik": "Kualitas udara baik, aman untuk aktivitas luar ruangan.",
        "Cukup Baik": "Kualitas udara cukup baik, nikmati aktivitas luar ruangan.",
        "Sedang": "Kelompok sensitif sebaiknya kurangi aktivitas berat di luar.",
        "Tidak Sehat (Sensitif)": "Anak, lansia, dan penderita asma sebaiknya batasi aktivitas luar.",
        "Tidak Sehat": "Kurangi aktivitas luar ruangan; gunakan masker bila keluar.",
        "Sangat Tidak Sehat": "Hindari aktivitas luar ruangan; tutup jendela, pakai penyaring udara.",
        "Berbahaya": "Darurat kesehatan: tetap di dalam ruangan, gunakan masker N95.",
        "Buruk": "Kurangi aktivitas luar ruangan, terutama kelompok sensitif.",
        "Sangat Buruk": "Hindari aktivitas luar ruangan.",
        "Ekstrem": "Darurat: tetap di dalam ruangan.",
    },
    "en": {
        "Good": "Air quality is good; safe for outdoor activity.",
        "Fair": "Air quality is fair; enjoy outdoor activity.",
        "Moderate": "Sensitive groups should reduce strenuous outdoor activity.",
        "Unhealthy for Sensitive": "Children, elderly, and asthma sufferers should limit outdoor activity.",
        "Unhealthy": "Reduce outdoor activity; wear a mask if going out.",
        "Very Unhealthy": "Avoid outdoor activity; keep windows closed, use an air purifier.",
        "Hazardous": "Health emergency: stay indoors, wear an N95 mask.",
        "Poor": "Reduce outdoor activity, especially sensitive groups.",
        "Very Poor": "Avoid outdoor activity.",
        "Extremely Poor": "Emergency: stay indoors.",
    },
}


def wind_beaufort(kmh: float | None, lang: str = "id") -> str:
    if kmh is None:
        return "–"
    scale = [
        (1, "Tenang", "Calm"),
        (5, "Angin Sepoi", "Light air"),
        (11, "Sepoi Lemah", "Light breeze"),
        (19, "Sepoi", "Gentle breeze"),
        (28, "Sedang", "Moderate breeze"),
        (38, "Segar", "Fresh breeze"),
        (49, "Kuat", "Strong breeze"),
        (61, "Kuat Sekali", "Near gale"),
        (74, "Badai", "Gale"),
        (88, "Badai Kuat", "Strong gale"),
        (102, "Badai Sangat Kuat", "Storm"),
        (117, "Badai Hebat", "Violent storm"),
        (999, "Topan", "Hurricane"),
    ]
    for upper, id_l, en_l in scale:
        if kmh < upper:
            return id_l if lang == "id" else en_l
    return "Topan" if lang == "id" else "Hurricane"
