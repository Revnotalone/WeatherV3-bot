# -*- coding: utf-8 -*-
"""Renderer pesan: data ternormalisasi → HTML Telegram yang rapi.

Prinsip:
  - Semua teks user-facing lewat texts.t() (ID/EN).
  - Semua nilai dinamis di-escape dengan core.safe.esc() supaya karakter
    aneh dari API (mis. '&' di nama wilayah) tidak merusak parse_mode HTML.
  - Output dibatasi 4096 karakter (clamp_text).
  - Fungsi murni: tidak menyentuh aiogram/network → bisa dites langsung.
"""
from __future__ import annotations

from typing import Any

import config
from core.models import WeatherReport
from core.safe import clamp_text, esc
from core.timefmt import (
    daylight_label,
    fmt_date_short,
    fmt_datetime,
    fmt_day,
    fmt_time,
)
from core.units import (
    aqi_category, AQI_ADVICE, fmt_percent, fmt_pressure, fmt_rain, fmt_temp,
    fmt_visibility, fmt_wind, uv_label, wind_beaufort,
)
from core.wmo import emoji as wmo_emoji, label as wmo_label
from texts import t


def _bar(pct: float | None, width: int = 10) -> str:
    if pct is None:
        return "░" * width
    pct = max(0, min(100, pct))
    filled = round(width * pct / 100)
    return "▓" * filled + "░" * (width - filled)


def _unit_sym(unit: str) -> str:
    return "°F" if unit == "f" else "°C"


