# -*- coding: utf-8 -*-
"""Handler notifikasi: atur daily, gempa, nowcast, ekstrem, AQI.

Skema callback (final, konsisten dengan keyboards.notifications):
  n:d | n:q | n:nc | n:ex | n:aq            → toggle on/off
  n:<code>:menu                             → buka pengaturan jenis itu
  n:d:h:<0..23>                             → jam ramalan harian
  n:q:mag:<3.0..7.0> | n:q:rad:<km>         → ambang gempa
  n:nc:pct:<40|60|80>                       → ambang hujan nowcast
  n:aq:thr:<100|150|200>                    → ambang AQI
  n:city:<code>:<idx|man>                   → pilih kota notifikasi

Catatan penting: kode di callback (d/q/nc/ex/aq) SENGAJA pendek supaya
callback_data tetap jauh di bawah batas 64 byte Telegram.
"""
from __future__ import annotations

import logging
from typing import Optional

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

import config
import keyboards as kb
from core.context import AppContext
from core.location_utils import loc_from_user
from core.models import Location
from core.safe import esc
from handlers.common import answer_or_edit, safe_answer
from states import NotifStates
from texts import t

logger = logging.getLogger("weatherbot.handlers.notifications")
router = Router(name="notifications")

# kode callback → (field storage, nama jenis internal)
CODES: dict[str, tuple[str, str]] = {
    "d": ("daily_notify", "daily"),
    "q": ("quake_alert", "quake"),
    "nc": ("nowcast_alert", "nowcast"),
    "ex": ("extreme_alert", "extreme"),
    "aq": ("aqi_alert", "aqi"),
}
KIND_BY_FIELD = {field: kind for field, kind in CODES.values()}

MAG_VALUES = (3.0, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0)
RADIUS_VALUES = (50, 100, 200, 300, 500, 1000)
PCT_VALUES = (40, 60, 80)
AQI_VALUES = (100, 150, 200)

ROWS = (
    ("☀️", "notif_daily", "daily_notify"),
    ("🌍", "notif_quake", "quake_alert"),
    ("🌧️", "notif_nowcast", "nowcast_alert"),
    ("🚨", "notif_extreme", "extreme_alert"),
    ("🌫️", "notif_aqi", "aqi_alert"),
)


def _lang(user: dict) -> str:
    return user.get("lang") or config.DEFAULT_LANG


# ------------------------------------------------------------------ rendering --
def notif_text(user: dict) -> str:
    lang = _lang(user)
    lines = [t(lang, "notif_title"), "", t(lang, "notif_desc"), ""]
    for icon, name_key, field in ROWS:
        cfg = user.get(field) or {}
        active = bool(cfg.get("enabled"))
        status = t(lang, "on") if active else t(lang, "off")
        detail = ""
        if active:
            if field == "daily_notify":
                detail = f" · {int(cfg.get('hour') or 6):02d}:{int(cfg.get('minute') or 0):02d}"
                if cfg.get("city"):
                    detail += f" · {esc(cfg['city'])}"
            elif field == "quake_alert":
                detail = (f" · M≥{float(cfg.get('min_magnitude') or config.DEFAULT_QUAKE_MIN_MAG):g}"
                          f" · {int(cfg.get('radius_km') or config.DEFAULT_QUAKE_RADIUS_KM)} km")
            else:
                if cfg.get("city"):
                    detail = f" · {esc(cfg['city'])}"
                if field == "aqi_alert":
                    detail += f" · AQI≥{int(cfg.get('threshold') or config.DEFAULT_AQI_ALERT)}"
                elif field == "nowcast_alert":
                    detail += f" · {int(cfg.get('threshold_pct') or 60)}%"
        lines.append(f"{icon} <b>{t(lang, name_key)}</b>: {status}{detail}")
    return "\n".join(lines)


def notif_markup(user: dict):
    return kb.notifications(_lang(user), user)


async def _render(callback: CallbackQuery, ctx: AppContext) -> None:
    user = ctx.storage.get_user(callback.from_user.id)
    await answer_or_edit(callback, notif_text(user), notif_markup(user))


async def open_notifications(target, ctx: AppContext, user_id: int) -> None:
    user = ctx.storage.get_user(user_id)
    text = notif_text(user)
    markup = notif_markup(user)
    if isinstance(target, CallbackQuery):
        await answer_or_edit(target, text, markup)
    else:
        await target.answer(text, reply_markup=markup)


