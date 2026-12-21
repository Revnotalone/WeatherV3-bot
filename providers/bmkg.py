# -*- coding: utf-8 -*-
"""Provider: BMKG (Badan Meteorologi, Klimatologi, dan Geofisika).

Endpoint yang TERBUKTI HIDUP (des 2026):
  - Prakiraan per desa : GET https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4=<kode>
        (butuh adm4 dari wilayah.id; adm1/adm2/adm3 → 403 Cloudflare)
  - Gempa terbaru      : data.bmkg.go.id/DataMKG/TEWS/autogempa.json
  - Gempa M5+ terkini  : gempaterkini.json
  - Gempa dirasakan    : gempadirasakan.json

Endpoint MATI (jangan dipakai):
  - MEWS/warning/WarningCuaca.xml (301 → Cloudflare 403)

Semua field diubah ke model ternormalisasi. Prakiraan BMKG per adm4
dipetakan ke WMO code lewat core.wmo.bmkg_to_wmo.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

import config
from core.http import FetchResult, HttpClient, ProviderError
from core.models import BmkgForecast, Quake
from core.safe import safe_float, safe_int
from core.wmo import bmkg_to_wmo

logger = logging.getLogger("weatherbot.providers.bmkg")

BMKG_FORECAST_URL = "https://api.bmkg.go.id/publik/prakiraan-cuaca"
AUTOGEMPA = "https://data.bmkg.go.id/DataMKG/TEWS/autogempa.json"
GEMPATERKINI = "https://data.bmkg.go.id/DataMKG/TEWS/gempaterkini.json"
GEMPADIRASAKAN = "https://data.bmkg.go.id/DataMKG/TEWS/gempadirasakan.json"


class BmkgProvider:
    name = "BMKG"

    def __init__(self, http: HttpClient):
        self.http = http

    # ---------------------------------------------------------------- forecast --
    async def get_forecast(self, adm4: str, lang: str = "id") -> Optional[BmkgForecast]:
        """Prakiraan resmi BMKG per desa. Return None kalau adm4 belum ada/gagal."""
        if not adm4:
            return None
        try:
            r: FetchResult = await self.http.fetch_json(
                BMKG_FORECAST_URL,
                source="BMKG Prakiraan",
                params={"adm4": adm4},
                cache_ns="__bmkg_fc", cache_key=adm4,
                ttl=config.TTL_FORECAST,
            )
        except ProviderError as exc:
            logger.debug("BMKG forecast gagal adm4=%s: %s", adm4, exc)
            return None

        d = r.data or {}
        lokasi = d.get("lokasi") or {}
        data = d.get("data") or []
        if not data:
            return None
        cuaca = data[0].get("cuaca") or []

        fc = BmkgForecast(
            adm4=adm4,
            village=lokasi.get("desa") or "",
            district=lokasi.get("kecamatan") or "",
            city=lokasi.get("kotkab") or "",
            province=lokasi.get("provinsi") or "",
            lat=safe_float(lokasi.get("lat")) or 0.0,
            lon=safe_float(lokasi.get("lon")) or 0.0,
            fetched_at=datetime.now(timezone.utc).isoformat(),
        )
        for day in cuaca:
            rows: list[dict[str, Any]] = []
            for entry in day:
                wmo = bmkg_to_wmo(safe_int(entry.get("weather")))
                row = {
                    "datetime": entry.get("local_datetime") or entry.get("utc_datetime") or "",
                    "t": safe_float(entry.get("t")),
                    "humidity": safe_float(entry.get("hu")),
                    "code": wmo,
                    "desc": (entry.get("weather_desc_en") if lang == "en" else entry.get("weather_desc")) or "",
                    "wind_kmh": safe_float(entry.get("ws")),
                    "wind_dir": safe_float(entry.get("wd_deg")),
                    "wind_dir_text": entry.get("wd") or "",
                    "cloud_pct": safe_float(entry.get("tcc")),
                    "visibility_text": entry.get("vs_text") or "",
                }
                rows.append(row)
            if rows:
                fc.days.append(rows)
        return fc if fc.days else None

    # ---------------------------------------------------------------- quakes --
    @staticmethod
    def _parse_quake(item: dict[str, Any], source: str = "BMKG") -> Optional[Quake]:
        """Satu item gempa BMKG → Quake."""
        if not item:
            return None
        mag = safe_float(item.get("Magnitude"))
        if mag is None:
            return None
        coords_raw = str(item.get("Coordinates") or "")
        lat = lon = 0.0
        if "," in coords_raw:
            parts = coords_raw.split(",")
            lat = safe_float(parts[0].strip()) or 0.0
            lon = safe_float(parts[1].strip()) or 0.0
        region = str(item.get("Wilayah") or "").strip()
        potential = str(item.get("Potensi") or "").strip()
        tsunami = "tsunami" in potential.lower() and "tidak" not in potential.lower()
        qid = (
            str(item.get("DateTime") or "")
            or f"{item.get('Tanggal', '')}_{item.get('Jam', '')}"
            or f"{mag}_{coords_raw}"
        )
        return Quake(
            id=qid,
            time_utc=str(item.get("DateTime") or ""),
            time_local=f"{item.get('Tanggal', '')} {item.get('Jam', '')}".strip(),
            magnitude=mag,
            depth_km=safe_float(str(item.get("Kedalaman", "")).replace("km", "").strip()) or 0.0,
            lat=lat, lon=lon,
            region=region,
            potential=potential,
            felt=str(item.get("Dirasakan") or ""),
            source=source,
            tsunami=tsunami,
        )

    async def get_quake_latest(self) -> Optional[Quake]:
        try:
            r = await self.http.fetch_json(
                AUTOGEMPA, source="BMKG Gempa",
                cache_ns="__bmkg_quake", cache_key="latest", ttl=config.TTL_QUAKE,
            )
        except ProviderError as exc:
            logger.debug("BMKG latest quake gagal: %s", exc)
            return None
        item = ((r.data or {}).get("Infogempa") or {}).get("gempa") or {}
        return self._parse_quake(item, "BMKG")

    async def get_quake_recent(self, limit: int = 10) -> list[Quake]:
        try:
            r = await self.http.fetch_json(
                GEMPATERKINI, source="BMKG Gempa M5+",
                cache_ns="__bmkg_quake", cache_key="m5", ttl=config.TTL_QUAKE * 2,
            )
        except ProviderError as exc:
            logger.debug("BMKG M5+ gagal: %s", exc)
            return []
        items = ((r.data or {}).get("Infogempa") or {}).get("gempa") or []
        if isinstance(items, dict):
            items = [items]
        out = []
        for it in items[:limit]:
            q = self._parse_quake(it, "BMKG")
            if q:
                out.append(q)
        return out

    async def get_quake_felt(self, limit: int = 10) -> list[Quake]:
        try:
            r = await self.http.fetch_json(
                GEMPADIRASAKAN, source="BMKG Gempa Dirasakan",
                cache_ns="__bmkg_quake", cache_key="felt", ttl=config.TTL_QUAKE * 2,
            )
        except ProviderError as exc:
            logger.debug("BMKG dirasakan gagal: %s", exc)
            return []
        items = ((r.data or {}).get("Infogempa") or {}).get("gempa") or []
        if isinstance(items, dict):
            items = [items]
        out = []
        for it in items[:limit]:
            q = self._parse_quake(it, "BMKG")
            if q:
                out.append(q)
        return out
