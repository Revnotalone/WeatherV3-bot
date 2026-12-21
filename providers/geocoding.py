# -*- coding: utf-8 -*-
"""Resolusi nama tempat → koordinat → adm4 BMKG.

Strategi berlapis (akurasi maksimal):
  1. Cache adm4 (30 hari) — kalau sudah pernah diresolusi, langsung pakai.
  2. Kalau input "lat,lon" → reverse geocode (BigDataCloud → Nominatim →
     wttr.in) untuk dapat nama + adm4.
  3. Kalau input nama kota:
       a. Geocoding Open-Meteo (akurat, gratis, timezone & elevasi ikut).
       b. Filter ke Indonesia dulu; kalau nama cocok persis dengan
          provinsi/kota di wilayah.id, resolusi adm4 lewat rantai
          wilayah.id (provinsi → regencies → districts → villages).
       c. Hasil terbaik jadi Location.
  4. Kalau geocoding gagal total → fallback wttr.in (nama area).

Semua panggilan lewat HttpClient (rate limit + cache + retry).
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Optional

import config
from core.geo import validate_coords
from core.http import FetchResult, HttpClient, ProviderError
from core.models import Location

logger = logging.getLogger("weatherbot.services.geocoding")

CITY_NAME_RE = re.compile(r"^[A-Za-z\u00C0-\u024F0-9\s\.'\-,]{2,80}$")
COORDS_RE = re.compile(r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")

# Prefiks administratif yang bikin label jelek ("Daerah Tingkat I Sumatera
# Utara" → "Sumatera Utara", "Provinsi Bali" → "Bali").
_ADMIN_PREFIXES = (
    "daerah tingkat i ", "daerah tingkat ii ", "daerah istimewa ",
    "provinsi ", "propinsi ", "di ", "d.i. ",
)


def clean_place_name(name: str) -> str:
    """Rapikan nama tempat dari prefiks administratif yang bertele-tele."""
    if not name:
        return ""
    out = " ".join(name.split()).strip()
    lowered = out.lower()
    for prefix in _ADMIN_PREFIXES:
        if lowered.startswith(prefix):
            stripped = out[len(prefix):].strip()
            # Jangan sampai nama jadi kosong (mis. nama aslinya "DI")
            if len(stripped) >= 3:
                out = stripped
                lowered = out.lower()
            break
    return out.strip(" ,")


class InvalidQuery(ValueError):
    """Nama kota / koordinat tidak valid."""


def parse_coords(text: str) -> Optional[tuple[float, float]]:
    m = COORDS_RE.match(text or "")
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if not validate_coords(lat, lon):
        raise InvalidQuery("koordinat di luar rentang valid")
    return lat, lon


def validate_city_text(city: str) -> str:
    city = (city or "").strip()
    if not city:
        raise InvalidQuery("empty")
    if len(city) > 80:
        raise InvalidQuery("too_long")
    if parse_coords(city) is not None:
        return city
    if not CITY_NAME_RE.match(city):
        raise InvalidQuery("invalid_chars")
    return city


class Geocoder:
    def __init__(self, http: HttpClient, cache_ns: str = "__geo"):
        self.http = http
        self.cache_ns = cache_ns
        self._adm_cache: dict[str, Optional[str]] = {}
        self._wilayah_provinces: Optional[list[dict]] = None

    # ------------------------------------------------------------- internal --
    def _cache_key(self, *parts: str) -> str:
        return "|".join(p.strip().lower() for p in parts)

    async def _get_cached(self, ns: str, key: str, ttl: float) -> Optional[Any]:
        hit = await asyncio.to_thread(self.http.cache.get, ns, key, ttl)
        if hit is not None:
            return hit.data
        return None

    async def _put_cache(self, ns: str, key: str, data: Any) -> None:
        await asyncio.to_thread(self.http.cache.set, ns, key, data)

    # ------------------------------------------------------- reverse geocode --
    async def reverse_name(self, lat: float, lon: float, lang: str = "id") -> Optional[dict[str, Any]]:
        """Koordinat → nama tempat. Return dict {name, admin1, adm4?, source}."""
        key = self._cache_key(f"{lat:.3f}", f"{lon:.3f}", lang)
        cached = await self._get_cached("__rev", key, config.TTL_GEOCODE)
        if cached:
            return cached

        result: Optional[dict[str, Any]] = None
        # 1) BigDataCloud (cepat, ramah, bagus untuk Indonesia)
        try:
            r: FetchResult = await self.http.fetch_json(
                "https://api.bigdatacloud.net/data/reverse-geocode-client",
                source="BigDataCloud",
                params={"latitude": lat, "longitude": lon, "localityLanguage": lang},
                cache_ns="__rev_bdc",
                cache_key=key,
                ttl=config.TTL_GEOCODE,
            )
            d = r.data
            name = (d.get("city") or d.get("locality") or d.get("principalSubdivision")
                    or d.get("countryName") or "")
            if name:
                result = {
                    "name": name,
                    "admin1": d.get("principalSubdivision") or "",
                    "locality": d.get("locality") or "",
                    # BDC tidak konsisten: kadang `city` adalah nama pulau
                    # (Labuan Bajo → "Komodo"), sedangkan `locality` benar.
                    "county": (d.get("locality") if d.get("locality") != name
                               else "") or "",
                    "source": "BigDataCloud",
                }
        except ProviderError as exc:
            logger.debug("reverse BigDataCloud gagal: %s", exc)

        # 2) Nominatim kalau BDC gagal
        if result is None:
            try:
                r = await self.http.fetch_json(
                    "https://nominatim.openstreetmap.org/reverse",
                    source="Nominatim",
                    params={
                        "lat": lat, "lon": lon, "format": "jsonv2", "zoom": 10,
                        "addressdetails": 1, "accept-language": lang,
                    },
                    headers={"User-Agent": config.NOMINATIM_USER_AGENT},
                    cache_ns="__rev_nom",
                    cache_key=key,
                    ttl=config.TTL_GEOCODE,
                )
                d = r.data
                addr = d.get("address", {}) if isinstance(d, dict) else {}
                name = (addr.get("city") or addr.get("town") or addr.get("municipality")
                        or addr.get("village") or addr.get("county") or "")
                if name:
                    result = {
                        "name": name,
                        "admin1": addr.get("state") or "",
                        "locality": (addr.get("suburb") or addr.get("village")
                                     or addr.get("town") or ""),
                        "county": addr.get("county") or "",
                        "source": "Nominatim",
                    }
            except ProviderError as exc:
                logger.debug("reverse Nominatim gagal: %s", exc)

        if result:
            await self._put_cache("__rev", key, result)
            # Coba resolve adm4 (best-effort, tidak blokir kalau gagal)
            try:
                adm4 = await self.resolve_adm4(result["name"], result.get("admin1") or "")
                if adm4:
                    result["adm4"] = adm4
            except Exception:  # noqa: BLE001 - adm4 opsional
                pass
        return result

    async def _reverse_nominatim(self, lat: float, lon: float) -> Optional[dict[str, Any]]:
        """Reverse geocode via Nominatim (zoom 10 = level kota/kabupaten).

        Dipakai sebagai fallback adm4 ketika BigDataCloud memberi nama pulau
        atau nama tempat wisata yang tidak ada di wilayah.id (mis. Labuan Bajo
        → county sebenarnya "Manggarai Barat").
        """
        try:
            r: FetchResult = await self.http.fetch_json(
                "https://nominatim.openstreetmap.org/reverse",
                source="Nominatim",
                params={
                    "lat": lat, "lon": lon, "format": "jsonv2", "zoom": 10,
                    "addressdetails": 1, "accept-language": "id",
                },
                headers={"User-Agent": config.NOMINATIM_USER_AGENT},
                cache_ns="__rev_nom10",
                cache_key=f"{lat:.3f}_{lon:.3f}",
                ttl=config.TTL_GEOCODE,
            )
            d = r.data if isinstance(r.data, dict) else {}
            addr = d.get("address") or {}
            county = addr.get("county") or ""
            city = addr.get("city") or addr.get("town") or addr.get("municipality") or ""
            state = addr.get("state") or ""
            return {
                "name": d.get("name") or city or county or "",
                "city": city,
                "county": county,
                "state": state,
            }
        except ProviderError as exc:
            logger.debug("reverse Nominatim (fallback adm4) gagal: %s", exc)
            return None

    # ------------------------------------------------------- wilayah.id adm4 --
    async def _get_provinces(self) -> list[dict]:
        if self._wilayah_provinces is not None:
            return self._wilayah_provinces
        try:
            r = await self.http.fetch_json(
                "https://wilayah.id/api/provinces.json",
                source="wilayah.id", cache_ns="__wilayah", cache_key="provinces",
                ttl=config.TTL_ADM4,
            )
            self._wilayah_provinces = r.data.get("data", [])
        except ProviderError:
            self._wilayah_provinces = []
        return self._wilayah_provinces

    async def resolve_adm4(self, city: str, province: str = "") -> Optional[str]:
        """Nama kota/provinsi → kode adm4 BMKG (desa) lewat rantai wilayah.id.

        Ini yang membuat data prakiraan BMKG resmi bisa dipakai: BMKG hanya
        menerima adm4 (kode desa 10 digit), bukan nama kota.
        """
        ck = self._cache_key(city, province)
        none_marker = self._adm_cache.get(ck, "__unset__")
        if none_marker != "__unset__":
            return none_marker  # type: ignore[return-value]

        adm4 = await self._resolve_adm4_uncached(city, province)
        self._adm_cache[ck] = adm4
        if adm4:
            await self._put_cache("__adm4", ck, {"adm4": adm4})
        return adm4

    async def _resolve_adm4_uncached(self, city: str, province: str) -> Optional[str]:
        cached = await self._get_cached("__adm4", self._cache_key(city, province), config.TTL_ADM4)
        if cached and cached.get("adm4"):
            return cached["adm4"]

        provinces = await self._get_provinces()
        if not provinces:
            return None

        target = (city or "").strip().lower()
        target_no_prefix = re.sub(r"^(kota|kabupaten|kab\.?)\s+", "", target)

        # 1) Cari provinsi
        prov_candidates: list[dict] = []
        for p in provinces:
            pname = (p.get("name") or "").lower()
            if province and pname == province.strip().lower():
                prov_candidates = [p]
                break
            if target == pname or (len(target_no_prefix) >= 4 and target_no_prefix in pname):
                prov_candidates.append(p)
        if not prov_candidates:
            # nama kota bisa jadi provinsi dengan nama lain; coba semua provinsi
            prov_candidates = provinces

        # 2) Cari regency (kota/kabupaten) di provinsi kandidat
        regency_matches: list[tuple[dict, dict]] = []  # (province, regency)
        for p in prov_candidates[:38]:
            try:
                r = await self.http.fetch_json(
                    f"https://wilayah.id/api/regencies/{p['code']}.json",
                    source="wilayah.id",
                    cache_ns="__wilayah", cache_key=f"reg_{p['code']}",
                    ttl=config.TTL_ADM4,
                )
            except ProviderError:
                continue
            for reg in r.data.get("data", []):
                rname = (reg.get("name") or "").lower()
                rname_no_prefix = re.sub(r"^(kota|kabupaten|kab\.?)\s+", "", rname)
                if (target == rname or target == rname_no_prefix
                        or target_no_prefix == rname_no_prefix
                        or (len(target_no_prefix) >= 4 and target_no_prefix in rname_no_prefix)):
                    regency_matches.append((p, reg))
            if regency_matches:
                break

        if not regency_matches:
            return None

        prov, reg = regency_matches[0]
        # 3) Ambil district pertama, lalu village pertama
        try:
            d = await self.http.fetch_json(
                f"https://wilayah.id/api/districts/{reg['code']}.json",
                source="wilayah.id",
                cache_ns="__wilayah", cache_key=f"dist_{reg['code']}",
                ttl=config.TTL_ADM4,
            )
            districts = d.data.get("data", [])
            if not districts:
                return None
            dist = districts[0]
            v = await self.http.fetch_json(
                f"https://wilayah.id/api/villages/{dist['code']}.json",
                source="wilayah.id",
                cache_ns="__wilayah", cache_key=f"vil_{dist['code']}",
                ttl=config.TTL_ADM4,
            )
            villages = v.data.get("data", [])
            if villages:
                return villages[0]["code"]
        except ProviderError:
            return None
        return None

    # ------------------------------------------------------------- geocoding --
    async def geocode_city(self, city: str, lang: str = "id") -> list[dict[str, Any]]:
        """Nama kota → kandidat lokasi (Open-Meteo Geocoding, utamakan ID)."""
        key = self._cache_key(city, lang)
        cached = await self._get_cached("__geocode", key, config.TTL_GEOCODE)
        if cached is not None:
            return cached

        results: list[dict[str, Any]] = []
        try:
            r = await self.http.fetch_json(
                "https://geocoding-api.open-meteo.com/v1/search",
                source="Open-Meteo Geocoding",
                params={"name": city, "count": 10, "language": lang, "format": "json"},
                cache_ns="__geocode_raw", cache_key=key, ttl=config.TTL_GEOCODE,
            )
            raw = r.data.get("results", []) if isinstance(r.data, dict) else []
        except ProviderError as exc:
            logger.warning("geocoding gagal untuk '%s': %s", city, exc)
            raw = []

        for item in raw:
            lat, lon = item.get("latitude"), item.get("longitude")
            if lat is None or lon is None:
                continue   # kandidat rusak tanpa koordinat → jangan sampai crash
            results.append({
                "name": item.get("name") or city,
                "lat": lat,
                "lon": lon,
                "country": item.get("country") or "",
                "country_code": item.get("country_code") or "",
                "admin1": item.get("admin1") or "",
                "timezone": item.get("timezone") or config.DEFAULT_TIMEZONE,
                "population": item.get("population") or 0,
                "elevation": item.get("elevation"),
            })

        # Urutkan: Indonesia dulu, lalu populasi terbesar
        results.sort(key=lambda x: (x["country_code"] != "ID", -(x.get("population") or 0)))
        await self._put_cache("__geocode", key, results)
        return results

    async def geocode_city_fallback_wttr(self, city: str) -> Optional[dict[str, Any]]:
        """Fallback terakhir: wttr.in (kadang lebih paham nama lokal)."""
        try:
            r = await self.http.fetch_json(
                f"https://wttr.in/{city}",
                source="wttr.in",
                params={"format": "j1"},
                cache_ns="__wttr_geo", cache_key=city, ttl=config.TTL_GEOCODE,
            )
            d = r.data
            areas = d.get("nearest_area") or []
            if not areas:
                return None
            a = areas[0]
            def _val(field: str) -> str:
                raw = a.get(field) or []
                return raw[0].get("value", "") if raw and isinstance(raw[0], dict) else ""
            name = _val("areaName") or city
            return {
                "name": name,
                "lat": float(a.get("latitude") or 0),
                "lon": float(a.get("longitude") or 0),
                "admin1": _val("region"),
                "country": _val("country"),
                "country_code": "",
                "timezone": config.DEFAULT_TIMEZONE,
                "population": 0,
                "elevation": None,
            }
        except (ProviderError, ValueError, TypeError) as exc:
            logger.debug("wttr geocode fallback gagal: %s", exc)
            return None

    # ------------------------------------------------------------ main entry --
    async def resolve(self, query: str, lang: str = "id") -> tuple[Location, list[Location]]:
        """query → (lokasi terbaik, daftar kandidat kalau ambigu).

        Raise InvalidQuery kalau query tidak valid, ProviderError kalau semua
        sumber gagal.
        """
        query = validate_city_text(query)
        coords = parse_coords(query)
        if coords:
            lat, lon = coords
            rev = await self.reverse_name(lat, lon, lang)
            name = rev["name"] if rev else query
            admin1 = rev.get("admin1", "") if rev else ""
            loc = Location(
                query=f"{lat},{lon}", name=name, lat=lat, lon=lon,
                timezone=config.DEFAULT_TIMEZONE,
                country="Indonesia" if rev else "",
                admin1=admin1,
                adm4=rev.get("adm4") if rev else None,
                geocode_source=rev.get("source", "") if rev else "coordinates",
                is_coords=True,
            )
            return loc, []

        candidates = await self.geocode_city(query, lang)
        if not candidates:
            fb = await self.geocode_city_fallback_wttr(query)
            if fb:
                candidates = [fb]
        if not candidates:
            raise ProviderError("Open-Meteo Geocoding", "kota tidak ditemukan")

        target = query.lower()
        target_plain = re.sub(r"^(kota|kabupaten|kab\.?)\s+", "", target)

        # Kata yang menandakan fasilitas, bukan kota yang bisa dipilih user.
        _NOT_A_CITY = (
            "bandar udara", "bandara", "airport", "stasiun", "terminal",
            "pelabuhan", "port ", "harbour", "harbor", "universitas", "university",
            "rumah sakit", "hospital", "hotel", "mall",
        )

        def _name_tier(c: dict[str, Any]) -> int:
            """0 = persis, 1 = diawali, 2 = mengandung, 3 = tidak cocok."""
            name = (c.get("name") or "").lower()
            name_plain = re.sub(r"^(kota|kabupaten|kab\.?)\s+", "", name)
            if name_plain == target_plain:
                return 0
            if name_plain.startswith(target_plain):
                return 1
            if target_plain in name_plain:
                return 2
            return 3

        def _is_facility(c: dict[str, Any]) -> int:
            name = (c.get("name") or "").lower()
            return 1 if any(w in name for w in _NOT_A_CITY) else 0

        def score(c: dict[str, Any]) -> tuple:
            return (
                0 if c.get("country_code") == "ID" else 1,
                _is_facility(c),
                _name_tier(c),
                -(c.get("population") or 0),
            )

        # PENTING: tempat berpopulasi 0 sering kali desa/duplikat kecil dengan
        # nama yang "persis" — contoh nyata: query "Yogyakarta" dulu memilih
        # desa "Yogyakarta" di Lampung (pop 0) alih-alih kota Yogyakarta
        # (375 ribu). Karena itu, kalau ADA kandidat berpopulasi > 0 yang
        # namanya cocok, kandidat pop 0 tidak boleh menang.
        populated = [c for c in candidates
                     if (c.get("population") or 0) > 0 and _name_tier(c) <= 2]
        pool = populated or candidates
        pool.sort(key=score)
        rest = [c for c in candidates if c not in pool]
        rest.sort(key=score)
        candidates = pool + rest

        def to_location(c: dict[str, Any]) -> Location:
            name = clean_place_name(c.get("name") or "")
            admin1 = clean_place_name(c.get("admin1") or "")
            # "DI Yogyakarta" adalah provinsi, nama kotanya Yogyakarta
            if name.lower() in ("di yogyakarta", "yogyakarta") and admin1.lower() == "yogyakarta":
                name = "Yogyakarta"
            return Location(
                query=query, name=name, lat=float(c["lat"]), lon=float(c["lon"]),
                timezone=c.get("timezone") or config.DEFAULT_TIMEZONE,
                country=c.get("country") or "", admin1=admin1,
                elevation_m=c.get("elevation"),
                geocode_source="Open-Meteo",
            )

        best = candidates[0]
        loc = to_location(best)
        await self._attach_adm4([loc])

        # Kandidat ambigu: nama sama persis tapi beda provinsi DAN populasinya
        # sebanding (mis. banyak "Bandung" kecil). Hanya tawarkan pilihan kalau
        # memang membingungkan (top-2 tanpa populasi dominan).
        top_pop = best.get("population") or 0
        rivals = [
            c for c in candidates[1:6]
            if (c.get("name") or "").lower() == (best.get("name") or "").lower()
            and (c.get("population") or 0) >= top_pop * 0.5
            and c.get("admin1") != best.get("admin1")
        ]
        if rivals and top_pop == 0:
            others = [to_location(c) for c in rivals]
            return loc, others
        return loc, []

    async def _attach_adm4(self, locs: list[Location]) -> None:
        """Lengkapi kode adm4 BMKG (wajib untuk prakiraan resmi per desa).

        Dua jalur, karena nama dari geocoder sering tidak sama dengan nama
        wilayah administratif:
          1. Cocokkan nama kota + provinsi ke rantai wilayah.id.
          2. Kalau gagal, reverse-geocode koordinat lalu coba nama hasilnya
             (contoh: "Labuanbajo" → reverse memberi "Komodo"/"Labuan Bajo"
             yang akhirnya cocok dengan kabupaten).
        """
        for loc in locs:
            if loc.adm4:
                continue
            if loc.country and loc.country.lower() not in ("indonesia", "id"):
                continue
            adm4 = None
            try:
                adm4 = await self.resolve_adm4(loc.name, loc.admin1)
            except Exception:  # noqa: BLE001
                adm4 = None
            if not adm4:
                # Coba tanpa provinsi (nama provinsi dari geocoder sering
                # memakai format lama, mis. "Daerah Tingkat I Nusa Tenggara Timur").
                try:
                    adm4 = await self.resolve_adm4(loc.name, "")
                except Exception:  # noqa: BLE001
                    adm4 = None
            if not adm4:
                try:
                    rev = await self.reverse_name(loc.lat, loc.lon, "id")
                except Exception:  # noqa: BLE001
                    rev = None
                if rev and rev.get("adm4"):
                    adm4 = rev["adm4"]
                elif rev:
                    # Urutan penting: kabupaten/kota administratif lebih besar
                    # peluangnya cocok dengan wilayah.id daripada nama lokal.
                    for cand in (rev.get("county"), rev.get("locality"),
                                 rev.get("name")):
                        if not cand:
                            continue
                        try:
                            adm4 = await self.resolve_adm4(cand, rev.get("admin1") or "")
                        except Exception:  # noqa: BLE001
                            adm4 = None
                        if not adm4:
                            try:
                                adm4 = await self.resolve_adm4(cand, "")
                            except Exception:  # noqa: BLE001
                                adm4 = None
                        if adm4:
                            break
                if not adm4:
                    # Last resort: Nominatim (zoom 10) — county = kabupaten.
                    nom = await self._reverse_nominatim(loc.lat, loc.lon)
                    if nom:
                        for cand in (nom.get("county"), nom.get("city"), nom.get("name")):
                            if not cand:
                                continue
                            try:
                                adm4 = await self.resolve_adm4(cand, nom.get("state") or "")
                            except Exception:  # noqa: BLE001
                                adm4 = None
                            if not adm4:
                                try:
                                    adm4 = await self.resolve_adm4(cand, "")
                                except Exception:  # noqa: BLE001
                                    adm4 = None
                            if adm4:
                                break
            if adm4:
                loc.adm4 = adm4


class InvalidCityError(InvalidQuery):
    pass
