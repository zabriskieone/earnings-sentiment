"""The Today screen: a plain-English summary of the companies you follow.

Built only from data the app already has (each company's latest analysis and the filing check),
so it opens instantly; nothing here downloads a filing.
"""

from __future__ import annotations

import re
from datetime import date

NUMBERS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
           "eleven", "twelve"]


def word(n: int) -> str:
    return NUMBERS[n] if 0 <= n < len(NUMBERS) else str(n)


def _pct(v: float) -> str:
    v = abs(v) * 100
    return f"{v:.0f}%" if v >= 10 else f"{v:.1f}%".replace(".0%", "%")


def sentence(s: dict) -> str | None:
    """One sentence on a company's latest analysis, good news first, the catch after 'but'.

    e.g. "Sales up 106% in a year, but health slipped 10 points and it has two red flags."
    """
    good, bad = [], []
    ry, hc, rf = s.get("revenue_yoy"), s.get("health_change"), s.get("red_flags")
    if ry is not None:
        if ry >= 0.005:
            good.append(f"sales up {_pct(ry)} in a year")
        elif ry <= -0.005:
            bad.append(f"sales down {_pct(ry)} in a year")
        else:
            good.append("sales flat on a year ago")
    if hc is not None:
        n = round(abs(hc))
        if n >= 1:
            pts = "point" if n == 1 else "points"
            (good if hc > 0 else bad).append(f"health {'up' if hc > 0 else 'slipped'} {n} {pts}")
        else:
            good.append("health steady")
    if rf is not None:
        if rf > 0:
            bad.append(f"it has {word(rf)} red flag{'s' if rf != 1 else ''}")
        elif good:
            good.append("no red flags")
    if not good and not bad:
        return None

    def join(parts: list[str]) -> str:
        return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]

    text = join(good) + (", but " + join(bad) if bad else "") if good else join(bad)
    return text[0].upper() + text[1:] + "."


def _direction(v: str | None) -> str:
    v = (v or "").lower()
    return "improving" if v.startswith("improv") else "worse" if v.startswith("deterior") else "steady"


def headline(companies: list[dict]) -> str | None:
    analysed = [c for c in companies if c.get("verdict")]
    n = len(analysed)
    if not n:
        return None
    imp = sum(_direction(c["verdict"]) == "improving" for c in analysed)
    worse = sum(_direction(c["verdict"]) == "worse" for c in analysed)
    whose = "your company" if n == 1 else f"your {word(n)} companies"
    if n == 1:
        lead = {"improving": "Your company is improving.", "worse": "Your company is getting worse.",
                "steady": "Your company is holding steady."}[_direction(analysed[0]["verdict"])]
        return lead
    every = "Both of your companies" if n == 2 else f"All {word(n)} of your companies"
    if imp == n:
        text = f"{every} are improving."
    elif imp == 0:
        text = (f"{every} are holding steady." if not worse else "")
    else:
        text = f"{word(imp).capitalize()} of {whose} {'is' if imp == 1 else 'are'} improving."
    if worse:
        bit = f"{word(worse)} {'is' if worse == 1 else 'are'} getting worse"
        text = (text[:-1] + f", and {bit}.") if text else f"{bit.capitalize()}."
    return text


def ago(d: str | None, today: date | None = None) -> str | None:
    if not d:
        return None
    try:
        days = ((today or date.today()) - date.fromisoformat(d[:10])).days
    except ValueError:
        return None
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 14:
        return f"{days} days ago"
    if days < 60:
        return f"{days // 7} weeks ago"
    return f"{days // 30} months ago"


def lede(companies: list[dict], unread: int, latest: dict | None) -> str:
    parts = []
    if latest:
        when = ago(latest.get("filed"))
        flags = latest.get("red_flags") or 0
        bit = f"{latest['name_short']} reported {when}" if when else f"{latest['name_short']} reported most recently"
        if flags:
            bit += f" and has {word(flags)} red flag{'s' if flags != 1 else ''} worth a look"
        parts.append(bit + ".")
    flagged = [c for c in companies if (c.get("red_flags") or 0) > 0 and c is not latest]
    if flagged:
        parts.append(f"{', '.join(c['name_short'] for c in flagged[:2])} also {'has' if len(flagged) == 1 else 'have'} red flags.")
    parts.append(f"You have {word(unread)} unread alert{'s' if unread != 1 else ''}." if unread else "No unread alerts.")
    return " ".join(parts)


ACRONYMS = {"NVIDIA", "IBM", "AMD", "AT&T", "3M", "UPS", "HP", "CVS", "PNC", "KLA", "AES", "CSX", "MSCI", "EOG", "PPG", "TJX"}


def short_name(name: str) -> str:
    """'NVIDIA CORP' -> 'NVIDIA', 'Apple Inc.' -> 'Apple', 'COCA COLA CO' -> 'Coca Cola'."""
    suffixes = {"inc", "inc.", "corp", "corp.", "corporation", "co", "co.", "company", "ltd", "ltd.", "plc", "llc",
                "holdings", "group", "the", "sa", "n.v.", "nv", "ag", "se", "/de/", "/de", "class", "a"}
    name = re.sub(r"\s*/\s*[A-Za-z]{2,3}\s*/?\s*$", "", name)  # state-of-incorporation tags: "PVH CORP. /DE/"
    words = [w for w in name.replace(",", " ").split()]
    while len(words) > 1 and words[-1].lower() in suffixes:
        words.pop()
    out = " ".join(words)
    if out.isupper() and len(out) > 4:  # SEC names are often all caps: "COCA COLA" -> "Coca Cola"
        out = " ".join(w if w in ACRONYMS else w.capitalize() for w in words)
    return out or name


def pulse(companies: list[dict]) -> dict:
    analysed = [c for c in companies if c.get("health") is not None]
    dirs = [_direction(c.get("verdict")) for c in companies if c.get("verdict")]
    return {"average_health": round(sum(c["health"] for c in analysed) / len(analysed)) if analysed else None,
            "improving": dirs.count("improving"), "steady": dirs.count("steady"), "worse": dirs.count("worse"),
            "red_flags": sum(c.get("red_flags") or 0 for c in companies),
            "flagged_companies": sum(1 for c in companies if (c.get("red_flags") or 0) > 0),
            "companies": len(companies), "analysed": len(analysed)}
