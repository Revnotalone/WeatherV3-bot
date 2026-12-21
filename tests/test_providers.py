# -*- coding: utf-8 -*-
"""Tes parsing provider dengan httpx.MockTransport (tanpa jaringan).

Fokus pada logika yang mudah rusak: konversi field API → dataclass, dedup
gempa, konsensus multi-model, dan penanganan respons rusak.
"""
from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

import config
from core.http import HttpClient, ProviderError
from core.models import Hour, Location, ModelForecast
from providers.bmkg import BmkgProvider
from providers.metno import MetNoProvider
from providers.openmeteo import OpenMeteoProvider, _nearest_hour
from providers.usgs import UsgsProvider


def make_http(tmp_cache, handler):
    return HttpClient(tmp_cache, transport=httpx.MockTransport(handler))


def json_response(payload, status=200):
    return httpx.Response(status, json=payload)


def loc(name="Bandung", lat=-6.9175, lon=107.6191, tz="Asia/Jakarta"):
    return Location(query=name, name=name, lat=lat, lon=lon, timezone=tz)


# --------------------------------------------------------------------- BMKG --
BMKG_FC = {
    "lokasi": {
        "adm4": "32.04.05.2001", "desa": "Cibeunying", "kecamatan": "Cimenyan",
        "kotkab": "Kabupaten Bandung", "provinsi": "Jawa Barat",
        "lat": -6.9, "lon": 107.6, "timezone": "Asia/Jakarta",
    },
    "data": [{
        "cuaca": [[
            {
                "local_datetime": "2026-12-20 19:00:00", "t": 24,
                "hu": 80, "weather": 3, "weather_desc": "Berawan",
                "weather_desc_en": "Cloudy", "ws": 8.0, "wd_deg": 120,
                "wd": "Tenggara", "tcc": 85, "vs_text": "10 km",
            },
        ]],
    }],
}


class TestBmkgForecast:
    async def test_parses_village_and_rows(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: json_response(BMKG_FC))
        fc = await BmkgProvider(http).get_forecast("32.04.05.2001")
        assert fc is not None
        assert fc.village == "Cibeunying"
        assert fc.city == "Kabupaten Bandung"
        row = fc.days[0][0]
        assert row["t"] == 24
        assert row["desc"] == "Berawan"
        assert row["code"] is not None
        await http.aclose()

    async def test_english_description(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: json_response(BMKG_FC))
        fc = await BmkgProvider(http).get_forecast("32.04.05.2001", lang="en")
        assert fc.days[0][0]["desc"] == "Cloudy"
        await http.aclose()

    async def test_empty_adm4_returns_none(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: json_response({}))
        assert await BmkgProvider(http).get_forecast("") is None
        await http.aclose()

    async def test_empty_data_returns_none(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: json_response({"lokasi": {}, "data": []}))
        assert await BmkgProvider(http).get_forecast("32.04.05.2001") is None
        await http.aclose()

    async def test_http_error_returns_none(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: httpx.Response(403, text="forbidden"))
        assert await BmkgProvider(http).get_forecast("32.04.05.2001") is None
        await http.aclose()


