"""Discover: rankings across every company that files with the SEC, plus what was just filed.

Rankings use SEC's XBRL "frames" API, which returns one reported value per company for a calendar
period in a single request (https://www.sec.gov/search-filings/edgar-application-programming-interfaces).
A whole ranking therefore costs a handful of requests, not thousands.

"Large companies" means the 500 with the most revenue in the latest quarter. (S&P 500 membership is
S&P's own data and has no free official list, so we use a size rule anyone can check.)
"""

from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta

from .edgar import EdgarClient, EdgarError
from .news import describe

FRAMES_URL = "https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/{period}.json"
CURRENT_URL = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type={form}&start={start}&count=100&output=atom"
CURRENT_PAGES = {"8-K": 4, "10-Q": 2, "10-K": 1}  # 8-Ks are the busiest feed
DAILY_INDEX_URL = "https://www.sec.gov/Archives/edgar/daily-index/{y}/QTR{q}/form.{ymd}.idx"

REVENUE_TAGS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
                "RevenuesNetOfInterestExpense")
MIN_REVENUE = 50e6        # ignore companies with under $50M quarterly revenue a year ago (tiny bases distort growth)
LARGE_N = 500
FRAME_TTL_HOURS = 24
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def latest_quarter(today: date | None = None, lag_days: int = 50) -> tuple[int, int]:
    """Most recent calendar quarter whose reports should mostly be in (10-Qs are due 40-45 days after)."""
    d = (today or date.today()) - timedelta(days=lag_days)
    q = (d.month - 1) // 3  # quarter in progress at d, 0-based; the one before it has ended
    year, q = (d.year, q) if q else (d.year - 1, 4)
    return year, q


def period(year: int, q: int) -> str:
    return f"CY{year}Q{q}"


def quarter_label(year: int, q: int) -> str:
    return f"{MONTHS[(q - 1) * 3]}–{MONTHS[(q - 1) * 3 + 2]} {year}"


def frame(client: EdgarClient, tag: str, per: str) -> dict[int, float]:
    try:
        data = client.get_json(FRAMES_URL.format(tag=tag, period=per), ttl_hours=FRAME_TTL_HOURS)
    except EdgarError:
        return {}
    return {int(r["cik"]): float(r["val"]) for r in data.get("data", []) if r.get("val") is not None}


def revenue(client: EdgarClient, per: str) -> dict[int, float]:
    """Each company's revenue for the period: the largest of the common revenue tags it reported."""
    out: dict[int, float] = {}
    for tag in REVENUE_TAGS:
        for cik, v in frame(client, tag, per).items():
            if v > out.get(cik, float("-inf")):
                out[cik] = v
    return out


def _names(client: EdgarClient) -> dict[int, tuple[str, str]]:
    names: dict[int, tuple[str, str]] = {}
    for c in client.company_list():  # SEC lists each company's main ticker first
        names.setdefault(int(c.cik), (c.ticker, c.name))
    return names


def large_companies(client: EdgarClient, today: date | None = None) -> set[int]:
    y, q = latest_quarter(today)
    rev = revenue(client, period(y, q))
    return {cik for cik, _ in sorted(rev.items(), key=lambda kv: -kv[1])[:LARGE_N]}


METRICS = {
    "growth": "Revenue growth vs the same quarter a year earlier",
    "margin": "Change in gross margin vs a year earlier, in percentage points",
    "profit": "Net income growth vs a year earlier (profitable in both quarters)",
}


def leaders(client: EdgarClient, metric: str = "growth", universe: str = "large", limit: int = 25,
            today: date | None = None) -> dict:
    if metric not in METRICS:
        raise ValueError(f"Unknown ranking: {metric}")
    y, q = latest_quarter(today)
    now, ago = period(y, q), period(y - 1, q)
    rev_now, rev_ago = revenue(client, now), revenue(client, ago)
    pool = set(rev_now) & set(rev_ago)
    if universe == "large":
        big = {cik for cik, _ in sorted(rev_now.items(), key=lambda kv: -kv[1])[:LARGE_N]}
        pool &= big
    pool = {c for c in pool if rev_ago[c] >= MIN_REVENUE and rev_now[c] > 0}

    rows: list[tuple[int, float, dict]] = []
    if metric == "growth":
        for c in pool:
            g = rev_now[c] / rev_ago[c] - 1
            rows.append((c, g, {"value": g, "revenue": rev_now[c]}))
    elif metric == "margin":
        gp_now, gp_ago = frame(client, "GrossProfit", now), frame(client, "GrossProfit", ago)
        for c in pool & set(gp_now) & set(gp_ago):
            m_now, m_ago = gp_now[c] / rev_now[c], gp_ago[c] / rev_ago[c]
            if -1 <= m_now <= 1 and -1 <= m_ago <= 1:
                rows.append((c, m_now - m_ago, {"value": m_now - m_ago, "margin": m_now, "revenue": rev_now[c]}))
    else:
        ni_now, ni_ago = frame(client, "NetIncomeLoss", now), frame(client, "NetIncomeLoss", ago)
        for c in pool & set(ni_now) & set(ni_ago):
            # a year-ago profit under 2% of revenue makes "growth" meaningless (71x from a near-zero base)
            if ni_now[c] > 0 and ni_ago[c] >= max(10e6, 0.02 * rev_ago[c]):
                g = ni_now[c] / ni_ago[c] - 1
                rows.append((c, g, {"value": g, "net_income": ni_now[c], "revenue": rev_now[c]}))

    names = _names(client)
    rows = [r for r in rows if r[0] in names]
    rows.sort(key=lambda r: -r[1])
    items = [{"rank": i + 1, "cik": str(c).zfill(10), "ticker": names[c][0], "name": names[c][1]} | extra
             for i, (c, _, extra) in enumerate(rows[:limit])]
    return {"metric": metric, "label": METRICS[metric], "universe": universe, "period": quarter_label(y, q),
            "compared_with": quarter_label(y - 1, q), "companies_ranked": len(rows), "items": items}