@router.message(Command("notif", "notifikasi", "alerts"))
async def cmd_notif(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()
    await open_notifications(message, ctx, message.from_user.id)


@router.callback_query(F.data == "m:notif")
async def cb_notif(callback: CallbackQuery, state: FSMContext, ctx: AppContext):
    await state.clear()
    await safe_answer(callback)
    await open_notifications(callback, ctx, callback.from_user.id)


# -------------------------------------------------------------------- helpers --
def _apply_city_from_last(cfg: dict, last: Optional[Location]) -> bool:
    if last is None:
        return False
    cfg.update({
        "city": last.name, "lat": last.lat, "lon": last.lon,
        "timezone": last.timezone, "adm4": last.adm4,
    })
    return True


async def _ask_city(
    callback: CallbackQuery, ctx: AppContext, user: dict, lang: str, code: str,
    state: FSMContext,
) -> None:
    """Belum ada kota sama sekali → minta pilih favorit atau ketik nama."""
    favs = user.get("favorites") or []
    if favs:
        await safe_answer(callback)
        await answer_or_edit(callback, t(lang, "notif_pick_city"),
                             kb.pick_city(lang, favs, code))
        return
    await safe_answer(callback)
    await state.set_state(NotifStates.waiting_city)
    await state.update_data(notif_kind=code)
    await answer_or_edit(callback, t(lang, "ask_city") + "\n" + t(lang, "notif_need_fav"),
                         kb.home_row(lang, "m:notif").as_markup())


# --------------------------------------------------------------------- toggle --
@router.callback_query(F.data.startswith("n:"))
async def cb_notif_router(callback: CallbackQuery, state: FSMContext, ctx: AppContext):
    parts = (callback.data or "").split(":")
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)

    if len(parts) < 2:
        await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
        return

    # --- pemilihan kota: n:city:<code>:<idx|man>
    if parts[1] == "city":
        await _handle_city_choice(callback, ctx, user_id, lang, parts, state)
        return

    code = parts[1]
    if code not in CODES:
        await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
        return
    field, kind = CODES[code]
    cfg = dict(user.get(field) or {})

    # --- sub-aksi: menu / nilai
    if len(parts) >= 3:
        sub = parts[2]
        arg = parts[3] if len(parts) > 3 else ""
        if sub == "menu":
            await _open_config(callback, ctx, user_id, lang, code, field, cfg, state)
            return
        if sub in ("h", "mag", "rad", "pct", "thr"):
            await _set_value(callback, ctx, user_id, lang, code, field, cfg, sub, arg)
            return
        await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
        return

    # --- toggle on/off
    await _toggle(callback, ctx, user_id, lang, code, field, cfg, user, state)


async def _toggle(
    callback: CallbackQuery, ctx: AppContext, user_id: int, lang: str,
    code: str, field: str, cfg: dict, user: dict, state: FSMContext,
) -> None:
    enabled = bool(cfg.get("enabled"))

    # Matikan
    if enabled:
        cfg["enabled"] = False
        ctx.storage.update_user(user_id, **{field: cfg})
        off_key = {
            "daily_notify": "notif_daily_off",
            "quake_alert": "notif_quake_off",
            "nowcast_alert": "notif_nowcast_off",
            "extreme_alert": "notif_extreme_off",
            "aqi_alert": "notif_aqi_off",
        }[field]
        await safe_answer(callback, t(lang, off_key))
        await _render(callback, ctx)
        return

    # Nyalakan — gempa tidak butuh kota
    if field == "quake_alert":
        cfg.setdefault("min_magnitude", config.DEFAULT_QUAKE_MIN_MAG)
        cfg.setdefault("radius_km", config.DEFAULT_QUAKE_RADIUS_KM)
        cfg["enabled"] = True
        cfg["last_alerted_id"] = None
        ctx.storage.update_user(user_id, quake_alert=cfg)
        await safe_answer(callback, t(
            lang, "notif_quake_on",
            mag=f"{float(cfg['min_magnitude']):g}", km=int(cfg["radius_km"]),
        ))
        await _render(callback, ctx)
        return

    # Jenis lain butuh kota
    if not cfg.get("city"):
        if not _apply_city_from_last(cfg, loc_from_user(user)):
            await _ask_city(callback, ctx, user, lang, code, state)
            return

    cfg["enabled"] = True
    if field == "daily_notify":
        cfg["hour"] = int(cfg.get("hour") or 6)
        cfg["minute"] = int(cfg.get("minute") or 0)
        cfg["last_sent_date"] = None
        ctx.storage.update_user(user_id, daily_notify=cfg)
        await safe_answer(callback)
        await answer_or_edit(
            callback,
            t(lang, "notif_pick_time", tz=cfg.get("timezone") or config.DEFAULT_TIMEZONE),
            kb.pick_hour(lang),
        )
        return

    if field == "nowcast_alert":
        cfg["threshold_pct"] = int(cfg.get("threshold_pct") or 60)
        cfg["last_key"] = None
        cfg["last_sent_at"] = None
        ctx.storage.update_user(user_id, nowcast_alert=cfg)
        await safe_answer(callback, t(
            lang, "notif_nowcast_on", city=esc(cfg["city"]), pct=cfg["threshold_pct"],
        ))
    elif field == "aqi_alert":
        cfg["threshold"] = int(cfg.get("threshold") or config.DEFAULT_AQI_ALERT)
        cfg["last_sent_at"] = None
        ctx.storage.update_user(user_id, aqi_alert=cfg)
        await safe_answer(callback, t(
            lang, "notif_aqi_on", city=esc(cfg["city"]), aqi=cfg["threshold"],
        ))
    else:  # extreme
        cfg["last_sent_at"] = None
        ctx.storage.update_user(user_id, extreme_alert=cfg)
        await safe_answer(callback, t(lang, "notif_extreme_on", city=esc(cfg["city"])))
    await _render(callback, ctx)


