# -*- coding: utf-8 -*-
"""Animasi loading ala JARVIS: spinner braille, progress bar, chat action.

Perbaikan dari versi lama: spinner BENAR-BENAR berputar selama I/O
(sebelumnya task background cuma sleep tanpa edit pesan).

Desain:
  - LoadingAnimator.start() mengirim pesan awal.
  - _spin_loop() jalan tiap 700ms mengedit spinner + progress bar.
  - step() memperbarui label & persen (spinner tetap berputar).
  - finish()/reveal() menghentikan loop lalu mengganti pesan dengan hasil.
  - Semua edit dibungkus try/except: pesan dihapus user / "message is not
    modified" tidak boleh mematikan alur.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.types import InlineKeyboardMarkup, Message

from texts import t

logger = logging.getLogger("weatherbot.animations")

SPINNER = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
PULSE = ["🟢", "🟡", "🟠", "🔵"]
BAR_WIDTH = 12
SPIN_INTERVAL = 0.75


def progress_bar(pct: int, width: int = BAR_WIDTH) -> str:
    pct = max(0, min(100, int(pct)))
    filled = round(width * pct / 100)
    return "▓" * filled + "░" * (width - filled)


def _label_keys(lang: str) -> set[str]:
    from texts import TEXTS
    return set((TEXTS.get(lang) or TEXTS["id"]).keys())


class LoadingAnimator:
    def __init__(self, bot: Bot, chat_id: int, lang: str = "id",
                 reply_to: Optional[int] = None):
        self.bot = bot
        self.chat_id = chat_id
        self.lang = lang
        self.reply_to = reply_to
        self.message: Optional[Message] = None
        self._label = t(lang, "loading_stage_forecast")
        self._pct = 5
        self._frame = 0
        self._stop = asyncio.Event()
        self._task: Optional[asyncio.Task] = None
        self._last_edit = 0.0
        self._started_at = 0.0
        self._failed = False

    # --------------------------------------------------------------- internal --
    def _text(self) -> str:
        frame = SPINNER[self._frame % len(SPINNER)]
        return t(self.lang, "loading",
                 spinner=frame, label=self._label,
                 bar=progress_bar(self._pct), pct=self._pct)

    async def _spin_loop(self) -> None:
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=SPIN_INTERVAL)
                return
            except asyncio.TimeoutError:
                pass
            self._frame += 1
            # Spinner tetap berputar meski persen tidak berubah, dan progres
            # "merangkak" pelan supaya terasa hidup tanpa menipu (maks 92%).
            if self._pct < 92 and time.monotonic() - self._last_edit > 2.5:
                self._pct = min(92, self._pct + 1)
            await self._edit(self._text())

    async def _edit(self, text: str, markup: Optional[InlineKeyboardMarkup] = None) -> None:
        if self.message is None or self._failed:
            return
        try:
            await self.bot.edit_message_text(
                chat_id=self.chat_id,
                message_id=self.message.message_id,
                text=text,
                parse_mode="HTML",
                reply_markup=markup,
            )
            self._last_edit = time.monotonic()
        except TelegramRetryAfter as exc:
            # Rate limit Telegram: tunggu lalu coba sekali lagi
            await asyncio.sleep(min(exc.retry_after, 3))
            try:
                await self.bot.edit_message_text(
                    chat_id=self.chat_id, message_id=self.message.message_id,
                    text=text, parse_mode="HTML", reply_markup=markup,
                )
            except Exception:  # noqa: BLE001
                pass
        except TelegramBadRequest as exc:
            # "message is not modified" itu normal; pesan dihapus juga normal
            if "not modified" not in str(exc).lower():
                logger.debug("edit animasi dilewati: %s", exc)
        except Exception as exc:  # noqa: BLE001 - animasi kosmetik
            logger.debug("edit animasi gagal total: %s", exc)
            self._failed = True

    # ---------------------------------------------------------------- publik --
    async def start(
        self,
        label: Optional[str] = None,
        pct: int = 5,
        edit_message: Optional[Message] = None,
    ) -> None:
        """Mulai animasi.

        `edit_message` dipakai saat dipanggil dari callback: pesan yang sudah
        ada di chat di-edit langsung, TIDAK mengirim pesan baru. Tanpa ini,
        setiap klik tombol akan meninggalkan satu pesan "loading" yang
        menggantung selamanya di chat.
        """
        self._label = label or t(self.lang, "loading_stage_forecast")
        self._pct = pct
        self._started_at = time.monotonic()
        try:
            await self.bot.send_chat_action(self.chat_id, "typing")
        except Exception:  # noqa: BLE001
            pass

        if edit_message is not None and self._is_media(edit_message):
            # Pesan sumber berupa foto/dokumen (mis. grafik/radar): teks TIDAK
            # bisa mengeditnya (Telegram: "there is no text in the message").
            # Hapus lalu kirim pesan pengganti supaya chat tetap berisi SATU
            # pesan — bukan menumpuk pesan baru di bawahnya.
            await self._delete(edit_message)
            edit_message = None

        if edit_message is not None:
            self.message = edit_message
            await self._edit(self._text())
            self._task = asyncio.create_task(self._spin_loop())
            return

        try:
            self.message = await self.bot.send_message(
                self.chat_id, self._text(), parse_mode="HTML",
                reply_to_message_id=self.reply_to,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("gagal kirim pesan loading: %s", exc)
            self._failed = True
            return
        self._task = asyncio.create_task(self._spin_loop())

    @staticmethod
    def _is_media(message: Optional[Message]) -> bool:
        return bool(message is not None and (
            getattr(message, "photo", None) or getattr(message, "document", None)
        ))

    @staticmethod
    async def _delete(message: Optional[Message]) -> None:
        if message is None:
            return
        try:
            await message.delete()
        except Exception:  # noqa: BLE001 - sudah dihapus / terlalu tua
            pass

    async def step(self, label: str, pct: int) -> None:
        """Perbarui label & persen. `label` boleh key texts atau teks siap pakai."""
        self._label = t(self.lang, label) if label in _label_keys(self.lang) else label
        self._pct = max(self._pct, min(99, pct))
        await self._edit(self._text())
        try:
            await self.bot.send_chat_action(self.chat_id, "typing")
        except Exception:  # noqa: BLE001
            pass

    async def _stop_spin(self) -> None:
        self._stop.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=2.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._task.cancel()
            self._task = None

    async def finish(self) -> None:
        await self._stop_spin()

    async def reveal(self, text: str, markup: Optional[InlineKeyboardMarkup] = None) -> Optional[Message]:
        """Ganti pesan loading dengan hasil final."""
        await self._stop_spin()
        if self.message is None:
            try:
                return await self.bot.send_message(
                    self.chat_id, text, parse_mode="HTML", reply_markup=markup,
                    reply_to_message_id=self.reply_to,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("gagal kirim pesan final: %s", exc)
                return None
        try:
            return await self.bot.edit_message_text(
                chat_id=self.chat_id, message_id=self.message.message_id,
                text=text, parse_mode="HTML", reply_markup=markup,
            )
        except TelegramBadRequest as exc:
            if "not modified" in str(exc).lower():
                return self.message
            logger.debug("reveal edit gagal, kirim baru: %s", exc)
            try:
                return await self.bot.send_message(
                    self.chat_id, text, parse_mode="HTML", reply_markup=markup,
                )
            except Exception:  # noqa: BLE001
                return None
        except Exception as exc:  # noqa: BLE001
            logger.debug("reveal gagal: %s", exc)
            return None

    async def error(self, text: str, markup: Optional[InlineKeyboardMarkup] = None) -> None:
        await self.reveal(text, markup)


async def react(bot: Bot, chat_id: int, message_id: int, emoji: str) -> None:
    """Emoji reaction — kosmetik, tidak boleh mematikan alur."""
    try:
        from aiogram.types import ReactionTypeEmoji
        await bot.set_message_reaction(
            chat_id=chat_id, message_id=message_id,
            reaction=[ReactionTypeEmoji(emoji=emoji)],
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("reaction gagal (non-fatal): %s", exc)

