"""Confirmed earnings dates (Alpha Vantage calendar), offline, and where the key may and may not go."""

import io
import json
import zipfile
from datetime import date

import pytest
from fastapi.testclient import TestClient

from earnings_sentiment import config, discover, models, server, support
from earnings_sentiment import earnings_calendar as cal
from earnings_sentiment.edgar import Company

CSV = """symbol,name,reportDate,fiscalDateEnding,estimate,currency,timeOfTheDay
AAPL,Apple Inc,2027-01-28,2026-12-31,2.41,USD,post-market
MSFT,Microsoft Corp,2027-01-27,2026-12-31,,USD,post-market
BRK.B,Berkshire Hathaway,2027-02-27,2026-12-31,5.1,USD,pre-market
OLD,Old Co,2026-01-01,2025-12-31,,USD,
"""
KEY = "ABCDEF1234567890"


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    cal._mem.update(at=0.0, by_ticker=None)


def test_parse_and_lookup():
    t = cal.parse(CSV)
    assert t["AAPL"] == {"date": "2027-01-28", "fiscal_end": "2026-12-31", "estimate": 2.41, "time": "post-market", "name": "Apple Inc"}
    assert t["MSFT"]["estimate"] is None
    cal.save_secret("alpha_vantage_key", KEY)
    cal.refresh(force=True, fetch=lambda k: CSV)
    today = date(2026, 12, 9)
    assert cal.confirmed("aapl", today)["confidence"] == "confirmed"
    assert cal.confirmed("BRK-B", today)["date"] == "2027-02-27"  # SEC writes BRK-B, the calendar BRK.B
    assert cal.confirmed("OLD", today) is None and cal.confirmed("ZZZZ", today) is None
    assert cal.status()["companies"] == 4 and cal.status()["key"] == "••••7890"


@pytest.mark.parametrize("answer, words", [
    ('{"Information": "We have detected your API key as ABC and our standard API rate limit is 25 requests per day."}', "daily limit"),
    ('{"Error Message": "the parameter apikey is invalid or missing."}', "didn't accept"),
    ("<html>oops</html>", "isn't an earnings calendar"),
])
def test_errors_are_friendly_and_leave_the_old_calendar(answer, words):
    cal.save_secret("alpha_vantage_key", KEY)
    cal.refresh(force=True, fetch=lambda k: CSV)
    with pytest.raises(cal.CalendarError, match=words):
        cal.refresh(force=True, fetch=lambda k: answer)
    assert len(cal.table()) == 4  # the previous download is kept


def test_no_key_means_no_calendar():
    assert cal.table() == {} and cal.confirmed("AAPL") is None
    with pytest.raises(cal.CalendarError):
        cal.refresh()


def test_key_never_in_settings_backup_or_diagnostics(monkeypatch):
    monkeypatch.setattr(server, "TOKEN", "t")
    monkeypatch.setattr(models, "fetch_manifest", lambda force=False: [])
    monkeypatch.setattr(cal, "download", lambda key, fetch=None: CSV)
    c, H = TestClient(server.app), {"X-EP-Token": "t"}
    assert c.put("/api/settings", json={"alpha_vantage_key": "no spaces allowed!"}, headers=H).status_code == 400
    s = c.put("/api/settings", json={"alpha_vantage_key": KEY}, headers=H).json()
    assert s["calendar"]["has_key"] and s["calendar"]["companies"] == 4 and KEY not in json.dumps(s)
    assert KEY not in (config.DATA_DIR / "settings.json").read_text() if (config.DATA_DIR / "settings.json").exists() else True
    z = zipfile.ZipFile(io.BytesIO(support.make_backup()))
    assert "secrets.json" not in z.namelist() and all(KEY not in z.read(n).decode() for n in z.namelist())
    assert KEY not in c.get("/api/diagnostics", headers=H).json()["text"]
    s = c.put("/api/settings", json={"alpha_vantage_key": ""}, headers=H).json()
    assert not s["calendar"]["has_key"] and cal.api_key() == ""


def test_discover_week_uses_confirmed_dates(monkeypatch):
    class Sec:
        def company_list(self):
            return [Company("0000320193", "AAPL", "Apple Inc."), Company("0000789019", "MSFT", "MICROSOFT CORP")]
    days = discover.expected_week(Sec(), today=date(2027, 1, 26), universe="all", confirmed=cal.parse(CSV))
    assert [d["weekday"] for d in days] == ["Mon", "Tue", "Wed", "Thu", "Fri"] and all(d["confirmed"] for d in days)
    wed = next(d for d in days if d["date"] == "2027-01-27")
    assert [c["ticker"] for c in wed["companies"]] == ["MSFT"] and wed["companies"][0]["confirmed"]