# --------------------------------------------------------------------- kartu --
def render_weather_card(
    report: WeatherReport,
    lang: str = "id",
    unit: str = "c",
    wind_unit: str = "kmh",
    compact: bool = False,
) -> str:
    loc = report.location
    cur = report.current
    tz_name = loc.timezone
    lines: list[str] = []

    is_day = True
    if cur and cur.is_day is not None:
        is_day = bool(cur.is_day)
    code = cur.code if cur else None
    icon = wmo_emoji(code, is_day)

    # Judul
    lines.append(t(lang, "weather_title", icon=icon, city=esc(loc.label())))
    if cur and cur.time:
        lines.append(t(lang, "weather_now", time=fmt_time(cur.time, tz_name, with_tz=True)))
    lines.append("")

    # Suhu besar + kondisi
    if cur:
        lines.append(t(
            lang, "temp_line",
            temp=fmt_temp(cur.temp_c, unit),
            feels=fmt_temp(cur.feels_c, unit),
        ))
        if code is not None:
            lines.append(t(lang, "condition_line", icon=icon, desc=esc(wmo_label(code, lang))))
        lines.append("")

        # baris detail
        if cur.humidity is not None:
            dew = fmt_temp(cur.dewpoint_c, unit) if cur.dewpoint_c is not None else "–"
            lines.append(t(lang, "humidity_line", humidity=fmt_percent(cur.humidity), dew=dew))
        if cur.wind_kmh is not None:
            from core.geo import compass
            lines.append(t(
                lang, "wind_line",
                speed=fmt_wind(cur.wind_kmh, wind_unit),
                dir=compass(cur.wind_dir, lang),
                beaufort=wind_beaufort(cur.wind_kmh, lang),
            ))
        if cur.gust_kmh is not None:
            lines.append(t(lang, "gust_line", gust=fmt_wind(cur.gust_kmh, wind_unit)))
        if cur.pressure_hpa is not None:
            lines.append(t(lang, "pressure_line", pressure=fmt_pressure(cur.pressure_hpa)))
        if cur.cloud_pct is not None:
            lines.append(t(lang, "cloud_line", pct=f"{cur.cloud_pct:.0f}"))
        if cur.uv is not None:
            lines.append(t(lang, "uv_line", uv=f"{cur.uv:.0f}", uv_label=uv_label(cur.uv, lang)))
        if cur.visibility_m is not None:
            lines.append(t(lang, "visibility_line", vis=fmt_visibility(cur.visibility_m)))
        if cur.precip_mm is not None and cur.precip_mm > 0:
            lines.append(t(lang, "rain_now_line", mm=fmt_rain(cur.precip_mm)))
    else:
        lines.append(t(lang, "err_provider", source="Open-Meteo"))

    # Konsensus
    if report.consensus and not compact:
        con = report.consensus
        if con.temp_median_c is not None:
            spread = con.temp_now_spread_c or 0
            lines.append("")
            lines.append(t(
                lang, "consensus_line",
                n=len(con.models),
                median=fmt_temp(con.temp_median_c, unit, 1),
                spread=f"{spread:.1f}°",
                agree=con.temp_agreement_pct or 0,
            ))
        if con.rain_prob_pct is not None:
            if con.note == "ensemble":
                lines.append(t(
                    lang, "consensus_rain_ens",
                    prob=con.rain_prob_pct,
                    members=con.rain_confidence_pct and round(con.rain_confidence_pct * config.ENSEMBLE_MEMBERS / 100) or 0,
                    total=config.ENSEMBLE_MEMBERS,
                ))
            else:
                lines.append(t(lang, "consensus_rain",
                               prob=con.rain_prob_pct, conf=con.rain_confidence_pct or 0))

    # BMKG resmi
    if report.bmkg and report.bmkg.days and report.bmkg.days[0]:
        entry = report.bmkg.days[0][0]
        lines.append(t(
            lang, "bmkg_line",
            village=esc(report.bmkg.village or report.bmkg.district or loc.name),
            temp=fmt_temp(entry.get("t"), unit),
            desc=esc(entry.get("desc") or "–"),
        ))

    # Kualitas udara
    if report.air and report.air.us_aqi is not None:
        label_id, label_en, icon_aqi, _ = aqi_category(report.air.us_aqi, "us")
        label = label_id if lang == "id" else label_en
        advice = AQI_ADVICE.get(lang, {}).get(label, "")
        lines.append("")
        lines.append(t(lang, "aqi_line", icon=icon_aqi, aqi=f"{report.air.us_aqi:.0f}", label=label))
        lines.append(t(
            lang, "aqi_detail",
            pm25=f"{report.air.pm2_5:.1f}" if report.air.pm2_5 is not None else "–",
            pm10=f"{report.air.pm10:.1f}" if report.air.pm10 is not None else "–",
            no2=f"{report.air.no2:.1f}" if report.air.no2 is not None else "–",
            o3=f"{report.air.o3:.1f}" if report.air.o3 is not None else "–",
        ))
        if advice:
            lines.append(t(lang, "aqi_advice", advice=advice))

    # Gempa terdekat
    if report.quakes and not compact:
        q = report.quakes[0]
        if q.distance_km is not None and q.distance_km <= 500:
            lines.append(t(lang, "quake_near", mag=f"{q.magnitude:.1f}",
                           dist=f"{q.distance_km:.0f} km", region=esc(q.region)))
        else:
            lines.append(t(lang, "quake_recent", mag=f"{q.magnitude:.1f}", region=esc(q.region)))

    # Marine
    if report.marine and report.marine.wave_height_m is not None:
        lines.append(t(
            lang, "marine_line",
            wave=f"{report.marine.wave_height_m:.1f} m",
            period=f"{report.marine.wave_period_s:.0f}s" if report.marine.wave_period_s else "–",
            sst=f"{report.marine.sst_c:.1f}°C" if report.marine.sst_c is not None else "–",
        ))

    # Nowcast
    if report.nowcast:
        rain_hour = next(
            (h for h in report.nowcast
             if (h.precip_prob or 0) >= config.RAIN_PROB_NOTABLE and (h.precip_mm or 0) >= config.RAIN_MM_THRESHOLD),
            None,
        )
        if rain_hour:
            lines.append(t(lang, "nowcast_line",
                           when=fmt_time(rain_hour.time, tz_name),
                           prob=f"{rain_hour.precip_prob:.0f}"))
        else:
            lines.append(t(lang, "nowcast_none"))

    # Matahari & bulan
    if report.sunrise or report.sunset:
        lines.append("")
        lines.append(t(
            lang, "sun_line",
            sunrise=fmt_time(report.sunrise, tz_name),
            sunset=fmt_time(report.sunset, tz_name),
            daylight=daylight_label(report.daylight_s, lang),
        ))
    if report.moon_phase:
        lines.append(t(lang, "moon_line", phase=esc(report.moon_phase)))

    # Banner alert
    if report.alerts:
        lines.insert(0, t(lang, "alert_banner"))
        lines.insert(1, "")

    # Catatan sumber & stale
    if report.stale:
        lines.append(t(lang, "stale_note"))
    if not compact:
        src = ", ".join(report.sources_used[:6]) or "–"
        lines.append(t(lang, "source_note", sources=esc(src)))
        if report.sources_failed:
            lines.append(t(lang, "failed_note", sources=esc(", ".join(report.sources_failed))))
    lines.append("")
    lines.append(t(lang, "generated",
                   time=fmt_datetime(report.generated_at, tz_name, lang),
                   tz=""))

    return clamp_text("\n".join(line for line in lines if line is not None))


