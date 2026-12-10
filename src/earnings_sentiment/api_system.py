"""Updates, backup and diagnostics, storage, tone models, and the Guide.

Routes of the EarningsPulse engine; shared parts live in server.py (imported as `core`)."""

from __future__ import annotations

import shutil
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from . import (
    __version__,
    api_watch,
    config,
    earnings_calendar,
    explain,
    models,
    support,
    watchlist,
    whatsnew,
)
from . import server as core

router = APIRouter()


# --------------------------------------------------------------------------- updates, backup, diagnostics
def _with_images(notes: list[dict]) -> list[dict]:
    for n in notes:
        for h in n.get("highlights", []):
            if h.get("image"):
                h["image_url"] = whatsnew.image_url(n["version"], h["image"], h.get("image_tag"))
    return notes


@router.get("/api/download/mac")
def mac_download_info() -> dict:
    """The newest Mac app's disk images (the web version's download button)."""
    return support.mac_downloads()


@router.get("/download/mac/{arch}")
def mac_download(arch: str) -> Response:
    """Send the visitor straight to the newest disk image for their Mac (Apple silicon or Intel)."""
    from fastapi.responses import RedirectResponse

    info = support.mac_downloads()
    f = info["files"].get(arch if arch in support.MAC_ARCHES else "arm64")
    return RedirectResponse(f["url"] if f else info["page"], status_code=302)


@router.get("/api/whatsnew", dependencies=core.auth)
def get_whatsnew() -> dict:
    """{current, seen, show: notes to show after an update, all: every version's notes}."""
    seen = models.load_settings().get("whatsnew_seen")
    return {"current": __version__, "seen": seen, "show": _with_images(whatsnew.since(seen)),
            "all": _with_images(whatsnew.load_all())}


@router.get("/api/update", dependencies=core.auth)
def update_check(force: bool = False) -> dict:
    return support.check_update(force=force)


@router.post("/api/backup", dependencies=core.auth)
def backup_save() -> dict:
    """Save a backup .zip into ~/Downloads and return its path."""
    path = support.save_backup()
    models.save_settings(last_backup=time.time())
    return {"path": str(path)}


@router.get("/api/backup.zip", dependencies=core.auth)
def backup_download() -> Response:
    models.save_settings(last_backup=time.time())
    return Response(support.make_backup(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="EarningsPulse backup.zip"'})


class RestoreIn(BaseModel):
    path: str


@router.post("/api/backup/restore", dependencies=core.auth)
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
    api_watch.checker.wake.set()  # look for new filings for the restored portfolio
    return result


@router.get("/api/diagnostics", dependencies=core.auth)
def diagnostics() -> dict:
    s = models.load_settings()
    name, email = core.split_identity(core.sec_user_agent())
    upd = support._update_cache.get("data") or {}
    extra = {
        "SEC identity set": config.valid_user_agent(core.sec_user_agent()),
        "Active tone model": models.display_name(models.active_model()),
        "Installed models": ", ".join(models.installed_models()) or "none",
        "Data folder": str(config.DATA_DIR),
        "Storage": ", ".join(f"{k} {v / 1e6:.1f} MB" for k, v in storage()["sizes"].items()),
        "Portfolio companies": len(watchlist.load()),
        "Alerts": len(watchlist.alerts()),
        "Recent analyses": len(core.load_history()),
        "Analyses this session": f"{sum(1 for j in core._jobs.values() if j.status == 'done')} done, "
                                 f"{sum(1 for j in core._jobs.values() if j.status == 'error')} failed",
        "Last analysis error": next((j.error for j in reversed(list(core._jobs.values())) if j.status == "error"), "none"),
        "Filing check": f"last {time.strftime('%Y-%m-%d %H:%M', time.localtime(api_watch.checker.last_run))}" if api_watch.checker.last_run else "not run yet",
        "Filing check error": api_watch.checker.last_error or "none",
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


@router.get("/api/storage", dependencies=core.auth)
def storage() -> dict:
    d = config.DATA_DIR
    return {"data_dir": str(d), "sizes": {
        "filings": _size(d / "cache"), "models": _size(d / "models"),
        "summaries": _size(d / "summaries"), "logs": _size(d / "logs"),
    }}


@router.post("/api/storage/clear-cache", dependencies=core.auth)
def clear_cache() -> dict:
    """Delete downloaded filings (they are fetched again when needed). Models are kept."""
    shutil.rmtree(config.DATA_DIR / "cache", ignore_errors=True)
    core._companies = []
    return storage()


class MoveIn(BaseModel):
    target: str
    remove_old: bool = True


@router.post("/api/storage/move", dependencies=core.auth)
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
@router.get("/api/models", dependencies=core.auth)
def list_models() -> dict:
    active = models.active_model()
    out = []
    for m in models.catalog():
        out.append(m | {"installed": models.is_installed(m["id"]), "active": m["id"] == active,
                        "disk_bytes": models.disk_usage(m["id"]), "download": models.download_status(m["id"])})
    return {"models": out, "active": active, "active_name": models.display_name(active)}


@router.post("/api/models/{model_id}/download", dependencies=core.auth)
def download_model(model_id: str) -> dict:
    models.model_info(model_id)  # 404-like error for unknown ids
    return models.start_download(model_id)


@router.delete("/api/models/{model_id}/download", dependencies=core.auth)
def cancel_model_download(model_id: str) -> dict:
    models.cancel_download(model_id)
    return {"ok": True}


@router.post("/api/models/{model_id}/activate", dependencies=core.auth)
def activate_model(model_id: str) -> dict:
    try:
        models.set_active(None if model_id == "dictionary" else model_id)
    except models.ModelError as exc:
        raise HTTPException(400, str(exc))
    return list_models()


@router.delete("/api/models/{model_id}", dependencies=core.auth)
def delete_model(model_id: str) -> dict:
    models.remove(model_id)
    return list_models()


class CustomModelIn(BaseModel):
    source: str
    value: str
    name: str | None = None


@router.post("/api/models/custom", dependencies=core.auth)
def add_custom_model(body: CustomModelIn) -> dict:
    """Add a model from Hugging Face ("hf"), a folder ("folder") or a .zip link ("url"); runs in the background."""
    from . import custom_models

    return custom_models.start(body.source, body.value, body.name)


@router.get("/api/models/custom/{job_id}", dependencies=core.auth)
def custom_model_status(job_id: str) -> dict:
    from . import custom_models

    return custom_models.status(job_id)


@router.delete("/api/models/custom/{job_id}", dependencies=core.auth)
def cancel_custom_model(job_id: str) -> dict:
    from . import custom_models

    custom_models.cancel(job_id)
    return {"ok": True}


@core.app.exception_handler(models.ModelError)
def model_error(_, exc: models.ModelError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


# --------------------------------------------------------------------------- guide
@router.get("/api/guide", dependencies=core.auth)
def guide() -> dict:
    return {"charts": explain.CHART_GUIDES, "glossary": explain.GLOSSARY, "kpi_help": explain.KPI_HELP}
