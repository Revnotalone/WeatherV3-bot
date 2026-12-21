# -*- coding: utf-8 -*-
"""Handler pengaturan: bahasa, satuan, zona waktu, mode ringkas, reset."""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

import config
import keyboards as kb
from core.context import AppContext
from core.timefmt import COMMON_TZ
from handlers.common import answer_or_edit, safe_answer
from texts import t

logger = logging.getLogger("weatherbot.handlers.settings")
router = Router(name="settings")


def _lang(user: dict) -> str:
    return user.get("lang") or config.DEFAULT_LANG


def settings_text(user: dict) -> str:
    lang = _lang(user)
    lang_val = "Bahasa Indonesia" if user.get("lang") == "id" else "English"
    unit_val = "°C" if user.get("unit") == "c" else "°F"
    wind_val = {"kmh": "km/h", "ms": "m/s", "knots": "knots"}.get(user.get("wind_unit"), "km/h")
    rain_val = "mm" if user.get("rain_unit") == "mm" else "inch"
    tz_val = user.get("timezone") or config.DEFAULT_TIMEZONE
    compact = t(lang, "on") if user.get("compact") else t(lang, "off")
    return "\n".join([
        t(lang, "settings_title"), "",
        t(lang, "settings_lang", value=lang_val),
        t(lang, "settings_unit", value=unit_val),
        t(lang, "settings_wind", value=wind_val),
        t(lang, "settings_rain", value=rain_val),
        t(lang, "settings_timezone", value=tz_val),
        t(lang, "settings_compact", value=compact),
    ])


async def open_settings(target, ctx: AppContext, user_id: int) -> None:
    user = ctx.storage.get_user(user_id)
    text = settings_text(user)
    markup = kb.settings(_lang(user), user)
    if isinstance(target, CallbackQuery):
        await answer_or_edit(target, text, markup)
    else:
        await target.answer(text, reply_markup=markup)