# --------------------------------------------------------------------------- just filed
_ENTRY = re.compile(r"<entry>(.*?)</entry>", re.S)


def _parse_current(xml: str) -> list[dict]:
    out = []
    for e in _ENTRY.findall(xml):
        title = re.search(r"<title>(.*?)</title>", e, re.S)
        link = re.search(r'href="([^"]+)"', e)
        upd = re.search(r"<updated>(.*?)</updated>", e)
        summ = html.unescape(re.search(r"<summary[^>]*>(.*?)</summary>", e, re.S).group(1)) if "<summary" in e else ""
        m = re.match(r"\s*(\S+) - (.*?) \((\d{10})\)", html.unescape(title.group(1)) if title else "")
        if not m:
            continue
        items = " ".join(re.findall(r"Item (\d\.\d\d)", summ))
        out.append({"form": m.group(1), "company": m.group(2).strip(), "cik": int(m.group(3)),
                    "url": link.group(1) if link else None, "time": upd.group(1) if upd else None, "items": items})
    return out


def just_filed(client: EdgarClient, universe: str = "large", limit: int = 20) -> list[dict]:
    """Results announcements and quarterly/annual reports filed in the last day or so, newest first."""
    big = large_companies(client) if universe == "large" else None
    names = _names(client)
    rows: list[dict] = []
    for form in ("8-K", "10-Q", "10-K"):
        entries = []
        for page in range(CURRENT_PAGES[form]):
            try:
                entries += _parse_current(client.get(CURRENT_URL.format(form=form, start=page * 100), ttl_hours=0.1))
            except EdgarError:
                break
        for r in entries:
            if r["form"] != form:  # skip amendments (10-Q/A, ...)
                continue
            if form == "8-K" and "2.02" not in r["items"]:
                continue
            if big is not None and r["cik"] not in big:
                continue
            if r["cik"] not in names and big is not None:
                continue
            t, n = names.get(r["cik"], (None, r["company"]))
            kind = {"8-K": "Results announced", "10-Q": "Quarterly report", "10-K": "Annual report"}[form]
            rows.append({"ticker": t, "name": n, "form": form, "kind": kind, "time": r["time"], "url": r["url"],
                         "cik": str(r["cik"]).zfill(10)} | ({"items": describe(r["items"])["items"]} if form == "8-K" else {}))
    rows.sort(key=lambda r: r["time"] or "", reverse=True)
    return rows[:limit]


# --------------------------------------------------------------------------- expected this week
def _daily_index(client: EdgarClient, d: date) -> list[tuple[str, int]]:
    url = DAILY_INDEX_URL.format(y=d.year, q=(d.month - 1) // 3 + 1, ymd=d.strftime("%Y%m%d"))
    try:
        text = client.get(url, ttl_hours=None)  # past days never change
    except EdgarError:
        return []
    out = []
    for line in text.splitlines():
        m = re.match(r"^(10-Q|10-K)\s+.*?\s(\d{1,10})\s+\d{8}\s+edgar/", line)
        if m:
            out.append((m.group(1), int(m.group(2))))
    return out


def expected_week(client: EdgarClient, today: date | None = None, universe: str = "large",
                  confirmed: dict[str, dict] | None = None) -> list[dict]:
    """Who reports this week (Monday to Friday).

    With a confirmed earnings calendar (earnings_calendar.table(): ticker -> {date, ...}), its dates are used.
    Otherwise it's an estimate: large companies that filed a 10-Q or 10-K on the same weekday a year
    earlier, since companies keep a steady calendar, usually within a few days of the year before.
    """
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    big = large_companies(client, today) if universe == "large" else None
    names = _names(client)
    if confirmed:
        by_ticker = {t: (cik, n) for cik, (t, n) in names.items()}
        days = []
        for i in range(5):
            d = (monday + timedelta(days=i)).isoformat()
            cos = []
            for t, row in confirmed.items():
                hit = by_ticker.get(t) or by_ticker.get(t.replace(".", "-"))
                if row["date"] != d or not hit or (big is not None and hit[0] not in big):
                    continue
                cos.append({"ticker": t.replace(".", "-"), "name": hit[1], "form": None, "last_year": None,
                            "confirmed": True, "time": row.get("time")})
            days.append({"date": d, "weekday": (monday + timedelta(days=i)).strftime("%a"), "companies": cos, "confirmed": True})
        return days
    days = []
    for i in range(5):
        d = monday + timedelta(days=i)
        last_year = d - timedelta(days=364)  # same weekday
        seen, cos = set(), []
        for form, cik in _daily_index(client, last_year):
            if cik in seen or cik not in names or (big is not None and cik not in big):
                continue
            seen.add(cik)
            t, n = names[cik]
            cos.append({"ticker": t, "name": n, "form": form, "last_year": last_year.isoformat()})
        days.append({"date": d.isoformat(), "weekday": d.strftime("%a"), "companies": cos})
    return days


def parse_time(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(s) if s else None
    except ValueError:
        return None
