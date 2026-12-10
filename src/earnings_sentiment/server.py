"""Local engine for the EarningsPulse desktop app.

A small HTTP API on 127.0.0.1 that the app's interface calls. It wraps the same
analysis code as the command line and the browser version.

    python -m earnings_sentiment.server --port 8765 --token <secret>

Security: binds to 127.0.0.1 only, and every /api call except /api/health must
carry the per-launch token (header X-EP-Token) that the desktop app generates,
so other local programs or web pages cannot drive it.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import math
import os
import platform
import re
import secrets
import shutil
import sys
import threading
import time
import uuid
from collections import OrderedDict
from datetime import date
from typing import Any

import pandas as pd
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from . import (
    __version__,
    ai_engines,
    ai_summary,
    changes,
    charts,
    compare,
    config,
    discover,
    earnings_calendar,
    explain,
    logos,
    models,
    news,
    redflags,
    secretstore,
    support,
    today,
    watchlist,
    web,
    whatsnew,
)
from .analysis import SECTIONS, Analysis, analyze
from .edgar import FACTS_URL, EdgarClient, EdgarError, Filing
from .health import METRIC_LABELS
from .narrative import build_insights, verdict
from .report import build_html, build_pdf, data_table, kpis, metric_value

app = FastAPI(title="EarningsPulse engine", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["tauri://localhost", "http://tauri.localhost", "https://tauri.localhost",
                   "http://localhost:1420", "http://127.0.0.1:1420"],
    allow_methods=["*"], allow_headers=["*"],
)
TOKEN = os.environ.get("EARNINGSPULSE_TOKEN", "")


if web.WEB:
    @app.middleware("http")
    async def web_visitor(request: Request, call_next):
        """Web mode: refuse Mac-only features, keep analyses fair, and carry the visitor's list."""
        path, method = request.url.path, request.method
        if web.blocked(method, path):
            return JSONResponse({"detail": web.MAC_ONLY}, status_code=403)
        if web.rate_limited(method, path) and not web.analyses.allow(
                web.client_ip(request.headers, request.client.host if request.client else "")):
            return JSONResponse({"detail": "That's a lot of analyses in an hour. Please try again a little later, "
                                           "or get the free Mac app for unlimited use."}, status_code=429)
        token = web.set_visitor(request.headers.get("x-ep-watch"), request.headers.get("x-ep-recent"))
        try:
            return await call_next(request)
        finally:
            web.reset_visitor(token)


def require_token(x_ep_token: str = Header(default="")) -> None:
    if TOKEN and not secrets.compare_digest(x_ep_token, TOKEN):
        raise HTTPException(status_code=401, detail="Missing or invalid app token")


auth = [Depends(require_token)]


def clean(obj: Any) -> Any:
    """Make results JSON-safe (NaN/inf -> null, numpy/pandas -> Python)."""
    if isinstance(obj, dict):
        return {str(k): clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if isinstance(obj, float):
        return None if math.isnan(obj) or math.isinf(obj) else obj
    if hasattr(obj, "item") and not isinstance(obj, (str, bytes)):
        try:
            return clean(obj.item())
        except (ValueError, AttributeError):
            pass
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return obj


# --------------------------------------------------------------------------- settings
def sec_user_agent() -> str:
    return (models.load_settings().get("sec_user_agent") or config.SEC_USER_AGENT or "").strip()


class SettingsIn(BaseModel):
    sec_user_agent: str | None = None
    sec_name: str | None = None
    sec_email: str | None = None
    theme: str | None = None
    text_scale: float | None = None
    tour_done: bool | None = None
    glass: str | None = None
    welcome_done: bool | None = None
    alert_kinds: list[str] | None = None
    whatsnew_seen: str | None = None
    alpha_vantage_key: str | None = None  # "" removes it; stored in secrets.json, never in settings.json
    anthropic_key: str | None = None      # same
    ai_engine: str | None = None          # off | apple | local | claude
    claude_model: str | None = None
    ai_auto: bool | None = None


ALERT_KINDS = ("results", "report", "flag", "news")  # what can raise a Mac notification
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def split_identity(ua: str) -> tuple[str, str]:
    """'Jane Doe jane@example.com' -> ('Jane Doe', 'jane@example.com')."""
    parts = ua.split()
    email = next((p for p in reversed(parts) if "@" in p), "")
    name = " ".join(p for p in parts if p != email)
    return name, email


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "version": __version__}


@app.get("/api/settings", dependencies=auth)
def get_settings() -> dict:
    s = models.load_settings()
    ua = sec_user_agent()
    name, email = split_identity(ua)
    if web.WEB:  # the server's contact for the SEC is never shown to visitors
        ua, name, email = "", "", ""
    return {"web": web.WEB, "sec_user_agent": ua,
            "sec_user_agent_valid": True if web.WEB else config.valid_user_agent(ua),
            "sec_name": name, "sec_email": email,
            "theme": s.get("theme", "system"), "active_model": models.active_model(),
            "text_scale": s.get("text_scale", 1.0), "tour_done": bool(s.get("tour_done", False)),
            "glass": s.get("glass", "frosted"), "last_backup": s.get("last_backup"), "version": __version__,
            "welcome_done": bool(s.get("welcome_done", False)), "whatsnew_seen": s.get("whatsnew_seen"),
            "calendar": earnings_calendar.status(),
            "ai": ai_settings(s),
            "alert_kinds": s.get("alert_kinds", list(ALERT_KINDS)),
            "active_model_name": models.display_name(models.active_model()) if models.active_model() else None,
            "data_dir": str(config.DATA_DIR)}


