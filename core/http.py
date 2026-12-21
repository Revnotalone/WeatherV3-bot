# -*- coding: utf-8 -*-
"""Klien HTTP async tunggal untuk semua provider.

Fitur:
  - httpx.AsyncClient dengan connection pooling + HTTP/2 opsional.
  - Retry eksponensial untuk 429/5xx/timeout/network error.
  - Rate limiter token-bucket per host (menghormati kebijakan Nominatim 1 rps,
    Open-Meteo ~600/menit, BMKG, dsb).
  - Cache disk otomatis dengan stale-fallback.
  - Tidak pernah menelan error tanpa jejak: semua kegagalan di-log + dilempar
    sebagai ProviderError supaya pemanggil bisa memutuskan fallback.

Semua provider WAJIB lewat kelas ini, tidak ada `httpx.get()` liar di tempat
lain, supaya rate limit & cache dijamin konsisten.
"""
from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

import config
from core.cache import DiskCache

logger = logging.getLogger("weatherbot.http")


class ProviderError(Exception):
    """Kegagalan provider data (network, status, parse)."""

    def __init__(self, source: str, message: str, *, status: Optional[int] = None):
        self.source = source
        self.status = status
        super().__init__(f"[{source}] {message}")


@dataclass
class FetchResult:
    data: Any
    stale: bool = False
    age: float = 0.0
    source: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class _TokenBucket:
    """Token bucket sederhana, aman untuk single event loop."""

    __slots__ = ("rate", "capacity", "tokens", "updated", "_lock")

    def __init__(self, rate: float, capacity: int):
        self.rate = max(rate, 0.1)
        self.capacity = max(capacity, 1)
        self.tokens = float(capacity)
        self.updated = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            while True:
                now = time.monotonic()
                elapsed = now - self.updated
                if elapsed > 0:
                    self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
                    self.updated = now
                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return
                wait = (1.0 - self.tokens) / self.rate
                await asyncio.sleep(min(wait, 2.0))


