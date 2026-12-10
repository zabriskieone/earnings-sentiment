"""AI summaries: settings, engines, and the briefs for a company, its changes and Today.

Routes of the EarningsPulse engine; shared parts live in server.py (imported as `core`)."""

from __future__ import annotations

import threading

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from . import (
    ai_engines,
    ai_summary,
    api_front,
    changes,
    models,
    secretstore,
    today,
    watchlist,
    web,
)
from . import server as core
from .edgar import EdgarError

router = APIRouter()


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
        return core.clean(fn())
    except ai_engines.AIError as exc:
        raise HTTPException(400, str(exc))


@router.get("/api/ai", dependencies=core.auth)
def ai_status() -> dict:
    return ai_settings() | {"apple": ai_engines.apple_status(), "local": ai_engines.local_status()}


@router.post("/api/ai/local/download", dependencies=core.auth)
def ai_local_download() -> dict:
    ok, why = ai_engines.local_supported()
    if not ok:
        raise HTTPException(400, why)
    ai_engines.local_download()
    return ai_engines.local_status()


@router.delete("/api/ai/local/download", dependencies=core.auth)
def ai_local_cancel() -> dict:
    ai_engines.local_cancel()
    return ai_engines.local_status()


@router.delete("/api/ai/local", dependencies=core.auth)
def ai_local_delete() -> dict:
    ai_engines.local_delete()
    return ai_engines.local_status()


class AIIn(BaseModel):
    kind: str = "brief"          # brief | changes
    force: bool = False
    quarter: str = ""
    vs: str = "yoy"
    section: str = "mdna"


def cached_brief(a) -> dict | None:
    """The In brief summary already written for this analysis with the current AI settings, if any."""
    st = ai_settings()
    if st["engine"] == "off":
        return None
    model = st["claude"]["model"] if st["engine"] == "claude" else st["engine"]
    hit = ai_summary.cached("brief", ai_summary.brief_facts(core._facts_result(a), st["engine"]), st["engine"], model)
    return hit if hit and hit.get("points") else None


def _ai_inputs(job_id: str, body: AIIn, engine: str) -> tuple[str, str | None, dict | None]:
    a = core._done(job_id)
    if body.kind == "changes":
        try:
            ch = changes.compare(a, body.quarter or a.latest.fq.label, body.vs if body.vs in ("prev", "yoy") else "yoy",
                                 body.section if body.section in ("mdna", "risk") else "mdna", core.sec_user_agent())
        except (KeyError, EdgarError) as exc:
            raise HTTPException(400, f"Couldn't compare the text ({exc}).")
        if not ch.get("available"):
            raise HTTPException(400, ch.get("note") or "There's no earlier filing to compare with.")
        facts, sentences = ai_summary.changes_facts(core.clean(ch), engine)
        return facts, None, sentences
    r = core._facts_result(a)
    fallback = today.sentence(next((h for h in core.load_history() if h["ticker"] == a.company.ticker), {}) or {}) or r["verdict"]["label"]
    return ai_summary.brief_facts(r, engine), fallback, None


@router.get("/api/analyses/{job_id}/ai", dependencies=core.auth)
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
    return core.clean({"summary": ai_summary.cached(kind, facts, st["engine"], model), "engine": st["engine"]})


@router.post("/api/analyses/{job_id}/ai", dependencies=core.auth)
def analysis_ai(job_id: str, body: AIIn) -> dict:
    engine, model = _ai_choice()
    facts, fallback, sentences = _ai_inputs(job_id, body, engine)
    return _ai_run(lambda: {"summary": ai_summary.write(body.kind if body.kind in ("brief", "changes") else "brief", facts,
                                                        engine, model, fallback, sentences, force=body.force)})


@router.get("/api/today/ai", dependencies=core.auth)
def today_ai_cached() -> dict:
    st = ai_settings()
    if st["engine"] == "off":
        return {"summary": None, "engine": "off"}
    facts = ai_summary.week_facts(api_front.get_today(), st["engine"])
    model = st["claude"]["model"] if st["engine"] == "claude" else st["engine"]
    return core.clean({"summary": ai_summary.cached("week", facts, st["engine"], model), "engine": st["engine"]})


class ForceIn(BaseModel):
    force: bool = False


@router.post("/api/today/ai", dependencies=core.auth)
def today_ai(body: ForceIn) -> dict:
    engine, model = _ai_choice()
    t = api_front.get_today()
    facts = ai_summary.week_facts(t, engine)
    fallback = " ".join(x for x in (t.get("headline"), t.get("lede")) if x) or None
    return _ai_run(lambda: {"summary": ai_summary.write("week", facts, engine, model, fallback, force=body.force)})


def _auto_brief(job: "core.Job") -> None:
    """With 'write automatically' on, a followed company's new analysis gets its brief in the background."""
    st = ai_settings()
    a = job.analysis
    if st["engine"] == "off" or not st["auto"] or not a or not any(i["ticker"] == a.company.ticker for i in watchlist.load()):
        return
    if st["engine"] == "local" and not ai_engines.local_path().exists():
        return

    def run():
        try:
            r = core._facts_result(a)
            fallback = r["verdict"]["label"]
            ai_summary.write("brief", ai_summary.brief_facts(r, st["engine"]), st["engine"], st["claude"]["model"], fallback)
        except Exception:  # noqa: BLE001 - a summary is a bonus; the analysis already succeeded
            pass
    threading.Thread(target=run, daemon=True, name="ai-auto").start()
