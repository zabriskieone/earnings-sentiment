"""Reports: HTML (interactive charts, works offline), PDF (print-ready) and CSV (numbers for a spreadsheet).

They use the app's own design (the Harbor palette and Inter, the app's typeface outside the Mac) and show the
same figures as the Analyze screen: the same KPIs, verdict, "what changed", red flags, health scorecard,
F-Score, insider summary and, when one was written, the AI brief.
"""

from __future__ import annotations

import html
import io
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from fpdf import FPDF
from jinja2 import Template

from . import __version__
from .analysis import SECTIONS, Analysis
from .brand import (
    ACCENT,
    AMBER,
    APP_NAME,
    BG,
    CARD,
    CARD_2,
    GRADIENT,
    INK,
    INK_2,
    LINE,
    MUTED,
    NEG,
    NEU,
    POS,
    TAGLINE,
)
from .charts import all_charts
from .explain import CHART_GUIDES, GLOSSARY
from .health import METRIC_LABELS, PERCENT_METRICS
from .logos import logo_html, logo_png
from .narrative import build_insights, money, pct, verdict
from .redflags import ACCRUALS_FLAG

FONTS = Path(__file__).parent / "fonts"
DISCLAIMER = (
    "Hobby research tool. Automated text and ratio analysis of public SEC filings; "
    "not investment advice. Verify figures against the linked filings before relying on them."
)
SERIES = (ACCENT, AMBER, "#3b6fb6")


def _f(x):
    try:
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


# --------------------------------------------------------------------------- shared content

def kpis(a: Analysis) -> list[dict]:
    """Headline numbers for the latest quarter with YoY change (the same tiles as the Analyze screen)."""
    fin = a.financials
    lbl = a.latest.fq.label
    if lbl not in fin.index:
        return []
    r = fin.loc[lbl]
    st = a.sentiment_table()
    tone = _f(st.loc[lbl, "tone_index"]) if lbl in st.index else None
    ya = a.latest.fq.year_ago().label
    tone_ya = _f(st.loc[ya, "tone_index"]) if ya in st.index else None
    h = a.latest.health or {}
    r_ya = fin.loc[ya] if ya in fin.index else {}
    gm, gm_ya = _f(r["gross_margin"]), _f(r_ya.get("gross_margin")) if len(r_ya) else None
    fcf, fcf_ya = _f(r.get("fcf_ttm")), _f(r_ya.get("fcf_ttm")) if len(r_ya) else None
    ht = a.health_table()
    h_ya = _f(ht.loc[ya, "overall"]) if ya in ht.index else None
    hv = _f(h.get("overall"))
    return [
        {"name": "Revenue", "value": money(_f(r["revenue"])), "delta": pct(_f(r["revenue_yoy"])) + " YoY"},
        {"name": "Diluted EPS", "value": f"${_f(r['eps_diluted']):.2f}" if _f(r["eps_diluted"]) is not None else "n/a",
         "delta": pct(_f(r["eps_diluted_yoy"])) + " YoY"},
        {"name": "Gross margin", "value": pct(gm, False),
         "delta": f"{(gm - gm_ya) * 100:+.1f} pts YoY" if gm is not None and gm_ya is not None else ""},
        {"name": "Free cash flow (TTM)", "value": money(fcf),
         "delta": pct((fcf - fcf_ya) / abs(fcf_ya)) + " YoY" if fcf is not None and fcf_ya else ""},
        {"name": "Tone index", "value": f"{tone:+.2f}" if tone is not None else "n/a",
         "delta": (f"{tone - tone_ya:+.2f} YoY" if tone is not None and tone_ya is not None else "")},
        {"name": "Health score", "value": f"{hv:.0f}/100" if hv is not None else "n/a",
         "delta": f"{hv - h_ya:+.0f} pts YoY" if hv is not None and h_ya is not None else h.get("band", ""),
         "note": h.get("band", "")},
    ]


def _trend(delta: str) -> str:
    d = (delta or "").strip()
    return "up" if d.startswith("+") else "down" if d.startswith(("-", "−")) else "flat"


def metric_value(key: str, v) -> str:
    v = _f(v)
    if v is None:
        return "n/a"
    return pct(v, signed=key.endswith("yoy"), digits=1) if key in PERCENT_METRICS else f"{v:.2f}"


def red_flags(a: Analysis) -> list[dict] | None:
    """The three screens as the Health tab shows them: value, cut-off, zone and what it means."""
    rf = a.latest.redflags or {}
    if not rf.get("applicable", True) and not any(rf.get(k) for k in ("beneish", "altman", "accruals")):
        return None
    out = []
    b = rf.get("beneish") or {}
    if b:
        out.append({"name": "Earnings manipulation", "method": "Beneish M-Score", "available": b.get("available"),
                    "value": f"{b['score']:+.2f}" if b.get("score") is not None else "n/a",
                    "rule": f"flag above {b.get('cutoff', -1.78):+.2f}", "flag": bool(b.get("flag")),
                    "summary": b.get("summary") or b.get("reason", "")})
    z = rf.get("altman") or {}
    if z:
        out.append({"name": "Financial distress", "method": "Altman Z″", "available": z.get("available"),
                    "value": f"{z['score']:.2f}" if z.get("score") is not None else "n/a",
                    "rule": f"safe above {z.get('safe', 2.6)}, distress below {z.get('distress', 1.1)}",
                    "flag": bool(z.get("flag")), "zone": z.get("zone"), "summary": z.get("summary") or z.get("reason", "")})
    c = rf.get("accruals") or {}
    if c:
        out.append({"name": "Earnings quality", "method": "Accruals (Sloan)", "available": c.get("available"),
                    "value": f"{c['score']:.0%}" if c.get("score") is not None else "n/a",
                    "rule": f"flag above {ACCRUALS_FLAG:.0%} of assets", "flag": bool(c.get("flag")),
                    "summary": c.get("summary") or c.get("reason", "")})
    return out


def insider_summary(a: Analysis) -> dict | None:
    ins = a.insiders or {}
    s = ins.get("summary")
    if not s:
        return None
    buys, sells = s.get("buys") or {}, s.get("sells") or {}
    trades = sorted(ins.get("trades") or [], key=lambda t: (t.get("kind") != "buy", -(t.get("value") or 0)))[:8]
    planned = sells.get("planned_value") or 0
    return {
        "days": ins.get("days", 365), "buys": buys, "sells": sells,
        "planned_share": planned / sells["value"] if sells.get("value") else None,
        "trades": trades,
    }


