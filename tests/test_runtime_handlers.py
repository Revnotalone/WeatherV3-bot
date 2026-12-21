# -*- coding: utf-8 -*-
"""Tes RUNTIME end-to-end: update Telegram asli → dispatcher produksi → handler.

Kenapa tes ini ada?
    Tes unit lain memanggil fungsi handler langsung, jadi mereka TIDAK pernah
    menyentuh middleware, injeksi `ctx`, rantai error handler, atau `await`
    yang salah. Dua bug produksi lolos justru karena itu:
      1. `await ctx.storage.update_user(...)` padahal `update_user` sinkron
         → `TypeError: object dict can't be used in 'await' expression`,
         pesan loading berhenti di 35%.
      2. `on_error(event, ctx)` mewajibkan `ctx`, tapi ErrorsMiddleware
         memanggil error handler lewat rantai outer sehingga `ctx` tidak
         tersedia → `TypeError: on_error() missing 1 required positional
         argument: 'ctx'`, yang menutupi error asli.

    Di sini kita memakai `bot.build_dispatcher()` — wiring yang SAMA PERSIS
    dengan produksi — plus router asli, lalu mengirim Update seperti Telegram.
    Bot API diganti sesi palsu, jadi tidak ada jaringan.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import TelegramMethod
from aiogram.types import (
    CallbackQuery,
    Chat,
    Message,
    Update,
    User,
)

from core.storage import JSONStorage
from tests.test_render_alerts import make_report

BOT_TOKEN = "123456789:AAfake_token_for_tests_only_xx"
USER_ID = 4242
CHAT_ID = 4242


# --------------------------------------------------------------------- fakes --
class FakeSession(BaseSession):
    """Sesi Bot API palsu: mencatat semua method, tidak pernah ke jaringan."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._msg_id = 1000

    async def close(self) -> None:  # pragma: no cover - tidak dipakai
        pass

    async def stream_content(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover
        raise AssertionError("tes runtime tidak boleh streaming file")

    def _next_message(self, method: TelegramMethod) -> Message:
        self._msg_id += 1
        chat_id = getattr(method, "chat_id", CHAT_ID) or CHAT_ID
        return Message(
            message_id=self._msg_id,
            date=datetime.now(timezone.utc),
            chat=Chat(id=int(chat_id), type="private"),
            text=getattr(method, "text", None) or "ok",
        )

    async def make_request(
        self, bot: Bot, method: TelegramMethod, timeout: int | None = None
    ) -> Any:
        name = method.__api_method__
        self.calls.append((name, method.model_dump(exclude_none=True)))

        if name in ("sendMessage", "sendPhoto", "sendDocument", "editMessageText",
                    "editMessageMedia", "editMessageCaption"):
            return self._next_message(method)
        if name == "getMe":
            return User(id=1, is_bot=True, first_name="WeatherBot", username="weatherbot")
        return True

    def methods(self, name: str) -> list[dict[str, Any]]:
        return [payload for m, payload in self.calls if m == name]


class FakeService:
    """Pengganti WeatherService: tanpa jaringan, hasil deterministik."""

    def __init__(self, report_factory=make_report) -> None:
        self._factory = report_factory
        self.resolve_calls: list[str] = []
        self.report_calls = 0
        self.openmeteo = self
        self.bmkg = self
        self.usgs = self

    # --- dipakai handler cuaca / aqi / inline
    async def resolve(self, query: str, lang: str = "id"):
        from core.models import Location

        self.resolve_calls.append(query)
        loc = Location(
            query=query, name="Bandung", lat=-6.9175, lon=107.6191,
            timezone="Asia/Jakarta", admin1="Jawa Barat", adm4="32.04.05.2001",
        )
        return loc, []

    async def build_report(self, loc, lang="id", **kwargs):
        self.report_calls += 1
        report = self._factory()
        # Laporan harus mengikuti lokasi yang diminta — kalau tidak, tes
        # pencarian kota tidak bisa membedakan kota lama vs kota baru.
        if loc is not None and getattr(loc, "name", None):
            report.location = loc
        return report

    # --- dipakai handler AQI
    async def get_air(self, loc):
        return self._factory().air

    # --- dipakai handler gempa
    async def get_quake_latest(self):
        return self._factory().quakes[0]

    async def get_quake_recent(self, limit: int = 10):
        return self._factory().quakes

    async def get_quake_felt(self, limit: int = 10):
        return self._factory().quakes

    async def get_quakes(self, **kwargs):
        return self._factory().quakes


# -------------------------------------------------------------------- helpers --
def user(uid: int = USER_ID) -> User:
    return User(id=uid, is_bot=False, first_name="Tester", language_code="id")


def chat(cid: int = CHAT_ID) -> Chat:
    return Chat(id=cid, type="private")


def text_update(text: str, uid: int = USER_ID, cid: int = CHAT_ID,
                update_id: int = 1) -> Update:
    return Update(
        update_id=update_id,
        message=Message(
            message_id=update_id, date=datetime.now(timezone.utc),
            chat=chat(cid), from_user=user(uid), text=text,
        ),
    )


def callback_update(data: str, uid: int = USER_ID, cid: int = CHAT_ID,
                    update_id: int = 2, with_message: bool = True) -> Update:
    msg = Message(
        message_id=999, date=datetime.now(timezone.utc),
        chat=chat(cid), from_user=user(uid), text="kartu",
    ) if with_message else None
    return Update(
        update_id=update_id,
        callback_query=CallbackQuery(
            id=f"cb{update_id}", from_user=user(uid), chat_instance="ci",
            data=data, message=msg,
        ),
    )


async def feed(dp, bot, update: Update) -> Any:
    """Kirim satu update lewat jalur produksi. Raise kalau ada yang meledak."""
    return await dp.feed_update(bot, update)


def sent_texts(session: FakeSession) -> list[str]:
    out = []
    for payload in session.methods("sendMessage"):
        out.append(payload.get("text") or "")
    for payload in session.methods("editMessageText"):
        out.append(payload.get("text") or "")
    return out


# ---------------------------------------------------------------------- tests --
class TestNoAwaitOnSyncStorage:
    """Regresi bug #1: `await storage.update_user(...)` mematikan alur di 35%."""

    def test_update_user_is_sync(self, ctx):
        assert not asyncio.iscoroutinefunction(ctx.storage.update_user)
        result = ctx.storage.update_user(USER_ID, last_city="Bandung")
        assert isinstance(result, dict)
        assert result["last_city"] == "Bandung"

    def test_no_handler_awaits_sync_storage(self):
        """Pemindaian statis: tidak boleh ada `await ...storage.<sync method>`."""
        import ast
        import pathlib

        from core.storage import JSONStorage

        sync_names = {
            name for name, member in vars(JSONStorage).items()
            if callable(member) and not asyncio.iscoroutinefunction(member)
            and not name.startswith("_")
        }
        assert "update_user" in sync_names

        offenders = []
        root = pathlib.Path(__file__).resolve().parent.parent
        for path in root.rglob("*.py"):
            if "__pycache__" in str(path) or path.name == "test_runtime_handlers.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Await):
                    continue
                call = node.value
                if not isinstance(call, ast.Call):
                    continue
                func = call.func
                if isinstance(func, ast.Attribute) and func.attr in sync_names:
                    offenders.append(f"{path.name}:{node.lineno} await .{func.attr}()")
        assert offenders == [], offenders


class TestErrorHandler:
    """Regresi bug #2: error handler tidak boleh mewajibkan `ctx`."""

    def test_on_error_ctx_optional(self):
        import inspect

        from handlers.errors import on_error

        params = inspect.signature(on_error).parameters
        assert "ctx" in params
        assert params["ctx"].default is not inspect.Parameter.empty, (
            "on_error wajib punya ctx opsional: ErrorsMiddleware memanggilnya "
            "tanpa ctx dari rantai outer"
        )

    async def test_error_handler_runs_when_handler_raises(self, dp, bot, ctx, session, monkeypatch):
        """Paksa handler meledak; error handler harus jalan TANPA TypeError."""
        def boom(*_a, **_k):
            raise RuntimeError("ledakan uji")

        monkeypatch.setattr(ctx.storage, "get_user", boom)

        # Tidak boleh ada exception yang lolos ke pemanggil.
        await feed(dp, bot, text_update("/start"))

        # on_error mengirim pesan err_generic; minimal satu pesan terkirim.
        texts = sent_texts(session)
        assert texts, "error handler tidak mengirim pesan apa pun"


class TestMessageFlows:
    """/start, cek kota, semua perintah, teks bebas, dan lokasi."""

    async def test_start(self, dp, bot, session):
        await feed(dp, bot, text_update("/start"))
        texts = sent_texts(session)
        assert texts
        assert "WeatherBot" in texts[0]

    async def test_city_check_updates_storage(self, dp, bot, ctx, session):
        await feed(dp, bot, text_update("/cuaca Bandung"))

        stored = ctx.storage.get_user(USER_ID)
        assert stored["last_city"] == "Bandung"
        assert stored["last_lat"] == pytest.approx(-6.9175)
        assert stored["last_adm4"] == "32.04.05.2001"

        texts = sent_texts(session)
        assert any("Bandung" in x for x in texts), texts

    async def test_city_check_does_not_get_stuck_mid_loading(self, dp, bot, session):
        """Pesan terakhir harus kartu final, bukan spinner 35%."""
        await feed(dp, bot, text_update("/cuaca Bandung"))
        texts = [x for x in sent_texts(session) if x.strip()]
        assert texts, "tidak ada pesan sama sekali"
        last = texts[-1]
        assert "%" not in last.splitlines()[0] or "Bandung" in last, (
            f"pesan terakhir masih loading: {last[:200]!r}"
        )

    async def test_free_text_is_treated_as_city(self, dp, bot, ctx):
        await feed(dp, bot, text_update("Bandung"))
        assert ctx.storage.get_user(USER_ID)["last_city"] == "Bandung"

    async def test_location_message(self, dp, bot, ctx):
        from aiogram.types import Location as TgLocation

        update = Update(
            update_id=7,
            message=Message(
                message_id=7, date=datetime.now(timezone.utc), chat=chat(),
                from_user=user(),
                location=TgLocation(latitude=-6.9175, longitude=107.6191),
            ),
        )
        await feed(dp, bot, update)
        stored = ctx.storage.get_user(USER_ID)
        assert stored["last_lat"] == pytest.approx(-6.9175)
        assert stored["last_lon"] == pytest.approx(107.6191)

    @pytest.mark.parametrize("command", [
        "/prakiraan", "/banding", "/hujan", "/laut", "/banjir",
    ])
    async def test_data_commands(self, dp, bot, session, command):
        # Perintah tanpa argumen butuh lokasi tersimpan → isi dulu.
        await feed(dp, bot, text_update("/cuaca Bandung"))
        session.calls.clear()
        await feed(dp, bot, text_update(command, update_id=11))
        assert sent_texts(session), f"{command} tidak mengirim apa pun"

    async def test_gempa_command(self, dp, bot, session):
        await feed(dp, bot, text_update("/gempa"))
        assert sent_texts(session)

    async def test_aqi_command(self, dp, bot, session):
        await feed(dp, bot, text_update("/aqi Bandung"))
        assert sent_texts(session)

    async def test_id_command(self, dp, bot, session):
        await feed(dp, bot, text_update("/id"))
        assert str(USER_ID) in sent_texts(session)[0]

    async def test_help_and_about(self, dp, bot, session):
        await feed(dp, bot, text_update("/bantuan"))
        await feed(dp, bot, text_update("/tentang", update_id=12))
        assert len(sent_texts(session)) >= 2

    async def test_radar_failure_is_graceful(self, dp, bot, session, monkeypatch):
        """Radar butuh jaringan; kalau gagal, user dapat pesan jelas."""
        async def no_radar(self, loc, *a, **k):
            return None

        from providers.radar import RadarProvider
        monkeypatch.setattr(RadarProvider, "build_radar_image", no_radar)

        await feed(dp, bot, text_update("/radar Bandung"))
        texts = sent_texts(session)
        assert any("radar" in x.lower() for x in texts), texts


class TestCallbackFlows:
    """Setiap tombol utama harus menjalankan handler tanpa meledak."""

    @pytest.mark.parametrize("data", [
        "m:home", "m:help", "m:about", "m:fav", "m:notif", "m:set",
    ])
    async def test_menu_callbacks(self, dp, bot, session, data):
        await feed(dp, bot, callback_update(data))
        assert sent_texts(session) or session.methods("answerCallbackQuery"), data

    async def test_settings_language_switch(self, dp, bot, ctx):
        await feed(dp, bot, callback_update("s:l:en"))
        assert ctx.storage.get_user(USER_ID)["lang"] == "en"
        await feed(dp, bot, callback_update("s:l:id", update_id=13))
        assert ctx.storage.get_user(USER_ID)["lang"] == "id"

    async def test_settings_unit_and_compact(self, dp, bot, ctx):
        await feed(dp, bot, callback_update("s:u:f"))
        assert ctx.storage.get_user(USER_ID)["unit"] == "f"
        await feed(dp, bot, callback_update("s:c", update_id=14))
        assert ctx.storage.get_user(USER_ID)["compact"] is True

    async def test_notification_toggle_quake(self, dp, bot, ctx):
        await feed(dp, bot, callback_update("n:q"))
        cfg = ctx.storage.get_user(USER_ID)["quake_alert"]
        assert cfg["enabled"] is True
        await feed(dp, bot, callback_update("n:q", update_id=15))
        assert ctx.storage.get_user(USER_ID)["quake_alert"]["enabled"] is False

    async def test_notification_magnitude_picker(self, dp, bot, ctx):
        await feed(dp, bot, callback_update("n:q:mag:5.5"))
        assert ctx.storage.get_user(USER_ID)["quake_alert"]["min_magnitude"] == 5.5

    async def test_notification_radius_picker(self, dp, bot, ctx):
        await feed(dp, bot, callback_update("n:q:rad:200"))
        assert ctx.storage.get_user(USER_ID)["quake_alert"]["radius_km"] == 200

    async def test_notification_bad_value_rejected(self, dp, bot, ctx):
        await feed(dp, bot, callback_update("n:q:mag:99"))
        assert ctx.storage.get_user(USER_ID)["quake_alert"]["min_magnitude"] != 99

    async def test_favorite_add_and_open(self, dp, bot, ctx):
        await feed(dp, bot, text_update("/cuaca Bandung"))
        await feed(dp, bot, callback_update("w:fav", update_id=16))
        favs = ctx.storage.get_user(USER_ID)["favorites"]
        assert len(favs) == 1 and favs[0]["name"] == "Bandung"

        await feed(dp, bot, callback_update("fav:0", update_id=17))
        assert ctx.storage.get_user(USER_ID)["last_city"] == "Bandung"

        await feed(dp, bot, callback_update("favdel:0", update_id=18))
        assert ctx.storage.get_user(USER_ID)["favorites"] == []

    async def test_refresh_without_location(self, dp, bot, session):
        await feed(dp, bot, callback_update("w:refresh"))
        assert sent_texts(session)

    @pytest.mark.parametrize("data", ["w:fc", "w:cmp", "w:now", "w:alert",
                                      "w:marine", "w:flood", "w:aqi", "w:export"])
    async def test_card_callbacks_need_location_handled(self, dp, bot, session, data):
        """Tanpa lokasi tersimpan pun tidak boleh meledak."""
        await feed(dp, bot, callback_update(data))
        assert sent_texts(session), data

    async def test_chart_callback(self, dp, bot, session):
        await feed(dp, bot, text_update("/cuaca Bandung"))
        session.calls.clear()
        await feed(dp, bot, callback_update("w:chart"))
        assert session.methods("sendPhoto"), "grafik tidak terkirim"

    async def test_chart_daily_and_model(self, dp, bot, session):
        await feed(dp, bot, text_update("/cuaca Bandung"))
        session.calls.clear()
        await feed(dp, bot, callback_update("w:chart:d", update_id=21))
        await feed(dp, bot, callback_update("w:chart:m", update_id=22))
        assert len(session.methods("sendPhoto")) >= 2

    async def test_export_txt(self, dp, bot, session):
        await feed(dp, bot, text_update("/cuaca Bandung"))
        session.calls.clear()
        await feed(dp, bot, callback_update("ex:txt"))
        assert session.methods("sendDocument"), "ekspor TXT tidak terkirim"

    async def test_export_bad_format_rejected(self, dp, bot, session):
        await feed(dp, bot, text_update("/cuaca Bandung"))
        session.calls.clear()
        await feed(dp, bot, callback_update("ex:exe"))
        assert not session.methods("sendDocument")

    async def test_unknown_callback_is_ignored(self, dp, bot, session):
        # Tidak ada handler yang cocok → aiogram menganggap update tak tertangani,
        # dan itu bukan error.
        await feed(dp, bot, callback_update("zz:unknown"))
        assert not session.methods("sendDocument")

    async def test_callback_without_message(self, dp, bot, session):
        """Callback dari pesan yang sudah dihapus (message=None).

        Dulu ini menimbulkan `AttributeError: 'NoneType' object has no attribute
        'chat'` di jalur normal. Pesan harus tetap terkirim ke chat user.
        """
        await feed(dp, bot, callback_update("m:home", with_message=False))
        sent = session.methods("sendMessage")
        assert sent, "menu tidak dikirim saat callback.message None"
        assert sent[-1]["chat_id"] == CHAT_ID

    @pytest.mark.parametrize("data", [
        "m:home", "m:help", "m:about", "m:fav", "m:notif", "m:set",
        "w:refresh", "w:fc", "w:cmp", "w:now", "w:alert", "w:marine",
        "w:flood", "w:aqi", "w:export", "n:q", "s:l:en", "s:u:f",
    ])
    async def test_no_callback_crashes_when_message_missing(self, dp, bot, ctx, session, data):
        """Semua tombol harus tetap aman walau pesan sumbernya sudah hilang.

        Cek juga TIDAK ada pesan err_generic: tanpa itu, AttributeError di
        handler akan "tertangkap" error handler dan tes lolos palsu.
        """
        await feed(dp, bot, callback_update(data, with_message=False))

        from texts import t
        generic = t(ctx.storage.get_user(USER_ID).get("lang") or "id", "err_generic")
        texts = sent_texts(session)
        assert not any(generic in x for x in texts), (
            f"{data}: handler meledak dan tertutup error handler: {texts!r}"
        )
        assert texts or session.methods("editMessageText"), data


class TestStorageAfterFlows:
    """Pastikan data benar-benar tersimpan (dirty flag jalan)."""

    async def test_preferences_persist_to_disk(self, dp, bot, ctx, tmp_path):
        await feed(dp, bot, callback_update("s:u:f"))
        await feed(dp, bot, callback_update("s:w:ms", update_id=31))
        ctx.storage.flush()

        fresh = JSONStorage(tmp_path / "users.json")
        stored = fresh.get_user(USER_ID)
        assert stored["unit"] == "f"
        assert stored["wind_unit"] == "ms"

    async def test_notification_city_saved_with_coords(self, dp, bot, ctx):
        await feed(dp, bot, text_update("/cuaca Bandung"))
        await feed(dp, bot, callback_update("n:nc", update_id=32))
        cfg = ctx.storage.get_user(USER_ID)["nowcast_alert"]
        assert cfg["enabled"] is True
        assert cfg["city"] == "Bandung"
        assert cfg["lat"] == pytest.approx(-6.9175)


# --------------------------------------------------------------- keyboard sweep --
def all_callback_data() -> list[str]:
    """Ambil SEMUA callback_data dari keyboard yang bisa dikirim bot.

    Daftar manual cepat basi; menyapu langsung dari `keyboards.py` berarti
    tombol baru otomatis ikut diuji. Keyboard yang argumennya tidak bisa
    ditebak dilewati (bukan diisi nilai palsu, karena itu menghasilkan
    callback_data palsu yang tidak pernah ada di produksi).
    """
    import copy
    import inspect

    import keyboards as kb
    from core.storage import DEFAULT_USER

    user = copy.deepcopy(DEFAULT_USER)
    user["favorites"] = [{"name": "Bandung", "lat": -6.9, "lon": 107.6,
                          "tz": "Asia/Jakarta"}]
    user["daily_notify"] = {"enabled": True, "hour": 6, "city": "Bandung"}
    user["quake_alert"] = {"enabled": True, "min_magnitude": 5.0, "radius_km": 300}
    user["nowcast_alert"] = {"enabled": True, "threshold_pct": 60}
    user["aqi_alert"] = {"enabled": True, "threshold": 150}

    fill = {
        "lang": "id", "n_models": 3, "version": "2.0.0", "is_fav": False,
        "saved": False, "enabled": True, "has_bmkg": True, "compact": False,
        "favorites": user["favorites"], "user": user,
        "choices": [("A", "pick:0"), ("B", "pick:1")],
        "current": "m:home", "kind": "txt", "hour": 6, "idx": 0,
        "threshold": 60, "value": 5.0, "back": "m:notif", "unit": "c",
        "days": 7, "level": 1,
    }

    found: set[str] = set()
    for name, fn in inspect.getmembers(kb, inspect.isfunction):
        if name.startswith("_"):
            continue
        params = inspect.signature(fn).parameters
        if any(p not in fill for p in params):
            continue
        try:
            markup = fn(*[fill[p] for p in params])
        except Exception:  # noqa: BLE001 - keyboard butuh data lain
            continue
        rows = getattr(markup, "inline_keyboard", None)
        if rows is None and isinstance(markup, dict):
            rows = markup.get("inline_keyboard")
        for row in rows or []:
            for btn in row:
                data = getattr(btn, "callback_data", None)
                if isinstance(btn, dict):
                    data = btn.get("callback_data")
                if data:
                    found.add(data)
    return sorted(found)


class TestEveryButtonWorks:
    """Klik setiap tombol yang ada di keyboard, dengan pesan & lokasi tersimpan."""

    async def test_sweep(self, dp, bot, ctx, session):
        from texts import t

        # Siapkan lokasi supaya tombol kartu punya data.
        await feed(dp, bot, text_update("/cuaca Bandung"))

        failures: list[str] = []
        generic = {lg: t(lg, "err_generic") for lg in ("id", "en")}

        for i, data in enumerate(all_callback_data()):
            session.calls.clear()
            await feed(dp, bot, callback_update(data, update_id=1000 + i))
            lang = ctx.storage.get_user(USER_ID).get("lang") or "id"
            texts = sent_texts(session)
            if any(generic[lang] in x for x in texts):
                failures.append(f"{data}: err_generic")
            elif not (texts or session.methods("editMessageText")
                      or session.methods("answerCallbackQuery")):
                failures.append(f"{data}: tidak ada respons")

        assert not failures, "tombol gagal:\n" + "\n".join(failures)


class TestSchedulerRuntime:
    """Scheduler jalan otomatis tanpa interaksi user — jalur paling rawan error.

    Diuji dengan waktu & penyimpanan nyata, tapi tanpa jaringan (FakeService).
    """

    @pytest.fixture
    def sched(self, bot, ctx):
        from services.scheduler import NotificationScheduler

        return NotificationScheduler(bot, ctx)

    async def _enable_daily(self, ctx, hour: int, minute: int = 0):
        from core.timefmt import now_in

        local = now_in(ctx.storage.get_user(USER_ID).get("timezone") or "Asia/Jakarta")
        ctx.storage.update_user(
            USER_ID,
            daily_notify={
                "enabled": True, "hour": hour, "minute": minute,
                "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
                "timezone": "Asia/Jakarta", "last_sent_date": None,
            },
        )
        return local

    async def test_daily_job_sends_and_marks_sent(self, sched, ctx, session):
        local = await self._enable_daily(ctx, hour=6)
        # Supaya lolos jendela "sudah lewat jadwal", paksa jam sekarang.
        ctx.storage.update_user(
            USER_ID,
            daily_notify={
                "enabled": True, "hour": local.hour, "minute": local.minute,
                "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
                "timezone": "Asia/Jakarta", "last_sent_date": None,
            },
        )
        await sched.job_daily()

        sent = session.methods("sendMessage")
        assert sent, "ramalan harian tidak terkirim"
        assert ctx.storage.get_user(USER_ID)["daily_notify"]["last_sent_date"] is not None

    async def test_daily_job_is_idempotent_same_day(self, sched, ctx, session):
        local = await self._enable_daily(ctx, hour=6)
        ctx.storage.update_user(
            USER_ID,
            daily_notify={
                "enabled": True, "hour": local.hour, "minute": local.minute,
                "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
                "timezone": "Asia/Jakarta", "last_sent_date": None,
            },
        )
        await sched.job_daily()
        first = len(session.methods("sendMessage"))
        await sched.job_daily()
        assert len(session.methods("sendMessage")) == first, "kirim dobel di hari sama"

    async def test_daily_job_skips_outside_window(self, sched, ctx, session):
        local = await self._enable_daily(ctx, hour=0)
        # Jadwal 5 jam ke depan → di luar jendela toleransi 3 jam.
        ctx.storage.update_user(
            USER_ID,
            daily_notify={
                "enabled": True, "hour": (local.hour + 5) % 24, "minute": 0,
                "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
                "timezone": "Asia/Jakarta", "last_sent_date": None,
            },
        )
        await sched.job_daily()
        assert not session.methods("sendMessage"), "harus dilewati: di luar jendela"

    async def test_quake_job_baseline_then_new(self, sched, ctx, session):
        from core.models import Quake

        ctx.storage.update_user(
            USER_ID,
            quake_alert={"enabled": True, "min_magnitude": 3.0,
                         "radius_km": 1000, "last_alerted_id": None},
        )

        quakes = [
            Quake(id="q1", time_utc=datetime.now(timezone.utc).isoformat(),
                  time_local="", magnitude=5.0, depth_km=10.0, lat=-6.9,
                  lon=107.6, region="Jawa Barat", potential=""),
            Quake(id="q2", time_utc=datetime.now(timezone.utc).isoformat(),
                  time_local="", magnitude=6.1, depth_km=12.0, lat=-6.8,
                  lon=107.7, region="Jawa Barat", potential=""),
        ]

        async def latest():
            return quakes[0]

        async def recent(limit=10):
            return quakes

        ctx.service.bmkg.get_quake_latest = latest
        ctx.service.bmkg.get_quake_recent = recent

        # Baseline: tidak boleh kirim gempa lama.
        await sched.job_quake()
        assert not session.methods("sendMessage"), "gempa baseline tidak boleh dikirim"

        # Gempa baru → kirim.
        async def latest2():
            return quakes[1]

        ctx.service.bmkg.get_quake_latest = latest2
        await sched.job_quake()
        assert session.methods("sendMessage"), "gempa baru tidak dikirim"

    async def test_all_jobs_run_without_users(self, sched, session):
        """Tanpa user terdaftar, semua job harus langsung return tanpa error."""
        for job in (sched.job_daily, sched.job_quake, sched.job_nowcast,
                    sched.job_extreme, sched.job_aqi):
            await job()
        assert not session.methods("sendMessage")

    async def test_jobs_survive_provider_failure(self, sched, ctx, session):
        """Provider mati tidak boleh membuat job meledak."""
        await self._enable_daily(ctx, hour=6)
        ctx.storage.update_user(
            USER_ID,
            quake_alert={"enabled": True, "min_magnitude": 3.0,
                         "radius_km": 500, "last_alerted_id": None},
            nowcast_alert={"enabled": True, "threshold_pct": 60, "city": "Bandung",
                           "lat": -6.9, "lon": 107.6, "timezone": "Asia/Jakarta"},
            aqi_alert={"enabled": True, "threshold": 100, "city": "Bandung",
                       "lat": -6.9, "lon": 107.6, "timezone": "Asia/Jakarta"},
            extreme_alert={"enabled": True, "city": "Bandung", "lat": -6.9,
                           "lon": 107.6, "timezone": "Asia/Jakarta"},
        )

        async def boom(*_a, **_k):
            raise RuntimeError("provider mati")

        ctx.service.build_report = boom
        ctx.service.bmkg.get_quake_latest = boom
        ctx.service.bmkg.get_quake_recent = boom

        for job in (sched.job_daily, sched.job_quake, sched.job_nowcast,
                    sched.job_extreme, sched.job_aqi):
            await job()


class TestInlineRuntime:
    """Inline mode: @bot <kota> → hasil harus bisa dibuat tanpa meledak."""

    async def test_inline_empty_query_gives_hint(self, dp, bot, session):
        from aiogram.types import InlineQuery

        update = Update(
            update_id=50,
            inline_query=InlineQuery(
                id="iq1", from_user=user(), query="", offset="",
            ),
        )
        await feed(dp, bot, update)
        answers = session.methods("answerInlineQuery")
        assert answers, "inline query tidak dijawab"
        assert answers[-1]["results"], "hint inline kosong"

    async def test_inline_city_returns_article(self, dp, bot, session):
        from aiogram.types import InlineQuery

        update = Update(
            update_id=51,
            inline_query=InlineQuery(
                id="iq2", from_user=user(), query="Bandung", offset="",
            ),
        )
        await feed(dp, bot, update)
        answers = session.methods("answerInlineQuery")
        assert answers, "inline query tidak dijawab"
        results = answers[-1]["results"]
        assert results, "tidak ada hasil inline untuk Bandung"
        assert results[0]["type"] == "article"


def all_commands() -> list[str]:
    """Semua nama perintah dari decorator Command(...) di handlers/."""
    import pathlib
    import re

    cmds: set[str] = set()
    root = pathlib.Path(__file__).resolve().parent.parent / "handlers"
    for path in root.glob("*.py"):
        for m in re.finditer(r"Command\(([^)]*)\)", path.read_text(encoding="utf-8")):
            for part in m.group(1).split(","):
                name = part.strip().strip("\"'")
                if name and name.isascii():
                    cmds.add(name)
    return sorted(cmds)


class TestCommandSweep:
    """Setiap perintah yang terdaftar harus menjawab tanpa error."""

    async def test_every_command_responds(self, dp, bot, ctx, session, monkeypatch):
        from texts import t

        # Radar butuh jaringan; stub agar kegagalannya diuji, bukan koneksinya.
        async def no_radar(self, loc, *a, **k):
            return None

        from providers.radar import RadarProvider

        monkeypatch.setattr(RadarProvider, "build_radar_image", no_radar)

        # Beri lokasi tersimpan supaya perintah tanpa argumen punya konteks.
        await feed(dp, bot, text_update("/cuaca Bandung"))

        failures: list[str] = []
        generic = t("id", "err_generic")
        for i, cmd in enumerate(all_commands()):
            session.calls.clear()
            await feed(dp, bot, text_update(f"/{cmd}", update_id=2000 + i))
            texts = sent_texts(session)
            if any(generic in x for x in texts):
                failures.append(f"/{cmd}: err_generic")
            elif not texts:
                failures.append(f"/{cmd}: tidak ada balasan")

        assert not failures, "perintah gagal:\n" + "\n".join(failures)

    async def test_admin_commands_denied_for_regular_user(self, dp, bot, ctx, session):
        """/stats, /clearstats, /broadcast dengan ADMIN_IDS kosong → pesan error
        yang jelas, bukan diam-diam sukses."""
        from texts import t

        expected = t("id", "err_admin_not_configured")
        for i, cmd in enumerate(("/stats", "/clearstats", "/broadcast", "/broadcast hai")):
            session.calls.clear()
            await feed(dp, bot, text_update(cmd, update_id=3000 + i))
            texts = sent_texts(session)
            assert texts, f"{cmd} tidak dijawab"
            assert any(expected in x for x in texts), (
                f"{cmd}: harus minta ADMIN_IDS, dapat: {texts[0][:200]!r}"
            )

    async def test_unknown_command_does_not_crash(self, dp, bot, session):
        await feed(dp, bot, text_update("/tidakada", update_id=3100))
        assert sent_texts(session) or session.methods("answerCallbackQuery")


class TestStartupPath:
    """Jalur `bot.run()`: validate → logging → storage → dispatcher → scheduler.

    Bug startup (mis. direktori hilang, scheduler salah, command list invalid)
    tidak terlihat di tes handler. Di sini `run()` dijalankan sungguhan dengan
    sesi palsu yang langsung menghentikan polling.
    """

    async def test_run_boots_and_shuts_down_cleanly(self, tmp_path, monkeypatch):
        import asyncio

        import bot as bot_module

        # Arahkan semua I/O ke tmp
        import config

        monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
        monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
        monkeypatch.setattr(config, "LOG_DIR", tmp_path / "logs")
        monkeypatch.setattr(config, "USERS_FILE", tmp_path / "data" / "users.json")
        monkeypatch.setattr(config, "BOT_TOKEN", BOT_TOKEN)
        monkeypatch.setattr(config, "ADMIN_IDS", set())

        real_bot_cls = bot_module.Bot

        class StopSession(FakeSession):
            async def make_request(self, bot, method, timeout=None):
                result = await super().make_request(bot, method, timeout)
                if method.__api_method__ == "getMe":
                    return User(id=1, is_bot=True, first_name="WB", username="wb")
                if method.__api_method__ == "deleteWebhook":
                    # Hentikan polling segera setelah startup selesai.
                    asyncio.get_running_loop().call_later(0.05, _stop)
                return result

        stop_event_holder: dict[str, Any] = {}

        def _stop():
            ev = stop_event_holder.get("ev")
            if ev is not None:
                ev.set()

        def fake_bot(*args, **kwargs):
            kwargs["session"] = StopSession()
            return real_bot_cls(*args, **kwargs)

        monkeypatch.setattr(bot_module, "Bot", fake_bot)

        # Tangkap stop_event yang dibuat run()
        real_event = asyncio.Event

        def event_factory():
            ev = real_event()
            stop_event_holder["ev"] = ev
            return ev

        monkeypatch.setattr(bot_module.asyncio, "Event", event_factory)

        # Batasi waktu supaya tes tidak menggantung kalau shutdown macet
        await asyncio.wait_for(bot_module.run(), timeout=25)

    async def test_startup_failure_releases_resources(self, tmp_path, monkeypatch):
        """Regresi: token ditolak Telegram saat startup.

        Dulu `run()` membocorkan klien HTTP, storage, dan sesi aiohttp aiogram
        kalau `get_me()` gagal — log produksi dipenuhi "Unclosed client session"
        dan "Event loop is closed" yang menutupi pesan aslinya. Sekarang semua
        resource tetap ditutup dan error asli (Unauthorized) diteruskan.
        """
        import bot as bot_module
        import config
        from aiogram.exceptions import TelegramUnauthorizedError

        monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
        monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
        monkeypatch.setattr(config, "LOG_DIR", tmp_path / "logs")
        monkeypatch.setattr(config, "USERS_FILE", tmp_path / "data" / "users.json")
        monkeypatch.setattr(config, "BOT_TOKEN", BOT_TOKEN)
        monkeypatch.setattr(config, "ADMIN_IDS", set())

        real_bot_cls = bot_module.Bot
        closed: list[bool] = []

        class UnauthorizedSession(FakeSession):
            async def make_request(self, bot, method, timeout=None):
                if method.__api_method__ == "getMe":
                    raise TelegramUnauthorizedError(method=method, message="Unauthorized")
                return await super().make_request(bot, method, timeout)

            async def close(self):
                closed.append(True)
                await super().close()

        def fake_bot(*args, **kwargs):
            kwargs["session"] = UnauthorizedSession()
            return real_bot_cls(*args, **kwargs)

        monkeypatch.setattr(bot_module, "Bot", fake_bot)

        with pytest.raises(TelegramUnauthorizedError):
            await asyncio.wait_for(bot_module.run(), timeout=25)

        assert closed, "sesi bot harus ditutup walau startup gagal"

    async def test_validate_rejects_placeholder_token(self, monkeypatch):
        import config

        monkeypatch.setattr(config, "BOT_TOKEN", "PASTE_TOKEN_DISINI")
        with pytest.raises(RuntimeError) as exc:
            config.validate()
        assert "BOT_TOKEN" in str(exc.value)

    async def test_validate_accepts_real_token(self, tmp_path, monkeypatch):
        import config

        monkeypatch.setattr(config, "BOT_TOKEN", BOT_TOKEN)
        monkeypatch.setattr(config, "DATA_DIR", tmp_path / "d")
        monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "c")
        monkeypatch.setattr(config, "LOG_DIR", tmp_path / "l")
        config.validate()
        assert (tmp_path / "d").is_dir()
        assert (tmp_path / "c").is_dir()
        assert (tmp_path / "l").is_dir()


