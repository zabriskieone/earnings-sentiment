"""Watchlist alerts, offline: a fake SEC filing list stands in for EDGAR."""

from datetime import date, timedelta

import pytest

from earnings_sentiment import config, watchlist
from earnings_sentiment.edgar import Company


def _block(rows):
    keys = ("form", "accessionNumber", "filingDate", "reportDate", "primaryDocument", "items")
    return {"filings": {"recent": {k: [r[i] for r in rows] for i, k in enumerate(keys)}}}


class FakeClient:
    def __init__(self):
        d = (date.today() - timedelta(days=20)).isoformat()
        self.rows = [("10-Q", "0001-1", d, d, "q.htm", ""), ("8-K", "0001-2", d, "", "e.htm", "2.02,9.01"),
                     ("8-K", "0001-3", d, "", "o.htm", "5.07")]
        self.calls = 0

    def lookup(self, ticker):
        return Company("0000320193", ticker.upper(), "Apple Inc.")

    def get_json(self, url, ttl_hours=None):
        self.calls += 1
        return _block(self.rows)


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)


def test_adding_remembers_existing_filings_without_alerting():
    c = FakeClient()
    item = watchlist.add(c, "aapl")
    assert item["ticker"] == "AAPL" and item["last_filing"]["form"] == "10-Q"
    assert set(item["seen"]) == {"0001-1", "0001-2", "0001-3"}  # news 8-Ks are remembered too
    assert watchlist.check(c) == [] and watchlist.alerts() == []


def test_new_report_and_results_alert_and_trigger_analysis():
    c = FakeClient()
    watchlist.add(c, "AAPL")
    today = date.today().isoformat()
    c.rows = [("10-K", "0001-9", today, today, "k.htm", ""), ("8-K", "0001-8", today, "", "r.htm", "2.02")] + c.rows
    started = []
    new = watchlist.check(c, on_report=lambda item: started.append(item["ticker"]) or "job123")
    assert started == ["AAPL"]
    kinds = {a["form"]: a for a in new}
    assert kinds["10-K"]["kind"] == "report" and kinds["10-K"]["job_id"] == "job123"
    assert kinds["8-K"]["kind"] == "results" and kinds["8-K"]["job_id"] is None
    assert len(watchlist.alerts()) == 2 and not any(a["read"] for a in watchlist.alerts())
    assert watchlist.check(c) == []  # nothing new the second time
    watchlist.mark_read()
    assert all(a["read"] for a in watchlist.alerts())
    assert watchlist.load()[0]["last_filing"]["form"] == "10-K"


def test_old_filings_never_alert_and_remove_works():
    c = FakeClient()
    watchlist.add(c, "AAPL")
    old = (date.today() - timedelta(days=400)).isoformat()
    c.rows = [("10-Q", "0000-1", old, old, "x.htm", "")] + c.rows
    assert watchlist.check(c) == []
    watchlist.remove("aapl")
    assert watchlist.load() == []


def test_results_alert_carries_early_press_tone_and_survives_errors():
    c = FakeClient()
    watchlist.add(c, "AAPL")
    today = date.today().isoformat()
    c.rows = [("8-K", "0001-7", today, "", "r.htm", "2.02")] + c.rows
    seen = []
    tone = {"tone": 0.3, "previous": 0.2, "change": 0.1, "direction": "up"}
    new = watchlist.check(c, on_results=lambda item, f: seen.append(f.accession) or tone)
    assert seen == ["0001-7"] and new[0]["press_tone"] == tone

    c.rows = [("8-K", "0001-6", today, "", "s.htm", "2.02")] + c.rows

    def boom(item, f):
        raise RuntimeError("model missing")
    new = watchlist.check(c, on_results=boom)
    assert len(new) == 1 and new[0]["press_tone"] is None  # the alert still arrives


def test_other_8ks_are_news_alerts_with_plain_titles():
    c = FakeClient()
    watchlist.add(c, "AAPL")
    today = date.today().isoformat()
    c.rows = [("8-K", "0001-5", today, "", "n.htm", "5.02,9.01")] + c.rows
    new = watchlist.check(c, on_results=lambda item, f: pytest.fail("news is not a results release"))
    assert len(new) == 1 and new[0]["kind"] == "news"
    assert new[0]["title"] == "Director or officer change" and new[0]["items"] == [{"code": "5.02", "label": "Director or officer change"}]
    assert watchlist.load()[0]["last_filing"]["form"] == "10-Q"  # news doesn't replace the latest report


def test_upgrade_from_07_does_not_flood_old_news():
    c = FakeClient()
    item = watchlist.add(c, "AAPL")
    item["seen"], item["news_v8"] = ["0001-1", "0001-2"], False  # how 0.7 stored it: no news 8-Ks
    watchlist._save_item(item)
    assert watchlist.check(c) == []
    assert "0001-3" in watchlist.load()[0]["seen"] and watchlist.load()[0]["news_v8"] is True


def test_add_alert_puts_newest_first():
    watchlist.add_alert({"kind": "flag", "ticker": "AAPL"})
    watchlist.add_alert({"kind": "flag", "ticker": "MSFT"})
    a = watchlist.alerts()
    assert [x["ticker"] for x in a] == ["MSFT", "AAPL"] and not a[0]["read"] and a[0]["id"]
