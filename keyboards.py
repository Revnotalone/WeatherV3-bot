# -*- coding: utf-8 -*-
"""Semua inline keyboard. Callback data dijaga < 64 byte (batas Telegram).

Skema prefix:
  m:home | m:wx | m:fav | m:notif | m:set | m:help | m:about | m:stats | m:admin
  a:stats | a:cache | a:bc | a:bc:yes | a:reload      (panel admin)
  w:refresh | w:chart | w:fc | w:cmp | w:map | w:export | w:now | w:alert
  w:fav | w:unfav | w:marine | w:flood
  w:last | w:geo                          (pencarian: kota terakhir / lokasi)
  fav:<idx> | favdel:<idx>
  n:d | n:q | n:nc | n:ex | n:aq            (toggle)
  n:d:time | n:q:mag | n:q:rad | n:nc:pct | n:aq:thr
  n:city:<kind>:<idx|man>
  s:l:<id|en> | s:u:<c|f> | s:w:<kmh|ms|knots> | s:r:<mm|inch>
  s:tz:<idx> | s:c | s:reset | s:reset:yes
  ex:<txt|json|csv>
  q:rad:<km> | q:mag:<mag>
  dnh:<hour>
"""
from __future__ import annotations

from typing import Any

from aiogram.types import (
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from core.timefmt import COMMON_TZ
from texts import t


def _b(builder: InlineKeyboardBuilder, text: str, data: str) -> None:
    builder.button(text=text, callback_data=data)


# ------------------------------------------------------------------ navigasi --
def main_menu(lang: str, is_admin: bool = False) -> InlineKeyboardMarkup:
    """Menu utama. Tombol admin hanya disisipkan untuk ADMIN_IDS."""
    b = InlineKeyboardBuilder()
    _b(b, t(lang, "btn_weather"), "m:wx")
    _b(b, t(lang, "btn_favorites"), "m:fav")
    _b(b, t(lang, "btn_notifications"), "m:notif")
    _b(b, t(lang, "btn_settings"), "m:set")
    _b(b, t(lang, "btn_help"), "m:help")
    _b(b, t(lang, "btn_about"), "m:about")
    if is_admin:
        _b(b, t(lang, "btn_admin_panel"), "m:admin")
        b.adjust(2, 2, 2, 1)
    else:
        b.adjust(2, 2, 2)
    return b.as_markup()


def home_row(lang: str, back: str | None = None) -> InlineKeyboardBuilder:
    b = InlineKeyboardBuilder()
    if back:
        _b(b, t(lang, "btn_back"), back)
    _b(b, t(lang, "btn_home"), "m:home")
    b.adjust(2 if back else 1)
    return b


# ---------------------------------------------------------------- kartu cuaca --
def weather_card(lang: str, is_fav: bool, has_bmkg: bool = True) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, t(lang, "btn_refresh"), "w:refresh")
    _b(b, t(lang, "btn_chart"), "w:chart")
    _b(b, t(lang, "btn_forecast"), "w:fc")
    _b(b, t(lang, "btn_nowcast"), "w:now")
    _b(b, t(lang, "btn_compare"), "w:cmp")
    _b(b, t(lang, "btn_map"), "w:map")
    _b(b, t(lang, "btn_alert"), "w:alert")
    _b(b, t(lang, "btn_aqi"), "w:aqi")
    _b(b, t(lang, "btn_marine"), "w:marine")
    _b(b, t(lang, "btn_flood"), "w:flood")
    _b(b, t(lang, "btn_export"), "w:export")
    fav = t(lang, "btn_delfav") if is_fav else t(lang, "btn_addfav")
    _b(b, fav, "w:unfav" if is_fav else "w:fav")
    _b(b, t(lang, "btn_search_city"), "m:wx")
    _b(b, t(lang, "btn_home"), "m:home")
    b.adjust(2, 2, 2, 2, 2, 2, 2)
    return b.as_markup()


def search_menu(
    lang: str,
    favorites: list[dict[str, Any]] | None = None,
    last_city: str | None = None,
) -> InlineKeyboardMarkup:
    """Pintasan pencarian: kota terakhir + favorit + kirim lokasi.

    Dipakai tombol "Cek Cuaca". Sengaja TIDAK langsung menampilkan ulang kota
    terakhir: user yang menekan tombol ini hampir selalu ingin mencari kota
    LAIN, dan menampilkan hasil lama membuat bingung ("kok hasilnya sama?").
    """
    b = InlineKeyboardBuilder()
    if last_city:
        _b(b, t(lang, "btn_last_city", city=last_city[:28]), "w:last")
    for idx, f in enumerate((favorites or [])[:4]):
        name = (f.get("name") or "?").strip()
        _b(b, f"🌤️ {name}"[:40], f"fav:{idx}")
    _b(b, t(lang, "btn_send_location"), "w:geo")
    _b(b, t(lang, "btn_home"), "m:home")
    rows = [1] * (1 if last_city else 0)
    rows += [1] * min(len(favorites or []), 4)
    rows += [1, 1]
    b.adjust(*rows)
    return b.as_markup()


