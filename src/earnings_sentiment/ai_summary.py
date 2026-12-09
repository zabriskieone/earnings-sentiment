"""AI summaries: a short brief for a company's quarter, a summary of what changed in its text, and a
weekly brief of the companies you follow.

The AI never reads the filing on its own. It gets the facts EarningsPulse already computed (each with
its direction spelled out) and a few short excerpts, is told to use nothing else, and every figure it
writes is checked against those facts (numcheck.py). A point with a figure that doesn't match is
dropped; a headline that fails is replaced by the app's own one-line verdict. Results are cached per
facts, kind, engine and model, so the same analysis never costs twice.
"""

from __future__ import annotations

import hashlib
import json
import re
import time

from . import ai_engines, config, numcheck

SOURCES = ["Income statement", "Balance sheet", "Cash flow", "MD&A", "Risk factors", "Red flags",
           "Insider trades", "Tone", "Press release"]
SIGNALS = ["positive", "negative", "neutral", "watch"]
# how much of the facts each engine can take (Apple's on-device model has a small context window)
BUDGET = {"apple": 5000, "local": 12000, "claude": 40000}
QUOTES = {"apple": 1, "local": 2, "claude": 5}

SYSTEM = (
    "You write for EarningsPulse, an app that explains US companies' SEC filings to everyday investors. "
    "Write in plain, friendly English for someone who isn't a finance expert: short sentences, no jargon "
    "(or explain it in a few words). Use ONLY the facts you are given. Every number you write must appear "
    "in the facts (rounding is fine); never invent numbers, dates, names, reasons or forecasts. If the facts "
    "don't say why something happened, don't guess. Keep each fact's direction exactly as given (up, down, "
    "unchanged). Keep levels and changes apart: if a fact says 'X is A, down from B', write that X fell from B "
    "to A, never that it fell by A. Don't add your own explanations, opinions or judgements (such as what the "
    "results say about the company's market position, or that something 'raises questions'); the facts' own "
    "findings are enough. No investment advice, no predictions, no 'buy' or 'sell'. Answer with JSON only."
)

BRIEF_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["headline", "points"],
    "properties": {
        "headline": {"type": "string"},
        "points": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["text", "signal", "sources"],
            "properties": {"text": {"type": "string"}, "signal": {"type": "string", "enum": SIGNALS},
                           "sources": {"type": "array", "items": {"type": "string", "enum": SOURCES}}}}},
    },
}
CHANGES_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["headline", "points"],
    "properties": {
        "headline": {"type": "string"},
        "points": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["title", "text", "signal", "sentence_ids"],
            "properties": {"title": {"type": "string"}, "text": {"type": "string"},
                           "signal": {"type": "string", "enum": SIGNALS},
                           "sentence_ids": {"type": "array", "items": {"type": "integer"}}}}},
    },
}
WEEK_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["summary"],
    "properties": {"summary": {"type": "string"}},
}


# ----------------------------------------------------------------------------------------------- facts
def _direction(delta: str | None) -> str:
    """'+12.0% YoY' -> 'up 12.0% vs a year earlier'; '-10 pts YoY' -> 'down 10 pts vs a year earlier'."""
    if not delta:
        return ""
    d = delta.strip().replace("−", "-")
    rest = re.sub(r"\s*YoY\s*$", "", d.lstrip("+-")).strip()
    if d.startswith("-"):
        return f", down {rest} vs a year earlier"
    if d.startswith("+"):
        return f", up {rest} vs a year earlier"
    return f" ({d})"


