"""Shared request + cache helper (Member 3 coordinates; every module may use it).

Rules from the assignment that this file enforces:
  * Every API response is saved to disk with its request and retrieval time,
    and reused instead of calling the service again.
  * At least one second between calls to the same service.
  * Keys never reach the cache: headers (where keys travel) are not saved and
    are not part of the cache key.

Records live in data/cache/<service>/<key>.json, the same layout Member 2's
Xotelo and Overpass caches already use. A record looks like
  {"service", "request": {"method", "url", "params", "body"},
   "retrieved_utc", "response", "source": "cache" | "live"}

STATS counts live calls, cache hits and failures per service, so Task 7 can
report API calls per request (call reset_stats() before each request).
"""

import hashlib
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import config

CACHE_ROOT = config.CACHE_ROOT
MIN_GAP_S = 1.1                       # >= 1 s between calls to one service
UA = "SafeStay-CS4371-student-project/1.0"

try:  # some Python builds lack system CA certificates; certifi supplies them
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    _SSL = ssl.create_default_context()

_last_call = {}                       # service -> time.monotonic() of last call
STATS = {}                            # service -> {"live", "cache", "failed"}


class ApiError(RuntimeError):
    """A live call failed (HTTP error, timeout, bad JSON)."""


def now_utc():
    return datetime.now(timezone.utc)


def age_text(retrieved_utc, now=None):
    """'3 h 5 min' style age of a cached reply (same wording as hotels.py)."""
    then = datetime.fromisoformat(retrieved_utc)
    mins = max(0, int(((now or now_utc()) - then).total_seconds() // 60))
    days, rem = divmod(mins, 1440)
    hours, mins = divmod(rem, 60)
    if days:
        return f"{days} d {hours} h"
    if hours:
        return f"{hours} h {mins} min"
    return f"{mins} min"


def cache_key(method, url, params=None, body=None, extra=None):
    """Stable key from everything that changes the answer (never headers)."""
    blob = json.dumps({"m": method.upper(), "u": url, "p": params, "b": body, "x": extra},
                      sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]


def _path(service, key):
    return os.path.join(CACHE_ROOT, service, key + ".json")


def read(service, key):
    p = _path(service, key)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def write(service, key, rec):
    p = _path(service, key)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=1, ensure_ascii=False)
    os.replace(tmp, p)                # no half-written cache files


def throttle(service, gap=MIN_GAP_S):
    last = _last_call.get(service)
    if last is not None:
        wait = gap - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
    _last_call[service] = time.monotonic()


def _http(method, url, body, headers, timeout):
    """One HTTP call returning parsed JSON (tests replace this function)."""
    data = None
    h = {"User-Agent": UA, "Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise ApiError(f"HTTP {e.code} from {urllib.parse.urlsplit(url).netloc}: {detail}") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        raise ApiError(f"{type(e).__name__} calling {urllib.parse.urlsplit(url).netloc}: {e}") from None


def request_json(service, url, params=None, body=None, headers=None, method=None,
                 allow_live=True, use_cache=True, timeout=60, key_extra=None):
    """GET (or POST when body is given) with cache-first behaviour.

    Returns the cache record (see module docstring), or None when the request
    is not cached and allow_live is False. Raises ApiError when a live call
    fails; the caller decides whether to fall back and must say so to the user.
    """
    method = (method or ("POST" if body is not None else "GET")).upper()
    full_url = url + ("?" + urllib.parse.urlencode(params) if params else "")
    key = cache_key(method, url, params, body, key_extra)
    st = STATS.setdefault(service, {"live": 0, "cache": 0, "failed": 0})
    if use_cache:
        rec = read(service, key)
        if rec is not None:
            st["cache"] += 1
            rec["source"] = "cache"
            return rec
    if not allow_live:
        return None
    throttle(service)
    try:
        resp = _http(method, full_url, body, headers, timeout)
    except Exception:
        st["failed"] += 1
        raise
    rec = {"service": service,
           "request": {"method": method, "url": url, "params": params, "body": body},
           "retrieved_utc": now_utc().isoformat(),
           "response": resp}
    write(service, key, rec)
    st["live"] += 1
    rec["source"] = "live"
    return rec


def reset_stats():
    STATS.clear()


def stats_snapshot():
    """Copy of STATS plus totals split into LLM and other API calls (Task 7)."""
    snap = {s: dict(v) for s, v in STATS.items()}
    llm = [v for s, v in snap.items() if s.startswith("llm_")]
    other = [v for s, v in snap.items() if not s.startswith("llm_")]
    snap["_totals"] = {
        "llm_live": sum(v["live"] for v in llm),
        "llm_cache": sum(v["cache"] for v in llm),
        "api_live": sum(v["live"] for v in other),
        "api_cache": sum(v["cache"] for v in other),
    }
    return snap
