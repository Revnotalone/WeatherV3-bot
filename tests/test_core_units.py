# -*- coding: utf-8 -*-
"""Tes logika murni: geo, wmo, units, safe, timefmt."""
from __future__ import annotations

import math
from datetime import datetime, timezone

import pytest

from core import geo, safe, timefmt, units, wmo


class TestGeo:
    def test_haversine_zero(self):
        assert geo.haversine_km(-6.2, 106.8, -6.2, 106.8) == pytest.approx(0.0, abs=1e-6)

    def test_haversine_jakarta_bandung(self):
        # Jarak garis lurus Jakarta–Bandung ≈ 116 km
        d = geo.haversine_km(-6.2088, 106.8456, -6.9175, 107.6191)
        assert 105 <= d <= 130

    def test_haversine_antipodal(self):
        d = geo.haversine_km(0, 0, 0, 180)
        assert d == pytest.approx(math.pi * geo.EARTH_RADIUS_KM, rel=1e-3)

    def test_bearing(self):
        assert geo.bearing_deg(0, 0, 1, 0) == pytest.approx(0, abs=0.5)
        assert geo.bearing_deg(0, 0, 0, 1) == pytest.approx(90, abs=0.5)

    @pytest.mark.parametrize("deg,expected", [
        (0, "Utara"), (90, "Timur"), (180, "Selatan"), (270, "Barat"),
    ])
    def test_compass_id(self, deg, expected):
        assert geo.compass(deg, "id") == expected

    def test_compass_edges(self):
        assert geo.compass(None) == "-"
        assert geo.compass(359, "id") == "Utara"
        assert geo.compass(360 + 45, "id") == "Timur Laut"

    def test_valid_coords(self):
        assert geo.valid_coords(-6.2, 106.8)
        assert geo.valid_coords(90, 180)
        assert not geo.valid_coords(91, 0)
        assert not geo.valid_coords(0, 181)

    def test_normalize_lon(self):
        assert geo.normalize_lon(190) == -170
        assert geo.normalize_lon(-190) == 170
        assert geo.normalize_lon(0) == 0

    def test_bbox_around(self):
        minlat, maxlat, minlon, maxlon = geo.bbox_around(-6.2, 106.8, 111.32)
        assert minlat == pytest.approx(-7.2, abs=0.01)
        assert maxlat == pytest.approx(-5.2, abs=0.01)
        assert minlon < 106.8 < maxlon

    def test_clamp(self):
        assert geo.clamp(5, 0, 3) == 3
        assert geo.clamp(-1, 0, 3) == 0

    def test_nearest_index(self):
        assert geo.nearest_index([1, 5, 10], 6) == 1


class TestWmo:
    def test_known_codes(self):
        assert wmo.label(0, "id") == "Cerah"
        assert wmo.label(0, "en") == "Clear sky"
        assert wmo.emoji(0, True) == "☀️"
        assert wmo.emoji(0, False) == "🌙"

    def test_unknown_code(self):
        assert wmo.emoji(12345) == "🌡️"
        assert wmo.label(999) == "Tidak diketahui"
        assert wmo.severity(999) == 0

    def test_none_code(self):
        assert wmo.emoji(None) == "🌡️"
        assert wmo.label(None, "en") == "Unknown"

    def test_severity(self):
        assert wmo.severity(0) == 0
        assert wmo.severity(95) == 3
        assert wmo.severity(99) == 4

    def test_bmkg_mapping(self):
        assert wmo.bmkg_to_wmo(0) == 0
        assert wmo.bmkg_to_wmo(60) == 61
        assert wmo.bmkg_to_wmo(63) == 65
        assert wmo.bmkg_to_wmo(95) == 95
        assert wmo.bmkg_to_wmo(61) == 63
        # Rentang tak dikenal → bukan None kalau masuk bucket
        assert wmo.bmkg_to_wmo(None) is None
        assert wmo.bmkg_to_wmo(64) == 61
        assert wmo.bmkg_to_wmo(999) is None

    def test_wttr_mapping(self):
        assert wmo.wttr_to_wmo("Thunderstorm") == 95
        assert wmo.wttr_to_wmo("Heavy rain") == 65
        assert wmo.wttr_to_wmo("Sunny") == 0
        assert wmo.wttr_to_wmo(None) == 2

    def test_metno_mapping(self):
        assert wmo.metno_to_wmo("rainandthunder") == 95
        assert wmo.metno_to_wmo("heavyrain") == 65
        assert wmo.metno_to_wmo("lightrain") == 61
        assert wmo.metno_to_wmo("clearsky_day") == 0
        assert wmo.metno_to_wmo("partlycloudy_day") == 2


