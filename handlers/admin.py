# -*- coding: utf-8 -*-
"""Panel admin: /admin (inline) plus /stats, /clearstats, /broadcast.

Semua akses digate dua kali: sekali saat menampilkan panel dan sekali lagi
saat tombol diklik — callback data bisa dikirim ulang oleh siapa pun yang
pernah melihat pesan panel, dan pesan itu bisa saja diteruskan ke chat lain.

Pesan & logika dipakai bersama oleh perintah teks dan tombol inline supaya
hasilnya identik (dulu keduanya punya salinan logika sendiri yang bisa
menyimpang).
"""
from __future__ import annotations

import asyncio
import importlib
import logging
from typing import Optional

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

import config
import keyboards as kb
from core.context import AppContext
from handlers.common import answer_or_edit, lang_of, safe_answer
from states import AdminStates
from texts import t

logger = logging.getLogger("weatherbot.handlers.admin")
router = Router(name="admin")

MAX_BROADCAST_LEN = 3900


# --------------------------------------------------------------------- gate --
def is_admin(user_id: int) -> bool:
    """Admin = terdaftar di ADMIN_IDS, dan ADMIN_IDS tidak kosong."""
    return bool(config.ADMIN_IDS) and user_id in config.ADMIN_IDS


def _gate_key() -> Optional[str]:
    """Key teks penolakan, atau None kalau admin dikonfigurasi."""
    return None if config.ADMIN_IDS else "err_admin_not_configured"


async def admin_gate_message(message: Message, ctx: AppContext) -> Optional[str]:
    """Return kode bahasa kalau boleh lanjut; kirim penolakan kalau tidak."""
    user = ctx.storage.get_user(message.from_user.id)
    lang = lang_of(user)
    if not config.ADMIN_IDS:
        await message.answer(t(lang, "err_admin_not_configured"))
        return None
    if not is_admin(message.from_user.id):
        await message.answer(t(lang, "err_admin_only"))
        return None
    return lang


async def _deny(callback: CallbackQuery, ctx: AppContext) -> None:
    user = ctx.storage.get_user(callback.from_user.id)
    lang = lang_of(user)
    key = _gate_key() or "err_admin_only"
    await safe_answer(callback, t(lang, key), alert=True)


# --------------------------------------------------------------------- teks --
def panel_text(ctx: AppContext, lang: str) -> str:
    s = ctx.stats()
    return (
        t(lang, "admin_title")
        + "\n" + t(lang, "admin_panel_hint")
        + f"\n\n👥 {s['total_users']} user · ⭐ {s['favorites']} favorit"
          f" · 🗂️ {s['cache_files']} cache ({s['cache_size']})"
    )


def panel_stats_text(ctx: AppContext, lang: str) -> str:
    s = ctx.stats()
    return t(
        lang, "stats_text",
        users=s["total_users"], favorites=s["favorites"], requests=s["requests"],
        http=s["http_requests"], cache_files=s["cache_files"],
        cache_size=s["cache_size"], hits=s["hits"], stale=s["stale"],
        misses=s["misses"], uptime=s["uptime"],
    )


# -------------------------------------------------------------------- aksi --
async def clear_cache(ctx: AppContext) -> int:
    return await asyncio.to_thread(ctx.cache.purge_older_than, 0)


async def run_broadcast(bot, ctx: AppContext, text: str) -> tuple[int, int]:
    from services.broadcast import broadcast_text
    return await broadcast_text(bot, ctx.storage, text[:MAX_BROADCAST_LEN])


def _recipients(ctx: AppContext) -> list[int]:
    return [uid for uid in ctx.storage.all_user_ids()
            if not ctx.storage.get_user(uid).get("blocked")]


# ----------------------------------------------------------------- commands --
@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()
    lang = await admin_gate_message(message, ctx)
    if lang is None:
        return
    await message.answer(panel_text(ctx, lang), reply_markup=kb.admin_menu(lang))


