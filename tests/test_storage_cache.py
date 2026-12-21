# -*- coding: utf-8 -*-
"""Tes storage JSON + cache disk: durability, migrasi, index, atomic write."""
from __future__ import annotations

import json
import time

import pytest

from core.cache import DiskCache
from core.storage import SCHEMA_VERSION, JSONStorage


@pytest.fixture
def storage(tmp_path):
    st = JSONStorage(tmp_path / "users.json", flush_interval=0.05)
    yield st
    st.flush()


class TestStorageBasics:
    def test_new_user_has_schema(self, storage):
        user = storage.get_user(1)
        assert user["schema"] == SCHEMA_VERSION
        assert user["lang"] in ("id", "en")
        assert user["favorites"] == []

    def test_update_persists(self, storage, tmp_path):
        storage.update_user(1, lang="en", unit="f")
        storage.flush()
        raw = json.loads((tmp_path / "users.json").read_text())
        assert raw["users"]["1"]["lang"] == "en"
        assert raw["users"]["1"]["unit"] == "f"

    def test_reload_from_disk(self, tmp_path):
        path = tmp_path / "users.json"
        st1 = JSONStorage(path, flush_interval=0.05)
        st1.update_user(7, last_city="Bandung")
        st1.flush()
        st2 = JSONStorage(path, flush_interval=0.05)
        assert st2.get_user(7)["last_city"] == "Bandung"
        st2.flush()

    def test_corrupt_file_recovered_from_backup(self, tmp_path):
        path = tmp_path / "users.json"
        st = JSONStorage(path, flush_interval=0.05)
        st.update_user(1, last_city="Jakarta")
        st.flush()
        st.update_user(1, last_city="Bandung")
        st.flush()          # membuat .bak berisi versi sebelumnya
        path.write_text("{ ini bukan json")
        st2 = JSONStorage(path, flush_interval=0.05)
        user = st2.get_user(1)
        assert user["last_city"] in ("Jakarta", "Bandung")
        st2.flush()

    def test_unknown_fields_preserved(self, storage):
        storage.update_user(1, custom_field={"a": 1})
        assert storage.get_user(1)["custom_field"] == {"a": 1}

    def test_returns_copy_not_reference(self, storage):
        user = storage.get_user(1)
        user["lang"] = "en"
        assert storage.get_user(1)["lang"] != "en"


class TestFavorites:
    def test_add_and_dedup(self, storage):
        entry = {"name": "Bandung", "lat": -6.9, "lon": 107.6}
        storage.add_favorite(1, entry)
        storage.add_favorite(1, entry)
        assert len(storage.get_user(1)["favorites"]) == 1

    def test_add_limit(self, storage):
        for i in range(30):
            storage.add_favorite(1, {"name": f"Kota{i}", "lat": 0.0, "lon": 0.0})
        assert len(storage.get_user(1)["favorites"]) <= 20

    def test_remove(self, storage):
        storage.add_favorite(1, {"name": "Bandung", "lat": -6.9, "lon": 107.6})
        storage.remove_favorite(1, "Bandung")
        assert storage.get_user(1)["favorites"] == []

    def test_reorder(self, storage):
        for name in ("A", "B", "C"):
            storage.add_favorite(1, {"name": name, "lat": 0.0, "lon": 0.0})
        storage.reorder_favorites(1, ["C", "A", "B"])
        names = [f["name"] for f in storage.get_user(1)["favorites"]]
        assert names == ["C", "A", "B"]


class TestIndexAndQueries:
    def test_users_with_daily(self, storage):
        storage.update_user(1, daily_notify={"enabled": True, "hour": 6})
        storage.update_user(2, daily_notify={"enabled": False})
        ids = [u["user_id"] for u in storage.users_with_daily()]
        assert ids == [1]

    def test_users_with_quake(self, storage):
        storage.update_user(3, quake_alert={"enabled": True})
        ids = [u["user_id"] for u in storage.users_with_quake()]
        assert ids == [3]

    def test_blocked_user_excluded(self, storage):
        storage.update_user(4, aqi_alert={"enabled": True})
        storage.set_blocked(4, True)
        assert storage.users_with_aqi() == []

    def test_index_updates_on_toggle(self, storage):
        storage.update_user(5, nowcast_alert={"enabled": True})
        assert [u["user_id"] for u in storage.users_with_nowcast()] == [5]
        storage.update_user(5, nowcast_alert={"enabled": False})
        assert storage.users_with_nowcast() == []

    def test_all_user_ids(self, storage):
        for i in (1, 2, 3):
            storage.get_user(i)
        assert sorted(storage.all_user_ids()) == [1, 2, 3]


class TestResetAndMeta:
    def test_reset_keeps_identity_fields(self, storage):
        storage.update_user(1, lang="en", last_city="Bandung",
                            favorites=[{"name": "X", "lat": 0, "lon": 0}])
        fresh = storage.reset_user(1)
        assert fresh["lang"] == "id"
        assert fresh["favorites"] == []
        assert fresh["last_city"] is None

    def test_meta_roundtrip(self, storage):
        storage.set_meta("quake_baseline", "abc")
        assert storage.get_meta("quake_baseline") == "abc"
        assert storage.get_meta("missing", "dflt") == "dflt"

    def test_stats_shape(self, storage):
        storage.get_user(1)
        s = storage.stats()
        for key in ("total_users", "favorites", "requests"):
            assert key in s


class TestCache:
    def test_set_get(self, tmp_cache):
        tmp_cache.set("ns", "k", {"v": 1})
        hit = tmp_cache.get("ns", "k", ttl=60)
        assert hit is not None and hit.data == {"v": 1} and not hit.stale

    def test_miss(self, tmp_cache):
        assert tmp_cache.get("ns", "nope", ttl=60) is None

    def test_stale_flag(self, tmp_cache):
        tmp_cache.set("ns", "k", {"v": 1})
        hit = tmp_cache.get("ns", "k", ttl=-1)
        assert hit is not None and hit.stale

    def test_max_stale_age(self, tmp_path):
        cache = DiskCache(tmp_path / "c", max_stale_age=0)
        cache.set("ns", "k", {"v": 1})
        time.sleep(0.01)
        assert cache.get("ns", "k", ttl=60) is None

    def test_corrupt_file_ignored(self, tmp_cache, tmp_path):
        tmp_cache.set("ns", "k", {"v": 1})
        # cari file-nya lalu rusak
        files = list((tmp_path / "cache").rglob("*.json"))
        assert files
        files[0].write_text("{rusak")
        assert tmp_cache.get("ns", "k", ttl=60) is None

    def test_namespace_isolation(self, tmp_cache):
        tmp_cache.set("a", "k", 1)
        tmp_cache.set("b", "k", 2)
        assert tmp_cache.get("a", "k", 60).data == 1
        assert tmp_cache.get("b", "k", 60).data == 2

    def test_purge_older_than(self, tmp_cache):
        tmp_cache.set("ns", "k", {"v": 1})
        removed = tmp_cache.purge_older_than(0)
        assert removed >= 1
        assert tmp_cache.get("ns", "k", 60) is None

    def test_stats(self, tmp_cache):
        tmp_cache.set("ns", "k", {"v": 1})
        tmp_cache.get("ns", "k", 60)
        s = tmp_cache.stats()
        assert s["files"] >= 1 and s["bytes"] > 0

    def test_atomic_write_no_temp_left(self, tmp_cache, tmp_path):
        for i in range(5):
            tmp_cache.set("ns", f"k{i}", {"v": i})
        leftovers = [p for p in (tmp_path / "cache").rglob("*") if p.suffix == ".tmp"]
        assert leftovers == []