def data_table(a: Analysis):
    """The quarter-by-quarter table as people read it (formatted)."""
    cols = {
        "revenue": "Revenue", "revenue_yoy": "Rev YoY", "net_income": "Net income", "eps_diluted": "EPS",
        "gross_margin": "Gross m.", "operating_margin": "Op. m.", "fcf": "FCF",
    }
    labels = [q.fq.label for q in a.quarters if q.fq.label in a.financials.index]
    fin = a.financials.loc[labels, list(cols)]
    st = a.sentiment_table()
    ht = a.health_table()
    rows = []
    for lbl in labels:
        r = fin.loc[lbl]
        rows.append({
            "Quarter": lbl,
            "Revenue": money(_f(r["revenue"])),
            "Rev YoY": pct(_f(r["revenue_yoy"])),
            "Net income": money(_f(r["net_income"])),
            "EPS": f"{_f(r['eps_diluted']):.2f}" if _f(r["eps_diluted"]) is not None else "n/a",
            "Gross m.": pct(_f(r["gross_margin"]), False),
            "Op. m.": pct(_f(r["operating_margin"]), False),
            "FCF": money(_f(r["fcf"])),
            "Tone": f"{_f(st.loc[lbl, 'tone_index']):+.2f}" if lbl in st.index and _f(st.loc[lbl, "tone_index"]) is not None else "n/a",
            "Health": f"{_f(ht.loc[lbl, 'overall']):.0f}" if lbl in ht.index and _f(ht.loc[lbl, "overall"]) is not None else "n/a",
        })
    return rows


# columns of the CSV: (header, source table, column). Amounts in US dollars, ratios as decimals (0.25 = 25%).
CSV_COLUMNS = [
    ("revenue_usd", "fin", "revenue"), ("revenue_yoy", "fin", "revenue_yoy"), ("revenue_qoq", "fin", "revenue_qoq"),
    ("gross_profit_usd", "fin", "gross_profit"), ("gross_margin", "fin", "gross_margin"),
    ("operating_income_usd", "fin", "operating_income"), ("operating_margin", "fin", "operating_margin"),
    ("net_income_usd", "fin", "net_income"), ("net_margin", "fin", "net_margin"),
    ("eps_diluted_usd", "fin", "eps_diluted"), ("eps_diluted_yoy", "fin", "eps_diluted_yoy"),
    ("diluted_shares", "fin", "diluted_shares"),
    ("operating_cash_flow_usd", "fin", "ocf"), ("capex_usd", "fin", "capex"), ("free_cash_flow_usd", "fin", "fcf"),
    ("free_cash_flow_ttm_usd", "fin", "fcf_ttm"), ("buybacks_usd", "fin", "buybacks"), ("dividends_usd", "fin", "dividends"),
    ("cash_usd", "fin", "cash"), ("total_debt_usd", "fin", "total_debt"), ("net_cash_usd", "fin", "net_cash"),
    ("current_ratio", "fin", "current_ratio"), ("debt_to_equity", "fin", "debt_to_equity"),
    ("tone_index", "sent", "tone_index"), ("tone_mdna_model", "sent", "mdna_finbert"), ("tone_press_model", "sent", "press_finbert"),
    ("tone_mdna_dictionary", "sent", "mdna_lm_tone"), ("uncertainty_words_mdna_pct", "sent", "mdna_unc_pct"),
    ("risk_factor_words", "sent", "risk_words"),
    ("health_score", "health", "overall"), ("piotroski_f_score", "health", "fscore"),
    ("piotroski_signals_available", "health", "fscore_available"), ("beneish_m_score", "health", "beneish"),
    ("altman_z2", "health", "altman_z2"), ("accruals_to_assets", "health", "accruals"), ("red_flags", "health", "red_flags"),
]


def csv_rows(a: Analysis) -> list[dict]:
    """One row per quarter with every number as a plain number (no $, %, B or M), oldest first."""
    fin, st, ht = a.financials, a.sentiment_table(), a.health_table()
    tables = {"fin": fin, "sent": st, "health": ht}
    rows = []
    for q in a.quarters:
        lbl = q.fq.label
        row = {"ticker": a.company.ticker, "quarter": lbl, "period_end": str(q.period_end), "form": q.filing.form,
               "filed": str(q.filing.filing_date)}
        for header, src, col in CSV_COLUMNS:
            t = tables[src]
            v = _f(t.loc[lbl, col]) if lbl in t.index and col in t.columns else None
            row[header] = "" if v is None else (round(v, 6) if abs(v) < 1000 else round(v, 2))
        row["health_band"] = (q.health or {}).get("band", "")
        row["filing_url"] = q.filing.document_url
        rows.append(row)
    return rows


def build_csv(a: Analysis) -> bytes:
    """UTF-8 with a byte-order mark, so Excel on Windows opens it correctly."""
    import csv

    rows = csv_rows(a)
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return ("﻿" + buf.getvalue()).encode("utf-8")


def method_note(a: Analysis) -> str:
    tone = (f"{a.model_name} (an AI model scoring each sentence, P(positive) − P(negative))" if a.used_finbert
            else "the Loughran-McDonald finance dictionary")
    return (f"Tone: {tone}, averaged over the MD&A and the earnings press release; dictionary scores from "
            f"{a.dictionary_source} (Loughran & McDonald 2011). Financials: SEC XBRL company facts; Q4 = full year − "
            "nine months (Q4 EPS from Q4 net income ÷ Q4 diluted shares). Health: five-pillar scorecard with the same "
            "thresholds for every industry, Piotroski (2000) F-Score on a trailing-twelve-month basis, red-flag screens "
            "(Beneish 1999, Altman Z″, Sloan 1996). Full method: docs/METHODOLOGY.md in the EarningsPulse repository.")


# --------------------------------------------------------------------------- HTML

