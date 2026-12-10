"""The tone backtest's statistics, on made-up data (no network, no prices needed)."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

spec = importlib.util.spec_from_file_location("backtest", Path(__file__).resolve().parents[1] / "tools" / "backtest_tone.py")
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)


def test_later_return_starts_the_day_after_filing():
    prices = pd.DataFrame({"date": pd.date_range("2026-01-01", periods=10).astype(str), "ticker": "aapl",
                           "close": [100, 110, 120, 130, 140, 150, 160, 170, 180, 190]})
    obs = pd.DataFrame({"ticker": ["AAPL"], "quarter": ["Q1"], "filed": [pd.Timestamp("2026-01-02")], "tone_change": [0.1]})
    out = bt.later_returns(obs, prices, days=2)
    assert abs(out["ret"].iloc[0] - (140 / 120 - 1)) < 1e-9  # from the 3rd's close to two trading days later


def test_summary_finds_a_real_link_and_admits_noise():
    rng = np.random.default_rng(0)
    tone = rng.normal(size=400)
    strong = bt.summarise(pd.DataFrame({"tone_change": tone, "ret": 0.5 * tone + rng.normal(size=400)}))
    assert strong["rho"] > 0.3 and strong["ci"][0] > 0 and strong["top"] > strong["bottom"]
    noise = bt.summarise(pd.DataFrame({"tone_change": tone[:40], "ret": rng.normal(size=40)}))
    text = bt.report(noise, 63)
    assert "Small sample" in text
    assert "Only 3" in bt.report(bt.summarise(pd.DataFrame({"tone_change": [1, 2, 3], "ret": [0, 0, 0]})), 63)
