# -*- coding: utf-8 -*-
"""Entry point WeatherBot v2.

Jalankan:  python3 bot.py

Tidak ada .env, tidak ada environment variable — semua konfigurasi ada di
config.py sesuai permintaan.
"""
from __future__ import annotations

import asyncio
import logging
import signal
import sys
import time
from logging.handlers import RotatingFileHandler

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramNetworkError, TelegramUnauthorizedError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, BotCommandScopeDefault

import config
from core.cache import DiskCache
from core.context import AppContext
from core.http import HttpClient
from core.middleware import ContextMiddleware, ThrottleMiddleware, UserMiddleware
from core.storage import JSONStorage
from handlers import build_router
from services.scheduler import NotificationScheduler
from services.weather import WeatherService

logger = logging.getLogger("weatherbot")


# --------------------------------------------------------------------- logging --
def setup_logging(level: int = logging.INFO) -> None:
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    root.addHandler(console)

    file_handler = RotatingFileHandler(
        config.LOG_DIR / "bot.log", maxBytes=5 * 1024 * 1024,
        backupCount=5, encoding="utf-8",
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    # httpx terlalu cerewet di level INFO
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)


# --------------------------------------------------------------------- commands --
COMMANDS_ID = [
    ("start", "Menu utama"),
    ("cuaca", "Cek cuaca (contoh: /cuaca Bandung)"),
    ("prakiraan", "Prakiraan 7 hari"),
    ("hujan", "Prakiraan 6 jam ke depan"),
    ("banding", "Bandingkan antar-model"),
    ("radar", "Peta radar hujan"),
    ("aqi", "Kualitas udara"),
    ("laut", "Kondisi gelombang laut"),
    ("banjir", "Debit sungai / risiko banjir"),
    ("gempa", "Info gempa terkini"),
    ("favorit", "Kota favorit"),
    ("notif", "Atur notifikasi"),
    ("setelan", "Pengaturan"),
    ("bantuan", "Bantuan"),
]

COMMANDS_EN = [
    ("start", "Main menu"),
    ("cuaca", "Check weather (e.g. /cuaca Bandung)"),
    ("prakiraan", "7-day forecast"),
    ("hujan", "Next 6 hours"),
    ("banding", "Compare forecast models"),
    ("radar", "Rain radar map"),
    ("aqi", "Air quality"),
    ("laut", "Marine conditions"),
    ("banjir", "River discharge / flood risk"),
    ("gempa", "Latest earthquakes"),
    ("favorit", "Favorite cities"),
    ("notif", "Manage alerts"),
    ("setelan", "Settings"),
    ("bantuan", "Help"),
]


