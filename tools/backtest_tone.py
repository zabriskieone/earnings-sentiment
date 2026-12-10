"""Does EarningsPulse's tone say anything about what a share price does next? A small, honest backtest.

EarningsPulse reads SEC filings, which don't include share prices, so you supply them: a CSV with columns
date, ticker, close (one row per trading day, adjusted closes), exported from any source you're allowed to use.

    python tools/backtest_tone.py --prices prices.csv AAPL MSFT NVDA KO ... [--quarters 12] [--days 63]

For every quarter of every company it takes the change in tone versus the same quarter a year earlier (the
same comparison the app shows), and the share price return from the first close after the report was filed
to `--days` trading days later (63 ≈ one quarter). It then reports:

* the rank correlation (Spearman) between tone change and the later return, with a rough 95% interval;
* the average later return of the third of quarters with the biggest tone gains vs the third with the
  biggest drops.

With few companies the result is noise: as a rule of thumb you need hundreds of company-quarters before a
correlation below about 0.1 means anything. The script says so when that's the case. It is a description of
the past, not a trading signal.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def observations(tickers: list[str], quarters: int, model: str | None) -> pd.DataFrame:
    """One row per company-quarter: ticker, filed (date), tone change vs a year earlier."""
    from earnings_sentiment.analysis import analyze

    rows = []
    for t in tickers:
        try:
            a = analyze(t, quarters, use_finbert=model != "dictionary", model_id=None if model in (None, "dictionary") else model)
        except Exception as exc:  # noqa: BLE001 - one company failing shouldn't stop the rest
            print(f"  skipped {t}: {exc}", file=sys.stderr)
            continue
        st = a.sentiment_table()
        for q in a.quarters:
            lbl, ya = q.fq.label, q.fq.year_ago().label
            if lbl in st.index and ya in st.index:
                change = st.loc[lbl, "tone_index"] - st.loc[ya, "tone_index"]
                if pd.notna(change):
                    rows.append({"ticker": t, "quarter": lbl, "filed": pd.Timestamp(q.filing.filing_date), "tone_change": float(change)})
    return pd.DataFrame(rows)


def later_returns(obs: pd.DataFrame, prices: pd.DataFrame, days: int) -> pd.DataFrame:
    """Adds `ret`: close `days` trading days after the first close after filing, over that first close, minus 1."""
    prices = prices.assign(date=pd.to_datetime(prices["date"]), ticker=prices["ticker"].str.upper()).sort_values("date")
    out = []
    for r in obs.itertuples():
        p = prices[prices["ticker"] == r.ticker]
        after = p[p["date"] > r.filed]  # the filing may come out after the close: start from the next day
        if len(after) > days:
            out.append(after["close"].iloc[days] / after["close"].iloc[0] - 1)
        else:
            out.append(float("nan"))
    return obs.assign(ret=out).dropna(subset=["ret"])


def summarise(df: pd.DataFrame) -> dict:
    """Spearman correlation (with a rough 95% interval) and the top-vs-bottom third return spread."""
    n = len(df)
    if n < 6:
        return {"n": n}
    rho = df["tone_change"].rank().corr(df["ret"].rank())
    # Fisher z interval; for Spearman the standard error is about 1.06 / sqrt(n - 3)
    z, se = math.atanh(max(min(rho, 0.999999), -0.999999)), 1.06 / math.sqrt(max(n - 3, 1))
    lo, hi = math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se)
    third = df.sort_values("tone_change")
    k = n // 3
    return {"n": n, "rho": rho, "ci": (lo, hi), "top": third["ret"].iloc[-k:].mean(), "bottom": third["ret"].iloc[:k].mean()}


def report(s: dict, days: int) -> str:
    if s["n"] < 6:
        return f"Only {s['n']} company-quarters had both a tone change and prices: not enough to say anything."
    lines = [
        f"Company-quarters: {s['n']}",
        f"Rank correlation between tone change and the next {days} trading days' return: {s['rho']:+.3f} "
        f"(95% interval {s['ci'][0]:+.2f} to {s['ci'][1]:+.2f})",
        f"Average return, biggest tone gains (top third): {s['top']:+.1%}; biggest drops (bottom third): {s['bottom']:+.1%}",
    ]
    if s["ci"][0] <= 0 <= s["ci"][1]:
        lines.append("The interval includes zero: in this sample, tone change shows no reliable link to later returns.")
    if s["n"] < 300:
        lines.append("Small sample: add more companies and quarters before reading anything into this.")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tickers", nargs="+")
    ap.add_argument("--prices", required=True, help="CSV with date, ticker, close")
    ap.add_argument("--quarters", type=int, default=12)
    ap.add_argument("--days", type=int, default=63, help="trading days after the filing (63 ≈ one quarter)")
    ap.add_argument("--model", default=None, help="tone model id, or 'dictionary' (default: your active model)")
    a = ap.parse_args()
    obs = observations([t.upper() for t in a.tickers], a.quarters, a.model)
    df = later_returns(obs, pd.read_csv(a.prices), a.days)
    sys.stdout.buffer.write((report(summarise(df), a.days) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