class TestUnits:
    def test_temp_conversion(self):
        assert units.c_to_f(0) == 32
        assert units.f_to_c(32) == 0
        assert units.c_to_f(100) == 212
        assert units.c_to_f(-40) == -40

    def test_fmt_temp(self):
        assert units.fmt_temp(25) == "25°C"
        assert units.fmt_temp(25, "f") == "77°F"
        assert units.fmt_temp(None) == "–"
        assert units.fmt_temp(25.44, "c", 1) == "25.4°C"

    def test_wind(self):
        assert units.kmh_to_ms(36) == 10
        assert units.kmh_to_knots(18.52) == pytest.approx(10, abs=0.01)
        assert units.fmt_wind(36) == "36 km/h"
        assert units.fmt_wind(36, "ms") == "10.0 m/s"
        assert units.fmt_wind(36, "knots") == "19 kn"
        assert units.fmt_wind(None) == "–"

    def test_rain(self):
        assert units.fmt_rain(25.4, "inch") == '1.00"'
        assert units.fmt_rain(5) == "5.0 mm"
        assert units.fmt_rain(None) == "–"

    def test_visibility(self):
        assert units.fmt_visibility(500) == "0.5 km"
        assert units.fmt_visibility(15000) == "15 km"
        assert units.fmt_visibility(None) == "–"

    def test_pressure_percent(self):
        assert units.fmt_pressure(1013.25) == "1013 hPa"
        assert units.fmt_percent(55.6) == "56%"
        assert units.fmt_pressure(None) == "–"

    def test_uv_label(self):
        assert units.uv_label(1, "id") == "Rendah"
        assert units.uv_label(7, "id") == "Tinggi"
        assert units.uv_label(12, "en") == "Extreme"
        assert units.uv_label(None) == "–"

    @pytest.mark.parametrize("aqi,expected_id,expected_en", [
        (30, "Baik", "Good"),
        (75, "Sedang", "Moderate"),
        (130, "Tidak Sehat (Sensitif)", "Unhealthy for Sensitive"),
        (180, "Tidak Sehat", "Unhealthy"),
        (250, "Sangat Tidak Sehat", "Very Unhealthy"),
        (400, "Berbahaya", "Hazardous"),
    ])
    def test_aqi_category_us(self, aqi, expected_id, expected_en):
        lid, len_, icon, _ = units.aqi_category(aqi, "us")
        assert lid == expected_id
        assert len_ == expected_en
        assert icon

    def test_aqi_none(self):
        assert units.aqi_category(None)[0] == "Tidak tersedia"

    def test_aqi_eu(self):
        assert units.aqi_category(10, "eu")[0] == "Baik"
        assert units.aqi_category(90, "eu")[0] == "Sangat Buruk"

    def test_beautiful_advice_exists(self):
        for lang in ("id", "en"):
            for label in ("Baik", "Sedang", "Tidak Sehat"):
                pass
        assert "Baik" in units.AQI_ADVICE["id"]
        assert "Good" in units.AQI_ADVICE["en"]

    def test_beaufort(self):
        assert units.wind_beaufort(0) == "Tenang"
        assert units.wind_beaufort(200, "en") == "Hurricane"
        assert units.wind_beaufort(None) == "–"


