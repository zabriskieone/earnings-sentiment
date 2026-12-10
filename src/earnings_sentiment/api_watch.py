"""Followed companies, new-filing checks, alerts, and analysing the whole portfolio.

Routes of the EarningsPulse engine; shared parts live in server.py (imported as `core`)."""

from __future__ import annotations

import threading

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import (
    config,
    models,
    watchlist,
)
from . import server as core
from .edgar import EdgarClient, EdgarError

router = APIRouter()


# --------------------------------------------------------------------------- watchlist & alerts
def _watch_client() -> EdgarClient | None:
    ua = core.sec_user_agent()
    return EdgarClient(ua) if config.valid_user_agent(ua) else None


def _auto_analyse(item: dict) -> str | None:
    """A watched company filed a new 10-Q/10-K: analyse it now so it is ready when the user looks."""
    prev = next((h for h in core.load_history() if h["ticker"] == item["ticker"]), None)
    req = core.AnalysisIn(ticker=item["ticker"], quarters=(prev or {}).get("quarters", 8), refresh=True)
    return core._start_job(req).id


def _early_tone(item: dict, filing) -> dict | None:
    """A watched company's results 8-K arrived: score the press release now, with the model its last analysis used."""
    from .analysis import early_press_tone
    from .sentiment import finbert_available

    client = _watch_client()
    if client is None:
        return None
    prev = next((h for h in core.load_history() if h["ticker"] == item["ticker"]), None)
    mid = (prev or {}).get("model_id")
    mid = models.active_model() if mid in (None, "active") else mid
    if mid == "dictionary" or not mid or not finbert_available(mid):
        mid = None
    return early_press_tone(client, filing, mid)


checker = watchlist.Checker(_watch_client, _auto_analyse, _early_tone)


class WatchIn(BaseModel):
    ticker: str


SNAP_KEYS = ("verdict", "health", "band", "health_change", "tone", "tone_change", "revenue", "revenue_yoy", "eps_yoy",
             "gross_margin", "fscore", "latest", "period_end", "analysed_at", "quarters", "model_name", "red_flags",
             "red_flag_names", "insider_buys", "insider_sells", "form", "filed")


def _watched() -> list[dict]:
    """Followed companies, each merged with its latest analysis."""
    hist: dict[str, dict] = {}
    for h in core.load_history():  # newest first: keep each company's latest analysis
        hist.setdefault(h["ticker"], h)
    out = []
    for i in watchlist.load():
        h = hist.get(i["ticker"]) or {}
        out.append({k: v for k, v in i.items() if k != "seen"} | {k: h.get(k) for k in SNAP_KEYS})
    return out


@router.get("/api/watchlist", dependencies=core.auth)
def get_watchlist() -> dict:
    wl = watchlist.load()
    items = [i | {"batch": batch.state.get(i["ticker"])} for i in _watched()]
    # companies are checked when added, too
    last = max([checker.last_run or 0] + [i.get("last_checked") or 0 for i in wl]) or None
    return core.clean({"items": items, "checking": checker.running, "last_run": last, "error": checker.last_error,
                  "batch": batch.summary(),
                  "next_run": (last + watchlist.CHECK_EVERY_SECONDS) if last else None,
                  "unread": sum(1 for a in watchlist.alerts() if not a["read"])})


@router.post("/api/watchlist", dependencies=core.auth)
def add_watch(body: WatchIn) -> dict:
    client = _watch_client()
    if client is None:
        raise HTTPException(400, "Add your name and e-mail in Settings first (the SEC requires it).")
    try:
        return core.clean({k: v for k, v in watchlist.add(client, body.ticker).items() if k != "seen"})
    except EdgarError as exc:
        raise HTTPException(404, str(exc))


class BulkIn(BaseModel):
    tickers: list[str]


@router.post("/api/watchlist/bulk", dependencies=core.auth)
def add_watch_bulk(body: BulkIn) -> dict:
    """Add many tickers at once (pasted from a spreadsheet or a list)."""
    client = _watch_client()
    if client is None:
        raise HTTPException(400, "Add your name and e-mail in Settings first (the SEC requires it).")
    added, failed = [], []
    for raw in dict.fromkeys(t.strip().upper().lstrip("$") for t in body.tickers if t.strip()):
        try:
            added.append(watchlist.add(client, raw)["ticker"])
        except Exception as exc:
            failed.append({"ticker": raw, "error": str(exc)})
    return {"added": added, "failed": failed}


