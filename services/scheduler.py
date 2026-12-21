# -*- coding: utf-8 -*-
"""Scheduler notifikasi: ramalan harian, gempa, nowcast, ekstrem, AQI.

Prinsip yang diperbaiki dari v1:
  - Ramalan harian dicek dengan `(jam, menit) >= jadwal` + `last_sent_date`,
    bukan `==` — jadi tidak terlewat kalau tick meleset beberapa detik.
  - Gempa: dedup memakai `last_alerted_id` per user + cooldown global, dan
    hanya gempa yang benar-benar baru (setelah boot baseline) yang dikirim,
    sehingga tidak spam gempa lama saat bot restart.
  - Nowcast: hanya kirim sekali per "event hujan" (key = jam mulai hujan),
    dengan cooldown.
  - Semua fetch dikelompokkan per lokasi unik: 100 user di Jakarta = 1 fetch.
  - Kegagalan kirim ke user ditandai blocked, bukan crash.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

import config
from core.context import AppContext
from core.geo import haversine_km
from core.location_utils import loc_from_dict, loc_from_user
from core.models import Location, Quake, WeatherReport
from core.safe import esc
from core.timefmt import fmt_time
from services.render import (
    render_aqi_push, render_daily_push, render_quake_push,
)
from texts import t

logger = logging.getLogger("weatherbot.scheduler")


def _loc_key(loc: Location) -> str:
    return f"{loc.lat:.3f},{loc.lon:.3f}"


def _loc_from_notif(cfg: dict[str, Any]) -> Optional[Location]:
    return loc_from_dict({
        "name": cfg.get("city"),
        "query": cfg.get("city"),
        "lat": cfg.get("lat"), "lon": cfg.get("lon"),
        "timezone": cfg.get("timezone"), "adm4": cfg.get("adm4"),
    })


class NotificationScheduler:
    def __init__(self, bot, ctx: AppContext):
        self.bot = bot
        self.ctx = ctx
        self.scheduler = AsyncIOScheduler(timezone="UTC")
        self._boot_ts = time.time()
        self._last_global_quake_id: Optional[str] = None
        self._quake_lock = asyncio.Lock()
        self._started = False

    # ------------------------------------------------------------- lifecycle --
    def start(self) -> None:
        if self._started:
            return
        jobs = [
            ("daily", self.job_daily, config.DAILY_JOB_INTERVAL),
            ("quake", self.job_quake, config.QUAKE_JOB_INTERVAL),
            ("nowcast", self.job_nowcast, config.NOWCAST_JOB_INTERVAL),
            ("extreme", self.job_extreme, config.EXTREME_JOB_INTERVAL),
            ("aqi", self.job_aqi, config.AQI_JOB_INTERVAL),
        ]
        for name, func, seconds in jobs:
            self.scheduler.add_job(
                func, IntervalTrigger(seconds=seconds),
                id=f"wb_{name}", name=name, max_instances=1,
                coalesce=True, misfire_grace_time=seconds,
            )
        self.scheduler.start()
        self._started = True
        logger.info("Scheduler dimulai dengan %d job", len(jobs))

    def shutdown(self) -> None:
        if self._started:
            try:
                self.scheduler.shutdown(wait=False)
            except Exception as exc:  # noqa: BLE001
                logger.debug("scheduler shutdown: %s", exc)
            self._started = False

    # ---------------------------------------------------------------- util --
    async def _send(self, user_id: int, text: str, markup=None) -> bool:
        try:
            await self.bot.send_message(user_id, text, reply_markup=markup,
                                        parse_mode="HTML", disable_web_page_preview=True)
            return True
        except Exception as exc:  # noqa: BLE001
            msg = str(exc).lower()
            if "blocked" in msg or "chat not found" in msg or "user is deactivated" in msg:
                self.ctx.storage.set_blocked(user_id, True)
            logger.debug("gagal kirim ke %s: %s", user_id, exc)
            return False

    async def _report_for(self, loc: Location, lang: str) -> Optional[WeatherReport]:
        try:
            return await self.ctx.build_report(loc, lang, marine=False, flood=False, quakes=False)
        except Exception as exc:  # noqa: BLE001
            logger.warning("bangun laporan untuk %s gagal: %s", loc.name, exc)
            return None

    # --------------------------------------------------------------- harian --
    async def job_daily(self) -> None:
        users = self.ctx.storage.users_with_daily()
        if not users:
            return
        now_utc = datetime.now(timezone.utc)
        # Semua keputusan (jendela jadwal & tanggal penanda) HARUS memakai
        # satu instan waktu yang sama. Dulu `last_sent_date` dihitung ulang
        # dengan now_in() (jam berbeda) sehingga job yang mulai 23:59 dan
        # selesai lewat tengah malam menandai tanggal berikutnya → notifikasi
        # hari itu bisa terlewat atau dobel.
        pending: list[tuple[dict[str, Any], Location, str, str]] = []
        for user in users:
            cfg = user.get("daily_notify") or {}
            loc = _loc_from_notif(cfg)
            if loc is None:
                continue
            lang = user.get("lang") or config.DEFAULT_LANG
            try:
                local = now_utc.astimezone(ZoneInfo(cfg.get("timezone") or config.DEFAULT_TIMEZONE))
            except Exception:  # noqa: BLE001
                local = now_utc
            today = local.date().isoformat()
            if cfg.get("last_sent_date") == today:
                continue
            target_minutes = int(cfg.get("hour", 6)) * 60 + int(cfg.get("minute", 0))
            now_minutes = local.hour * 60 + local.minute
            # Kirim kalau sudah lewat jadwal (toleransi 3 jam supaya tidak
            # mengirim tengah malam kalau bot baru hidup sore hari).
            if now_minutes < target_minutes or now_minutes > target_minutes + 180:
                continue
            pending.append((user, loc, lang, today))

        if not pending:
            return
        logger.info("Job harian: %d user", len(pending))

        # Kelompokkan per lokasi supaya satu lokasi cukup sekali fetch
        by_loc: dict[str, list[tuple[dict, Location, str, str]]] = {}
        for item in pending:
            by_loc.setdefault(_loc_key(item[1]), []).append(item)

        for items in by_loc.values():
            loc = items[0][1]
            lang = items[0][2]
            report = await self._report_for(loc, lang)
            if report is None:
                continue
            for user, _loc, user_lang, sent_date in items:
                text = render_daily_push(
                    report, user_lang,
                    user.get("unit") or config.DEFAULT_UNIT,
                    user.get("wind_unit") or "kmh",
                )
                ok = await self._send(user["user_id"], text)
                if ok:
                    self.ctx.storage.update_user(
                        user["user_id"], daily_notify={"last_sent_date": sent_date},
                    )
                await asyncio.sleep(0.04)

    # ---------------------------------------------------------------- gempa --
    async def job_quake(self) -> None:
        users = self.ctx.storage.users_with_quake()
        if not users:
            return
        async with self._quake_lock:
            try:
                latest = await self.ctx.service.bmkg.get_quake_latest()
            except Exception as exc:  # noqa: BLE001
                logger.debug("gempa: fetch gagal: %s", exc)
                return
            if latest is None:
                return

            qid = latest.id or f"{latest.magnitude}_{latest.lat}_{latest.lon}_{latest.time_utc}"
            if self._last_global_quake_id is None:
                # Baseline: jangan kirim gempa lama saat bot baru boot
                self._last_global_quake_id = qid
                logger.info("Baseline gempa: %s (M%.1f)", latest.region[:40], latest.magnitude)
                return
            if qid == self._last_global_quake_id:
                return
            self._last_global_quake_id = qid

            # Gempa lama? (lebih tua dari 45 menit) → jangan alert
            age_s = self._quake_age_seconds(latest)
            if age_s is not None and age_s > 45 * 60:
                logger.info("Gempa lama (%.0f menit), lewati alert", age_s / 60)
                return

            logger.info("Gempa baru M%.1f %s", latest.magnitude, latest.region[:60])

            for user in users:
                cfg = user.get("quake_alert") or {}
                if cfg.get("last_alerted_id") == qid:
                    continue
                min_mag = float(cfg.get("min_magnitude") or config.DEFAULT_QUAKE_MIN_MAG)
                radius = float(cfg.get("radius_km") or config.DEFAULT_QUAKE_RADIUS_KM)
                if latest.magnitude < min_mag:
                    continue
                loc = _loc_from_notif(cfg) or loc_from_user(user)
                distance = None
                if loc is not None and latest.lat and latest.lon:
                    distance = haversine_km(loc.lat, loc.lon, latest.lat, latest.lon)
                    if distance > radius:
                        continue
                elif loc is not None and radius < 1000:
                    continue
                lang = user.get("lang") or config.DEFAULT_LANG
                text = render_quake_push(latest, lang, distance)
                if await self._send(user["user_id"], text):
                    self.ctx.storage.update_user(
                        user["user_id"], quake_alert={"last_alerted_id": qid},
                    )
                await asyncio.sleep(0.04)

    @staticmethod
    def _quake_age_seconds(q: Quake) -> Optional[float]:
        raw = q.time_utc
        if not raw:
            return None
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).total_seconds()

    # -------------------------------------------------------------- nowcast --
    async def job_nowcast(self) -> None:
        users = self.ctx.storage.users_with_nowcast()
        if not users:
            return
        by_loc: dict[str, list[tuple[dict, Location]]] = {}
        for user in users:
            cfg = user.get("nowcast_alert") or {}
            loc = _loc_from_notif(cfg) or loc_from_user(user)
            if loc is None:
                continue
            by_loc.setdefault(_loc_key(loc), []).append((user, loc))

        for items in by_loc.values():
            loc = items[0][1]
            try:
                nowcast = await self.ctx.service.openmeteo.get_nowcast(loc)
            except Exception as exc:  # noqa: BLE001
                logger.debug("nowcast fetch gagal: %s", exc)
                continue
            if not nowcast:
                continue
            rain_start = next(
                (h for h in nowcast
                 if (h.precip_prob or 0) >= config.RAIN_PROB_NOTABLE
                 and (h.precip_mm or 0) >= config.RAIN_MM_THRESHOLD),
                None,
            )
            if rain_start is None:
                continue
            event_key = rain_start.time.strftime("%Y%m%d%H")
            for user, _loc in items:
                cfg = user.get("nowcast_alert") or {}
                threshold = float(cfg.get("threshold_pct") or 60)
                if (rain_start.precip_prob or 0) < threshold:
                    continue
                if cfg.get("last_key") == event_key:
                    continue
                last_sent = cfg.get("last_sent_at")
                if last_sent and time.time() - float(last_sent) < config.ALERT_COOLDOWN_NOWCAST:
                    continue
                user_lang = user.get("lang") or config.DEFAULT_LANG
                text = (
                    t(user_lang, "push_nowcast_title", city=esc(loc.label()))
                    + "\n\n"
                    + t(user_lang, "nowcast_push_body",
                        time=fmt_time(rain_start.time, loc.timezone),
                        prob=f"{rain_start.precip_prob:.0f}")
                    + t(user_lang, "push_footer")
                )
                if await self._send(user["user_id"], text):
                    self.ctx.storage.update_user(
                        user["user_id"],
                        nowcast_alert={"last_key": event_key, "last_sent_at": time.time()},
                    )
                await asyncio.sleep(0.04)

    # -------------------------------------------------------------- ekstrem --
    async def job_extreme(self) -> None:
        users = self.ctx.storage.users_with_extreme()
        if not users:
            return
        by_loc: dict[str, list[tuple[dict, Location]]] = {}
        for user in users:
            cfg = user.get("extreme_alert") or {}
            loc = _loc_from_notif(cfg) or loc_from_user(user)
            if loc is None:
                continue
            by_loc.setdefault(_loc_key(loc), []).append((user, loc))

        for items in by_loc.values():
            loc = items[0][1]
            lang = items[0][0].get("lang") or config.DEFAULT_LANG
            report = await self._report_for(loc, lang)
            if report is None or not report.alerts:
                continue
            # Hanya alert yang benar-benar ekstrem
            severe = [a for a in report.alerts if _is_severe_alert(a[0])]
            if not severe:
                continue
            for user, _loc in items:
                cfg = user.get("extreme_alert") or {}
                last_sent = cfg.get("last_sent_at")
                if last_sent and time.time() - float(last_sent) < config.ALERT_COOLDOWN_EXTREME:
                    continue
                user_lang = user.get("lang") or config.DEFAULT_LANG
                lines = [t(user_lang, "extreme_push_title", city=esc(loc.label())), ""]
                for t_, d_ in severe[:4]:
                    lines.append(f"• <b>{esc(t_)}</b>")
                    if d_:
                        lines.append(f"  {esc(d_)}")
                lines.append(t(user_lang, "extreme_push_footer"))
                if await self._send(user["user_id"], "\n".join(lines)):
                    self.ctx.storage.update_user(
                        user["user_id"], extreme_alert={"last_sent_at": time.time()},
                    )
                await asyncio.sleep(0.04)

    # ------------------------------------------------------------------ aqi --
    async def job_aqi(self) -> None:
        users = self.ctx.storage.users_with_aqi()
        if not users:
            return
        by_loc: dict[str, list[tuple[dict, Location]]] = {}
        for user in users:
            cfg = user.get("aqi_alert") or {}
            loc = _loc_from_notif(cfg) or loc_from_user(user)
            if loc is None:
                continue
            by_loc.setdefault(_loc_key(loc), []).append((user, loc))

        for items in by_loc.values():
            loc = items[0][1]
            try:
                air = await self.ctx.service.openmeteo.get_air(loc)
            except Exception as exc:  # noqa: BLE001
                logger.debug("aqi fetch gagal: %s", exc)
                continue
            if air is None or air.us_aqi is None:
                continue
            for user, _loc in items:
                cfg = user.get("aqi_alert") or {}
                threshold = float(cfg.get("threshold") or config.DEFAULT_AQI_ALERT)
                if air.us_aqi < threshold:
                    continue
                last_sent = cfg.get("last_sent_at")
                if last_sent and time.time() - float(last_sent) < config.ALERT_COOLDOWN_AQI:
                    continue
                user_lang = user.get("lang") or config.DEFAULT_LANG
                report = WeatherReport(location=loc, air=air)
                text = render_aqi_push(report, user_lang)
                if await self._send(user["user_id"], text):
                    self.ctx.storage.update_user(
                        user["user_id"], aqi_alert={"last_sent_at": time.time()},
                    )
                await asyncio.sleep(0.04)


def _is_severe_alert(title: str) -> bool:
    """Alert dianggap ekstrem HANYA jika judulnya berasal dari key `alert_*`
    yang memang berat — bukan sekadar cocok kata.

    Versi lama memakai daftar kata kunci ("badai", "thunder", ...). Itu rapuh:
    `alert_nowcast` ("Hujan mulai 21:00") tidak lolos, tapi `alert_rain`
    ("Hujan sangat lebat") juga tidak punya kata kunci yang cocok, dan alert
    AQI/angin bisa masuk tergantung bahasa. Sekarang judul dicocokkan persis
    dengan teks `alert_*` yang dikategorikan ekstrem, untuk kedua bahasa.
    """
    from texts import TEXTS

    severe_base = {
        "alert_heat", "alert_cold", "alert_uv", "alert_wind", "alert_gust",
        "alert_rain", "alert_thunder", "alert_fog", "alert_quake",
        "alert_quake_tsunami", "alert_marine", "alert_flood",
    }
    title_l = (title or "").strip().lower()
    for table in TEXTS.values():
        for key in severe_base:
            template = (table.get(key) or "").lower()
            # Hanya bagian LITERAL sebelum placeholder pertama: cukup untuk
            # membedakan "🌧️ Hujan sangat lebat 25 mm" (ekstrem) dari
            # "⏱️ Hujan mulai 21:00" (bukan).
            head = template.split("{", 1)[0].strip()
            if head and title_l.startswith(head):
                return True
    return False
