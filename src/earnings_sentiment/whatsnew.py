"""What's new: friendly release notes, one JSON file per version in whatsnew/.

The same file feeds three places: the in-app "What's new" sheet (shown once after an
update), the update banner's preview of the next version, and the GitHub release page
(tools/release_notes.py renders it to Markdown during the release build).
"""

from __future__ import annotations

import json
from pathlib import Path

from . import __version__
from .support import parse_version

NOTES_DIR = Path(__file__).resolve().parent / "whatsnew"
REPO = "zabriskieone/earnings-sentiment"
RAW = "https://raw.githubusercontent.com/" + REPO + "/v{version}/{path}"


def load_all() -> list[dict]:
    """Every version's notes, newest first."""
    out = []
    for p in NOTES_DIR.glob("*.json"):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda n: parse_version(n["version"]), reverse=True)


def for_version(version: str) -> dict | None:
    return next((n for n in load_all() if n["version"] == version), None)


def since(seen: str | None, current: str = __version__) -> list[dict]:
    """Notes to show after an update: versions newer than `seen`, up to the running one.

    With no record of what was seen (people updating from 0.8.0 or earlier, which didn't record it), show
    this feature series and the one before (e.g. 0.8.x and 0.9.x): most of them just jumped from there.
    """
    cur = parse_version(current)
    notes = [n for n in load_all() if parse_version(n["version"]) <= cur]
    if seen:
        s = parse_version(seen)
        return [n for n in notes if parse_version(n["version"]) > s]
    prev = (cur[0], cur[1] - 1) if len(cur) > 1 and cur[1] > 0 else cur[:2]
    return [n for n in notes if parse_version(n["version"])[:2] in (cur[:2], prev)]


def image_url(version: str, image: str, tag: str | None = None) -> str:
    """Where a highlight's screenshot lives on GitHub: docs/images at that release's tag
    (or `tag`, for screenshots added to the repository in a later release)."""
    return RAW.format(version=tag or version, path=f"docs/images/{image}")


def remote_url(version: str) -> str:
    return RAW.format(version=version, path=f"src/earnings_sentiment/whatsnew/{version}.json")