HTML_TEMPLATE = Template("""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ a.company.name }} ({{ a.company.ticker }}) · {{ a.latest.fq.label }} · {{ app_name }}</title>
<style>
:root { --bg:{{ c.bg }}; --card:{{ c.card }}; --card-2:{{ c.card2 }}; --line:{{ c.line }}; --ink:{{ c.ink }}; --ink-2:{{ c.ink2 }};
        --muted:{{ c.muted }}; --accent:{{ c.accent }}; --pos:{{ c.pos }}; --neg:{{ c.neg }}; --neu:{{ c.neu }};
        --shadow:0 6px 24px rgba(12,39,56,.08); --radius:16px; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
       font:14px/1.55 -apple-system,BlinkMacSystemFont,"SF Pro Text",Inter,system-ui,"Segoe UI",sans-serif;
       -webkit-font-smoothing:antialiased; }
main { max-width:1120px; margin:0 auto; padding:24px 20px 56px; }
h1, h2, h3 { letter-spacing:-.02em; margin:0; }
h2 { font-size:19px; margin:34px 0 12px; } h3 { font-size:15px; margin:0 0 10px; }
.muted { color:var(--muted); } .small { font-size:12.5px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:var(--radius); box-shadow:var(--shadow); padding:16px 18px; min-width:0; }
.hero { display:flex; gap:18px; align-items:center; border-radius:20px; padding:22px 24px; color:#fff;
        background:linear-gradient(135deg,{{ g[0] }} 0%,{{ g[1] }} 55%,{{ g[2] }} 100%); box-shadow:var(--shadow); }
.hero .eyebrow { font-size:11.5px; letter-spacing:.09em; text-transform:uppercase; opacity:.75; }
.hero h1 { font-size:27px; margin:3px 0 4px; }
.hero .meta { color:rgba(255,255,255,.82); font-size:13.5px; }
.hero .right { margin-left:auto; text-align:right; display:flex; flex-direction:column; align-items:flex-end; gap:8px; }
.pill { display:inline-flex; align-items:center; gap:6px; padding:4px 11px; border-radius:999px; font-weight:650; font-size:12.5px; }
.pill.up { background:rgba(21,128,61,.12); color:var(--pos); } .pill.down { background:rgba(194,65,12,.12); color:var(--neg); }
.pill.flat { background:rgba(135,150,163,.16); color:var(--ink-2); }
.hero .pill { background:rgba(255,255,255,.16); color:#fff; }
.kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:12px; margin-top:16px; }
.kpi .n { color:var(--muted); font-size:12.5px; } .kpi .v { font-size:24px; font-weight:700; letter-spacing:-.02em; font-variant-numeric:tabular-nums; }
.kpi .d { display:inline-block; margin-top:4px; font-size:12px; font-weight:600; padding:2px 8px; border-radius:999px; }
.d.up { background:rgba(21,128,61,.10); color:var(--pos); } .d.down { background:rgba(194,65,12,.10); color:var(--neg); } .d.flat { background:var(--card-2); color:var(--muted); }
.tag { font-size:11px; font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:var(--accent); }
.brief { border:1px solid rgba(15,124,134,.35); margin-top:16px; }
.brief .head { font-size:18px; font-weight:650; margin:4px 0 8px; }
ul.list { list-style:none; margin:0; padding:0; display:flex; flex-direction:column; gap:8px; }
ul.list li { display:grid; grid-template-columns:22px 1fr; gap:10px; align-items:start; }
.dot { display:inline-grid; place-items:center; width:22px; height:22px; border-radius:7px; font-size:11px; font-weight:700; }
.dot.positive { background:rgba(21,128,61,.12); color:var(--pos); } .dot.negative { background:rgba(194,65,12,.12); color:var(--neg); }
.dot.neutral, .dot.watch { background:var(--card-2); color:var(--muted); }
.area { color:var(--muted); font-size:11px; font-weight:700; letter-spacing:.06em; text-transform:uppercase; margin-right:6px; }
.grid2 { display:grid; grid-template-columns:repeat(auto-fit,minmax(460px,1fr)); gap:14px; }
.grid3 { display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:14px; }
.flag .row { display:flex; justify-content:space-between; align-items:center; gap:8px; }
.flag .v { font-size:22px; font-weight:700; font-variant-numeric:tabular-nums; }
table { border-collapse:collapse; width:100%; font-size:13.5px; font-variant-numeric:tabular-nums; }
th, td { text-align:left; padding:7px 8px; border-bottom:1px solid var(--line); vertical-align:top; }
th { color:var(--muted); font-weight:600; font-size:12.5px; }
td.num, th.num { text-align:right; }
.bar { display:inline-block; height:6px; border-radius:3px; background:var(--accent); vertical-align:middle; margin-right:8px; }
.quote { color:var(--ink-2); }
a { color:var(--accent); }
details.howto { margin:6px 2px 0; font-size:13px; color:var(--ink-2); }
details.howto summary { cursor:pointer; color:var(--accent); font-weight:600; }
details.howto p { margin:6px 0; }
.gloss { display:grid; grid-template-columns:repeat(auto-fill,minmax(300px,1fr)); gap:10px; }
.gloss b { display:block; color:var(--ink); margin-bottom:2px; }
.foot { margin-top:30px; color:var(--muted); font-size:12.5px; }
.check { color:var(--pos); font-weight:600; font-size:12.5px; }
@media (max-width:620px) { .grid2 { grid-template-columns:1fr; } .hero { flex-wrap:wrap; } .hero .right { margin-left:0; align-items:flex-start; } }
@media print {
  body { background:#fff; } main { max-width:none; padding:0; }
  .card, .hero, tr, .kpi { break-inside:avoid; box-shadow:none; }
  h2 { break-after:avoid; } details.howto { display:none; }
  .hero { -webkit-print-color-adjust:exact; print-color-adjust:exact; }
}
</style></head><body><main>

<header class="hero">
  {{ logo }}
  <div>
    <div class="eyebrow">{{ app_name }} report · {{ tagline }}</div>
    <h1>{{ a.company.name }} <span style="opacity:.7;font-weight:500">{{ a.company.ticker }}</span></h1>
    <div class="meta">{{ a.latest.fq.label }} · {{ a.latest.filing.form }} filed {{ a.latest.filing.filing_date }} · quarter ended {{ a.latest.period_end }}</div>
  </div>
  <div class="right">
    <span class="pill">{{ verdict[0] }}</span>
    <span class="meta small">Generated {{ a.generated_at }} · EarningsPulse {{ version }}</span>
  </div>
</header>

<section class="kpis">{% for k in kpis %}<div class="card kpi"><div class="n">{{ k.name }}</div><div class="v">{{ k.value }}</div>
{% if k.delta %}<span class="d {{ trend(k.delta) }}">{{ k.delta }}</span>{% endif %}</div>{% endfor %}</section>

{% if brief and brief.points %}<section class="card brief">
  <span class="tag">✦ In brief</span>
  {% if brief.headline %}<div class="head">{{ brief.headline }}</div>{% endif %}
  <ul class="list">{% for p in brief.points %}<li><span class="dot {{ p.signal }}">{{ marks.get(p.signal, "●") }}</span>
  <span>{{ p.text }}{% if p.sources %} <span class="muted small">· {{ p.sources|join(", ") }}</span>{% endif %}</span></li>{% endfor %}</ul>
  <p class="small" style="margin:10px 0 0"><span class="check">✓ Every number checked against the filing</span>
  <span class="muted"> · Written by {{ brief.meta.label }} · AI can make mistakes; the sections below show the evidence.</span></p>
</section>{% endif %}

<h2>What changed</h2>
<section class="card">
  <p style="margin:0 0 12px"><span class="pill {{ verdict_trend }}">{{ verdict[0] }}</span> <span class="muted">{{ verdict[1] }}</span></p>
  <ul class="list">{% for i in insights %}<li><span class="dot {{ i.signal }}">{{ marks[i.signal] }}</span>
  <span><span class="area">{{ i.area }}</span>{{ i.text }}</span></li>{% endfor %}</ul>
</section>

{% if flags %}<h2>Red flags</h2>
<section class="grid3">{% for f in flags %}<div class="card flag">
  <div class="row"><b>{{ f.name }}</b>{% if f.available %}<span class="pill {{ 'down' if f.flag else 'up' }}">{{ 'Flagged' if f.flag else 'Clear' }}</span>{% endif %}</div>
  <div class="muted small">{{ f.method }} · {{ f.rule }}</div>
  {% if f.available %}<div class="v">{{ f.value }}</div>{% endif %}
  <div class="small">{{ f.summary }}</div>
</div>{% endfor %}</section>{% endif %}

<h2>Financial trends</h2>
<section class="grid2">{% for k in ["revenue","growth","margins","cash","balance"] %}<div class="card">{{ charts[k] }}{{ guides[k] }}</div>{% endfor %}</section>

<h2>Management tone</h2>
<section class="grid2">{% for k in ["tone","tone_sources","lm_mdna","risk_length"] %}<div class="card">{{ charts[k] }}{{ guides[k] }}</div>{% endfor %}</section>
<section class="card" style="margin-top:14px">
<h3>The sentences behind the tone · {{ a.latest.fq.label }}</h3>
<table><tr><th>Document</th><th>Most positive</th><th>Most negative</th></tr>
{% for sec, d in a.latest.docs.items() if sec != "risk" %}<tr><td><b>{{ sections[sec] }}</b></td>
<td class="quote">{% for s in d.top_positive[:2] %}“{{ s.text }}”<br>{% endfor %}</td>
<td class="quote">{% for s in d.top_negative[:2] %}“{{ s.text }}”<br>{% endfor %}</td></tr>{% endfor %}</table>
</section>

<h2>Financial health</h2>
<section class="grid2">{% for k in ["gauge","pillars","fscore","health"] %}<div class="card">{{ charts[k] }}{{ guides[k] }}</div>{% endfor %}</section>
<section class="grid2" style="margin-top:14px">
<div class="card"><h3>Scorecard metrics · {{ a.latest.fq.label }}</h3>
<table><tr><th>Metric</th><th class="num">Value</th><th>Score (0–100)</th></tr>
{% for key, label in metric_labels.items() %}{% set sc = health.metric_scores.get(key) %}<tr><td>{{ label }}</td><td class="num">{{ metric_value(key, health.metrics.get(key)) }}</td>
<td>{% if sc is not none %}<span class="bar" style="width:{{ (sc * 0.6)|round(0) }}px"></span>{{ "%.0f"|format(sc) }}{% else %}<span class="muted">n/a</span>{% endif %}</td></tr>{% endfor %}</table>
<p class="muted small">The same thresholds apply to every industry, so compare companies within their sector.</p></div>
{% if fscore %}<div class="card"><h3>Piotroski F-Score · {{ fscore.score }}/{{ fscore.available }}</h3>
<table>{% for s in fscore.signals %}<tr><td>{{ s.signal }}</td><td class="muted small">{{ s.group }}</td>
<td>{% if s["pass"] %}<span class="pill up">Yes</span>{% elif s["pass"] is none %}<span class="muted">n/a</span>{% else %}<span class="pill down">No</span>{% endif %}</td></tr>{% endfor %}</table></div>{% endif %}
</section>

{% if insiders %}<h2>Insider trades · last {{ insiders.days }} days</h2>
<section class="card">
<p style="margin:0 0 10px">{% if insiders.buys.count %}<b>{{ insiders.buys.count }} open-market purchase{{ 's' if insiders.buys.count != 1 }}</b> ({{ money(insiders.buys.value) }}) · {% else %}<b>No open-market purchases</b> · {% endif %}
{{ insiders.sells.count }} sale{{ 's' if insiders.sells.count != 1 }} ({{ money(insiders.sells.value) }}){% if insiders.planned_share is not none %}, {{ "%.0f"|format(insiders.planned_share * 100) }}% under pre-arranged 10b5-1 plans{% endif %}.</p>
{% if insiders.trades %}<table><tr><th>Date</th><th>Person</th><th>Role</th><th>Trade</th><th class="num">Shares</th><th class="num">Value</th></tr>
{% for t in insiders.trades %}<tr><td>{{ t.date }}</td><td>{{ t.owner }}</td><td class="muted">{{ t.role }}</td>
<td>{{ 'Purchase' if t.kind == 'buy' else 'Sale' }}{% if t.planned %} <span class="muted small">(planned)</span>{% endif %}</td>
<td class="num">{{ "{:,.0f}".format(t.shares or 0) }}</td><td class="num">{{ money(t.value) }}</td></tr>{% endfor %}</table>{% endif %}
</section>{% endif %}

<h2>Quarter by quarter</h2>
<section class="card" style="overflow-x:auto">{{ table_html }}</section>

<h2>Sources</h2>
<section class="card"><p class="muted small" style="margin-top:0">Every figure comes from these filings.</p>
<table>{% for s in sources %}<tr><td>{{ s.what }}</td><td><a href="{{ s.url }}">{{ s.url }}</a></td></tr>{% endfor %}</table></section>

<h2>Method</h2>
<section class="card"><p style="margin:0">{{ method }}</p>
{% if a.warnings %}<p class="muted small"><b>Data notes:</b> {{ a.warnings|join("; ") }}</p>{% endif %}</section>

<h2>Glossary</h2>
<section class="gloss">{% for t, d in glossary.items() %}<div class="card small"><b>{{ t }}</b>{{ d }}</div>{% endfor %}</section>

<p class="foot">{{ disclaimer }} Made with {{ app_name }} {{ version }}.</p>
</main>
<script>
// Charts are drawn while the page is still loading; refit them once the grid is final.
window.addEventListener("load", function () {
  if (typeof Plotly === "undefined") return;
  document.querySelectorAll(".js-plotly-plot").forEach(function (el) { Plotly.Plots.resize(el); });
});
</script>
</body></html>""")