class TestBmkgQuakes:
    QUAKE = {
        "Tanggal": "20 Des 2026", "Jam": "10:30:00 WIB",
        "DateTime": "2026-12-20T03:30:00+00:00",
        "Coordinates": "-7.5,107.2", "Magnitude": "5.2",
        "Kedalaman": "10 km", "Wilayah": "Jawa Barat",
        "Potensi": "Tidak berpotensi tsunami",
        "Dirasakan": "III Bandung",
    }

    async def test_latest_quake(self, tmp_cache):
        payload = {"Infogempa": {"gempa": self.QUAKE}}
        http = make_http(tmp_cache, lambda req: json_response(payload))
        q = await BmkgProvider(http).get_quake_latest()
        assert q is not None
        assert q.magnitude == 5.2
        assert q.depth_km == 10
        assert q.lat == pytest.approx(-7.5)
        assert q.lon == pytest.approx(107.2)
        assert q.tsunami is False
        await http.aclose()

    async def test_tsunami_detected(self, tmp_cache):
        item = dict(self.QUAKE, Potensi="Berpotensi tsunami")
        payload = {"Infogempa": {"gempa": item}}
        http = make_http(tmp_cache, lambda req: json_response(payload))
        q = await BmkgProvider(http).get_quake_latest()
        assert q.tsunami is True
        await http.aclose()

    async def test_gempa_dict_becomes_list(self, tmp_cache):
        """BMKG kadang mengembalikan objek tunggal, bukan array."""
        payload = {"Infogempa": {"gempa": self.QUAKE}}
        http = make_http(tmp_cache, lambda req: json_response(payload))
        recent = await BmkgProvider(http).get_quake_recent()
        assert len(recent) == 1
        await http.aclose()

    async def test_quake_without_magnitude_skipped(self, tmp_cache):
        bad = {"Wilayah": "X"}
        payload = {"Infogempa": {"gempa": [bad, self.QUAKE]}}
        http = make_http(tmp_cache, lambda req: json_response(payload))
        recent = await BmkgProvider(http).get_quake_recent()
        assert len(recent) == 1
        await http.aclose()


# --------------------------------------------------------------------- USGS --
USGS_PAYLOAD = {
    "features": [
        {
            "properties": {
                "mag": 5.6, "place": "100 km SW of Meulaboh",
                "time": 1766200000000, "alert": "green", "felt": 12,
                "url": "https://usgs.example/1", "tsunami": 1,
            },
            "geometry": {"coordinates": [95.2, 3.1, 35.0]},
        },
        {
            "properties": {"mag": None, "place": "tanpa magnitudo", "time": 1766200000000},
            "geometry": {"coordinates": [95.0, 3.0, 10.0]},
        },
    ]
}


class TestUsgs:
    async def test_parse_and_skip_none_magnitude(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: json_response(USGS_PAYLOAD))
        quakes = await UsgsProvider(http).get_quakes()
        assert len(quakes) == 1
        q = quakes[0]
        assert q.magnitude == 5.6
        assert q.lat == pytest.approx(3.1)
        assert q.lon == pytest.approx(95.2)
        assert q.depth_km == pytest.approx(35.0)
        assert q.tsunami is True
        assert q.time_utc.endswith("+00:00")
        await http.aclose()

    async def test_bbox_and_params_sent(self, tmp_cache):
        seen = {}

        def handler(request: httpx.Request):
            seen.update(dict(request.url.params))
            return json_response({"features": []})

        http = make_http(tmp_cache, handler)
        await UsgsProvider(http).get_quakes(min_magnitude=5.0)
        assert float(seen["minmagnitude"]) == 5.0
        assert float(seen["minlatitude"]) == -12.0
        assert float(seen["maxlongitude"]) == 142.0
        assert seen["format"] == "geojson"
        await http.aclose()

    async def test_failure_returns_empty(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: httpx.Response(503))
        assert await UsgsProvider(http).get_quakes() == []
        await http.aclose()


# --------------------------------------------------------------------- METNO --
METNO_PAYLOAD = {
    "properties": {
        "timeseries": [
            {
                "time": "2026-12-20T12:00:00Z",
                "data": {
                    "instant": {"details": {
                        "air_temperature": 25.5, "relative_humidity": 78.0,
                        "wind_speed": 3.0, "wind_from_direction": 90.0,
                        "cloud_area_fraction": 60.0,
                        "air_pressure_at_sea_level": 1010.2,
                    }},
                    "next_1_hours": {
                        "summary": {"symbol_code": "rain"},
                        "details": {"precipitation_amount": 1.4},
                    },
                },
            },
            {
                "time": "2026-12-20T13:00:00Z",
                "data": {
                    "instant": {"details": {"air_temperature": 26.0, "wind_speed": 2.0}},
                    "next_1_hours": {
                        "summary": {"symbol_code": "partlycloudy_night"},
                        "details": {"precipitation_amount": 0.0},
                    },
                },
            },
        ]
    }
}


