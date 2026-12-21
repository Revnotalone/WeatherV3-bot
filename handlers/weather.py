# -*- coding: utf-8 -*-
"""Handler cuaca: cek kota, lokasi, kartu, grafik, prakiraan, radar, ekspor."""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Message

import config
import keyboards as kb
from core.context import AppContext
from core.geo import valid_coords
from core.models import Location, WeatherReport
from core.safe import esc
from core.timefmt import fmt_datetime
from providers.geocoding import InvalidQuery
from services.animations import LoadingAnimator, react
from services.exporter import export_csv, export_json, export_txt
from core.location_utils import loc_from_user
from handlers.common import (
    answer_or_edit, cb_chat_id, cb_edit_document, cb_edit_photo,
)
from services.render import (
    render_alert_banner, render_compare, render_flood, render_forecast,
    render_nowcast, render_marine, render_weather_card,
)
from states import WeatherStates
from texts import t

logger = logging.getLogger("weatherbot.handlers.weather")
router = Router(name="weather")


# ------------------------------------------------------------------ helpers --
def _lang(user: dict) -> str:
    return user.get("lang") or config.DEFAULT_LANG


def _unit(user: dict) -> str:
    return user.get("unit") or config.DEFAULT_UNIT


def _wind(user: dict) -> str:
    return user.get("wind_unit") or "kmh"


def _is_fav(user: dict, loc: Location) -> bool:
    return any((f.get("name") or "").lower() == loc.name.lower()
               for f in (user.get("favorites") or []))


def _resolve_error_key(reason: str) -> str:
    return {
        "empty": "city_empty",
        "too_long": "city_too_long",
        "invalid_chars": "city_invalid_chars",
    }.get(reason, "coords_invalid")


async def show_query(
    ctx: AppContext,
    *,
    user_id: int,
    chat_id: int,
    query: str,
    bot,
    edit_message: Optional[Message] = None,
    reply_to: Optional[int] = None,
    state: Optional[FSMContext] = None,
) -> Optional[WeatherReport]:
    """Resolusi query → bangun laporan → tampilkan kartu dengan animasi.

    Kalau `edit_message` diberikan (dari callback), animasi mengedit pesan
    yang ada; kalau tidak (dari pesan teks), kirim pesan baru.
    """
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)

    anim = LoadingAnimator(bot, chat_id, lang, reply_to=reply_to)
    # Kalau dipanggil dari callback, edit pesan yang sudah ada — JANGAN kirim
    # pesan loading baru (kalau tidak, pesan "loading" akan menggantung).
    await anim.start(t(lang, "loading_stage_geo"), pct=8, edit_message=edit_message)
    try:
        try:
            loc, others = await ctx.service.resolve(query, lang)
        except InvalidQuery as exc:
            await anim.reveal(t(lang, _resolve_error_key(str(exc))), kb.main_menu(lang))
            return None
        except Exception as exc:  # noqa: BLE001
            logger.warning("resolve '%s' gagal: %s", query, exc)
            await anim.reveal(t(lang, "city_not_found", city=esc(query)), kb.main_menu(lang))
            return None

        if others:
            choices = [loc] + others[:5]
            ctx.put_choices(user_id, {
                str(i): {
                    "query": ch.query, "name": ch.name, "lat": ch.lat, "lon": ch.lon,
                    "tz": ch.timezone, "admin1": ch.admin1, "adm4": ch.adm4,
                }
                for i, ch in enumerate(choices)
            })
            await anim.reveal(
                t(lang, "city_ambiguous", city=esc(query)),
                kb.city_choices(lang, choices),
            )
            return None

        await anim.step(t(lang, "loading_stage_forecast"), pct=35)
        report = await ctx.build_report(loc, lang, marine=True, flood=True, quakes=True)
        ctx.put_report(user_id, report, loc)
        ctx.storage.update_user(
            user_id,
            last_city=loc.name, last_query=loc.query, last_lat=loc.lat,
            last_lon=loc.lon, last_adm4=loc.adm4, last_tz=loc.timezone,
        )
        user = ctx.storage.get_user(user_id)
        if report.current is None and not report.daily:
            await anim.reveal(t(lang, "err_all_providers"), kb.main_menu(lang))
            return None

        await anim.step(t(lang, "loading_stage_render"), pct=88)
        text = render_weather_card(
            report, _lang(user), _unit(user), _wind(user),
            compact=bool(user.get("compact")),
        )
        sent = await anim.reveal(
            text,
            kb.weather_card(_lang(user), _is_fav(user, loc),
                            has_bmkg=report.bmkg is not None),
        )
        # Sentuhan kecil: reaction hanya kalau ada peringatan berat dan pesan
        # berhasil ditampilkan. Kosmetik — gagal pun tidak mengganggu.
        if report.alerts and sent is not None:
            await react(bot, chat_id, sent.message_id, "⚡")
        return report
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - jangan tinggalkan loading 35%
        logger.exception("show_query gagal tak terduga: %s", exc)
        try:
            await anim.reveal(t(lang, "err_generic"), kb.main_menu(lang))
        except Exception:  # noqa: BLE001
            pass
        return None
    finally:
        await anim.finish()


