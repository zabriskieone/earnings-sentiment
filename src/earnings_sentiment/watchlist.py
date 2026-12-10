"""Watchlist: notice new SEC filings for companies the user follows.

The desktop engine checks while the app is open (on launch, then every 30
minutes). A new 10-Q/10-K is a "report" event and is analysed automatically;
a new earnings 8-K (Item 2.02) is a "results" event: the press release is out,
and the full analysis follows when the 10-Q/10-K is filed. Any other 8-K is a
"news" event (a leadership change, a deal, new debt...). A new red flag after
an analysis is a "flag" event (added by the server).

Everything is stored locally in the data folder (watchlist.json, alerts.json).
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import date, timedelta
from typing import Callable

from . import config
from .edgar import SUBMISSIONS_URL, EdgarClient, Filing, _parse_filings
from .news import describe as describe_8k

CHECK_EVERY_SECONDS = 30 * 60
RECENT_DAYS = 120          # only filings this recent can raise an alert
FRESH_HOURS = 0.25         # re-download SEC's filing list if older than 15 minutes
MAX_ALERTS = 100

_lock = threading.RLock()

# Web mode (see web.py): the server sets these so the visitor's list comes from their browser and nothing
# personal is written on the server.
WEB_SOURCE: Callable[[], list[dict]] | None = None   # -> the visitor's followed companies
WEB_ALERTS: Callable[[], list[dict]] | None = None   # -> alerts worked out from recent filings


def _path(name: str):
    return config.DATA_DIR / name


def _read(name: str) -> list[dict]:
    try:
        return json.loads(_path(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _write(name: str, data: list[dict]) -> None:
    p = _path(name)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    tmp.replace(p)


def load() -> list[dict]:
    if WEB_SOURCE:
        return WEB_SOURCE()
    with _lock:
        return _read("watchlist.json")


def alerts() -> list[dict]:
    if WEB_ALERTS:
        return WEB_ALERTS()
    with _lock:
        return _read("alerts.json")


def _relevant(client: EdgarClient, cik: str, max_age_hours: float) -> list[Filing]:
    sub = client.get_json(SUBMISSIONS_URL.format(cik=cik), ttl_hours=max_age_hours)
    cutoff = date.today() - timedelta(days=RECENT_DAYS)
    out = [f for f in _parse_filings(sub["filings"]["recent"], cik, ("10-Q", "10-K", "8-K"))
           if f.filing_date >= cutoff]
    return sorted(out, key=lambda f: f.filing_date, reverse=True)


def kind(f: Filing) -> str:
    if f.form != "8-K":
        return "report"
    return "results" if "2.02" in f.items else "news"


def _describe(f: Filing) -> dict:
    out = {"form": f.form, "accession": f.accession, "filed": f.filing_date.isoformat(),
           "period": f.report_date.isoformat() if f.report_date else None, "url": f.document_url,
           "kind": kind(f)}
    if f.form == "8-K":
        d = describe_8k(f.items)
        out |= {"title": d["title"], "items": d["items"], "important": d["important"], "index_url": f.index_url}
    return out


def add(client: EdgarClient, ticker: str) -> dict:
    """Follow a company. Filings already out are remembered, so only later ones alert."""
    company = client.lookup(ticker)
    if WEB_SOURCE:  # the browser keeps the list; just confirm the company and describe it
        return web_item(client, company.ticker, company.name, company.cik)
    with _lock:
        items = _read("watchlist.json")
        if any(i["ticker"] == company.ticker for i in items):
            return next(i for i in items if i["ticker"] == company.ticker)
    recent = _relevant(client, company.cik, FRESH_HOURS)
    item = {"ticker": company.ticker, "name": company.name, "cik": company.cik, "added_at": time.time(),
            "seen": [f.accession for f in recent], "last_checked": time.time(),
            "last_filing": _describe(next((f for f in recent if kind(f) != "news"), recent[0])) if recent else None,
            "news_v8": True}
    with _lock:
        items = [i for i in _read("watchlist.json") if i["ticker"] != company.ticker]
        items.append(item)
        _write("watchlist.json", items)
    return item


def remove(ticker: str) -> None:
    if WEB_SOURCE:
        return
    with _lock:
        _write("watchlist.json", [i for i in _read("watchlist.json") if i["ticker"] != ticker.upper()])


def check(client: EdgarClient, on_report: Callable[[dict], str | None] | None = None,
          max_age_hours: float = FRESH_HOURS,
          on_results: Callable[[dict, Filing], dict | None] | None = None) -> list[dict]:
    """Look for new filings. Returns the new alerts (also saved to alerts.json).

    on_report(item) is called for each company with a new 10-Q/10-K; it may start an
    analysis and return its job id, which is stored on the alert.
    on_results(item, filing) is called for each new earnings 8-K; it may score the press
    release and return {tone, previous, change, ...}, which is stored on the alert.
    """
    if WEB_SOURCE:
        return []
    new_alerts: list[dict] = []
    for item in load():
        try:
            recent = _relevant(client, item["cik"], max_age_hours)
        except Exception as exc:  # one company failing must not stop the rest
            item["error"] = str(exc)
            _save_item(item)
            continue
        seen = set(item.get("seen", []))
        if not item.get("news_v8"):  # upgrading from 0.7: older 8-K news is history, not an alert
            old_news = [f.accession for f in recent if kind(f) == "news"]
            seen |= set(old_news)
            item["seen"] = old_news + item.get("seen", [])
            item["news_v8"] = True
        fresh = [f for f in recent if f.accession not in seen]
        item.pop("error", None)
        item["last_checked"] = time.time()
        main = [f for f in recent if kind(f) != "news"]
        if main:
            item["last_filing"] = _describe(main[0])
        item["seen"] = ([f.accession for f in fresh] + item.get("seen", []))[:80]
        job_id = None
        if any(f.form in ("10-Q", "10-K") for f in fresh) and on_report:
            job_id = on_report(item)
        for f in reversed(fresh):  # oldest first, so the newest ends up on top
            a = _describe(f) | {"id": uuid.uuid4().hex[:10], "ticker": item["ticker"], "name": item["name"],
                                "created_at": time.time(), "read": False,
                                "job_id": job_id if f.form in ("10-Q", "10-K") else None}
            if kind(f) == "results" and on_results:
                try:
                    a["press_tone"] = on_results(item, f)
                except Exception:  # noqa: BLE001 - the alert matters more than the early tone
                    a["press_tone"] = None
            new_alerts.insert(0, a)
        _save_item(item)
    if new_alerts:
        with _lock:
            _write("alerts.json", (new_alerts + _read("alerts.json"))[:MAX_ALERTS])
    return new_alerts


WEB_ALERT_DAYS = 45  # on the web, alerts are filings from the last six weeks or so


def web_item(client: EdgarClient, ticker: str, name: str, cik: str) -> dict:
    """A followed company as the web shows it, worked out from the SEC's filing list."""
    recent = _relevant(client, cik, 1.0)
    main = [f for f in recent if kind(f) != "news"]
    return {"ticker": ticker, "name": name, "cik": cik, "added_at": None, "last_checked": time.time(),
            "last_filing": _describe(main[0]) if main else None,
            "recent": [_describe(f) for f in recent if f.filing_date >= date.today() - timedelta(days=WEB_ALERT_DAYS)]}


