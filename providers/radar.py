# -*- coding: utf-8 -*-
"""Provider: RainViewer (radar hujan) + CartoDB basemap tiles.

Menghasilkan PNG peta radar: basemap gelap + tile radar berwarna,
di-crop sekitar lokasi. Semua tile di-cache (basemap 7 hari, radar 10 menit)
supaya hemat bandwidth dan tidak membanjiri server gratis.
"""
from __future__ import annotations

import asyncio
import io
import logging
import math
from datetime import datetime, timezone
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont

import config
from core.http import HttpClient, ProviderError
from core.models import Location

logger = logging.getLogger("weatherbot.providers.radar")

RAINVIEWER_META = "https://api.rainviewer.com/public/weather-maps.json"
CARTO_BASE = "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png"
CARTO_SUBS = ["a", "b", "c", "d"]

TILE_SIZE = 256


def lonlat_to_tile(lat: float, lon: float, zoom: int) -> tuple[int, int]:
    """Konversi lat/lon ke koordinat tile XYZ."""
    n = 2 ** zoom
    x = int((lon + 180.0) / 360.0 * n)
    lat_rad = math.radians(lat)
    y = int((1.0 - math.log(math.tan(lat_rad) + 1.0 / math.cos(lat_rad)) / math.pi) / 2.0 * n)
    return max(0, min(n - 1, x)), max(0, min(n - 1, y))


def lonlat_to_pixel(lat: float, lon: float, zoom: int) -> tuple[float, float]:
    """Posisi piksel global pada zoom tertentu."""
    n = 2 ** zoom
    x = (lon + 180.0) / 360.0 * n * TILE_SIZE
    lat_rad = math.radians(lat)
    y = (1.0 - math.log(math.tan(lat_rad) + 1.0 / math.cos(lat_rad)) / math.pi) / 2.0 * n * TILE_SIZE
    return x, y


class RadarProvider:
    name = "RainViewer"

    def __init__(self, http: HttpClient):
        self.http = http

    async def _meta(self) -> Optional[dict[str, Any]]:
        try:
            r = await self.http.fetch_json(
                RAINVIEWER_META, source="RainViewer",
                cache_ns="__radar", cache_key="meta", ttl=config.TTL_RADAR_META,
            )
        except ProviderError as exc:
            logger.debug("rainviewer meta gagal: %s", exc)
            return None
        return r.data

    async def _tile(self, url: str, key: str, ttl: float) -> Optional[bytes]:
        try:
            r = await self.http.fetch_bytes(
                url, source="tile", cache_ns="__tiles", cache_key=key, ttl=ttl,
            )
            return r.data
        except ProviderError:
            return None

    async def build_radar_image(
        self,
        loc: Location,
        zoom: int = 7,
        width: int = 900,
        height: int = 620,
    ) -> Optional[tuple[bytes, str]]:
        """Return (PNG bytes, label waktu radar) atau None kalau gagal."""
        meta = await self._meta()
        if not meta:
            return None
        host = meta.get("host") or "https://tilecache.rainviewer.com"
        past = (meta.get("radar") or {}).get("past") or []
        if not past:
            return None
        frame = past[-1]
        path = frame.get("path") or ""
        ts = frame.get("time")
        try:
            label = datetime.fromtimestamp(float(ts), tz=timezone.utc).astimezone().strftime("%d %b %H:%M")
        except (TypeError, ValueError):
            label = "sekarang"

        # Titik tengah piksel global
        cx, cy = lonlat_to_pixel(loc.lat, loc.lon, zoom)
        left = cx - width / 2
        top = cy - height / 2

        # Tile range yang diperlukan
        min_tx = int(left // TILE_SIZE)
        max_tx = int((left + width) // TILE_SIZE)
        min_ty = int(top // TILE_SIZE)
        max_ty = int((top + height) // TILE_SIZE)
        n = 2 ** zoom
        if min_tx < 0 or min_ty < 0 or max_tx >= n or max_ty >= n:
            # Geser agar tidak keluar peta
            zoom = max(2, zoom - 1)
            return await self.build_radar_image(loc, zoom, width, height)

        # Ambil semua tile paralel
        jobs: list[tuple[str, tuple[int, int], bool]] = []
        for tx in range(min_tx, max_tx + 1):
            for ty in range(min_ty, max_ty + 1):
                sub = CARTO_SUBS[(tx + ty) % len(CARTO_SUBS)]
                base_url = CARTO_BASE.format(s=sub, z=zoom, x=tx, y=ty)
                radar_url = f"{host}{path}/{TILE_SIZE}/{zoom}/{tx}/{ty}/2/1_1.png"
                jobs.append((base_url, (tx, ty), False))
                jobs.append((radar_url, (tx, ty), True))

        results = await asyncio.gather(
            *(self._tile(u, f"base_{zoom}_{t[0]}_{t[1]}" if not r else f"radar_{path}_{zoom}_{t[0]}_{t[1]}",
                         config.TTL_TILES if not r else config.TTL_RADAR_GIF)
              for (u, t, r) in jobs)
        )

        canvas = Image.new("RGBA", (width, height), (17, 33, 43, 255))
        tile_map: dict[tuple[int, int], dict[str, Optional[bytes]]] = {}
        for (url, pos, is_radar), data in zip(jobs, results):
            entry = tile_map.setdefault(pos, {"base": None, "radar": None})
            entry["radar" if is_radar else "base"] = data

        for (tx, ty), entry in tile_map.items():
            px = int(tx * TILE_SIZE - left)
            py = int(ty * TILE_SIZE - top)
            base_data = entry.get("base")
            if base_data:
                try:
                    tile = Image.open(io.BytesIO(base_data)).convert("RGBA")
                    canvas.alpha_composite(tile, (px, py))
                except Exception:  # noqa: BLE001 - tile rusak, lewati
                    pass
            radar_data = entry.get("radar")
            if radar_data:
                try:
                    rtile = Image.open(io.BytesIO(radar_data)).convert("RGBA")
                    canvas.alpha_composite(rtile, (px, py))
                except Exception:  # noqa: BLE001
                    pass

        # Marker lokasi
        draw = ImageDraw.Draw(canvas)
        mx, my = width / 2, height / 2
        r = 10
        draw.ellipse([mx - r, my - r, mx + r, my + r], outline=(255, 255, 255, 255), width=3)
        draw.ellipse([mx - 3, my - 3, mx + 3, my + 3], fill=(255, 60, 60, 255))

        # Label
        try:
            font = ImageFont.load_default()
        except Exception:  # noqa: BLE001
            font = None
        text = f"{loc.name} · radar {label}"
        draw.rectangle([8, height - 30, 8 + (len(text) * 7), height - 8], fill=(0, 0, 0, 170))
        if font:
            draw.text((14, height - 26), text, fill=(240, 245, 250, 255), font=font)

        buf = io.BytesIO()
        canvas.convert("RGB").save(buf, format="PNG", optimize=True)
        return buf.getvalue(), label