class TestMetNo:
    async def test_parses_series(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: json_response(METNO_PAYLOAD))
        fc = await MetNoProvider(http).get_forecast(loc())
        assert fc is not None
        assert fc.model == "metno"
        assert len(fc.hourly) == 2
        first = fc.hourly[0]
        assert first.temp_c == 25.5
        assert first.wind_kmh == pytest.approx(10.8)   # 3 m/s → km/h
        assert first.precip_mm == 1.4
        assert first.code == 63                         # rain → WMO 63
        # ini yang dulu meledak: Hour tidak punya pressure_hpa
        assert fc.current is not None
        assert fc.current.pressure_hpa == 1010.2
        assert fc.current.source == "MET Norway"
        await http.aclose()

    async def test_night_symbol_sets_is_day_false(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: json_response(METNO_PAYLOAD))
        fc = await MetNoProvider(http).get_forecast(loc())
        # current diambil dari entri pertama (rain, bukan night)
        assert fc.current.is_day is True
        assert fc.hourly[1].code == 2
        await http.aclose()

    async def test_missing_timeseries(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: json_response({"properties": {}}))
        assert await MetNoProvider(http).get_forecast(loc()) is None
        await http.aclose()

    async def test_user_agent_sent(self, tmp_cache):
        seen = {}

        def handler(request: httpx.Request):
            seen["ua"] = request.headers.get("user-agent")
            return json_response(METNO_PAYLOAD)

        http = make_http(tmp_cache, handler)
        await MetNoProvider(http).get_forecast(loc())
        assert "WeatherBot" in (seen["ua"] or "")
        await http.aclose()


# ---------------------------------------------------------------- Open-Meteo --
class TestNearestHour:
    def test_picks_closest_not_first(self):
        tz = timezone.utc
        hours = [
            Hour(time=datetime(2026, 12, 20, 0, tzinfo=tz), temp_c=20.0),
            Hour(time=datetime(2026, 12, 20, 12, tzinfo=tz), temp_c=30.0),
            Hour(time=datetime(2026, 12, 20, 23, tzinfo=tz), temp_c=25.0),
        ]
        ref = datetime(2026, 12, 20, 13, tzinfo=tz)
        assert _nearest_hour(hours, ref).temp_c == 30.0

    def test_empty_returns_none(self):
        assert _nearest_hour([], datetime.now(timezone.utc)) is None

    def test_handles_naive_time(self):
        hours = [Hour(time=None, temp_c=1.0)]
        assert _nearest_hour(hours, datetime.now(timezone.utc)) is None


class TestConsensus:
    def _model(self, name, temp, prob):
        tz = timezone.utc
        h = Hour(time=datetime(2026, 12, 20, 12, tzinfo=tz), temp_c=temp,
                 precip_prob=prob, precip_mm=0.5, wind_kmh=10.0)
        return ModelForecast(model=name, current=None, hourly=[h], ok=True)

    def test_median_and_spread(self):
        models = [
            self._model("a", 24.0, 10),
            self._model("b", 26.0, 20),
            self._model("c", 28.0, 30),
        ]
        con = OpenMeteoProvider.compute_consensus(models)
        assert con.temp_median_c == 26.0
        assert con.temp_min_c == 24.0
        assert con.temp_max_c == 28.0
        assert con.temp_now_spread_c == 4.0
        assert con.rain_prob_pct == 20
        assert len(con.per_model) == 3

    def test_agreement_high_when_close(self):
        models = [self._model("a", 25.0, 10), self._model("b", 25.4, 10),
                  self._model("c", 25.8, 10)]
        con = OpenMeteoProvider.compute_consensus(models)
        assert con.temp_agreement_pct == 100

    def test_agreement_low_when_split(self):
        models = [self._model("a", 20.0, 10), self._model("b", 30.0, 10),
                  self._model("c", 40.0, 10)]
        con = OpenMeteoProvider.compute_consensus(models)
        assert con.temp_agreement_pct <= 34

    def test_empty_models(self):
        con = OpenMeteoProvider.compute_consensus([])
        assert con.models == []
        assert con.temp_median_c is None

    def test_unavailable_model_flagged(self):
        m = ModelForecast(model="x", current=None, hourly=[], ok=False)
        con = OpenMeteoProvider.compute_consensus([m])
        assert con.models == []