# ------------------------------------------------------------------- alert --
def render_alert_banner(report: WeatherReport, lang: str = "id") -> str:
    if not report.alerts:
        return t(lang, "alert_none")
    lines = [t(lang, "alert_banner"), ""]
    for title, detail in report.alerts:
        lines.append(f"<b>{esc(title)}</b>")
        if detail:
            lines.append(esc(detail))
        lines.append("")
    return clamp_text("\n".join(lines).rstrip())


# ------------------------------------------------------------------ forecast --
def render_forecast(report: WeatherReport, lang: str = "id", unit: str = "c", days: int = 7) -> str:
    loc = report.location
    tz_name = loc.timezone
    lines = [t(lang, "forecast_title", city=esc(loc.label())), ""]
    for i, day in enumerate(report.daily[:days]):
        code = day.code
        icon = wmo_emoji(code, True)
        day_name = fmt_day(day.date, lang) if i > 0 else t(lang, "day_today")
        lines.append(t(
            lang, "forecast_day",
            icon=icon, day=esc(day_name), date=fmt_date_short(day.date, lang),
            tmin=fmt_temp(day.tmin_c, unit), tmax=fmt_temp(day.tmax_c, unit),
            prob=f"{day.precip_prob_max:.0f}" if day.precip_prob_max is not None else "–",
            uv=f"{day.uv_max:.0f}" if day.uv_max is not None else "–",
            desc=esc(wmo_label(code, lang)),
        ))
        if day.precip_sum is not None and day.precip_sum > 0.5:
            lines.append("   " + t(lang, "forecast_rain", mm=f"{day.precip_sum:.1f}"))
        if day.sunrise and day.sunset:
            lines.append(f"   🌅 {fmt_time(day.sunrise, tz_name)} · 🌇 {fmt_time(day.sunset, tz_name)}")
        lines.append("")

    # BMKG resmi (jika tersedia) — 3 hari pertama
    if report.bmkg and report.bmkg.days:
        lines.append("🇮🇩 <b>BMKG Resmi</b>")
        for di, day in enumerate(report.bmkg.days[:3]):
            rows = day[:8]
            if not rows:
                continue
            header = rows[0].get("datetime", "")[:10]
            lines.append(f"<b>{esc(fmt_day(header, lang))} {esc(fmt_date_short(header, lang))}</b>")
            for r in rows:
                tm = (r.get("datetime") or "")[11:16]
                icon_b = wmo_emoji(r.get("code"), True)
                lines.append(
                    f"  {tm} {icon_b} {fmt_temp(r.get('t'), unit)} · "
                    f"{esc(r.get('desc') or '')} · 💧{r.get('humidity') or '–'}%"
                )
            lines.append("")

    if report.stale:
        lines.append(t(lang, "stale_note"))
    return clamp_text("\n".join(lines))


# -------------------------------------------------------------------- hourly --
def render_hourly(report: WeatherReport, lang: str = "id", unit: str = "c",
                  wind_unit: str = "kmh", hours: int = 24) -> str:
    loc = report.location
    lines = [t(lang, "hourly_title", city=esc(loc.label())), ""]
    for h in report.hourly[:hours]:
        icon = wmo_emoji(h.code, True)
        lines.append(t(
            lang, "hourly_row",
            time=fmt_time(h.time, loc.timezone),
            icon=icon,
            temp=fmt_temp(h.temp_c, unit),
            prob=f"{h.precip_prob:.0f}" if h.precip_prob is not None else "–",
            wind=fmt_wind(h.wind_kmh, wind_unit),
        ))
    return clamp_text("\n".join(lines))


# ------------------------------------------------------------------- nowcast --
def render_nowcast(report: WeatherReport, lang: str = "id", unit: str = "c") -> str:
    loc = report.location
    lines = [t(lang, "nowcast_title", city=esc(loc.label())), ""]
    if not report.nowcast:
        lines.append(t(lang, "nowcast_none"))
        return clamp_text("\n".join(lines))
    for h in report.nowcast:
        icon = wmo_emoji(h.code, True)
        lines.append(t(
            lang, "nowcast_row",
            time=fmt_time(h.time, loc.timezone),
            icon=icon,
            temp=fmt_temp(h.temp_c, unit),
            prob=f"{h.precip_prob:.0f}" if h.precip_prob is not None else "–",
        ))
    return clamp_text("\n".join(lines))