class Batch:
    """Analyse several companies one after another (kind to SEC's rate limit and to the CPU)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.queue: list[str] = []
        self.state: dict[str, dict] = {}  # ticker -> {status: queued|running|done|error, job_id, error}
        self.thread: threading.Thread | None = None

    def add(self, tickers: list[str]) -> None:
        with self.lock:
            if not self.thread or not self.thread.is_alive():  # a new run: forget the last run's results
                self.state = {t: v for t, v in self.state.items() if v["status"] in ("queued", "running")}
            for t in tickers:
                if t not in self.queue and (self.state.get(t) or {}).get("status") not in ("queued", "running"):
                    self.queue.append(t)
                    self.state[t] = {"status": "queued"}
            if not self.thread or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._run, daemon=True, name="portfolio-batch")
                self.thread.start()

    def cancel(self) -> None:
        with self.lock:
            for t in self.queue:
                self.state.pop(t, None)
            self.queue.clear()

    def summary(self) -> dict:
        with self.lock:
            vals = list(self.state.values())
        return {"queued": sum(v["status"] == "queued" for v in vals), "running": sum(v["status"] == "running" for v in vals),
                "done": sum(v["status"] == "done" for v in vals), "errors": sum(v["status"] == "error" for v in vals)}

    def _run(self) -> None:
        while True:
            with self.lock:
                if not self.queue:
                    return
                t = self.queue.pop(0)
                self.state[t] = {"status": "running"}
            prev = next((h for h in core.load_history() if h["ticker"] == t), None)
            job = core.Job(core.AnalysisIn(ticker=t, quarters=(prev or {}).get("quarters", 8)))
            with core._jobs_lock:
                core._jobs[job.id] = job
            core._run_job(job)
            with self.lock:
                self.state[t] = {"status": job.status, "job_id": job.id, "error": job.error}


batch = Batch()


class BatchIn(BaseModel):
    tickers: list[str] | None = None  # None: every followed company
    stale_only: bool = False          # only companies never analysed or with a newer filing


@router.post("/api/portfolio/analyse", dependencies=core.auth)
def portfolio_analyse(body: BatchIn) -> dict:
    if not config.valid_user_agent(core.sec_user_agent()):
        raise HTTPException(400, "Add your name and e-mail in Settings first (the SEC requires it).")
    hist: dict[str, dict] = {}
    for h in core.load_history():
        hist.setdefault(h["ticker"], h)
    tickers = body.tickers or [i["ticker"] for i in watchlist.load()]
    if body.stale_only:
        def stale(t: str) -> bool:
            h, item = hist.get(t), next((i for i in watchlist.load() if i["ticker"] == t), None)
            if not h:
                return True
            lf = (item or {}).get("last_filing") or {}
            return lf.get("kind") == "report" and str(lf.get("filed", "")) > str(h.get("filed", ""))
        tickers = [t for t in tickers if stale(t)]
    batch.add([t.upper() for t in tickers])
    return {"queued": tickers} | batch.summary()


@router.delete("/api/portfolio/analyse", dependencies=core.auth)
def portfolio_cancel() -> dict:
    batch.cancel()
    return batch.summary()


@router.delete("/api/watchlist/{ticker}", dependencies=core.auth)
def remove_watch(ticker: str) -> dict:
    watchlist.remove(ticker)
    return {"ok": True}


@router.post("/api/watchlist/check", dependencies=core.auth)
def check_watchlist() -> dict:
    if checker.running:
        return {"new": [], "busy": True}
    return core.clean({"new": checker.run_now(), "busy": False})


@router.get("/api/alerts", dependencies=core.auth)
def get_alerts() -> list[dict]:
    out = []
    for a in watchlist.alerts():
        job = core._jobs.get(a.get("job_id") or "")
        out.append(a | {"job_status": job.status if job else None})
    return core.clean(out)


class ReadIn(BaseModel):
    id: str | None = None  # None marks every alert read


@router.post("/api/alerts/read", dependencies=core.auth)
def read_alerts(body: ReadIn) -> dict:
    watchlist.mark_read(body.id)
    return {"ok": True}


@router.delete("/api/alerts", dependencies=core.auth)
def clear_alerts() -> dict:
    watchlist.clear_alerts()
    return {"ok": True}