class TestOpenMeteoParsing:
    async def test_primary_forecast(self, tmp_cache):
        payload = {
            "current": {
                "time": "2026-12-20T19:00", "temperature_2m": 24.3,
                "apparent_temperature": 26.0, "relative_humidity_2m": 88,
                "weather_code": 3, "is_day": 0, "wind_speed_10m": 7.2,
                "wind_direction_10m": 200, "wind_gusts_10m": 15.0,
                "pressure_msl": 1008.0, "cloud_cover": 90,
                "precipitation": 0.0, "visibility": 8000,
                "dew_point_2m": 22.0, "uv_index": 0.0,
            },
            "hourly": {
                "time": ["2026-12-20T19:00", "2026-12-20T20:00"],
                "temperature_2m": [24.3, 23.9],
                "precipitation_probability": [30, 45],
                "weather_code": [3, 61],
            },
            "daily": {
                "time": ["2026-12-20"],
                "temperature_2m_max": [29.0], "temperature_2m_min": [22.0],
                "weather_code": [61], "precipitation_sum": [5.2],
                "precipitation_probability_max": [80],
                "sunrise": ["2026-12-20T05:40"], "sunset": ["2026-12-20T18:05"],
            },
        }
        http = make_http(tmp_cache, lambda req: json_response(payload))
        fc = await OpenMeteoProvider(http).get_primary(loc())
        assert fc is not None
        assert fc.current.temp_c == 24.3
        assert fc.current.is_day is False
        assert len(fc.hourly) == 2
        assert fc.hourly[1].precip_prob == 45
        assert fc.daily[0].tmax_c == 29.0
        assert fc.daily[0].sunrise.startswith("2026-12-20T05:40")
        await http.aclose()

    async def test_local_time_not_shifted(self, tmp_cache):
        """timezone=auto → string lokal tanpa offset; jangan geser 7 jam."""
        payload = {
            "hourly": {"time": ["2026-12-20T19:00"], "temperature_2m": [24.0]},
            "daily": {"time": []},
        }
        http = make_http(tmp_cache, lambda req: json_response(payload))
        fc = await OpenMeteoProvider(http).get_primary(loc())
        h = fc.hourly[0]
        assert h.time.hour == 19
        assert h.time.utcoffset().total_seconds() == 7 * 3600
        await http.aclose()

    async def test_multi_model_prefixed_fields(self, tmp_cache):
        payload = {
            "current": {"time": "2026-12-20T19:00"},
            "hourly": {
                "time": ["2026-12-20T19:00"],
                "temperature_2m_ecmwf_ifs025": [24.0],
                "temperature_2m_gfs_seamless": [26.0],
                "precipitation_probability_ecmwf_ifs025": [10],
                "precipitation_probability_gfs_seamless": [20],
            },
            "daily": {"time": ["2026-12-20"]},
        }
        http = make_http(tmp_cache, lambda req: json_response(payload))

        orig = config.CONSENSUS_MODELS
        config.CONSENSUS_MODELS = ["ecmwf_ifs025", "gfs_seamless"]
        try:
            models, con = await OpenMeteoProvider(http).get_consensus(loc())
        finally:
            config.CONSENSUS_MODELS = orig
        assert len(models) == 2
        assert con.temp_median_c == 25.0
        # 2 model [10, 20] → upper-median (bias aman) = 20
        assert con.rain_prob_pct == 20
        await http.aclose()

    async def test_marine_parsing(self, tmp_cache):
        payload = {"current": {
            "wave_height": 1.4, "wave_direction": 210, "wave_period": 8.0,
            "swell_wave_height": 1.1, "sea_surface_temperature": 29.1,
        }}
        http = make_http(tmp_cache, lambda req: json_response(payload))
        m = await OpenMeteoProvider(http).get_marine(loc())
        assert m.wave_height_m == 1.4
        assert m.sst_c == 29.1
        assert m.wave_period_s == 8.0
        await http.aclose()

    async def test_marine_all_null_still_object(self, tmp_cache):
        payload = {"current": {"wave_height": None, "sea_surface_temperature": None}}
        http = make_http(tmp_cache, lambda req: json_response(payload))
        m = await OpenMeteoProvider(http).get_marine(loc())
        assert m is not None and m.wave_height_m is None
        await http.aclose()

    async def test_air_parsing(self, tmp_cache):
        payload = {
            "current": {
                "us_aqi": 87, "european_aqi": 45, "pm10": 30.0, "pm2_5": 18.0,
                "carbon_monoxide": 200.0, "nitrogen_dioxide": 12.0,
                "sulphur_dioxide": 4.0, "ozone": 60.0, "uv_index": 5.0,
            },
            "hourly": {"time": ["2026-12-20T19:00"], "us_aqi": [87], "pm2_5": [18.0]},
        }
        http = make_http(tmp_cache, lambda req: json_response(payload))
        air = await OpenMeteoProvider(http).get_air(loc())
        assert air.us_aqi == 87
        assert air.pm2_5 == 18.0
        assert air.eu_aqi == 45
        await http.aclose()

    async def test_bad_json_raises_provider_error(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: httpx.Response(200, text="<html>bukan json</html>"))
        with pytest.raises(ProviderError):
            await http.fetch_json("https://api.open-meteo.com/v1/forecast", source="t")
        await http.aclose()

    async def test_bad_json_primary_returns_none(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: httpx.Response(200, text="<html>bukan json</html>"))
        assert await OpenMeteoProvider(http).get_primary(loc()) is None
        await http.aclose()


