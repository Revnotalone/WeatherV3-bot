# -*- coding: utf-8 -*-
"""Inline mode: `@bot bandung` di chat mana pun → kartu cuaca ringkas.

Perbaikan dari v1: hasil inline TIDAK memakai cache per-user (inline tidak
punya user state yang bisa diandalkan), dan selalu menampilkan sumber supaya
transparan. Dibatasi 3 hasil supaya cepat & tidak membebani API.
"""
from __future__ import annotations

import hashlib
import logging

from aiogram import Router
from aiogram.types import (
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
)

import config
from core.context import AppContext
from core.units import fmt_temp, fmt_wind
from core.wmo import emoji as wmo_emoji, label as wmo_label
from services.render import render_weather_card
from texts import t

logger = logging.getLogger("weatherbot.handlers.inline")
router = Router(name="inline")


@router.inline_query()
async def inline_weather(query: InlineQuery, ctx: AppContext):
    text = (query.query or "").strip()
    lang = config.DEFAULT_LANG
    results = []

    if len(text) < 2:
        results.append(InlineQueryResultArticle(
            id="hint",
            title=t(lang, "inline_hint_title"),
            description=t(lang, "inline_hint_desc"),
            input_message_content=InputTextMessageContent(
                message_text=t(lang, "ask_city") + "\n" + t(lang, "ask_city_examples"),
                parse_mode="HTML",
            ),
        ))
        await query.answer(results, cache_time=60, is_personal=True)
        return

    try:
        loc, others = await ctx.service.resolve(text, lang)
    except Exception:  # noqa: BLE001
        await query.answer([], cache_time=30, is_personal=True,
                           switch_pm_text=t(lang, "inline_not_found"),
                           switch_pm_parameter="help")
        return

    candidates = [loc] + others[:2]
    for i, cand in enumerate(candidates):
        try:
            report = await ctx.build_report(cand, lang, marine=False, flood=False, quakes=False)
        except Exception:  # noqa: BLE001
            continue
        cur = report.current
        if cur is None:
            continue
        title = f"{wmo_emoji(cur.code, bool(cur.is_day))} {cand.name} — {fmt_temp(cur.temp_c)}"
        desc = f"{wmo_label(cur.code, lang)} · {fmt_wind(cur.wind_kmh)}"
        if report.consensus and report.consensus.rain_prob_pct is not None:
            desc += f" · 💧{report.consensus.rain_prob_pct}%"
        body = render_weather_card(report, lang, "c", "kmh", compact=True)
        result_id = hashlib.md5(f"{cand.lat:.3f}{cand.lon:.3f}{i}".encode()).hexdigest()[:16]
        results.append(InlineQueryResultArticle(
            id=result_id,
            title=title[:60],
            description=desc[:80],
            input_message_content=InputTextMessageContent(
                message_text=body, parse_mode="HTML",
            ),
            reply_markup=None,
        ))

    await query.answer(results, cache_time=180, is_personal=True)
