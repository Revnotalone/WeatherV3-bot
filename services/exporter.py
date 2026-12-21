# -*- coding: utf-8 -*-
"""Ekspor laporan ke .txt, .json, dan .csv (per jam) untuk diunduh user."""
from __future__ import annotations

import csv
import io
import json
from typing import Any

from core.models import WeatherReport
from core.safe import strip_tags
from core.units import fmt_temp_val
from core.wmo import label as wmo_label
from services.render import render_weather_card


def export_txt(report: WeatherReport, lang: str = "id", unit: str = "c") -> tuple[bytes, str]:
    card = strip_tags(render_weather_card(report, lang, unit))
    filename = f"cuaca_{_slug(report.location.name)}.txt"
    return card.encode("utf-8"), filename


def export_json(report: WeatherReport, lang: str = "id", unit: str = "c") -> tuple[bytes, str]:
    loc = report.location
    cur = report.current
    payload: dict[str, Any] = {
        "location": {
            "name": loc.name, "admin1": loc.admin1, "country": loc.country,
            "lat": loc.lat, "lon": loc.lon, "timezone": loc.timezone, "adm4": loc.adm4,
        },
        "generated_at": report.generated_at.isoformat() if report.generated_at else None,
        "current": {
            "time": cur.time, "temp_c": cur.temp_c, "feels_c": cur.feels_c,
            "humidity": cur.humidity, "code": cur.code,
            "description": wmo_label(cur.code, lang),
            "wind_kmh": cur.wind_kmh, "wind_dir": cur.wind_dir, "gust_kmh": cur.gust_kmh,
            "pressure_hpa": cur.pressure_hpa, "cloud_pct": cur.cloud_pct,
            "precip_mm": cur.precip_mm, "visibility_m": cur.visibility_m,
            "uv": cur.uv, "dewpoint_c": cur.dewpoint_c, "source": cur.source,
        } if cur else None,
        "consensus": {
            "models": report.consensus.models if report.consensus else [],
            "temp_median_c": report.consensus.temp_median_c if report.consensus else None,
            "temp_agreement_pct": report.consensus.temp_agreement_pct if report.consensus else None,
            "rain_prob_pct": report.consensus.rain_prob_pct if report.consensus else None,
            "per_model": report.consensus.per_model if report.consensus else [],
        },
        "hourly": [
            {"time": h.time.isoformat() if h.time else None, "temp_c": h.temp_c,
             "code": h.code, "precip_prob": h.precip_prob, "precip_mm": h.precip_mm,
             "wind_kmh": h.wind_kmh}
            for h in report.hourly[:48]
        ],
        "daily": [
            {"date": d.date, "code": d.code, "tmin_c": d.tmin_c, "tmax_c": d.tmax_c,
             "precip_sum": d.precip_sum, "precip_prob_max": d.precip_prob_max,
             "uv_max": d.uv_max, "sunrise": d.sunrise, "sunset": d.sunset}
            for d in report.daily
        ],
        "air_quality": {
            "us_aqi": report.air.us_aqi, "eu_aqi": report.air.eu_aqi,
            "pm2_5": report.air.pm2_5, "pm10": report.air.pm10,
            "no2": report.air.no2, "o3": report.air.o3, "so2": report.air.so2,
        } if report.air else None,
        "bmkg": {
            "village": report.bmkg.village, "district": report.bmkg.district,
            "city": report.bmkg.city, "province": report.bmkg.province,
            "days": report.bmkg.days[:3],
        } if report.bmkg else None,
        "alerts": [{"title": a[0], "detail": a[1]} for a in report.alerts],
        "sources_used": report.sources_used,
        "sources_failed": report.sources_failed,
    }
    filename = f"cuaca_{_slug(loc.name)}.json"
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"), filename


def export_csv(report: WeatherReport, lang: str = "id", unit: str = "c") -> tuple[bytes, str]:
    loc = report.location
    buf = io.StringIO()
    writer = csv.writer(buf)
    header = ["time", "temp_c", "feels_c", "code", "description", "precip_prob_pct",
              "precip_mm", "wind_kmh", "wind_dir_deg", "gust_kmh", "humidity_pct",
              "cloud_pct", "uv", "visibility_m"]
    if unit == "f":
        header[1], header[2] = "temp_f", "feels_f"
    writer.writerow(header)
    for h in report.hourly[:168]:
        tval = fmt_temp_val(h.temp_c, unit, 1)
        fval = fmt_temp_val(h.feels_c, unit, 1) if h.feels_c is not None else ""
        writer.writerow([
            h.time.strftime("%Y-%m-%d %H:%M") if h.time else "",
            tval, fval,
            h.code if h.code is not None else "",
            wmo_label(h.code, lang),
            f"{h.precip_prob:.0f}" if h.precip_prob is not None else "",
            f"{h.precip_mm:.2f}" if h.precip_mm is not None else "",
            f"{h.wind_kmh:.1f}" if h.wind_kmh is not None else "",
            f"{h.wind_dir:.0f}" if h.wind_dir is not None else "",
            f"{h.gust_kmh:.1f}" if h.gust_kmh is not None else "",
            f"{h.humidity:.0f}" if h.humidity is not None else "",
            f"{h.cloud_pct:.0f}" if h.cloud_pct is not None else "",
            f"{h.uv:.1f}" if h.uv is not None else "",
            f"{h.visibility_m:.0f}" if h.visibility_m is not None else "",
        ])
    filename = f"cuaca_{_slug(loc.name)}.csv"
    # BOM supaya Excel membuka UTF-8 dengan benar
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8"), filename


def _slug(name: str) -> str:
    out = "".join(ch if ch.isalnum() else "_" for ch in (name or "lokasi").lower())
    return "_".join(p for p in out.split("_") if p) or "lokasi"