@app.put("/api/settings", dependencies=auth)
def put_settings(body: SettingsIn) -> dict:
    changes = {}
    if body.sec_name is not None or body.sec_email is not None:
        name = " ".join((body.sec_name or "").split())
        email = (body.sec_email or "").strip()
        if not name:
            raise HTTPException(400, "Please enter your name.")
        if not EMAIL_RE.match(email):
            raise HTTPException(400, "Please enter a valid e-mail address, e.g. jane@example.com.")
        changes["sec_user_agent"] = f"{name} {email}"
    elif body.sec_user_agent is not None:
        ua = body.sec_user_agent.strip()
        if ua and not config.valid_user_agent(ua):
            raise HTTPException(400, "Enter your name and e-mail, e.g. 'Jane Doe jane@example.com'")
        changes["sec_user_agent"] = ua
    if body.theme in ("light", "dark", "system"):
        changes["theme"] = body.theme
    if body.text_scale is not None:
        changes["text_scale"] = min(1.5, max(0.85, round(float(body.text_scale), 2)))
    if body.tour_done is not None:
        changes["tour_done"] = bool(body.tour_done)
    if body.glass in ("off", "frosted", "liquid"):
        changes["glass"] = body.glass
    if body.welcome_done is not None:
        changes["welcome_done"] = bool(body.welcome_done)
    if body.alpha_vantage_key is not None:
        key = body.alpha_vantage_key.strip()
        if key and not earnings_calendar.valid_key(key):
            raise HTTPException(400, "That doesn't look like an Alpha Vantage key (letters and numbers, from alphavantage.co).")
        earnings_calendar.save_secret("alpha_vantage_key", key or None)
        _expected_cache.clear()
        if key:
            try:
                earnings_calendar.refresh(force=True)
            except earnings_calendar.CalendarError as exc:
                earnings_calendar.record_error(str(exc))
    if body.anthropic_key is not None:
        key = body.anthropic_key.strip()
        if key and not ai_engines.valid_claude_key(key):
            raise HTTPException(400, "That doesn't look like an Anthropic API key (it starts with sk-ant-).")
        secretstore.save("anthropic_key", key or None)
    if body.ai_engine in ("off", *ai_engines.ENGINES):
        changes["ai_engine"] = body.ai_engine
    if body.claude_model in ai_engines.CLAUDE_MODELS:
        changes["claude_model"] = body.claude_model
    if body.ai_auto is not None:
        changes["ai_auto"] = bool(body.ai_auto)
    if body.whatsnew_seen is not None and re.fullmatch(r"\d+\.\d+\.\d+", body.whatsnew_seen):
        changes["whatsnew_seen"] = body.whatsnew_seen
    if body.alert_kinds is not None:
        changes["alert_kinds"] = [k for k in ALERT_KINDS if k in body.alert_kinds]
    models.save_settings(**changes)
    return get_settings()


# --------------------------------------------------------------------------- companies
_companies: list[dict] = []


@app.get("/api/companies", dependencies=auth)
def companies(q: str = Query("", max_length=60), limit: int = 12) -> list[dict]:
    global _companies
    ua = sec_user_agent()
    if not config.valid_user_agent(ua):
        raise HTTPException(400, "Add your name and e-mail in Settings first (the SEC requires it).")
    if not _companies:
        seen, out = set(), []
        for c in EdgarClient(ua).company_list():
            if c.ticker not in seen:
                seen.add(c.ticker)
                out.append({"ticker": c.ticker, "name": c.name, "cik": c.cik})
        _companies = out
    ql = q.strip().lower()
    if not ql:
        return _companies[:limit]
    starts = [c for c in _companies if c["ticker"].lower().startswith(ql)]
    names = [c for c in _companies if ql in c["name"].lower() and c not in starts]
    exact = [c for c in starts if c["ticker"].lower() == ql]
    return (exact + [c for c in starts if c not in exact] + names)[:limit]


@app.get("/api/logo/{ticker}", dependencies=auth)
def logo(ticker: str) -> Response:
    data = logos.trimmed_png(ticker)
    if not data:
        return JSONResponse({"monogram": logos.monogram(ticker)}, status_code=404)
    return Response(data, media_type="image/png", headers={"Cache-Control": "max-age=86400"})


# --------------------------------------------------------------------------- analyses
class AnalysisIn(BaseModel):
    ticker: str
    quarters: int = 8
    model_id: str | None = None  # None -> active model; "dictionary" -> no neural model
    refresh: bool = False  # re-download SEC financial data first (a new filing just arrived)


class Job:
    def __init__(self, req: AnalysisIn):
        self.id = uuid.uuid4().hex[:12]
        self.req = req
        self.status = "running"
        self.progress = 0.0
        self.message = "Starting"
        self.error = ""
        self.analysis: Analysis | None = None
        self.started = time.time()


_jobs: "OrderedDict[str, Job]" = OrderedDict()
_jobs_lock = threading.Lock()


def _run_job(job: Job) -> None:
    if web.WEB:
        job.message = "Waiting for a free slot…"
        with web.job_slots:
            _run_job_now(job)
    else:
        _run_job_now(job)


def _run_job_now(job: Job) -> None:
    def progress(p: float, msg: str) -> None:
        job.progress, job.message = min(1.0, p), msg

    try:
        mid = job.req.model_id
        if job.req.refresh:
            client = EdgarClient(sec_user_agent())
            client.get_json(FACTS_URL.format(cik=client.lookup(job.req.ticker).cik), ttl_hours=0)
        job.analysis = analyze(job.req.ticker, max(4, min(12, job.req.quarters)),
                               use_finbert=(mid != "dictionary"), model_id=None if mid in (None, "dictionary") else mid,
                               user_agent=sec_user_agent(), progress=progress)
        job.status, job.progress, job.message = "done", 1.0, "Done"
        _record_history(job)
    except EdgarError as exc:
        job.status, job.error = "error", str(exc)
    except Exception as exc:  # report, don't crash the engine
        job.status, job.error = "error", f"Unexpected problem while analysing: {exc}"


@app.post("/api/analyses", dependencies=auth)
def start_analysis(body: AnalysisIn) -> dict:
    if not config.valid_user_agent(sec_user_agent()):
        raise HTTPException(400, "Add your name and e-mail in Settings first (the SEC requires it).")
    return {"job_id": _start_job(body).id}


def _start_job(req: AnalysisIn) -> Job:
    job = Job(req)
    with _jobs_lock:
        _jobs[job.id] = job
        while len(_jobs) > (200 if web.WEB else 16):  # many visitors on the web
            _jobs.popitem(last=False)
    threading.Thread(target=_run_job, args=(job,), daemon=True, name=f"analysis-{job.id}").start()
    return job


def _job(job_id: str) -> Job:
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Analysis not found (the app may have restarted)")
    return job


@app.get("/api/analyses/{job_id}", dependencies=auth)
async def analysis_status(job_id: str, wait: bool = True) -> dict:
    job = _job(job_id)
    if web.WEB and wait:
        # Cloud Run only gives the server CPU while it answers a request, so hold this one open until
        # something changes (up to 20 s); the analysis keeps running at full speed meanwhile.
        seen, until = (job.status, round(job.progress, 2), job.message), time.time() + 20
        while job.status == "running" and (job.status, round(job.progress, 2), job.message) == seen and time.time() < until:
            await asyncio.sleep(0.25)
    return {"job_id": job.id, "status": job.status, "progress": job.progress, "message": job.message,
            "error": job.error, "elapsed": time.time() - job.started}


def _done(job_id: str) -> Analysis:
    job = _job(job_id)
    if job.status != "done" or not job.analysis:
        raise HTTPException(409, "Analysis is not finished")
    return job.analysis


def _facts_result(a: Analysis) -> dict:
    """The parts of a result an AI summary is written from (no charts)."""
    insights = build_insights(a)
    v_label, v_detail = verdict(insights)
    q = a.latest
    return clean({
        "company": {"ticker": a.company.ticker, "name": a.company.name, "financial": redflags.is_financial(a.sic)},
        "latest": {"label": q.fq.label, "period_end": q.period_end, "form": q.filing.form, "filed": q.filing.filing_date},
        "verdict": {"label": v_label, "detail": v_detail},
        "kpis": kpis(a), "insights": [{"area": i.area, "text": i.text, "signal": i.signal} for i in insights],
        "red_flags": q.redflags or {}, "insiders": a.insiders,
        "evidence": [{"quarter": q.fq.label, "docs": [
            {"label": SECTIONS[sec], "top_positive": d.get("top_positive", []), "top_negative": d.get("top_negative", [])}
            for sec, d in q.docs.items()]}],
    })


