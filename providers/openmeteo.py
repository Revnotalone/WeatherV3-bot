# -*- coding: utf-8 -*-
"""Provider: Open-Meteo.

Empat layanan dengan API key nol:
  1. Forecast multi-model (`models=...`) — 8 model sekaligus dalam satu
     panggilan, plus current, hourly, daily.
  2. Ensemble (51 anggota ECMWF) — probabilitas hujan berbasis sebaran
     anggota, bukan sekadar angka probabilitas satu model.
  3. Air quality (European + US AQI, polutan).
  4. Flood (debit sungai), marine (gelombang & SST), archive (iklim 30 hari),
     minutely_15 (nowcast 15-menitan untuk 6 jam).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo

import config
from core.http import FetchResult, HttpClient, ProviderError
from core.models import (
    AirQuality,
    Consensus,
    Current,
    Day,
    Flood,
    Hour,
    Location,
    Marine,
    ModelForecast,
)
from core.safe import safe_float, safe_int
from core.timefmt import parse_iso

logger = logging.getLogger("weatherbot.providers.openmeteo")

BASE = "https://api.open-meteo.com/v1/forecast"
ENSEMBLE = "https://ensemble-api.open-meteo.com/v1/ensemble"
AIR = "https://air-quality-api.open-meteo.com/v1/air-quality"
FLOOD = "https://flood-api.open-meteo.com/v1/flood"
MARINE = "https://marine-api.open-meteo.com/v1/marine"
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"

CURRENT_FIELDS = (
    "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,"
    "weather_code,cloud_cover,pressure_msl,wind_speed_10m,wind_direction_10m,wind_gusts_10m,"
    "uv_index,dew_point_2m,visibility"
)
HOURLY_FIELDS = (
    "temperature_2m,apparent_temperature,precipitation_probability,precipitation,weather_code,"
    "wind_speed_10m,wind_direction_10m,wind_gusts_10m,uv_index,visibility,relative_humidity_2m,"
    "dew_point_2m,cloud_cover"
)
DAILY_FIELDS = (
    "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,uv_index_max,"
    "precipitation_sum,precipitation_probability_max,wind_speed_10m_max,wind_gusts_10m_max,"
    "daylight_duration"
)


def _tz(loc: Location) -> str:
    return loc.timezone or "Asia/Jakarta"


def _nearest_hour(hourly: list[Hour], ref_time: Optional[datetime] = None) -> Optional[Hour]:
    """Pilih entri Hour yang waktunya paling dekat dengan `ref_time`.

    Kenapa perlu? Blok hourly multi-model selalu mulai jam 00:00 hari ini,
    sehingga `hourly[0]` basi (bisa 18 jam lalu). Waktu di tiap Hour sudah
    timezone-aware (zona lokasi), jadi perbandingan aman.
    """
    if not hourly:
        return None
    if ref_time is None:
        ref_time = datetime.now(timezone.utc)
    best: Optional[Hour] = None
    best_delta: Optional[float] = None
    for h in hourly:
        if h.time is None:
            continue
        try:
            delta = abs((h.time.astimezone(timezone.utc) - ref_time.astimezone(timezone.utc)).total_seconds())
        except (TypeError, ValueError):
            continue
        if best_delta is None or delta < best_delta:
            best, best_delta = h, delta
    return best


def _parse_hourly_block(block: dict[str, list], prefix: str, tz_name: str) -> list[Hour]:
    """Ubah satu blok field ber-prefix model → list[Hour].

    Open-Meteo dengan `timezone=auto` mengembalikan string waktu LOKAL tanpa
    offset (mis. "2026-12-20T18:00"). Kita parse dengan assume_tz=zona lokal
    supaya tidak bergeser 7 jam.
    """
    times = block.get("time") or []
    out: list[Hour] = []
    zi = ZoneInfo(tz_name) if tz_name else timezone.utc
    for i, t in enumerate(times):
        dt = parse_iso(t, assume_tz=zi)
        if dt is None:
            continue
        local = dt.astimezone(zi)
        hour = Hour(time=local)
        for suffix, attr in (
            ("temperature_2m", "temp_c"), ("precipitation_probability", "precip_prob"),
            ("precipitation", "precip_mm"), ("weather_code", "code"),
            ("wind_speed_10m", "wind_kmh"), ("wind_direction_10m", "wind_dir"),
            ("wind_gusts_10m", "gust_kmh"), ("uv_index", "uv"),
            ("visibility", "visibility_m"), ("relative_humidity_2m", "humidity"),
            ("cloud_cover", "cloud_pct"), ("apparent_temperature", "feels_c"),
        ):
            key = f"{suffix}_{prefix}" if prefix else suffix
            values = block.get(key)
            if values is not None and i < len(values):
                setattr(hour, attr, safe_float(values[i]))
        out.append(hour)
    return out


def _parse_daily_block(block: dict[str, list], prefix: str) -> list[Day]:
    times = block.get("time") or []
    out: list[Day] = []
    for i, t in enumerate(times):
        day = Day(date=str(t)[:10])
        for suffix, attr in (
            ("weather_code", "code"), ("temperature_2m_max", "tmax_c"),
            ("temperature_2m_min", "tmin_c"), ("uv_index_max", "uv_max"),
            ("precipitation_sum", "precip_sum"), ("precipitation_probability_max", "precip_prob_max"),
            ("wind_speed_10m_max", "wind_max"), ("wind_gusts_10m_max", "gust_max"),
            ("daylight_duration", "daylight_s"),
        ):
            key = f"{suffix}_{prefix}" if prefix else suffix
            values = block.get(key)
            if values is not None and i < len(values):
                v = values[i]
                if attr in ("sunrise", "sunset"):
                    setattr(day, attr, v)
                elif attr == "code":
                    setattr(day, attr, safe_int(v))
                else:
                    setattr(day, attr, safe_float(v))
        # sunrise/sunset muncul tanpa prefix
        if "sunrise" in block and i < len(block["sunrise"]):
            day.sunrise = block["sunrise"][i]
        if "sunset" in block and i < len(block["sunset"]):
            day.sunset = block["sunset"][i]
        out.append(day)
    return out


class OpenMeteoProvider:
    name = "Open-Meteo"

    def __init__(self, http: HttpClient):
        self.http = http

    # ---------------------------------------------------------------- forecast --
    async def get_consensus(
        self, loc: Location, days: int = 3
    ) -> tuple[list[ModelForecast], Consensus]:
        """Ambil SEMUA model dalam SATU request (Open-Meteo mendukung
        `models=a,b,c`), lalu pisahkan field ber-prefix per model.

        Kenapa satu request? Hemat kuota & lebih cepat: 1 request HTTP untuk
        8 model, bukan 8 request. Rate limit Open-Meteo (600/menit) tetap
        dihormati lewat HttpClient.
        """
        tz_name = _tz(loc)
        models = config.CONSENSUS_MODELS
        key = f"{loc.lat:.3f}_{loc.lon:.3f}_consensus_{days}_{tz_name}_{len(models)}"
        try:
            r: FetchResult = await self.http.fetch_json(
                BASE,
                source="Open-Meteo Multi-Model",
                params={
                    "latitude": loc.lat, "longitude": loc.lon, "timezone": "auto",
                    "current": "temperature_2m,weather_code,wind_speed_10m,"
                               "apparent_temperature,relative_humidity_2m",
                    "hourly": "temperature_2m,precipitation_probability,precipitation,weather_code,"
                              "wind_speed_10m",
                    "daily": "temperature_2m_max,temperature_2m_min,weather_code,"
                             "precipitation_sum,precipitation_probability_max",
                    "models": ",".join(models),
                    "forecast_days": days,
                },
                cache_ns="__om_consensus", cache_key=key, ttl=config.TTL_FORECAST,
            )
        except ProviderError as exc:
            logger.warning("consensus gagal: %s", exc)
            return [], Consensus()

        d = r.data or {}
        if not isinstance(d, dict):
            return [], Consensus()

        cur = d.get("current") or {}
        hourly = d.get("hourly") or {}
        daily = d.get("daily") or {}
        multi = any(k.endswith(f"_{models[0]}") for k in hourly)
        # Waktu acuan = "sekarang" dalam zona lokasi (kalau gagal, UTC).
        try:
            ref_time = datetime.now(ZoneInfo(tz_name))
        except Exception:  # noqa: BLE001
            ref_time = datetime.now(timezone.utc)

        results: list[ModelForecast] = []
        for model in models:
            prefix = model if multi else ""
            cur_key = (lambda name: cur.get(f"{name}_{model}") if multi else cur.get(name))
            current = Current(
                time=cur.get("time"),
                temp_c=safe_float(cur_key("temperature_2m")),
                feels_c=safe_float(cur_key("apparent_temperature")),
                humidity=safe_float(cur_key("relative_humidity_2m")),
                code=safe_int(cur_key("weather_code")),
                wind_kmh=safe_float(cur_key("wind_speed_10m")),
                source=model,
            )
            model_hourly = _parse_hourly_block(hourly, prefix, tz_name)
            model_daily = _parse_daily_block(daily, prefix)
            # `current` multi-model TIDAK ber-prefix (berisi nilai best-match),
            # jadi untuk tiap model kita pakai jam TERDEKAT dengan waktu
            # sekarang dari hourly-nya (bukan jam 00:00 hari ini).
            if current.temp_c is None and model_hourly:
                first = _nearest_hour(model_hourly, ref_time) or model_hourly[0]
                current.time = first.time.isoformat()
                current.temp_c = first.temp_c
                current.code = first.code
                current.wind_kmh = first.wind_kmh
                current.humidity = first.humidity
                current.feels_c = first.feels_c
            ok = current.temp_c is not None or any(h.temp_c is not None for h in model_hourly)
            results.append(ModelForecast(
                model=model, current=current, hourly=model_hourly, daily=model_daily,
                ok=ok, error="" if ok else "data kosong",
            ))

        ok_models = [m for m in results if m.ok]
        return results, self.compute_consensus(ok_models, ref_time=ref_time)

    # ---------------------------------------------------------------- consensus --
    @staticmethod
    def compute_consensus(
        models: list[ModelForecast], ref_time: Optional[datetime] = None
    ) -> Consensus:
        """Hitung median/spread suhu sekarang + sebaran model.

        Metode:
          - Suhu: median suhu current semua model yang tersedia; spread = max-min.
          - Agreement: persentase model yang berada dalam ±1,5°C dari median.
          - Hujan: median dari `precipitation_probability` jam TERDEKAT
            (terhadap `ref_time`) semua model — bukan jam 00:00.
          - Per model: ringkasan untuk ditampilkan di /banding.
        """
        con = Consensus(models=[m.model for m in models if m.ok])
        if not models:
            return con

        def pick(m: ModelForecast) -> Optional[Hour]:
            return _nearest_hour(m.hourly, ref_time) if m.hourly else None

        temps: list[tuple[str, float]] = []
        for m in models:
            t = None
            if m.current and m.current.temp_c is not None:
                t = m.current.temp_c
            else:
                h = pick(m)
                t = h.temp_c if h else None
            if t is not None:
                temps.append((m.model, t))

        if temps:
            values = sorted(v for _, v in temps)
            n = len(values)
            median = values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2
            lo, hi = values[0], values[-1]
            spread = hi - lo
            agree = sum(1 for v in values if abs(v - median) <= 1.5) / n * 100
            con.temp_median_c = round(median, 1)
            con.temp_min_c = round(lo, 1)
            con.temp_max_c = round(hi, 1)
            con.temp_now_spread_c = round(spread, 1)
            con.temp_agreement_pct = round(agree)

        # Hujan: ambil probabilitas jam terdekat dari tiap model
        rain_probs: list[float] = []
        rain_mm: list[float] = []
        winds: list[float] = []
        for m in models:
            h = pick(m)
            if h is None:
                continue
            if h.precip_prob is not None:
                rain_probs.append(h.precip_prob)
            if h.precip_mm is not None:
                rain_mm.append(h.precip_mm)
            if h.wind_kmh is not None:
                winds.append(h.wind_kmh)
        if rain_probs:
            ordered = sorted(rain_probs)
            n = len(ordered)
            # SENGAJA upper-median (ordered[n//2]): untuk jumlah model genap
            # ambil nilai yang lebih tinggi supaya peringatan hujan cenderung
            # waspada, bukan meremehkan. Untuk temperatur dipakai median murni.
            con.rain_prob_pct = round(ordered[n // 2])
            # Confidence = seberapa seragam model tentang hujan (>40% vs <40%)
            pos = sum(1 for p in ordered if p >= config.RAIN_PROB_NOTABLE)
            con.rain_confidence_pct = round(max(pos, n - pos) / n * 100)
        if rain_mm:
            rain_mm.sort()
            con.rain_mm_median = round(rain_mm[len(rain_mm) // 2], 2)
        if winds:
            winds.sort()
            con.wind_median_kmh = round(winds[len(winds) // 2], 1)

        # Per-model rows
        for m in models:
            h = pick(m)
            t = m.current.temp_c if m.current else None
            if t is None and h is not None:
                t = h.temp_c
            code = m.current.code if m.current else None
            if code is None and h is not None:
                code = h.code
            prob = h.precip_prob if h is not None else None
            con.per_model.append({
                "model": m.model,
                "label": config.MODEL_LABELS.get(m.model, m.model),
                "temp_c": t,
                "code": code,
                "precip_prob": prob,
                "wind_kmh": (m.current.wind_kmh if m.current and m.current.wind_kmh is not None
                             else (h.wind_kmh if h is not None else None)),
            })
        return con

    # ---------------------------------------------------------------- primary --
    async def get_primary(self, loc: Location, days: int = 7) -> Optional[ModelForecast]:
        """Forecast utama (tanpa models= → Open-Meteo best-match, resolusi
        tinggi 1–2 km). Dipakai untuk angka jam-jaman & harian utama."""
        tz_name = _tz(loc)
        key = f"{loc.lat:.3f}_{loc.lon:.3f}_best_{days}_{tz_name}"
        try:
            r = await self.http.fetch_json(
                BASE,
                source="Open-Meteo",
                params={
                    "latitude": loc.lat, "longitude": loc.lon, "timezone": "auto",
                    "current": CURRENT_FIELDS, "hourly": HOURLY_FIELDS,
                    "daily": DAILY_FIELDS, "forecast_days": days,
                },
                cache_ns="__om_primary", cache_key=key, ttl=config.TTL_FORECAST,
            )
        except ProviderError as exc:
            logger.warning("primary forecast gagal: %s", exc)
            return None

        d = r.data or {}
        cur = d.get("current") or {}
        current = Current(
            time=cur.get("time"),
            temp_c=safe_float(cur.get("temperature_2m")),
            feels_c=safe_float(cur.get("apparent_temperature")),
            humidity=safe_float(cur.get("relative_humidity_2m")),
            code=safe_int(cur.get("weather_code")),
            is_day=bool(cur.get("is_day", 1)),
            wind_kmh=safe_float(cur.get("wind_speed_10m")),
            wind_dir=safe_float(cur.get("wind_direction_10m")),
            gust_kmh=safe_float(cur.get("wind_gusts_10m")),
            pressure_hpa=safe_float(cur.get("pressure_msl")),
            cloud_pct=safe_float(cur.get("cloud_cover")),
            precip_mm=safe_float(cur.get("precipitation")),
            visibility_m=safe_float(cur.get("visibility")),
            dewpoint_c=safe_float(cur.get("dew_point_2m")),
            uv=safe_float(cur.get("uv_index")),
            source="Open-Meteo",
        )
        hourly = _parse_hourly_block(d.get("hourly") or {}, "", tz_name)
        daily = _parse_daily_block(d.get("daily") or {}, "")
        return ModelForecast(model="best_match", current=current, hourly=hourly, daily=daily)

    # ---------------------------------------------------------------- ensemble --
    async def get_ensemble(self, loc: Location) -> dict[str, Any]:
        """Sebaran 51 anggota ensemble ECMWF → probabilitas hujan berbasis
        hitungan anggota (lebih jujur daripada satu angka probabilitas)."""
        key = f"{loc.lat:.3f}_{loc.lon:.3f}_{config.ENSEMBLE_MODEL}"
        try:
            r = await self.http.fetch_json(
                ENSEMBLE,
                source="Open-Meteo Ensemble",
                params={
                    "latitude": loc.lat, "longitude": loc.lon, "timezone": "auto",
                    "hourly": "precipitation", "models": config.ENSEMBLE_MODEL,
                    "forecast_days": 3,
                },
                cache_ns="__om_ensemble", cache_key=key, ttl=config.TTL_ENSEMBLE,
            )
        except ProviderError as exc:
            logger.warning("ensemble gagal: %s", exc)
            return {}

        d = r.data or {}
        hourly = d.get("hourly") or {}
        times = hourly.get("time") or []
        member_keys = [k for k in hourly if k.startswith("precipitation_")]
        if not times or not member_keys:
            return {}

        # Probabilitas hujan per jam = fraksi anggota dengan presipitasi > ambang
        probs: list[int | None] = []
        members_rain: list[int] = []
        for i in range(len(times)):
            count = 0
            total = 0
            for mk in member_keys:
                arr = hourly.get(mk) or []
                if i >= len(arr):
                    continue
                v = safe_float(arr[i])
                if v is None:
                    continue
                total += 1
                if v >= config.RAIN_MM_THRESHOLD:
                    count += 1
            if total == 0:
                probs.append(None)
                members_rain.append(0)
            else:
                probs.append(round(count / total * 100))
                members_rain.append(count)

        # puncak 6 jam pertama
        first6 = [p for p in probs[:6] if p is not None]
        peak6 = max(first6) if first6 else None
        peak_members = 0
        if first6:
            idx = probs.index(peak6)
            peak_members = members_rain[idx] if idx < len(members_rain) else 0

        return {
            "times": times,
            "probs": probs,
            "members": len(member_keys),
            "first6_peak": peak6,
            "first6_peak_members": peak_members,
        }

    # ---------------------------------------------------------------- nowcast --
    async def get_nowcast(self, loc: Location) -> list[Hour]:
        """Minutely 15-menitan 6 jam ke depan (resolusi tinggi)."""
        tz_name = _tz(loc)
        key = f"{loc.lat:.3f}_{loc.lon:.3f}"
        try:
            r = await self.http.fetch_json(
                BASE,
                source="Open-Meteo Nowcast",
                params={
                    "latitude": loc.lat, "longitude": loc.lon, "timezone": "auto",
                    "minutely_15": "precipitation,precipitation_probability,weather_code,temperature_2m",
                    "forecast_days": 1,
                },
                cache_ns="__om_nowcast", cache_key=key, ttl=config.TTL_NOWCAST,
            )
        except ProviderError as exc:
            logger.debug("nowcast gagal: %s", exc)
            return []

        m = (r.data or {}).get("minutely_15") or {}
        times = m.get("time") or []
        zi = ZoneInfo(tz_name) if tz_name else timezone.utc
        out: list[Hour] = []
        temps = m.get("temperature_2m") or []
        codes = m.get("weather_code") or []
        probs = m.get("precipitation_probability") or []
        precs = m.get("precipitation") or []
        for i, t in enumerate(times):
            dt = parse_iso(t, assume_tz=zi)
            if dt is None:
                continue
            local = dt.astimezone(zi)
            hour = Hour(
                time=local,
                temp_c=safe_float(temps[i]) if i < len(temps) else None,
                code=safe_int(codes[i]) if i < len(codes) else None,
                precip_prob=safe_float(probs[i]) if i < len(probs) else None,
                precip_mm=safe_float(precs[i]) if i < len(precs) else None,
            )
            out.append(hour)
        # Hanya yang belum lewat, 6 jam ke depan
        now = datetime.now(zi)
        horizon = now.timestamp() + 6 * 3600
        out = [h for h in out if now.timestamp() - 900 <= h.time.timestamp() <= horizon]
        return out

    # ---------------------------------------------------------------- air --
    async def get_air(self, loc: Location) -> Optional[AirQuality]:
        key = f"{loc.lat:.3f}_{loc.lon:.3f}"
        try:
            r = await self.http.fetch_json(
                AIR,
                source="Open-Meteo Air Quality",
                params={
                    "latitude": loc.lat, "longitude": loc.lon, "timezone": "auto",
                    "current": "european_aqi,us_aqi,pm10,pm2_5,carbon_monoxide,"
                               "nitrogen_dioxide,sulphur_dioxide,ozone,uv_index",
                    "hourly": "pm2_5,us_aqi,european_aqi", "forecast_days": 2,
                },
                cache_ns="__om_air", cache_key=key, ttl=config.TTL_AIR,
            )
        except ProviderError as exc:
            logger.debug("air quality gagal: %s", exc)
            return None

        d = (r.data or {})
        cur = d.get("current") or {}
        hourly = d.get("hourly") or {}
        air = AirQuality(
            time=cur.get("time"),
            us_aqi=safe_float(cur.get("us_aqi")),
            eu_aqi=safe_float(cur.get("european_aqi")),
            pm2_5=safe_float(cur.get("pm2_5")),
            pm10=safe_float(cur.get("pm10")),
            co=safe_float(cur.get("carbon_monoxide")),
            no2=safe_float(cur.get("nitrogen_dioxide")),
            so2=safe_float(cur.get("sulphur_dioxide")),
            o3=safe_float(cur.get("ozone")),
            uv=safe_float(cur.get("uv_index")),
        )
        times = hourly.get("time") or []
        air.hourly = [
            {"time": t, "pm2_5": safe_float((hourly.get("pm2_5") or [None] * len(times))[i]),
             "us_aqi": safe_float((hourly.get("us_aqi") or [None] * len(times))[i]),
             "eu_aqi": safe_float((hourly.get("european_aqi") or [None] * len(times))[i])}
            for i, t in enumerate(times)
        ]
        return air

    # ---------------------------------------------------------------- flood --
    async def get_flood(self, loc: Location) -> Optional[Flood]:
        key = f"{loc.lat:.3f}_{loc.lon:.3f}"
        try:
            r = await self.http.fetch_json(
                FLOOD,
                source="Open-Meteo Flood",
                params={
                    "latitude": loc.lat, "longitude": loc.lon, "timezone": "auto",
                    "daily": "river_discharge,river_discharge_max,river_discharge_mean",
                    "forecast_days": 7,
                },
                cache_ns="__om_flood", cache_key=key, ttl=config.TTL_FLOOD,
            )
        except ProviderError as exc:
            logger.debug("flood gagal: %s", exc)
            return None

        daily = (r.data or {}).get("daily") or {}
        dates = [str(x)[:10] for x in (daily.get("time") or [])]
        mean = [safe_float(x) for x in (daily.get("river_discharge") or [])]
        mx = [safe_float(x) for x in (daily.get("river_discharge_max") or [])]
        trend = None
        vals = [v for v in mean if v is not None]
        if len(vals) >= 2 and vals[0]:
            trend = round((vals[1] - vals[0]) / max(vals[0], 0.01) * 100, 1)
        return Flood(dates=dates, discharge=mean, discharge_max=mx, trend_pct=trend)

    # ---------------------------------------------------------------- marine --
    async def get_marine(self, loc: Location) -> Optional[Marine]:
        """Data gelombang hanya bermakna di dekat laut; Open-Meteo mengembalikan
        angka darat juga — kita pakai sebagai perkiraan pesisir terdekat."""
        key = f"{loc.lat:.3f}_{loc.lon:.3f}"
        try:
            r = await self.http.fetch_json(
                MARINE,
                source="Open-Meteo Marine",
                params={
                    "latitude": loc.lat, "longitude": loc.lon, "timezone": "auto",
                    "current": "wave_height,wave_direction,wave_period,swell_wave_height,"
                               "sea_surface_temperature",
                },
                cache_ns="__om_marine", cache_key=key, ttl=config.TTL_MARINE,
            )
        except ProviderError as exc:
            logger.debug("marine gagal: %s", exc)
            return None

        cur = (r.data or {}).get("current") or {}
        marine = Marine(
            wave_height_m=safe_float(cur.get("wave_height")),
            wave_dir=safe_float(cur.get("wave_direction")),
            wave_period_s=safe_float(cur.get("wave_period")),
            swell_height_m=safe_float(cur.get("swell_wave_height")),
            sst_c=safe_float(cur.get("sea_surface_temperature")),
        )
        return marine

    # ---------------------------------------------------------------- climate --
    async def get_climate(self, loc: Location, days: int = 14) -> list[dict[str, Any]]:
        """Rata-rata iklim 30 hari terakhir (observasi) untuk konteks 'normal'. """
        from datetime import date, timedelta
        end = date.today() - timedelta(days=2)
        start = end - timedelta(days=29)
        key = f"{loc.lat:.3f}_{loc.lon:.3f}_{start}_{end}"
        try:
            r = await self.http.fetch_json(
                ARCHIVE,
                source="Open-Meteo Archive",
                params={
                    "latitude": loc.lat, "longitude": loc.lon, "timezone": "auto",
                    "start_date": start.isoformat(), "end_date": end.isoformat(),
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
                },
                cache_ns="__om_climate", cache_key=key, ttl=config.TTL_CLIMATE,
            )
        except ProviderError:
            return []

        daily = (r.data or {}).get("daily") or {}
        dates = daily.get("time") or []
        tmax = daily.get("temperature_2m_max") or []
        tmin = daily.get("temperature_2m_min") or []
        rain = daily.get("precipitation_sum") or []
        rows = []
        for i, t in enumerate(dates):
            rows.append({
                "date": t,
                "tmax": safe_float(tmax[i]) if i < len(tmax) else None,
                "tmin": safe_float(tmin[i]) if i < len(tmin) else None,
                "rain": safe_float(rain[i]) if i < len(rain) else None,
            })
        return rows
