# -*- coding: utf-8 -*-
"""Cache disk berlapis (JSON) dengan TTL, stale-fallback, dan tulis atomic.

Kenapa file JSON, bukan Redis/SQLite?
  - Nol dependency eksternal, nol proses tambahan, cocok untuk VPS kecil.
  - Tulis atomic (tmp + os.replace) → tidak pernah corrupt walau crash.
  - Stale-fallback: saat API sumber down, data lama tetap dipakai dan
    ditandai `stale=True` supaya UI bisa jujur ke user.

Semua operasi I/O dibungkus asyncio.to_thread oleh pemanggil (lihat
core/http.py) supaya tidak memblokir event loop.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("weatherbot.cache")

_SAFE = re.compile(r"[^a-zA-Z0-9_.-]")


@dataclass(slots=True)
class CacheHit:
    data: Any
    stale: bool
    age: float


class DiskCache:
    def __init__(self, root: Path, max_stale_age: int = 3 * 86400):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.max_stale_age = max_stale_age
        self._hits = 0
        self._misses = 0
        self._stale_hits = 0

    # ------------------------------------------------------------------ path --
    def _path(self, namespace: str, key: str) -> Path:
        ns = _SAFE.sub("_", namespace)[:40]
        safe_key = _SAFE.sub("_", key)[:160]
        # Sub-folder per namespace supaya direktori tidak berisi ribuan file.
        folder = self.root / ns
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{safe_key}.json"

    # ------------------------------------------------------------------- API --
    def get(self, namespace: str, key: str, ttl: float) -> Optional[CacheHit]:
        path = self._path(namespace, key)
        if not path.exists():
            self._misses += 1
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("cache rusak %s/%s: %s", namespace, key, exc)
            self._misses += 1
            return None

        cached_at = float(payload.get("_cached_at") or 0)
        age = time.time() - cached_at
        if age > self.max_stale_age:
            self._misses += 1
            return None
        stale = age > ttl
        if stale:
            self._stale_hits += 1
        else:
            self._hits += 1
        return CacheHit(data=payload.get("data"), stale=stale, age=age)

    def set(self, namespace: str, key: str, data: Any) -> None:
        path = self._path(namespace, key)
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_text(
                json.dumps(
                    {"_cached_at": time.time(), "data": data},
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
                encoding="utf-8",
            )
            os.replace(tmp, path)
        except (OSError, TypeError, ValueError) as exc:
            logger.warning("gagal tulis cache %s/%s: %s", namespace, key, exc)
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    def delete(self, namespace: str, key: str) -> None:
        self._path(namespace, key).unlink(missing_ok=True)

    def purge_older_than(self, seconds: float) -> int:
        """Hapus file cache yang lebih tua dari `seconds`. Return jumlah file."""
        cutoff = time.time() - seconds
        removed = 0
        for folder in self.root.iterdir():
            if not folder.is_dir():
                continue
            for f in folder.glob("*.json"):
                try:
                    if f.stat().st_mtime < cutoff:
                        f.unlink()
                        removed += 1
                except OSError:
                    continue
        return removed

    def stats(self) -> dict[str, int]:
        files = 0
        size = 0
        for folder in self.root.iterdir():
            if not folder.is_dir():
                continue
            for f in folder.glob("*.json"):
                files += 1
                try:
                    size += f.stat().st_size
                except OSError:
                    pass
        return {
            "files": files,
            "bytes": size,
            "hits": self._hits,
            "misses": self._misses,
            "stale_hits": self._stale_hits,
        }
