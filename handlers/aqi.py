# -*- coding: utf-8 -*-
"""Handler kualitas udara (/aqi) & info AQI lengkap."""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

import config
import keyboards as kb
from core.context import AppContext
from core.location_utils import loc_from_user
from core.safe import esc
from core.units import AQI_ADVICE, aqi_category
from handlers.common import answer_or_edit, safe_answer
from texts import t

logger = logging.getLogger("weatherbot.handlers.aqi")
router = Router(name="aqi")


def _lang(user: dict) -> str:
    return user.get("lang") or config.DEFAULT_LANG


def render_aqi(user: dict, report) -> str:
    lang = _lang(user)
    loc = report.location
    air = report.air
    lines = [t(lang, "aqi_title", city=esc(loc.label())), ""]
    if not air or air.us_aqi is None:
        lines.append(t(lang, "err_provider", source="Open-Meteo Air Quality"))
        return "\n".join(lines)
    label_id, label_en, icon, _ = aqi_category(air.us_aqi, "us")
    label = label_id if lang == "id" else label_en
    lines.append(t(lang, "aqi_line", icon=icon, aqi=f"{air.us_aqi:.0f}", label=label))
    if air.eu_aqi is not None:
        eu_id, eu_en, eu_icon, _ = aqi_category(air.eu_aqi, "eu")
        lines.append(t(lang, "aqi_eaqi", icon=eu_icon, aqi=f"{air.eu_aqi:.0f}",
                       label=eu_id if lang == "id" else eu_en))
    lines.append("")
    rows = [
        ("PM2.5", air.pm2_5, "µg/m³"),
        ("PM10", air.pm10, "µg/m³"),
        ("NO₂", air.no2, "µg/m³"),
        ("O₃", air.o3, "µg/m³"),
        ("SO₂", air.so2, "µg/m³"),
        ("CO", air.co, "µg/m³"),
    ]
    for name, val, unit in rows:
        if val is None:
            continue
        # Bar mini 10 sel; skala kasar per polutan supaya tidak menyesatkan.
        scale = 50.0 if name in ("PM2.5", "PM10") else 200.0
        cells = max(1, min(10, round(10 * val / scale)))
        bar = "▓" * cells + "░" * (10 - cells)
        lines.append(f"<code>{name:5s}</code> {bar} <b>{val:.1f}</b> {unit}")
    advice = AQI_ADVICE.get(lang, {}).get(label, "")
    if advice:
        lines.append("")
        lines.append(t(lang, "aqi_advice", advice=advice))
    if air.hourly:
        # Tren 12 jam ke depan
        lines.append("")
        lines.append(t(lang, "aqi_trend"))
        count = 0
        for row in air.hourly:
            if row.get("us_aqi") is None:
                continue
            if count >= 12:
                break
            when = str(row.get("time") or "")[11:16]
            bar = "▓" * min(20, max(1, int((row["us_aqi"] or 0) / 15))) + "░" * max(0, 20 - min(20, max(1, int((row["us_aqi"] or 0) / 15))))
            lines.append(f"<code>{when}</code> {bar} {row['us_aqi']:.0f}")
            count += 1
    lines.append("")
    lines.append(t(lang, "source_note", sources="Open-Meteo Air Quality (CAMS)"))
    return "\n".join(lines)


async def _aqi_flow(message: Message, ctx: AppContext, query: str | None) -> None:
    user_id = message.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    if query:
        try:
            loc, _ = await ctx.service.resolve(query, lang)
        except Exception:  # noqa: BLE001
            await message.answer(t(lang, "city_not_found", city=esc(query)))
            return
    else:
        loc = loc_from_user(user)
        if loc is None:
            await message.answer(t(lang, "err_no_location"))
            return
    air = await ctx.service.openmeteo.get_air(loc)
    report = ctx.get_cached_report(user_id)
    if report is None or report.location.name != loc.name:
        from core.models import WeatherReport
        report = WeatherReport(location=loc)
    report.air = air
    await message.answer(render_aqi(user, report), reply_markup=kb.forecast_keyboard(lang))


@router.message(Command("aqi", "udara", "air"))
async def cmd_aqi(message: Message, ctx: AppContext):
    parts = (message.text or "").split(maxsplit=1)
    query = parts[1].strip() if len(parts) > 1 else None
    await _aqi_flow(message, ctx, query)


@router.callback_query(F.data == "w:aqi")
async def cb_aqi(callback: CallbackQuery, ctx: AppContext):
    await safe_answer(callback)
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    report = ctx.get_cached_report(user_id)
    if report is None:
        loc = loc_from_user(user)
        if loc is None:
            await answer_or_edit(callback, t(lang, "err_no_location"))
            return
        report = await ctx.build_report(loc, lang, marine=False, flood=False, quakes=False)
        ctx.put_report(user_id, report, loc)
    await answer_or_edit(callback, render_aqi(user, report), kb.forecast_keyboard(lang))
