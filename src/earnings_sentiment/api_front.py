"""Today, company news, Discover and expected report dates.

Routes of the EarningsPulse engine; shared parts live in server.py (imported as `core`)."""

from __future__ import annotations

import threading
import time
from datetime import date

from fastapi import APIRouter, HTTPException, Query

from . import (
    api_watch,
    discover,
    earnings_calendar,
    models,
    news,
    today,
    watchlist,
)
from . import server as core
from .edgar import EdgarClient, EdgarError, Filing

router = APIRouter()


# --------------------------------------------------------------------------- today, news, discover
def _sec() -> EdgarClient:
    client = api_watch._watch_client()
    if client is None:
        raise HTTPException(400, "Add your name and e-mail for SEC in Settings first.")
    return client


def _news_model() -> str | None:
    from .sentiment import finbert_available
    mid = models.active_model()
    return mid if mid and mid != "dictionary" and finbert_available(mid) else None


_expected_cache: dict[str, tuple[float, dict | None]] = {}


def _calendar_tick() -> None:
    """Refresh the confirmed-dates calendar in the background when it's a day old (only with a key)."""
    if not earnings_calendar.api_key() or getattr(_calendar_tick, "busy", False):
        return
    st = earnings_calendar.status()
    if st["updated"] and time.time() - st["updated"] < earnings_calendar.REFRESH_SECONDS:
        return

    def run():
        _calendar_tick.busy = True
        try:
            earnings_calendar.refresh()
            _expected_cache.clear()
        except earnings_calendar.CalendarError as exc:
            earnings_calendar.record_error(str(exc))
        finally:
            _calendar_tick.busy = False
    threading.Thread(target=run, daemon=True, name="calendar").start()


def _expected(client: EdgarClient, ticker: str, cik: str) -> dict | None:
    sure = earnings_calendar.confirmed(ticker)
    if sure:
        return sure
    hit = _expected_cache.get(ticker)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    try:
        e = news.expected_results(client.filings(cik))
    except Exception:  # noqa: BLE001
        e = None
    _expected_cache[ticker] = (time.time(), e)
    return e


@router.get("/api/today", dependencies=core.auth)
def get_today() -> dict:
    _calendar_tick()
    cos = api_watch._watched()
    for c in cos:
        c["name_short"] = today.short_name(c.get("name") or c["ticker"])
        c["sentence"] = today.sentence(c)
    alerts_all = watchlist.alerts()
    unread = sum(1 for a in alerts_all if not a["read"])
    dated = [c for c in cos if c.get("filed") and c.get("verdict")]
    latest = max(dated, key=lambda c: str(c["filed"]), default=None)
    soon, feed = [], []
    client = api_watch._watch_client()
    if client is not None:
        for c in cos:
            e = _expected(client, c["ticker"], c["cik"])
            if e:
                soon.append({"ticker": c["ticker"], "name": c["name_short"]} | e)
            try:  # news from the filing list we already have; headlines only if already downloaded
                for n in news.company_news(client, c["cik"], days=45, limit=4, headlines=0):
                    feed.append({"ticker": c["ticker"], "name": c["name_short"]} | n)
            except Exception:  # noqa: BLE001
                pass
    soon.sort(key=lambda x: x["date"])
    feed.sort(key=lambda x: x["date"], reverse=True)
    if client is not None:  # headlines for the few shown (two small SEC requests each the first time, then cached)
        cache = news._headline_cache(client)
        ciks = {c["ticker"]: c["cik"] for c in cos}
        for n in feed[:6]:
            if n.get("headline") is None:
                f = Filing("8-K", n["accession"], date.fromisoformat(n["date"]), None, "", "", ciks[n["ticker"]])
                try:
                    n["headline"], n["document_url"] = news.headline(client, f, cache)
                except Exception:  # noqa: BLE001
                    pass
        news._save_headlines(client, cache)
    return core.clean({"date": time.strftime("%Y-%m-%d"), "headline": today.headline(cos),
                  "lede": today.lede(cos, unread, latest), "pulse": today.pulse(cos),
                  "latest": latest, "companies": cos, "unread": unread,
                  "soon": soon[:6],
                  "news": feed[:6], "has_identity": client is not None})


@router.get("/api/news/{ticker}", dependencies=core.auth)
def company_news(ticker: str, days: int = Query(365, ge=30, le=1100), tone: bool = True) -> dict:
    client = _sec()
    try:
        co = client.lookup(ticker)
    except EdgarError as exc:
        raise HTTPException(404, str(exc))
    items = news.company_news(client, co.cik, days=days, limit=40, headlines=12,
                              tone_model=_news_model(), score=8 if tone else 0)
    expected = earnings_calendar.confirmed(co.ticker) or news.expected_results(client.filings(co.cik))
    toned = [i for i in items if i["results"] and i["tone"] is not None]
    return core.clean({"ticker": co.ticker, "name": co.name, "items": items,
                  "expected": expected,
                  "results_tone": [{"date": i["date"], "tone": i["tone"]} for i in reversed(toned[:4])],
                  "method": "AI model" if _news_model() else "word list"})


@router.get("/api/discover/leaders", dependencies=core.auth)
def discover_leaders(metric: str = Query("growth", pattern="^(growth|margin|profit)$"),
                     universe: str = Query("large", pattern="^(large|all)$"), limit: int = Query(25, le=100)) -> dict:
    return core.clean(discover.leaders(_sec(), metric, universe, limit))


@router.get("/api/discover/just-filed", dependencies=core.auth)
def discover_just_filed(universe: str = Query("large", pattern="^(large|all)$")) -> list[dict]:
    return core.clean(discover.just_filed(_sec(), universe))


@router.get("/api/discover/week", dependencies=core.auth)
def discover_week(universe: str = Query("large", pattern="^(large|all)$")) -> list[dict]:
    _calendar_tick()
    return core.clean(discover.expected_week(_sec(), universe=universe, confirmed=earnings_calendar.table()))


@router.get("/api/calendar", dependencies=core.auth)
def calendar_status() -> dict:
    return earnings_calendar.status()


@router.post("/api/calendar/refresh", dependencies=core.auth)
def calendar_refresh() -> dict:
    try:
        st = earnings_calendar.refresh(force=True)
    except earnings_calendar.CalendarError as exc:
        earnings_calendar.record_error(str(exc))
        raise HTTPException(400, str(exc))
    _expected_cache.clear()
    return st