@app.get("/api/analyses/{job_id}/result", dependencies=auth)
def analysis_result(job_id: str, theme: str = "light") -> dict:
    a = _done(job_id)
    mode = "dark" if theme == "dark" else "light"
    insights = build_insights(a)
    v_label, v_detail = verdict(insights)
    figs = {k: json.loads(f.to_json()) for k, f in charts.all_charts(a, mode).items()}
    h = a.latest.health or {"metrics": {}, "metric_scores": {}}
    evidence = []
    for q in reversed(a.quarters):
        evidence.append({"quarter": q.fq.label, "docs": [
            {"section": sec, "label": SECTIONS[sec], "n_sentences": d["n_sentences"], "lm": d["lm"],
             "model_score": (d.get("finbert") or {}).get("score"), "top_positive": d.get("top_positive", []),
             "top_negative": d.get("top_negative", []), "source_url": d["source_url"]}
            for sec, d in q.docs.items()]})
    return clean({
        "company": {"ticker": a.company.ticker, "name": a.company.name, "cik": a.company.cik,
                    "industry": a.sic_description, "financial": redflags.is_financial(a.sic)},
        "latest": {"label": a.latest.fq.label, "period_end": a.latest.period_end, "form": a.latest.filing.form,
                   "filed": a.latest.filing.filing_date},
        "quarters": len(a.quarters),
        "method": {"model_id": a.model_id, "model_name": a.model_name, "used_model": a.used_finbert,
                   "dictionary_source": a.dictionary_source},
        "generated_at": a.generated_at,
        "kpis": [k | {"help": explain.KPI_HELP.get(k["name"], "")} for k in kpis(a)],
        "sparks": charts.sparkline_series(a),
        "verdict": {"label": v_label, "detail": v_detail},
        "insights": [{"area": i.area, "text": i.text, "signal": i.signal} for i in insights],
        "charts": figs,
        "table": data_table(a),
        "scorecard": [{"metric": label, "value": metric_value(k, h["metrics"].get(k)),
                       "score": h["metric_scores"].get(k)} for k, label in METRIC_LABELS.items()],
        "fscore": a.latest.fscore,
        "red_flags": (a.latest.redflags or {}) | {"history": [
            {"quarter": q.fq.label,
             "beneish": ((q.redflags or {}).get("beneish") or {}).get("score"),
             "altman": ((q.redflags or {}).get("altman") or {}).get("score"),
             "accruals": ((q.redflags or {}).get("accruals") or {}).get("score")} for q in a.quarters]},
        "evidence": evidence,
        "insiders": a.insiders,
        "sources": a.sources(),
        "warnings": a.warnings,
    })


@app.get("/api/analyses/{job_id}/changes", dependencies=auth)
def analysis_changes(job_id: str, quarter: str = "", vs: str = Query("yoy", pattern="^(prev|yoy)$"),
                     section: str = Query("mdna", pattern="^(mdna|risk)$")) -> dict:
    """New, removed and reworded sentences in a quarter's MD&A or risk factors vs an earlier filing."""
    a = _done(job_id)
    label = quarter or a.latest.fq.label
    try:
        out = changes.compare(a, label, vs, section, sec_user_agent())
    except KeyError:
        raise HTTPException(404, f"{label} is not part of this analysis")
    except EdgarError as exc:
        raise HTTPException(502, str(exc))
    return clean(out | {"options": changes.options(a)})


