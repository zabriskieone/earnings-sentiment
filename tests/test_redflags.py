"""Red-flag formulas, checked against the published equations by hand."""

from datetime import date

import pandas as pd
import pytest

from earnings_sentiment import redflags
from earnings_sentiment.periods import fiscal_quarter


def frame(cur: dict, prev: dict) -> tuple[pd.DataFrame, object]:
    fq = fiscal_quarter(date(2026, 9, 30), "1231")
    fq_prev = fq.year_ago()
    rows = [dict(prev, fiscal_quarter=fq_prev, label=fq_prev.label), dict(cur, fiscal_quarter=fq, label=fq.label)]
    return pd.DataFrame(rows).set_index("label", drop=False), fq


BASE = dict(revenue_ttm=1000.0, gross_profit_ttm=400.0, sga_ttm=100.0, depreciation_ttm=50.0, net_income_ttm=80.0,
            ocf_ttm=100.0, operating_income_ttm=120.0, receivables=100.0, assets_current=500.0, ppe_net=300.0,
            assets=1000.0, liabilities_current=200.0, debt_noncurrent=100.0, liabilities=500.0, equity=500.0,
            retained_earnings=200.0)


def test_beneish_unchanged_company_has_neutral_indexes():
    df, fq = frame(BASE, BASE)
    b = redflags.beneish(df, fq)
    idx = {p["key"]: p["value"] for p in b["components"]}
    assert all(idx[k] == pytest.approx(1.0) for k in ("DSRI", "GMI", "AQI", "SGI", "DEPI", "SGAI", "LVGI"))
    assert idx["TATA"] == pytest.approx(-0.02)  # (80 - 100) / 1000
    # -4.84 + (0.92+0.528+0.404+0.892+0.115-0.172-0.327) + 4.679*(-0.02)
    assert b["score"] == pytest.approx(-4.84 + 2.36 - 0.09358, abs=0.01)
    assert not b["flag"]


def test_beneish_flags_receivables_and_accruals_jump():
    cur = dict(BASE, revenue_ttm=1500.0, receivables=400.0, net_income_ttm=300.0, ocf_ttm=50.0)
    df, fq = frame(cur, BASE)
    b = redflags.beneish(df, fq)
    assert b["flag"] and b["score"] > -1.78
    warned = {p["key"] for p in b["components"] if p["warning"]}
    assert {"DSRI", "SGI", "TATA"} <= warned


def test_beneish_needs_core_inputs():
    df, fq = frame(dict(BASE, receivables=None), dict(BASE, receivables=None))
    assert redflags.beneish(df, fq)["available"] is False


def test_altman_z2_matches_formula():
    df, fq = frame(BASE, BASE)
    z = redflags.altman_z2(df, fq)
    expected = 6.56 * 0.3 + 3.26 * 0.2 + 6.72 * 0.12 + 1.05 * 1.0
    assert z["score"] == pytest.approx(expected, abs=0.01) and z["zone"] == "safe"
    weak = dict(BASE, assets_current=150.0, retained_earnings=-400.0, operating_income_ttm=-50.0, equity=-100.0, liabilities=1100.0)
    df, fq = frame(weak, BASE)
    z = redflags.altman_z2(df, fq)
    assert z["zone"] == "distress" and z["flag"]


def test_accruals_uses_average_assets():
    df, fq = frame(dict(BASE, net_income_ttm=300.0, ocf_ttm=100.0, assets=1200.0), BASE)
    a = redflags.accruals(df, fq)
    assert a["score"] == pytest.approx(200 / 1100, abs=1e-4) and a["flag"]


def test_financial_companies_are_not_scored():
    df, fq = frame(BASE, BASE)
    rf = redflags.red_flags(df, fq, sic="6021")
    assert rf["applicable"] is False and rf["count"] == 0
    rf = redflags.red_flags(df, fq, sic="3571")
    assert rf["applicable"] and rf["count"] == 0 and rf["beneish"]["available"]


def test_bank_revenue_tag_is_read():
    from earnings_sentiment.financials import METRICS
    assert "RevenuesNetOfInterestExpense" in METRICS["revenue"][1]


def test_legend_clicks_cannot_rescale_charts():
    import plotly.graph_objects as go

    from earnings_sentiment.charts import _layout
    fig = _layout(go.Figure(go.Bar(x=["a"], y=[1], name="x")), "t", "light")
    assert fig.layout.legend.itemclick is False and fig.layout.legend.itemdoubleclick is False
