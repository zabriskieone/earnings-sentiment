"""Keeping the app healthy on other people's Macs: update check, backup/restore, diagnostics.

* Update check: asks GitHub for the latest release (at most every 6 hours) and offers the
  download for this Mac's processor. Nothing is installed automatically.
* Backup: one .zip with the portfolio, alerts, recent analyses and settings, so moving to a new
  Mac or recovering from a damaged data folder takes one click. Filings and models are left out
  (they are downloaded again when needed).
* Diagnostics: a plain-text summary to send to whoever helps you, with your SEC name and e-mail,
  any other e-mail address and your home folder path removed. Nothing is sent automatically.
"""

from __future__ import annotations

import io
import json
import platform
import re
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

import requests

from . import __version__, config

REPO = "zabriskieone/earnings-sentiment"
RELEASES_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
UPDATE_EVERY_SECONDS = 6 * 3600

BACKUP_FILES = ("settings.json", "watchlist.json", "alerts.json", "history.json")
BACKUP_MAX_BYTES = 20 * 1024 * 1024  # uncompressed; real backups are a few hundred KB

EMAIL_ANY = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


# --------------------------------------------------------------------------- versions
def parse_version(v: str) -> tuple[int, ...]:
    """'v0.10.2' -> (0, 10, 2). Anything after the numbers (e.g. '-beta') is ignored."""
    m = re.match(r"v?(\d+(?:\.\d+)*)", (v or "").strip())
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def arch() -> str:
    """Release asset suffix for this Mac: arm64 (Apple silicon) or x64 (Intel)."""
    return "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"


# --------------------------------------------------------------------------- update check
_update_cache: dict = {"at": 0.0, "data": None}


def _next_notes(latest: str, fetch_notes=None) -> dict | None:
    """The new version's own What's new file (from its GitHub tag), for the update banner's preview."""
    from . import whatsnew
    try:
        if fetch_notes:
            notes = fetch_notes(latest)
        else:
            r = requests.get(whatsnew.remote_url(latest), timeout=8, headers={"User-Agent": f"EarningsPulse/{__version__}"})
            if r.status_code != 200:
                return None
            notes = r.json()
        for h in notes.get("highlights", []):
            if h.get("image"):
                h["image_url"] = whatsnew.image_url(latest, h["image"], h.get("image_tag"))
        return notes
    except Exception:  # older releases have no notes file; the banner falls back to the release page
        return None


_mac_cache: dict = {"at": 0.0, "data": None}
MAC_ARCHES = {"arm64": "Apple silicon", "x64": "Intel"}


def mac_downloads(fetch=None, ttl: float = 600) -> dict:
    """The latest release's Mac disk images: {version, published, page, files: {arm64|x64: {url, size, name}}}.
    Cached for 10 minutes; on error the last good answer (or just the releases page) is returned."""
    now = time.time()
    if _mac_cache["data"] and now - _mac_cache["at"] < ttl:
        return _mac_cache["data"]
    page = f"https://github.com/{REPO}/releases/latest"
    try:
        if fetch is None:
            r = requests.get(RELEASES_URL, timeout=10, headers={"Accept": "application/vnd.github+json",
                                                               "User-Agent": f"EarningsPulse/{__version__}"})
            r.raise_for_status()
            rel = r.json()
        else:
            rel = fetch()
        files = {}
        for a in rel.get("assets", []):
            for arch in MAC_ARCHES:
                if a["name"].endswith(f"_{arch}.dmg"):
                    files[arch] = {"url": a["browser_download_url"], "size": a.get("size"), "name": a["name"]}
        data = {"version": str(rel.get("tag_name", "")).lstrip("v"), "published": rel.get("published_at"),
                "page": rel.get("html_url") or page, "files": files}
        _mac_cache.update(at=now, data=data)
        return data
    except Exception:  # noqa: BLE001 - fall back to the releases page
        return _mac_cache["data"] or {"version": None, "published": None, "page": page, "files": {}}


def check_update(force: bool = False, fetch=None, fetch_notes=None) -> dict:
    """{current, latest, newer, url, download_url, published, notes} or {current, error}."""
    now = time.time()
    if not force and _update_cache["data"] and now - _update_cache["at"] < UPDATE_EVERY_SECONDS:
        return _update_cache["data"]
    try:
        if fetch:
            rel = fetch()
        else:
            r = requests.get(RELEASES_URL, timeout=10, headers={"Accept": "application/vnd.github+json",
                                                               "User-Agent": f"EarningsPulse/{__version__}"})
            r.raise_for_status()
            rel = r.json()
    except Exception as exc:  # offline, rate-limited: try again later, never bother the user
        return {"current": __version__, "error": f"Could not check for updates ({type(exc).__name__})."}
    latest = (rel.get("tag_name") or "").lstrip("v")
    assets = {a.get("name", ""): a.get("browser_download_url") for a in rel.get("assets", [])}
    dmg = next((u for n, u in assets.items() if n.endswith(f"_{arch()}.dmg")), None)
    data = {
        "current": __version__, "latest": latest,
        "newer": bool(latest) and parse_version(latest) > parse_version(__version__),
        "url": rel.get("html_url"), "download_url": dmg or rel.get("html_url"),
        "published": (rel.get("published_at") or "")[:10], "notes": (rel.get("body") or "")[:4000],
        "checked_at": now,
    }
    if data["newer"]:
        data["whatsnew"] = _next_notes(latest, fetch_notes)
    _update_cache.update(at=now, data=data)
    return data


