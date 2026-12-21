# -*- coding: utf-8 -*-
"""Alert engine: ubah angka menjadi peringatan yang bisa ditindaklanjuti.

Semua aturan di satu tempat, murni (tidak ada I/O), sehingga mudah dites dan
konsisten dipakai oleh kartu cuaca, notifikasi push, dan scheduler.

Ambang dapat di-override per user lewat storage (mis. aqi_alert.threshold).
"""
from __future__ import annotations


import config
from core.models import WeatherReport
from core.units import fmt_temp, fmt_wind, fmt_rain, fmt_visibility
from core.wmo import severity
from texts import t


def _alert(lang: str, title_key: str, detail_key: str | None = None, **kw) -> tuple[str, str]:
    title = t(lang, title_key, **kw)
    detail = t(lang, detail_key, **kw) if detail_key else ""
    return title, detail


def compute_alerts(
    report: WeatherReport,
    lang: str = "id",
    *,
    heat_c: float | None = None,
    uv_threshold: float | None = None,
    wind_kmh: float | None = None,
    rain_mm: float | None = None,
    aqi_threshold: float | None = None,
    quake_radius_km: float | None = None,
    quake_min_mag: float | None = None,
) -> list[tuple[str, str]]:
    """Return list[(judul, detail)] — kosong berarti kondisi normal."""
    heat_c = heat_c if heat_c is not None else config.DEFAULT_HEAT_C
    uv_threshold = uv_threshold if uv_threshold is not None else config.DEFAULT_UV_ALERT
    wind_kmh = wind_kmh if wind_kmh is not None else config.DEFAULT_WIND_KMH
    rain_mm = rain_mm if rain_mm is not None else config.DEFAULT_RAIN_MM
    aqi_threshold = aqi_threshold if aqi_threshold is not None else config.DEFAULT_AQI_ALERT
    quake_radius_km = quake_radius_km if quake_radius_km is not None else config.DEFAULT_QUAKE_RADIUS_KM
    quake_min_mag = quake_min_mag if quake_min_mag is not None else config.DEFAULT_QUAKE_MIN_MAG

    alerts: list[tuple[str, str]] = []
    cur = report.current
    unit = "c"

    # ---- suhu & kondisi sekarang
    if cur:
        if cur.temp_c is not None and cur.temp_c >= heat_c:
            alerts.append(_alert(lang, "alert_heat", "alert_heat_detail",
                                 temp=fmt_temp(cur.temp_c, unit)))
        if cur.temp_c is not None and cur.temp_c <= 5:
            alerts.append(_alert(lang, "alert_cold", "alert_cold_detail",
                                 temp=fmt_temp(cur.temp_c, unit)))
        if cur.uv is not None and cur.uv >= uv_threshold:
            alerts.append(_alert(lang, "alert_uv", "alert_uv_detail", uv=f"{cur.uv:.0f}"))
        if cur.wind_kmh is not None and cur.wind_kmh >= wind_kmh:
            alerts.append(_alert(lang, "alert_wind", "alert_wind_detail",
                                 speed=fmt_wind(cur.wind_kmh)))
        if cur.gust_kmh is not None and cur.gust_kmh >= wind_kmh * 1.4:
            alerts.append(_alert(lang, "alert_gust", None, gust=fmt_wind(cur.gust_kmh)))
        if cur.precip_mm is not None and cur.precip_mm >= rain_mm / 3:
            alerts.append(_alert(lang, "alert_rain", "alert_rain_detail",
                                 mm=fmt_rain(cur.precip_mm)))
        if cur.code is not None and severity(cur.code) >= 3 and cur.code in (95, 96, 99):
            alerts.append(_alert(lang, "alert_thunder", "alert_thunder_detail"))
        fog_reported = False
        if cur.visibility_m is not None and cur.visibility_m < 1000:
            alerts.append(_alert(lang, "alert_fog", "alert_fog_detail",
                                 vis=fmt_visibility(cur.visibility_m)))
            fog_reported = True
        if cur.code in (45, 48) and (cur.visibility_m is None or cur.visibility_m < 2000):
            # Dedup dulu membandingkan dengan template mentah ("{vis}") yang
            # tidak pernah sama dengan judul jadi, sehingga kabut bisa muncul
            # dua kali. Pakai flag eksplisit.
            if not fog_reported:
                alerts.append(_alert(lang, "alert_fog", "alert_fog_detail",
                                     vis=fmt_visibility(cur.visibility_m)))

    # ---- prakiraan 24 jam ke depan (hujan lebat / badai)
    if report.hourly:
        peak_rain = max((h.precip_mm or 0) for h in report.hourly[:24])
        peak_wind = max((h.gust_kmh or 0) for h in report.hourly[:24])
        if peak_rain >= rain_mm:
            alerts.append(_alert(lang, "alert_rain", "alert_rain_detail",
                                 mm=fmt_rain(peak_rain)))
        if peak_wind >= wind_kmh * 1.6:
            alerts.append(_alert(lang, "alert_gust", None, gust=fmt_wind(peak_wind)))
        # Petir: satu kode 95 di 24 jam ke depan tidak cukup untuk bilang
        # "badai petir" — bisa 20 jam lagi. Syarat: dalam 12 jam ke depan DAN
        # jam itu benar-benar berpotensi hujan.
        soon = [
            h for h in report.hourly[:12]
            if (h.code or 0) in (95, 96, 99)
            and ((h.precip_prob or 0) >= 40 or (h.precip_mm or 0) >= 1.0)
        ]
        if len(soon) >= 1 and not any(
            "thunder" in a[0].lower() or "petir" in a[0].lower() for a in alerts
        ):
            alerts.append(_alert(lang, "alert_thunder", "alert_thunder_detail"))

    # ---- kualitas udara
    if report.air and report.air.us_aqi is not None:
        if report.air.us_aqi >= aqi_threshold:
            alerts.append(_alert(lang, "alert_aqi", None, aqi=f"{report.air.us_aqi:.0f}"))

    # ---- gempa
    if report.quakes:
        for q in report.quakes:
            # Jarak tidak diketahui → jangan tebak "dekat", tapi tetap
            # peringatkan kalau magnitudonya besar (>= 6) karena relevan
            # secara nasional.
            dist = q.distance_km
            if dist is None:
                if q.magnitude < max(quake_min_mag, 6.0):
                    continue
                dist_txt = "–"
            else:
                if dist > quake_radius_km:
                    continue
                dist_txt = f"{dist:.0f} km"
            if q.magnitude >= quake_min_mag:
                alerts.append((
                    t(lang, "alert_quake", mag=f"{q.magnitude:.1f}", dist=dist_txt),
                    t(lang, "alert_quake_detail", region=q.region,
                      depth=f"{q.depth_km:.0f} km"),
                ))
                if q.tsunami:
                    alerts.append((t(lang, "alert_quake_tsunami"), ""))
                break  # cukup satu gempa terdekat

    # ---- laut
    if report.marine and report.marine.wave_height_m is not None:
        if report.marine.wave_height_m >= 2.5:
            alerts.append(_alert(lang, "alert_marine", "alert_marine_detail",
                                 wave=f"{report.marine.wave_height_m:.1f} m"))

    # ---- banjir
    if report.flood and report.flood.trend_pct is not None and report.flood.trend_pct >= 60:
        alerts.append(_alert(lang, "alert_flood", "alert_flood_detail",
                             pct=f"{report.flood.trend_pct:.0f}"))

    # ---- nowcast: hujan mulai kapan
    if report.nowcast:
        for h in report.nowcast:
            if (h.precip_prob or 0) >= config.RAIN_PROB_NOTABLE and (h.precip_mm or 0) >= config.RAIN_MM_THRESHOLD:
                from core.timefmt import fmt_time
                alerts.append(_alert(
                    lang, "alert_nowcast", "alert_nowcast_detail",
                    when=fmt_time(h.time, report.location.timezone),
                    prob=f"{h.precip_prob:.0f}",
                ))
                break

    # dedup berdasarkan judul
    seen = set()
    unique: list[tuple[str, str]] = []
    for title, detail in alerts:
        if title in seen:
            continue
        seen.add(title)
        unique.append((title, detail))
    return unique


def severity_score(alerts: list[tuple[str, str]]) -> int:
    """0 = tenang, 1 = info, 2 = waspada, 3 = bahaya."""
    n = len(alerts)
    if n == 0:
        return 0
    if n <= 1:
        return 1
    if n <= 3:
        return 2
    return 3