async def get_report(callback: CallbackQuery, ctx: AppContext) -> Optional[WeatherReport]:
    """Laporan dari cache memori user; kalau kedaluwarsa, bangun ulang.

    Cache dicek juga terhadap lokasi terakhir user: dulu entri lama (kota
    sebelumnya) masih dipakai tombol-tombol kartu walau user sudah mengecek
    kota lain → tombol seperti "7 Hari" menampilkan kota yang salah.
    """
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    last = loc_from_user(user)
    report = ctx.get_cached_report(user_id)
    if report is not None:
        same_city = last is not None and (
            (report.location.name or "").lower() == (last.name or "").lower()
            and abs(report.location.lat - last.lat) < 0.02
            and abs(report.location.lon - last.lon) < 0.02
        )
        if same_city:
            return report
        ctx.drop_report(user_id)
    if last is None:
        return None
    report = await ctx.build_report(last, _lang(user), marine=True, flood=True, quakes=True)
    ctx.put_report(user_id, report, last)
    return report


def _open_search(callback: CallbackQuery, ctx: AppContext, lang: str, user: dict) -> None:
    """Tampilkan prompt pencarian kota (inline, tanpa pesan tambahan)."""
    favs = user.get("favorites") or []
    last_city = user.get("last_city") if user.get("last_lat") is not None else None
    return answer_or_edit(
        callback,
        t(lang, "search_prompt"),
        kb.search_menu(lang, favs, last_city),
    )


async def _call_with_city(message: Message, ctx: AppContext, mode: str) -> None:
    parts = (message.text or "").split(maxsplit=1)
    user_id = message.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    if len(parts) > 1 and parts[1].strip():
        query = parts[1].strip()
        try:
            loc, _ = await ctx.service.resolve(query, lang)
        except InvalidQuery:
            await message.answer(t(lang, "city_not_found", city=esc(query)))
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning("resolve '%s' gagal: %s", query, exc)
            await message.answer(t(lang, "city_not_found", city=esc(query)))
            return
        ctx.storage.update_user(
            user_id, last_city=loc.name, last_query=loc.query, last_lat=loc.lat,
            last_lon=loc.lon, last_adm4=loc.adm4, last_tz=loc.timezone,
        )
    else:
        loc = loc_from_user(user)
        if loc is None:
            await message.answer(t(lang, "err_no_location"), reply_markup=kb.main_menu(lang))
            return

    report = await ctx.build_report(loc, lang, marine=True, flood=True, quakes=True)
    ctx.put_report(user_id, report, loc)

    if mode == "forecast":
        await message.answer(render_forecast(report, lang, _unit(user)),
                             reply_markup=kb.forecast_keyboard(lang))
    elif mode == "compare":
        await message.answer(render_compare(report, lang, _unit(user)),
                             reply_markup=kb.forecast_keyboard(lang))
    elif mode == "nowcast":
        await message.answer(render_nowcast(report, lang, _unit(user)),
                             reply_markup=kb.forecast_keyboard(lang))
    elif mode == "marine":
        await message.answer(render_marine(report, lang),
                             reply_markup=kb.forecast_keyboard(lang))
    elif mode == "flood":
        await message.answer(render_flood(report, lang),
                             reply_markup=kb.forecast_keyboard(lang))
    elif mode == "radar":
        from providers.radar import RadarProvider
        result = await RadarProvider(ctx.http).build_radar_image(loc)
        if not result:
            await message.answer(t(lang, "map_failed"))
            return
        png, label = result
        await message.answer_photo(
            BufferedInputFile(png, filename="radar.png"),
            caption=t(lang, "map_caption", city=esc(loc.label()), time=esc(label))
                    + "\n" + t(lang, "map_legend"),
            reply_markup=kb.forecast_keyboard(lang),
        )