@router.message(Command("setelan", "settings", "pengaturan"))
async def cmd_settings(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()
    await open_settings(message, ctx, message.from_user.id)


@router.callback_query(F.data == "m:set")
async def cb_settings(callback: CallbackQuery, state: FSMContext, ctx: AppContext):
    await state.clear()
    await safe_answer(callback)
    await open_settings(callback, ctx, callback.from_user.id)


# ------------------------------------------------------------------- pilihan --
@router.callback_query(F.data == "s:l")
async def cb_pick_lang(callback: CallbackQuery, ctx: AppContext):
    user = ctx.storage.get_user(callback.from_user.id)
    await safe_answer(callback)
    await answer_or_edit(callback, t(_lang(user), "pick_lang"), kb.pick_lang(_lang(user)))


@router.callback_query(F.data == "s:u")
async def cb_pick_unit(callback: CallbackQuery, ctx: AppContext):
    user = ctx.storage.get_user(callback.from_user.id)
    await safe_answer(callback)
    await answer_or_edit(callback, t(_lang(user), "pick_unit"), kb.pick_unit(_lang(user)))


@router.callback_query(F.data == "s:w")
async def cb_pick_wind(callback: CallbackQuery, ctx: AppContext):
    user = ctx.storage.get_user(callback.from_user.id)
    await safe_answer(callback)
    await answer_or_edit(callback, t(_lang(user), "pick_wind"), kb.pick_wind(_lang(user)))


@router.callback_query(F.data == "s:r")
async def cb_pick_rain(callback: CallbackQuery, ctx: AppContext):
    user = ctx.storage.get_user(callback.from_user.id)
    await safe_answer(callback)
    await answer_or_edit(callback, t(_lang(user), "pick_rain"), kb.pick_rain(_lang(user)))


@router.callback_query(F.data == "s:tz")
async def cb_pick_tz(callback: CallbackQuery, ctx: AppContext):
    user = ctx.storage.get_user(callback.from_user.id)
    await safe_answer(callback)
    await answer_or_edit(callback, t(_lang(user), "pick_timezone"),
                         kb.pick_timezone(_lang(user), user.get("timezone") or config.DEFAULT_TIMEZONE))


# -------------------------------------------------------------------- set nilai --
@router.callback_query(F.data.startswith("s:l:"))
async def cb_set_lang(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    value = (callback.data or "").split(":")[-1]
    if value not in ("id", "en"):
        await safe_answer(callback, "?", alert=True)
        return
    ctx.storage.update_user(user_id, lang=value)
    await safe_answer(callback, t(value, "settings_lang_changed",
                                  value="Bahasa Indonesia" if value == "id" else "English"))
    await open_settings(callback, ctx, user_id)


@router.callback_query(F.data.startswith("s:u:"))
async def cb_set_unit(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    value = (callback.data or "").split(":")[-1]
    if value not in ("c", "f"):
        await safe_answer(callback, "?", alert=True)
        return
    ctx.storage.update_user(user_id, unit=value)
    user = ctx.storage.get_user(user_id)
    await safe_answer(callback, t(_lang(user), "settings_unit_changed",
                                  value="°C" if value == "c" else "°F"))
    await open_settings(callback, ctx, user_id)


@router.callback_query(F.data.startswith("s:w:"))
async def cb_set_wind(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    value = (callback.data or "").split(":")[-1]
    if value not in ("kmh", "ms", "knots"):
        await safe_answer(callback, "?", alert=True)
        return
    ctx.storage.update_user(user_id, wind_unit=value)
    user = ctx.storage.get_user(user_id)
    await safe_answer(callback, t(_lang(user), "settings_wind_changed",
                                  value={"kmh": "km/h", "ms": "m/s", "knots": "knots"}[value]))
    await open_settings(callback, ctx, user_id)


@router.callback_query(F.data.startswith("s:r:"))
async def cb_set_rain(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    value = (callback.data or "").split(":")[-1]
    if value not in ("mm", "inch"):
        await safe_answer(callback, "?", alert=True)
        return
    ctx.storage.update_user(user_id, rain_unit=value)
    user = ctx.storage.get_user(user_id)
    await safe_answer(callback, t(_lang(user), "settings_rain_changed", value=value))
    await open_settings(callback, ctx, user_id)


@router.callback_query(F.data.startswith("s:tz:"))
async def cb_set_tz(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    raw = (callback.data or "").split(":")[-1]
    if not raw.isdigit():
        await safe_answer(callback, "?", alert=True)
        return
    idx = int(raw)
    if not (0 <= idx < len(COMMON_TZ)):
        await safe_answer(callback, "?", alert=True)
        return
    value = COMMON_TZ[idx]
    ctx.storage.update_user(user_id, timezone=value)
    user = ctx.storage.get_user(user_id)
    await safe_answer(callback, t(_lang(user), "settings_tz_changed", value=value))
    await open_settings(callback, ctx, user_id)


@router.callback_query(F.data == "s:c")
async def cb_toggle_compact(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    new_val = not bool(user.get("compact"))
    ctx.storage.update_user(user_id, compact=new_val)
    await safe_answer(callback, t(lang, "settings_compact_changed",
                                  value=t(lang, "on") if new_val else t(lang, "off")))
    await open_settings(callback, ctx, user_id)


# ---------------------------------------------------------------------- reset --
@router.callback_query(F.data == "s:reset")
async def cb_reset(callback: CallbackQuery, ctx: AppContext):
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    await safe_answer(callback)
    await answer_or_edit(callback, t(lang, "settings_reset_confirm"), kb.reset_confirm(lang))


@router.callback_query(F.data == "s:reset:yes")
async def cb_reset_yes(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    ctx.storage.reset_user(user_id)
    ctx.drop_report(user_id)
    await safe_answer(callback, t(lang, "settings_reset_done"))
    await open_settings(callback, ctx, user_id)
