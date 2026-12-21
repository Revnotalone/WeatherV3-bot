# -*- coding: utf-8 -*-
"""Error handler global + fallback untuk pesan teks bebas (nama kota)."""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import ErrorEvent, Message

import config
import keyboards as kb
from core.context import AppContext
from texts import t

logger = logging.getLogger("weatherbot.handlers.errors")
router = Router(name="errors")


@router.errors()
async def on_error(event: ErrorEvent, ctx: AppContext | None = None):
    """Handler error global.

    `ctx` WAJIB opsional: error handler dipanggil dari ErrorsMiddleware
    (outer middleware Dispatcher), dan middleware injeksi ctx berjalan di
    rantai yang berbeda. Kalau ctx tidak tersedia, jangan sampai handler
    error ikut meledak — itu yang dulu membuat error asli tertutupi oleh
    `TypeError: on_error() missing 1 required positional argument: 'ctx'`.
    """
    exc = event.exception
    logger.exception("Update gagal diproses: %s", exc, exc_info=exc)

    update = event.update
    target = None
    user_id = None
    if update.message is not None:
        target = update.message
        user_id = update.message.from_user.id if update.message.from_user else None
    elif update.callback_query is not None:
        target = update.callback_query
        user_id = update.callback_query.from_user.id if update.callback_query.from_user else None

    lang = config.DEFAULT_LANG
    if user_id is not None and ctx is not None:
        try:
            lang = ctx.storage.get_user(user_id).get("lang") or lang
        except Exception:  # noqa: BLE001
            pass

    if isinstance(exc, TelegramAPIError):
        text = t(lang, "err_generic")
    else:
        text = t(lang, "err_generic")

    try:
        if target is not None and hasattr(target, "answer"):
            if hasattr(target, "message"):   # CallbackQuery
                await target.answer(text, show_alert=True)
            else:
                await target.answer(text)
    except Exception:  # noqa: BLE001 - jangan rekursi
        pass
    return True


@router.message(F.text & ~F.text.startswith("/"))
async def free_text(message: Message, state: FSMContext, ctx: AppContext):
    """Teks bebas tanpa state → anggap nama kota (paling ramah pengguna)."""
    text = (message.text or "").strip()
    if len(text) < 2:
        return
    if state is not None:
        await state.clear()
    from handlers.weather import show_query
    await show_query(
        ctx, user_id=message.from_user.id, chat_id=message.chat.id,
        query=text, bot=message.bot, reply_to=message.message_id,
    )


@router.message()
async def fallback(message: Message, ctx: AppContext):
    user = ctx.storage.get_user(message.from_user.id)
    lang = user.get("lang") or config.DEFAULT_LANG
    await message.answer(t(lang, "ask_city") + "\n" + t(lang, "ask_city_examples"),
                         reply_markup=kb.main_menu(lang))
