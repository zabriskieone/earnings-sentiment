"""Check that every number an AI summary writes is one it was given.

The AI only sees the facts EarningsPulse computed and short excerpts from the filing. Any figure in
its output (a percentage, a dollar amount, a score, a count) must match a figure in that input,
allowing for the rounding a person would do ("105.9%" may become "106%", "$46.7B" may become
"$47 billion"). Text with a figure that matches nothing is not shown.
"""

from __future__ import annotations

import re

UNITS = {"t": 1e12, "trillion": 1e12, "tn": 1e12, "b": 1e9, "bn": 1e9, "billion": 1e9,
         "m": 1e6, "mn": 1e6, "million": 1e6, "k": 1e3, "thousand": 1e3}
_NUM = re.compile(
    r"(?<![\w.])([-+−–]?)(\$?)(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s*"
    r"(%|percent\b|pts?\b|points?\b|percentage points?\b|trillion\b|billion\b|million\b|thousand\b|tn\b|bn\b|mn\b|[TBMK]\b)?",
    re.IGNORECASE)
# things that look like numbers but are labels, not figures: fiscal periods, years, item numbers, tickers with digits
_LABEL = re.compile(r"\b(?:FY|Q[1-4]|CY)\s?\d{2,4}\b|\bItem\s+\d+\.\d+\b|\b(?:19|20)\d{2}\b|\b10-[QK]\b|\b8-K\b|\b4\b(?=\s*form)", re.I)


MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY = re.compile(r"\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:,?\s+(\d{4}))?\b", re.I)
_MDY = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b", re.I)


def dates(text: str) -> tuple[list[tuple[int | None, int, int]], str]:
    """(month/day dates found, the text with them blanked out). Year is None when not written."""
    found: list[tuple[int | None, int, int]] = []

    def iso(m):
        found.append((int(m.group(1)), int(m.group(2)), int(m.group(3))))
        return " "

    def dmy(m):
        found.append((int(m.group(3)) if m.group(3) else None, MONTHS[m.group(2).lower()[:3]], int(m.group(1))))
        return " "

    def mdy(m):
        found.append((int(m.group(3)) if m.group(3) else None, MONTHS[m.group(1).lower()[:3]], int(m.group(2))))
        return " "
    text = _ISO.sub(iso, text)
    text = _DMY.sub(dmy, text)
    text = _MDY.sub(mdy, text)
    return found, text


def numbers(text: str) -> list[dict]:
    """Every figure in the text: its value in base units, the unit kind, and the rounding it was written with."""
    clean = _LABEL.sub(" ", dates(text)[1])
    out = []
    for m in _NUM.finditer(clean):
        sign, dollar, whole, frac, unit = m.groups()
        raw = float(whole.replace(",", "") + ("." + frac if frac else ""))
        if sign in ("-", "−", "–"):
            raw = -raw
        u = (unit or "").lower().strip()
        decimals = len(frac or "")
        step = 10 ** -decimals  # the smallest change the writer could express
        kind, scale = "plain", 1.0
        if u in ("%", "percent"):
            kind = "pct"
        elif u.startswith("percentage point") or u.startswith("pt") or u.startswith("point"):
            kind = "pts"
        elif u in UNITS:
            kind, scale = "money", UNITS[u]
        elif dollar:
            kind = "money"
        out.append({"value": raw * scale, "step": step * scale, "kind": kind, "text": m.group(0).strip()})
    return out


def _close(a: dict, b: dict) -> bool:
    """Is written figure a the same number as source figure b, allowing for rounding?"""
    tol = max(a["step"] / 2, b["step"] / 2) * 1.0001
    # percentage points and plain numbers are interchangeable ("health slipped 10 points" vs "-10")
    if abs(abs(a["value"]) - abs(b["value"])) <= tol:
        return True
    return False


def unverified(output: str, source: str) -> list[str]:
    """Figures in `output` that match no figure in `source` (empty list = everything checks out)."""
    have = numbers(source)
    known = dates(source)[0]
    bad = []
    for y, mo, d in dates(output)[0]:  # a date must be one the facts mention (the year may be left out)
        if not any(mo == m2 and d == d2 and (y is None or y2 is None or y == y2) for y2, m2, d2 in known):
            bad.append(f"{y}-{mo:02d}-{d:02d}" if y else f"{mo:02d}-{d:02d}")
    for n in numbers(output):
        if not any(_close(n, h) for h in have):
            bad.append(n["text"])
    return bad
