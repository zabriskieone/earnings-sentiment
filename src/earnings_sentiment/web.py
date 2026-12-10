"""Web mode: one engine serving many visitors from a server (EP_WEB=1).

On the Mac the engine belongs to one person and keeps their lists in its data folder. On the web it is
shared, so nothing personal is stored on the server:

- each visitor's followed companies live in their browser and arrive with every request in the
  X-EP-Watch header (tickers only); recently opened companies arrive in X-EP-Recent;
- alerts are worked out from the SEC's recent filings for those companies, and which ones were read is
  remembered in the browser;
- what is shared is public: SEC downloads and finished analyses, cached for everyone;
- Mac-only features (backups, storage, model downloads, AI summaries, exports to Downloads) are off.
"""

from __future__ import annotations

import contextvars
import os
import re
import threading
import time
from collections import defaultdict, deque
from typing import Any, Callable

WEB = os.environ.get("EP_WEB") == "1"

TICKER_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")
MAX_WATCH = 50
MAX_RECENT = 20

_visitor: contextvars.ContextVar[dict] = contextvars.ContextVar("ep_visitor", default={"watch": [], "recent": []})


def parse_tickers(value: str | None, limit: int) -> list[str]:
    out: list[str] = []
    for raw in (value or "").split(","):
        t = raw.strip().upper()
        if TICKER_RE.match(t) and t not in out:
            out.append(t)
        if len(out) >= limit:
            break
    return out


def set_visitor(watch_header: str | None, recent_header: str | None) -> contextvars.Token:
    return _visitor.set({"watch": parse_tickers(watch_header, MAX_WATCH),
                         "recent": parse_tickers(recent_header, MAX_RECENT)})


def reset_visitor(token: contextvars.Token) -> None:
    _visitor.reset(token)


def watched() -> list[str]:
    return list(_visitor.get()["watch"])


def recent() -> list[str]:
    return list(_visitor.get()["recent"])


# --------------------------------------------------------------------------- what the web leaves out
MAC_ONLY = "This works in the EarningsPulse Mac app."
_BLOCKED: list[tuple[str, re.Pattern]] = [(m, re.compile(p)) for m, p in [
    ("PUT", r"^/api/settings$"),
    ("*", r"^/api/(backup|storage|diagnostics|update)(/|\.|$)"),
    ("POST", r"^/api/models/"), ("DELETE", r"^/api/models/"),
    ("POST", r"^/api/ai(/|$)"), ("DELETE", r"^/api/ai(/|$)"),
    ("POST", r"^/api/analyses/[^/]+/(ai|export)$"), ("POST", r"^/api/today/ai$"),
    ("POST", r"^/api/calendar/refresh$"),
    ("DELETE", r"^/api/history$"),
    ("POST", r"^/api/watchlist/bulk$"), ("DELETE", r"^/api/watchlist/"),
    ("POST", r"^/api/alerts/read$"), ("DELETE", r"^/api/alerts$"),
    ("POST", r"^/api/portfolio/analyse$"), ("DELETE", r"^/api/portfolio/analyse$"),
]]


def blocked(method: str, path: str) -> bool:
    return any((m == "*" or m == method) and p.match(path) for m, p in _BLOCKED)


# --------------------------------------------------------------------------- fair use
class RateLimiter:
    """At most `limit` events per `window` seconds for each key (a visitor's IP address)."""

    def __init__(self, limit: int, window: float):
        self.limit, self.window = limit, window
        self.events: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        with self.lock:
            q = self.events[key]
            while q and q[0] <= now - self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            if len(self.events) > 5000:  # forget idle visitors
                for k in [k for k, v in self.events.items() if not v][:1000]:
                    del self.events[k]
            return True


ANALYSES_PER_HOUR = int(os.environ.get("EP_WEB_ANALYSES_PER_HOUR", "20"))
analyses = RateLimiter(ANALYSES_PER_HOUR, 3600)
_RATE_LIMITED: list[tuple[str, re.Pattern]] = [("POST", re.compile(r"^/api/analyses$")), ("POST", re.compile(r"^/api/compare$"))]


def rate_limited(method: str, path: str) -> bool:
    return any(m == method and p.match(path) for m, p in _RATE_LIMITED)


# How many X-Forwarded-For entries, counted from the right, our own hosting adds. A visitor can put anything at
# the start of that header, so only entries added by Google's front end are trusted: the visitor's address is the
# one TRUSTED_HOPS from the right (1 = the last entry).
TRUSTED_HOPS = max(1, int(os.environ.get("EP_WEB_TRUSTED_HOPS", "1")))


def client_ip(headers: Any, fallback: str = "") -> str:
    hops = [h.strip() for h in (headers.get("x-forwarded-for") or "").split(",") if h.strip()]
    if len(hops) >= TRUSTED_HOPS:
        return hops[-TRUSTED_HOPS]
    return fallback or (hops[0] if hops else "unknown")


# two analyses at a time on a small server; the rest wait their turn
job_slots = threading.BoundedSemaphore(int(os.environ.get("EP_WEB_JOB_SLOTS", "2")))


# --------------------------------------------------------------------------- small shared cache
_cache: dict[str, tuple[float, Any]] = {}
_cache_lock = threading.Lock()


def cached(key: str, ttl: float, make: Callable[[], Any]) -> Any:
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    value = make()
    with _cache_lock:
        _cache[key] = (now, value)
        if len(_cache) > 4000:
            for k, _ in sorted(_cache.items(), key=lambda kv: kv[1][0])[:1000]:
                _cache.pop(k, None)
    return value
