# -*- coding: utf-8 -*-
"""Tes renderer + alert engine + ekspor pada laporan sintetis (tanpa jaringan)."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone

import pytest

from core.models import (
    AirQuality, BmkgForecast, Consensus, Current, Day, Flood, Hour, Location,
    Marine, ModelForecast, Quake, WeatherReport,
)
from services.alerts import compute_alerts
from services.exporter import export_csv, export_json, export_txt
from services.render import (
    quake_potential, render_alert_banner, render_compare, render_forecast,
    render_flood, render_marine, render_nowcast, render_quakes,
    render_weather_card,
)

TZ = timezone(timedelta(hours=7))


def make_report(now: datetime | None = None) -> WeatherReport:
    now = now or datetime(2026, 12, 20, 19, 0, tzinfo=TZ)
    loc = Location(query="Bandung", name="Bandung", lat=-6.9175, lon=107.6191,
                   timezone="Asia/Jakarta", country="ID", admin1="Jawa Barat",
                   adm4="32.04.05.2001")
    hourly = [
        Hour(
            time=now + timedelta(hours=i),
            temp_c=24.0 + (i % 6) * 0.5,
            feels_c=26.0,
            code=3 if i % 3 else 61,
            precip_prob=20.0 + i * 2,
            precip_mm=0.4 if i % 3 else 2.2,
            wind_kmh=8.0 + i * 0.3,
            wind_dir=120.0,
            gust_kmh=18.0,
            humidity=80.0,
            uv=0.0 if i > 8 else 6.0,
            visibility_m=9000.0,
            cloud_pct=70.0,
        )
        for i in range(48)
    ]
    daily = [
        Day(date=(now + timedelta(days=i)).date().isoformat(), code=61 if i % 2 else 3,
            tmax_c=30.0 - i * 0.3, tmin_c=22.0 - i * 0.2,
            sunrise="2026-12-20T05:40", sunset="2026-12-20T18:05",
            uv_max=9.0, precip_sum=4.5, precip_prob_max=80.0,
            wind_max=20.0, gust_max=32.0, daylight_s=12.3 * 3600)
        for i in range(7)
    ]
    con = Consensus(
        models=[f"m{i}" for i in range(9)],
        temp_now_spread_c=1.8, temp_agreement_pct=78, temp_median_c=24.1,
        temp_min_c=23.0, temp_max_c=24.8, rain_prob_pct=65,
        rain_confidence_pct=70, rain_mm_median=0.8, wind_median_kmh=9.0,
        per_model=[
            {"model": "ecmwf_ifs025", "label": "ECMWF IFS", "temp_c": 24.0,
             "code": 61, "precip_prob": 60.0, "wind_kmh": 8.0},
            {"model": "gfs_seamless", "label": "NOAA GFS", "temp_c": 24.6,
             "code": 3, "precip_prob": 70.0, "wind_kmh": 10.0},
        ],
    )
    report = WeatherReport(
        location=loc,
        current=Current(
            time="2026-12-20T19:00", temp_c=24.0, feels_c=26.0, humidity=85.0,
            code=3, is_day=False, wind_kmh=9.0, wind_dir=120.0, gust_kmh=20.0,
            pressure_hpa=1008.0, cloud_pct=80.0, precip_mm=0.0, visibility_m=8000.0,
            dewpoint_c=21.5, uv=0.0, source="Open-Meteo",
        ),
        hourly=hourly, daily=daily, consensus=con,
        air=AirQuality(time="2026-12-20T19:00", us_aqi=82.0, eu_aqi=45.0,
                       pm2_5=18.0, pm10=30.0, co=210.0, no2=12.0, so2=4.0,
                       o3=60.0, uv=5.0,
                       hourly=[{"time": f"2026-12-20T{19 + k:02d}:00", "us_aqi": 80 + k}
                               for k in range(6)]),
        bmkg=BmkgForecast(
            adm4="32.04.05.2001", village="Cibeunying", city="Kabupaten Bandung",
            province="Jawa Barat",
            days=[[{"datetime": "2026-12-20T19:00", "t": 24.0, "humidity": 80.0,
                    "code": 3, "desc": "Berawan", "wind_kmh": 8.0, "wind_dir": 120.0}]],
        ),
        marine=Marine(wave_height_m=1.4, wave_dir=210.0, wave_period_s=8.0,
                      swell_height_m=1.1, sst_c=29.1),
        flood=Flood(dates=["2026-12-20", "2026-12-21", "2026-12-22"],
                    discharge=[120.0, 160.0, 210.0], trend_pct=75.0),
        quakes=[Quake(id="q1", time_utc="2026-12-20T10:00:00+00:00",
                      time_local="20 Des 2026 17:00", magnitude=5.1, depth_km=10.0,
                      lat=-7.5, lon=107.2, region="Jawa Barat",
                      potential="Tidak berpotensi tsunami", felt="III Bandung",
                      distance_km=85.0)],
        nowcast=[Hour(time=now + timedelta(minutes=30), temp_c=24.0, code=61,
                      precip_prob=75.0, precip_mm=1.2)],
        models=[ModelForecast(model="ecmwf_ifs025", current=Current(temp_c=24.0),
                              hourly=hourly[:12])],
        sunrise="2026-12-20T05:40", sunset="2026-12-20T18:05",
        daylight_s=12.3 * 3600, moon_phase="🌖",
        sources_used=["Open-Meteo", "9 model", "BMKG", "USGS"],
        sources_failed=[], stale=False,
        generated_at=now,
    )
    report.alerts = compute_alerts(report, "id")
    return report


LANGS = ["id", "en"]


class TestCard:
    @pytest.mark.parametrize("lang", LANGS)
    @pytest.mark.parametrize("unit", ["c", "f"])
    def test_render_all_basic(self, lang, unit):
        r = make_report()
        text = render_weather_card(r, lang, unit)
        assert 0 < len(text) <= 4096
        assert "<b>" in text
        assert "Bandung" in text

    @pytest.mark.parametrize("lang", LANGS)
    def test_compact_mode(self, lang):
        r = make_report()
        full = render_weather_card(r, lang)
        compact = render_weather_card(r, lang, compact=True)
        assert len(compact) < len(full)

    @pytest.mark.parametrize("lang", LANGS)
    def test_html_escapes_dangerous_name(self, lang):
        r = make_report()
        r.location.name = "Bandung <script> & co"
        r.quakes[0].region = "A & B <b>"
        text = render_weather_card(r, lang)
        assert "<script>" not in text
        assert "&lt;script&gt;" in text

    @pytest.mark.parametrize("lang", LANGS)
    def test_empty_report_does_not_crash(self, lang):
        r = WeatherReport(location=make_report().location)
        text = render_weather_card(r, lang)
        assert len(text) <= 4096

    @pytest.mark.parametrize("lang", LANGS)
    def test_stale_note(self, lang):
        r = make_report()
        r.stale = True
        assert "cache" in render_weather_card(r, lang).lower()

    @pytest.mark.parametrize("lang", LANGS)
    def test_failed_sources_note(self, lang):
        r = make_report()
        r.sources_failed = ["USGS"]
        assert "USGS" in render_weather_card(r, lang)

    def test_english_card_has_no_indonesian_ui_words(self):
        r = make_report()
        text = render_weather_card(r, "en")
        for word in ("Sumber:", "Kualitas Udara", "Kembali", "Kelembapan"):
            assert word not in text

    def test_long_city_clamped(self):
        r = make_report()
        r.location.name = "X" * 300
        text = render_weather_card(r, "id")
        assert len(text) <= 4096

    def test_potensi_gempa_english_no_indonesian(self):
        r = make_report()
        text = render_weather_card(r, "en")
        assert "Tidak berpotensi" not in text

    def test_quake_potential_helper(self):
        q_ok = Quake(id="a", time_utc="", tsunami=False, potential="Tidak berpotensi tsunami")
        q_tsu = Quake(id="b", time_utc="", tsunami=True, potential="Berpotensi tsunami")
        q_none = Quake(id="c", time_utc="", potential="")
        assert quake_potential(q_ok, "id") == "Tidak berpotensi tsunami"
        assert quake_potential(q_ok, "en") == "No tsunami potential"
        assert quake_potential(q_tsu, "en") == "Tsunami potential"
        assert quake_potential(q_tsu, "id") == "Berpotensi tsunami"
        assert quake_potential(q_none, "en") == "–"
        assert quake_potential(None, "en") == "–"

    def test_gempa_jauh_label_bukan_terdekat(self):
        r = make_report()
        r.quakes = [Quake(id="far", time_utc="2026-12-20T10:00:00+00:00",
                          magnitude=5.5, depth_km=30.0, lat=1.0, lon=120.0,
                          region="Sulawesi", distance_km=1500.0)]
        text = render_weather_card(r, "id")
        assert "Gempa terdekat" not in text
        assert "Gempa terbaru" in text


class TestForecastAndOthers:
    @pytest.mark.parametrize("lang", LANGS)
    def test_forecast(self, lang):
        text = render_forecast(make_report(), lang, "c")
        assert 0 < len(text) <= 4096
        assert "Bandung" in text

    @pytest.mark.parametrize("lang", LANGS)
    def test_compare(self, lang):
        text = render_compare(make_report(), lang, "c")
        assert "ECMWF IFS" in text
        assert "NOAA GFS" in text

    def test_compare_without_consensus(self):
        r = make_report()
        r.consensus = None
        assert len(render_compare(r, "id")) <= 4096

    @pytest.mark.parametrize("lang", LANGS)
    def test_nowcast(self, lang):
        text = render_nowcast(make_report(), lang, "c")
        assert "Bandung" in text

    def test_nowcast_empty(self):
        r = make_report()
        r.nowcast = []
        assert len(render_nowcast(r, "id")) <= 4096

    @pytest.mark.parametrize("lang", LANGS)
    def test_alert_banner(self, lang):
        r = make_report()
        text = render_alert_banner(r, lang)
        assert len(text) > 10

    def test_alert_banner_empty(self):
        r = make_report()
        r.alerts = []
        for lang in LANGS:
            assert len(render_alert_banner(r, lang)) > 5

    @pytest.mark.parametrize("lang", LANGS)
    def test_quakes(self, lang):
        r = make_report()
        text = render_quakes(r, lang, latest=r.quakes[0], recent=r.quakes,
                             felt=r.quakes, loc=r.location)
        assert "5.1" in text

    def test_quakes_empty(self):
        assert len(render_quakes(None, "id")) > 5


class TestMarineFlood:
    @pytest.mark.parametrize("lang", LANGS)
    def test_marine(self, lang):
        text = render_marine(make_report(), lang)
        assert "1.4" in text and "29.1" in text

    @pytest.mark.parametrize("lang", LANGS)
    def test_marine_none(self, lang):
        r = make_report()
        r.marine = None
        assert len(render_marine(r, lang)) > 5

    def test_marine_sst_only_still_useful(self):
        r = make_report()
        r.marine = Marine(sst_c=30.5)
        text = render_marine(r, "id")
        assert "30.5" in text
        assert "tidak tersedia" not in text

    def test_marine_null_wave_with_sst_shows_data(self):
        r = make_report()
        r.marine = Marine(wave_height_m=None, sst_c=31.6)
        text = render_marine(r, "id")
        assert "31.6" in text

    @pytest.mark.parametrize("lang", LANGS)
    def test_flood(self, lang):
        text = render_flood(make_report(), lang)
        assert "120.0" in text or "210.0" in text

    def test_flood_empty(self):
        r = make_report()
        r.flood = Flood()
        assert len(render_flood(r, "id")) > 5


class TestAlertEngine:
    def _base(self, **over):
        r = WeatherReport(
            location=make_report().location,
            current=Current(temp_c=28.0, feels_c=30.0, humidity=70.0, code=2,
                            wind_kmh=8.0, gust_kmh=14.0, uv=3.0, visibility_m=10000.0),
            hourly=[Hour(time=datetime(2026, 12, 20, 19, tzinfo=TZ), temp_c=28.0,
                         code=2, precip_prob=10.0, precip_mm=0.0, wind_kmh=8.0,
                         gust_kmh=14.0) for _ in range(24)],
        )
        for k, v in over.items():
            setattr(r, k, v)
        return r

    def test_no_alerts_when_calm(self):
        assert compute_alerts(self._base(), "id") == []

    def test_heat_alert(self):
        r = self._base(current=Current(temp_c=36.0, code=2))
        alerts = compute_alerts(r, "id")
        assert any("ekstrem" in a[0].lower() for a in alerts)

    def test_cold_alert(self):
        r = self._base(current=Current(temp_c=3.0, code=71))
        assert any("dingin" in a[0].lower() for a in compute_alerts(r, "id"))

    def test_uv_alert(self):
        r = self._base(current=Current(temp_c=28.0, code=1, uv=10.0))
        assert any("UV" in a[0] for a in compute_alerts(r, "id"))

    def test_wind_and_gust(self):
        r = self._base(current=Current(temp_c=28.0, code=2, wind_kmh=60.0, gust_kmh=90.0))
        titles = [a[0] for a in compute_alerts(r, "id")]
        assert any("Angin kencang" in t for t in titles)
        assert any("Hembusan" in t for t in titles)

    def test_thunder_current(self):
        r = self._base(current=Current(temp_c=27.0, code=95, precip_mm=2.0))
        assert any("petir" in a[0].lower() for a in compute_alerts(r, "id"))

    def test_thunder_not_false_positive_20h_away(self):
        r = self._base()
        r.hourly[20] = Hour(time=datetime(2026, 12, 21, 15, tzinfo=TZ),
                            temp_c=26.0, code=95, precip_prob=80.0, precip_mm=5.0)
        titles = [a[0].lower() for a in compute_alerts(r, "id")]
        assert not any("petir" in x for x in titles)

    def test_thunder_dry_95_ignored(self):
        r = self._base()
        r.hourly[2] = Hour(time=datetime(2026, 12, 20, 21, tzinfo=TZ),
                           temp_c=28.0, code=95, precip_prob=5.0, precip_mm=0.0)
        titles = [a[0].lower() for a in compute_alerts(r, "id")]
        assert not any("petir" in x for x in titles)

    def test_thunder_soon_with_rain(self):
        r = self._base()
        r.hourly[3] = Hour(time=datetime(2026, 12, 20, 22, tzinfo=TZ),
                           temp_c=26.0, code=95, precip_prob=70.0, precip_mm=3.0)
        assert any("petir" in a[0].lower() for a in compute_alerts(r, "id"))

    def test_heavy_rain_24h(self):
        r = self._base()
        r.hourly[5] = Hour(time=datetime(2026, 12, 21, 0, tzinfo=TZ),
                           temp_c=25.0, code=65, precip_prob=90.0, precip_mm=25.0)
        assert any("lebat" in a[0].lower() for a in compute_alerts(r, "id"))

    def test_aqi_alert(self):
        r = self._base(air=AirQuality(us_aqi=180.0, pm2_5=120.0))
        titles = [a[0] for a in compute_alerts(r, "id")]
        assert any("AQI 180" in x for x in titles)

    def test_aqi_threshold_override(self):
        r = self._base(air=AirQuality(us_aqi=120.0))
        assert compute_alerts(r, "id", aqi_threshold=200) == []

    def test_quake_within_radius(self):
        r = self._base(quakes=[Quake(id="q", time_utc="", magnitude=5.5, depth_km=10.0,
                                     region="Jabar", distance_km=80.0)])
        assert any("Gempa" in a[0] for a in compute_alerts(r, "id"))

    def test_quake_far_ignored(self):
        r = self._base(quakes=[Quake(id="q", time_utc="", magnitude=5.5, depth_km=10.0,
                                     region="Luar", distance_km=2000.0)])
        assert compute_alerts(r, "id") == []

    def test_quake_unknown_distance_needs_big_mag(self):
        small = Quake(id="q", time_utc="", magnitude=4.8, depth_km=10.0, region="X")
        big = Quake(id="q2", time_utc="", magnitude=6.4, depth_km=10.0, region="X")
        assert compute_alerts(self._base(quakes=[small]), "id") == []
        assert compute_alerts(self._base(quakes=[big]), "id") != []

    def test_marine_high_wave(self):
        r = self._base(marine=Marine(wave_height_m=3.2))
        assert any("Gelombang" in a[0] for a in compute_alerts(r, "id"))

    def test_flood_trend(self):
        r = self._base(flood=Flood(trend_pct=80.0))
        assert any("Debit" in a[0] for a in compute_alerts(r, "id"))

    def test_nowcast_alert(self):
        r = self._base(nowcast=[Hour(time=datetime(2026, 12, 20, 21, 0, tzinfo=TZ),
                                     precip_prob=85.0, precip_mm=2.0)])
        assert any("Hujan mulai" in a[0] for a in compute_alerts(r, "id"))

    def test_alerts_deduplicated(self):
        r = self._base(current=Current(temp_c=36.0, code=2, uv=10.0))
        alerts = compute_alerts(r, "id")
        titles = [a[0] for a in alerts]
        assert len(titles) == len(set(titles))

    def test_language_titles(self):
        r = self._base(current=Current(temp_c=36.0, code=2))
        assert compute_alerts(r, "en")[0][0] != compute_alerts(r, "id")[0][0]


class TestExport:
    def test_export_txt(self):
        content, filename = export_txt(make_report(), "id", "c")
        assert filename.endswith(".txt") and filename.startswith("cuaca_")
        text = content.decode("utf-8")
        assert "Bandung" in text and "<b>" not in text

    def test_export_json(self):
        content, filename = export_json(make_report(), "id", "c")
        data = json.loads(content.decode("utf-8"))
        assert data["location"]["name"] == "Bandung"
        assert data["current"]["temp_c"] == 24.0
        assert len(data["hourly"]) == 48
        assert data["air_quality"]["us_aqi"] == 82.0
        assert data["consensus"]["models"]
        assert filename.endswith(".json")

    def test_export_csv(self):
        content, filename = export_csv(make_report(), "id", "c")
        assert content.startswith(b"\xef\xbb\xbf")  # BOM Excel
        rows = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
        assert rows[0][0] == "time"
        assert len(rows) > 1
        assert filename.endswith(".csv")

    def test_export_csv_fahrenheit_header(self):
        content, _ = export_csv(make_report(), "en", "f")
        text = content.decode("utf-8-sig")
        assert "temp_f" in text.splitlines()[0]

    def test_export_json_unicode_preserved(self):
        r = make_report()
        r.location.name = "Ambon — ☔"
        content, _ = export_json(r, "id")
        data = json.loads(content.decode("utf-8"))
        assert data["location"]["name"] == "Ambon — ☔"
