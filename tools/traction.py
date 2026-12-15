"""How much EarningsPulse is being used, from counts that already exist.

    python3 tools/traction.py            # GitHub downloads, plus the web version if gcloud is signed in
    python3 tools/traction.py --days 30  # look further back (Cloud Run keeps request logs 30 days)

Nothing new is collected from visitors. It reads two things:

1. GitHub's public download counts for each Mac release (.dmg and .app.zip).
2. Google Cloud Run's standard request log for the web version: the method and path of each
   request, nothing about who made it. Run it in Google Cloud Shell, where gcloud is already
   signed in to the project, or anywhere `gcloud auth login` has been done.

Only totals are printed. No IP addresses, cookies or tickers are read or kept.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
import shutil
import subprocess
import urllib.request

REPO = "zabriskieone/earnings-sentiment"
PROJECT = "earningspulse-web"
SERVICE = "earningspulse"

# what each request path means, in the order they are checked
WEB_EVENTS: list[tuple[str, str, re.Pattern[str]]] = [
    ("App opened", "GET", re.compile(r"^/(index\.html)?$")),
    ("Company analysed or reopened", "POST", re.compile(r"^/api/analyses$")),
    ("Report exported (PDF, HTML or CSV)", "GET", re.compile(r"^/api/analyses/[^/]+/(report\.(pdf|html)|data\.csv)$")),
    ("Mac app download clicked", "GET", re.compile(r"^/download/mac")),
]


def mac_downloads(releases: list[dict]) -> list[tuple[str, str, int]]:
    """(version, date, downloads) per release, counting only the Mac app files."""
    rows = []
    for r in releases:
        if r.get("draft") or not r.get("tag_name", "").startswith("v"):
            continue
        n = sum(a.get("download_count", 0) for a in r.get("assets", [])
                if a["name"].endswith((".dmg", ".app.zip")) and a["name"] != "EarningsPulse_app.zip")
        rows.append((r["tag_name"][1:], (r.get("published_at") or "")[:10], n))
    return rows


def count_web(entries: list[dict]) -> tuple[collections.Counter, set[str]]:
    """Totals per event and the set of days with any app opens, from Cloud Run request log entries."""
    totals: collections.Counter = collections.Counter()
    days: set[str] = set()
    for e in entries:
        req = e.get("httpRequest") or {}
        method = req.get("requestMethod", "")
        path = re.sub(r"^https?://[^/]+", "", req.get("requestUrl", "")).split("?")[0] or "/"
        status = int(req.get("status") or 0)
        if status >= 400:
            continue
        for label, m, rx in WEB_EVENTS:
            if method == m and rx.match(path):
                totals[label] += 1
                if label == "App opened":
                    days.add((e.get("timestamp") or "")[:10])
                break
    return totals, days


def fetch_releases() -> list[dict]:
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases?per_page=100",
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": "earningspulse-traction"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch_web_log(days: int) -> list[dict] | None:
    if not shutil.which("gcloud"):
        return None
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    flt = (f'resource.type="cloud_run_revision" AND resource.labels.service_name="{SERVICE}" '
           f'AND logName:"run.googleapis.com%2Frequests" AND timestamp>="{since}"')
    out = subprocess.run(["gcloud", "logging", "read", flt, f"--project={PROJECT}", "--format=json", "--limit=200000",
                          "--order=asc"], capture_output=True, text=True)
    if out.returncode != 0:
        print(f"  (could not read the web log: {out.stderr.strip().splitlines()[-1] if out.stderr.strip() else 'gcloud failed'})")
        return None
    return json.loads(out.stdout or "[]")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=int, default=7, help="days of web usage to count (max 30)")
    a = ap.parse_args()
    days = max(1, min(a.days, 30))

    print("EarningsPulse usage\n")
    rows = mac_downloads(fetch_releases())
    print("Mac app downloads (GitHub)")
    for v, d, n in rows[:6]:
        print(f"  {v:<8} {d}  {n:>6}")
    print(f"  {'All releases':<19} {sum(n for *_, n in rows):>6}\n")

    print(f"Web version, last {days} days (Cloud Run request log)")
    entries = fetch_web_log(days)
    if entries is None:
        print("  Run this in Google Cloud Shell (or after `gcloud auth login`) to include the web version.")
        return
    totals, active = count_web(entries)
    for label, *_ in WEB_EVENTS:
        print(f"  {label:<36} {totals[label]:>6}")
    print(f"  {'Days with at least one visit':<36} {len(active):>6}")


if __name__ == "__main__":
    main()