class TestMemoryBounds:
    """Bot jalan berhari-hari: cache di memori harus punya batas."""

    def test_report_cache_is_bounded(self, ctx):
        from tests.test_render_alerts import make_report

        report = make_report()
        loc = report.location
        for uid in range(700):
            ctx.put_report(uid, report, loc)
        assert len(ctx.report_cache) <= 500, len(ctx.report_cache)

    def test_pending_choices_is_bounded(self, ctx):
        for uid in range(700):
            ctx.put_choices(uid, {"0": {"name": "X"}})
        assert len(ctx.pending_choices) <= 500, len(ctx.pending_choices)

    def test_pop_choices_removes_entry(self, ctx):
        ctx.put_choices(1, {"0": {"name": "X"}})
        assert ctx.pop_choices(1) == {"0": {"name": "X"}}
        assert ctx.pop_choices(1) == {}
        assert 1 not in ctx.pending_choices


class TestStorageCorruption:
    """Storage harus selalu bisa dibuka — bot tidak boleh gagal start karena
    file user rusak/bentuknya aneh."""

    @pytest.mark.parametrize("content", [
        "{ bukan json",
        json.dumps({"users": [1, 2, 3]}),
        json.dumps({"users": {"1": None}}),
        json.dumps({"users": {"1": "teks"}}),
        json.dumps({"users": "x"}),
        json.dumps([1, 2, 3]),
        "null",
        "",
    ])
    def test_corrupt_storage_does_not_crash(self, tmp_path, content):
        from core.storage import JSONStorage

        path = tmp_path / "users.json"
        path.write_text(content, encoding="utf-8")
        storage = JSONStorage(path)          # tidak boleh raise
        user = storage.get_user(1)
        assert user["lang"] in ("id", "en")
        assert user["schema"] >= 1

    def test_backup_used_when_main_corrupt(self, tmp_path):
        from core.storage import JSONStorage

        path = tmp_path / "users.json"
        storage = JSONStorage(path)
        storage.update_user(222, lang="en")
        storage.flush()                     # menulis file + .bak

        path.write_text("{ rusak", encoding="utf-8")
        fresh = JSONStorage(path)
        assert fresh.get_user(222)["lang"] == "en"

    def test_old_schema_is_migrated(self, tmp_path):
        from core.storage import JSONStorage

        path = tmp_path / "users.json"
        path.write_text(json.dumps({"users": {
            "111": {"lang": "en", "last_city": "Bandung"},
        }}), encoding="utf-8")
        storage = JSONStorage(path)
        user = storage.get_user(111)
        assert user["lang"] == "en"
        assert "favorites" in user and "daily_notify" in user
        assert user["schema"] == 3