# ------------------------------------------------------------------ commands --
@router.message(Command("cuaca", "weather", "w"))
async def cmd_weather(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()
    user_id = message.from_user.id
    parts = (message.text or "").split(maxsplit=1)
    query = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    if query is None:
        # Tanpa argumen = user ingin mencari kota LAIN. Dulu langsung
        # menampilkan kota terakhir sehingga terasa "hasilnya lama terus".
        await state.set_state(WeatherStates.waiting_city)
        favs = user.get("favorites") or []
        last_city = user.get("last_city") if user.get("last_lat") is not None else None
        await message.answer(
            t(lang, "search_prompt"),
            reply_markup=kb.search_menu(lang, favs, last_city),
        )
        return
    await show_query(ctx, user_id=user_id, chat_id=message.chat.id, query=query,
                     bot=message.bot, reply_to=message.message_id, state=state)


@router.callback_query(F.data == "m:wx")
async def cb_weather_menu(callback: CallbackQuery, state: FSMContext, ctx: AppContext):
    """Tombol "Cek Cuaca" = mulai pencarian kota BARU.

    Dulu tombol ini memakai kota terakhir dan menampilkan ulang kartunya,
    jadi user yang mau mencari kota lain malah melihat hasil yang sama.
    Sekarang yang muncul adalah prompt pencarian di pesan yang sama (tanpa
    mengirim pesan tambahan), dengan pintasan kota terakhir & favorit.
    """
    await state.clear()
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    await callback.answer()
    await state.set_state(WeatherStates.waiting_city)
    await _open_search(callback, ctx, lang, user)


@router.callback_query(F.data == "w:last")
async def cb_last_city(callback: CallbackQuery, state: FSMContext, ctx: AppContext):
    """Pintasan: cek cepat kota terakhir (tanpa mengetik)."""
    await state.clear()
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    await callback.answer()
    last = loc_from_user(user)
    if last is None:
        await _open_search(callback, ctx, lang, user)
        return
    await show_query(ctx, user_id=user_id, chat_id=cb_chat_id(callback),
                     query=last.query, bot=callback.bot,
                     edit_message=callback.message, state=state)


@router.callback_query(F.data == "w:geo")
async def cb_ask_location(callback: CallbackQuery, ctx: AppContext):
    """Panduan kirim lokasi via tombol lampiran — tanpa reply keyboard."""
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    await callback.answer()
    await answer_or_edit(
        callback,
        t(lang, "geo_hint") + "\n\n" + t(lang, "ask_city_examples"),
        kb.home_row(lang, "m:wx").as_markup(),
    )


# ~startswith("/") penting: perintah lain harus tetap jatuh ke handler Command
# (dulu `return` di dalam handler menelan /flood, /hujan, ... tanpa balasan).
@router.message(WeatherStates.waiting_city, F.text, ~F.text.startswith("/"))
async def fsm_city(message: Message, state: FSMContext, ctx: AppContext):
    text = (message.text or "").strip()
    if text.startswith("/"):
        return
    await state.clear()
    await show_query(ctx, user_id=message.from_user.id, chat_id=message.chat.id,
                     query=text, bot=message.bot, reply_to=message.message_id, state=state)


@router.message(F.location)
async def got_location(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()          # perbaikan leak FSM v1
    user = ctx.storage.get_user(message.from_user.id)
    lang = _lang(user)
    lat, lon = float(message.location.latitude), float(message.location.longitude)
    if not valid_coords(lat, lon):
        await message.answer(t(lang, "coords_invalid"))
        return
    await show_query(ctx, user_id=message.from_user.id, chat_id=message.chat.id,
                     query=f"{lat:.5f},{lon:.5f}", bot=message.bot,
                     reply_to=message.message_id, state=state)


@router.callback_query(F.data.startswith("pick:"))
async def cb_pick_choice(callback: CallbackQuery, ctx: AppContext, state: FSMContext):
    await callback.answer()
    await state.clear()
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    idx = (callback.data or "").split(":", 1)[1]
    pending = ctx.pop_choices(user_id)
    data = pending.get(idx)
    if not data:
        await answer_or_edit(callback, t(lang, "err_bad_callback"), kb.main_menu(lang))
        return
    loc = Location(
        query=data.get("query") or data.get("name") or "?",
        name=data.get("name") or "?",
        lat=float(data["lat"]), lon=float(data["lon"]),
        timezone=data.get("tz") or config.DEFAULT_TIMEZONE,
        admin1=data.get("admin1") or "", adm4=data.get("adm4"),
        geocode_source="choice",
    )
    anim = LoadingAnimator(callback.bot, cb_chat_id(callback), lang)
    await anim.start(t(lang, "loading_stage_forecast"), pct=25,
                     edit_message=callback.message)
    try:
        report = await ctx.build_report(loc, lang, marine=True, flood=True, quakes=True)
        ctx.put_report(user_id, report, loc)
        ctx.storage.update_user(
            user_id, last_city=loc.name, last_query=loc.query, last_lat=loc.lat,
            last_lon=loc.lon, last_adm4=loc.adm4, last_tz=loc.timezone,
        )
        user = ctx.storage.get_user(user_id)
        await anim.reveal(
            render_weather_card(report, _lang(user), _unit(user), _wind(user)),
            kb.weather_card(_lang(user), _is_fav(user, loc),
                            has_bmkg=report.bmkg is not None),
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("pilih kandidat gagal: %s", exc)
        await anim.reveal(t(lang, "err_generic"), kb.main_menu(lang))
    finally:
        await anim.finish()


# ------------------------------------------------------------------- refresh --
@router.callback_query(F.data == "w:refresh")
async def cb_refresh(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    await callback.answer()
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    last = loc_from_user(user)
    if last is None:
        await answer_or_edit(callback, t(lang, "err_no_location"), kb.main_menu(lang))
        return
    ctx.drop_report(user_id)
    await show_query(ctx, user_id=user_id, chat_id=cb_chat_id(callback),
                     query=last.query, bot=callback.bot, edit_message=callback.message)


# -------------------------------------------------------------------- grafik --
@router.callback_query(F.data.startswith("w:chart"))
async def cb_chart(callback: CallbackQuery, ctx: AppContext):
    """Grafik: per jam (default), 7 hari, atau sebaran antar-model."""
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    await callback.answer(t(lang, "export_preparing", fmt=t(lang, "fmt_chart")))
    report = await get_report(callback, ctx)
    if report is None:
        await answer_or_edit(callback, t(lang, "err_no_location"), kb.main_menu(lang))
        return

    kind = (callback.data or "w:chart").removeprefix("w:chart")
    from services.charts import (
        render_daily_chart, render_hourly_chart, render_model_chart,
    )
    try:
        if kind == ":d":
            png = render_daily_chart(report, _unit(user), days=7, lang=lang)
            rng = t(lang, "chart_range_7d")
        elif kind == ":m":
            png = render_model_chart(report, _unit(user), lang=lang)
            rng = t(lang, "btn_chart_model")
        else:
            png = render_hourly_chart(report, _unit(user), hours=24, lang=lang)
            rng = t(lang, "chart_range_hours")
    except Exception as exc:  # noqa: BLE001
        logger.warning("chart gagal (%s): %s", kind, exc)
        await answer_or_edit(callback, t(lang, "chart_no_data"), kb.forecast_keyboard(lang))
        return
    caption = t(lang, "chart_caption", city=esc(report.location.label()),
                range=rng,
                time=fmt_datetime(report.generated_at, report.location.timezone, lang))
    await cb_edit_photo(callback,
        BufferedInputFile(png, filename="chart.png"), caption=caption,
        reply_markup=kb.forecast_keyboard(lang),
    )


# ------------------------------------------------------- prakiraan / banding --
@router.callback_query(F.data == "w:fc")
async def cb_forecast(callback: CallbackQuery, ctx: AppContext):
    await callback.answer()
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    report = await get_report(callback, ctx)
    if report is None:
        await answer_or_edit(callback, t(lang, "err_no_location"), kb.main_menu(lang))
        return
    await answer_or_edit(callback, render_forecast(report, lang, _unit(user)),
                         kb.forecast_keyboard(lang))


@router.callback_query(F.data == "w:cmp")
async def cb_compare(callback: CallbackQuery, ctx: AppContext):
    await callback.answer()
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    report = await get_report(callback, ctx)
    if report is None:
        await answer_or_edit(callback, t(lang, "err_no_location"), kb.main_menu(lang))
        return
    await answer_or_edit(callback, render_compare(report, lang, _unit(user)),
                         kb.forecast_keyboard(lang))


@router.callback_query(F.data == "w:now")
async def cb_nowcast(callback: CallbackQuery, ctx: AppContext):
    await callback.answer()
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    report = await get_report(callback, ctx)
    if report is None:
        await answer_or_edit(callback, t(lang, "err_no_location"), kb.main_menu(lang))
        return
    await answer_or_edit(callback, render_nowcast(report, lang, _unit(user)),
                         kb.forecast_keyboard(lang))


@router.callback_query(F.data == "w:alert")
async def cb_alert(callback: CallbackQuery, ctx: AppContext):
    await callback.answer()
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    report = await get_report(callback, ctx)
    if report is None:
        await answer_or_edit(callback, t(lang, "err_no_location"), kb.main_menu(lang))
        return
    await answer_or_edit(callback, render_alert_banner(report, lang), kb.alert_keyboard(lang))


@router.callback_query(F.data == "w:marine")
async def cb_marine(callback: CallbackQuery, ctx: AppContext):
    await callback.answer()
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    report = await get_report(callback, ctx)
    if report is None:
        await answer_or_edit(callback, t(lang, "err_no_location"), kb.main_menu(lang))
        return
    await answer_or_edit(callback, render_marine(report, lang), kb.forecast_keyboard(lang))


@router.callback_query(F.data == "w:flood")
async def cb_flood(callback: CallbackQuery, ctx: AppContext):
    await callback.answer()
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    report = await get_report(callback, ctx)
    if report is None:
        await answer_or_edit(callback, t(lang, "err_no_location"), kb.main_menu(lang))
        return
    await answer_or_edit(callback, render_flood(report, lang), kb.forecast_keyboard(lang))


# --------------------------------------------------------------------- radar --
@router.callback_query(F.data == "w:map")
async def cb_map(callback: CallbackQuery, ctx: AppContext):
    user_id = callback.from_user.id
    user = ctx.storage.get_user(user_id)
    lang = _lang(user)
    await callback.answer(t(lang, "export_preparing", fmt=t(lang, "fmt_radar")))
    last = loc_from_user(user)
    if last is None:
        await answer_or_edit(callback, t(lang, "err_no_location"), kb.main_menu(lang))
        return
    from providers.radar import RadarProvider
    try:
        result = await RadarProvider(ctx.http).build_radar_image(last)
    except Exception as exc:  # noqa: BLE001
        logger.warning("radar gagal: %s", exc)
        result = None
    if not result:
        await answer_or_edit(callback, t(lang, "map_failed"), kb.forecast_keyboard(lang))
        return
    png, label = result
    caption = t(lang, "map_caption", city=esc(last.label()), time=esc(label))
    caption += "\n" + t(lang, "map_legend")
    await cb_edit_photo(callback,
        BufferedInputFile(png, filename="radar.png"), caption=caption,
        reply_markup=kb.forecast_keyboard(lang),
    )


# --------------------------------------------------------------------- ekspor --
@router.callback_query(F.data == "w:export")
async def cb_export(callback: CallbackQuery, ctx: AppContext):
    await callback.answer()
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    await answer_or_edit(callback, t(lang, "export_title") + "\n" + t(lang, "export_desc"),
                         kb.export_menu(lang))


@router.callback_query(F.data.startswith("ex:"))
async def cb_export_do(callback: CallbackQuery, ctx: AppContext):
    fmt = (callback.data or "").split(":", 1)[1]
    user = ctx.storage.get_user(callback.from_user.id)
    lang = _lang(user)
    if fmt not in ("txt", "json", "csv"):
        await callback.answer(t(lang, "err_bad_callback"), show_alert=True)
        return
    await callback.answer()
    unit = _unit(user)
    report = await get_report(callback, ctx)
    if report is None:
        await answer_or_edit(callback, t(lang, "err_no_location"), kb.main_menu(lang))
        return
    try:
        if fmt == "txt":
            content, filename = export_txt(report, lang, unit)
        elif fmt == "json":
            content, filename = export_json(report, lang, unit)
        else:
            content, filename = export_csv(report, lang, unit)
    except Exception as exc:  # noqa: BLE001
        logger.warning("ekspor %s gagal: %s", fmt, exc)
        await answer_or_edit(callback, t(lang, "err_export_failed"), kb.export_menu(lang))
        return
    await cb_edit_document(callback,
        BufferedInputFile(content, filename=filename),
        caption=t(lang, "export_ready", city=esc(report.location.name), fmt=fmt.upper()),
    )


# ------------------------------------------------------- perintah pendek lain --
@router.message(Command("prakiraan", "forecast"))
async def cmd_forecast(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()
    await _call_with_city(message, ctx, "forecast")


@router.message(Command("banding", "compare"))
async def cmd_compare(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()
    await _call_with_city(message, ctx, "compare")


@router.message(Command("radar"))
async def cmd_radar(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()
    await _call_with_city(message, ctx, "radar")


@router.message(Command("hujan", "nowcast"))
async def cmd_nowcast(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()
    await _call_with_city(message, ctx, "nowcast")


@router.message(Command("laut", "marine"))
async def cmd_marine(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()
    await _call_with_city(message, ctx, "marine")


@router.message(Command("banjir", "flood"))
async def cmd_flood(message: Message, state: FSMContext, ctx: AppContext):
    await state.clear()
    await _call_with_city(message, ctx, "flood")
