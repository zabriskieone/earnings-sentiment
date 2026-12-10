"""API keys the user pastes in (Alpha Vantage, Anthropic), kept in secrets.json in the data folder.

Never in settings.json, never in backups or diagnostics, readable by this user only.
"""

from __future__ import annotations

import json
import os
import time

from . import config


def _path():
    return config.DATA_DIR / "secrets.json"


def _read() -> tuple[dict, bool]:
    """(keys, damaged). A file that can't be read as keys is reported, never treated as empty."""
    p = _path()
    if not p.exists():
        return {}, False
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return (data, False) if isinstance(data, dict) else ({}, True)
    except (OSError, ValueError):
        return {}, True


def load() -> dict:
    return _read()[0]


def save(name: str, value: str | None) -> None:
    s, damaged = _read()
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    if damaged:  # keep the damaged file so no key is lost for good, then start a fresh one
        os.replace(p, p.with_name(f"secrets.damaged-{int(time.time())}.bak"))
    if value:
        s[name] = value
    else:
        s.pop(name, None)
    tmp = p.with_suffix(".tmp")
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    # created readable by this user only from the first byte (no moment with default permissions)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=1)
    os.replace(tmp, p)


def masked(key: str) -> str:
    return f"••••{key[-4:]}" if key else ""
