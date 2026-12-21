# -*- coding: utf-8 -*-
"""Tes scheduler notifikasi dengan dependency palsu (tanpa bot/jaringan).

Yang diuji adalah aturan yang dulu bug di v1:
  - Ramalan harian: toleransi jendela 3 jam + dedup `last_sent_date`.
  - Gempa: baseline saat boot, dedup `last_alerted_id`, cooldown, filter radius/mag.
  - Nowcast: dedup per event (`last_key`) dan cooldown.
  - Ekstrem: hanya alert berat, cooldown.
  - AQI: ambang + cooldown.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from core.models import AirQuality, Current, Hour, Location, Quake, WeatherReport
from core.storage import JSONStorage
from services import scheduler as sched_mod
from services.alerts import compute_alerts
from services.scheduler import NotificationScheduler

TZ_LOC = Location(
    query="Bandung", name="Bandung", lat=-6.9175, lon=107.6191,
    timezone="Asia/Jakarta", country="ID", admin1="Jawa Barat",
    adm4="32.04.05.2001",
)


class FakeBot:
    def __init__(self, fail_for: set[int] | None = None):
        self.sent: list[tuple[int, str]] = []
        self.fail_for = fail_for or set()

    async def send_message(self, user_id, text, **kw):
        if user_id in self.fail_for:
            raise RuntimeError("Forbidden: bot was blocked by the user")
        self.sent.append((user_id, text))
        return SimpleNamespace(message_id=len(self.sent))


def loc_from_cfg(cfg: dict) -> Location:
    return Location(
        query=cfg.get("city") or "Bandung", name=cfg.get("city") or "Bandung",
        lat=float(cfg.get("lat", -6.9175)), lon=float(cfg.get("lon", 107.6191)),
        timezone=cfg.get("timezone") or "Asia/Jakarta",
    )


class FakeCtx:
    def __init__(self, storage: JSONStorage):
        self.storage = storage
        self.report: WeatherReport | None = None
        self.nowcast: list[Hour] = []
        self.air: AirQuality | None = None
        self.quake: Quake | None = None
        self.report_calls = 0
        self.throw_quakes = False
        ctx = self

        class _Bmkg:
            async def get_quake_latest(self):
                if ctx.throw_quakes:
                    raise RuntimeError("down")
                return ctx.quake

        class _OpenMeteo:
            async def get_nowcast(self, loc):
                return list(ctx.nowcast)

            async def get_air(self, loc):
                return ctx.air

        self.service = SimpleNamespace(bmkg=_Bmkg(), openmeteo=_OpenMeteo())

    async def build_report(self, loc, lang, *, marine=True, flood=True, quakes=True):
        self.report_calls += 1
        if self.report is not None:
            return self.report
        return WeatherReport(location=loc)


@pytest.fixture
def storage(tmp_path):
    st = JSONStorage(tmp_path / "users.json", flush_interval=0.05)
    yield st
    st.flush()


@pytest.fixture
def env(storage):
    bot = FakeBot()
    ctx = FakeCtx(storage)
    s = NotificationScheduler(bot, ctx)
    return s, bot, ctx, storage


def add_user(storage, uid=1, **fields):
    storage.update_user(uid, **fields)


def freeze_now(monkeypatch, fixed_utc: datetime):
    """Ganti datetime.now() di modul scheduler dengan waktu bebas."""
    real = sched_mod.datetime

    class _Now(real):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return fixed_utc.replace(tzinfo=None)
            return fixed_utc.astimezone(tz)

    monkeypatch.setattr(sched_mod, "datetime", _Now)


# -------------------------------------------------------------------- harian --
class TestDailyJob:
    async def test_sends_when_due_and_records_date(self, env, monkeypatch):
        s, bot, ctx, storage = env
        # 2026-12-20 06:05 WIB == 2026-12-19 23:05 UTC
        freeze_now(monkeypatch, datetime(2026, 12, 19, 23, 5, tzinfo=timezone.utc))
        add_user(storage, 1, daily_notify={
            "enabled": True, "hour": 6, "minute": 0,
            "city": "Bandung", "lat": -6.9175, "lon": 107.6191, "timezone": "Asia/Jakarta",
        })
        await s.job_daily()
        assert len(bot.sent) == 1
        assert storage.get_user(1)["daily_notify"]["last_sent_date"] == "2026-12-20"

    async def test_dedup_same_day(self, env, monkeypatch):
        s, bot, ctx, storage = env
        freeze_now(monkeypatch, datetime(2026, 12, 19, 23, 5, tzinfo=timezone.utc))
        add_user(storage, 1, daily_notify={
            "enabled": True, "hour": 6, "minute": 0,
            "city": "Bandung", "lat": -6.9175, "lon": 107.6191, "timezone": "Asia/Jakarta",
            "last_sent_date": "2026-12-20",
        })
        await s.job_daily()
        assert bot.sent == []

    async def test_mark_uses_frozen_instant_not_system_clock(self, env, monkeypatch):
        """Regresi: tanggal penanda harus berasal dari instan yang sama dengan
        pengecekan jadwal, bukan jam sistem yang dibaca ulang.

        Dulu `last_sent_date` dihitung dengan `now_in()` yang memanggil
        `datetime.now()` lagi — tidak ter-freeze dan bisa berbeda (mis. job
        mulai 23:59 lalu lewat tengah malam). Akibatnya notifikasi hari itu
        ditandai untuk tanggal berikutnya dan terlewat.
        """
        s, bot, ctx, storage = env
        # 23:59 WIB tanggal 20 Desember == 16:59 UTC tanggal 20.
        freeze_now(monkeypatch, datetime(2026, 12, 20, 16, 59, tzinfo=timezone.utc))
        add_user(storage, 1, daily_notify={
            "enabled": True, "hour": 23, "minute": 0,
            "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
            "timezone": "Asia/Jakarta",
        })

        await s.job_daily()
        assert len(bot.sent) == 1
        # WAJIB tanggal dari waktu yang di-freeze (20), bukan tanggal asli
        # mesin yang menjalankan tes.
        assert storage.get_user(1)["daily_notify"]["last_sent_date"] == "2026-12-20"

    async def test_dedup_uses_frozen_date(self, env, monkeypatch):
        """Pasangan tes di atas: sudah ditandai tanggal 20 (frozen) → tidak
        kirim lagi pada instan yang sama."""
        s, bot, ctx, storage = env
        freeze_now(monkeypatch, datetime(2026, 12, 20, 16, 59, tzinfo=timezone.utc))
        add_user(storage, 1, daily_notify={
            "enabled": True, "hour": 23, "minute": 0,
            "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
            "timezone": "Asia/Jakarta", "last_sent_date": "2026-12-20",
        })
        await s.job_daily()
        assert bot.sent == []

    async def test_late_tick_still_sent_within_window(self, env, monkeypatch):
        """Tick meleset 2 jam tetap dikirim (dulu '==' melewatkannya)."""
        s, bot, ctx, storage = env
        freeze_now(monkeypatch, datetime(2026, 12, 20, 1, 0, tzinfo=timezone.utc))  # 08:00 WIB
        add_user(storage, 1, daily_notify={
            "enabled": True, "hour": 6, "minute": 0,
            "city": "Bandung", "lat": -6.9175, "lon": 107.6191, "timezone": "Asia/Jakarta",
        })
        await s.job_daily()
        assert len(bot.sent) == 1

    async def test_too_late_not_sent(self, env, monkeypatch):
        s, bot, ctx, storage = env
        freeze_now(monkeypatch, datetime(2026, 12, 20, 4, 0, tzinfo=timezone.utc))  # 11:00 WIB
        add_user(storage, 1, daily_notify={
            "enabled": True, "hour": 6, "minute": 0,
            "city": "Bandung", "lat": -6.9175, "lon": 107.6191, "timezone": "Asia/Jakarta",
        })
        await s.job_daily()
        assert bot.sent == []

    async def test_before_schedule_not_sent(self, env, monkeypatch):
        s, bot, ctx, storage = env
        freeze_now(monkeypatch, datetime(2026, 12, 19, 21, 0, tzinfo=timezone.utc))  # 04:00 WIB
        add_user(storage, 1, daily_notify={
            "enabled": True, "hour": 6, "minute": 0,
            "city": "Bandung", "lat": -6.9175, "lon": 107.6191, "timezone": "Asia/Jakarta",
        })
        await s.job_daily()
        assert bot.sent == []

    async def test_grouped_fetch_per_location(self, env, monkeypatch):
        s, bot, ctx, storage = env
        freeze_now(monkeypatch, datetime(2026, 12, 19, 23, 5, tzinfo=timezone.utc))
        for uid in (1, 2, 3):
            add_user(storage, uid, daily_notify={
                "enabled": True, "hour": 6, "minute": 0,
                "city": "Bandung", "lat": -6.9175, "lon": 107.6191, "timezone": "Asia/Jakarta",
            })
        await s.job_daily()
        assert ctx.report_calls == 1
        assert len(bot.sent) == 3

    async def test_blocked_user_marked(self, env, monkeypatch):
        s, bot, ctx, storage = env
        bot.fail_for = {1}
        freeze_now(monkeypatch, datetime(2026, 12, 19, 23, 5, tzinfo=timezone.utc))
        add_user(storage, 1, daily_notify={
            "enabled": True, "hour": 6, "minute": 0,
            "city": "Bandung", "lat": -6.9175, "lon": 107.6191, "timezone": "Asia/Jakarta",
        })
        await s.job_daily()
        assert storage.get_user(1)["blocked"] is True
        assert storage.get_user(1)["daily_notify"].get("last_sent_date") is None

    async def test_no_users_is_noop(self, env):
        s, bot, ctx, storage = env
        await s.job_daily()
        assert bot.sent == [] and ctx.report_calls == 0


# --------------------------------------------------------------------- gempa --
def fresh_quake(qid="q-new", mag=5.4, minutes_ago=5,
                lat=-7.5, lon=107.2) -> Quake:
    t = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return Quake(id=qid, time_utc=t.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                 magnitude=mag, depth_km=10.0, lat=lat, lon=lon, region="Jawa Barat")


class TestQuakeJob:
    async def test_baseline_does_not_alert(self, env):
        s, bot, ctx, storage = env
        ctx.quake = fresh_quake()
        add_user(storage, 1, quake_alert={"enabled": True})
        await s.job_quake()
        assert bot.sent == []
        assert s._last_global_quake_id == "q-new"

    async def test_new_quake_after_baseline_alerts(self, env):
        s, bot, ctx, storage = env
        ctx.quake = fresh_quake("q1")
        add_user(storage, 1, quake_alert={
            "enabled": True, "min_magnitude": 4.5, "radius_km": 300,
            "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
        })
        await s.job_quake()          # baseline
        ctx.quake = fresh_quake("q2", mag=5.9)
        await s.job_quake()
        assert len(bot.sent) == 1
        assert "5.9" in bot.sent[0][1]
        assert storage.get_user(1)["quake_alert"]["last_alerted_id"] == "q2"

    async def test_same_quake_not_repeated(self, env):
        s, bot, ctx, storage = env
        ctx.quake = fresh_quake("q1")
        add_user(storage, 1, quake_alert={"enabled": True, "city": "Bandung",
                                          "lat": -6.9175, "lon": 107.6191})
        await s.job_quake()
        ctx.quake = fresh_quake("q2", mag=5.9)
        await s.job_quake()
        await s.job_quake()
        assert len(bot.sent) == 1

    async def test_min_magnitude_filter(self, env):
        s, bot, ctx, storage = env
        ctx.quake = fresh_quake("q1")
        add_user(storage, 1, quake_alert={
            "enabled": True, "min_magnitude": 6.0, "radius_km": 300,
            "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
        })
        await s.job_quake()
        ctx.quake = fresh_quake("q2", mag=5.0)
        await s.job_quake()
        assert bot.sent == []

    async def test_radius_filter(self, env):
        s, bot, ctx, storage = env
        ctx.quake = fresh_quake("q1")
        add_user(storage, 1, quake_alert={
            "enabled": True, "min_magnitude": 4.0, "radius_km": 100,
            "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
        })
        await s.job_quake()
        # gempa di Papua → jauh dari Bandung
        ctx.quake = fresh_quake("q2", mag=6.2, lat=-2.5, lon=138.0)
        await s.job_quake()
        assert bot.sent == []

    async def test_old_quake_ignored(self, env):
        s, bot, ctx, storage = env
        ctx.quake = fresh_quake("q1")
        add_user(storage, 1, quake_alert={
            "enabled": True, "min_magnitude": 4.0, "radius_km": 500,
            "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
        })
        await s.job_quake()
        ctx.quake = fresh_quake("q2", mag=6.0, minutes_ago=120)
        await s.job_quake()
        assert bot.sent == []

    async def test_fetch_failure_no_crash(self, env):
        s, bot, ctx, storage = env
        ctx.throw_quakes = True
        add_user(storage, 1, quake_alert={"enabled": True})
        await s.job_quake()
        assert bot.sent == []

    async def test_age_seconds_helper(self):
        q_old = Quake(id="x", time_utc="2020-01-01T00:00:00+00:00")
        q_none = Quake(id="y", time_utc="")
        assert NotificationScheduler._quake_age_seconds(q_old) > 60 * 60
        assert NotificationScheduler._quake_age_seconds(q_none) is None


# ------------------------------------------------------------------- nowcast --
def rainy_nowcast(prob=80.0, minutes_ahead=30.0, key_hour=22):
    base = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=7)))
    start = base.replace(hour=key_hour, minute=0, second=0, microsecond=0)
    return [Hour(time=start, temp_c=24.0, code=61, precip_prob=prob, precip_mm=2.5)]


class TestNowcastJob:
    async def test_alerts_and_sets_last_key(self, env, monkeypatch):
        s, bot, ctx, storage = env
        ctx.nowcast = rainy_nowcast()
        add_user(storage, 1, nowcast_alert={
            "enabled": True, "threshold_pct": 60, "city": "Bandung",
            "lat": -6.9175, "lon": 107.6191, "timezone": "Asia/Jakarta",
        })
        await s.job_nowcast()
        assert len(bot.sent) == 1
        cfg = storage.get_user(1)["nowcast_alert"]
        assert cfg["last_key"]
        assert cfg["last_sent_at"] is not None

    async def test_dedup_same_event(self, env):
        s, bot, ctx, storage = env
        ctx.nowcast = rainy_nowcast()
        add_user(storage, 1, nowcast_alert={
            "enabled": True, "threshold_pct": 60, "city": "Bandung",
            "lat": -6.9175, "lon": 107.6191, "timezone": "Asia/Jakarta",
        })
        await s.job_nowcast()
        await s.job_nowcast()
        assert len(bot.sent) == 1

    async def test_threshold_filter(self, env):
        s, bot, ctx, storage = env
        ctx.nowcast = rainy_nowcast(prob=50.0)
        add_user(storage, 1, nowcast_alert={
            "enabled": True, "threshold_pct": 60, "city": "Bandung",
            "lat": -6.9175, "lon": 107.6191, "timezone": "Asia/Jakarta",
        })
        await s.job_nowcast()
        assert bot.sent == []

    async def test_cooldown_blocks_new_event(self, env):
        s, bot, ctx, storage = env
        ctx.nowcast = rainy_nowcast()
        add_user(storage, 1, nowcast_alert={
            "enabled": True, "threshold_pct": 60, "city": "Bandung",
            "lat": -6.9175, "lon": 107.6191, "timezone": "Asia/Jakarta",
            "last_sent_at": __import__("time").time(),
        })
        await s.job_nowcast()
        assert bot.sent == []

    async def test_no_rain_no_alert(self, env):
        s, bot, ctx, storage = env
        ctx.nowcast = [Hour(time=datetime.now(timezone.utc),
                            temp_c=25.0, code=2, precip_prob=5.0, precip_mm=0.0)]
        add_user(storage, 1, nowcast_alert={"enabled": True, "city": "Bandung",
                                           "lat": -6.9175, "lon": 107.6191})
        await s.job_nowcast()
        assert bot.sent == []


# ------------------------------------------------------------------- ekstrem --
class TestExtremeJob:
    def _hot_report(self, temp_c=37.0):
        r = WeatherReport(location=TZ_LOC, current=Current(temp_c=temp_c, code=2))
        r.alerts = compute_alerts(r, "id")
        return r

    async def test_severe_alert_sends(self, env):
        s, bot, ctx, storage = env
        ctx.report = self._hot_report(37.0)
        add_user(storage, 1, extreme_alert={
            "enabled": True, "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
        })
        await s.job_extreme()
        assert len(bot.sent) == 1
        assert storage.get_user(1)["extreme_alert"]["last_sent_at"] is not None

    async def test_calm_report_not_sent(self, env):
        s, bot, ctx, storage = env
        ctx.report = self._hot_report(26.0)
        add_user(storage, 1, extreme_alert={
            "enabled": True, "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
        })
        await s.job_extreme()
        assert bot.sent == []

    async def test_cooldown(self, env):
        s, bot, ctx, storage = env
        ctx.report = self._hot_report(37.0)
        add_user(storage, 1, extreme_alert={
            "enabled": True, "city": "Bandung", "lat": -6.9175, "lon": 107.6191,
            "last_sent_at": __import__("time").time(),
        })
        await s.job_extreme()
        assert bot.sent == []


# ----------------------------------------------------------------------- aqi --
class TestAqiJob:
    async def test_high_aqi_sends(self, env):
        s, bot, ctx, storage = env
        ctx.air = AirQuality(us_aqi=180.0, pm2_5=120.0)
        add_user(storage, 1, aqi_alert={
            "enabled": True, "threshold": 150, "city": "Bandung",
            "lat": -6.9175, "lon": 107.6191,
        })
        await s.job_aqi()
        assert len(bot.sent) == 1
        assert storage.get_user(1)["aqi_alert"]["last_sent_at"] is not None

    async def test_below_threshold(self, env):
        s, bot, ctx, storage = env
        ctx.air = AirQuality(us_aqi=80.0)
        add_user(storage, 1, aqi_alert={"enabled": True, "threshold": 150,
                                       "city": "Bandung", "lat": -6.9175, "lon": 107.6191})
        await s.job_aqi()
        assert bot.sent == []

    async def test_cooldown(self, env):
        s, bot, ctx, storage = env
        ctx.air = AirQuality(us_aqi=200.0)
        add_user(storage, 1, aqi_alert={
            "enabled": True, "threshold": 150, "city": "Bandung",
            "lat": -6.9175, "lon": 107.6191,
            "last_sent_at": __import__("time").time(),
        })
        await s.job_aqi()
        assert bot.sent == []

    async def test_null_aqi_ignored(self, env):
        s, bot, ctx, storage = env
        ctx.air = AirQuality(us_aqi=None)
        add_user(storage, 1, aqi_alert={"enabled": True, "threshold": 100,
                                       "city": "Bandung", "lat": -6.9175, "lon": 107.6191})
        await s.job_aqi()
        assert bot.sent == []


# ----------------------------------------------------------------- scheduler --
class TestSchedulerLifecycle:
    async def test_start_registers_five_jobs(self, env):
        s, bot, ctx, storage = env
        s.start()
        try:
            ids = {job.id for job in s.scheduler.get_jobs()}
            assert ids == {"wb_daily", "wb_quake", "wb_nowcast", "wb_extreme", "wb_aqi"}
        finally:
            s.shutdown()

    async def test_start_idempotent(self, env):
        s, bot, ctx, storage = env
        s.start()
        s.start()
        try:
            assert len(s.scheduler.get_jobs()) == 5
        finally:
            s.shutdown()

    async def test_shutdown_safe_when_not_started(self, env):
        s, bot, ctx, storage = env
        s.shutdown()  # tidak boleh raise


class TestSeverityClassifier:
    @pytest.mark.parametrize("title,expected", [
        ("🌡️ Suhu ekstrem 37°C", True),
        ("⛈️ Badai petir", True),
        ("🌊 Gelombang tinggi 3.2 m", True),
        ("🌍 Gempa M5.5 dalam 80 km", True),
        ("⏱️ Hujan mulai 21:00", False),
        ("⏱️ Rain starting 21:00", False),
        ("🌫️ Udara tidak sehat (AQI 180)", False),
    ])
    def test_titles(self, title, expected):
        from services.scheduler import _is_severe_alert
        assert _is_severe_alert(title) is expected