def _cut(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def brief_facts(r: dict, engine: str) -> str:
    """Facts for a company's quarter, from the same result the Overview shows (server.analysis_result)."""
    c, lt = r["company"], r["latest"]
    lines = [f"Company: {c['name']} ({c['ticker']}){', a financial company' if c.get('financial') else ''}.",
             f"Quarter: {lt['label']} (period ended {lt['period_end']}), from its {lt['form']} filed {lt['filed']}.",
             f"Overall direction from EarningsPulse's checks: {r['verdict']['label']} ({r['verdict']['detail']}).",
             "", "Key numbers:"]
    for k in r.get("kpis", []):
        lines.append(f"- {k['name']}: {k['value']}{_direction(k.get('delta'))}.")
    lines += ["", "What EarningsPulse found:"]
    for i in r.get("insights", []):
        lines.append(f"- {i['area']} ({i['signal']}): {i['text']}")
    rf = r.get("red_flags") or {}
    if rf.get("applicable"):
        lines += ["", f"Red flags: {rf.get('count', 0)} ({', '.join(rf.get('flags') or []) or 'none'})."]
        for key in ("beneish", "altman", "accruals"):
            chk = rf.get(key) or {}
            if chk.get("available") and chk.get("summary"):
                lines.append(f"- {chk['summary']}")
    ins = r.get("insiders") or {}
    s = ins.get("summary") or {}
    if s:
        b, sl = s.get("buys") or {}, s.get("sells") or {}
        lines += ["", f"Insider trades in the last {ins.get('days', 365)} days: {b.get('count', 0)} purchases "
                      f"worth ${b.get('value', 0) / 1e6:,.1f}M and {sl.get('count', 0)} sales worth ${sl.get('value', 0) / 1e6:,.1f}M "
                      f"(${sl.get('planned_value', 0) / 1e6:,.1f}M of the sales were pre-planned)."]
    ev = next((e for e in r.get("evidence", []) if e["quarter"] == lt["label"]), None)
    n = QUOTES.get(engine, 2)
    if ev:
        quotes = []
        for d in ev["docs"]:
            for s_ in (d.get("top_positive") or [])[:n]:
                quotes.append(f"- [{d['label']}, upbeat] \"{_cut(s_['text'], 260)}\"")
            for s_ in (d.get("top_negative") or [])[:n]:
                quotes.append(f"- [{d['label']}, cautious] \"{_cut(s_['text'], 260)}\"")
        if quotes:
            lines += ["", "Sentences from the filing that drove the tone score:"] + quotes[: n * 4]
    text = "\n".join(lines)
    return text[: BUDGET.get(engine, 12000)]


BRIEF_ASK = (
    "Using only the facts above, write a short brief of this quarter for an everyday investor.\n"
    "- headline: one sentence of at most 22 words that sums up the quarter, the good and the bad.\n"
    "- points: 3 or 4 points, each at most 40 words, most important first. Give each a signal "
    "(positive, negative, neutral, or watch for something worth a closer look) and the sources it comes from.\n"
    "Explain what the numbers mean in everyday words (for example, gross margin of 75% means it keeps 75 cents "
    "of each sales dollar after making its products)."
)


def changes_facts(ch: dict, engine: str) -> tuple[str, dict[int, dict]]:
    """Facts for 'what changed in the text': numbered sentences that were added, removed or reworded."""
    limit = {"apple": 14, "local": 30, "claude": 70}.get(engine, 30)
    picked: list[tuple[str, dict]] = []
    for kind in ("added", "reworded", "removed"):
        items = sorted(ch.get(kind) or [], key=lambda i: (not i.get("notable"), -abs(i.get("tone") or 0)))
        picked += [(kind, i) for i in items[: limit // 3 + (limit % 3 if kind == "added" else 0)]]
    by_id: dict[int, dict] = {}
    lines = [f"Section compared: {ch.get('section_name', ch.get('section'))} of the {ch['new_filing']['form']} for "
             f"{ch['new_filing']['label']}, against {ch.get('old_filing', {}).get('label', 'an earlier filing')}.",
             f"Counts: {ch['counts']['added']} sentences added, {ch['counts']['removed']} removed, "
             f"{ch['counts']['reworded']} reworded.", "", "Sentences (id, change, topic tags, text):"]
    for n, (kind, i) in enumerate(picked, 1):
        by_id[n] = {"kind": kind, "text": i["text"], "before": i.get("before")}
        tags = ", ".join(i.get("tags") or []) or "general"
        if kind == "reworded" and i.get("before"):
            lines.append(f"{n}. REWORDED [{tags}] now: \"{_cut(i['text'], 240)}\" was: \"{_cut(i['before'], 200)}\"")
        else:
            lines.append(f"{n}. {kind.upper()} [{tags}] \"{_cut(i['text'], 260)}\"")
    return "\n".join(lines)[: BUDGET.get(engine, 12000)], by_id


CHANGES_ASK = (
    "Using only the sentences above, explain what management now says differently.\n"
    "- headline: one sentence of at most 22 words naming the 2 or 3 biggest changes.\n"
    "- points: 2 or 3 themes. For each: a short title (at most 7 words), one or two plain sentences (at most "
    "45 words) on what changed, a signal (positive, negative, neutral or watch), and the ids of the sentences "
    "it's based on. Don't quote the sentences; the app shows them."
)


def week_facts(today: dict, engine: str = "") -> str:
    small = engine == "apple"  # Apple's on-device model has a short memory
    lines = [f"Date: {today['date']}. {today.get('headline') or ''} {today.get('lede') or ''}".strip(), "", "Companies:"]
    for c in today.get("companies", []):
        bits = [c.get("verdict") or "not analysed"]
        if c.get("health") is not None:
            bits.append(f"health {round(c['health'])}/100")
        if c.get("red_flags"):
            bits.append(f"{c['red_flags']} red flag{'s' if c['red_flags'] != 1 else ''}")
        lines.append(f"- {c['name_short']} ({c['ticker']}): {', '.join(bits)}. {c.get('sentence') or ''}")
    if today.get("soon"):
        lines += ["", "Reporting next:"] + [f"- {s['name']}: {s['date']} ({'confirmed' if s.get('confidence') == 'confirmed' else 'estimated'})" for s in today["soon"][: 3 if small else 5]]
    if today.get("news"):
        lines += ["", "Recent announcements:"] + [f"- {n['name']}, {n['date']}: {n.get('headline') or n['title']}" for n in today["news"][: 3 if small else 6]]
    return "\n".join(lines)


WEEK_ASK = ("Using only the facts above, write one friendly paragraph of 3 or 4 short sentences (at most 70 words) "
            "that tells this investor how the companies they follow are doing and the one or two things worth "
            "watching next. Don't list every date or every news item.")
WEEK_WORDS = 80


def _tidy(text) -> str:
    """Strip the placeholder ellipses and stray quotes small models sometimes wrap their text in."""
    t = str(text or "").strip()
    t = re.sub(r'^(?:\.{3}|…|["“”])+\s*|\s*(?:\.{3}|…|["“”])+$', "", t).strip()
    return t


def _shorten(text: str, words: int = WEEK_WORDS) -> str:
    """Keep whole sentences up to about `words` words (always at least the first sentence)."""
    parts = re.split(r"(?<=[.!?])\s+", text)
    out: list[str] = []
    for p in parts:
        if out and len(" ".join(out + [p]).split()) > words:
            break
        out.append(p)
    return " ".join(out)


# ---------------------------------------------------------------------------------------------- run
def _parse(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ai_engines.AIError("The AI's answer wasn't in the expected form. Try again.")
    try:
        return json.loads(m.group(0))
    except ValueError:
        raise ai_engines.AIError("The AI's answer wasn't in the expected form. Try again.") from None


def _cache_path(key: str):
    return config.DATA_DIR / "summaries" / "ai" / f"{key}.json"


def _key(kind: str, facts: str, engine: str, model: str) -> str:
    return hashlib.sha256(f"{kind}|{engine}|{model}|v2|{facts}".encode()).hexdigest()[:24]


def cached(kind: str, facts: str, engine: str, model: str) -> dict | None:
    p = _cache_path(_key(kind, facts, engine, model))
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _store(kind: str, facts: str, engine: str, model: str, out: dict) -> dict:
    p = _cache_path(_key(kind, facts, engine, model))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out), encoding="utf-8")
    return out


def _ask(engine: str, prompt: str, schema: dict, max_tokens: int, claude_model: str, gen) -> tuple[dict, dict]:
    """Ask the engine; the small on-device models get one more try if the answer isn't valid JSON."""
    tries = 1 if engine == "claude" else 2
    for attempt in range(tries):
        text, meta = gen(engine, SYSTEM, prompt, schema, max_tokens, claude_model)
        try:
            return _parse(text), meta
        except ai_engines.AIError:
            prose = _tidy(re.sub(r"```\w*", "", text or ""))
            if schema is WEEK_SCHEMA and len(prose.split()) >= 8 and "{" not in prose:
                return {"summary": prose}, meta  # a plain paragraph is fine for the week in brief
            if attempt == tries - 1:
                raise
    raise AssertionError("unreachable")


def _check(text: str, facts: str) -> list[str]:
    return numcheck.unverified(text, facts)


def write(kind: str, facts: str, engine: str, claude_model: str, fallback_headline: str | None = None,
          sentences: dict[int, dict] | None = None, force: bool = False, gen=None) -> dict:
    """Generate (or reuse) one summary, check its numbers, and return what the app shows."""
    model = claude_model if engine == "claude" else engine
    if not force:
        hit = cached(kind, facts, engine, model)
        if hit:
            return hit | {"cached": True}
    schema, ask, max_tokens = {"brief": (BRIEF_SCHEMA, BRIEF_ASK, 900), "changes": (CHANGES_SCHEMA, CHANGES_ASK, 900),
                               "week": (WEEK_SCHEMA, WEEK_ASK, 400)}[kind]
    prompt = f"FACTS\n{facts}\n\nTASK\n{ask}\n\nJSON shape: {json.dumps(_shape(kind))}"
    data, meta = _ask(engine, prompt, schema, max_tokens, claude_model, gen or ai_engines.generate)
    removed: list[str] = []
    out: dict = {"kind": kind, "created": time.time(), "meta": meta, "checked": True}
    if kind == "week":
        # keep every sentence whose numbers check out, rather than losing the whole paragraph to one slip
        kept = []
        for sentence in re.split(r"(?<=[.!?])\s+", _tidy(data.get("summary"))):
            bad = _check(sentence, facts)
            if bad:
                removed += bad
            elif sentence.strip():
                kept.append(sentence.strip())
        summary = _shorten(" ".join(kept))
        out["summary"] = summary or fallback_headline
        out["summary_replaced"] = not summary
    else:
        headline = _tidy(data.get("headline"))
        bad = _check(headline, facts)
        out["headline"] = headline if headline and not bad else fallback_headline
        out["headline_replaced"] = bool(bad)
        removed += bad
        points = []
        for p in (data.get("points") or [])[:5]:
            body = _tidy(p.get("text"))
            title = _tidy(p.get("title"))
            bad = _check(f"{title} {body}", facts)
            if not body or bad:
                removed += bad
                continue
            item = {"text": body, "signal": p.get("signal") if p.get("signal") in SIGNALS else "neutral"}
            if kind == "brief":
                item["sources"] = [s for s in (p.get("sources") or []) if s in SOURCES]
            else:
                ids = [i for i in (p.get("sentence_ids") or []) if isinstance(i, int) and sentences and i in sentences]
                item |= {"title": title, "sentences": [sentences[i] for i in ids[:3]]}
            points.append(item)
        out["points"] = points
    out["removed"] = removed
    return _store(kind, facts, engine, model, out)


def _shape(kind: str) -> dict:
    if kind == "brief":
        return {"headline": "…", "points": [{"text": "…", "signal": "positive|negative|neutral|watch", "sources": ["MD&A"]}]}
    if kind == "changes":
        return {"headline": "…", "points": [{"title": "…", "text": "…", "signal": "positive|negative|neutral|watch", "sentence_ids": [1, 2]}]}
    return {"summary": "A short paragraph."}
