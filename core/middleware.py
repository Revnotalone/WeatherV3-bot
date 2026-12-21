# -*- coding: utf-8 -*-
"""Middleware aiogram: injeksi AppContext, pencatatan user, dan throttle.

Kenapa middleware, bukan global?
  - Handler tetap bisa dites dengan ctx palsu (cukup panggil fungsinya).
  - Tidak ada `import bot` melingkar (circular import) seperti pola v1.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

import config
from core.context import AppContext
from texts import t

logger = logging.getLogger("weatherbot.middleware")


class ContextMiddleware(BaseMiddleware):
    """Menyisipkan `ctx` (AppContext) ke kwargs setiap handler."""

    def __init__(self, ctx: AppContext):
        self.ctx = ctx

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        data["ctx"] = self.ctx
        return await handler(event, data)


class UserMiddleware(BaseMiddleware):
    """Pastikan user terdaftar & `last_seen` ter-update (tanpa tulis disk)."""

    def __init__(self, ctx: AppContext):
        self.ctx = ctx

    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        if user is not None and not user.is_bot:
            try:
                self.ctx.storage.get_user(user.id)   # daftarkan bila baru
                self.ctx.storage.touch(user.id)
            except Exception as exc:  # noqa: BLE001 - jangan blokir pesan
                logger.debug("gagal touch user %s: %s", user.id, exc)
        return await handler(event, data)


class ThrottleMiddleware(BaseMiddleware):
    """Batas laju per user supaya satu orang tidak bisa membanjiri API.

    Sliding window sederhana: maks `limit` aksi per `window` detik. Hanya
    pesan & callback yang dihitung; update lain diteruskan.
    """

    def __init__(self, limit: int = 12, window: float = 10.0):
        self.limit = limit
        self.window = window
        self._hits: dict[int, list[float]] = {}

    def _allowed(self, user_id: int) -> bool:
        now = time.monotonic()
        stamps = self._hits.setdefault(user_id, [])
        cutoff = now - self.window
        while stamps and stamps[0] < cutoff:
            stamps.pop(0)
        if len(stamps) >= self.limit:
            return False
        stamps.append(now)
        # Bersihkan entri user yang sudah lama tidak aktif
        if len(self._hits) > 5000:
            for uid in [u for u, s in self._hits.items() if not s or s[-1] < cutoff]:
                self._hits.pop(uid, None)
        return True

    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        if user is None or user.is_bot:
            return await handler(event, data)
        if user.id in config.ADMIN_IDS:
            return await handler(event, data)
        if not self._allowed(user.id):
            ctx: AppContext | None = data.get("ctx")
            lang = config.DEFAULT_LANG
            if ctx is not None:
                lang = ctx.storage.get_user(user.id).get("lang") or lang
            text = t(lang, "err_rate_limit")
            try:
                if isinstance(event, CallbackQuery):
                    await event.answer(text, show_alert=False)
                    return None
                if isinstance(event, Message):
                    await event.answer(text)
                    return None
            except Exception:  # noqa: BLE001
                pass
            return None
        return await handler(event, data)
