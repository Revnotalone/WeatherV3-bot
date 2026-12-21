# -*- coding: utf-8 -*-
"""Handler utama: /start, menu, bantuan, tentang, statistik, admin."""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

import config
import keyboards as kb
from core.context import AppContext
from core.safe import esc
from handlers.common import answer_or_edit
from texts import t

logger = logging.getLogger("weatherbot.handlers.start")
router = Router(name="start")


def _lang(user: dict) -> str:
    return user.get("lang") or config.DEFAULT_LANG


def _is_admin(user_id: int) -> bool:
    """Admin = terdaftar di ADMIN_IDS (dan ADMIN_IDS tidak kosong)."""
    from handlers.admin import is_admin
    return is_admin(user_id)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()
    user = ctx.storage.get_user(message.from_user.id)
    lang = _lang(user)
    name = esc(message.from_user.first_name or ("Kamu" if lang == "id" else "there"))
    text = t(
        lang, "welcome", name=name,
        n_models=len(config.CONSENSUS_MODELS) + 1,   # + MET Norway
    )
    await message.answer(text, reply_markup=kb.main_menu(
        lang, is_admin=_is_admin(message.from_user.id)))


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()
    user = ctx.storage.get_user(message.from_user.id)
    lang = _lang(user)
    await message.answer(t(lang, "main_menu"), reply_markup=kb.main_menu(
        lang, is_admin=_is_admin(message.from_user.id)))


@router.callback_query(F.data == "m:home")
async def cb_home(callback: CallbackQuery, state: FSMContext, ctx: AppContext):
    await state.clear()
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    await answer_or_edit(callback, t(lang, "main_menu"), kb.main_menu(
        lang, is_admin=_is_admin(callback.from_user.id)))
    await callback.answer()


@router.callback_query(F.data == "m:help")
async def cb_help(callback: CallbackQuery, ctx: AppContext):
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    text = t(lang, "help_text", bot_username=ctx.bot_username or "namabot",
             n_models=len(config.CONSENSUS_MODELS) + 1)
    await answer_or_edit(callback, text, kb.help_menu(lang))
    await callback.answer()


@router.message(Command("bantuan", "help"))
async def cmd_help(message: Message, ctx: AppContext):
    user = ctx.storage.get_user(message.from_user.id)
    lang = _lang(user)
    text = t(lang, "help_text", bot_username=ctx.bot_username or "namabot",
             n_models=len(config.CONSENSUS_MODELS) + 1)
    await message.answer(text, reply_markup=kb.help_menu(lang))


@router.callback_query(F.data == "m:about")
async def cb_about(callback: CallbackQuery, ctx: AppContext):
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    text = t(lang, "about_text", version=config.APP_VERSION,
             n_models=len(config.CONSENSUS_MODELS) + 1)
    await answer_or_edit(callback, text, kb.about_menu(lang))
    await callback.answer()


@router.message(Command("tentang", "about"))
async def cmd_about(message: Message, ctx: AppContext):
    user = ctx.storage.get_user(message.from_user.id)
    lang = _lang(user)
    text = t(lang, "about_text", version=config.APP_VERSION,
             n_models=len(config.CONSENSUS_MODELS) + 1)
    await message.answer(text, reply_markup=kb.about_menu(lang))


@router.message(Command("id"))
async def cmd_id(message: Message, ctx: AppContext):
    await message.answer(f"🆔 <code>{message.from_user.id}</code>")
