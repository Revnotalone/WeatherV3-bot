# -*- coding: utf-8 -*-
"""Tes grafik PNG, keyboard/callback, dan konsistensi skema callback."""
from __future__ import annotations

import pytest

import keyboards as kb
from tests.test_render_alerts import make_report


class TestCharts:
    def test_hourly_chart_png(self):
        from services.charts import render_hourly_chart
        png = render_hourly_chart(make_report(), "c", hours=24)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(png) > 5000

    def test_daily_chart_png(self):
        from services.charts import render_daily_chart
        png = render_daily_chart(make_report(), "c", days=7)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"

    def test_model_chart_png(self):
        from services.charts import render_model_chart
        png = render_model_chart(make_report(), "c")
        assert png[:8] == b"\x89PNG\r\n\x1a\n"

    def test_hourly_chart_fahrenheit(self):
        from services.charts import render_hourly_chart
        png = render_hourly_chart(make_report(), "f", hours=12)
        assert png[:4] == b"\x89PNG"

    def test_charts_have_no_missing_glyph_warnings(self):
        import warnings
        from services.charts import (
            render_daily_chart, render_hourly_chart, render_model_chart,
        )
        report = make_report()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            render_hourly_chart(report, "c", hours=24, lang="id")
            render_daily_chart(report, "c", days=7, lang="id")
            render_model_chart(report, "c", lang="id")
        glyph = [w for w in caught if "Glyph" in str(w.message)]
        assert glyph == [], [str(w.message) for w in glyph]

    def test_charts_english_labels(self):
        from services.charts import render_daily_chart, render_model_chart
        report = make_report()
        # tidak crash & PNG valid untuk mode EN
        assert render_daily_chart(report, "c", days=7, lang="en")[:4] == b"\x89PNG"
        assert render_model_chart(report, "c", lang="en")[:4] == b"\x89PNG"

    def test_empty_report_raises_value_error(self):
        from core.models import WeatherReport
        from core.models import Location
        from services.charts import render_daily_chart, render_hourly_chart, render_model_chart
        r = WeatherReport(location=Location(query="x", name="x", lat=0, lon=0))
        with pytest.raises(ValueError):
            render_hourly_chart(r)
        with pytest.raises(ValueError):
            render_daily_chart(r)
        with pytest.raises(ValueError):
            render_model_chart(r)


# ------------------------------------------------------------------ keyboards --
def _all_markups():
    """Bangun semua keyboard yang butuh argumen dengan data contoh."""
    from core.storage import DEFAULT_USER
    import copy
    user = copy.deepcopy(DEFAULT_USER)
    user["favorites"] = [{"name": "Bandung", "lat": -6.9, "lon": 107.6, "tz": "Asia/Jakarta"}]
    user["daily_notify"] = {"enabled": True, "hour": 6, "city": "Bandung"}
    user["quake_alert"] = {"enabled": True, "min_magnitude": 5.0, "radius_km": 300}
    user["aqi_alert"] = {"enabled": True, "threshold": 150}
    favs = user["favorites"]
    choices = [("A", "pick:0"), ("B", "pick:1")]
    return {
        "main_menu": kb.main_menu("id"),
        "main_menu_en": kb.main_menu("en"),
        "home_row": kb.home_row("id", "m:home").as_markup(),
        "weather_card": kb.weather_card("id", False, has_bmkg=True),
        "weather_card_fav": kb.weather_card("en", True, has_bmkg=False),
        "forecast_keyboard": kb.forecast_keyboard("id"),
        "favorites": kb.favorites("id", favs),
        "notifications": kb.notifications("id", user),
        "pick_city": kb.pick_city("id", favs, "d"),
        "pick_hour": kb.pick_hour("id"),
        "pick_magnitude": kb.pick_magnitude("id", 5.0),
        "pick_radius": kb.pick_radius("id", 300),
        "pick_pct": kb.pick_pct("id", choices),
        "pick_lang": kb.pick_lang("id"),
        "city_choices": kb.city_choices("id", [make_report().location]),
        "settings": kb.settings("id", user),
        "alert_keyboard": kb.alert_keyboard("id"),
        "export_menu": kb.export_menu("id"),
        "about_menu": kb.about_menu("id"),
        "help_menu": kb.help_menu("id"),
        "location_reply": kb.location_reply("id"),
    }


def _iter_callbacks(markups):
    for name, markup in markups.items():
        rows = getattr(markup, "inline_keyboard", None)
        if rows is None:
            continue
        for row in rows:
            for btn in row:
                if btn.callback_data:
                    yield name, btn.callback_data