async def _open_config(
    callback: CallbackQuery, ctx: AppContext, user_id: int, lang: str,
    code: str, field: str, cfg: dict, state: FSMContext,
) -> None:
    """Buka menu pengaturan untuk satu jenis notifikasi."""
    await safe_answer(callback)
    if field == "daily_notify":
        await answer_or_edit(
            callback,
            t(lang, "notif_pick_time", tz=cfg.get("timezone") or config.DEFAULT_TIMEZONE),
            kb.pick_hour(lang),
        )
        return
    if field == "quake_alert":
        cur = float(cfg.get("min_magnitude") or config.DEFAULT_QUAKE_MIN_MAG)
        await answer_or_edit(callback, t(lang, "quake_set_mag"), kb.pick_magnitude(lang, cur))
        return
    if field == "nowcast_alert":
        cur = int(cfg.get("threshold_pct") or 60)
        choices = [(("🔘 " if cur == v else "⚪ ") + f"{v}%", f"n:nc:pct:{v}") for v in PCT_VALUES]
        await answer_or_edit(callback, t(lang, "notif_nowcast_desc"), kb.pick_pct(lang, choices))
        return
    if field == "aqi_alert":
        cur = int(cfg.get("threshold") or config.DEFAULT_AQI_ALERT)
        choices = [(("🔘 " if cur == v else "⚪ ") + f"AQI {v}", f"n:aq:thr:{v}") for v in AQI_VALUES]
        await answer_or_edit(callback, t(lang, "notif_aqi_desc"), kb.pick_pct(lang, choices))
        return
    # extreme: tidak ada parameter
    await answer_or_edit(callback, notif_text(ctx.storage.get_user(user_id)),
                         notif_markup(ctx.storage.get_user(user_id)))


