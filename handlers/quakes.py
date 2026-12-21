# -*- coding: utf-8 -*-
"""Handler gempa: /gempa, gempa terbaru, radius, dirasakan, USGS cross-check."""
from __future__ import annotations

import logging
from typing import Any, Optional

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from core.context import AppContext
from core.geo import haversine_km
from core.location_utils import loc_from_user
from core.models import Location, Quake
from core.safe import esc
from core.timefmt import fmt_datetime, relative_time
from services.render import clamp_text, quake_potential
from texts import t

logger = logging.getLogger("weatherbot.handlers.quakes")
router = Router(name="quakes")


def _lang(user: dict) -> str:
    return user.get("lang") or config.DEFAULT_LANG


def quake_keyboard(lang: str, has_url: bool = False, url: str = "") -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text=t(lang, "btn_refresh"), callback_data="q:refresh")
    b.button(text=t(lang, "btn_radius"), callback_data="q:menu")
    if has_url and url:
        b.button(text=t(lang, "quake_detail_btn"), url=url)
    b.button(text=t(lang, "btn_home"), callback_data="m:home")
    b.adjust(2, 1, 1)
    return b.as_markup()


def _fmt_quake_rows(
    quakes: list[Quake], lang: str, loc: Optional[Location], limit: int = 8
) -> list[str]:
    lines: list[str] = []
    for q in quakes[:limit]:
        when = q.time_local or fmt_datetime(q.time_utc, loc.timezone if loc else None, lang)
        if loc is not None and q.lat and q.lon:
            dist = q.distance_km if q.distance_km is not None else round(
                haversine_km(loc.lat, loc.lon, q.lat, q.lon), 1)
            lines.append(t(lang, "quake_row_near", mag=f"{q.magnitude:.1f}",
                           region=esc(q.region), dist=f"{dist:.0f} km", time=esc(when)))
        else:
            lines.append(t(lang, "quake_row", mag=f"{q.magnitude:.1f}",
                           region=esc(q.region), time=esc(when)))
    return lines


async def build_quake_text(
    ctx: AppContext, user: dict[str, Any], loc: Optional[Location] = None
) -> tuple[str, Optional[Quake]]:
    lang = _lang(user)
    bmkg = ctx.service.bmkg
    usgs = ctx.service.usgs
    latest = await bmkg.get_quake_latest()
    recent = await bmkg.get_quake_recent(limit=10)
    felt = await bmkg.get_quake_felt(limit=8)
    usgs_list = await usgs.get_quakes(limit=20, min_magnitude=4.5, days=7)

    alert_cfg = user.get("quake_alert") or {}
    radius = int(alert_cfg.get("radius_km") or config.DEFAULT_QUAKE_RADIUS_KM)
    min_mag = float(alert_cfg.get("min_magnitude") or config.DEFAULT_QUAKE_MIN_MAG)

    lines: list[str] = [t(lang, "quake_title"), ""]
    if latest:
        lines.append(t(
            lang, "quake_latest",
            mag=f"{latest.magnitude:.1f}", depth=f"{latest.depth_km:.0f} km",
            region=esc(latest.region),
            time=esc(latest.time_local or fmt_datetime(latest.time_utc, "Asia/Jakarta", lang)),
            potential=esc(quake_potential(latest, lang)),
        ))
        if latest.felt:
            lines.append(t(lang, "quake_felt_note", felt=esc(latest.felt)))
        dist = None
        if loc is not None and latest.lat and latest.lon:
            dist = haversine_km(loc.lat, loc.lon, latest.lat, latest.lon)
        if dist is not None:
            lines.append(t(lang, "quake_distance", city=esc(loc.name), dist=f"{dist:.0f}"))
        lines.append("")

    if loc is not None:
        lines.append("🎯 " + t(lang, "quake_filter_radius", km=radius) + f" · M≥{min_mag:g}")
        within = []
        for q in [latest] + recent + usgs_list:
            if q is None or not q.lat or not q.lon:
                continue
            if q.magnitude < min_mag:
                continue
            d = haversine_km(loc.lat, loc.lon, q.lat, q.lon)
            if d <= radius:
                if not any(
                    w.id == q.id or (abs(w.magnitude - q.magnitude) < 0.3
                                     and abs(w.lat - q.lat) < 0.2 and abs(w.lon - q.lon) < 0.2)
                    for w in within
                ):
                    q.distance_km = round(d, 1)
                    within.append(q)
        within.sort(key=lambda q: q.distance_km or 1e9)
        if within:
            lines.append(t(lang, "quake_within", n=len(within)))
            lines.extend(_fmt_quake_rows(within, lang, loc, limit=6))
        else:
            lines.append(t(lang, "quake_none_within"))
        lines.append("")

    if recent:
        lines.append(t(lang, "quake_m5"))
        lines.extend(_fmt_quake_rows(recent, lang, loc, limit=6))
        lines.append("")

    if felt:
        lines.append(t(lang, "quake_felt"))
        for q in felt[:5]:
            when = q.time_local or fmt_datetime(q.time_utc, "Asia/Jakarta", lang)
            extra = f" · {esc(q.felt)}" if q.felt else ""
            lines.append(t(lang, "quake_row", mag=f"{q.magnitude:.1f}",
                           region=esc(q.region) + extra, time=esc(when)))
        lines.append("")

    if usgs_list:
        lines.append(t(lang, "quake_usgs"))
        for q in usgs_list[:5]:
            when = relative_time(q.time_utc, lang)
            lines.append(t(lang, "quake_row", mag=f"{q.magnitude:.1f}",
                           region=esc(q.region), time=esc(when)))

    if not (latest or recent or felt or usgs_list):
        lines.append(t(lang, "quake_empty"))

    return clamp_text("\n".join(lines)), latest