class TestHttpClient:
    async def test_cache_prevents_second_request(self, tmp_cache):
        calls = {"n": 0}

        def handler(request: httpx.Request):
            calls["n"] += 1
            return json_response({"ok": True})

        http = make_http(tmp_cache, handler)
        await http.fetch_json("https://example.com/x", source="t",
                              cache_ns="ns", cache_key="k", ttl=60)
        await http.fetch_json("https://example.com/x", source="t",
                              cache_ns="ns", cache_key="k", ttl=60)
        assert calls["n"] == 1
        await http.aclose()

    async def test_retry_then_success(self, tmp_cache):
        calls = {"n": 0}

        def handler(request: httpx.Request):
            calls["n"] += 1
            if calls["n"] == 1:
                return httpx.Response(503)
            return json_response({"ok": True})

        http = make_http(tmp_cache, handler)
        import config as cfg
        orig = cfg.HTTP_BACKOFF_BASE
        cfg.HTTP_BACKOFF_BASE = 0.0
        try:
            r = await http.fetch_json("https://example.com/x", source="t")
        finally:
            cfg.HTTP_BACKOFF_BASE = orig
        assert r.data == {"ok": True}
        assert calls["n"] == 2
        await http.aclose()

    async def test_stale_fallback_on_failure(self, tmp_cache):
        state = {"fail": False}

        def handler(request: httpx.Request):
            if state["fail"]:
                return httpx.Response(500)
            return json_response({"v": 1})

        http = make_http(tmp_cache, handler)
        await http.fetch_json("https://example.com/x", source="src",
                              cache_ns="ns", cache_key="k", ttl=0)
        state["fail"] = True
        r = await http.fetch_json("https://example.com/x", source="src",
                                  cache_ns="ns", cache_key="k", ttl=0)
        assert r.stale is True
        assert r.data == {"v": 1}
        assert "src" in http.stale_sources
        await http.aclose()

    async def test_consume_stale_sources_clears(self, tmp_cache):
        http = make_http(tmp_cache, lambda req: json_response({}))
        http.stale_sources.add("a")
        assert http.consume_stale_sources(set()) == {"a"}
        assert http.consume_stale_sources(set()) == set()
        await http.aclose()