class TestKeyboards:
    def test_all_callbacks_under_64_bytes(self):
        for name, data in _iter_callbacks(_all_markups()):
            assert len(data.encode("utf-8")) <= 64, f"{name}: {data!r} ({len(data)} byte)"

    def test_callback_prefixes_known(self):
        known = ("m:", "w:", "fav:", "favdel:", "n:", "s:", "ex:", "q:", "pick:")
        for name, data in _iter_callbacks(_all_markups()):
            assert data.startswith(known), f"{name}: prefix tak dikenal {data!r}"

    def test_notification_toggle_callbacks_match_codes(self):
        """n:d/n:q/n:nc/n:ex/n:aq harus sama dengan CODES di handler."""
        from handlers.notifications import CODES
        markups = _all_markups()
        toggles = [cb for name, cb in _iter_callbacks(markups)
                   if name == "notifications" and cb.startswith("n:")
                   and cb.count(":") == 1]
        assert set(toggles) == {f"n:{code}" for code in CODES}

    def test_notification_menu_callbacks_match_codes(self):
        from handlers.notifications import CODES
        markups = _all_markups()
        menus = [cb for name, cb in _iter_callbacks(markups)
                 if name == "notifications" and cb.endswith(":menu") and cb.startswith("n:")]
        assert set(menus) == {f"n:{code}:menu" for code in CODES}

    def test_pick_hour_callbacks(self):
        markups = _all_markups()
        cbs = [cb for name, cb in _iter_callbacks(markups) if name == "pick_hour"]
        hours = [cb for cb in cbs if cb.startswith("n:d:h:")]
        assert len(hours) == 12
        for cb in hours:
            h = int(cb.split(":")[-1])
            assert 0 <= h <= 23

    def test_weather_card_has_core_buttons(self):
        markups = _all_markups()
        cbs = {cb for name, cb in _iter_callbacks(markups) if name == "weather_card"}
        for expected in ("w:refresh", "w:chart", "w:fc", "w:cmp", "w:map",
                         "w:now", "w:aqi", "w:marine", "w:flood", "w:alert"):
            assert expected in cbs, expected

    def test_no_empty_button_labels(self):
        for name, markup in _all_markups().items():
            rows = getattr(markup, "inline_keyboard", None)
            if rows is None:
                continue
            for row in rows:
                for btn in row:
                    assert (btn.text or "").strip(), f"{name}: tombol tanpa label"

    def test_english_labels_no_indonesian(self):
        markups = _all_markups()
        indo = {"Kembali", "Segarkan", "Pengaturan", "Bantuan", "Tentang",
                "Simpan", "Hapus", "Ekspor", "Peringatan", "Ramalan", "Gempa"}
        for name in ("main_menu_en", "weather_card_fav"):
            for row in markups[name].inline_keyboard:
                for btn in row:
                    for word in indo:
                        assert word not in (btn.text or ""), f"{name}: {btn.text!r}"


class TestCallbackHandlers:
    """Setiap callback yang bisa dihasilkan keyboard harus cocok dengan filter
    handler yang benar-benar terdaftar di router (tanpa menebak)."""

    @staticmethod
    def _router():
        # build_router() meng-attach sub-router, jadi harus dibuat sekali saja.
        global _CACHED_ROUTER
        try:
            return _CACHED_ROUTER
        except NameError:
            from handlers import build_router
            _CACHED_ROUTER = build_router()
            return _CACHED_ROUTER

    @classmethod
    def _iter_filters(cls):
        router = cls._router()

        def collect(r):
            out = []
            for h in r.callback_query.handlers:
                for fo in (h.filters or []):
                    out.append(fo)
            for sub in r.sub_routers:
                out.extend(collect(sub))
            return out

        return collect(router)

    @staticmethod
    def _matches(fo, data: str) -> bool:
        from aiogram.types import CallbackQuery, User

        event = CallbackQuery(
            id="1", from_user=User(id=1, is_bot=False, first_name="T"),
            chat_instance="ci", data=data,
        )
        magic = getattr(fo, "magic", None)
        if magic is None:
            return False
        try:
            return bool(magic.resolve(event))
        except Exception:
            return False

    def test_every_callback_has_handler(self):
        filters = self._iter_filters()
        samples = [
            "m:home", "m:wx", "m:fav", "m:notif", "m:set", "m:help", "m:about",
            "w:refresh", "w:chart", "w:chart:d", "w:chart:m", "w:fc", "w:cmp",
            "w:map", "w:export", "w:now",
            "w:alert", "w:fav", "w:unfav", "w:marine", "w:flood", "w:aqi",
            "fav:0", "favdel:0", "pick:0", "ex:txt", "ex:json", "ex:csv",
            "n:d", "n:q", "n:nc", "n:ex", "n:aq",
            "n:d:menu", "n:q:menu", "n:nc:menu", "n:ex:menu", "n:aq:menu",
            "n:d:h:6", "n:q:mag:5", "n:q:rad:300", "n:nc:pct:60", "n:aq:thr:150",
            "n:city:d:0", "n:city:q:man", "n:city:nc:man", "n:city:ex:0",
            "n:city:aq:man",
            "s:l:id", "s:l:en", "s:u:c", "s:u:f", "s:w:kmh", "s:w:ms", "s:w:knots",
            "s:r:mm", "s:r:inch", "s:tz:0", "s:tz:3", "s:c", "s:reset",
            "s:reset:yes",
            "q:refresh", "q:menu", "q:rad:300",
        ]
        missing = [d for d in samples
                   if not any(self._matches(fo, d) for fo in filters)]
        assert missing == [], f"callback tanpa handler: {missing}"

    def test_keyboard_callbacks_all_handled(self):
        filters = self._iter_filters()
        missing = []
        for name, data in _iter_callbacks(_all_markups()):
            if not any(self._matches(fo, data) for fo in filters):
                missing.append((name, data))
        assert missing == [], f"callback keyboard tanpa handler: {missing}"

    def test_unrelated_callback_not_swallowed(self):
        filters = self._iter_filters()
        assert not any(self._matches(fo, "zz:unknown") for fo in filters)
