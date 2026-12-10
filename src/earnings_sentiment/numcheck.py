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


_UP = r"rose|rise|rising|grew|grow|growing|up|increased?|increasing|jumped|climbed|higher|gained|expanded|improved|surged|soared|added"
_DOWN = r"fell|fall|falling|down|declined?|declining|dropped|lower|decreased?|shrank|slipped|contracted|worsened|slid|lost|cut|narrowed"
_DIR = re.compile(rf"\b(?:(?P<up>{_UP})|(?P<down>{_DOWN}))\b(?:\s+\w+){{0,3}}?\s*(?:by\s+|to\s+|of\s+)?$", re.I)
_TO = re.compile(r"\b(?:to|at|from|of)\s*$", re.I)  # "fell to -$10.9B": a level, not the size of the change
_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                       "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
_WORDNUM = re.compile(r"\b(" + "|".join(_WORDS) + r")\b(?=\s*(?:%|percent|percentage points?|points?|pts?|billion|million|trillion)\b)", re.I)
# "doubled" is a change of about +100%: the step sets how loosely it may match (±25 points; ±10 for halved)
_MULT = re.compile(r"\b(doubled|tripled|quadrupled|halved)\b", re.I)
_MULT_VALUE = {"doubled": (100.0, 50.0), "tripled": (200.0, 50.0), "quadrupled": (300.0, 50.0), "halved": (-50.0, 20.0)}


_CENTS = re.compile(r"\s*cents?\s+(?:of|on|per|for|from)\s+(?:each|every|the|a)?\s*dollar", re.I)


def _direction(before: str, sign: str) -> int:
    """+1 / -1 when the figure is written as a rise or a fall, 0 when it isn't (or is a level: 'fell to $5B')."""
    if sign in ("-", "−", "–"):
        return -1
    if sign == "+":
        return 1
    if _TO.search(before):
        return 0
    m = _DIR.search(before)
    return 0 if not m else (1 if m.group("up") else -1)


def numbers(text: str) -> list[dict]:
    """Every figure in the text: its value in base units, the unit kind, the rounding it was written with, and
    whether it was written as a rise (+1) or a fall (-1)."""
    clean = _LABEL.sub(" ", dates(text)[1])
    clean = _WORDNUM.sub(lambda m: str(_WORDS[m.group(1).lower()]), clean)
    out = []
    for m in _MULT.finditer(clean):
        v, step = _MULT_VALUE[m.group(1).lower()]
        out.append({"value": v, "step": step, "kind": "pct", "dir": 1 if v > 0 else -1, "text": m.group(0)})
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
        if kind == "plain" and _CENTS.match(clean, m.end()):
            kind = "pct"  # "75 cents of each dollar" is 75%
        before = clean[max(0, m.start() - 40):m.start()]
        out.append({"value": raw * scale, "step": step * scale, "kind": kind, "dir": _direction(before, sign),
                    "text": m.group(0).strip()})
    return out


# which kinds of figure can stand for each other: points and plain numbers ("slipped 10 points" vs "-10")
_COMPATIBLE = {("pct", "pct"), ("money", "money"), ("pts", "pts"), ("plain", "plain"), ("pts", "plain"), ("plain", "pts")}


def _close(a: dict, b: dict) -> bool:
    """Is written figure a the same number as source figure b, allowing for rounding?"""
    if (a["kind"], b["kind"]) not in _COMPATIBLE:
        return False  # "5%" is not "$5"
    if a["dir"] and b["dir"] and a["dir"] != b["dir"]:
        return False  # "grew 10%" is not "down 10%"
    tol = max(a["step"] / 2, b["step"] / 2) * 1.0001
    return abs(abs(a["value"]) - abs(b["value"])) <= tol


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
