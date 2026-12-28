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
import mimetypes
import os
import pickle
import platform
import re
import secrets
import sys
import threading
import time
import uuid
from collections import OrderedDict
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.gzip import GZipMiddleware

from . import (
    __version__,
    ai_engines,
    changes,
    charts,
    config,
    earnings_calendar,
    explain,
    logos,
    models,
    redflags,
    secretstore,
    watchlist,
    web,
)
from .analysis import SECTIONS, Analysis, analyze
from .edgar import FACTS_URL, EdgarClient, EdgarError
from .health import METRIC_LABELS
from .narrative import build_insights, verdict
from .report import build_csv, build_html, build_pdf, data_table, kpis, metric_value

app = FastAPI(title="EarningsPulse engine", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["tauri://localhost", "http://tauri.localhost", "https://tauri.localhost",
                   "http://localhost:1420", "http://127.0.0.1:1420"],
    allow_methods=["*"], allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=1024)  # charts, results and the app's scripts are text: send them zipped


mimetypes.add_type("application/manifest+json", ".webmanifest")  # so phones read the home-screen details


class AppFiles(StaticFiles):
    """The built app. Hashed files under assets/ never change, so browsers keep them; index.html is always checked."""

    async def get_response(self, path: str, scope):  # type: ignore[override]
        res = await super().get_response(path, scope)
        hashed = path.replace("\\", "/").startswith("assets/")  # Windows hands the path over with backslashes
        res.headers["Cache-Control"] = "public, max-age=31536000, immutable" if hashed else "no-cache"
        return res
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
        token = web.set_visitor(request.headers.get("x-ep-watch"), request.headers.get("x-ep-recent"),
                                request.headers.get("x-ep-read"))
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
            "ai": api_ai.ai_settings(s),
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
        api_front._expected_cache.clear()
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
        if web.WEB:
            _remember_finished(job)
    except EdgarError as exc:
        job.status, job.error = "error", str(exc)
    except Exception as exc:  # report, don't crash the engine
        job.status, job.error = "error", f"Unexpected problem while analysing: {exc}"


@app.post("/api/analyses", dependencies=auth)
def start_analysis(body: AnalysisIn) -> dict:
    if not config.valid_user_agent(sec_user_agent()):
        raise HTTPException(400, "Add your name and e-mail in Settings first (the SEC requires it).")
    return {"job_id": _start_job(body).id}


# --- web: finished analyses are public and shared, so a company opened in the last few hours opens instantly
REUSE_SECONDS = float(os.environ.get("EP_WEB_REUSE_HOURS", "6")) * 3600
_finished: dict[str, tuple[float, str]] = {}  # key -> (finished at, job id)


def _reuse_key(req: AnalysisIn) -> str:
    q = max(4, min(12, req.quarters))
    return re.sub(r"[^A-Za-z0-9._-]", "_", f"{req.ticker.upper()}-{q}-{req.model_id or 'default'}")


def _saved_path(key: str):
    return config.DATA_DIR / "analyses" / f"{key}.pkl"


def _remember_finished(job: Job) -> None:
    key = _reuse_key(job.req)
    _finished[key] = (time.time(), job.id)
    try:  # survives the server going to sleep (the data folder is shared storage on the web)
        path = _saved_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(pickle.dumps(job.analysis, protocol=pickle.HIGHEST_PROTOCOL))
        tmp.replace(path)
    except Exception:
        pass


def _reuse(req: AnalysisIn) -> Job | None:
    """A finished analysis of the same company, quarters and model from the last few hours, if there is one."""
    if req.refresh:
        return None
    key = _reuse_key(req)
    hit = _finished.get(key)
    if hit and time.time() - hit[0] < REUSE_SECONDS:
        job = _jobs.get(hit[1])
        if job and job.status == "done" and job.analysis:
            return job
    path = _saved_path(key)
    try:
        age = time.time() - path.stat().st_mtime
        if age >= REUSE_SECONDS:
            return None
        analysis = pickle.loads(path.read_bytes())  # written by this server only (see _remember_finished)
    except Exception:
        return None
    job = Job(req)
    job.status, job.progress, job.message, job.analysis = "done", 1.0, "Done", analysis
    job.started = time.time() - 0.01
    with _jobs_lock:
        _jobs[job.id] = job
    _finished[key] = (time.time() - age, job.id)
    return job


