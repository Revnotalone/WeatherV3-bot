# -*- coding: utf-8 -*-
"""Serialisasi Location <-> dict user (untuk last location & favorit)."""
from __future__ import annotations

from typing import Any, Optional

import config
from core.models import Location


def loc_to_dict(loc: Location) -> dict[str, Any]:
    return {
        "name": loc.name,
        "query": loc.query,
        "lat": loc.lat,
        "lon": loc.lon,
        "timezone": loc.timezone,
        "country": loc.country,
        "admin1": loc.admin1,
        "adm4": loc.adm4,
    }


def loc_from_dict(d: dict[str, Any] | None) -> Optional[Location]:
    if not d:
        return None
    try:
        lat = float(d.get("lat"))
        lon = float(d.get("lon"))
    except (TypeError, ValueError):
        return None
    return Location(
        query=d.get("query") or d.get("name") or f"{lat},{lon}",
        name=d.get("name") or d.get("query") or "?",
        lat=lat, lon=lon,
        timezone=d.get("timezone") or config.DEFAULT_TIMEZONE,
        country=d.get("country") or "",
        admin1=d.get("admin1") or "",
        adm4=d.get("adm4"),
        geocode_source="saved",
    )


def loc_from_user(user: dict[str, Any]) -> Optional[Location]:
    """Ambil lokasi terakhir user dari field last_*."""
    lat, lon = user.get("last_lat"), user.get("last_lon")
    if lat is None or lon is None:
        return None
    try:
        lat_f, lon_f = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    return Location(
        query=user.get("last_query") or user.get("last_city") or f"{lat_f},{lon_f}",
        name=user.get("last_city") or user.get("last_query") or "?",
        lat=lat_f, lon=lon_f,
        timezone=user.get("last_tz") or config.DEFAULT_TIMEZONE,
        adm4=user.get("last_adm4"),
        geocode_source="saved",
    )


def user_location_fields(loc: Location) -> dict[str, Any]:
    """Field yang disimpan ke storage saat lokasi terakhir berubah."""
    return {
        "last_city": loc.name,
        "last_query": loc.query,
        "last_lat": loc.lat,
        "last_lon": loc.lon,
        "last_adm4": loc.adm4,
        "last_tz": loc.timezone,
    }


def favorite_entry(loc: Location) -> dict[str, Any]:
    return {
        "name": loc.name,
        "query": loc.query,
        "lat": loc.lat,
        "lon": loc.lon,
        "adm4": loc.adm4,
        "tz": loc.timezone,
        "admin1": loc.admin1,
    }


def loc_from_favorite(fav: dict[str, Any]) -> Optional[Location]:
    return loc_from_dict({
        "name": fav.get("name"),
        "query": fav.get("query") or fav.get("name"),
        "lat": fav.get("lat"),
        "lon": fav.get("lon"),
        "adm4": fav.get("adm4"),
        "timezone": fav.get("tz"),
        "admin1": fav.get("admin1"),
    })