async def set_commands(bot: Bot) -> None:
    try:
        await bot.set_my_commands(
            [BotCommand(command=c, description=d) for c, d in COMMANDS_ID],
            scope=BotCommandScopeDefault(),
        )
        await bot.set_my_commands(
            [BotCommand(command=c, description=d) for c, d in COMMANDS_EN],
            scope=BotCommandScopeDefault(),
            language_code="en",
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("gagal set command list: %s", exc)


# --------------------------------------------------------------------- wiring --
def build_dispatcher(bot: Bot, ctx: AppContext) -> Dispatcher:
    """Dispatcher lengkap dengan middleware + router yang SAMA persis dengan
    produksi. Dipisah supaya tes runtime bisa memakainya tanpa menyalin wiring
    (menyalin wiring di tes adalah cara bug produksi lolos dari tes).
    """
    dp = Dispatcher(storage=MemoryStorage())

    # Middleware: context → user → throttle.
    # ContextMiddleware WAJIB outer (bukan `update.middleware`): ErrorsMiddleware
    # milik Dispatcher memanggil error handler lewat rantai outer, dan hanya
    # data outer yang ikut dibawa ke ErrorEvent. Dengan inner, `ctx` tidak
    # pernah sampai ke on_error() (dulu: TypeError "missing ... 'ctx'").
    dp.update.outer_middleware(ContextMiddleware(ctx))
    dp.update.middleware(UserMiddleware(ctx))
    dp.message.middleware(ThrottleMiddleware(limit=15, window=10.0))
    dp.callback_query.middleware(ThrottleMiddleware(limit=25, window=10.0))

    dp.include_router(build_router())
    return dp


# ------------------------------------------------------------------------ main --
async def run() -> None:
    config.validate()
    setup_logging()

    logger.info("=" * 62)
    logger.info("WeatherBot v%s — %d model konsensus", config.APP_VERSION,
                len(config.CONSENSUS_MODELS) + 1)
    logger.info("=" * 62)

    cache = DiskCache(config.CACHE_DIR, max_stale_age=config.MAX_STALE_AGE)
    http = HttpClient(cache)
    storage = JSONStorage(config.USERS_FILE)
    storage.start_flusher()
    service = WeatherService(http)

    ctx = AppContext(cache=cache, http=http, storage=storage, service=service)

    bot = Bot(
        token=config.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = build_dispatcher(bot, ctx)

    scheduler = NotificationScheduler(bot, ctx)

    # Semua resource (klien HTTP, storage, sesi aiohttp milik aiogram) harus
    # ditutup walau startup gagal di tengah jalan. Dulu `get_me()` yang gagal
    # (token salah/kedaluwarsa) membuat bot crash tanpa cleanup: muncul
    # "Unclosed client session" + "Event loop is closed" yang menutupi pesan
    # aslinya. Sekarang cleanup dipusatkan di satu fungsi dan selalu dijalankan.
    polling: asyncio.Task | None = None
    stopper: asyncio.Task | None = None
    started = time.time()
    try:
        # Info bot (untuk inline help) + command list
        try:
            me = await bot.get_me()
        except Exception as exc:  # noqa: BLE001
            logger.error("Tidak bisa get_me — token salah atau kedaluwarsa? %s", exc)
            raise
        ctx.bot_username = me.username or ""
        logger.info("Bot: @%s (%s)", me.username, me.full_name)

        await set_commands(bot)
        scheduler.start()

        stop_event = asyncio.Event()

        def _request_stop(*_args) -> None:
            logger.info("Sinyal berhenti diterima, menutup...")
            stop_event.set()

        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, _request_stop)
            except (NotImplementedError, RuntimeError):
                signal.signal(sig, _request_stop)

        polling = asyncio.create_task(
            dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types(),
                             drop_pending_updates=True)
        )
        stopper = asyncio.create_task(stop_event.wait())

        await asyncio.wait(
            {polling, stopper}, return_when=asyncio.FIRST_COMPLETED
        )
    finally:
        logger.info("Uptime: %.1f menit", (time.time() - started) / 60)
        scheduler.shutdown()
        if polling is not None:
            try:
                await dp.stop_polling()
            except Exception:  # noqa: BLE001
                pass
            if not polling.done():
                polling.cancel()
                try:
                    await polling
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
        if stopper is not None and not stopper.done():
            stopper.cancel()
        await ctx.aclose()
        try:
            await bot.session.close()
        except Exception:  # noqa: BLE001
            pass
        logger.info("Bot berhenti dengan bersih.")


def main() -> None:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    except TelegramUnauthorizedError:
        # Token ditolak Telegram: tampilkan instruksi, bukan traceback aiohttp.
        print("\n" + "=" * 62, file=sys.stderr)
        print("Token bot ditolak Telegram (Unauthorized).", file=sys.stderr)
        print("Periksa BOT_TOKEN di config.py — token mungkin salah ketik,", file=sys.stderr)
        print("sudah dicabut lewat /revoke, atau milik bot lain.", file=sys.stderr)
        print("=" * 62 + "\n", file=sys.stderr)
        sys.exit(1)
    except TelegramNetworkError as exc:
        print("\n" + "=" * 62, file=sys.stderr)
        print(f"Tidak bisa menghubungi Telegram: {exc}", file=sys.stderr)
        print("Periksa koneksi internet server, lalu jalankan ulang.", file=sys.stderr)
        print("=" * 62 + "\n", file=sys.stderr)
        sys.exit(1)
    except RuntimeError as exc:
        # Pesan validate() sudah ramah; tampilkan tanpa traceback panjang
        if "BOT_TOKEN" in str(exc):
            print("\n" + "=" * 62, file=sys.stderr)
            print(str(exc), file=sys.stderr)
            print("=" * 62 + "\n", file=sys.stderr)
            sys.exit(1)
        raise
    except Exception as exc:  # noqa: BLE001
        logging.getLogger("weatherbot").exception("Fatal: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