# ------------------------------------------------------------------- compare --
def render_compare(report: WeatherReport, lang: str = "id", unit: str = "c") -> str:
    loc = report.location
    lines = [t(lang, "compare_title", city=esc(loc.label())), ""]
    con = report.consensus
    if not con or not con.per_model:
        lines.append(t(lang, "err_provider", source="model"))
        return clamp_text("\n".join(lines))

    for row in con.per_model:
        icon = wmo_emoji(row.get("code"), True)
        lines.append(t(
            lang, "compare_row",
            model=esc(row.get("label") or row.get("model")),
            temp=fmt_temp(row.get("temp_c"), unit),
            desc=f"{icon} {esc(wmo_label(row.get('code'), lang))}",
            prob=f"{row['precip_prob']:.0f}" if row.get("precip_prob") is not None else "–",
        ))

    lines.append("")
    spread = con.temp_now_spread_c or 0
    lines.append(t(
        lang, "compare_summary",
        tmin=fmt_temp(con.temp_min_c, unit), tmax=fmt_temp(con.temp_max_c, unit),
        tmedian=fmt_temp(con.temp_median_c, unit, 1),
        spread=f"{spread:.1f}°",
        agree=con.temp_agreement_pct or 0,
        rainprob=con.rain_prob_pct if con.rain_prob_pct is not None else "–",
    ))
    agree = con.temp_agreement_pct or 0
    if agree >= 80:
        lines.append(t(lang, "compare_agree_high"))
    elif agree >= 50:
        lines.append(t(lang, "compare_agree_mid"))
    else:
        lines.append(t(lang, "compare_agree_low"))
    return clamp_text("\n".join(lines))


# -------------------------------------------------------------------- quakes --
def quake_potential(q: Any, lang: str = "id") -> str:
    """Teks potensi tsunami dalam bahasa user.

    BMKG mengirim "Potensi" dalam bahasa Indonesia (mis. "Tidak berpotensi
    tsunami"). Kalau ditampilkan apa adanya di mode EN, kalimatnya bocor
    Indonesia — jadi diterjemahkan berdasarkan flag `q.tsunami`.
    """
    if q is None:
        return "–"
    if getattr(q, "tsunami", False):
        return t(lang, "quake_potential_tsunami")
    raw = (getattr(q, "potential", "") or "").strip()
    if not raw:
        return "–"
    low = raw.lower()
    if "tidak berpotensi tsunami" in low or "no tsunami" in low:
        return t(lang, "quake_potential_none")
    # Potensi lain dari BMKG (jarang) → tampilkan apa adanya
    return raw


def render_quakes(
    report: WeatherReport | None,
    lang: str = "id",
    *,
    latest: Any = None,
    recent: list[Any] | None = None,
    felt: list[Any] | None = None,
    loc: Any = None,
) -> str:
    lines = [t(lang, "quake_title"), ""]
    if latest:
        lines.append(t(
            lang, "quake_latest",
            mag=f"{latest.magnitude:.1f}",
            depth=f"{latest.depth_km:.0f} km",
            region=esc(latest.region),
            time=esc(latest.time_local or fmt_datetime(latest.time_utc, None, lang)),
            potential=esc(quake_potential(latest, lang)),
        ))
        lines.append("")
    if recent:
        lines.append(t(lang, "quake_m5"))
        for q in recent[:8]:
            lines.append(t(lang, "quake_row", mag=f"{q.magnitude:.1f}",
                           region=esc(q.region), time=esc(q.time_local or q.time_utc[:16])))
        lines.append("")
    if felt:
        lines.append(t(lang, "quake_felt"))
        for q in felt[:8]:
            extra = f" · {esc(q.felt)}" if q.felt else ""
            lines.append(t(lang, "quake_row", mag=f"{q.magnitude:.1f}",
                           region=esc(q.region) + extra,
                           time=esc(q.time_local or q.time_utc[:16])))
    if not (latest or recent or felt):
        lines.append(t(lang, "quake_empty"))
    return clamp_text("\n".join(lines))