MARKS = {"positive": "▲", "negative": "▼", "neutral": "●", "watch": "!"}


def _guide(key: str) -> str:
    g = CHART_GUIDES.get(key)
    if not g:
        return ""
    e = html.escape
    return (f'<details class="howto"><summary>How to read this chart</summary><p><b>What it shows.</b> {e(g["what"])}</p>'
            f'<p><b>How to read it.</b> {e(g["read"])}</p><p><b>What good looks like.</b> {e(g["good"])}</p></details>')


def build_html(a: Analysis, offline: bool = True, brief: dict | None = None) -> str:
    """offline=True embeds plotly.js (~4 MB) so the file works without internet;
    offline=False loads it from a CDN (used for small snapshots committed to git).
    brief: an AI "In brief" summary to include, when one was written for this analysis."""
    figs = all_charts(a)
    rendered = {}
    first = True
    for k, fig in figs.items():
        rendered[k] = fig.to_html(full_html=False, include_plotlyjs=((True if offline else "cdn") if first else False),
                                  default_width="100%", default_height=f"{fig.layout.height or 360}px",
                                  config={"displaylogo": False, "responsive": True})
        first = False
    rows = data_table(a)
    nums = {"Revenue", "Rev YoY", "Net income", "EPS", "Gross m.", "Op. m.", "FCF", "Tone", "Health"}
    head = "".join(f'<th class="{"num" if c in nums else ""}">{html.escape(c)}</th>' for c in rows[0]) if rows else ""
    body = "".join("<tr>" + "".join(f'<td class="{"num" if c in nums else ""}">{html.escape(str(v))}</td>' for c, v in r.items())
                   + "</tr>" for r in rows)
    insights = build_insights(a)
    v = verdict(insights)
    colors = {"bg": BG, "card": CARD, "card2": CARD_2, "line": LINE, "ink": INK, "ink2": INK_2, "muted": MUTED,
              "accent": ACCENT, "pos": POS, "neg": NEG, "neu": NEU}
    return HTML_TEMPLATE.render(
        a=a, kpis=kpis(a), trend=_trend, insights=insights, verdict=v,
        verdict_trend="up" if v[0].startswith("Improv") else "down" if v[0].startswith("Deterior") else "flat",
        charts=rendered, sections=SECTIONS, health=a.latest.health or {"metrics": {}, "metric_scores": {}},
        fscore=a.latest.fscore, metric_labels=METRIC_LABELS, metric_value=metric_value, flags=red_flags(a),
        insiders=insider_summary(a), money=money, table_html=f"<table><tr>{head}</tr>{body}</table>",
        sources=a.sources(), method=method_note(a), disclaimer=DISCLAIMER, app_name=APP_NAME, tagline=TAGLINE,
        g=GRADIENT, c=colors, logo=logo_html(a.company.ticker, 60, 16), guides={k: _guide(k) for k in figs},
        glossary=GLOSSARY, brief=brief, marks=MARKS, version=__version__,
    )


