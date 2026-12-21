# -*- coding: utf-8 -*-
"""Konfigurasi & fixture pytest bersama."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def tmp_cache(tmp_path):
    from core.cache import DiskCache
    return DiskCache(tmp_path / "cache", max_stale_age=3 * 86400)


# --- fixture runtime: dipakai bersama oleh semua modul tes end-to-end --------
# Sengaja ditaruh di sini (bukan di salah satu file tes) supaya file tes baru
# cukup meminta `dp, bot, ctx, session` tanpa import silang yang membuat
# pyflakes mengeluh "imported but unused".
@pytest.fixture
def session():
    from tests.test_runtime_handlers import FakeSession
    return FakeSession()


@pytest.fixture
def bot(session):
    from aiogram import Bot
    from aiogram.client.default import DefaultBotProperties
    from aiogram.enums import ParseMode

    from tests.test_runtime_handlers import BOT_TOKEN
    return Bot(
        token=BOT_TOKEN,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


@pytest.fixture
def ctx(tmp_path):
    import httpx

    from core.cache import DiskCache
    from core.context import AppContext
    from core.http import HttpClient
    from core.storage import JSONStorage
    from tests.test_runtime_handlers import FakeService

    cache = DiskCache(tmp_path / "cache", max_stale_age=3600)

    # Transport yang selalu gagal cepat: kalau ada kode tak terduga memanggil
    # jaringan, tes harus gagal cepat, bukan menggantung.
    def _no_network(request):  # pragma: no cover - hanya jaring pengaman
        raise AssertionError(f"tes runtime tidak boleh akses jaringan: {request.url}")

    http = HttpClient(cache, transport=httpx.MockTransport(_no_network))
    storage = JSONStorage(tmp_path / "users.json")
    service = FakeService()
    app = AppContext(cache=cache, http=http, storage=storage, service=service)
    app.bot_username = "weatherbot"
    return app


@pytest.fixture
def dp(bot, ctx):
    from bot import build_dispatcher

    dispatcher = build_dispatcher(bot, ctx)
    # Jangan sampai tes lambat karena throttle menghitung semua skenario
    # sebagai satu user dalam jendela 10 detik.
    dispatcher.message.middleware._middlewares.clear()
    dispatcher.callback_query.middleware._middlewares.clear()
    return dispatcher
