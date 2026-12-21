# -*- coding: utf-8 -*-
"""AppContext: semua dependensi yang di-inject ke handler.

Satu instance dibuat di bot.py dan dibawa lewat middleware — bukan global
mutable, sehingga mudah dites (cukup buat AppContext dengan provider palsu).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional

import config
from core.cache import DiskCache
from core.http import HttpClient
from core.models import Location, WeatherReport
from core.storage import JSONStorage
from services.weather import WeatherService


@dataclass
class ReportCacheEntry:
    report: WeatherReport
    location: Location
    created: float
    flags: tuple[bool, bool] = (False, False)


@dataclass
class AppContext:
    cache: DiskCache
    http: HttpClient
    storage: JSONStorage
    service: WeatherService
    report_cache: dict[int, ReportCacheEntry] = field(default_factory=dict)
    pending_choices: dict[int, dict[str, dict[str, Any]]] = field(default_factory=dict)
    report_ttl: float = 240.0
    started_at: float = field(default_factory=time.time)
    bot_username: str = ""

    # ------------------------------------------------------------ laporan --
    def get_cached_report(self, user_id: int, max_age: float | None = None) -> Optional[WeatherReport]:
        entry = self.report_cache.get(user_id)
        if entry is None:
            return None
        age = time.time() - entry.created
        if age > (max_age if max_age is not None else self.report_ttl):
            return None
        return entry.report

    def put_report(self, user_id: int, report: WeatherReport, loc: Location) -> None:
        self.report_cache[user_id] = ReportCacheEntry(
            report=report, location=loc, created=time.time(),
        )
        # Batasi ukuran cache memori
        if len(self.report_cache) > 500:
            oldest = sorted(self.report_cache.items(), key=lambda kv: kv[1].created)
            for uid, _ in oldest[:100]:
                self.report_cache.pop(uid, None)

    def drop_report(self, user_id: int) -> None:
        self.report_cache.pop(user_id, None)

    def put_choices(self, user_id: int, choices: dict[str, dict[str, Any]]) -> None:
        """Simpan kandidat kota yang ambigu untuk dipilih user.

        Dibersihkan juga: pilihan yang tidak pernah diklik (user menutup chat)
        akan menumpuk selamanya di bot yang jalan berhari-hari. Batas 500
        entri sama seperti report cache.
        """
        self.pending_choices.pop(user_id, None)   # segarkan urutan LRU
        self.pending_choices[user_id] = choices
        while len(self.pending_choices) > 500:
            self.pending_choices.pop(next(iter(self.pending_choices)), None)

    def pop_choices(self, user_id: int) -> dict[str, dict[str, Any]]:
        return self.pending_choices.pop(user_id, None) or {}

    # ------------------------------------------------------------ laporan --
    async def build_report(self, loc: Location, lang: str, *,
                           marine: bool = True, flood: bool = True,
                           quakes: bool = True) -> WeatherReport:
        return await self.service.build_report(
            loc, lang, include_quakes=quakes, include_marine=marine, include_flood=flood,
        )

    async def aclose(self) -> None:
        await self.http.aclose()
        await self.storage.aclose()

    def stats(self) -> dict[str, Any]:
        from core.safe import human_bytes, human_duration
        s = self.storage.stats()
        h = self.http.stats()
        s.update({
            "http_requests": h["requests"],
            "cache_files": h["cache"]["files"],
            "cache_size": human_bytes(h["cache"]["bytes"]),
            "hits": h["cache"]["hits"],
            "misses": h["cache"]["misses"],
            "stale": h["cache"]["stale_hits"],
            "uptime": human_duration(time.time() - self.started_at),
            "version": config.APP_VERSION,
            "models": len(config.CONSENSUS_MODELS),
        })
        return s