# --------------------------------------------------------------------------- PDF charts (matplotlib)

def _mpl_fonts() -> str:
    from matplotlib import font_manager

    for f in FONTS.glob("Inter-*.ttf"):
        try:
            font_manager.fontManager.addfont(str(f))
        except Exception:  # noqa: BLE001 - fall back to matplotlib's own font
            return "DejaVu Sans"
    return "Inter"


def _style(ax, title: str, subtitle: str = "", value: str = ""):
    ax.set_title(title, loc="left", fontsize=10.5, color=INK, fontweight="semibold", pad=20 if subtitle else 8)
    if subtitle:
        ax.text(0, 1.035, subtitle, transform=ax.transAxes, fontsize=7.5, color=MUTED)
    if value:
        ax.text(1, 1.10, value, transform=ax.transAxes, fontsize=10.5, color=INK, fontweight="bold", ha="right")
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors=MUTED, labelsize=7, length=0)
    ax.grid(axis="y", color="#e7eef2", linewidth=0.8)
    ax.set_axisbelow(True)


def _png(fig) -> io.BytesIO:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return buf


def _smooth(xs, ys, n=24):
    """Catmull-Rom spline through the points (no SciPy needed)."""
    import numpy as np

    pts = [(x, y) for x, y in zip(xs, ys) if y == y]
    if len(pts) < 3:
        return [p[0] for p in pts], [p[1] for p in pts]
    P = np.array(pts, dtype=float)
    P = np.vstack([P[0], P, P[-1]])
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for t in np.linspace(0, 1, n, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(P[-2])
    out = np.array(out)
    return out[:, 0], out[:, 1]


def _line(ax, x, y, color, label, fill=False):
    sx, sy = _smooth(x, y)
    ax.plot(sx, sy, color=color, lw=2.2, label=label, solid_capstyle="round", zorder=3)
    if fill and len(sx):
        ax.fill_between(sx, sy, min(0, min(sy)), color=color, alpha=0.10, linewidth=0, zorder=2)
    pts = [(xi, yi) for xi, yi in zip(x, y) if yi == yi]
    if pts:
        ax.scatter([pts[-1][0]], [pts[-1][1]], s=28, color=color, edgecolor="white", linewidth=1.4, zorder=4)


def _short(lbl: str) -> str:
    return f"{lbl.split()[1]} '{lbl.split()[0][-2:]}"


def pdf_charts(a: Analysis) -> list[io.BytesIO]:
    plt.rcParams["font.family"] = _mpl_fonts()
    teal, amber, blue = SERIES
    light = "#9fd3d6"
    labels = [q.fq.label for q in a.quarters if q.fq.label in a.financials.index]
    fin = a.financials.loc[labels]
    stab = a.sentiment_table()
    st = stab.loc[[lbl for lbl in labels if lbl in stab.index]]
    ht = a.health_table()
    x = list(range(len(labels)))
    out = []

    # Revenue with the profit slice inside, as in the app
    fig, ax = plt.subplots(figsize=(7.2, 2.6))
    rev, ni = (fin["revenue"] / 1e9).tolist(), (fin["net_income"] / 1e9).tolist()
    for i in x:
        last = i == x[-1]
        ax.bar(i, rev[i], 0.58, color=teal if last else light, zorder=2)
        if ni[i] == ni[i] and ni[i] > 0:
            ax.bar(i, ni[i], 0.58, color="#0b5d65" if last else "#5fb3b8", zorder=3)
    ax.set_xticks(x, [_short(lbl) for lbl in labels])
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=light, label="Revenue"), Patch(color="#5fb3b8", label="of which net income")],
              fontsize=7, frameon=False, ncol=2, loc="upper left", bbox_to_anchor=(0, 1.0))
    _style(ax, "Revenue & net income", "US$ billions · the darker slice is net income", f"${rev[-1]:,.1f}B")
    out.append(_png(fig))

    # Margins
    fig, ax = plt.subplots(figsize=(7.2, 2.6))
    for col, name, color, fill in (("gross_margin", "Gross", teal, True), ("operating_margin", "Operating", amber, False),
                                   ("net_margin", "Net", blue, False)):
        _line(ax, x, (fin[col] * 100).tolist(), color, name, fill)
    ax.set_xticks(x, [_short(lbl) for lbl in labels])
    lo = min(0, float((fin[["gross_margin", "operating_margin", "net_margin"]] * 100).min().min()))
    ax.set_ylim(lo, None)
    ax.legend(fontsize=7, frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.12))
    gm = _f(fin["gross_margin"].iloc[-1])
    _style(ax, "Margins", "share of revenue kept at each level, %", f"{gm:.1%} gross" if gm is not None else "")
    out.append(_png(fig))

    # Tone: diverging bars, latest quarter solid
    fig, ax = plt.subplots(figsize=(7.2, 2.4))
    tone = st["tone_index"].astype(float).tolist()
    for i, v in enumerate(tone):
        if v != v:
            continue
        base = teal if v >= 0 else NEG
        ax.bar(i, v, 0.42, color=base, alpha=1.0 if i == len(tone) - 1 else 0.45, zorder=2)
    ax.axhline(0, color="#c7d3da", lw=0.9, zorder=1)
    span = max(0.1, max((abs(v) for v in tone if v == v), default=0.1) * 1.3)
    ax.set_ylim(-span, span)
    ax.set_xticks(range(len(tone)), [_short(lbl) for lbl in st.index])
    last = next((v for v in reversed(tone) if v == v), None)
    _style(ax, "Management tone", f"{a.model_name} · MD&A + press release · −1 to +1", f"{last:+.2f}" if last is not None else "")
    out.append(_png(fig))

    # Health trend
    fig, ax = plt.subplots(figsize=(7.2, 2.4))
    if not ht.empty:
        hx = list(range(len(ht)))
        _line(ax, hx, ht["overall"].tolist(), teal, "Health score", fill=True)
        ax.set_xticks(hx, [_short(lbl) for lbl in ht.index])
        ax.set_ylim(0, 105)
        hv = _f(ht["overall"].iloc[-1])
        _style(ax, "Financial health score", "0–100", f"{hv:.0f}/100" if hv is not None else "")
    out.append(_png(fig))
    return out


