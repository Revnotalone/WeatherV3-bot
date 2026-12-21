# -*- coding: utf-8 -*-
"""Provider: USGS Earthquake API — cross-check gempa BMKG.

Kenapa perlu? BMKG kadang terlambat beberapa menit, dan USGS punya katalog
global yang lengkap dengan parameter (magnitudo, kedalaman, tsunami flag)
sehingga kita bisa membandingkan. Kita ambil hanya gempa di wilayah
Indonesia (bbox) dalam 7 hari terakhir dengan M ≥ 4.5.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

import config
from core.geo import haversine_km
from core.http import FetchResult, HttpClient, ProviderError
from core.models import Location, Quake
from core.safe import safe_float

logger = logging.getLogger("weatherbot.providers.usgs")

USGS_QUERY = "https://earthquake.usgs.gov/fdsnws/event/1/query"
# Bounding box Indonesia (termasuk Papua, Aceh, NTT)
ID_BBOX = {"minlatitude": -12.0, "maxlatitude": 7.0, "minlongitude": 94.0, "maxlongitude": 142.0}
USGS_FEED = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_week.geojson"


class UsgsProvider:
    name = "USGS"

    def __init__(self, http: HttpClient):
        self.http = http

    async def get_quakes(self, limit: int = 20, min_magnitude: float = 4.5, days: int = 7) -> list[Quake]:
        start = (date.today() - timedelta(days=days)).isoformat()
        params = {
            "format": "geojson", "starttime": start,
            "minmagnitude": min_magnitude,
            **ID_BBOX,
            "orderby": "time", "limit": limit,
        }
        try:
            r: FetchResult = await self.http.fetch_json(
                USGS_QUERY, source="USGS", params=params,
                cache_ns="__usgs", cache_key=f"{start}_{min_magnitude}_{limit}",
                ttl=config.TTL_QUAKE * 3,
            )
        except ProviderError as exc:
            logger.debug("USGS gagal: %s", exc)
            return []

        features = (r.data or {}).get("features") or []
        out: list[Quake] = []
        for f in features:
            props = f.get("properties") or {}
            geom = (f.get("geometry") or {}).get("coordinates") or []
            mag = safe_float(props.get("mag"))
            if mag is None:
                continue
            lon = safe_float(geom[0]) if len(geom) > 0 else 0.0
            lat = safe_float(geom[1]) if len(geom) > 1 else 0.0
            depth = safe_float(geom[2]) if len(geom) > 2 else 0.0
            ts_ms = props.get("time")
            try:
                from datetime import datetime, timezone
                ts = datetime.fromtimestamp(float(ts_ms) / 1000, tz=timezone.utc).isoformat()
            except (TypeError, ValueError):
                ts = ""
            q = Quake(
                id=str(props.get("ids") or props.get("code") or f"usgs_{ts}"),
                time_utc=ts or "",
                time_local="",
                magnitude=mag,
                depth_km=depth or 0.0,
                lat=lat or 0.0,
                lon=lon or 0.0,
                region=str(props.get("place") or "—"),
                potential=str(props.get("alert") or ""),
                felt=str(props.get("felt") or ""),
                source="USGS",
                url=str(props.get("url") or ""),
                tsunami=bool(props.get("tsunami")),
            )
            out.append(q)
        return out

    @staticmethod
    def distance_from(loc: Location, quake: Quake) -> float:
        return haversine_km(loc.lat, loc.lon, quake.lat, quake.lon)