class TestRealUserSession:
    """Simulasi percakapan utuh: user baru → cek cuaca → favorit → atur notif
    → ganti bahasa → ekspor. Ini menangkap bug yang hanya muncul saat state
    berurutan (bukan per aksi terisolasi)."""

    async def test_full_journey(self, dp, bot, ctx, session):
        # 1. User baru
        await feed(dp, bot, text_update("/start", update_id=100))
        assert sent_texts(session), "start tidak menjawab"

        # 2. Cek cuaca
        session.calls.clear()
        await feed(dp, bot, text_update("/cuaca Bandung", update_id=101))
        assert ctx.storage.get_user(USER_ID)["last_city"] == "Bandung"

        # 3. Simpan favorit
        await feed(dp, bot, callback_update("w:fav", update_id=102))
        assert len(ctx.storage.get_user(USER_ID)["favorites"]) == 1

        # 4. Buka favorit
        session.calls.clear()
        await feed(dp, bot, callback_update("fav:0", update_id=103))
        assert sent_texts(session) or session.methods("editMessageText")

        # 5. Nyalakan notifikasi gempa + atur ambang
        await feed(dp, bot, callback_update("n:q", update_id=104))
        await feed(dp, bot, callback_update("n:q:mag:5.5", update_id=105))
        await feed(dp, bot, callback_update("n:q:rad:300", update_id=106))
        q = ctx.storage.get_user(USER_ID)["quake_alert"]
        assert q["enabled"] and q["min_magnitude"] == 5.5 and q["radius_km"] == 300

        # 6. Nyalakan ramalan harian & pilih kota
        await feed(dp, bot, callback_update("n:d", update_id=107))
        await feed(dp, bot, callback_update("n:d:h:7", update_id=108))
        d = ctx.storage.get_user(USER_ID)["daily_notify"]
        assert d["enabled"] and d["hour"] == 7

        # 7. Ganti bahasa ke EN — semua UI berikutnya harus bahasa Inggris
        await feed(dp, bot, callback_update("s:l:en", update_id=109))
        assert ctx.storage.get_user(USER_ID)["lang"] == "en"
        session.calls.clear()
        await feed(dp, bot, callback_update("m:notif", update_id=110))
        notif_text = " ".join(sent_texts(session))
        assert "Daily" in notif_text or "Earthquake" in notif_text, notif_text[:300]

        # 8. Ganti unit
        await feed(dp, bot, callback_update("s:u:f", update_id=111))
        assert ctx.storage.get_user(USER_ID)["unit"] == "f"

        # 9. Ekspor (harus tetap jalan setelah semua perubahan)
        session.calls.clear()
        await feed(dp, bot, callback_update("ex:json", update_id=112))
        assert session.methods("sendDocument"), "ekspor JSON gagal"

        # 10. Hapus favorit
        await feed(dp, bot, callback_update("favdel:0", update_id=113))
        assert ctx.storage.get_user(USER_ID)["favorites"] == []

        # 11. Reset pengaturan
        await feed(dp, bot, callback_update("s:reset", update_id=114))
        await feed(dp, bot, callback_update("s:reset:yes", update_id=115))
        user = ctx.storage.get_user(USER_ID)
        assert user["lang"] == "id", "reset tidak mengembalikan bahasa"

    async def test_ambiguous_city_choice_flow(self, dp, bot, ctx, session):
        """Nama kota ambigu → tampilkan pilihan → user memilih."""
        from core.models import Location

        async def resolve(query, lang="id"):
            main = Location(query=query, name="Bandung", lat=-6.9175, lon=107.6191,
                            timezone="Asia/Jakarta", adm4="32.04.05.2001")
            alt = Location(query=query, name="Bandung Barat", lat=-6.85, lon=107.48,
                           timezone="Asia/Jakarta")
            return main, [alt]

        ctx.service.resolve = resolve

        session.calls.clear()
        await feed(dp, bot, text_update("/cuaca bandung", update_id=200))
        texts = " ".join(sent_texts(session)).lower()
        assert "bandung" in texts

        # Ada kandidat tersimpan
        assert ctx.pending_choices, "kandidat pilihan tidak disimpan"

        session.calls.clear()
        await feed(dp, bot, callback_update("pick:1", update_id=201))
        texts = " ".join(sent_texts(session)).lower()
        assert "bandung" in texts, "kartu kandidat tidak tampil"
        assert not ctx.pending_choices, "kandidat tidak dibersihkan"

    async def test_retry_after_provider_failure(self, dp, bot, ctx, session):
        """Provider gagal sekali → user klik refresh → harus berhasil."""
        real = ctx.service.build_report
        calls = {"n": 0}

        async def flaky(loc, lang="id", **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                from tests.test_render_alerts import make_report
                rep = make_report()
                rep.current = None
                rep.daily = []
                return rep
            return await real(loc, lang, **kw)

        ctx.service.build_report = flaky

        session.calls.clear()
        await feed(dp, bot, text_update("/cuaca Bandung", update_id=300))
        first = " ".join(sent_texts(session))
        assert first, "tidak ada respons"

        session.calls.clear()
        await feed(dp, bot, callback_update("w:refresh", update_id=301))
        assert sent_texts(session) or session.methods("editMessageText"), "refresh kosong"
