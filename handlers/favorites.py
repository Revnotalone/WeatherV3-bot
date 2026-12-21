# -*- coding: utf-8 -*-
"""Handler favorit: daftar, simpan, hapus, pindah urutan, cek cepat."""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

import config
import keyboards as kb
from core.context import AppContext
from core.location_utils import favorite_entry, loc_from_favorite, loc_from_user
from core.safe import esc
from handlers.common import answer_or_edit, safe_answer, show_or_edit
from texts import t

logger = logging.getLogger("weatherbot.handlers.favorites")
router = Router(name="favorites")


def _lang(user: dict) -> str:
    return user.get("lang") or config.DEFAULT_LANG


def _favs(user: dict) -> list[dict]:
    return user.get("favorites") or []


# ------------------------------------------------------------------- tampilan --
def favorites_text(user: dict) -> str:
    lang = _lang(user)
    favs = _favs(user)
    lines = [t(lang, "fav_title"), ""]
    if not favs:
        lines.append(t(lang, "fav_empty"))
        return "\n".join(lines)
    lines.append(t(lang, "fav_tap"))
    for i, f in enumerate(favs[:20], 1):
        name = esc(f.get("name") or "?")
        admin = esc(f.get("admin1") or "")
        extra = f" · {admin}" if admin else ""
        lines.append(f"{i}. 🌤️ <b>{name}</b>{extra}")
    return "\n".join(lines)


def favorites_markup(user: dict):
    return kb.favorites(_lang(user), _favs(user))


async def _open_favorites(target, ctx: AppContext, user_id: int) -> None:
    user = ctx.storage.get_user(user_id)
    text = favorites_text(user)
    markup = favorites_markup(user)
    if isinstance(target, CallbackQuery):
        await answer_or_edit(target, text, markup)
    else:
        await target.answer(text, reply_markup=markup)


@router.message(Command("favorit", "favorites", "fav"))
async def cmd_favorites(message: Message, ctx: AppContext):
    await _open_favorites(message, ctx, message.from_user.id)


@router.callback_query(F.data == "m:fav")
async def cb_favorites(callback: CallbackQuery, ctx: AppContext):
    await safe_answer(callback)
    await _open_favorites(callback, ctx, callback.from_user.id)


# --------------------------------------------------------------------- simpan --
async def _refresh_card_markup(
    callback: CallbackQuery, ctx: AppContext, user_id: int, lang: str, saved: bool
) -> None:
    """Ubah tombol Simpan/Hapus pada kartu tanpa menyentuh teks.

    Aman kalau `callback.message` None (pesan sudah dihapus) — dulu akses
    langsung `.edit_reply_markup` pada None menimbulkan AttributeError.
    """
    msg = callback.message
    if msg is None:
        return
    try:
        report = ctx.get_cached_report(user_id)
        await msg.edit_reply_markup(
            reply_markup=kb.weather_card(
                lang, saved, has_bmkg=bool(report and report.bmkg),
            ),
        )
    except Exception:  # noqa: BLE001 - not modified / pesan hilang
        pass


@router.callback_query(F.data == "w:fav")
async def cb_fav_add(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    last = loc_from_user(user)
    if last is None:
        await safe_answer(callback, t(lang, "err_no_location"), alert=True)
        return
    favs = _favs(user)
    if any((f.get("name") or "").lower() == last.name.lower() for f in favs):
        await safe_answer(callback, t(lang, "fav_exists", city=esc(last.name)))
        return
    if len(favs) >= 20:
        await safe_answer(callback, t(lang, "fav_limit"), alert=True)
        return
    ctx.storage.add_favorite(user_id, favorite_entry(last))
    await safe_answer(callback, t(lang, "fav_added", city=esc(last.name)))
    # Perbarui tombol kartu supaya berubah jadi "Hapus"
    await _refresh_card_markup(callback, ctx, user_id, lang, True)


@router.callback_query(F.data == "w:unfav")
async def cb_fav_remove_last(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    last = loc_from_user(user)
    if last is None:
        await safe_answer(callback, t(lang, "err_no_location"), alert=True)
        return
    ctx.storage.remove_favorite(user_id, last.name)
    await safe_answer(callback, t(lang, "fav_removed", city=esc(last.name)))
    await _refresh_card_markup(callback, ctx, user_id, lang, False)


# -------------------------------------------------------------------- pilih --
@router.callback_query(F.data.startswith("fav:"))
async def cb_fav_open(callback: CallbackQuery, state: FSMContext, ctx: AppContext):
    await state.clear()
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    try:
        idx = int((callback.data or "").split(":", 1)[1])
    except (ValueError, IndexError):
        await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
        return
    favs = _favs(user)
    if idx < 0 or idx >= len(favs):
        await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
        await answer_or_edit(callback, favorites_text(user), favorites_markup(user))
        return
    await safe_answer(callback)
    loc = loc_from_favorite(favs[idx])
    if loc is None:
        await answer_or_edit(callback, t(lang, "err_bad_callback"), favorites_markup(user))
        return
    await show_or_edit(ctx, callback, loc)


@router.callback_query(F.data.startswith("favdel:"))
async def cb_fav_delete(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    try:
        idx = int((callback.data or "").split(":", 1)[1])
    except (ValueError, IndexError):
        await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
        return
    favs = _favs(user)
    if idx < 0 or idx >= len(favs):
        await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
        return
    name = favs[idx].get("name") or ""
    ctx.storage.remove_favorite(user_id, name)
    await safe_answer(callback, t(lang, "fav_removed", city=esc(name)))
    user = ctx.storage.get_user(user_id)
    await answer_or_edit(callback, favorites_text(user), favorites_markup(user))