class HttpClient:
    """Singleton-ish klien HTTP. Buat satu instance di bot.py, inject ke provider."""

    def __init__(self, cache: DiskCache, *, transport: Optional[httpx.AsyncBaseTransport] = None):
        self.cache = cache
        self._transport = transport   # hook tes (httpx.MockTransport)
        self._buckets: dict[str, _TokenBucket] = {}
        self._client: Optional[httpx.AsyncClient] = None
        self._closed = False
        self.request_count = 0
        self.error_count = 0
        self.cache_hits = 0
        # Sumber yang datanya diambil dari cache basi (dipakai agregator untuk
        # menandai laporan sebagai "stale" secara jujur).
        self.stale_sources: set[str] = set()

    # ------------------------------------------------------------- lifecycle --
    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            limits = httpx.Limits(
                max_connections=config.HTTP_MAX_CONNECTIONS,
                max_keepalive_connections=config.HTTP_MAX_KEEPALIVE,
            )
            timeout = httpx.Timeout(
                config.HTTP_TIMEOUT, connect=config.HTTP_CONNECT_TIMEOUT
            )
            self._client = httpx.AsyncClient(
                limits=limits,
                timeout=timeout,
                follow_redirects=True,
                headers={
                    "User-Agent": config.USER_AGENT,
                    "Accept-Encoding": "gzip, deflate",
                },
                http2=False,  # http2 butuh `h2`; tidak wajib, hemat dependency
                transport=self._transport,
            )
        return self._client

    async def aclose(self) -> None:
        self._closed = True
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    # ---------------------------------------------------------- rate limiting --
    def _bucket(self, host: str) -> _TokenBucket:
        bucket = self._buckets.get(host)
        if bucket is None:
            rate, burst = config.RATE_LIMITS.get(host, (5.0, 10))
            bucket = _TokenBucket(rate, burst)
            self._buckets[host] = bucket
        return bucket

    def consume_stale_sources(self, before: Optional[set[str]] = None) -> set[str]:
        """Ambil sumber-sumber basi yang BARU muncul sejak snapshot `before`.

        Dipanggil sekali per laporan supaya penanda "stale" tidak menumpuk
        dari request lama (bug: satu kegagalan pagi hari membuat semua laporan
        seharian ditandai basi).
        """
        current = set(self.stale_sources)
        if before is not None:
            new = current - before
            self.stale_sources -= new
            return new
        self.stale_sources.clear()
        return current

    # ------------------------------------------------------------------ fetch --
    async def fetch_json(
        self,
        url: str,
        *,
        source: str,
        params: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
        cache_ns: Optional[str] = None,
        cache_key: Optional[str] = None,
        ttl: float = 600,
        allow_stale: bool = True,
        timeout: Optional[float] = None,
    ) -> FetchResult:
        """GET JSON dengan cache + retry. Raise ProviderError kalau gagal total."""
        ns = cache_ns or source
        key = cache_key or url + "?" + repr(sorted((params or {}).items()))

        hit = None
        if cache_ns is not None or cache_key is not None:
            hit = await asyncio.to_thread(self.cache.get, ns, key, ttl)
            if hit is not None and not hit.stale:
                self.cache_hits += 1
                return FetchResult(hit.data, stale=False, age=hit.age, source=source)

        try:
            data = await self._request_json(
                url, source=source, params=params, headers=headers, timeout=timeout
            )
        except ProviderError:
            # Sumber sedang down → pakai data cache lama (ditandai stale) supaya
            # bot tetap berguna, bukan menampilkan error kosong.
            if hit is not None and allow_stale:
                logger.warning("%s: gagal, memakai cache %.0f menit lalu",
                               source, hit.age / 60)
                self.stale_sources.add(source)
                return FetchResult(hit.data, stale=True, age=hit.age, source=source)
            raise

        if cache_ns is not None or cache_key is not None:
            await asyncio.to_thread(self.cache.set, ns, key, data)
        return FetchResult(data, stale=False, source=source)

    async def _request_json(
        self,
        url: str,
        *,
        source: str,
        params: Optional[dict[str, Any]],
        headers: Optional[dict[str, str]],
        timeout: Optional[float],
    ) -> Any:
        host = urlparse(url).hostname or ""
        await self._bucket(host).acquire()

        client = self._ensure_client()
        last_error: Optional[Exception] = None

        for attempt in range(1, config.HTTP_MAX_RETRIES + 1):
            self.request_count += 1
            try:
                resp = await client.get(
                    url, params=params, headers=headers, timeout=timeout
                )
            except (httpx.TimeoutException, httpx.NetworkError, httpx.ProtocolError) as exc:
                last_error = exc
                logger.warning("%s: network error (attempt %d): %s", source, attempt, exc)
            else:
                if resp.status_code == 200:
                    try:
                        return resp.json()
                    except ValueError as exc:
                        self.error_count += 1
                        raise ProviderError(source, f"respons bukan JSON: {exc}", status=200) from exc

                if resp.status_code in (429, 500, 502, 503, 504):
                    last_error = ProviderError(
                        source, f"HTTP {resp.status_code}", status=resp.status_code
                    )
                    logger.warning("%s: HTTP %d (attempt %d)", source, resp.status_code, attempt)
                else:
                    self.error_count += 1
                    body = (resp.text or "")[:180].replace("\n", " ")
                    raise ProviderError(
                        source, f"HTTP {resp.status_code}: {body}", status=resp.status_code
                    )

            if attempt < config.HTTP_MAX_RETRIES:
                delay = config.HTTP_BACKOFF_BASE * (2 ** (attempt - 1))
                delay += random.uniform(0, 0.35)
                await asyncio.sleep(delay)

        self.error_count += 1
        raise ProviderError(source, f"gagal setelah {config.HTTP_MAX_RETRIES} percobaan: {last_error}")

    async def fetch_bytes(
        self,
        url: str,
        *,
        source: str,
        params: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
        cache_ns: Optional[str] = None,
        cache_key: Optional[str] = None,
        ttl: float = 600,
        timeout: Optional[float] = None,
    ) -> FetchResult:
        """Untuk aset biner (tile peta, GIF radar). Cache disimpan sebagai base64."""
        import base64

        ns = cache_ns or source
        key = cache_key or url
        if cache_ns is not None or cache_key is not None:
            hit = await asyncio.to_thread(self.cache.get, ns, key, ttl)
            if hit is not None and not hit.stale:
                try:
                    self.cache_hits += 1
                    return FetchResult(
                        base64.b64decode(hit.data), stale=False, age=hit.age, source=source
                    )
                except Exception:  # noqa: BLE001 - cache korup, abaikan
                    pass

        host = urlparse(url).hostname or ""
        await self._bucket(host).acquire()
        client = self._ensure_client()
        last_error: Optional[Exception] = None
        stale_hit = None
        if cache_ns is not None or cache_key is not None:
            stale_hit = await asyncio.to_thread(self.cache.get, ns, key, ttl)
        for attempt in range(1, config.HTTP_MAX_RETRIES + 1):
            self.request_count += 1
            try:
                resp = await client.get(url, params=params, headers=headers, timeout=timeout)
                if resp.status_code == 200:
                    content = resp.content
                    if cache_ns is not None or cache_key is not None:
                        await asyncio.to_thread(
                            self.cache.set, ns, key, base64.b64encode(content).decode("ascii")
                        )
                    return FetchResult(content, stale=False, source=source)
                if resp.status_code in (429, 500, 502, 503, 504):
                    last_error = ProviderError(source, f"HTTP {resp.status_code}", status=resp.status_code)
                else:
                    raise ProviderError(source, f"HTTP {resp.status_code}", status=resp.status_code)
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
            if attempt < config.HTTP_MAX_RETRIES:
                await asyncio.sleep(config.HTTP_BACKOFF_BASE * (2 ** (attempt - 1)))

        self.error_count += 1
        if stale_hit is not None:
            try:
                return FetchResult(
                    base64.b64decode(stale_hit.data), stale=True,
                    age=stale_hit.age, source=source,
                )
            except Exception:  # noqa: BLE001
                pass
        raise ProviderError(source, f"gagal ambil biner: {last_error}")

    # ------------------------------------------------------------------ stats --
    def stats(self) -> dict[str, Any]:
        return {
            "requests": self.request_count,
            "errors": self.error_count,
            "cache_hits": self.cache_hits,
            "cache": self.cache.stats(),
            "hosts": len(self._buckets),
        }
