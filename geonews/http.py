"""Tiny HTTP layer: one User-Agent, retries/backoff, rate limiting. Mock this in tests."""
from __future__ import annotations

import os
import threading
import time
from typing import Any

import requests

from .logging_setup import get_logger

log = get_logger("http")
_lock = threading.Lock()
_last: dict[str, float] = {}


def user_agent() -> str:
    contact = (os.environ.get("WIKIMEDIA_CONTACT")
               or (f"https://github.com/{os.environ['GITHUB_REPOSITORY']}" if os.environ.get("GITHUB_REPOSITORY") else "unconfigured"))
    return f"WorldBriefBot/0.1 ({contact}) python-requests/{requests.__version__}"


def _throttle(key: str, min_interval: float) -> None:
    if min_interval <= 0:
        return
    with _lock:
        wait = _last.get(key, 0) + min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last[key] = time.monotonic()


def request(method: str, url: str, *, params: dict | None = None, headers: dict | None = None,
            json: Any = None, timeout: float = 25, retries: int = 3, min_interval: float = 0.0,
            throttle_key: str | None = None, stream: bool = False) -> requests.Response:
    h = {"User-Agent": user_agent(), "Accept": "*/*"}
    h.update(headers or {})
    last_err: Exception | None = None
    for attempt in range(retries):
        _throttle(throttle_key or url.split("/")[2], min_interval)
        try:
            r = requests.request(method, url, params=params, headers=h, json=json,
                                 timeout=timeout, stream=stream)
            if r.status_code in (429, 500, 502, 503, 504):
                delay = float(r.headers.get("Retry-After", 2 ** attempt * 2)) if str(r.headers.get("Retry-After", "")).replace(".", "").isdigit() else 2 ** attempt * 2
                last_err = RuntimeError(f"HTTP {r.status_code}")
                log.warning("HTTP %s from %s — retry in %.0fs", r.status_code, url.split("?")[0], delay)
                time.sleep(min(delay, 30))
                continue
            return r
        except requests.RequestException as e:
            last_err = e
            time.sleep(2 ** attempt)
    raise RuntimeError(f"GET {url.split('?')[0]} failed: {type(last_err).__name__}: {last_err}")


def get_json(url: str, params: dict | None = None, **kw) -> Any:
    r = request("GET", url, params=params, **kw)
    r.raise_for_status()
    return r.json()


def get_text(url: str, params: dict | None = None, **kw) -> str:
    r = request("GET", url, params=params, **kw)
    r.raise_for_status()
    return r.text


def get_bytes(url: str, max_bytes: int = 15_000_000, **kw) -> bytes:
    r = request("GET", url, stream=True, **kw)
    r.raise_for_status()
    buf = bytearray()
    for chunk in r.iter_content(65536):
        buf += chunk
        if len(buf) > max_bytes:
            raise ValueError(f"download exceeds {max_bytes} bytes")
    return bytes(buf)