@router.message(Command("stats"))
async def cmd_stats(message: Message, ctx: AppContext):
    lang = await admin_gate_message(message, ctx)
    if lang is None:
        return
    await message.answer(panel_stats_text(ctx, lang),
                         reply_markup=kb.admin_back(lang))


@router.message(Command("clearstats"))
async def cmd_cache_clear(message: Message, ctx: AppContext):
    lang = await admin_gate_message(message, ctx)
    if lang is None:
        return
    n = await clear_cache(ctx)
    await message.answer(t(lang, "admin_cache_cleared", n=n),
                         reply_markup=kb.admin_back(lang))


@router.message(Command("broadcast"))
async def cmd_broadcast(message: Message, state: FSMContext, ctx: AppContext):
    lang = await admin_gate_message(message, ctx)
    if lang is None:
        return
    payload = (message.text or "").split(maxsplit=1)
    if len(payload) < 2 or not payload[1].strip():
        # Tanpa argumen = masuk mode interaktif, bukan cuma pesan bantuan.
        await state.set_state(AdminStates.broadcast)
        await message.answer(t(lang, "admin_broadcast_prompt"),
                             reply_markup=kb.admin_back(lang))
        return
    ids = _recipients(ctx)
    if not ids:
        await message.answer(t(lang, "admin_broadcast_no_users"),
                             reply_markup=kb.admin_back(lang))
        return
    await message.answer(t(lang, "admin_broadcast_running", n=len(ids)))
    ok, fail = await run_broadcast(message.bot, ctx, payload[1].strip())
    await message.answer(t(lang, "admin_broadcast_done", ok=ok, fail=fail),
                         reply_markup=kb.admin_back(lang))


# -------------------------------------------------------------------- panel --
@router.callback_query(F.data == "m:admin")
async def cb_admin(callback: CallbackQuery, state: FSMContext, ctx: AppContext):
    await state.clear()
    if not is_admin(callback.from_user.id):
        await _deny(callback, ctx)
        return
    lang = lang_of(ctx.storage.get_user(callback.from_user.id))
    await answer_or_edit(callback, panel_text(ctx, lang), kb.admin_menu(lang))
    await safe_answer(callback)


@router.callback_query(F.data == "a:stats")
async def cb_admin_stats(callback: CallbackQuery, ctx: AppContext):
    if not is_admin(callback.from_user.id):
        await _deny(callback, ctx)
        return
    lang = lang_of(ctx.storage.get_user(callback.from_user.id))
    await answer_or_edit(callback, panel_stats_text(ctx, lang), kb.admin_back(lang))
    await safe_answer(callback)


@router.callback_query(F.data == "a:cache")
async def cb_admin_cache(callback: CallbackQuery, ctx: AppContext):
    if not is_admin(callback.from_user.id):
        await _deny(callback, ctx)
        return
    lang = lang_of(ctx.storage.get_user(callback.from_user.id))
    try:
        n = await clear_cache(ctx)
    except Exception as exc:  # noqa: BLE001
        logger.exception("bersihkan cache gagal: %s", exc)
        await safe_answer(callback, t(lang, "err_generic"), alert=True)
        return
    await answer_or_edit(callback, t(lang, "admin_cache_cleared", n=n),
                         kb.admin_back(lang))
    await safe_answer(callback)


@router.callback_query(F.data == "a:reload")
async def cb_admin_reload(callback: CallbackQuery, ctx: AppContext):
    if not is_admin(callback.from_user.id):
        await _deny(callback, ctx)
        return
    lang = lang_of(ctx.storage.get_user(callback.from_user.id))
    try:
        importlib.reload(config)
    except Exception as exc:  # noqa: BLE001 - config rusak, bot tetap jalan
        logger.exception("reload config gagal: %s", exc)
        await safe_answer(callback, t(lang, "err_generic"), alert=True)
        return
    await answer_or_edit(callback, t(lang, "admin_reload_done"), kb.admin_back(lang))
    await safe_answer(callback)


