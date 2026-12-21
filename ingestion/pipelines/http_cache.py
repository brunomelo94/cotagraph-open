"""JSON over HTTP with an on-disk cache and a request-rate limit (v2 identity APIs).

Identity detail calls (~2k Câmara + ~1.5k Senado) are cached under HTTP_CACHE_DIR
(ingestion/.cache/, gitignored, mounted at /app/.cache) so reruns are fast and offline.
Volatile sources (CEAPS) pass use_cache=False.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Callable, Protocol
from urllib.parse import urlencode

import httpx

log = logging.getLogger("http_cache")

DEFAULT_CACHE_DIR = Path(os.environ.get("HTTP_CACHE_DIR", "/app/.cache"))
DEFAULT_MIN_INTERVAL_S = 0.1  # <= 10 requests/second (spec, Risks)


class JsonGetter(Protocol):
    def get_json(
        self,
        url: str,
        params: dict | None = None,
        *,
        use_cache: bool = True,
        refresh_cache: bool = False,
        redact: Callable[[Any], Any] | None = None,
    ) -> Any: ...


def cache_key(url: str, params: dict | None) -> str:
    query = urlencode(sorted((params or {}).items()))
    return hashlib.sha256(f"{url}?{query}".encode("utf-8")).hexdigest()


class CachedHttp:
    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        cache_dir: Path = DEFAULT_CACHE_DIR / "http",
        min_interval_s: float = DEFAULT_MIN_INTERVAL_S,
        retries: int = 4,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._client = client or httpx.Client(timeout=httpx.Timeout(60.0), follow_redirects=True)
        self.cache_dir = Path(cache_dir)
        self.min_interval_s = min_interval_s
        self.retries = retries
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None
        self.requests = 0

    def get_json(
        self,
        url: str,
        params: dict | None = None,
        *,
        use_cache: bool = True,
        refresh_cache: bool = False,
        redact: Callable[[Any], Any] | None = None,
    ) -> Any:
        path = self.cache_dir / f"{cache_key(url, params)}.json"
        if use_cache and not refresh_cache and path.exists():
            cached = json.loads(path.read_text(encoding="utf-8"))
            return redact(cached) if redact else cached  # legacy caches may predate the redaction
        data = self._fetch(url, params)
        if redact:
            data = redact(data)
        if use_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        return data

    def _wait_turn(self) -> None:
        if self._last_request is not None:
            remaining = self.min_interval_s - (self._clock() - self._last_request)
            if remaining > 0:
                self._sleep(remaining)
        self._last_request = self._clock()

    def _fetch(self, url: str, params: dict | None) -> Any:
        for attempt in range(1, self.retries + 1):
            self._wait_turn()
            self.requests += 1
            try:
                resp = self._client.get(url, params=params, headers={"Accept": "application/json"})
            except httpx.TransportError:
                if attempt == self.retries:
                    raise
                log.warning("transport error on %s (attempt %d), retrying", url, attempt)
                self._sleep(2 ** (attempt - 1))
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt == self.retries:
                    resp.raise_for_status()
                log.warning("HTTP %d on %s (attempt %d), retrying", resp.status_code, url, attempt)
                self._sleep(2 ** (attempt - 1))
                continue
            resp.raise_for_status()
            return resp.json()
        raise RuntimeError("unreachable")


def download(url: str, dest: Path, *, client: httpx.Client | None = None) -> Path:
    """Stream url to dest (atomic replace). Used for the CEAP annual ZIPs."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    own_client = client is None
    client = client or httpx.Client(timeout=httpx.Timeout(300.0), follow_redirects=True)
    try:
        with client.stream("GET", url) as resp:
            resp.raise_for_status()
            with tmp.open("wb") as fh:
                for chunk in resp.iter_bytes():
                    fh.write(chunk)
        tmp.replace(dest)
    finally:
        if own_client:
            client.close()
    return dest