# --------------------------------------------------------------------------- PDF

class _PDF(FPDF):
    def __init__(self, title: str):
        super().__init__(format="A4")
        self.title_text = title
        self.set_auto_page_break(auto=True, margin=16)
        self.set_margins(14, 14, 14)
        self.fam = "Helvetica"
        try:
            self.add_font("Inter", "", str(FONTS / "Inter-Regular.ttf"))
            self.add_font("Inter", "B", str(FONTS / "Inter-Bold.ttf"))
            self.add_font("Inter", "I", str(FONTS / "Inter-Italic.ttf"))
            self.add_font("InterSemi", "", str(FONTS / "Inter-SemiBold.ttf"))
            self.fam = "Inter"
        except Exception:  # noqa: BLE001 - a missing font file should not stop the report
            pass

    def txt(self, s: str) -> str:
        if self.fam == "Inter":
            return s
        rep = {"’": "'", "‘": "'", "“": '"', "”": '"', "—": "-", "–": "-", "…": "...", "−": "-", "″": "''",
               "•": "-", "▲": "+", "▼": "-", "●": "o", "✓": "v", "✦": "*", "·": "-"}
        for k, v in rep.items():
            s = s.replace(k, v)
        return s.encode("latin-1", "replace").decode("latin-1")

    def font(self, style: str = "", size: float = 9.5, color: str = INK):
        if style == "S":
            self.set_font("InterSemi" if self.fam == "Inter" else self.fam, "" if self.fam == "Inter" else "B", size)
        else:
            self.set_font(self.fam, style, size)
        self.set_text_color(*_hex(color))

    def footer(self):
        self.set_y(-11)
        self.font("", 7, MUTED)
        self.cell(0, 5, self.txt(f"{APP_NAME} · {self.title_text} · page {self.page_no()} · Not investment advice; "
                                 "verify against the linked filings."), align="C")