class TestUserAgentPolicy:
    """Regresi: MET Norway & Nominatim MEMBLOKIR (403) UA berisi example.com."""

    def test_placeholder_email_not_used(self, monkeypatch):
        import config as cfg
        monkeypatch.setattr(cfg, "CONTACT_EMAIL", "admin@example.com")
        assert cfg._contact_email() == ""

    def test_real_email_used(self, monkeypatch):
        import config as cfg
        monkeypatch.setattr(cfg, "CONTACT_EMAIL", "someone@gmail.com")
        assert cfg._contact_email() == "someone@gmail.com"

    def test_default_uas_have_no_example_domain(self):
        import config as cfg
        for ua in (cfg.USER_AGENT, cfg.NOMINATIM_USER_AGENT, cfg.METNO_USER_AGENT):
            assert "example.com" not in ua and "example.org" not in ua
            assert ua.startswith("WeatherBot/")

    def test_email_formats(self, monkeypatch):
        import config as cfg
        monkeypatch.setattr(cfg, "CONTACT_EMAIL", "a@b.co.id")
        email = cfg._contact_email()
        assert email == "a@b.co.id"


class TestGeocodeScoring:
    """Regresi: kandidat pop=0 tidak boleh mengalahkan kota berpopulasi."""

    @staticmethod
    def _loc_from(query):
        from providers.geocoding import Geocoder
        from core.cache import DiskCache
        return Geocoder(HttpClient(DiskCache.__new__(DiskCache)))

    async def test_yogyakarta_picks_populated_city(self, tmp_cache):
        cands = [
            {"name": "Yogyakarta", "latitude": -7.8, "longitude": 110.36, "country_code": "ID",
             "admin1": "Lampung", "population": 0, "timezone": "Asia/Jakarta"},
            {"name": "DI Yogyakarta", "latitude": -7.79, "longitude": 110.37, "country_code": "ID",
             "admin1": "Yogyakarta", "population": 375699, "timezone": "Asia/Jakarta"},
        ]

        def handler(request):
            return httpx.Response(200, json={"results": cands})

        http = make_http(tmp_cache, handler)

        async def _no_adm4(locs):
            return None

        from providers.geocoding import Geocoder
        g = Geocoder(http)
        g._attach_adm4 = _no_adm4
        loc, _ = await g.resolve("Yogyakarta")
        assert loc.admin1 == "Yogyakarta"
        assert loc.lat == pytest.approx(-7.79)
        assert loc.name == "Yogyakarta"
        await http.aclose()

    async def test_geocoder_no_network_edge(self, tmp_cache):
        """Query yang hanya cocok ke kandidat pop 0 tetap dipakai (tidak kosong)."""
        cands = [{"name": "Desa Kecil", "latitude": -1.0, "longitude": 110.0, "country_code": "ID",
                  "admin1": "Kalimantan", "population": 0, "timezone": "Asia/Jakarta"}]

        def handler(request):
            return httpx.Response(200, json={"results": cands})

        http = make_http(tmp_cache, handler)
        from providers.geocoding import Geocoder
        g = Geocoder(http)

        async def _no_adm4(locs):
            return None

        g._attach_adm4 = _no_adm4
        loc, _ = await g.resolve("Desa Kecil")
        assert loc.name == "Desa Kecil"
        await http.aclose()
