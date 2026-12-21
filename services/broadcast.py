# -*- coding: utf-8 -*-
"""Broadcast massal untuk admin, dengan batas laju dan penandaan user blokir.

Dipisah dari handler supaya bisa dipakai panel admin maupun perintah
`/broadcast`, dan bisa dites tanpa aiogram.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable, Optional

from aiogram.exceptions import (
    TelegramForbiddenError,
    TelegramRetryAfter,
    TelegramBadRequest,
)

from core.storage import JSONStorage

logger = logging.getLogger("weatherbot.broadcast")

# Jeda antar pesan: ~20 pesan/detik. Telegram membatasi ~30 pesan/detik untuk
# bot, jadi ini aman sekaligus tidak membuat broadcast jalan berjam-jam.
SEND_DELAY = 0.05

# Alasan yang berarti user TIDAK akan pernah bisa dikirimi lagi.
_PERMANENT = ("bot was blocked by the user", "user is deactivated",
              "chat not found", "peer_id_invalid", "bot can't initiate")


def _is_permanent(exc: BaseException) -> bool:
    """True kalau kegagalan berarti user sudah tidak bisa dihubungi lagi.

    PENTING: rate limit (429) dan gangguan jaringan BUKAN alasan permanen.
    Dulu semua exception menandai user `blocked`, sehingga satu kali kena
    flood-wait bisa membuat broadcast berikutnya melewati hampir semua user.
    """
    if isinstance(exc, TelegramForbiddenError):
        return True
    if isinstance(exc, TelegramRetryAfter):
        return False
    if isinstance(exc, TelegramBadRequest):
        text = str(exc).lower()
        return any(marker in text for marker in _PERMANENT)
    return False


async def broadcast_text(
    bot: Any,
    storage: JSONStorage,
    text: str,
    *,
    delay: float = SEND_DELAY,
    progress: Optional[Callable[[int, int], Awaitable[None]]] = None,
    progress_every: int = 25,
) -> tuple[int, int]:
    """Kirim `text` ke semua user aktif. Return (terkirim, gagal).

    User yang gagal secara permanen (memblokir bot / akun dihapus) ditandai
    `blocked` supaya tidak dicoba lagi di broadcast berikutnya. Kegagalan
    sementara (rate limit, timeout) tidak menandai apa pun.
    """
    user_ids = [uid for uid in storage.all_user_ids()
                if not (storage.get_user(uid).get("blocked"))]
    total = len(user_ids)
    ok = fail = 0
    for idx, uid in enumerate(user_ids, 1):
        for attempt in (1, 2):
            try:
                await bot.send_message(uid, text, parse_mode="HTML",
                                       disable_web_page_preview=True)
                ok += 1
                break
            except TelegramRetryAfter as exc:
                # Hormati flood-wait lalu coba sekali lagi.
                wait = min(float(getattr(exc, "retry_after", 1)) + 0.5, 30.0)
                logger.info("flood-wait %.1fs pada broadcast, menunggu", wait)
                await asyncio.sleep(wait)
                if attempt == 2:
                    fail += 1
            except Exception as exc:  # noqa: BLE001 - satu user gagal, lanjut
                fail += 1
                logger.debug("broadcast ke %s gagal: %s", uid, exc)
                if _is_permanent(exc):
                    storage.set_blocked(uid, True)
                break
        if progress is not None and (idx % progress_every == 0 or idx == total):
            try:
                await progress(idx, total)
            except Exception:  # noqa: BLE001 - progres kosmetik
                pass
        if delay:
            await asyncio.sleep(delay)
    return ok, fail