# --------------------------------------------------------------------- admin --
def render_alert_push(report: WeatherReport, lang: str = "id") -> str:
    """Ringkasan pendek untuk notifikasi push (maks ~10 baris)."""
    loc = report.location
    cur = report.current
    lines = [t(lang, "push_extreme_title", city=esc(loc.label())), ""]
    for title, detail in report.alerts[:4]:
        lines.append(f"• <b>{esc(title)}</b>")
        if detail:
            lines.append(f"  {esc(detail)}")
    if cur:
        lines.append("")
        lines.append(t(lang, "temp_line",
                       temp=fmt_temp(cur.temp_c), feels=fmt_temp(cur.feels_c)))
    lines.append(t(lang, "push_footer"))
    return clamp_text("\n".join(lines))


# ------------------------------------------------------------- push harian --
def render_daily_push(report: WeatherReport, lang: str = "id", unit: str = "c",
                      wind_unit: str = "kmh") -> str:
    """Ringkasan pagi: hari ini + 2 hari ke depan + peringatan."""
    loc = report.location
    cur = report.current
    lines = [t(lang, "push_daily_title", city=esc(loc.label())), ""]
    if cur:
        icon = wmo_emoji(cur.code, bool(cur.is_day))
        lines.append(t(lang, "temp_line", temp=fmt_temp(cur.temp_c, unit),
                       feels=fmt_temp(cur.feels_c, unit)))
        lines.append(t(lang, "condition_line", icon=icon, desc=esc(wmo_label(cur.code, lang))))
        lines.append("")
    for i, day in enumerate(report.daily[:3]):
        icon = wmo_emoji(day.code, True)
        day_name = t(lang, "day_today") if i == 0 else fmt_day(day.date, lang)
        lines.append(t(
            lang, "forecast_day", icon=icon, day=esc(day_name),
            date=fmt_date_short(day.date, lang),
            tmin=fmt_temp(day.tmin_c, unit), tmax=fmt_temp(day.tmax_c, unit),
            prob=f"{day.precip_prob_max:.0f}" if day.precip_prob_max is not None else "–",
            uv=f"{day.uv_max:.0f}" if day.uv_max is not None else "–",
            desc=esc(wmo_label(day.code, lang)),
        ))
    if report.consensus and report.consensus.rain_prob_pct is not None:
        lines.append("")
        lines.append(t(lang, "consensus_rain", prob=report.consensus.rain_prob_pct,
                       conf=report.consensus.rain_confidence_pct or 0))
    if report.air and report.air.us_aqi is not None:
        label_id, label_en, icon_aqi, _ = aqi_category(report.air.us_aqi, "us")
        lines.append(t(lang, "aqi_line", icon=icon_aqi, aqi=f"{report.air.us_aqi:.0f}",
                       label=label_id if lang == "id" else label_en))
    if report.alerts:
        lines.append("")
        lines.append(t(lang, "alert_banner"))
        for title, _detail in report.alerts[:3]:
            lines.append(f"• {esc(title)}")
    if report.sunrise and report.sunset:
        lines.append("")
        lines.append(t(lang, "sun_line",
                       sunrise=fmt_time(report.sunrise, loc.timezone),
                       sunset=fmt_time(report.sunset, loc.timezone),
                       daylight=daylight_label(report.daylight_s, lang)))
    lines.append(t(lang, "push_footer"))
    return clamp_text("\n".join(lines))


# --------------------------------------------------------------- push gempa --
def render_quake_push(quake: Any, lang: str = "id", distance_km: float | None = None) -> str:
    lines = [t(lang, "push_quake_title"), ""]
    lines.append(t(
        lang, "quake_latest",
        mag=f"{quake.magnitude:.1f}", depth=f"{quake.depth_km:.0f} km",
        region=esc(quake.region),
        time=esc(quake.time_local or fmt_datetime(quake.time_utc, None, lang)),
        potential=esc(quake_potential(quake, lang)),
    ))
    if distance_km is not None:
        lines.append(t(lang, "alert_quake", mag=f"{quake.magnitude:.1f}",
                       dist=f"{distance_km:.0f} km"))
    if quake.tsunami:
        lines.append(t(lang, "alert_quake_tsunami"))
    if quake.felt:
        lines.append(f"🙋 {esc(quake.felt)}")
    lines.append(t(lang, "push_footer"))
    return clamp_text("\n".join(lines))


