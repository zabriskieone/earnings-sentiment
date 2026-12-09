"""Confirmed earnings dates from Alpha Vantage's earnings calendar (optional, with the user's own free key).

There is no official, central US earnings calendar: the SEC does not publish future reporting dates
and companies announce their own. Alpha Vantage's EARNINGS_CALENDAR returns every scheduled US
earnings report for the next 3, 6 or 12 months in one CSV request
(https://www.alphavantage.co/documentation/#earnings-calendar), so one download a day covers every
company. The free key is for personal, non-commercial use (https://www.alphavantage.co/terms_of_service),
which is why it is the user's own key on their own Mac, and why it is optional: without it the app keeps
its estimates from each company's filing history (news.expected_results).

The key lives in secrets.json in the data folder: never in settings.json, backups or diagnostics.
"""

from __future__ import annotations

import csv
import io
import json
import re
import threading
import time
from datetime import date

import requests

from . import config

URL = "https://www.alphavantage.co/query"
REFRESH_SECONDS = 20 * 3600   # once a day is plenty: dates change rarely, and the free key allows 25 calls a day
HORIZON = "3month"
_lock = threading.Lock()
_mem: dict = {"at": 0.0, "by_ticker": None}


class CalendarError(RuntimeError):
    pass


# --------------------------------------------------------------------------- the key
def _secrets_path():
    return config.DATA_DIR / "secrets.json"


def load_secrets() -> dict:
    try:
        return json.loads(_secrets_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_secret(name: str, value: str | None) -> None:
    s = load_secrets()
    if value:
        s[name] = value
    else:
        s.pop(name, None)
    p = _secrets_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=1), encoding="utf-8")
    try:
        tmp.chmod(0o600)  # readable by this user only
    except OSError:
        pass
    tmp.replace(p)


def api_key() -> str:
    return load_secrets().get("alpha_vantage_key", "")


def valid_key(key: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9]{8,40}", key or ""))


def masked(key: str) -> str:
    return f"••••{key[-4:]}" if key else ""


# --------------------------------------------------------------------------- download + parse
def _cache_file():
    return config.CACHE_DIR / "earnings_calendar.csv"


def parse(text: str) -> dict[str, dict]:
    """CSV (symbol, name, reportDate, fiscalDateEnding, estimate, currency[, timeOfTheDay]) -> by ticker.

    A company can appear more than once in a 3-month window only by mistake; the earliest date wins.
    """
    stripped = text.lstrip()
    if stripped.startswith("{"):  # Alpha Vantage answers errors and rate limits as JSON
        try:
            msg = json.loads(stripped)
        except ValueError:
            msg = {}
        detail = msg.get("Error Message") or msg.get("Information") or msg.get("Note") or "unexpected answer"
        raise CalendarError(_friendly(str(detail)))
    rows = csv.DictReader(io.StringIO(text))
    if not rows.fieldnames or "symbol" not in rows.fieldnames or "reportDate" not in rows.fieldnames:
        raise CalendarError("Alpha Vantage sent something that isn't an earnings calendar.")
    out: dict[str, dict] = {}
    for r in rows:
        t = (r.get("symbol") or "").strip().upper()
        d = (r.get("reportDate") or "").strip()
        if not t or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            continue
        if t in out and out[t]["date"] <= d:
            continue
        est = (r.get("estimate") or "").strip()
        out[t] = {"date": d, "fiscal_end": (r.get("fiscalDateEnding") or "").strip() or None,
                  "estimate": float(est) if re.fullmatch(r"-?\d+(\.\d+)?", est) else None,
                  "time": (r.get("timeOfTheDay") or "").strip() or None, "name": (r.get("name") or "").strip()}
    return out


def _friendly(detail: str) -> str:
    d = detail.lower()
    if "apikey" in d and ("invalid" in d or "missing" in d):
        return "Alpha Vantage didn't accept this key. Check it on alphavantage.co and paste it again."
    if "rate limit" in d or "requests per day" in d or "25 requests" in d or "premium" in d:
        return "Alpha Vantage's daily limit for this key is used up; the app will try again tomorrow."
    return "Alpha Vantage: " + re.sub(r"apikey=\w+", "apikey=…", detail)[:200]


def download(key: str, fetch=None) -> str:
    """The CSV text. Errors never include the key (it is part of the request URL)."""
    if fetch:
        return fetch(key)
    try:
        r = requests.get(URL, params={"function": "EARNINGS_CALENDAR", "horizon": HORIZON, "apikey": key},
                         timeout=30, headers={"User-Agent": "EarningsPulse"})
    except requests.RequestException as exc:
        raise CalendarError(f"Couldn't reach Alpha Vantage ({type(exc).__name__}). The app will try again later.") from None
    if r.status_code != 200:
        raise CalendarError(f"Alpha Vantage answered {r.status_code}. The app will try again later.")
    return r.text


def refresh(force: bool = False, fetch=None) -> dict:
    """Download today's calendar if there's a key and the copy on disk is older than a day."""
    key = api_key()
    if not key:
        raise CalendarError("No Alpha Vantage key.")
    path = _cache_file()
    with _lock:
        if not force and path.exists() and time.time() - path.stat().st_mtime < REFRESH_SECONDS:
            return status()
        text = download(key, fetch)
        data = parse(text)  # raises before anything is overwritten
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        _mem.update(at=path.stat().st_mtime, by_ticker=data)
        meta = {"error": None, "checked": time.time()}
        (config.CACHE_DIR / "earnings_calendar.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return status()


def record_error(msg: str) -> None:
    try:
        config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (config.CACHE_DIR / "earnings_calendar.meta.json").write_text(json.dumps({"error": msg, "checked": time.time()}), encoding="utf-8")
    except OSError:
        pass


def table() -> dict[str, dict]:
    """The calendar on disk, by ticker ({} without a key or a download)."""
    if not api_key():
        return {}
    path = _cache_file()
    if not path.exists():
        return {}
    mtime = path.stat().st_mtime
    if _mem["by_ticker"] is None or _mem["at"] != mtime:
        try:
            _mem.update(at=mtime, by_ticker=parse(path.read_text(encoding="utf-8")))
        except (OSError, CalendarError):
            return {}
    return _mem["by_ticker"] or {}


def confirmed(ticker: str, today: date | None = None) -> dict | None:
    """{date, basis, confidence: "confirmed", ...} for a scheduled report from today on, else None."""
    row = table().get(ticker.upper().replace("-", "."), None) or table().get(ticker.upper())
    if not row or row["date"] < (today or date.today()).isoformat():
        return None
    return {"date": row["date"], "basis": "earnings calendar", "from": None, "confidence": "confirmed",
            "source": "Alpha Vantage", "fiscal_end": row["fiscal_end"], "time": row["time"], "estimate": row["estimate"]}


def status() -> dict:
    key = api_key()
    path = _cache_file()
    try:
        meta = json.loads((config.CACHE_DIR / "earnings_calendar.meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    return {"has_key": bool(key), "key": masked(key), "companies": len(table()) if key else 0,
            "updated": path.stat().st_mtime if key and path.exists() else None,
            "error": meta.get("error"), "horizon": HORIZON}
