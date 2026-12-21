# -*- coding: utf-8 -*-
"""Matematika geografis murni (tanpa I/O) — mudah dites."""
from __future__ import annotations

import math
from typing import Iterable

EARTH_RADIUS_KM = 6371.0088

COMPASS_ID = [
    "Utara", "Utara-Timur Laut", "Timur Laut", "Timur-Timur Laut",
    "Timur", "Timur-Tenggara", "Tenggara", "Selatan-Tenggara",
    "Selatan", "Selatan-Barat Daya", "Barat Daya", "Barat-Barat Daya",
    "Barat", "Barat-Barat Laut", "Barat Laut", "Utara-Barat Laut",
]
COMPASS_EN = [
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Jarak great-circle dalam kilometer."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Arah dari titik 1 ke titik 2 (0-360 derajat, 0 = Utara)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def compass(deg: float | None, lang: str = "id") -> str:
    if deg is None:
        return "-"
    idx = int((deg % 360) / 22.5 + 0.5) % 16
    return (COMPASS_ID if lang == "id" else COMPASS_EN)[idx]


def compass_short(deg: float | None) -> str:
    if deg is None:
        return "-"
    return COMPASS_EN[int((deg % 360) / 22.5 + 0.5) % 16]


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def normalize_lon(lon: float) -> float:
    while lon > 180:
        lon -= 360
    while lon < -180:
        lon += 360
    return lon


def valid_coords(lat: float, lon: float) -> bool:
    return -90 <= lat <= 90 and -180 <= lon <= 180


# Alias eksplisit supaya nama fungsi jelas di sisi pemanggil.
validate_coords = valid_coords


def bbox_around(lat: float, lon: float, radius_km: float) -> tuple[float, float, float, float]:
    """Kotak pembatas (minlat, maxlat, minlon, maxlon) untuk query radius."""
    dlat = radius_km / 111.32
    coslat = max(0.05, math.cos(math.radians(lat)))
    dlon = radius_km / (111.32 * coslat)
    return (
        clamp(lat - dlat, -90, 90),
        clamp(lat + dlat, -90, 90),
        normalize_lon(lon - dlon),
        normalize_lon(lon + dlon),
    )


def nearest_index(values: Iterable[float], target: float) -> int:
    best_i, best_d = 0, float("inf")
    for i, v in enumerate(values):
        d = abs(v - target)
        if d < best_d:
            best_i, best_d = i, d
    return best_i