class TestSafe:
    def test_esc(self):
        assert safe.esc("<b>&\"'") == "&lt;b&gt;&amp;\"'"
        assert safe.esc(None) == ""
        assert safe.esc(123) == "123"

    def test_strip_tags(self):
        assert safe.strip_tags("<b>Halo</b> dunia") == "Halo dunia"

    def test_md_escape(self):
        assert safe.md_escape("a_b*c") == r"a\_b\*c"

    def test_clamp_text(self):
        assert safe.clamp_text("abc", 10) == "abc"
        long = "x" * 100
        out = safe.clamp_text(long, 50)
        assert len(out) < 80
        assert out.startswith("xxxx")

    def test_clamp_text_html_tag_not_split(self):
        """Regresi: potong di tengah tag → Telegram 'Can't parse entities'.

        Teks hasil clamp WAJIB tetap HTML valid (tag seimbang) dan tidak
        pernah melebihi limit.
        """
        cases = [
            "<b>" + "x" * 5000 + "</b>",
            "<b><i>" + "y" * 9000 + "</i></b>",
            "<b>a</b>" * 3000,
            "<code>" + "z" * 3990 + "</code>tail",
        ]
        for text in cases:
            for limit in range(1, 4050, 7):
                out = safe.clamp_text(text, limit)
                assert len(out) <= limit, (limit, len(out))
                assert out.count("<b>") == out.count("</b>"), limit
                assert out.count("<i>") == out.count("</i>"), limit
                assert out.count("<code>") == out.count("</code>"), limit
                # tidak boleh ada tag terbelah seperti "...<b"
                last_lt = out.rfind("<")
                if last_lt != -1:
                    assert ">" in out[last_lt:], f"tag terbelah: {out[-30:]!r}"

    def test_clamp_text_keeps_plain_text_under_limit(self):
        out = safe.clamp_text("a" * 100, 50)
        assert len(out) == 50
        assert out.endswith("…<i>(dipotong)</i>")
        assert out.startswith("a" * 20)

    def test_safe_float(self):
        assert safe.safe_float("3.5") == 3.5
        assert safe.safe_float(float("nan")) is None
        assert safe.safe_float("abc", 0.0) == 0.0
        assert safe.safe_float(None) is None
        assert safe.safe_float("") is None

    def test_safe_int(self):
        assert safe.safe_int("3.9") == 3
        assert safe.safe_int(None, 7) == 7
        assert safe.safe_int("x") is None

    def test_truncate_words(self):
        assert safe.truncate_words("hello world", 5) == "hello…"
        assert safe.truncate_words("", 5) == ""

    def test_human_bytes(self):
        assert safe.human_bytes(0) == "0 B"
        assert safe.human_bytes(2048) == "2.0 KB"

    def test_human_duration(self):
        assert safe.human_duration(45) == "45s"
        assert safe.human_duration(3661) == "1j 1m"
        assert safe.human_duration(90000) == "1h 1j"


class TestTimefmt:
    def test_parse_iso_z(self):
        dt = timefmt.parse_iso("2026-12-20T10:00:00Z")
        assert dt is not None and dt.tzinfo is not None
        assert dt.hour == 10

    def test_parse_iso_naive_default_utc(self):
        dt = timefmt.parse_iso("2026-12-20T10:00")
        assert dt.tzinfo == timezone.utc

    def test_parse_iso_assume_tz_local(self):
        from zoneinfo import ZoneInfo
        dt = timefmt.parse_iso("2026-12-20T10:00", assume_tz=ZoneInfo("Asia/Jakarta"))
        assert dt.hour == 10
        assert dt.utcoffset().total_seconds() == 7 * 3600

    def test_parse_iso_invalid(self):
        assert timefmt.parse_iso("bukan tanggal") is None
        assert timefmt.parse_iso(None) is None

    def test_to_local(self):
        dt = timefmt.to_local("2026-12-20T00:00:00Z", "Asia/Jakarta")
        assert dt.hour == 7  # UTC+7

    def test_tz_abbrev(self):
        assert timefmt.tz_abbrev("Asia/Jakarta") == "WIB"
        assert timefmt.tz_abbrev("Asia/Makassar") == "WITA"
        assert timefmt.tz_abbrev("Asia/Jayapura") == "WIT"

    def test_fmt_time(self):
        out = timefmt.fmt_time("2026-12-20T00:00:00Z", "Asia/Jakarta", with_tz=True)
        assert out == "07:00 WIB"
        assert timefmt.fmt_time(None, "Asia/Jakarta") == "–"

    def test_fmt_datetime(self):
        out = timefmt.fmt_datetime("2026-12-20T00:00:00Z", "Asia/Jakarta", "id")
        assert "Minggu" in out and "Desember" in out and "07:00" in out

    def test_fmt_day(self):
        assert timefmt.fmt_day("2026-12-20") == "Minggu"
        assert timefmt.fmt_day("2026-12-20", "en") == "Sunday"
        assert timefmt.fmt_day("invalid") == "invalid"

    def test_day_short(self):
        assert timefmt.fmt_day_short("2026-12-20") == "Min"
        assert timefmt.fmt_day_short("2026-12-20", "en") == "Sun"

    def test_relative_time(self):
        now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
        out = timefmt.relative_time("2026-12-20T11:40:00Z", "id", now)
        assert "20 menit" in out and "lalu" in out
        out_en = timefmt.relative_time("2026-12-20T13:00:00Z", "en", now)
        assert "1 hour" in out_en and "from now" in out_en

    def test_moon_phase_in_range(self):
        phases = {timefmt.moon_phase(datetime(2026, 1, d, tzinfo=timezone.utc)) for d in range(1, 30)}
        assert len(phases) >= 6

    def test_duration_label(self):
        assert timefmt.duration_label(3660, "id") == "1j 1m"
        assert timefmt.duration_label(None) == "–"

    def test_week_ahead(self):
        days = timefmt.week_ahead(7)
        assert len(days) == 7