async def _set_value(
    callback: CallbackQuery, ctx: AppContext, user_id: int, lang: str,
    code: str, field: str, cfg: dict, sub: str, arg: str,
) -> None:
    user = ctx.storage.get_user(user_id)

    if sub == "h":
        if not arg.isdigit() or not (0 <= int(arg) <= 23):
            await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
            return
        hour = int(arg)
        cfg = dict(user.get("daily_notify") or {})
        if not cfg.get("city") and not _apply_city_from_last(cfg, loc_from_user(user)):
            await safe_answer(callback, t(lang, "notif_need_city"), alert=True)
            return
        cfg.update({"hour": hour, "minute": 0, "enabled": True, "last_sent_date": None})
        ctx.storage.update_user(user_id, daily_notify=cfg)
        await safe_answer(callback, t(
            lang, "notif_daily_on", city=esc(cfg.get("city") or "?"),
            hour=hour, minute=0, tz=cfg.get("timezone") or config.DEFAULT_TIMEZONE,
        ))
        await _render(callback, ctx)
        return

    if sub == "mag":
        try:
            mag = float(arg)
        except (TypeError, ValueError):
            await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
            return
        if mag not in MAG_VALUES:
            await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
            return
        cfg = dict(user.get("quake_alert") or {})
        cfg.update({"min_magnitude": mag, "enabled": True, "last_alerted_id": None})
        ctx.storage.update_user(user_id, quake_alert=cfg)
        await safe_answer(callback, t(lang, "quake_mag_saved", mag=f"{mag:g}"))
        await _render(callback, ctx)
        return

    if sub == "rad":
        if not arg.isdigit() or int(arg) not in RADIUS_VALUES:
            await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
            return
        cfg = dict(user.get("quake_alert") or {})
        cfg.update({"radius_km": int(arg), "enabled": True})
        ctx.storage.update_user(user_id, quake_alert=cfg)
        await safe_answer(callback, t(lang, "quake_radius_saved", km=int(arg)))
        await _render(callback, ctx)
        return

    if sub == "pct":
        if not arg.isdigit() or int(arg) not in PCT_VALUES:
            await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
            return
        cfg = dict(user.get("nowcast_alert") or {})
        if not cfg.get("city") and not _apply_city_from_last(cfg, loc_from_user(user)):
            await safe_answer(callback, t(lang, "notif_need_city"), alert=True)
            return
        cfg.update({"threshold_pct": int(arg), "enabled": True,
                    "last_key": None, "last_sent_at": None})
        ctx.storage.update_user(user_id, nowcast_alert=cfg)
        await safe_answer(callback, t(
            lang, "notif_nowcast_on", city=esc(cfg.get("city") or "?"), pct=int(arg),
        ))
        await _render(callback, ctx)
        return

    if sub == "thr":
        if not arg.isdigit() or int(arg) not in AQI_VALUES:
            await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
            return
        cfg = dict(user.get("aqi_alert") or {})
        if not cfg.get("city") and not _apply_city_from_last(cfg, loc_from_user(user)):
            await safe_answer(callback, t(lang, "notif_need_city"), alert=True)
            return
        cfg.update({"threshold": int(arg), "enabled": True, "last_sent_at": None})
        ctx.storage.update_user(user_id, aqi_alert=cfg)
        await safe_answer(callback, t(
            lang, "notif_aqi_on", city=esc(cfg.get("city") or "?"), aqi=int(arg),
        ))
        await _render(callback, ctx)
        return

    await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)


async def _handle_city_choice(
    callback: CallbackQuery, ctx: AppContext, user_id: int, lang: str,
    parts: list[str], state: FSMContext,
) -> None:
    """n:city:<code>:<idx|man>"""
    if len(parts) < 4 or parts[2] not in CODES:
        await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
        return
    code = parts[2]
    field, _kind = CODES[code]
    arg = parts[3]

    if arg == "man":
        await safe_answer(callback)
        await state.set_state(NotifStates.waiting_city)
        await state.update_data(notif_kind=code)
        await answer_or_edit(callback, t(lang, "ask_city"),
                             kb.home_row(lang, "m:notif").as_markup())
        return

    if not arg.isdigit():
        await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
        return
    favs = ctx.storage.get_user(user_id).get("favorites") or []
    idx = int(arg)
    if idx < 0 or idx >= len(favs):
        await safe_answer(callback, t(lang, "err_bad_callback"), alert=True)
        return
    fav = favs[idx]
    cfg = dict(ctx.storage.get_user(user_id).get(field) or {})
    cfg.update({
        "city": fav.get("name"),
        "lat": fav.get("lat"), "lon": fav.get("lon"),
        "timezone": fav.get("tz") or config.DEFAULT_TIMEZONE,
        "adm4": fav.get("adm4"),
        "enabled": True,
    })
    ctx.storage.update_user(user_id, **{field: cfg})
    await safe_answer(callback, t(lang, "notif_saved"))
    await _render(callback, ctx)


# --------------------------------------------------- pilih kota untuk notif --
@router.message(NotifStates.waiting_city, F.text, ~F.text.startswith("/"))
async def fsm_notif_city(message: Message, state: FSMContext, ctx: AppContext):
    text = (message.text or "").strip()
    if text.startswith("/"):
        return
    data = await state.get_data()
    code = data.get("notif_kind")
    await state.clear()
    user_id = message.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    if code not in CODES:
        await message.answer(t(lang, "err_bad_callback"), reply_markup=kb.main_menu(lang))
        return
    try:
        loc, _ = await ctx.service.resolve(text, lang)
    except Exception as exc:  # noqa: BLE001
        logger.debug("notif city resolve gagal: %s", exc)
        await message.answer(t(lang, "city_not_found", city=esc(text)),
                             reply_markup=kb.main_menu(lang))
        return
    field, _kind = CODES[code]
    cfg = dict(user.get(field) or {})
    cfg.update({
        "city": loc.name, "lat": loc.lat, "lon": loc.lon,
        "timezone": loc.timezone, "adm4": loc.adm4, "enabled": True,
    })
    ctx.storage.update_user(user_id, **{field: cfg})
    fresh = ctx.storage.get_user(user_id)
    await message.answer(t(lang, "notif_saved") + "\n\n" + notif_text(fresh),
                         reply_markup=notif_markup(fresh))
