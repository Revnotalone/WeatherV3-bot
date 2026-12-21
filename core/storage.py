# -*- coding: utf-8 -*-
"""Penyimpanan user berbasis JSON — atomic, thread-safe, dan async-friendly.

Perbaikan dibanding v1:
  - Tulis TIDAK lagi sinkron di event loop: perubahan ditandai "dirty" dan
    di-flush oleh task background (debounce 1,5 detik), plus flush paksa saat
    shutdown. Jadi 10.000 user tidak memperlambat handler.
  - Skema user punya versi + migrasi otomatis, jadi update bot tidak
    menghapus data lama.
  - Backup ganda (.bak) + recovery otomatis kalau JSON korup.
  - Index in-memory untuk query scheduler (daily/quake/nowcast/extreme/aqi)
    supaya tidak scan seluruh dict tiap tick.
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Optional

import config

logger = logging.getLogger("weatherbot.storage")

SCHEMA_VERSION = 3

DEFAULT_USER: dict[str, Any] = {
    "schema": SCHEMA_VERSION,
    # identitas & preferensi
    "lang": config.DEFAULT_LANG,
    "unit": "c",
    "wind_unit": "kmh",
    "rain_unit": "mm",
    "timezone": config.DEFAULT_TIMEZONE,
    "render_mode": "html",       # html | md
    "compact": False,            # tampilan ringkas
    # lokasi
    "favorites": [],             # list[{"name","lat","lon","adm4","tz"}]
    "last_city": None,           # label tampilan
    "last_query": None,          # query asli (nama atau "lat,lon")
    "last_lat": None,
    "last_lon": None,
    "last_adm4": None,
    "last_tz": config.DEFAULT_TIMEZONE,
    # notifikasi
    "daily_notify": {
        "enabled": False,
        "hour": 6,
        "minute": 0,
        "city": None,
        "last_sent_date": None,
    },
    "quake_alert": {
        "enabled": False,
        "min_magnitude": config.DEFAULT_QUAKE_MIN_MAG,
        "radius_km": config.DEFAULT_QUAKE_RADIUS_KM,
        "region_keyword": None,
        "last_alerted_id": None,
    },
    "nowcast_alert": {
        "enabled": False,
        "city": None,
        "threshold_pct": 60,
        "last_sent_at": None,
        "last_key": None,
    },
    "extreme_alert": {
        "enabled": False,
        "city": None,
        "last_sent_at": None,
    },
    "aqi_alert": {
        "enabled": False,
        "city": None,
        "threshold": config.DEFAULT_AQI_ALERT,
        "last_sent_at": None,
    },
    # meta
    "created_at": None,
    "updated_at": None,
    "blocked": False,
    "request_count": 0,
    "last_seen": None,
}


def _migrate(user: dict[str, Any]) -> dict[str, Any]:
    """Isi field baru tanpa menimpa data user yang sudah ada."""
    version = int(user.get("schema") or 1)
    if version >= SCHEMA_VERSION:
        return user

    # v1 -> v2: favorites string -> dict
    favs = user.get("favorites") or []
    if favs and isinstance(favs[0], str):
        user["favorites"] = [{"name": f, "lat": None, "lon": None, "adm4": None, "tz": None} for f in favs]

    # v2 -> v3: alert baru + unit angin/hujan
    user.setdefault("nowcast_alert", copy.deepcopy(DEFAULT_USER["nowcast_alert"]))
    user.setdefault("aqi_alert", copy.deepcopy(DEFAULT_USER["aqi_alert"]))
    user.setdefault("wind_unit", "kmh")
    user.setdefault("rain_unit", "mm")
    user.setdefault("render_mode", "html")
    user.setdefault("compact", False)
    user.setdefault("last_query", user.get("last_city"))
    user.setdefault("last_adm4", None)
    user.setdefault("last_tz", config.DEFAULT_TIMEZONE)

    # Isi SEMUA field default yang belum ada. Tanpa ini user lama bisa
    # kehilangan kunci (mis. "favorites") dan handler yang mengindeks
    # langsung akan KeyError — bot crash untuk user lama saja.
    for key, value in DEFAULT_USER.items():
        if key not in user:
            user[key] = copy.deepcopy(value)
        elif isinstance(value, dict) and isinstance(user.get(key), dict):
            for sub_key, sub_value in value.items():
                user[key].setdefault(sub_key, copy.deepcopy(sub_value))

    user["schema"] = SCHEMA_VERSION
    return user


class JSONStorage:
    """Penyimpanan user + meta. Aman dipakai dari banyak task async."""

    def __init__(self, path: Path, flush_interval: float = 1.5):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.flush_interval = flush_interval
        self._lock = threading.RLock()
        self._dirty = False
        self._flush_task: Optional[asyncio.Task] = None
        self._closing = False
        self._data: dict[str, Any] = {
            "schema": SCHEMA_VERSION,
            "users": {},
            "_meta": {
                "last_alerted_quake_id": None,
                "last_global_quake_ts": None,
                "boot_ts": time.time(),
                "total_requests": 0,
            },
        }
        self._load()
        self._rebuild_index()

    # ------------------------------------------------------------- lifecycle --
    def start_flusher(self) -> None:
        if self._flush_task is None or self._flush_task.done():
            self._flush_task = asyncio.create_task(self._flusher())

    async def _flusher(self) -> None:
        try:
            while not self._closing:
                await asyncio.sleep(self.flush_interval)
                if self._dirty:
                    await asyncio.to_thread(self._save)
        except asyncio.CancelledError:
            pass

    async def aclose(self) -> None:
        self._closing = True
        if self._flush_task:
            self._flush_task.cancel()
            try:
                await self._flush_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        if self._dirty:
            await asyncio.to_thread(self._save)

    # ------------------------------------------------------------------- I/O --
    def _load(self) -> None:
        with self._lock:
            if not self.path.exists():
                self._save_unlocked()
                return
            for candidate in (self.path, self.path.with_suffix(".json.bak")):
                if not candidate.exists():
                    continue
                try:
                    raw = candidate.read_text(encoding="utf-8")
                    data = json.loads(raw)
                    if not isinstance(data, dict) or not isinstance(data.get("users"), dict):
                        # Bentuk salah (mis. "users": []) akan meledak di
                        # .items() saat load → bot gagal start. Perlakukan
                        # seperti file rusak supaya backup bisa dipakai.
                        raise ValueError("struktur tidak valid")
                    self._data = data
                    self._data.setdefault("_meta", {})
                    self._data.setdefault("schema", SCHEMA_VERSION)
                    for uid, user in list(self._data["users"].items()):
                        if not isinstance(user, dict):
                            raise ValueError(f"data user {uid} bukan objek")
                        self._data["users"][uid] = _migrate(user)
                    if candidate != self.path:
                        logger.warning("Data dipulihkan dari backup %s", candidate.name)
                    return
                except (json.JSONDecodeError, OSError, ValueError) as exc:
                    logger.error("Gagal baca %s: %s", candidate, exc)
            logger.error("Semua kandidat data rusak — mulai dari kosong.")
            self._data = {
                "schema": SCHEMA_VERSION,
                "users": {},
                "_meta": {"last_alerted_quake_id": None, "boot_ts": time.time()},
            }

    @staticmethod
    def _is_meaningful(raw: bytes) -> bool:
        """Apakah isi file layak dijadikan backup?

        File kosong hasil inisialisasi ({"users": {}}) atau file rusak tidak
        boleh menimpa backup yang baik — dulu .bak pertama selalu kosong
        sehingga "pemulihan berhasil" tapi semua user hilang.
        """
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return False
        return isinstance(data, dict) and isinstance(data.get("users"), dict) \
            and bool(data["users"])

    def _save_unlocked(self) -> None:
        tmp = self.path.with_suffix(".json.tmp")
        try:
            backup = self.path.with_suffix(".json.bak")
            if self.path.exists():
                raw_old = self.path.read_bytes()
                if self._is_meaningful(raw_old):
                    backup.write_bytes(raw_old)
            tmp.write_text(
                json.dumps(self._data, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
            os.replace(tmp, self.path)
            # Flush pertama yang berisi data juga langsung membuat backup,
            # supaya kerusakan setelah itu masih bisa dipulihkan.
            if not backup.exists():
                raw_new = self.path.read_bytes()
                if self._is_meaningful(raw_new):
                    backup.write_bytes(raw_new)
        except OSError as exc:
            logger.error("Gagal simpan storage: %s", exc)
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    def _save(self) -> None:
        with self._lock:
            self._save_unlocked()
            self._dirty = False

    def flush(self) -> None:
        """Tulis paksa ke disk (sinkron). Dipakai saat shutdown & di tes."""
        if self._dirty:
            self._save()

    def _mark_dirty(self) -> None:
        self._dirty = True

    # ---------------------------------------------------------------- index --
    def _rebuild_index(self) -> None:
        """Index in-memory untuk query scheduler cepat."""
        self._idx_daily: set[int] = set()
        self._idx_quake: set[int] = set()
        self._idx_nowcast: set[int] = set()
        self._idx_extreme: set[int] = set()
        self._idx_aqi: set[int] = set()
        for key, user in self._data["users"].items():
            try:
                uid = int(key)
            except ValueError:
                continue
            if user.get("daily_notify", {}).get("enabled"):
                self._idx_daily.add(uid)
            if user.get("quake_alert", {}).get("enabled"):
                self._idx_quake.add(uid)
            if user.get("nowcast_alert", {}).get("enabled"):
                self._idx_nowcast.add(uid)
            if user.get("extreme_alert", {}).get("enabled"):
                self._idx_extreme.add(uid)
            if user.get("aqi_alert", {}).get("enabled"):
                self._idx_aqi.add(uid)

    # ---------------------------------------------------------------- users --
    def _new_user(self) -> dict[str, Any]:
        now = time.time()
        user = copy.deepcopy(DEFAULT_USER)
        user["created_at"] = now
        user["updated_at"] = now
        return user

    def get_user(self, user_id: int) -> dict[str, Any]:
        key = str(user_id)
        with self._lock:
            user = self._data["users"].get(key)
            if user is None:
                user = self._new_user()
                self._data["users"][key] = user
                self._mark_dirty()
            # SELALU kembalikan salinan: dulu user baru mengembalikan referensi
            # langsung ke dict internal, sehingga `u = get_user(1); u["lang"]=..`
            # mengubah storage diam-diam tanpa dirty-flag / tanpa lock.
            return copy.deepcopy(user)

    def touch(self, user_id: int) -> None:
        """Update last_seen + counter tanpa memicu tulis penuh tiap pesan."""
        with self._lock:
            user = self._data["users"].get(str(user_id))
            if user is None:
                return
            user["last_seen"] = time.time()
            user["request_count"] = int(user.get("request_count") or 0) + 1
            self._data["_meta"]["total_requests"] = int(
                self._data["_meta"].get("total_requests") or 0
            ) + 1
            self._mark_dirty()

    def update_user(self, user_id: int, **fields: Any) -> dict[str, Any]:
        key = str(user_id)
        with self._lock:
            user = self._data["users"].get(key)
            if user is None:
                user = self._new_user()
                self._data["users"][key] = user
            for k, v in fields.items():
                if isinstance(v, dict) and isinstance(user.get(k), dict):
                    user[k].update(v)
                else:
                    user[k] = v
            user["updated_at"] = time.time()
            self._mark_dirty()
            self._rebuild_index()
            return copy.deepcopy(user)

    def set_blocked(self, user_id: int, blocked: bool = True) -> None:
        key = str(user_id)
        with self._lock:
            user = self._data["users"].get(key)
            if user is None:
                return
            user["blocked"] = blocked
            user["updated_at"] = time.time()
            self._mark_dirty()

    def delete_user(self, user_id: int) -> bool:
        key = str(user_id)
        with self._lock:
            if key in self._data["users"]:
                del self._data["users"][key]
                self._mark_dirty()
                self._rebuild_index()
                return True
        return False

    def reset_user(self, user_id: int) -> dict[str, Any]:
        """Reset preferensi & notifikasi, tapi PERTAHANKAN favorit? Tidak —
        sesuai teks konfirmasi, favorit & notifikasi ikut dihapus."""
        key = str(user_id)
        with self._lock:
            old = self._data["users"].get(key)
            user = self._new_user()
            if old:
                user["created_at"] = old.get("created_at") or user["created_at"]
            self._data["users"][key] = user
            self._mark_dirty()
            self._rebuild_index()
            return copy.deepcopy(user)

    # ------------------------------------------------------------- favorites --
    def add_favorite(self, user_id: int, entry: dict[str, Any]) -> list[dict[str, Any]]:
        name = (entry.get("name") or "").strip()
        if not name:
            return self.get_user(user_id).get("favorites", [])
        user = self.get_user(user_id)
        favs = list(user.get("favorites") or [])
        for f in favs:
            if (f.get("name") or "").lower() == name.lower():
                return favs
        if len(favs) >= 20:
            return favs
        entry = dict(entry)
        entry["name"] = name
        favs.append(entry)
        self.update_user(user_id, favorites=favs)
        return favs

    def remove_favorite(self, user_id: int, name: str) -> list[dict[str, Any]]:
        user = self.get_user(user_id)
        favs = [
            f for f in (user.get("favorites") or [])
            if (f.get("name") or "").lower() != (name or "").strip().lower()
        ]
        self.update_user(user_id, favorites=favs)
        return favs

    def reorder_favorites(self, user_id: int, order: list[str]) -> list[dict[str, Any]]:
        user = self.get_user(user_id)
        favs = user.get("favorites") or []
        by_name = {(f.get("name") or "").lower(): f for f in favs}
        result = [by_name[n.lower()] for n in order if n.lower() in by_name]
        for f in favs:
            if f not in result:
                result.append(f)
        self.update_user(user_id, favorites=result)
        return result

    # ------------------------------------------------------------ scheduler --
    def _users_by_index(self, index: set[int]) -> list[dict[str, Any]]:
        out = []
        with self._lock:
            for uid in index:
                user = self._data["users"].get(str(uid))
                if user and not user.get("blocked"):
                    entry = copy.deepcopy(user)
                    entry["user_id"] = uid
                    out.append(entry)
        return out

    def users_with_daily(self) -> list[dict[str, Any]]:
        return self._users_by_index(self._idx_daily)

    def users_with_quake(self) -> list[dict[str, Any]]:
        return self._users_by_index(self._idx_quake)

    def users_with_nowcast(self) -> list[dict[str, Any]]:
        return self._users_by_index(self._idx_nowcast)

    def users_with_extreme(self) -> list[dict[str, Any]]:
        return self._users_by_index(self._idx_extreme)

    def users_with_aqi(self) -> list[dict[str, Any]]:
        return self._users_by_index(self._idx_aqi)

    def all_user_ids(self) -> list[int]:
        with self._lock:
            return [int(k) for k in self._data["users"] if k.lstrip("-").isdigit()]

    # ----------------------------------------------------------------- meta --
    def get_meta(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get("_meta", {}).get(key, default)

    def set_meta(self, key: str, value: Any) -> None:
        with self._lock:
            self._data.setdefault("_meta", {})[key] = value
            self._mark_dirty()

    # ---------------------------------------------------------------- stats --
    def stats(self) -> dict[str, Any]:
        with self._lock:
            users = self._data["users"]
            return {
                "total_users": len(users),
                "blocked": sum(1 for u in users.values() if u.get("blocked")),
                "daily": len(self._idx_daily),
                "quake": len(self._idx_quake),
                "nowcast": len(self._idx_nowcast),
                "extreme": len(self._idx_extreme),
                "aqi": len(self._idx_aqi),
                "requests": self._data["_meta"].get("total_requests", 0),
                "favorites": sum(len(u.get("favorites") or []) for u in users.values()),
            }
