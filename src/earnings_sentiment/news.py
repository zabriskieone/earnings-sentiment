"""Company news from SEC 8-K filings, and when a company is expected to report next.

Companies must file a Form 8-K within four business days of major events
(results, leadership changes, deals, debt, restatements...). Each 8-K lists the
"items" it covers; SEC's form defines them: https://www.sec.gov/files/form8-k.pdf

Everything here comes from SEC EDGAR: free, official, no API key.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

from . import config
from .edgar import EdgarClient, EdgarError, Filing
from .textextract import html_to_text

# Plain-English names for 8-K items, and whether an item usually matters to investors.
ITEMS: dict[str, tuple[str, bool]] = {
    "1.01": ("Major agreement signed", False),
    "1.02": ("Major agreement ended", False),
    "1.03": ("Bankruptcy or receivership", True),
    "1.04": ("Mine safety violation", False),
    "1.05": ("Cybersecurity incident", True),
    "2.01": ("Acquisition or sale completed", False),
    "2.02": ("Results announced", False),
    "2.03": ("New debt or financial obligation", False),
    "2.04": ("Debt repayment triggered early", True),
    "2.05": ("Restructuring or exit costs", True),
    "2.06": ("Large write-down (impairment)", True),
    "3.01": ("Stock exchange listing notice", True),
    "3.02": ("Shares sold privately", False),
    "3.03": ("Shareholder rights changed", False),
    "4.01": ("Auditor changed", True),
    "4.02": ("Past financial statements can't be relied on", True),
    "5.01": ("Change in control", True),
    "5.02": ("Director or officer change", False),
    "5.03": ("Bylaws or fiscal year changed", False),
    "5.04": ("Pension plan trading halted", False),
    "5.05": ("Code of ethics changed", False),
    "5.06": ("Shell company status changed", False),
    "5.07": ("Shareholder vote results", False),
    "5.08": ("Shareholder director nominations", False),
    "6.01": ("Asset-backed securities information", False),
    "7.01": ("Investor presentation or update", False),
    "8.01": ("Other company announcement", False),
}
# Which item names an 8-K when it covers several: the most consequential first.
PRIORITY = ["4.02", "1.03", "1.05", "5.01", "2.06", "2.05", "2.04", "3.01", "4.01", "2.02", "2.01", "1.01",
            "1.02", "5.02", "2.03", "3.02", "3.03", "5.03", "5.07", "5.08", "5.05", "5.04", "5.06", "7.01", "8.01"]

_SKIP_LINE = re.compile(r"^(exhibit|ex-?\s?99|for immediate release|news release|press release|media (contact|relations)|"
                        r"investor (contact|relations)|contacts?:|source:|page \d|\(?nasdaq|\(?nyse|https?://|www\.)", re.I)
_DATE_LINE = re.compile(r"^[A-Z][a-z]+\.? \d{1,2}, \d{4}$|^\d{1,2}/\d{1,2}/\d{2,4}$")


def item_codes(items: str) -> list[str]:
    return [c for c in re.findall(r"\d\.\d\d", items or "") if c != "9.01"]


def describe(items: str) -> dict:
    """Title, all labels and importance for an 8-K's item list."""
    codes = item_codes(items)
    main = next((c for c in PRIORITY if c in codes), codes[0] if codes else None)
    labels = [{"code": c, "label": ITEMS.get(c, (f"Item {c}", False))[0]} for c in codes]
    return {"title": ITEMS.get(main, ("Company announcement", False))[0] if main else "Company announcement",
            "main_item": main, "items": labels, "important": any(ITEMS.get(c, ("", False))[1] for c in codes),
            "results": "2.02" in codes}


# reads like a sentence, not a title: ends with a full stop, or opens with a pronoun or a disclaimer
_SENTENCE = re.compile(r"^(?:we|our|i|you|this|these|it|in|as|for|forward-looking|safe harbor|cautionary)\b|.*[a-z0-9)]\.$", re.I)
HEADLINE_VERSION = 2  # bump to re-read headlines cached by an older rule