# ----------------------------------------------------------------- push aqi --
def render_aqi_push(report: WeatherReport, lang: str = "id") -> str:
    air = report.air
    loc = report.location
    lines = [t(lang, "push_aqi_title", city=esc(loc.label())), ""]
    if air and air.us_aqi is not None:
        label_id, label_en, icon_aqi, _ = aqi_category(air.us_aqi, "us")
        label = label_id if lang == "id" else label_en
        lines.append(t(lang, "aqi_line", icon=icon_aqi, aqi=f"{air.us_aqi:.0f}", label=label))
        lines.append(t(
            lang, "aqi_detail",
            pm25=f"{air.pm2_5:.1f}" if air.pm2_5 is not None else "–",
            pm10=f"{air.pm10:.1f}" if air.pm10 is not None else "–",
            no2=f"{air.no2:.1f}" if air.no2 is not None else "–",
            o3=f"{air.o3:.1f}" if air.o3 is not None else "–",
        ))
        advice = AQI_ADVICE.get(lang, {}).get(label, "")
        if advice:
            lines.append(t(lang, "aqi_advice", advice=advice))
    else:
        lines.append(t(lang, "err_provider", source="Open-Meteo Air Quality"))
    lines.append(t(lang, "push_footer"))
    return clamp_text("\n".join(lines))


# -------------------------------------------------------------------- laut --
def render_marine(report: WeatherReport, lang: str = "id") -> str:
    loc = report.location
    m = report.marine
    lines = [t(lang, "marine_title", city=esc(loc.label())), ""]
    # Sebuah pelayaran tetap valid kalau hanya SST yang tersedia (mis. perairan
    # tanpa model gelombang) — jangan buang informasinya.
    if not m or (m.wave_height_m is None and m.sst_c is None):
        lines.append(t(lang, "err_unsupported"))
        return clamp_text("\n".join(lines))
    if m.wave_height_m is not None:
        lines.append(t(
            lang, "marine_line",
            wave=f"{m.wave_height_m:.1f} m",
            period=f"{m.wave_period_s:.0f}s" if m.wave_period_s else "–",
            sst=f"{m.sst_c:.1f}°C" if m.sst_c is not None else "–",
        ))
    elif m.sst_c is not None:
        lines.append(t(lang, "marine_sst", sst=f"{m.sst_c:.1f}°C"))
    if m.swell_height_m is not None:
        lines.append(t(lang, "marine_swell", wave=f"{m.swell_height_m:.1f} m"))
    if m.wave_dir is not None:
        from core.geo import compass
        lines.append(t(lang, "marine_dir", dir=compass(m.wave_dir, lang)))
    if m.wave_height_m is not None and m.wave_height_m >= 2.5:
        lines.append("")
        lines.append(t(lang, "alert_marine", wave=f"{m.wave_height_m:.1f} m"))
        lines.append(t(lang, "alert_marine_detail"))
    # Tidak ada data gelombang untuk titik ini → biasanya lokasi darat atau
    # di luar grid model laut. Katakan apa adanya, jangan diam-diam.
    if m.wave_height_m is None:
        lines.append(t(lang, "marine_inland"))
    lines.append("")
    lines.append(t(lang, "source_note", sources="Open-Meteo Marine"))
    return clamp_text("\n".join(lines))


# ------------------------------------------------------------------- banjir --
def render_flood(report: WeatherReport, lang: str = "id") -> str:
    loc = report.location
    f = report.flood
    lines = [t(lang, "flood_title", city=esc(loc.label())), ""]
    if not f or not f.discharge:
        lines.append(t(lang, "err_unsupported"))
        return clamp_text("\n".join(lines))
    vals = [(d, v) for d, v in zip(f.dates, f.discharge) if v is not None]
    if not vals:
        lines.append(t(lang, "err_unsupported"))
        return clamp_text("\n".join(lines))
    peak = max(v for _, v in vals)
    for date, v in vals[:7]:
        bar = "▓" * max(1, round(10 * v / peak)) if peak else ""
        lines.append(f"<code>{date[5:]}</code> {bar} {v:.1f} m³/s")
    if f.trend_pct is not None:
        arrow = "↗️" if f.trend_pct > 5 else ("↘️" if f.trend_pct < -5 else "➡️")
        lines.append("")
        lines.append(t(lang, "flood_line", discharge=f"{vals[0][1]:.1f} m³/s",
                       trend=f"{arrow} {f.trend_pct:+.0f}%"))
    if f.trend_pct is not None and f.trend_pct >= 60:
        lines.append(t(lang, "alert_flood", pct=f"{f.trend_pct:.0f}"))
        lines.append(t(lang, "alert_flood_detail"))
    lines.append("")
    lines.append(t(lang, "source_note", sources="Open-Meteo Flood (GloFAS)"))
    return clamp_text("\n".join(lines))
