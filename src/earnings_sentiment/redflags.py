"""Red-flag checks: three published screens computed from SEC XBRL data.

All three were built on annual statements. Here each uses the trailing twelve months
(TTM, the latest four quarters) against the TTM a year earlier, with balance-sheet items
at the two quarter ends, so the checks update every quarter. They are screens that point
at something worth reading in the filing, not verdicts.

* Beneish M-Score (earnings manipulation):
  Beneish, M. D. (1999). The Detection of Earnings Manipulation. Financial Analysts
  Journal 55(5), 24-36. doi:10.2469/faj.v55.n5.2296. Eight-variable model; scores above
  -1.78 resemble the manipulators in his sample.
* Altman Z''-Score (financial distress, non-manufacturer version using book values, so no
  share price is needed). Altman, E. I. (1968). Financial Ratios, Discriminant Analysis and
  the Prediction of Corporate Bankruptcy. Journal of Finance 23(4), 589-609, and his later
  Z'' model: Z'' = 6.56 X1 + 3.26 X2 + 6.72 X3 + 1.05 X4; safe > 2.6, grey 1.1-2.6,
  distress < 1.1.
* Accruals (earnings quality): Sloan, R. G. (1996). Do Stock Prices Fully Reflect
  Information in Accruals and Cash Flows about Future Earnings? The Accounting Review
  71(3), 289-315. Measured from the cash-flow statement: (net income - operating cash
  flow) / average total assets. Sloan ranks firms rather than using a cut-off; the 10%
  flag used here is EarningsPulse's rule of thumb.

None of the three applies to banks, insurers and other financial companies (SEC industry
codes 6000-6799), whose balance sheets work differently; they are reported as not
applicable there.
"""

from __future__ import annotations

import math

import pandas as pd

from .periods import FiscalQuarter

BENEISH_CUTOFF = -1.78
BENEISH = {  # coefficient, index name, plain-English meaning
    "DSRI": (0.920, "Days' sales in receivables", "Receivables growing faster than sales"),
    "GMI": (0.528, "Gross margin index", "Gross margin shrinking"),
    "AQI": (0.404, "Asset quality index", "More assets that are neither current nor equipment (e.g. capitalised costs)"),
    "SGI": (0.892, "Sales growth index", "Fast sales growth (pressure to keep it up)"),
    "DEPI": (0.115, "Depreciation index", "Depreciating assets more slowly"),
    "SGAI": (-0.172, "SG&A index", "Overheads growing faster than sales"),
    "TATA": (4.679, "Total accruals to assets", "Profit not backed by operating cash flow"),
    "LVGI": (-0.327, "Leverage index", "More debt relative to assets"),
}
BENEISH_CONST = -4.84
BENEISH_REQUIRED = ("DSRI", "SGI", "TATA")  # the heaviest-weighted indexes must be real, not assumed
Z_SAFE, Z_DISTRESS = 2.6, 1.1
ACCRUALS_FLAG = 0.10


def is_financial(sic: str | int | None) -> bool:
    try:
        return 6000 <= int(sic) <= 6799
    except (TypeError, ValueError):
        return False


