"""Render a version's What's new file as the GitHub release page (Markdown).

    python tools/release_notes.py 0.8.1 --signed > notes.md

Reads src/earnings_sentiment/whatsnew/<version>.json, the same file the app shows after an
update, so the release page and the app never disagree. Without a notes file it prints only
the install instructions. Standard library only (runs on the release runner as-is).
"""

from __future__ import annotations

import argparse
import sys
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
NOTES = ROOT / "src" / "earnings_sentiment" / "whatsnew"
REPO = "zabriskieone/earnings-sentiment"


def install(version: str, signed: bool, repo: str) -> str:
    out = [f"## Install EarningsPulse {version} for Mac", "",
           "**One command** (Terminal):", "", "```bash",
           f"curl -fsSL https://raw.githubusercontent.com/{repo}/main/install-app.sh | bash", "```", "",
           "Or download the `.dmg` for your Mac below: **arm64** = Apple silicon (M1 and later), **x64** = Intel."]
    if signed:
        out += ["Signed with a Developer ID and notarised by Apple: open the .dmg, drag EarningsPulse to "
                "Applications, and double-click it."]
    else:
        out += ["This build is not yet signed by Apple: after dragging it to Applications, open it once, then go to "
                "**System Settings → Privacy & Security → Open Anyway**. The one-command install avoids this step."]
    out += ["", "Already have EarningsPulse 0.5 or later? It shows a banner when this version is out, "
            "and a short What's new page the first time you open it.", "",
            "Sentiment models download from inside the app (Models screen)."]
    return "\n".join(out)


def render(version: str, signed: bool = True, repo: str = REPO) -> str:
    path = NOTES / f"{version}.json"
    if not path.exists():
        return install(version, signed, repo) + "\n"
    n = json.loads(path.read_text(encoding="utf-8"))
    raw = f"https://raw.githubusercontent.com/{repo}/v{{tag}}/docs/images/"
    out = [f"# {n['title']}", "", n["summary"], ""]
    for h in n.get("highlights", []):
        out += [f"### {h['title']}", "", h["text"], ""]
        if h.get("image"):
            src = raw.format(tag=h.get("image_tag") or version) + h["image"]
            out += [f'<img src="{src}" alt="{h["title"]}" width="720">', ""]
    if n.get("improvements"):
        out += ["### Also improved", ""] + [f"- {x}" for x in n["improvements"]] + [""]
    if n.get("fixes"):
        out += ["### Fixed", ""] + [f"- {x}" for x in n["fixes"]] + [""]
    out += ["---", "", install(version, signed, repo), ""]
    return "\n".join(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("version")
    ap.add_argument("--signed", action="store_true")
    ap.add_argument("--repo", default=REPO)
    a = ap.parse_args()
    # always UTF-8 (the notes use ⌘ and arrows; a Windows console may default to cp1252)
    sys.stdout.buffer.write(render(a.version.lstrip("v"), a.signed, a.repo).encode("utf-8"))
