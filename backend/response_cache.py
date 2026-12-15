"""Short-lived cache for the analytics read routes, plus Server-Timing.

The analytics screens (network screen, brand, YouTube, TrueBlue, Zoomph,
campus channels, web analytics) read data that only changes when the hourly
jobs run, yet every page view recomputed it. This keeps each finished JSON
response for RESPONSE_CACHE_SECONDS (default 300) and serves the same bytes
to the next caller.

Order matters. ``cache_lookup`` is a router dependency listed AFTER
``require_api_key``, so the key, the account, its session version and its
role are checked on every call, cached or not. A disabled or demoted account
is refused on its next call exactly as before; only the data work is skipped.

The key is role + path + sorted query string. Responses never depend on who
the account is beyond its role (athlete_directory hides admin fields by role,
which is why the role is in the key).

A successful write anywhere (POST etc. with a 2xx) empties the whole cache, so
a CSV upload or an account change shows up on the next page load. Writes made
by the cron jobs outside this process are picked up when entries expire.

Memory is capped (RESPONSE_CACHE_MAX_BYTES, default 32 MB, oldest out first)
because the API shares a small instance with the dev API.
"""

from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional

from fastapi import Request
from fastapi.responses import Response

TTL_SECONDS = float(os.environ.get("RESPONSE_CACHE_SECONDS", "300"))
MAX_BYTES = int(os.environ.get("RESPONSE_CACHE_MAX_BYTES", str(32 * 1024 * 1024)))
# One response bigger than this is never stored (it would evict everything else).
MAX_ENTRY_BYTES = MAX_BYTES // 4

_STATE_KEY = "response_cache_key"


@dataclass
class _Entry:
    expires: float
    status: int
    headers: list[tuple[bytes, bytes]]
    body: bytes


class _Store:
    def __init__(self) -> None:
        self._data: OrderedDict[str, _Entry] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[_Entry]:
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            if entry.expires <= time.monotonic():
                self._drop(key)
                return None
            return entry

    def put(self, key: str, entry: _Entry) -> None:
        size = len(entry.body)
        if TTL_SECONDS <= 0 or size > MAX_ENTRY_BYTES:
            return
        with self._lock:
            if key in self._data:
                self._drop(key)
            self._data[key] = entry
            self._bytes += size
            while self._bytes > MAX_BYTES and self._data:
                self._drop(next(iter(self._data)))

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self._bytes = 0

    def _drop(self, key: str) -> None:
        entry = self._data.pop(key)
        self._bytes -= len(entry.body)

    @property
    def size(self) -> int:
        return self._bytes


store = _Store()


class CacheHit(Exception):
    """Raised by cache_lookup to end the request with the stored response."""

    def __init__(self, entry: _Entry) -> None:
        self.entry = entry


def _key(request: Request) -> str:
    user = getattr(request.state, "dashboard_user", None)
    role = user.role if user is not None else "service"
    query = "&".join(sorted(request.url.query.split("&"))) if request.url.query else ""
    return f"{role}|{request.url.path}|{query}"


async def cache_lookup(request: Request) -> None:
    """Router dependency, listed after require_api_key (see module docstring)."""
    if request.method != "GET" or TTL_SECONDS <= 0:
        return
    key = _key(request)
    entry = store.get(key)
    if entry is not None:
        raise CacheHit(entry)
    # The middleware stores the response under this key once it is sent.
    setattr(request.state, _STATE_KEY, key)


async def cache_hit_handler(_: Request, exc: CacheHit) -> Response:
    response = Response(content=exc.entry.body, status_code=exc.entry.status)
    response.raw_headers = [h for h in exc.entry.headers if h[0] != b"content-length"]
    response.headers["content-length"] = str(len(exc.entry.body))
    response.headers["x-cache"] = "hit"
    return response


class PerfMiddleware:
    """Pure ASGI middleware: stores cacheable responses, empties the cache
    after a successful write, and adds Server-Timing (total time in the app,
    plus cache hit or miss) to every API response.

    Requests slower than SLOW_REQUEST_MS (default 800) are logged so the
    slow routes show up in the service journal.
    """

    def __init__(self, app) -> None:
        self.app = app
        self.slow_ms = float(os.environ.get("SLOW_REQUEST_MS", "800"))

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()
        status = 0
        headers: list[tuple[bytes, bytes]] = []
        chunks: list[bytes] = []
        hit = False

        async def wrapped_send(message):
            nonlocal status, headers, hit
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message.get("headers", []))
                hit = any(k == b"x-cache" and v == b"hit" for k, v in headers)
                cache_state = "hit" if hit else ("miss" if _pending_key(scope) else "none")
                dur = (time.perf_counter() - start) * 1000
                timing = f'app;dur={dur:.1f}, cache;desc="{cache_state}"'.encode()
                message = {**message, "headers": [*headers, (b"server-timing", timing)]}
            elif message["type"] == "http.response.body" and _pending_key(scope) and status == 200:
                chunks.append(message.get("body", b""))
            await send(message)

        await self.app(scope, receive, wrapped_send)

        key = _pending_key(scope)
        if key and status == 200 and not hit:
            store.put(key, _Entry(time.monotonic() + TTL_SECONDS, status, headers, b"".join(chunks)))
        if scope["method"] not in ("GET", "HEAD", "OPTIONS") and 200 <= status < 300:
            store.clear()

        dur = (time.perf_counter() - start) * 1000
        if dur >= self.slow_ms:
            print(f"[slow] {scope['method']} {scope['path']} {status} {dur:.0f}ms", flush=True)


def _pending_key(scope) -> Optional[str]:
    return (scope.get("state") or {}).get(_STATE_KEY)
