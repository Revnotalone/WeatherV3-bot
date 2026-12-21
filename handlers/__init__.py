# -*- coding: utf-8 -*-
"""Registrasi semua router. Urutan penting: spesifik dulu, fallback terakhir."""
from __future__ import annotations

from aiogram import Router

from handlers import (
    admin, aqi, errors, favorites, inline, notifications, quakes, settings, start,
    weather,
)


# Semua router adalah singleton level-modul: dekorator @router.message / dll.
# mengikat handler saat import, jadi tidak bisa dibuat ulang per pemanggilan.
# aiogram menolak include_router untuk router yang masih punya parent, jadi
# sebelum dipasang ulang kita lepas dulu parent-nya. Ini membuat build_router()
# idempoten (aman dipanggil di tes atau saat reload), tanpa mengubah produksi.
_MODULE_ROUTERS = (
    start.router,
    admin.router,
    quakes.router,
    aqi.router,
    notifications.router,
    settings.router,
    favorites.router,
    weather.router,
    inline.router,
    errors.router,
)


def build_router() -> Router:
    root = Router(name="root")
    for router in _MODULE_ROUTERS:
        if router.parent_router is not None:
            # setter publik menolak None; ini satu-satunya cara melepas parent
            router._parent_router = None  # noqa: SLF001
    # 1. Perintah & menu umum
    root.include_router(start.router)
    # 2. Panel admin (sebelum fallback teks bebas, agar isi broadcast tertangkap)
    root.include_router(admin.router)
    # 3. Fitur data
    root.include_router(quakes.router)
    root.include_router(aqi.router)
    root.include_router(notifications.router)
    root.include_router(settings.router)
    root.include_router(favorites.router)
    root.include_router(weather.router)
    # 4. Inline mode
    root.include_router(inline.router)
    # 5. Fallback & error handler PALING AKHIR
    root.include_router(errors.router)
    return root
