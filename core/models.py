# -*- coding: utf-8 -*-
"""Model data ternormalisasi.

Semua provider mengubah respons mentahnya ke struktur di sini, sehingga
lapisan render/alert/chart tidak peduli data berasal dari BMKG, Open-Meteo,
MET Norway, USGS, atau wttr.in.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional


@dataclass(slots=True)
class Location:
    query: str                     # yang diketik user, atau "lat,lon"
    name: str                      # nama tampilan
    lat: float
    lon: float
    timezone: str = "Asia/Jakarta"
    country: str = ""
    admin1: str = ""
    elevation_m: Optional[float] = None
    adm4: Optional[str] = None     # kode desa BMKG kalau berhasil diresolusi
    geocode_source: str = ""
    is_coords: bool = False

    def label(self) -> str:
        parts = [self.name]
        if self.admin1 and self.admin1.lower() != self.name.lower():
            parts.append(self.admin1)
        return ", ".join(parts)


@dataclass(slots=True)
class Current:
    time: Optional[str] = None
    temp_c: Optional[float] = None
    feels_c: Optional[float] = None
    humidity: Optional[float] = None
    code: Optional[int] = None
    is_day: bool = True
    wind_kmh: Optional[float] = None
    wind_dir: Optional[float] = None
    gust_kmh: Optional[float] = None
    pressure_hpa: Optional[float] = None
    cloud_pct: Optional[float] = None
    precip_mm: Optional[float] = None
    visibility_m: Optional[float] = None
    dewpoint_c: Optional[float] = None
    uv: Optional[float] = None
    source: str = ""


@dataclass(slots=True)
class Hour:
    time: datetime
    temp_c: Optional[float] = None
    feels_c: Optional[float] = None
    code: Optional[int] = None
    precip_prob: Optional[float] = None
    precip_mm: Optional[float] = None
    wind_kmh: Optional[float] = None
    wind_dir: Optional[float] = None
    gust_kmh: Optional[float] = None
    humidity: Optional[float] = None
    uv: Optional[float] = None
    visibility_m: Optional[float] = None
    cloud_pct: Optional[float] = None


@dataclass(slots=True)
class Day:
    date: str
    code: Optional[int] = None
    tmax_c: Optional[float] = None
    tmin_c: Optional[float] = None
    sunrise: Optional[str] = None
    sunset: Optional[str] = None
    uv_max: Optional[float] = None
    precip_sum: Optional[float] = None
    precip_prob_max: Optional[float] = None
    wind_max: Optional[float] = None
    gust_max: Optional[float] = None
    daylight_s: Optional[float] = None


@dataclass(slots=True)
class ModelForecast:
    model: str
    current: Optional[Current] = None
    hourly: list[Hour] = field(default_factory=list)
    daily: list[Day] = field(default_factory=list)
    ok: bool = True
    error: str = ""


@dataclass(slots=True)
class AirQuality:
    time: Optional[str] = None
    us_aqi: Optional[float] = None
    eu_aqi: Optional[float] = None
    pm2_5: Optional[float] = None
    pm10: Optional[float] = None
    co: Optional[float] = None
    no2: Optional[float] = None
    so2: Optional[float] = None
    o3: Optional[float] = None
    uv: Optional[float] = None
    hourly: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class Quake:
    id: str
    time_utc: str
    time_local: str = ""
    magnitude: float = 0.0
    depth_km: float = 0.0
    lat: float = 0.0
    lon: float = 0.0
    region: str = ""
    potential: str = ""
    felt: str = ""
    source: str = "BMKG"
    url: str = ""
    tsunami: bool = False
    distance_km: Optional[float] = None


@dataclass(slots=True)
class BmkgForecast:
    adm4: str
    village: str = ""
    district: str = ""
    city: str = ""
    province: str = ""
    lat: float = 0.0
    lon: float = 0.0
    # list per hari, tiap hari list entri 3-jaman
    days: list[list[dict[str, Any]]] = field(default_factory=list)
    fetched_at: Optional[str] = None


@dataclass(slots=True)
class Marine:
    wave_height_m: Optional[float] = None
    wave_dir: Optional[float] = None
    wave_period_s: Optional[float] = None
    swell_height_m: Optional[float] = None
    sst_c: Optional[float] = None


@dataclass(slots=True)
class Flood:
    dates: list[str] = field(default_factory=list)
    discharge: list[Optional[float]] = field(default_factory=list)
    discharge_max: list[Optional[float]] = field(default_factory=list)
    trend_pct: Optional[float] = None


@dataclass(slots=True)
class Consensus:
    models: list[str] = field(default_factory=list)
    temp_now_spread_c: Optional[float] = None
    temp_agreement_pct: Optional[int] = None
    temp_median_c: Optional[float] = None
    temp_min_c: Optional[float] = None
    temp_max_c: Optional[float] = None
    rain_prob_pct: Optional[int] = None
    rain_confidence_pct: Optional[int] = None
    rain_mm_median: Optional[float] = None
    wind_median_kmh: Optional[float] = None
    per_model: list[dict[str, Any]] = field(default_factory=list)
    note: str = ""


@dataclass(slots=True)
class WeatherReport:
    location: Location
    current: Optional[Current] = None
    hourly: list[Hour] = field(default_factory=list)
    daily: list[Day] = field(default_factory=list)
    models: list[ModelForecast] = field(default_factory=list)
    consensus: Optional[Consensus] = None
    air: Optional[AirQuality] = None
    bmkg: Optional[BmkgForecast] = None
    marine: Optional[Marine] = None
    flood: Optional[Flood] = None
    quakes: list[Quake] = field(default_factory=list)
    nowcast: list[Hour] = field(default_factory=list)   # 15-menitan 6 jam
    alerts: list[tuple[str, str]] = field(default_factory=list)
    sources_used: list[str] = field(default_factory=list)
    sources_failed: list[str] = field(default_factory=list)
    stale: bool = False
    generated_at: datetime = field(default_factory=datetime.now)
    sunrise: Optional[str] = None
    sunset: Optional[str] = None
    daylight_s: Optional[float] = None
    moon_phase: Optional[str] = None
    stale_sources: list[str] = field(default_factory=list)
