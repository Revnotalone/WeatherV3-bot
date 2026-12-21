# -*- coding: utf-8 -*-
"""Provider: MET Norway (Locationforecast 2.0) — pembanding independen.

Kenapa dipakai? MET Norway (ECMWF-based, operasional oleh Norwegian
Meteorological Institute) memberi prakiraan per jam dengan resolusi 1 km
untuk lokasi mana pun di dunia, gratis, dan tidak bergantung pada Open-Meteo.
Kehadirannya membuat konsensus punya sumber yang benar-benar independen.

Syarat: User-Agent harus menyertakan kontak asli (sudah di config).
"""
from __future__ import annotations

import logging
from typing import Optional
from zoneinfo import ZoneInfo

import config
from core.http import FetchResult, HttpClient, ProviderError
from core.models import Current, Hour, Location, ModelForecast
from core.safe import safe_float
from core.timefmt import parse_iso
from core.wmo import metno_to_wmo

logger = logging.getLogger("weatherbot.providers.metno")

METNO_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"


class MetNoProvider:
    name = "MET Norway"

    def __init__(self, http: HttpClient):
        self.http = http

    async def get_forecast(self, loc: Location, hours: int = 48) -> Optional[ModelForecast]:
        key = f"{loc.lat:.3f}_{loc.lon:.3f}"
        try:
            r: FetchResult = await self.http.fetch_json(
                METNO_URL,
                source="MET Norway",
                params={"lat": loc.lat, "lon": loc.lon},
                headers={"User-Agent": config.METNO_USER_AGENT},
                cache_ns="__metno", cache_key=key, ttl=config.TTL_FORECAST,
            )
        except ProviderError as exc:
            logger.debug("MET Norway gagal: %s", exc)
            return None

        d = r.data or {}
        props = d.get("properties") or {}
        series = props.get("timeseries") or []
        if not series:
            return None

        tz_name = loc.timezone or "Asia/Jakarta"
        zi = ZoneInfo(tz_name)
        hourly: list[Hour] = []
        current: Optional[Current] = None

        for entry in series[: hours + 1]:
            dt = parse_iso(entry.get("time"))
            if dt is None:
                continue
            local = dt.astimezone(zi)
            data = entry.get("data") or {}
            instant = (data.get("instant") or {}).get("details") or {}
            next1 = (data.get("next_1_hours") or {})
            symbol = (next1.get("summary") or {}).get("symbol_code") or ""
            precip = (next1.get("details") or {}).get("precipitation_amount")

            # CATATAN: `Hour` tidak punya field tekanan udara — dulu baris
            # `pressure_hpa=...` di sini membuat TypeError dan SELURUH provider
            # MET Norway selalu gagal (tidak pernah masuk sources_used).
            speed_ms = safe_float(instant.get("wind_speed"))
            hour = Hour(
                time=local,
                temp_c=safe_float(instant.get("air_temperature")),
                humidity=safe_float(instant.get("relative_humidity")),
                wind_kmh=speed_ms * 3.6 if speed_ms is not None else None,
                wind_dir=safe_float(instant.get("wind_from_direction")),
                cloud_pct=safe_float(instant.get("cloud_area_fraction")),
                precip_mm=safe_float(precip),
                code=metno_to_wmo(symbol) if symbol else None,
            )
            hourly.append(hour)

            if current is None:
                current = Current(
                    time=local.isoformat(),
                    temp_c=hour.temp_c,
                    humidity=hour.humidity,
                    wind_kmh=hour.wind_kmh,
                    wind_dir=hour.wind_dir,
                    cloud_pct=hour.cloud_pct,
                    pressure_hpa=safe_float(instant.get("air_pressure_at_sea_level")),
                    precip_mm=hour.precip_mm,
                    code=hour.code,
                    is_day=not symbol.endswith("_night"),
                    source="MET Norway",
                )

        return ModelForecast(model="metno", current=current, hourly=hourly)