# --------------------------------------------------------------------------- backup / restore
def make_backup(data_dir: Path | None = None) -> bytes:
    d = data_dir or config.DATA_DIR
    buf = io.BytesIO()
    included = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in BACKUP_FILES:
            p = d / name
            if p.is_file():
                z.write(p, name)
                included.append(name)
        z.writestr("manifest.json", json.dumps({
            "app": "EarningsPulse", "version": __version__, "created": datetime.now().isoformat(timespec="seconds"),
            "files": included}, indent=1))
    return buf.getvalue()


def save_backup(folder: Path | None = None) -> Path:
    folder = folder or Path.home() / "Downloads"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"EarningsPulse backup {datetime.now():%Y-%m-%d}.zip"
    n = 1
    while path.exists():
        path = path.with_name(f"EarningsPulse backup {datetime.now():%Y-%m-%d} ({n}).zip")
        n += 1
    path.write_bytes(make_backup())
    return path


class BackupError(ValueError):
    pass


def read_backup(data: bytes) -> dict[str, object]:
    """Validate a backup and return {file name: parsed JSON}. Raises BackupError with a plain message."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise BackupError("That file is not an EarningsPulse backup (it isn't a .zip file).")
    with z:
        names = set(z.namelist())
        if "manifest.json" not in names:
            raise BackupError("That .zip file is not an EarningsPulse backup.")
        if sum(i.file_size for i in z.infolist()) > BACKUP_MAX_BYTES:
            raise BackupError("That backup is unexpectedly large, so it was not restored.")
        try:
            manifest = json.loads(z.read("manifest.json"))
        except ValueError:
            raise BackupError("The backup is damaged (its manifest can't be read).")
        if manifest.get("app") != "EarningsPulse":
            raise BackupError("That .zip file is not an EarningsPulse backup.")
        out: dict[str, object] = {"manifest.json": manifest}
        for name in BACKUP_FILES:  # only known files are ever read or written
            if name in names:
                try:
                    out[name] = json.loads(z.read(name))
                except ValueError:
                    raise BackupError(f"The backup is damaged ({name} can't be read).")
        expect = {"settings.json": dict, "watchlist.json": list, "alerts.json": list, "history.json": list}
        for name, kind in expect.items():
            if name in out and not isinstance(out[name], kind):
                raise BackupError(f"The backup is damaged ({name} has the wrong shape).")
        return out


def restore_backup(data: bytes, data_dir: Path | None = None) -> dict:
    """Replace portfolio, alerts and recent analyses with the backup's; merge settings.

    The current files are first saved as a backup in <data>/backups, so a restore can be undone.
    """
    d = data_dir or config.DATA_DIR
    content = read_backup(data)
    safety = d / "backups"
    safety.mkdir(parents=True, exist_ok=True)
    before = safety / f"before-restore {datetime.now():%Y-%m-%d %H%M%S}.zip"
    before.write_bytes(make_backup(d))
    restored = []
    for name in BACKUP_FILES:
        if name not in content:
            continue
        value = content[name]
        if name == "settings.json":
            current = _read_json(d / name, {})
            value = current | {k: v for k, v in value.items() if v not in (None, "")}  # never blank out a setting
        _write_json(d / name, value)
        restored.append(name)
    m = content["manifest.json"]
    return {"restored": restored, "backup_version": m.get("version"), "backup_created": m.get("created"),
            "undo_file": str(before)}


def _read_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(p: Path, value) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=1, default=str), encoding="utf-8")
    tmp.replace(p)


# --------------------------------------------------------------------------- diagnostics
def redact(text: str, secrets: list[str]) -> str:
    for s in sorted({s for s in secrets if s and len(s) > 2}, key=len, reverse=True):
        text = re.sub(re.escape(s), "[redacted]", text, flags=re.IGNORECASE)
    text = EMAIL_ANY.sub("[e-mail]", text)
    home = str(Path.home())
    if home and home != "/":
        text = text.replace(home, "~")
    return re.sub(r"/Users/[^/\s]+", "/Users/[user]", text)


def tail(path: Path, lines: int = 80, max_bytes: int = 200_000) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            return "\n".join(f.read().decode("utf-8", "replace").splitlines()[-lines:])
    except OSError:
        return "(no log file)"


def diagnostics(extra: dict, identity: list[str]) -> str:
    """Plain-text report. `extra` holds counts and states gathered by the server."""
    mac = platform.mac_ver()[0]
    lines = [
        "EarningsPulse diagnostics",
        f"Created: {datetime.now().isoformat(timespec='seconds')}",
        f"App/engine version: {__version__}",
        f"System: {'macOS ' + mac if mac else platform.platform()} ({platform.machine()})",
        f"Python: {sys.version.split()[0]}{' (frozen app)' if getattr(sys, 'frozen', False) else ''}",
    ]
    try:
        import onnxruntime
        lines.append(f"onnxruntime: {onnxruntime.__version__}")
    except Exception as exc:
        lines.append(f"onnxruntime: not loadable ({exc})")
    body = [f"{k}: {v}" for k, v in extra.items()]
    body += ["", "Recent engine log:", tail(config.DATA_DIR / "logs" / "engine.log")]
    # only the parts that can hold personal details are redacted; the fixed header stays readable
    return "\n".join(lines) + "\n\n" + redact("\n".join(body), identity)
