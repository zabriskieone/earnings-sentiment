"""API keys the user pastes in (Alpha Vantage, Anthropic), kept in secrets.json in the data folder.

Never in settings.json, never in backups or diagnostics, readable by this user only.
"""

from __future__ import annotations

import json

from . import config


def _path():
    return config.DATA_DIR / "secrets.json"


def load() -> dict:
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(name: str, value: str | None) -> None:
    s = load()
    if value:
        s[name] = value
    else:
        s.pop(name, None)
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=1), encoding="utf-8")
    try:
        tmp.chmod(0o600)  # readable by this user only
    except OSError:
        pass
    tmp.replace(p)


def masked(key: str) -> str:
    return f"••••{key[-4:]}" if key else ""