def build_pdf(a: Analysis, brief: dict | None = None) -> bytes:
    pdf = _PDF(f"{a.company.ticker} {a.latest.fq.label}")
    pdf.add_page()
    W = pdf.w - pdf.l_margin - pdf.r_margin
    L = pdf.l_margin

    def h2(t):
        if pdf.get_y() > pdf.h - 48:  # avoid orphaned headings at the page bottom
            pdf.add_page()
        pdf.ln(4)
        pdf.font("B", 13)
        pdf.cell(W, 8, pdf.txt(t), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

    def para(t, size=9.5, color=INK, style="", h=4.8):
        pdf.font(style, size, color)
        pdf.multi_cell(W, h, pdf.txt(t), new_x="LMARGIN", new_y="NEXT", align="L")

    def card(x, y, w, h, fill=CARD, line=LINE):
        pdf.set_fill_color(*_hex(fill))
        pdf.set_draw_color(*_hex(line))
        pdf.set_line_width(0.25)
        pdf.rect(x, y, w, h, style="DF", round_corners=True, corner_radius=2.6)

    def pill(x, y, text, kind):
        fg, bg = {"up": (POS, "#e3f1e8"), "down": (NEG, "#f8e6dc"), "flat": (INK_2, "#eef2f5"),
                  "hero": ("#ffffff", "#2d5a68")}[kind]
        pdf.font("S", 8, fg)
        w = pdf.get_string_width(pdf.txt(text)) + 6
        pdf.set_fill_color(*_hex(bg))
        pdf.rect(x, y, w, 5.6, style="F", round_corners=True, corner_radius=2.8)
        pdf.set_xy(x, y + 0.2)
        pdf.cell(w, 5.2, pdf.txt(text), align="C")
        return w

    # ---- header band: navy -> teal, like the app's sidebar
    band_h = 34
    steps = 60
    c0, c1, c2 = (_hex(c) for c in GRADIENT)
    for i in range(steps):
        t = i / (steps - 1)
        c = tuple(round(c0[k] + (c1[k] - c0[k]) * min(1, t * 1.8)) if t < 0.55 else
                  round(c1[k] + (c2[k] - c1[k]) * (t - 0.55) / 0.45) for k in range(3))
        pdf.set_fill_color(*c)
        pdf.rect(pdf.w * i / steps, 0, pdf.w / steps + 0.3, band_h, style="F")
    logo = logo_png(a.company.ticker)
    tx = L
    if logo:
        try:
            pdf.set_fill_color(255, 255, 255)
            pdf.rect(L, 8, 18, 18, style="F", round_corners=True, corner_radius=3.5)
            pdf.image(io.BytesIO(logo), x=L + 2, y=10, w=14, h=14, keep_aspect_ratio=True)
            tx = L + 23
        except Exception:  # noqa: BLE001 - an unreadable logo should never break the report
            tx = L
    pdf.set_xy(tx, 8)
    pdf.font("S", 7.5, "#cfe3e8")
    pdf.cell(W, 4, pdf.txt(f"{APP_NAME.upper()} REPORT · {TAGLINE.upper()}"))
    pdf.set_xy(tx, 12.5)
    pdf.font("B", 17, "#ffffff")
    pdf.cell(W - (tx - L) - 40, 8, pdf.txt(f"{a.company.name}  {a.company.ticker}"))
    pdf.set_xy(tx, 21)
    pdf.font("", 8.5, "#d8e8ec")
    pdf.cell(W, 5, pdf.txt(f"{a.latest.fq.label} · {a.latest.filing.form} filed {a.latest.filing.filing_date} · "
                           f"quarter ended {a.latest.period_end} · generated {a.generated_at}"))
    insights = build_insights(a)
    v = verdict(insights)
    pdf.font("S", 8)
    pw = pdf.get_string_width(pdf.txt(v[0])) + 6
    pill(L + W - pw, 10, v[0], "hero")
    pdf.set_y(band_h + 6)

    # ---- KPI tiles, 3 per row
    ks = kpis(a)
    gap = 3
    cw = (W - 2 * gap) / 3
    for i, k in enumerate(ks):
        x0 = L + (i % 3) * (cw + gap)
        if i % 3 == 0 and i:
            pdf.set_y(pdf.get_y() + 22 + gap)
        y0 = pdf.get_y()
        card(x0, y0, cw, 22)
        pdf.set_xy(x0 + 4, y0 + 3)
        pdf.font("", 8, MUTED)
        pdf.cell(cw - 8, 4, pdf.txt(k["name"]))
        pdf.set_xy(x0 + 4, y0 + 7.5)
        pdf.font("B", 15)
        pdf.cell(cw - 8, 7, pdf.txt(k["value"]))
        if k.get("delta"):
            pill(x0 + 4, y0 + 15, k["delta"], _trend(k["delta"]))
        pdf.set_y(y0)
    pdf.set_y(pdf.get_y() + 22 + 4)

    marks = {"positive": ("▲", POS), "negative": ("▼", NEG), "neutral": ("●", NEU), "watch": ("!", AMBER)}

    def bullet_list(items):
        for sig, text in items:
            sym, col = marks.get(sig, marks["neutral"])
            y = pdf.get_y()
            pdf.set_fill_color(*_hex("#e3f1e8" if sig == "positive" else "#f8e6dc" if sig == "negative" else "#eef2f5"))
            pdf.rect(L, y + 0.3, 4.6, 4.6, style="F", round_corners=True, corner_radius=1.3)
            pdf.set_xy(L, y + 0.4)
            pdf.font("B", 6.5, col)
            pdf.cell(4.6, 4.4, pdf.txt(sym), align="C")
            pdf.set_xy(L + 7, y)
            pdf.font("", 9)
            pdf.multi_cell(W - 7, 5, pdf.txt(text), new_x="LMARGIN", new_y="NEXT", align="L")
            pdf.ln(0.8)

    if brief and brief.get("points"):
        h2("In brief")
        if brief.get("headline"):
            para(brief["headline"], 11, style="S")
            pdf.ln(1)
        bullet_list([(p.get("signal", "neutral"), p["text"]) for p in brief["points"]])
        para(f"✓ Every number checked against the filing · written by {brief.get('meta', {}).get('label', 'AI')} · "
             "AI can make mistakes; the sections below show the evidence.", 7.5, MUTED)

    h2("What changed")
    pdf.font("S", 9.5)
    pill(L, pdf.get_y(), v[0], "up" if v[0].startswith("Improv") else "down" if v[0].startswith("Deterior") else "flat")
    pdf.set_xy(L + 45, pdf.get_y())
    pdf.font("", 8.5, MUTED)
    pdf.cell(W - 45, 5.6, pdf.txt(v[1]))
    pdf.ln(8)
    bullet_list([(i.signal, f"{i.area.upper()}  {i.text}") for i in insights])

    flags = red_flags(a)
    if flags:
        h2("Red flags")
        y0 = pdf.get_y()
        fw = (W - 2 * gap) / 3
        for j, f in enumerate(flags):
            x0 = L + j * (fw + gap)
            card(x0, y0, fw, 34)
            pdf.set_xy(x0 + 4, y0 + 3)
            pdf.font("S", 9)
            pdf.cell(fw - 8, 5, pdf.txt(f["name"]))
            pdf.set_xy(x0 + 4, y0 + 8.5)
            pdf.font("", 7, MUTED)
            pdf.multi_cell(fw - 8, 3.4, pdf.txt(f"{f['method']} · {f['rule']}"), align="L")
            pdf.set_xy(x0 + 4, y0 + 16)
            pdf.font("B", 13)
            pdf.cell(fw - 8, 6, pdf.txt(f["value"] if f["available"] else "n/a"))
            if f["available"]:
                pdf.font("B", 13)
                pill(x0 + 6 + pdf.get_string_width(pdf.txt(f["value"])), y0 + 16.3, "Flagged" if f["flag"] else "Clear",
                     "down" if f["flag"] else "up")
            pdf.set_xy(x0 + 4, y0 + 23.5)
            pdf.font("", 7, INK_2)
            pdf.multi_cell(fw - 8, 3.3, pdf.txt(f["summary"][:120]), align="L")
        pdf.set_y(y0 + 38)

    h2("Charts")
    for img in pdf_charts(a):
        if pdf.get_y() > pdf.h - 78:
            pdf.add_page()
        pdf.image(img, x=L, w=W)
        pdf.ln(3)

    h2(f"The sentences behind the tone · {a.latest.fq.label}")
    for sec, d in a.latest.docs.items():
        if sec == "risk":
            continue
        para(SECTIONS[sec], 9.5, style="S")
        for s in d.get("top_positive", [])[:2]:
            para(f"▲ “{s['text']}”", 8, INK_2, h=4.2)
        for s in d.get("top_negative", [])[:2]:
            para(f"▼ “{s['text']}”", 8, INK_2, h=4.2)
        pdf.ln(1.5)

    h2(f"Health scorecard · {a.latest.fq.label}")
    h = a.latest.health or {"metrics": {}, "metric_scores": {}}
    pdf.font("S", 8, MUTED)
    pdf.cell(W * 0.55, 6, "Metric"); pdf.cell(W * 0.2, 6, "Value", align="R"); pdf.cell(W * 0.25, 6, "   Score (0–100)", new_x="LMARGIN", new_y="NEXT")
    for key, label in METRIC_LABELS.items():
        sc = h["metric_scores"].get(key)
        if pdf.get_y() > pdf.h - pdf.b_margin - 8:  # keep each row (text and bar) on one page
            pdf.add_page()
        y = pdf.get_y()
        pdf.set_draw_color(*_hex(LINE))
        pdf.line(L, y, L + W, y)
        pdf.font("", 8.5)
        pdf.cell(W * 0.55, 6, pdf.txt(label)); pdf.cell(W * 0.2, 6, pdf.txt(metric_value(key, h["metrics"].get(key))), align="R")
        if sc is not None:
            pdf.set_fill_color(*_hex(ACCENT))
            pdf.rect(L + W * 0.78, y + 2.2, max(0.6, W * 0.14 * sc / 100), 1.8, style="F")
            pdf.set_xy(L + W * 0.94, y)
            pdf.cell(W * 0.06, 6, f"{sc:.0f}", align="R")
        else:
            pdf.set_xy(L + W * 0.94, y)
            pdf.font("", 8.5, MUTED)
            pdf.cell(W * 0.06, 6, "n/a", align="R")
        pdf.ln(6)
    para("The same thresholds apply to every industry, so compare companies within their sector.", 7.5, MUTED)
    if a.latest.fscore:
        fs = a.latest.fscore
        pdf.ln(2)
        para(f"Piotroski F-Score: {fs['score']}/{fs['available']}", 10, style="S")
        for s in fs["signals"]:
            mark = "Yes" if s["pass"] else ("No" if s["pass"] is not None else "n/a")
            para(f"{mark:<4} {s['signal']}", 8, POS if s["pass"] else (NEG if s["pass"] is not None else MUTED), h=4.4)

    ins = insider_summary(a)
    if ins:
        h2(f"Insider trades · last {ins['days']} days")
        b, s = ins["buys"], ins["sells"]
        line = (f"{b['count']} open-market purchases ({money(b.get('value'))})" if b.get("count") else "No open-market purchases")
        line += f" · {s.get('count', 0)} sales ({money(s.get('value'))})"
        if ins["planned_share"] is not None:
            line += f", {ins['planned_share']:.0%} under pre-arranged 10b5-1 plans"
        para(line + ".", 9)
        pdf.ln(1)
        for t in ins["trades"]:
            para(f"{t.get('date')} · {t.get('owner')} ({t.get('role') or 'insider'}) · "
                 f"{'Purchase' if t.get('kind') == 'buy' else 'Sale'}{' (planned)' if t.get('planned') else ''} · "
                 f"{(t.get('shares') or 0):,.0f} shares · {money(t.get('value'))}", 7.5, INK_2, h=4.2)

    h2("Quarter by quarter")
    rows = data_table(a)
    if rows:
        cols = list(rows[0])
        widths = [W * w for w in (0.12, 0.1, 0.09, 0.11, 0.07, 0.09, 0.09, 0.11, 0.1, 0.08)]
        pdf.font("S", 7.5, MUTED)
        for c, wd in zip(cols, widths):
            pdf.cell(wd, 6, c, align="L" if c == "Quarter" else "R")
        pdf.ln()
        pdf.font("", 7.8)
        for r in rows:
            if pdf.get_y() > pdf.h - pdf.b_margin - 8:
                pdf.add_page()
            pdf.set_draw_color(*_hex(LINE))
            pdf.line(L, pdf.get_y(), L + W, pdf.get_y())
            for c, wd in zip(cols, widths):
                pdf.cell(wd, 5.6, pdf.txt(str(r[c])), align="L" if c == "Quarter" else "R")
            pdf.ln()

    h2("How to read the charts")
    for gkey in ("revenue", "margins", "tone", "health"):
        g = CHART_GUIDES[gkey]
        para(g["title"], 9, style="S")
        para(f"{g['read']} {g['good']}", 8, INK_2, h=4.2)
        pdf.ln(1)

    h2("Sources")
    for src in a.sources():
        para(src["what"], 8, style="S", h=4.2)
        pdf.font("", 7, ACCENT)
        pdf.multi_cell(W, 3.8, pdf.txt(src["url"]), link=src["url"], new_x="LMARGIN", new_y="NEXT", align="L")
        pdf.ln(0.6)

    h2("Method")
    para(method_note(a), 8, INK_2, h=4.2)
    if a.warnings:
        para("Data notes: " + "; ".join(a.warnings), 8, MUTED, h=4.2)

    h2("Glossary")
    for term, definition in GLOSSARY.items():
        para(term, 8, style="S", h=4.2)
        para(definition, 7.6, INK_2, h=3.9)
        pdf.ln(0.6)
    pdf.ln(2)
    para(DISCLAIMER + f" Made with {APP_NAME} {__version__}.", 7.5, MUTED)
    return bytes(pdf.output())