# ----------------------------------------------------------------- broadcast --
@router.callback_query(F.data == "a:bc")
async def cb_admin_broadcast(callback: CallbackQuery, state: FSMContext,
                             ctx: AppContext):
    if not is_admin(callback.from_user.id):
        await _deny(callback, ctx)
        return
    lang = lang_of(ctx.storage.get_user(callback.from_user.id))
    await state.clear()
    await state.set_state(AdminStates.broadcast)
    await answer_or_edit(callback, t(lang, "admin_broadcast_prompt"),
                         kb.admin_back(lang))
    await safe_answer(callback)


# ~startswith("/") penting: perintah lain (mis. /start, /admin) harus tetap
# sampai ke handler Command, bukan dianggap isi broadcast.
@router.message(AdminStates.broadcast, F.text, ~F.text.startswith("/"))
async def fsm_broadcast_text(message: Message, state: FSMContext, ctx: AppContext):
    """Teks admin saat state broadcast = isi pesan, lalu minta konfirmasi."""
    lang = lang_of(ctx.storage.get_user(message.from_user.id))
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    text = (message.text or "").strip()
    if not text:
        await message.answer(t(lang, "admin_broadcast_empty"))
        return
    if len(text) > MAX_BROADCAST_LEN:
        text = text[:MAX_BROADCAST_LEN]
    # Pratinjau sebelumnya (kalau admin mengirim teks lagi) dihapus supaya
    # chat tidak dipenuhi beberapa pratinjau broadcast.
    old = await state.get_data()
    old_id = (old or {}).get("bc_preview_id")
    if old_id and message.bot is not None:
        try:
            await message.bot.delete_message(message.chat.id, int(old_id))
        except Exception:  # noqa: BLE001 - sudah terhapus / terlalu tua
            pass
    n = len(_recipients(ctx))
    if not n:
        await state.clear()
        await message.answer(t(lang, "admin_broadcast_no_users"),
                             reply_markup=kb.admin_back(lang))
        return
    sent = await message.answer(
        t(lang, "admin_broadcast_preview", n=n, text=text),
        reply_markup=kb.admin_broadcast_confirm(lang),
    )
    await state.update_data(bc_text=text,
                            bc_preview_id=getattr(sent, "message_id", None))


@router.callback_query(F.data == "a:bc:yes")
async def cb_admin_broadcast_yes(callback: CallbackQuery, state: FSMContext,
                                 ctx: AppContext):
    if not is_admin(callback.from_user.id):
        await _deny(callback, ctx)
        return
    lang = lang_of(ctx.storage.get_user(callback.from_user.id))
    data = await state.get_data()
    text = (data or {}).get("bc_text") or ""
    await state.clear()
    if not text.strip():
        await answer_or_edit(callback, t(lang, "admin_broadcast_empty"),
                             kb.admin_back(lang))
        await safe_answer(callback)
        return
    ids = _recipients(ctx)
    if not ids:
        await answer_or_edit(callback, t(lang, "admin_broadcast_no_users"),
                             kb.admin_back(lang))
        await safe_answer(callback)
        return
    await answer_or_edit(callback, t(lang, "admin_broadcast_running", n=len(ids)))
    await safe_answer(callback)
    ok, fail = await run_broadcast(callback.bot, ctx, text)
    # Hasil mengedit pesan status yang sama — chat admin tidak dipenuhi pesan
    # baru hanya untuk laporan "selesai".
    await answer_or_edit(callback, t(lang, "admin_broadcast_done", ok=ok, fail=fail),
                         kb.admin_back(lang))


@router.callback_query(F.data == "a:bc:cancel")
async def cb_admin_broadcast_cancel(callback: CallbackQuery, state: FSMContext,
                                    ctx: AppContext):
    if not is_admin(callback.from_user.id):
        await _deny(callback, ctx)
        return
    lang = lang_of(ctx.storage.get_user(callback.from_user.id))
    await state.clear()
    await answer_or_edit(callback, t(lang, "admin_broadcast_cancelled"),
                         kb.admin_menu(lang))
    await safe_answer(callback)