def press_headline(text: str) -> str | None:
    """The press release's own headline: its first title-like line."""
    for raw in text.splitlines()[:40]:
        line = re.sub(r"\s+", " ", raw).strip(" *•|-–—")
        words = line.split()
        if len(line) < 25 or len(line) > 200 or len(words) < 4:
            continue
        if _SKIP_LINE.match(line) or _DATE_LINE.match(line):
            continue
        if line.endswith(":") or _SENTENCE.match(line) or len(words) > 22:
            continue  # a statement's opening sentence ("We believe AI should be...") is not a headline
        return line if len(line) <= 160 else line[:157].rsplit(" ", 1)[0] + "…"
    return None


def _headline_cache(client: EdgarClient) -> dict:
    p = client.cache_dir / "news_headlines.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_headlines(client: EdgarClient, data: dict) -> None:
    p = client.cache_dir / "news_headlines.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    config.atomic_write(p, json.dumps(data))


def headline(client: EdgarClient, f: Filing, cache: dict) -> tuple[str | None, str | None]:
    """(headline, exhibit URL) of the press release attached to an 8-K, if it has one."""
    if f.accession in cache and cache[f.accession].get("v") == HEADLINE_VERSION:
        h = cache[f.accession]
        return h.get("headline"), h.get("url")
    url = None
    try:
        url = client.press_release_url(f)
        text = html_to_text(client.get(url)) if url else ""
    except EdgarError:
        text = ""
    h = press_headline(text) if text else None
    cache[f.accession] = {"headline": h, "url": url, "v": HEADLINE_VERSION}
    return h, url


def company_news(client: EdgarClient, cik: str, days: int = 365, limit: int = 30, headlines: int = 12,
                 tone_model: str | None = None, score: int = 0) -> list[dict]:
    """A company's 8-K announcements, newest first.

    headlines: how many of the newest get their press release headline (one or two SEC requests each, cached).
    score: how many of the newest with a press release also get a tone score (FinBERT if tone_model, else word list).
    """
    cutoff = date.today() - timedelta(days=days)
    filings = [f for f in client.filings(cik, forms=("8-K",)) if f.filing_date >= cutoff][:limit]
    cache = _headline_cache(client)
    out: list[dict] = []
    scored = 0
    for i, f in enumerate(filings):
        d = describe(f.items)
        entry = d | {"date": f.filing_date.isoformat(), "accession": f.accession, "url": f.index_url,
                     "headline": None, "document_url": None, "tone": None}
        if i < headlines or f.accession in cache:  # cached headlines are free
            entry["headline"], entry["document_url"] = headline(client, f, cache)
        if score and scored < score and entry["document_url"]:
            try:
                from .analysis import doc_tone, score_press_release
                _, doc = score_press_release(client, f, tone_model)
                entry["tone"] = None if doc_tone(doc) is None else round(doc_tone(doc), 3)
                scored += 1
            except Exception:  # noqa: BLE001 - tone is a bonus; never lose the news item over it
                pass
        out.append(entry)
    _save_headlines(client, cache)
    return out


# --------------------------------------------------------------------------- expected report dates
def expected_results(filings: list[Filing], today: date | None = None) -> dict | None:
    """Estimate when a company next announces results, from when it did so in the past.

    Companies keep a steady calendar: the results 8-K (Item 2.02) for a quarter usually lands within a few
    days of the same date a year earlier. Falls back to 10-Q/10-K filing dates when there are no results 8-Ks.
    """
    today = today or date.today()
    results = sorted({f.filing_date for f in filings if f.form == "8-K" and "2.02" in f.items})
    basis = "results announcement"
    if len(results) < 2:
        results = sorted({f.filing_date for f in filings if f.form in ("10-Q", "10-K")})
        basis = "quarterly or annual report"
    if not results:
        return None
    last = results[-1]
    candidates = []
    for d in results:
        for years in (1, 2):
            guess = d + timedelta(days=364 * years)  # same weekday, a year on
            if guess > last + timedelta(days=45) and guess >= today - timedelta(days=3):
                candidates.append((guess, d))
    if not candidates:  # no history a year back: assume a quarterly rhythm
        guess = last + timedelta(days=91)
        while guess < today - timedelta(days=3):
            guess += timedelta(days=91)
        return {"date": guess.isoformat(), "basis": basis, "from": last.isoformat(), "confidence": "low"}
    guess, src = min(candidates)
    return {"date": guess.isoformat(), "basis": basis, "from": src.isoformat(),
            "confidence": "high" if basis == "results announcement" else "medium"}