def web_alerts(items: list[dict], since: dict[str, str] | None = None, read: set[str] | None = None) -> list[dict]:
    """Alerts for the web, as on the Mac: each filing of a followed company since it was followed, newest
    first. The id is the filing's accession number, which the browser remembers once read."""
    since, read = since or {}, read or set()
    out = []
    for item in items:
        for f in item.get("recent") or []:
            filed = f["filed"]
            if filed < since.get(item["ticker"], ""):
                continue
            out.append(f | {"id": f["accession"], "ticker": item["ticker"], "name": item["name"],
                            "read": f["accession"] in read,
                            "created_at": time.mktime(date.fromisoformat(filed).timetuple()), "job_id": None})
    return sorted(out, key=lambda a: (a["filed"], a["accession"]), reverse=True)[:MAX_ALERTS]


def add_alert(alert: dict) -> dict:
    """Store an alert raised outside the filing check (e.g. a new red flag after an analysis)."""
    a = {"id": uuid.uuid4().hex[:10], "created_at": time.time(), "read": False} | alert
    if WEB_SOURCE:
        return a
    with _lock:
        _write("alerts.json", ([a] + _read("alerts.json"))[:MAX_ALERTS])
    return a


def _save_item(item: dict) -> None:
    if WEB_SOURCE:
        return
    with _lock:
        items = _read("watchlist.json")
        items = [item if i["ticker"] == item["ticker"] else i for i in items]
        _write("watchlist.json", items)


def mark_read(alert_id: str | None = None) -> None:
    if WEB_SOURCE:
        return
    with _lock:
        data = _read("alerts.json")
        for a in data:
            if alert_id is None or a["id"] == alert_id:
                a["read"] = True
        _write("alerts.json", data)


def clear_alerts() -> None:
    if WEB_SOURCE:
        return
    with _lock:
        _write("alerts.json", [])


class Checker:
    """Background loop: check on start, then every CHECK_EVERY_SECONDS while the engine runs."""

    def __init__(self, make_client: Callable[[], EdgarClient | None], on_report: Callable[[dict], str | None],
                 on_results: Callable[[dict, Filing], dict | None] | None = None):
        self.make_client, self.on_report, self.on_results = make_client, on_report, on_results
        self.wake = threading.Event()
        self.running = False
        self.last_run: float | None = None
        self.last_error = ""

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="watchlist").start()

    def run_now(self) -> list[dict]:
        client = self.make_client()
        if client is None:
            return []
        self.running = True
        try:
            out = check(client, self.on_report, max_age_hours=0, on_results=self.on_results)
            self.last_error = ""
            return out
        except Exception as exc:
            self.last_error = str(exc)
            return []
        finally:
            self.running, self.last_run = False, time.time()

    def _loop(self) -> None:
        time.sleep(5)  # let the app finish starting
        while True:
            if load():
                self.run_now()
            self.wake.wait(CHECK_EVERY_SECONDS)
            self.wake.clear()
