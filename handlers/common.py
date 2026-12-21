# -*- coding: utf-8 -*-
"""Helper bersama handler: jawab callback, edit/kirim pesan aman, escape."""
from __future__ import annotations

import logging
from typing import Any, Optional

from aiogram.types import CallbackQuery, InlineKeyboardMarkup, InputMediaDocument, InputMediaPhoto

import config
import keyboards as kb
from core.context import AppContext
from core.models import Location, WeatherReport
from services.render import render_weather_card

logger = logging.getLogger("weatherbot.handlers.common")


def lang_of(user: dict[str, Any]) -> str:
    return user.get("lang") or config.DEFAULT_LANG


def unit_of(user: dict[str, Any]) -> str:
    return user.get("unit") or config.DEFAULT_UNIT


def wind_of(user: dict[str, Any]) -> str:
    return user.get("wind_unit") or "kmh"


def rain_of(user: dict[str, Any]) -> str:
    return user.get("rain_unit") or "mm"


def is_favorite(user: dict[str, Any], loc: Location) -> bool:
    return any((f.get("name") or "").lower() == loc.name.lower()
               for f in (user.get("favorites") or []))


def cb_chat_id(callback: CallbackQuery) -> int:
    """Chat tujuan callback.

    `callback.message` bisa None: callback dari pesan inline, atau pesan yang
    sudah dihapus sebelum tombol ditekan. Dulu akses `.message.chat.id` langsung
    membuat AttributeError di jalur normal (tertutupi error handler).
    """
    msg = callback.message
    if msg is not None:
        return msg.chat.id
    return callback.from_user.id


async def cb_reply(callback: CallbackQuery, text: str, **kwargs: Any) -> Any:
    """Kirim pesan baru ke chat callback; aman saat `callback.message` None."""
    msg = callback.message
    if msg is not None:
        return await msg.answer(text, **kwargs)
    return await callback.bot.send_message(cb_chat_id(callback), text, **kwargs)


async def cb_reply_photo(callback: CallbackQuery, photo: Any, **kwargs: Any) -> Any:
    msg = callback.message
    if msg is not None:
        return await msg.answer_photo(photo, **kwargs)
    return await callback.bot.send_photo(cb_chat_id(callback), photo, **kwargs)


async def cb_reply_document(callback: CallbackQuery, document: Any, **kwargs: Any) -> Any:
    msg = callback.message
    if msg is not None:
        return await msg.answer_document(document, **kwargs)
    return await callback.bot.send_document(cb_chat_id(callback), document, **kwargs)


async def safe_answer(callback: CallbackQuery, text: str = "", alert: bool = False) -> None:
    try:
        await callback.answer(text or None, show_alert=alert)
    except Exception:  # noqa: BLE001 - callback terlalu tua / sudah dijawab
        pass


async def _delete_message(msg: Any) -> bool:
    try:
        await msg.delete()
        return True
    except Exception:  # noqa: BLE001 - sudah dihapus / terlalu tua
        return False


def _has_media(msg: Any) -> bool:
    return bool(getattr(msg, "photo", None) or getattr(msg, "document", None))


async def answer_or_edit(
    callback: CallbackQuery,
    text: str,
    markup: Optional[InlineKeyboardMarkup] = None,
) -> None:
    """Edit pesan callback kalau bisa; kalau tidak, ganti pesan itu.

    Kalau pesan sumber adalah foto/dokumen, Telegram menolak edit_text
    ("there is no text in the message"). Dulu fallback-nya mengirim pesan
    BARU sehingga tiap klik tombol menambah satu pesan di chat. Sekarang
    pesan lama dihapus dulu sebelum pesan pengganti dikirim: chat tetap
    berisi satu pesan yang sama.
    """
    kwargs: dict[str, Any] = {"parse_mode": "HTML"}
    if markup is not None:
        kwargs["reply_markup"] = markup
    msg = callback.message
    if msg is not None:
        try:
            await msg.edit_text(text, **kwargs)
            return
        except Exception as exc:  # noqa: BLE001
            if "not modified" in str(exc).lower():
                return
            if _has_media(msg):
                await _delete_message(msg)
    try:
        await callback.bot.send_message(cb_chat_id(callback), text, **kwargs)
    except Exception as exc2:  # noqa: BLE001
        logger.debug("fallback kirim pesan gagal: %s", exc2)


async def cb_edit_photo(callback: CallbackQuery, photo: Any, **kwargs: Any) -> Any:
    """Tampilkan foto di pesan yang sama dengan tombol yang diklik.

    - Pesan sumber sudah berupa foto → `edit_media` (spesial: Telegram hanya
      mengizinkan edit media pada pesan foto; `edit_message_media` menolak
      pesan teks).
    - Pesan sumber berupa teks → dihapus lalu foto dikirim ke chat yang sama,
      sehingga tidak ada pesan lama yang menggantung.
    """
    msg = callback.message
    if msg is not None:
        if getattr(msg, "photo", None):
            try:
                media = InputMediaPhoto(
                    media=photo,
                    caption=kwargs.get("caption"),
                    parse_mode="HTML",
                )
                await msg.edit_media(media, reply_markup=kwargs.get("reply_markup"))
                return msg
            except Exception as exc:  # noqa: BLE001
                if "not modified" in str(exc).lower():
                    return msg
                logger.debug("edit_media foto gagal, kirim ulang: %s", exc)
        await _delete_message(msg)
    return await cb_reply_photo(callback, photo, **kwargs)


async def cb_edit_document(callback: CallbackQuery, document: Any, **kwargs: Any) -> Any:
    """Kirim dokumen menggantikan pesan callback (bukan menumpuk pesan baru)."""
    msg = callback.message
    if msg is not None:
        if getattr(msg, "document", None):
            try:
                media = InputMediaDocument(
                    media=document,
                    caption=kwargs.get("caption"),
                    parse_mode="HTML",
                )
                await msg.edit_media(media, reply_markup=kwargs.get("reply_markup"))
                return msg
            except Exception as exc:  # noqa: BLE001
                if "not modified" in str(exc).lower():
                    return msg
        await _delete_message(msg)
    return await cb_reply_document(callback, document, **kwargs)


async def show_or_edit(ctx: AppContext, callback: CallbackQuery, loc: Location) -> Optional[WeatherReport]:
    """Tampilkan kartu cuaca untuk `loc`, mengedit pesan callback bila bisa."""
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = lang_of(user)
    report = await ctx.build_report(loc, lang, marine=True, flood=True, quakes=True)
    ctx.put_report(user_id, report, loc)
    ctx.storage.update_user(
        user_id, last_city=loc.name, last_query=loc.query, last_lat=loc.lat,
        last_lon=loc.lon, last_adm4=loc.adm4, last_tz=loc.timezone,
    )
    user = ctx.storage.get_user(user_id)
    text = render_weather_card(
        report, lang_of(user), unit_of(user), wind_of(user),
        compact=bool(user.get("compact")),
    )
    markup = kb.weather_card(lang_of(user), is_favorite(user, loc),
                             has_bmkg=report.bmkg is not None)
    await answer_or_edit(callback, text, markup)
    return report