def card_row(lang: str, back: str = "m:wx") -> InlineKeyboardBuilder:
    return home_row(lang, back)


def alert_keyboard(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, t(lang, "btn_refresh"), "w:alert")
    _b(b, t(lang, "btn_back"), "w:refresh")
    b.adjust(2)
    return b.as_markup()


def forecast_keyboard(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, t(lang, "btn_chart"), "w:chart")
    _b(b, t(lang, "btn_chart_daily"), "w:chart:d")
    _b(b, t(lang, "btn_chart_model"), "w:chart:m")
    _b(b, t(lang, "btn_compare"), "w:cmp")
    _b(b, t(lang, "btn_back"), "w:refresh")
    b.adjust(2, 2, 1)
    return b.as_markup()


# -------------------------------------------------------------------- favorit --
def favorites(lang: str, favs: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for idx, f in enumerate(favs[:20]):
        name = f.get("name") or "?"
        _b(b, f"🌤️ {name}", f"fav:{idx}")
        _b(b, "🗑️", f"favdel:{idx}")
    _b(b, t(lang, "btn_weather"), "m:wx")
    _b(b, t(lang, "btn_home"), "m:home")
    b.adjust(*([2] * min(len(favs), 20)), 2)
    return b.as_markup()


# ---------------------------------------------------------------- notifikasi --
def notifications(lang: str, user: dict[str, Any]) -> InlineKeyboardMarkup:
    """Toggle 5 jenis notifikasi + tombol gear untuk jenis yang aktif.

    callback: n:<code> (toggle) dan n:<code>:menu (pengaturan).
    """
    b = InlineKeyboardBuilder()
    items = [
        ("notif_daily", "daily_notify", "n:d"),
        ("notif_quake", "quake_alert", "n:q"),
        ("notif_nowcast", "nowcast_alert", "n:nc"),
        ("notif_extreme", "extreme_alert", "n:ex"),
        ("notif_aqi", "aqi_alert", "n:aq"),
    ]
    for label_key, field, cb in items:
        enabled = bool((user.get(field) or {}).get("enabled"))
        prefix = "✅" if enabled else "⭕"
        _b(b, f"{prefix} {t(lang, label_key)}", cb)
        _b(b, "⚙️", f"{cb}:menu")
    _b(b, t(lang, "btn_quake"), "q:menu")
    _b(b, t(lang, "btn_back"), "m:home")
    b.adjust(2, 2, 2, 2, 2, 1, 1)
    return b.as_markup()


def pick_pct(lang: str, choices: list[tuple[str, str]], back: str = "m:notif") -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for label, cb in choices:
        _b(b, label, cb)
    _b(b, t(lang, "btn_back"), back)
    b.adjust(len(choices), 1)
    return b.as_markup()


def pick_city(lang: str, favs: list[dict[str, Any]], code: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for idx, f in enumerate(favs[:10]):
        _b(b, f"🌤️ {f.get('name') or '?'}", f"n:city:{code}:{idx}")
    _b(b, t(lang, "notif_pick_type_city"), f"n:city:{code}:man")
    _b(b, t(lang, "btn_back"), "m:notif")
    b.adjust(*([2] * min(len(favs), 10)), 1, 1)
    return b.as_markup()


def pick_hour(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for h in range(0, 24, 2):
        _b(b, f"{h:02d}:00", f"n:d:h:{h}")
    _b(b, t(lang, "btn_back"), "m:notif")
    b.adjust(4, 4, 4, 1)
    return b.as_markup()


def pick_magnitude(lang: str, current: float) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for mag in (3.0, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0):
        prefix = "🔘" if abs(mag - current) < 0.01 else "⚪"
        _b(b, f"{prefix} M{mag}", f"n:q:mag:{mag}")
    _b(b, t(lang, "btn_back"), "m:notif")
    b.adjust(4, 4, 1)
    return b.as_markup()


def pick_radius(lang: str, current: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for km in (50, 100, 200, 300, 500, 1000):
        prefix = "🔘" if km == current else "⚪"
        _b(b, f"{prefix} {km} km", f"n:q:rad:{km}")
    _b(b, t(lang, "btn_back"), "m:notif")
    b.adjust(3, 3, 1)
    return b.as_markup()


def pick_threshold(lang: str, kind: str, values: list[tuple[str, str]], back: str = "m:notif") -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for label, cb in values:
        _b(b, label, cb)
    _b(b, t(lang, "btn_back"), back)
    b.adjust(*([3] * ((len(values) + 2) // 3)), 1)
    return b.as_markup()


# -------------------------------------------------------------------- setelan --
def settings(lang: str, user: dict[str, Any]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    lang_val = "Bahasa Indonesia" if user.get("lang") == "id" else "English"
    unit_val = "°C" if user.get("unit") == "c" else "°F"
    wind_val = {"kmh": "km/h", "ms": "m/s", "knots": "knots"}.get(user.get("wind_unit"), "km/h")
    rain_val = "mm" if user.get("rain_unit") == "mm" else "inch"
    tz_val = user.get("timezone") or config.DEFAULT_TIMEZONE
    compact = "✅" if user.get("compact") else "⭕"
    _b(b, f"{t(lang, 'settings_lang', value=lang_val)}", "s:l")
    _b(b, f"{t(lang, 'settings_unit', value=unit_val)}", "s:u")
    _b(b, f"{t(lang, 'settings_wind', value=wind_val)}", "s:w")
    _b(b, f"{t(lang, 'settings_rain', value=rain_val)}", "s:r")
    _b(b, f"{t(lang, 'settings_timezone', value=tz_val)}", "s:tz")
    _b(b, f"{t(lang, 'settings_compact', value=compact)}", "s:c")
    _b(b, t(lang, "settings_reset"), "s:reset")
    _b(b, t(lang, "btn_home"), "m:home")
    b.adjust(1, 1, 1, 1, 1, 1, 1, 1)
    return b.as_markup()


def pick_lang(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, "🇮🇩 Bahasa Indonesia", "s:l:id")
    _b(b, "🇬🇧 English", "s:l:en")
    _b(b, t(lang, "btn_back"), "m:set")
    b.adjust(2, 1)
    return b.as_markup()


def pick_unit(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, "°C Celsius", "s:u:c")
    _b(b, "°F Fahrenheit", "s:u:f")
    _b(b, t(lang, "btn_back"), "m:set")
    b.adjust(2, 1)
    return b.as_markup()


def pick_wind(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, "km/h", "s:w:kmh")
    _b(b, "m/s", "s:w:ms")
    _b(b, "knots", "s:w:knots")
    _b(b, t(lang, "btn_back"), "m:set")
    b.adjust(3, 1)
    return b.as_markup()


def pick_rain(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, "mm", "s:r:mm")
    _b(b, "inch", "s:r:inch")
    _b(b, t(lang, "btn_back"), "m:set")
    b.adjust(2, 1)
    return b.as_markup()


def pick_timezone(lang: str, current: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for idx, tz in enumerate(COMMON_TZ):
        mark = "🔘 " if tz == current else ""
        _b(b, f"{mark}{tz}", f"s:tz:{idx}")
    _b(b, t(lang, "btn_back"), "m:set")
    b.adjust(*([2] * ((len(COMMON_TZ) + 1) // 2)), 1)
    return b.as_markup()


def reset_confirm(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, "✅ " + t(lang, "yes"), "s:reset:yes")
    _b(b, "❌ " + t(lang, "no"), "m:set")
    b.adjust(2)
    return b.as_markup()


# -------------------------------------------------------------------- ekspor --
def export_menu(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, t(lang, "export_txt"), "ex:txt")
    _b(b, t(lang, "export_json"), "ex:json")
    _b(b, t(lang, "export_csv"), "ex:csv")
    _b(b, t(lang, "btn_back"), "w:refresh")
    b.adjust(1, 1, 1, 1)
    return b.as_markup()


def share_row(lang: str, city: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text=t(lang, "btn_share"), switch_inline_query=city[:60])
    b.adjust(1)
    return b.as_markup()


# ---------------------------------------------------------------------- misc --
def help_menu(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, t(lang, "btn_about"), "m:about")
    _b(b, t(lang, "btn_home"), "m:home")
    b.adjust(2)
    return b.as_markup()


def about_menu(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, t(lang, "btn_help"), "m:help")
    _b(b, t(lang, "btn_home"), "m:home")
    b.adjust(2)
    return b.as_markup()


# --------------------------------------------------------------------- admin --
def admin_menu(lang: str) -> InlineKeyboardMarkup:
    """Panel admin inline (hanya muncul untuk ADMIN_IDS)."""
    b = InlineKeyboardBuilder()
    _b(b, t(lang, "btn_admin_stats"), "a:stats")
    _b(b, t(lang, "btn_admin_cache"), "a:cache")
    _b(b, t(lang, "btn_admin_broadcast"), "a:bc")
    _b(b, t(lang, "btn_admin_reload"), "a:reload")
    _b(b, t(lang, "btn_home"), "m:home")
    b.adjust(1, 1, 1, 1, 1)
    return b.as_markup()


def admin_back(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, t(lang, "btn_admin_panel"), "m:admin")
    _b(b, t(lang, "btn_home"), "m:home")
    b.adjust(2)
    return b.as_markup()


def admin_broadcast_confirm(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _b(b, t(lang, "btn_admin_send"), "a:bc:yes")
    _b(b, t(lang, "btn_admin_cancel"), "a:bc:cancel")
    b.adjust(2)
    return b.as_markup()


def city_choices(lang: str, choices: list[Any]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for idx, loc in enumerate(choices[:6]):
        label = loc.label() if hasattr(loc, "label") else str(loc)
        _b(b, f"📍 {label}"[:60], f"pick:{idx}")
    _b(b, t(lang, "btn_back"), "m:wx")
    b.adjust(*([1] * min(len(choices), 6)), 1)
    return b.as_markup()


def location_reply(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(
            text=t(lang, "location_btn"), request_location=True,
        )]],
        resize_keyboard=True,
        one_time_keyboard=True,
        input_field_placeholder=t(lang, "ask_city"),
    )


def remove_reply() -> ReplyKeyboardRemove:
    return ReplyKeyboardRemove()