def _f(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or math.isinf(v) else v


def _div(a, b) -> float | None:
    a, b = _f(a), _f(b)
    return a / b if a is not None and b not in (None, 0) else None


def _rows(df: pd.DataFrame, fq: FiscalQuarter):
    rows = {r["fiscal_quarter"]: r for _, r in df.iterrows()}
    return rows.get(fq), rows.get(fq.year_ago())


def beneish(df: pd.DataFrame, fq: FiscalQuarter) -> dict | None:
    cur, prev = _rows(df, fq)
    if cur is None or prev is None:
        return None
    g = lambda r, c: _f(r.get(c))  # noqa: E731
    sales, sales_p = g(cur, "revenue_ttm"), g(prev, "revenue_ttm")
    gm, gm_p = _div(g(cur, "gross_profit_ttm"), sales), _div(g(prev, "gross_profit_ttm"), sales_p)
    ta, ta_p = g(cur, "assets"), g(prev, "assets")

    def aq(r, total):
        ca, ppe = g(r, "assets_current"), g(r, "ppe_net")
        return None if None in (ca, ppe) or not total else 1 - (ca + ppe) / total

    def dep_rate(r):
        d, ppe = g(r, "depreciation_ttm"), g(r, "ppe_net")
        return _div(d, (d or 0) + (ppe or 0)) if d is not None and ppe is not None else None

    def lev(r, total):
        cl, ltd = g(r, "liabilities_current"), g(r, "debt_noncurrent")
        return _div((cl or 0) + (ltd or 0), total) if cl is not None else None

    ni, cfo = g(cur, "net_income_ttm"), g(cur, "ocf_ttm")
    idx = {
        "DSRI": _div(_div(g(cur, "receivables"), sales), _div(g(prev, "receivables"), sales_p)),
        "GMI": _div(gm_p, gm) if gm and gm_p and gm > 0 and gm_p > 0 else None,
        "AQI": _div(aq(cur, ta), aq(prev, ta_p)),
        "SGI": _div(sales, sales_p),
        "DEPI": _div(dep_rate(prev), dep_rate(cur)),
        "SGAI": _div(_div(g(cur, "sga_ttm"), sales), _div(g(prev, "sga_ttm"), sales_p)),
        "TATA": _div(ni - cfo, ta) if ni is not None and cfo is not None else None,
        "LVGI": _div(lev(cur, ta), lev(prev, ta_p)),
    }
    if any(idx[k] is None for k in BENEISH_REQUIRED):
        return {"available": False, "reason": "Receivables, sales or cash-flow figures are missing in the SEC data."}
    parts, m = [], BENEISH_CONST
    for k, (coef, name, meaning) in BENEISH.items():
        val, assumed = idx[k], idx[k] is None
        if assumed:
            val = 0.0 if k == "TATA" else 1.0  # neutral value (no change) when a figure is missing
        m += coef * val
        parts.append({"key": k, "name": name, "meaning": meaning, "value": round(val, 3), "assumed": assumed,
                      "contribution": round(coef * val, 3),
                      "warning": (not assumed) and ((k == "TATA" and val > 0.05) or (k not in ("TATA", "SGAI", "LVGI") and val > 1.2))})
    assumed = [p["key"] for p in parts if p["assumed"]]
    if len(assumed) > 3:
        return {"available": False, "reason": f"Too many inputs missing in the SEC data ({', '.join(assumed)})."}
    flag = m > BENEISH_CUTOFF
    return {"available": True, "score": round(m, 2), "cutoff": BENEISH_CUTOFF, "flag": flag, "components": parts,
            "assumed": assumed,
            "summary": ("Resembles companies that manipulated earnings in Beneish's study" if flag
                        else "No sign of the patterns linked to earnings manipulation")}


def altman_z2(df: pd.DataFrame, fq: FiscalQuarter) -> dict | None:
    cur, _ = _rows(df, fq)
    if cur is None:
        return None
    g = lambda c: _f(cur.get(c))  # noqa: E731
    ta, tl, eq = g("assets"), g("liabilities"), g("equity")
    ca, cl, re_, ebit = g("assets_current"), g("liabilities_current"), g("retained_earnings"), g("operating_income_ttm")
    if not ta or None in (ca, cl, ebit, eq) or not tl:
        return {"available": False, "reason": "Current assets/liabilities, total liabilities or operating income are missing in the SEC data."}
    x = {
        "X1": ((ca - cl) / ta, 6.56, "Working capital / total assets", "Short-term cushion"),
        "X2": ((re_ or 0) / ta, 3.26, "Retained earnings / total assets", "Profits built up over the years"),
        "X3": (ebit / ta, 6.72, "Operating income (TTM) / total assets", "How productively assets earn"),
        "X4": (eq / tl, 1.05, "Book equity / total liabilities", "Owners' stake vs what is owed"),
    }
    z = sum(v * c for v, c, _, _ in x.values())
    zone = "safe" if z > Z_SAFE else "distress" if z < Z_DISTRESS else "grey"
    return {"available": True, "score": round(z, 2), "zone": zone, "flag": zone == "distress",
            "safe": Z_SAFE, "distress": Z_DISTRESS, "retained_earnings_missing": re_ is None,
            "components": [{"key": k, "name": n, "meaning": mn, "value": round(v, 3), "contribution": round(v * c, 3)}
                           for k, (v, c, n, mn) in x.items()],
            "summary": {"safe": "Safe zone: financial distress looks unlikely",
                        "grey": "Grey zone: some strain; worth watching",
                        "distress": "Distress zone: resembles companies that later failed"}[zone]}


def accruals(df: pd.DataFrame, fq: FiscalQuarter) -> dict | None:
    cur, prev = _rows(df, fq)
    if cur is None:
        return None
    ni, cfo = _f(cur.get("net_income_ttm")), _f(cur.get("ocf_ttm"))
    ta = _f(cur.get("assets"))
    ta_p = _f(prev.get("assets")) if prev is not None else None
    avg = (ta + ta_p) / 2 if ta and ta_p else ta
    if ni is None or cfo is None or not avg:
        return {"available": False, "reason": "Net income or operating cash flow (TTM) is missing in the SEC data."}
    r = (ni - cfo) / avg
    flag = r > ACCRUALS_FLAG
    return {"available": True, "score": round(r, 4), "flag": flag, "threshold": ACCRUALS_FLAG,
            "net_income_ttm": ni, "ocf_ttm": cfo,
            "summary": ("Profit is well ahead of cash: accruals above 10% of assets" if flag
                        else "Profit is backed by operating cash flow" if r <= 0
                        else "Profit is mostly backed by operating cash flow")}


def red_flags(df: pd.DataFrame, fq: FiscalQuarter, sic: str | None = None) -> dict:
    if is_financial(sic):
        why = "Not applicable to banks, insurers and other financial companies, whose balance sheets work differently."
        na = {"available": False, "reason": why}
        return {"applicable": False, "reason": why, "beneish": na, "altman": na, "accruals": na, "count": 0, "flags": []}
    out = {"applicable": True, "beneish": beneish(df, fq), "altman": altman_z2(df, fq), "accruals": accruals(df, fq)}
    names = {"beneish": "Earnings manipulation (Beneish)", "altman": "Financial distress (Altman Z″)",
             "accruals": "Low earnings quality (accruals)"}
    out["flags"] = [names[k] for k in names if (out[k] or {}).get("flag")]
    out["count"] = len(out["flags"])
    return out