def quake_radius_keyboard(lang: str, radius: int) -> InlineKeyboardMarkup:
    from keyboards import pick_radius
    return pick_radius(lang, radius)


@router.message(Command("gempa", "quake", "earthquake"))
async def cmd_quake(message: Message, ctx: AppContext):
    user_id = message.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    loc = loc_from_user(user)
    text, latest = await build_quake_text(ctx, user, loc)
    url = "https://www.bmkg.go.id/gempabumi/gempabumi-terkini.bmkg" if latest else ""
    await message.answer(text, reply_markup=quake_keyboard(lang, has_url=bool(url), url=url))


@router.callback_query(F.data == "q:refresh")
async def cb_quake_refresh(callback: CallbackQuery, ctx: AppContext):
    await callback.answer()
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    loc = loc_from_user(user)
    text, latest = await build_quake_text(ctx, user, loc)
    from handlers.common import answer_or_edit
    url = "https://www.bmkg.go.id/gempabumi/gempabumi-terkini.bmkg" if latest else ""
    await answer_or_edit(callback, text, quake_keyboard(lang, has_url=bool(url), url=url))


@router.callback_query(F.data == "q:menu")
async def cb_quake_menu(callback: CallbackQuery, ctx: AppContext):
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    alert_cfg = user.get("quake_alert") or {}
    radius = int(alert_cfg.get("radius_km") or config.DEFAULT_QUAKE_RADIUS_KM)
    from handlers.common import answer_or_edit
    await answer_or_edit(callback, t(lang, "quake_set_radius"), quake_radius_keyboard(lang, radius))
    await callback.answer()


@router.callback_query(F.data.startswith("q:rad:"))
async def cb_quake_radius(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    raw = (callback.data or "").split(":")[-1]
    if raw not in ("50", "100", "200", "300", "500", "1000"):
        await callback.answer(t(lang, "err_bad_callback"), show_alert=True)
        return
    km = int(raw)
    cfg = dict(user.get("quake_alert") or {})
    cfg["radius_km"] = km
    ctx.storage.update_user(user_id, quake_alert=cfg)
    await callback.answer(t(lang, "quake_radius_saved", km=km))
    text, latest = await build_quake_text(ctx, ctx.storage.get_user(user_id), loc_from_user(user))
    from handlers.common import answer_or_edit
    await answer_or_edit(callback, text, quake_keyboard(lang, has_url=bool(latest)))