def _start_job(req: AnalysisIn) -> Job:
    if web.WEB:
        hit = _reuse(req)
        if hit:
            return hit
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


_results: "OrderedDict[tuple[str, str], dict]" = OrderedDict()


@app.get("/api/analyses/{job_id}/result", dependencies=auth)
def analysis_result(job_id: str, theme: str = "light") -> dict:
    a = _done(job_id)
    mode = "dark" if theme == "dark" else "light"
    hit = _results.get((job_id, mode))
    if hit is not None:
        return hit
    out = _build_result(a, mode)
    _results[(job_id, mode)] = out
    while len(_results) > 48:
        _results.popitem(last=False)
    return out


def _build_result(a: Analysis, mode: str) -> dict:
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


def _report_brief(a: Analysis) -> dict | None:
    """The AI brief already written for exactly this analysis (never writes a new one for a report)."""
    try:
        return api_ai.cached_brief(a)
    except Exception:  # noqa: BLE001 - a report never fails over its optional AI part
        return None


def _report(a: Analysis, kind: str) -> tuple[str, bytes, str]:
    """(file name, bytes, media type) for a PDF, HTML or CSV report of this analysis."""
    base = f"{a.company.ticker}_{a.latest.fq.slug}"
    if kind == "pdf":
        return f"{base}_report.pdf", build_pdf(a, brief=_report_brief(a)), "application/pdf"
    if kind == "html":
        return f"{base}_report.html", build_html(a, offline=True, brief=_report_brief(a)).encode("utf-8"), "text/html"
    return f"{base}_quarters.csv", build_csv(a), "text/csv"


def _download(job_id: str, kind: str) -> Response:
    name, data, media = _report(_done(job_id), kind)
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/analyses/{job_id}/report.html", dependencies=auth)
def report_html(job_id: str) -> Response:
    return _download(job_id, "html")


@app.get("/api/analyses/{job_id}/report.pdf", dependencies=auth)
def report_pdf(job_id: str) -> Response:
    return _download(job_id, "pdf")


@app.get("/api/analyses/{job_id}/data.csv", dependencies=auth)
def report_csv(job_id: str) -> Response:
    return _download(job_id, "csv")


@app.post("/api/analyses/{job_id}/export", dependencies=auth)
def export(job_id: str, kind: str = Query("pdf", pattern="^(pdf|html|csv)$")) -> dict:
    """Save a report into ~/Downloads (desktop app) and return its path."""
    from pathlib import Path

    name, data, _ = _report(_done(job_id), kind)
    folder = Path.home() / "Downloads"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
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
        api_ai._auto_brief(job)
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

        if not os.path.isfile(os.path.join(args.app, "index.html")):
            raise SystemExit(f"No built app in {args.app} (index.html is missing).")
        app.mount("/", AppFiles(directory=args.app, html=True), name="app")
        url = f"{url}/?token={TOKEN}"
    api_watch.checker.start()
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
    client = api_watch._watch_client()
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

    if not config.valid_user_agent(sec_user_agent()):
        raise SystemExit("Set SEC_USER_AGENT to a name and contact e-mail (the SEC requires it).")
    watchlist.WEB_SOURCE = _web_items
    watchlist.WEB_ALERTS = lambda: watchlist.web_alerts(_web_items(), web.since(), web.read_ids())
    static = os.environ.get("EP_WEB_STATIC", "")
    if static and os.path.isdir(static):
        app.mount("/", AppFiles(directory=static, html=True), name="app")
    port = int(os.environ.get("PORT", "8080"))
    print(f"EarningsPulse web {__version__} on port {port} (data: {config.DATA_DIR})", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning", proxy_headers=False)


# --------------------------------------------------------------------------- the other routes
if __name__ == "__main__":
    # `python -m earnings_sentiment.server` runs this file as __main__, a second copy of the module. Start the
    # importable copy instead, so the route modules below and the app they register on are one and the same.
    from earnings_sentiment.server import main as _main

    _main()
    raise SystemExit(0)

# They use this module as `core` (call-time lookups, so tests can replace what they need here).
from . import api_ai, api_compare, api_front, api_system, api_watch  # noqa: E402

for _routes in (api_system, api_watch, api_front, api_ai, api_compare):
    app.include_router(_routes.router)

