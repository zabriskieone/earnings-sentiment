"""Company news, expected report dates, Discover rankings and the Today summary, offline."""

from datetime import date

from earnings_sentiment import discover, news, today
from earnings_sentiment.edgar import Company, Filing


def f(form, d, items=""):
    return Filing(form, f"acc-{d}-{form}", date.fromisoformat(d), None, "x.htm", items, "0000000001")


def test_8k_items_get_plain_titles_and_importance():
    d = news.describe("2.02,9.01")
    assert d["title"] == "Results announced" and d["results"] and not d["important"]
    assert d["items"] == [{"code": "2.02", "label": "Results announced"}]  # 9.01 (exhibits) is never shown
    d = news.describe("5.02,4.02,9.01")  # a restatement outranks a leadership change
    assert d["title"] == "Past financial statements can't be relied on" and d["important"]
    assert news.describe("")["title"] == "Company announcement"


def test_press_headline_skips_boilerplate():
    text = "Exhibit 99.1\nFOR IMMEDIATE RELEASE\nNovember 17, 2026\nNVIDIA Announces Financial Results for Third Quarter Fiscal 2027\nRecord revenue"
    assert news.press_headline(text) == "NVIDIA Announces Financial Results for Third Quarter Fiscal 2027"
    assert news.press_headline("short\nlines\nonly") is None


def test_expected_results_follows_last_years_calendar():
    fs = [f("8-K", d, "2.02") for d in ("2025-02-26", "2025-05-28", "2025-08-27", "2025-11-19",
                                         "2026-02-25", "2026-05-27", "2026-08-26", "2026-11-17")]
    e = news.expected_results(fs, today=date(2026, 12, 8))
    assert e["date"] == "2027-02-24" and e["from"] == "2025-02-26" and e["confidence"] == "high"
    # no results 8-Ks: falls back to report dates
    e = news.expected_results([f("10-Q", "2025-12-10"), f("10-Q", "2026-09-09")], today=date(2026, 12, 1))
    assert e["date"] == "2026-12-09" and e["basis"] == "quarterly or annual report"
    assert news.expected_results([], today=date(2026, 12, 1)) is None


def test_latest_quarter_waits_for_reports():
    assert discover.latest_quarter(date(2026, 12, 8)) == (2026, 3)
    assert discover.latest_quarter(date(2026, 2, 10)) == (2025, 3)  # Q4 reports aren't in until spring
    assert discover.latest_quarter(date(2026, 3, 1)) == (2025, 4)
    assert discover.quarter_label(2026, 3) == "Jul–Sep 2026"


class FakeSec:
    FR = {
        ("Revenues", "CY2026Q3"): {1: 300e6, 2: 1000e6, 3: 40e6, 4: 500e6},
        ("Revenues", "CY2025Q3"): {1: 100e6, 2: 900e6, 3: 10e6, 4: 500e6},
        ("GrossProfit", "CY2026Q3"): {1: 150e6, 2: 400e6},
        ("GrossProfit", "CY2025Q3"): {1: 40e6, 2: 400e6},
        ("NetIncomeLoss", "CY2026Q3"): {1: 60e6, 2: 200e6, 4: 50e6},
        ("NetIncomeLoss", "CY2025Q3"): {1: 1e6, 2: 100e6, 4: 25e6},
    }

    def get_json(self, url, ttl_hours=None):
        tag, per = url.split("/us-gaap/")[1].split("/USD/")
        rows = self.FR.get((tag, per.replace(".json", "")), {})
        return {"data": [{"cik": c, "val": v} for c, v in rows.items()]}

    def company_list(self):
        return [Company(str(i).zfill(10), t, n) for i, t, n in ((1, "AAA", "Alpha"), (2, "BBB", "Beta"),
                                                                 (3, "CCC", "Tiny"), (4, "DDD", "Delta"))]


def test_leaders_rank_and_skip_tiny_bases():
    r = discover.leaders(FakeSec(), "growth", "all", today=date(2026, 12, 8))
    assert [i["ticker"] for i in r["items"]] == ["AAA", "BBB", "DDD"]  # CCC had under $50M a year ago
    assert abs(r["items"][0]["value"] - 2.0) < 1e-9 and r["period"] == "Jul–Sep 2026"
    m = discover.leaders(FakeSec(), "margin", "all", today=date(2026, 12, 8))
    assert m["items"][0]["ticker"] == "AAA" and abs(m["items"][0]["value"] - (0.5 - 0.4)) < 1e-9
    p = discover.leaders(FakeSec(), "profit", "all", today=date(2026, 12, 8))
    assert [i["ticker"] for i in p["items"]] == ["BBB", "DDD"]  # AAA's $1M year-ago profit is too small a base


def test_current_feed_parsing():
    xml = ('<feed><entry><title>8-K - ACME CORP (0000000002) (Filer)</title><link rel="alternate" href="https://x/i.htm"/>'
           '<summary type="html"> &lt;b&gt;Filed:&lt;/b&gt; 2026-12-08 &lt;br&gt;Item 2.02: Results &lt;br&gt;Item 9.01: Ex</summary>'
           '<updated>2026-12-08T16:05:00-05:00</updated></entry></feed>')
    r = discover._parse_current(xml)
    assert r == [{"form": "8-K", "company": "ACME CORP", "cik": 2, "url": "https://x/i.htm",
                  "time": "2026-12-08T16:05:00-05:00", "items": "2.02 9.01"}]


def test_today_sentences_and_headline():
    assert today.sentence({"revenue_yoy": 1.059, "health_change": -10, "red_flags": 2}) == \
        "Sales up 106% in a year, but health slipped 10 points and it has two red flags."
    assert today.sentence({"revenue_yoy": 0.117, "health_change": 7, "red_flags": 0}) == \
        "Sales up 12% in a year, health up 7 points and no red flags."
    assert today.sentence({}) is None
    cs = [{"verdict": "Stable / mixed"}, {"verdict": "Improving"}, {"verdict": "Improving"}, {"verdict": "Stable / mixed"}]
    assert today.headline(cs) == "Two of your four companies are improving."
    assert today.headline([{"verdict": "Deteriorating"}]) == "Your company is getting worse."
    assert today.headline([]) is None
    assert today.short_name("COCA COLA CO") == "Coca Cola" and today.short_name("NVIDIA CORP") == "NVIDIA"
    p = today.pulse([{"health": 85, "verdict": "Stable / mixed", "red_flags": 2}, {"health": 81, "verdict": "Improving", "red_flags": 0}])
    assert p["average_health"] == 83 and p["improving"] == 1 and p["red_flags"] == 2 and p["flagged_companies"] == 1


def test_press_headline_skips_statement_sentences():
    from earnings_sentiment.news import press_headline
    text = ("Microsoft Corporation\nWe believe AI should be as empowering as it is powerful, and we're committed to designing "
            "and deploying AI responsibly.\nMicrosoft Announces Responsible AI Transparency Report\nREDMOND, Wash.")
    assert press_headline(text) == "Microsoft Announces Responsible AI Transparency Report"
    assert press_headline("Apple reports fourth quarter results\nCUPERTINO") == "Apple reports fourth quarter results"
    assert press_headline("AMAZON.COM ANNOUNCES THIRD QUARTER RESULTS") == "AMAZON.COM ANNOUNCES THIRD QUARTER RESULTS"