@app.get("/api/analyses/{job_id}/report.html", dependencies=auth)
def report_html(job_id: str) -> Response:
    a = _done(job_id)
    name = f"{a.company.ticker}_{a.latest.fq.slug}_report.html"
    return Response(build_html(a, offline=True), media_type="text/html",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/analyses/{job_id}/report.pdf", dependencies=auth)
def report_pdf(job_id: str) -> Response:
    a = _done(job_id)
    name = f"{a.company.ticker}_{a.latest.fq.slug}_report.pdf"
    return Response(build_pdf(a), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/analyses/{job_id}/data.csv", dependencies=auth)
def report_csv(job_id: str) -> Response:
    a = _done(job_id)
    buf = io.StringIO()
    pd.DataFrame(data_table(a)).to_csv(buf, index=False)
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{a.company.ticker}_quarters.csv"'})


@app.post("/api/analyses/{job_id}/export", dependencies=auth)
def export(job_id: str, kind: str = Query("pdf", pattern="^(pdf|html|csv)$")) -> dict:
    """Save a report into ~/Downloads (desktop app) and return its path."""
    from pathlib import Path

    a = _done(job_id)
    base = f"{a.company.ticker}_{a.latest.fq.slug}"
    folder = Path.home() / "Downloads"
    folder.mkdir(parents=True, exist_ok=True)
    if kind == "pdf":
        path, data = folder / f"{base}_report.pdf", build_pdf(a)
    elif kind == "html":
        path, data = folder / f"{base}_report.html", build_html(a, offline=True).encode("utf-8")
    else:
        buf = io.StringIO()
        pd.DataFrame(data_table(a)).to_csv(buf, index=False)
        path, data = folder / f"{a.company.ticker}_quarters.csv", buf.getvalue().encode("utf-8")
    n = 1
    while path.exists():  # never overwrite an earlier export
        path = path.with_name(f"{path.stem.split(' (')[0]} ({n}){path.suffix}")
        n += 1
    path.write_bytes(data)
    return {"path": str(path)}


# --------------------------------------------------------------------------- recent analyses
def _history_path():
    return config.DATA_DIR / "history.json"


def load_history() -> list[dict]:
    try:
        return json.loads(_history_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def snapshot(a: Analysis) -> dict:
    """Headline numbers for one analysis, used by Recent analyses and the Portfolio table."""
    def num(v):
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None
        return None if math.isnan(v) or math.isinf(v) else v

    lbl, ya = a.latest.fq.label, a.latest.fq.year_ago().label
    st, ht, fin = a.sentiment_table(), a.health_table(), a.financials
    col = lambda df, row, c: num(df.loc[row, c]) if (not df.empty and row in df.index and c in df.columns) else None
    tone, tone_ya = col(st, lbl, "tone_index"), col(st, ya, "tone_index")
    health, health_ya = col(ht, lbl, "overall"), col(ht, ya, "overall")
    return {
        "ticker": a.company.ticker, "name": a.company.name, "model_name": a.model_name, "latest": lbl,
        "period_end": a.latest.period_end, "form": a.latest.filing.form, "filed": a.latest.filing.filing_date,
        "verdict": verdict(build_insights(a))[0], "health": health, "band": (a.latest.health or {}).get("band"),
        "health_change": health - health_ya if health is not None and health_ya is not None else None,
        "tone": tone, "tone_change": tone - tone_ya if tone is not None and tone_ya is not None else None,
        "revenue": col(fin, lbl, "revenue"), "revenue_yoy": col(fin, lbl, "revenue_yoy"),
        "eps_yoy": col(fin, lbl, "eps_diluted_yoy"), "gross_margin": col(fin, lbl, "gross_margin"),
        "fscore": (a.latest.fscore or {}).get("score"),
        "red_flags": (a.latest.redflags or {}).get("count") if (a.latest.redflags or {}).get("applicable") else None,
        "red_flag_names": (a.latest.redflags or {}).get("flags", []),
        "insider_buys": ((a.insiders or {}).get("summary") or {}).get("buys", {}).get("value") if a.insiders else None,
        "insider_sells": ((a.insiders or {}).get("summary") or {}).get("sells", {}).get("value") if a.insiders else None,
    }


def _record_history(job: "Job") -> None:
    a = job.analysis
    if not a:
        return
    try:
        entry = clean(snapshot(a) | {"quarters": job.req.quarters, "model_id": job.req.model_id,
                                     "analysed_at": time.time()})
        before = next((h for h in load_history() if h["ticker"] == entry["ticker"]), None)
        _flag_alert(before, entry)
        _auto_brief(job)
        hist = [h for h in load_history() if not (h["ticker"] == entry["ticker"] and h.get("model_id") == entry["model_id"])]
        hist.insert(0, entry)
        config.atomic_write(_history_path(), json.dumps(hist[:(2000 if web.WEB else 60)], indent=1))
    except Exception:
        pass  # history is a convenience; never fail an analysis over it


def _flag_alert(before: dict | None, after: dict) -> None:
    """A followed company's latest analysis shows a red flag it didn't have before: raise a 'flag' alert."""
    if before is None or not any(i["ticker"] == after["ticker"] for i in watchlist.load()):
        return
    old, new = set(before.get("red_flag_names") or []), set(after.get("red_flag_names") or [])
    added = sorted(new - old)
    if not added or (before.get("latest") == after.get("latest") and (before.get("red_flags") or 0) >= (after.get("red_flags") or 0)):
        return
    watchlist.add_alert({"kind": "flag", "ticker": after["ticker"], "name": after["name"], "form": after.get("form"),
                         "filed": str(after.get("filed") or "")[:10] or None, "period": after.get("latest"),
                         "flags": added, "red_flags": after.get("red_flags"), "health": after.get("health"),
                         "health_change": after.get("health_change")})


@app.get("/api/history", dependencies=auth)
def history() -> list[dict]:
    if web.WEB:  # analyses are shared, but each visitor only sees the companies they opened or follow
        mine = set(web.watched()) | set(web.recent())
        return [h for h in load_history() if h["ticker"] in mine]
    return load_history()


@app.delete("/api/history", dependencies=auth)
def clear_history() -> dict:
    _history_path().unlink(missing_ok=True)
    return {"ok": True}


# --------------------------------------------------------------------------- updates, backup, diagnostics
def _with_images(notes: list[dict]) -> list[dict]:
    for n in notes:
        for h in n.get("highlights", []):
            if h.get("image"):
                h["image_url"] = whatsnew.image_url(n["version"], h["image"], h.get("image_tag"))
    return notes


@app.get("/api/download/mac")
def mac_download_info() -> dict:
    """The newest Mac app's disk images (the web version's download button)."""
    return support.mac_downloads()


@app.get("/download/mac/{arch}")
def mac_download(arch: str) -> Response:
    """Send the visitor straight to the newest disk image for their Mac (Apple silicon or Intel)."""
    from fastapi.responses import RedirectResponse

    info = support.mac_downloads()
    f = info["files"].get(arch if arch in support.MAC_ARCHES else "arm64")
    return RedirectResponse(f["url"] if f else info["page"], status_code=302)


@app.get("/api/whatsnew", dependencies=auth)
def get_whatsnew() -> dict:
    """{current, seen, show: notes to show after an update, all: every version's notes}."""
    seen = models.load_settings().get("whatsnew_seen")
    return {"current": __version__, "seen": seen, "show": _with_images(whatsnew.since(seen)),
            "all": _with_images(whatsnew.load_all())}


@app.get("/api/update", dependencies=auth)
def update_check(force: bool = False) -> dict:
    return support.check_update(force=force)


@app.post("/api/backup", dependencies=auth)
def backup_save() -> dict:
    """Save a backup .zip into ~/Downloads and return its path."""
    path = support.save_backup()
    models.save_settings(last_backup=time.time())
    return {"path": str(path)}


@app.get("/api/backup.zip", dependencies=auth)
def backup_download() -> Response:
    models.save_settings(last_backup=time.time())
    return Response(support.make_backup(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="EarningsPulse backup.zip"'})


class RestoreIn(BaseModel):
    path: str


@app.post("/api/backup/restore", dependencies=auth)
async def backup_restore(request: Request) -> dict:
    """Restore from a backup: JSON {"path": ...} (desktop file picker) or the raw .zip as the body."""
    from pathlib import Path

    if request.headers.get("content-type", "").startswith("application/json"):
        p = Path(RestoreIn(**(await request.json())).path).expanduser()
        if p.suffix.lower() != ".zip" or not p.is_file():
            raise HTTPException(400, "Choose an EarningsPulse backup (.zip file).")
        if p.stat().st_size > support.BACKUP_MAX_BYTES:
            raise HTTPException(400, "That file is too large to be an EarningsPulse backup.")
        data = p.read_bytes()
    else:
        data = await request.body()
    try:
        result = support.restore_backup(data)
    except support.BackupError as exc:
        raise HTTPException(400, str(exc))
    checker.wake.set()  # look for new filings for the restored portfolio
    return result


@app.get("/api/diagnostics", dependencies=auth)
def diagnostics() -> dict:
    s = models.load_settings()
    name, email = split_identity(sec_user_agent())
    upd = support._update_cache.get("data") or {}
    extra = {
        "SEC identity set": config.valid_user_agent(sec_user_agent()),
        "Active tone model": models.display_name(models.active_model()),
        "Installed models": ", ".join(models.installed_models()) or "none",
        "Data folder": str(config.DATA_DIR),
        "Storage": ", ".join(f"{k} {v / 1e6:.1f} MB" for k, v in storage()["sizes"].items()),
        "Portfolio companies": len(watchlist.load()),
        "Alerts": len(watchlist.alerts()),
        "Recent analyses": len(load_history()),
        "Analyses this session": f"{sum(1 for j in _jobs.values() if j.status == 'done')} done, "
                                 f"{sum(1 for j in _jobs.values() if j.status == 'error')} failed",
        "Last analysis error": next((j.error for j in reversed(list(_jobs.values())) if j.status == "error"), "none"),
        "Filing check": f"last {time.strftime('%Y-%m-%d %H:%M', time.localtime(checker.last_run))}" if checker.last_run else "not run yet",
        "Filing check error": checker.last_error or "none",
        "Latest release": upd.get("latest", "not checked"),
        "Theme / text size": f"{s.get('theme', 'system')} / {s.get('text_scale', 1.0)}",
    }
    extra["Confirmed earnings dates"] = "on" if earnings_calendar.api_key() else "off"
    secrets = [v for v in earnings_calendar.load_secrets().values() if isinstance(v, str) and v]
    return {"text": support.diagnostics(extra, [name, email, *name.split(), *secrets])}


# --------------------------------------------------------------------------- storage
MOVABLE = ("cache", "models", "summaries", "backups", "settings.json", "secrets.json", "history.json", "watchlist.json", "alerts.json")


def _size(path) -> int:
    from pathlib import Path

    p = Path(path)
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


@app.get("/api/storage", dependencies=auth)
def storage() -> dict:
    d = config.DATA_DIR
    return {"data_dir": str(d), "sizes": {
        "filings": _size(d / "cache"), "models": _size(d / "models"),
        "summaries": _size(d / "summaries"), "logs": _size(d / "logs"),
    }}


@app.post("/api/storage/clear-cache", dependencies=auth)
def clear_cache() -> dict:
    """Delete downloaded filings (they are fetched again when needed). Models are kept."""
    shutil.rmtree(config.DATA_DIR / "cache", ignore_errors=True)
    global _companies
    _companies = []
    return storage()


class MoveIn(BaseModel):
    target: str
    remove_old: bool = True


@app.post("/api/storage/move", dependencies=auth)
def move_storage(body: MoveIn) -> dict:
    """Copy filings, models, summaries and settings into <chosen folder>/EarningsPulse.

    The desktop app then records the new location and restarts so the engine uses it.
    Only EarningsPulse's own files are ever copied or removed.
    """
    from pathlib import Path

    chosen = Path(body.target).expanduser()
    if not chosen.is_dir():
        raise HTTPException(400, "That folder does not exist.")
    dest = chosen if chosen.name == "EarningsPulse" else chosen / "EarningsPulse"
    src = config.DATA_DIR
    if dest.resolve() == src.resolve():
        return {"data_dir": str(dest), "moved": False}
    if src.resolve() in dest.resolve().parents:
        raise HTTPException(400, "Choose a folder outside the current data folder.")
    try:
        dest.mkdir(parents=True, exist_ok=True)
        probe = dest / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError:
        raise HTTPException(400, "EarningsPulse cannot write to that folder. Choose another one.")
    needed = sum(_size(src / n) for n in MOVABLE)
    if shutil.disk_usage(dest).free < needed * 1.1:
        raise HTTPException(400, f"Not enough free space there ({needed / 1e9:.1f} GB needed).")
    for name in MOVABLE:
        s, t = src / name, dest / name
        if s.is_dir():
            shutil.copytree(s, t, dirs_exist_ok=True)
        elif s.is_file():
            shutil.copy2(s, t)
    if body.remove_old:
        for name in MOVABLE:
            p = src / name
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            elif p.is_file():
                p.unlink(missing_ok=True)
    return {"data_dir": str(dest), "moved": True}


# --------------------------------------------------------------------------- models
@app.get("/api/models", dependencies=auth)
def list_models() -> dict:
    active = models.active_model()
    out = []
    for m in models.catalog():
        out.append(m | {"installed": models.is_installed(m["id"]), "active": m["id"] == active,
                        "disk_bytes": models.disk_usage(m["id"]), "download": models.download_status(m["id"])})
    return {"models": out, "active": active, "active_name": models.display_name(active)}


@app.post("/api/models/{model_id}/download", dependencies=auth)
def download_model(model_id: str) -> dict:
    models.model_info(model_id)  # 404-like error for unknown ids
    return models.start_download(model_id)


@app.delete("/api/models/{model_id}/download", dependencies=auth)
def cancel_model_download(model_id: str) -> dict:
    models.cancel_download(model_id)
    return {"ok": True}


@app.post("/api/models/{model_id}/activate", dependencies=auth)
def activate_model(model_id: str) -> dict:
    try:
        models.set_active(None if model_id == "dictionary" else model_id)
    except models.ModelError as exc:
        raise HTTPException(400, str(exc))
    return list_models()


@app.delete("/api/models/{model_id}", dependencies=auth)
def delete_model(model_id: str) -> dict:
    models.remove(model_id)
    return list_models()


class CustomModelIn(BaseModel):
    source: str
    value: str
    name: str | None = None


@app.post("/api/models/custom", dependencies=auth)
def add_custom_model(body: CustomModelIn) -> dict:
    """Add a model from Hugging Face ("hf"), a folder ("folder") or a .zip link ("url"); runs in the background."""
    from . import custom_models

    return custom_models.start(body.source, body.value, body.name)


@app.get("/api/models/custom/{job_id}", dependencies=auth)
def custom_model_status(job_id: str) -> dict:
    from . import custom_models

    return custom_models.status(job_id)


@app.delete("/api/models/custom/{job_id}", dependencies=auth)
def cancel_custom_model(job_id: str) -> dict:
    from . import custom_models

    custom_models.cancel(job_id)
    return {"ok": True}


@app.exception_handler(models.ModelError)
def model_error(_, exc: models.ModelError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


# --------------------------------------------------------------------------- guide
@app.get("/api/guide", dependencies=auth)
def guide() -> dict:
    return {"charts": explain.CHART_GUIDES, "glossary": explain.GLOSSARY, "kpi_help": explain.KPI_HELP}


# --------------------------------------------------------------------------- watchlist & alerts
def _watch_client() -> EdgarClient | None:
    ua = sec_user_agent()
    return EdgarClient(ua) if config.valid_user_agent(ua) else None


def _auto_analyse(item: dict) -> str | None:
    """A watched company filed a new 10-Q/10-K: analyse it now so it is ready when the user looks."""
    prev = next((h for h in load_history() if h["ticker"] == item["ticker"]), None)
    req = AnalysisIn(ticker=item["ticker"], quarters=(prev or {}).get("quarters", 8), refresh=True)
    return _start_job(req).id


def _early_tone(item: dict, filing) -> dict | None:
    """A watched company's results 8-K arrived: score the press release now, with the model its last analysis used."""
    from .analysis import early_press_tone
    from .sentiment import finbert_available

    client = _watch_client()
    if client is None:
        return None
    prev = next((h for h in load_history() if h["ticker"] == item["ticker"]), None)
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
    for h in load_history():  # newest first: keep each company's latest analysis
        hist.setdefault(h["ticker"], h)
    out = []
    for i in watchlist.load():
        h = hist.get(i["ticker"]) or {}
        out.append({k: v for k, v in i.items() if k != "seen"} | {k: h.get(k) for k in SNAP_KEYS})
    return out


@app.get("/api/watchlist", dependencies=auth)
def get_watchlist() -> dict:
    wl = watchlist.load()
    items = [i | {"batch": batch.state.get(i["ticker"])} for i in _watched()]
    # companies are checked when added, too
    last = max([checker.last_run or 0] + [i.get("last_checked") or 0 for i in wl]) or None
    return clean({"items": items, "checking": checker.running, "last_run": last, "error": checker.last_error,
                  "batch": batch.summary(),
                  "next_run": (last + watchlist.CHECK_EVERY_SECONDS) if last else None,
                  "unread": sum(1 for a in watchlist.alerts() if not a["read"])})


@app.post("/api/watchlist", dependencies=auth)
def add_watch(body: WatchIn) -> dict:
    client = _watch_client()
    if client is None:
        raise HTTPException(400, "Add your name and e-mail in Settings first (the SEC requires it).")
    try:
        return clean({k: v for k, v in watchlist.add(client, body.ticker).items() if k != "seen"})
    except EdgarError as exc:
        raise HTTPException(404, str(exc))


class BulkIn(BaseModel):
    tickers: list[str]


@app.post("/api/watchlist/bulk", dependencies=auth)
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
            prev = next((h for h in load_history() if h["ticker"] == t), None)
            job = Job(AnalysisIn(ticker=t, quarters=(prev or {}).get("quarters", 8)))
            with _jobs_lock:
                _jobs[job.id] = job
            _run_job(job)
            with self.lock:
                self.state[t] = {"status": job.status, "job_id": job.id, "error": job.error}


batch = Batch()


class BatchIn(BaseModel):
    tickers: list[str] | None = None  # None: every followed company
    stale_only: bool = False          # only companies never analysed or with a newer filing


@app.post("/api/portfolio/analyse", dependencies=auth)
def portfolio_analyse(body: BatchIn) -> dict:
    if not config.valid_user_agent(sec_user_agent()):
        raise HTTPException(400, "Add your name and e-mail in Settings first (the SEC requires it).")
    hist: dict[str, dict] = {}
    for h in load_history():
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


@app.delete("/api/portfolio/analyse", dependencies=auth)
def portfolio_cancel() -> dict:
    batch.cancel()
    return batch.summary()


@app.delete("/api/watchlist/{ticker}", dependencies=auth)
def remove_watch(ticker: str) -> dict:
    watchlist.remove(ticker)
    return {"ok": True}


@app.post("/api/watchlist/check", dependencies=auth)
def check_watchlist() -> dict:
    if checker.running:
        return {"new": [], "busy": True}
    return clean({"new": checker.run_now(), "busy": False})


@app.get("/api/alerts", dependencies=auth)
def get_alerts() -> list[dict]:
    out = []
    for a in watchlist.alerts():
        job = _jobs.get(a.get("job_id") or "")
        out.append(a | {"job_status": job.status if job else None})
    return clean(out)


class ReadIn(BaseModel):
    id: str | None = None  # None marks every alert read


@app.post("/api/alerts/read", dependencies=auth)
def read_alerts(body: ReadIn) -> dict:
    watchlist.mark_read(body.id)
    return {"ok": True}


@app.delete("/api/alerts", dependencies=auth)
def clear_alerts() -> dict:
    watchlist.clear_alerts()
    return {"ok": True}


# --------------------------------------------------------------------------- today, news, discover
def _sec() -> EdgarClient:
    client = _watch_client()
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


@app.get("/api/today", dependencies=auth)
def get_today() -> dict:
    _calendar_tick()
    cos = _watched()
    for c in cos:
        c["name_short"] = today.short_name(c.get("name") or c["ticker"])
        c["sentence"] = today.sentence(c)
    alerts_all = watchlist.alerts()
    unread = sum(1 for a in alerts_all if not a["read"])
    dated = [c for c in cos if c.get("filed") and c.get("verdict")]
    latest = max(dated, key=lambda c: str(c["filed"]), default=None)
    soon, feed = [], []
    client = _watch_client()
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
    return clean({"date": time.strftime("%Y-%m-%d"), "headline": today.headline(cos),
                  "lede": today.lede(cos, unread, latest), "pulse": today.pulse(cos),
                  "latest": latest, "companies": cos, "unread": unread,
                  "soon": soon[:6],
                  "news": feed[:6], "has_identity": client is not None})


@app.get("/api/news/{ticker}", dependencies=auth)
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
    return clean({"ticker": co.ticker, "name": co.name, "items": items,
                  "expected": expected,
                  "results_tone": [{"date": i["date"], "tone": i["tone"]} for i in reversed(toned[:4])],
                  "method": "AI model" if _news_model() else "word list"})


@app.get("/api/discover/leaders", dependencies=auth)
def discover_leaders(metric: str = Query("growth", pattern="^(growth|margin|profit)$"),
                     universe: str = Query("large", pattern="^(large|all)$"), limit: int = Query(25, le=100)) -> dict:
    return clean(discover.leaders(_sec(), metric, universe, limit))


@app.get("/api/discover/just-filed", dependencies=auth)
def discover_just_filed(universe: str = Query("large", pattern="^(large|all)$")) -> list[dict]:
    return clean(discover.just_filed(_sec(), universe))


@app.get("/api/discover/week", dependencies=auth)
def discover_week(universe: str = Query("large", pattern="^(large|all)$")) -> list[dict]:
    _calendar_tick()
    return clean(discover.expected_week(_sec(), universe=universe, confirmed=earnings_calendar.table()))


@app.get("/api/calendar", dependencies=auth)
def calendar_status() -> dict:
    return earnings_calendar.status()


@app.post("/api/calendar/refresh", dependencies=auth)
def calendar_refresh() -> dict:
    try:
        st = earnings_calendar.refresh(force=True)
    except earnings_calendar.CalendarError as exc:
        earnings_calendar.record_error(str(exc))
        raise HTTPException(400, str(exc))
    _expected_cache.clear()
    return st


# --------------------------------------------------------------------------- AI summaries (0.9)
def ai_settings(s: dict | None = None) -> dict:
    s = s if s is not None else models.load_settings()
    if web.WEB:
        return {"engine": "off", "auto": False, "web": True,
                "claude": {"has_key": False, "key": "", "model": ai_engines.DEFAULT_CLAUDE_MODEL, "models": []}}
    key = ai_engines.claude_key()
    model = s.get("claude_model", ai_engines.DEFAULT_CLAUDE_MODEL)
    return {"engine": s.get("ai_engine", "off"), "auto": bool(s.get("ai_auto", True)),
            "claude": {"has_key": bool(key), "key": secretstore.masked(key), "model": model,
                       "models": [{"id": k, "label": v[0], "input": v[1], "output": v[2]} for k, v in ai_engines.CLAUDE_MODELS.items()]}}


def _ai_choice() -> tuple[str, str]:
    st = ai_settings()
    if st["engine"] == "off":
        raise HTTPException(400, "Turn on AI summaries in Settings → AI summaries first.")
    return st["engine"], st["claude"]["model"]


def _ai_run(fn):
    try:
        return clean(fn())
    except ai_engines.AIError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/ai", dependencies=auth)
def ai_status() -> dict:
    return ai_settings() | {"apple": ai_engines.apple_status(), "local": ai_engines.local_status()}


@app.post("/api/ai/local/download", dependencies=auth)
def ai_local_download() -> dict:
    ok, why = ai_engines.local_supported()
    if not ok:
        raise HTTPException(400, why)
    ai_engines.local_download()
    return ai_engines.local_status()


@app.delete("/api/ai/local/download", dependencies=auth)
def ai_local_cancel() -> dict:
    ai_engines.local_cancel()
    return ai_engines.local_status()


@app.delete("/api/ai/local", dependencies=auth)
def ai_local_delete() -> dict:
    ai_engines.local_delete()
    return ai_engines.local_status()


class AIIn(BaseModel):
    kind: str = "brief"          # brief | changes
    force: bool = False
    quarter: str = ""
    vs: str = "yoy"
    section: str = "mdna"


def _ai_inputs(job_id: str, body: AIIn, engine: str) -> tuple[str, str | None, dict | None]:
    a = _done(job_id)
    if body.kind == "changes":
        try:
            ch = changes.compare(a, body.quarter or a.latest.fq.label, body.vs if body.vs in ("prev", "yoy") else "yoy",
                                 body.section if body.section in ("mdna", "risk") else "mdna", sec_user_agent())
        except (KeyError, EdgarError) as exc:
            raise HTTPException(400, f"Couldn't compare the text ({exc}).")
        if not ch.get("available"):
            raise HTTPException(400, ch.get("note") or "There's no earlier filing to compare with.")
        facts, sentences = ai_summary.changes_facts(clean(ch), engine)
        return facts, None, sentences
    r = _facts_result(a)
    fallback = today.sentence(next((h for h in load_history() if h["ticker"] == a.company.ticker), {}) or {}) or r["verdict"]["label"]
    return ai_summary.brief_facts(r, engine), fallback, None


@app.get("/api/analyses/{job_id}/ai", dependencies=auth)
def analysis_ai_cached(job_id: str, kind: str = Query("brief", pattern="^(brief|changes)$"), quarter: str = "",
                       vs: str = "yoy", section: str = "mdna") -> dict:
    """A summary written earlier for exactly these facts, if any (never generates)."""
    st = ai_settings()
    if st["engine"] == "off":
        return {"summary": None, "engine": "off"}
    body = AIIn(kind=kind, quarter=quarter, vs=vs, section=section)
    if kind == "changes":
        return {"summary": None, "engine": st["engine"]}  # comparing text is slow; the Changes tab asks explicitly
    facts, _, _ = _ai_inputs(job_id, body, st["engine"])
    model = st["claude"]["model"] if st["engine"] == "claude" else st["engine"]
    return clean({"summary": ai_summary.cached(kind, facts, st["engine"], model), "engine": st["engine"]})


@app.post("/api/analyses/{job_id}/ai", dependencies=auth)
def analysis_ai(job_id: str, body: AIIn) -> dict:
    engine, model = _ai_choice()
    facts, fallback, sentences = _ai_inputs(job_id, body, engine)
    return _ai_run(lambda: {"summary": ai_summary.write(body.kind if body.kind in ("brief", "changes") else "brief", facts,
                                                        engine, model, fallback, sentences, force=body.force)})


@app.get("/api/today/ai", dependencies=auth)
def today_ai_cached() -> dict:
    st = ai_settings()
    if st["engine"] == "off":
        return {"summary": None, "engine": "off"}
    facts = ai_summary.week_facts(get_today(), st["engine"])
    model = st["claude"]["model"] if st["engine"] == "claude" else st["engine"]
    return clean({"summary": ai_summary.cached("week", facts, st["engine"], model), "engine": st["engine"]})


class ForceIn(BaseModel):
    force: bool = False


@app.post("/api/today/ai", dependencies=auth)
def today_ai(body: ForceIn) -> dict:
    engine, model = _ai_choice()
    t = get_today()
    facts = ai_summary.week_facts(t, engine)
    fallback = " ".join(x for x in (t.get("headline"), t.get("lede")) if x) or None
    return _ai_run(lambda: {"summary": ai_summary.write("week", facts, engine, model, fallback, force=body.force)})


def _auto_brief(job: "Job") -> None:
    """With 'write automatically' on, a followed company's new analysis gets its brief in the background."""
    st = ai_settings()
    a = job.analysis
    if st["engine"] == "off" or not st["auto"] or not a or not any(i["ticker"] == a.company.ticker for i in watchlist.load()):
        return
    if st["engine"] == "local" and not ai_engines.local_path().exists():
        return

    def run():
        try:
            r = _facts_result(a)
            fallback = r["verdict"]["label"]
            ai_summary.write("brief", ai_summary.brief_facts(r, st["engine"]), st["engine"], st["claude"]["model"], fallback)
        except Exception:  # noqa: BLE001 - a summary is a bonus; the analysis already succeeded
            pass
    threading.Thread(target=run, daemon=True, name="ai-auto").start()


# --------------------------------------------------------------------------- compare companies
class CompareIn(BaseModel):
    tickers: list[str]


class CompareJob:
    def __init__(self, tickers: list[str]):
        self.id = uuid.uuid4().hex[:12]
        self.tickers = tickers
        self.status, self.progress, self.message, self.error = "running", 0.0, "Starting", ""
        self.job_ids: list[str] = []


_compares: "OrderedDict[str, CompareJob]" = OrderedDict()


def _latest_done_job(ticker: str) -> Job | None:
    done = [j for j in _jobs.values() if j.status == "done" and j.analysis and j.analysis.company.ticker == ticker]
    return max(done, key=lambda j: j.started) if done else None


def _run_compare(cj: CompareJob) -> None:
    try:
        for n, t in enumerate(cj.tickers):
            job = _latest_done_job(t)
            if job is None:
                prev = next((h for h in load_history() if h["ticker"] == t), None)
                job = Job(AnalysisIn(ticker=t, quarters=(prev or {}).get("quarters", 8),
                                     model_id=(prev or {}).get("model_id")))
                with _jobs_lock:
                    _jobs[job.id] = job
                cj.message = f"Analysing {t}"
                base = n / len(cj.tickers)
                # mirror the analysis progress into the comparison's progress
                stop = threading.Event()

                def mirror(j=job, b=base):
                    while not stop.wait(0.3):
                        cj.progress = b + j.progress / len(cj.tickers)
                threading.Thread(target=mirror, daemon=True).start()
                _run_job(job)
                stop.set()
                if job.status != "done":
                    raise EdgarError(f"{t}: {job.error}")
            cj.job_ids.append(job.id)
            cj.progress = (n + 1) / len(cj.tickers)
        cj.status, cj.message = "done", "Done"
    except Exception as exc:
        cj.status, cj.error = "error", str(exc)


@app.post("/api/compare", dependencies=auth)
def start_compare(body: CompareIn) -> dict:
    tickers = list(dict.fromkeys(t.strip().upper() for t in body.tickers if t.strip()))
    if not 2 <= len(tickers) <= 3:
        raise HTTPException(400, "Pick two or three companies to compare.")
    if not config.valid_user_agent(sec_user_agent()):
        raise HTTPException(400, "Add your name and e-mail in Settings first (the SEC requires it).")
    cj = CompareJob(tickers)
    _compares[cj.id] = cj
    while len(_compares) > 8:
        _compares.popitem(last=False)
    threading.Thread(target=_run_compare, args=(cj,), daemon=True, name=f"compare-{cj.id}").start()
    return {"compare_id": cj.id}


def _compare_job(cid: str) -> CompareJob:
    cj = _compares.get(cid)
    if not cj:
        raise HTTPException(404, "Comparison not found (the app may have restarted)")
    return cj


@app.get("/api/compare/{cid}", dependencies=auth)
async def compare_status(cid: str) -> dict:
    cj = _compare_job(cid)
    if web.WEB:  # hold the request open while it works, as for analyses
        seen, until = (cj.status, round(cj.progress, 2), cj.message), time.time() + 20
        while cj.status == "running" and (cj.status, round(cj.progress, 2), cj.message) == seen and time.time() < until:
            await asyncio.sleep(0.25)
    return {"compare_id": cj.id, "tickers": cj.tickers, "status": cj.status, "progress": cj.progress,
            "message": cj.message, "error": cj.error}


@app.get("/api/compare/{cid}/result", dependencies=auth)
def compare_result(cid: str, theme: str = "light") -> dict:
    cj = _compare_job(cid)
    if cj.status != "done":
        raise HTTPException(409, "Comparison is not finished")
    analyses = [_done(j) for j in cj.job_ids]
    out = compare.build(analyses, "dark" if theme == "dark" else "light", [snapshot(a) for a in analyses])
    out["job_ids"] = dict(zip(cj.tickers, cj.job_ids))
    return clean(out)


# --------------------------------------------------------------------------- entry point
def _exit_with_parent() -> None:
    """Stop the engine if the desktop app that started it goes away (crash, force quit)."""
    parent = os.getppid()

    def watch() -> None:
        while True:
            time.sleep(1.5)
            if os.getppid() != parent:  # re-parented: the app is gone
                os._exit(0)

    threading.Thread(target=watch, daemon=True, name="parent-watch").start()


def selftest() -> None:
    """Exercise the native code paths, so a signed build that macOS would refuse to run fails in CI, not on a user's Mac."""
    import matplotlib.pyplot as plt
    import onnxruntime
    import tokenizers

    fig, ax = plt.subplots(figsize=(2, 1))
    ax.plot([0, 1, 0.5])
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    pdf.cell(0, 10, "selftest")
    pdf.output()
    import anthropic  # AI summaries with Claude

    extras = [f"anthropic {anthropic.__version__}"]
    if sys.platform == "darwin" and platform.machine() == "arm64":  # the open model is built into Apple-silicon apps
        import llama_cpp
        extras.append(f"llama.cpp {llama_cpp.__version__}")
        ai = ai_engines.apple_helper()
        extras.append(f"Apple AI helper {'bundled' if ai else 'missing'}")
        if getattr(sys, "frozen", False) and not ai:
            raise SystemExit("selftest: the Apple Intelligence helper is missing from this Apple-silicon build")
    print(f"selftest ok: engine {__version__}, onnxruntime {onnxruntime.__version__} "
          f"({', '.join(onnxruntime.get_available_providers())}), tokenizers {tokenizers.__version__}, "
          f"chart {buf.tell()} bytes, {', '.join(extras)}", flush=True)


def main(argv: list[str] | None = None) -> None:
    global TOKEN
    import uvicorn

    ap = argparse.ArgumentParser(description="EarningsPulse engine")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--token", default=os.environ.get("EARNINGSPULSE_TOKEN", ""),
                    help="app token (a random one is made if none is given)")
    ap.add_argument("--app", default="", help="folder with the built app (desktop/dist): serve it here, in your browser")
    ap.add_argument("--open", action="store_true", help="open the app in your browser once it is ready")
    ap.add_argument("--selftest", action="store_true", help="load the native libraries, render a chart, and exit")
    args = ap.parse_args(argv)
    if args.selftest:
        selftest()
        return
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if web.WEB:
        serve_web()
        return
    # never run without a token: any web page you visit could otherwise call the engine
    TOKEN = args.token or secrets.token_urlsafe(24)
    if os.environ.get("EARNINGSPULSE_WATCH_PARENT"):
        _exit_with_parent()
    url = f"http://127.0.0.1:{args.port}"
    if args.app:
        from fastapi.staticfiles import StaticFiles

        if not os.path.isfile(os.path.join(args.app, "index.html")):
            raise SystemExit(f"No built app in {args.app} (index.html is missing).")
        app.mount("/", StaticFiles(directory=args.app, html=True), name="app")
        url = f"{url}/?token={TOKEN}"
    checker.start()
    print(f"EarningsPulse engine {__version__} on http://127.0.0.1:{args.port} (data: {config.DATA_DIR})", flush=True)
    if args.app:
        print(f"Open EarningsPulse: {url}", flush=True)
        if args.open:
            import webbrowser

            threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    elif not args.token:
        print(f"App token: {TOKEN}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


# --------------------------------------------------------------------------- web mode (see web.py)
def _web_items() -> list[dict]:
    client = _watch_client()
    if client is None:
        return []
    out = []
    for t in web.watched():
        def make(t=t):
            c = client.lookup(t)
            return watchlist.web_item(client, c.ticker, c.name, c.cik)
        try:
            out.append(web.cached(f"watch:{t}", 900, make))
        except Exception:  # an unknown or delisted ticker is left out, not an error
            continue
    return out


def serve_web() -> None:
    """Serve the app and the engine together for many visitors (Cloud Run sets $PORT)."""
    import uvicorn
    from fastapi.staticfiles import StaticFiles

    if not config.valid_user_agent(sec_user_agent()):
        raise SystemExit("Set SEC_USER_AGENT to a name and contact e-mail (the SEC requires it).")
    watchlist.WEB_SOURCE = _web_items
    watchlist.WEB_ALERTS = lambda: watchlist.web_alerts(_web_items())
    static = os.environ.get("EP_WEB_STATIC", "")
    if static and os.path.isdir(static):
        app.mount("/", StaticFiles(directory=static, html=True), name="app")
    port = int(os.environ.get("PORT", "8080"))
    print(f"EarningsPulse web {__version__} on port {port} (data: {config.DATA_DIR})", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning", proxy_headers=False)


if __name__ == "__main__":
    main()
