# -*- coding: utf-8 -*-
"""Agregator laporan cuaca: memanggil semua provider paralel, menggabungkan,
lalu menyerahkan ke alert engine & renderer.

Prinsip:
  - SEMUA panggilan provider paralel (asyncio.gather) → latensi = yang terlama,
    bukan jumlah semuanya.
  - Kegagalan satu provider tidak menggagalkan laporan; dicatat di
    `sources_failed` dan ditampilkan jujur ke user.
  - Data BMKG resmi dipakai sebagai "override" untuk suhu/kondisi sekarang
    bila tersedia, karena BMKG adalah otoritas lokal Indonesia.
  - Konsensus dihitung dari semua model + MET Norway.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from core.geo import haversine_km
from core.http import HttpClient
from core.models import (
    Current,
    Location,
    Quake,
    WeatherReport,
)
from providers.bmkg import BmkgProvider
from providers.geocoding import Geocoder
from providers.metno import MetNoProvider
from providers.openmeteo import OpenMeteoProvider
from providers.usgs import UsgsProvider

logger = logging.getLogger("weatherbot.services.weather")


class WeatherService:
    def __init__(self, http: HttpClient):
        self.http = http
        self.geocoder = Geocoder(http)
        self.openmeteo = OpenMeteoProvider(http)
        self.bmkg = BmkgProvider(http)
        self.metno = MetNoProvider(http)
        self.usgs = UsgsProvider(http)

    # ---------------------------------------------------------------- resolve --
    async def resolve(self, query: str, lang: str = "id") -> tuple[Location, list[Location]]:
        return await self.geocoder.resolve(query, lang)

    # ----------------------------------------------------------------- report --
    async def build_report(
        self,
        loc: Location,
        lang: str = "id",
        include_quakes: bool = True,
        include_marine: bool = False,
        include_flood: bool = False,
        days: int = 7,
    ) -> WeatherReport:
        """Bangun laporan lengkap untuk satu lokasi. Tidak pernah raise untuk
        kegagalan provider — yang gagal dicatat di sources_failed."""
        report = WeatherReport(location=loc, generated_at=datetime.now(timezone.utc))
        stale_before = set(self.http.stale_sources)

        tasks: dict[str, Any] = {
            "primary": self.openmeteo.get_primary(loc, days),
            "consensus": self.openmeteo.get_consensus(loc, min(days, 3)),
            "ensemble": self.openmeteo.get_ensemble(loc),
            "nowcast": self.openmeteo.get_nowcast(loc),
            "air": self.openmeteo.get_air(loc),
            "metno": self.metno.get_forecast(loc),
        }
        if loc.adm4:
            tasks["bmkg"] = self.bmkg.get_forecast(loc.adm4, lang)
        if include_quakes:
            tasks["quakes_bmkg"] = self.bmkg.get_quake_recent(limit=10)
            tasks["quakes_usgs"] = self.usgs.get_quakes(limit=20, min_magnitude=4.5, days=7)
        if include_marine:
            tasks["marine"] = self.openmeteo.get_marine(loc)
        if include_flood:
            tasks["flood"] = self.openmeteo.get_flood(loc)

        keys = list(tasks.keys())
        results = await asyncio.gather(*tasks.values(), return_exceptions=True)
        data: dict[str, Any] = {}
        for key, result in zip(keys, results):
            if isinstance(result, Exception):
                logger.warning("provider %s gagal: %s", key, result)
                report.sources_failed.append(key)
                data[key] = None
            else:
                data[key] = result

        # ---- primary forecast
        primary = data.get("primary")
        if primary is not None:
            report.current = primary.current
            report.hourly = primary.hourly
            report.daily = primary.daily
            report.sources_used.append("Open-Meteo")
        else:
            report.sources_failed.append("Open-Meteo")

        # ---- konsensus
        models, consensus = data.get("consensus") or ([], None)
        metno = data.get("metno")
        if metno is not None:
            models = list(models) + [metno]
            report.sources_used.append("MET Norway")
        report.models = [m for m in models if m and m.ok]
        if report.models:
            # Hitung ulang konsensus termasuk MET Norway
            report.consensus = OpenMeteoProvider.compute_consensus(report.models)
            report.sources_used.append(f"{len(report.models)} model")

        # ---- ensemble rain probability (override konsensus rain)
        ensemble = data.get("ensemble") or {}
        if ensemble and report.consensus:
            peak = ensemble.get("first6_peak")
            if peak is not None:
                report.consensus.rain_prob_pct = peak
                report.consensus.rain_confidence_pct = round(
                    (ensemble.get("first6_peak_members", 0) / max(1, ensemble.get("members", 1))) * 100
                )
                report.consensus.note = "ensemble"

        # ---- nowcast
        report.nowcast = data.get("nowcast") or []

        # ---- BMKG (otoritas lokal)
        bmkg = data.get("bmkg")
        if bmkg is not None:
            report.bmkg = bmkg
            report.sources_used.append("BMKG")
            self._apply_bmkg_current(report, bmkg)
        elif loc.adm4:
            report.sources_failed.append("BMKG")

        # ---- kualitas udara
        air = data.get("air")
        if air is not None:
            report.air = air
            report.sources_used.append("Open-Meteo Air Quality")

        # ---- gempa
        quakes: list[Quake] = []
        bmkg_quakes = data.get("quakes_bmkg") or []
        usgs_quakes = data.get("quakes_usgs") or []
        if bmkg_quakes:
            report.sources_used.append("BMKG Gempa")
        if usgs_quakes:
            report.sources_used.append("USGS")
        quakes = self._merge_quakes(bmkg_quakes, usgs_quakes, loc)
        report.quakes = quakes

        # ---- marine & flood
        if include_marine:
            marine = data.get("marine")
            if marine is not None:
                report.marine = marine
                report.sources_used.append("Open-Meteo Marine")
        if include_flood:
            flood = data.get("flood")
            if flood is not None:
                report.flood = flood
                report.sources_used.append("Open-Meteo Flood")

        # ---- matahari & bulan
        if report.daily:
            first = report.daily[0]
            report.sunrise = first.sunrise
            report.sunset = first.sunset
            report.daylight_s = first.daylight_s
        from core.timefmt import moon_phase
        report.moon_phase = moon_phase(datetime.now(timezone.utc), lang)

        # ---- alert engine
        from services.alerts import compute_alerts
        report.alerts = compute_alerts(report, lang)

        # ---- tandai data basi (kalau ada sumber yang dilayani dari cache lama)
        stale_now = self.http.consume_stale_sources(stale_before)
        if stale_now:
            report.stale = True
            report.stale_sources = sorted(stale_now)

        return report

    # ------------------------------------------------------------ helpers --
    @staticmethod
    def _apply_bmkg_current(report: WeatherReport, bmkg) -> None:
        """Isi `current` dari BMKG bila Open-Meteo tidak tersedia.

        Kalau keduanya ada, biarkan Open-Meteo sebagai angka utama (resolusi
        lebih halus) dan BMKG tetap ditampilkan terpisah di kartu — dua angka
        berdampingan justru transparan.
        """
        if report.current is not None or not bmkg.days or not bmkg.days[0]:
            return
        entry = bmkg.days[0][0]
        report.current = Current(
            time=entry.get("datetime"),
            temp_c=entry.get("t"),
            humidity=entry.get("humidity"),
            code=entry.get("code"),
            wind_kmh=entry.get("wind_kmh"),
            wind_dir=entry.get("wind_dir"),
            cloud_pct=entry.get("cloud_pct"),
            source="BMKG",
        )

    @staticmethod
    def _merge_quakes(bmkg_list: list[Quake], usgs_list: list[Quake], loc: Location) -> list[Quake]:
        """Gabungkan gempa BMKG + USGS, dedup berdasarkan waktu & jarak."""
        merged: list[Quake] = []
        for q in bmkg_list:
            merged.append(q)
        for u in usgs_list:
            dup = False
            for b in bmkg_list:
                if not b.time_utc or not u.time_utc:
                    continue
                try:
                    tb = datetime.fromisoformat(b.time_utc.replace("Z", "+00:00"))
                    tu = datetime.fromisoformat(u.time_utc.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if abs((tb - tu).total_seconds()) < 600 and abs(b.magnitude - u.magnitude) < 0.8:
                    dup = True
                    break
            if not dup:
                merged.append(u)

        for q in merged:
            q.distance_km = round(haversine_km(loc.lat, loc.lon, q.lat, q.lon), 1)

        # Urutkan: yang terdekat & terbaru dulu
        merged.sort(key=lambda q: (q.time_utc or ""), reverse=True)
        return merged
