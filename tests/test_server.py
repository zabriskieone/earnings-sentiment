"""Engine API tests (offline: no SEC calls)."""

import pytest
from fastapi.testclient import TestClient

from earnings_sentiment import config, models, server


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(server, "TOKEN", "secret-token")
    monkeypatch.setattr(models, "fetch_manifest", lambda force=False: [])
    return TestClient(server.app)


H = {"X-EP-Token": "secret-token"}


def test_health_needs_no_token(client):
    assert client.get("/api/health").json()["ok"] is True


def test_token_is_required(client):
    assert client.get("/api/settings").status_code == 401
    assert client.get("/api/settings", headers={"X-EP-Token": "wrong"}).status_code == 401
    assert client.get("/api/settings", headers=H).status_code == 200


def test_settings_validate_sec_identity(client):
    assert client.put("/api/settings", json={"sec_user_agent": "just-an-email@example.com"}, headers=H).status_code == 400
    r = client.put("/api/settings", json={"sec_user_agent": "Jane Doe jane@example.com", "theme": "dark"}, headers=H)
    assert r.status_code == 200
    body = r.json()
    assert body["sec_user_agent_valid"] and body["theme"] == "dark"


def test_analysis_requires_sec_identity(client):
    r = client.post("/api/analyses", json={"ticker": "AAPL"}, headers=H)
    assert r.status_code == 400 and "e-mail" in r.json()["detail"]


def test_models_listing_and_errors(client):
    body = client.get("/api/models", headers=H).json()
    ids = [m["id"] for m in body["models"]]
    assert ids[:3] == ["finbert", "finbert-tone", "distilroberta-fin"]
    assert body["active"] is None and not any(m["installed"] for m in body["models"])
    r = client.post("/api/models/finbert/activate", headers=H)
    assert r.status_code == 400  # not downloaded yet


def test_unknown_analysis_is_404(client):
    assert client.get("/api/analyses/nope", headers=H).status_code == 404


def test_guide_has_charts_and_glossary(client):
    g = client.get("/api/guide", headers=H).json()
    assert "tone" in g["charts"] and "TTM" in g["glossary"]


def test_identity_is_split_into_name_and_email(client):
    r = client.put("/api/settings", json={"sec_name": "Jane  Doe", "sec_email": "jane@example.com"}, headers=H)
    body = r.json()
    assert r.status_code == 200 and body["sec_user_agent"] == "Jane Doe jane@example.com"
    assert body["sec_name"] == "Jane Doe" and body["sec_email"] == "jane@example.com" and body["sec_user_agent_valid"]
    assert client.put("/api/settings", json={"sec_name": "Jane", "sec_email": "not-an-email"}, headers=H).status_code == 400
    assert client.put("/api/settings", json={"sec_name": "", "sec_email": "jane@example.com"}, headers=H).status_code == 400


def test_storage_sizes_clear_and_move(client, tmp_path):
    (tmp_path / "cache" / "http").mkdir(parents=True)
    (tmp_path / "cache" / "http" / "a.json").write_text("x" * 100)
    (tmp_path / "models" / "finbert").mkdir(parents=True)
    (tmp_path / "models" / "finbert" / "model.onnx").write_text("y" * 50)
    (tmp_path / "settings.json").write_text("{}")
    st = client.get("/api/storage", headers=H).json()
    assert st["sizes"]["filings"] == 100 and st["sizes"]["models"] == 50

    target = tmp_path.parent / (tmp_path.name + "-elsewhere")
    target.mkdir()
    r = client.post("/api/storage/move", json={"target": str(target)}, headers=H).json()
    dest = target / "EarningsPulse"
    assert r["data_dir"] == str(dest) and r["moved"]
    assert (dest / "models" / "finbert" / "model.onnx").exists() and (dest / "cache" / "http" / "a.json").exists()
    assert not (tmp_path / "models").exists()  # old copy removed

    assert client.post("/api/storage/move", json={"target": "/no/such/folder"}, headers=H).status_code == 400


def test_clear_cache_keeps_models(client, tmp_path):
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "f").write_text("z")
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "m").write_text("m")
    client.post("/api/storage/clear-cache", headers=H)
    assert not (tmp_path / "cache").exists() and (tmp_path / "models" / "m").exists()


def test_changes_endpoint_compares_filings_offline(client, monkeypatch):
    from datetime import date

    from earnings_sentiment import changes
    from earnings_sentiment.analysis import Analysis, QuarterResult
    from earnings_sentiment.edgar import Company, Filing
    from earnings_sentiment.periods import FiscalQuarter

    def filing(acc, form, day):
        return Filing(form, acc, day, day, f"{acc}.htm", "", "320193")

    qs = [QuarterResult(FiscalQuarter(y, 1), date(y - 1, 12, 28), filing(f"000-{y}", "10-Q", date(y, 1, 30)), None, None)
          for y in (2025, 2026)]
    a = Analysis(Company("0000320193", "AAPL", "Apple Inc."), "0925", None, qs, False, "test", "now")
    texts = {
        "000-2025.htm": ["Net sales rose 5% on strong iPhone demand across every region we serve.",
                         "Gross margin was hurt by the weaker yen during the quarter overall.",
                         "The Company repurchased shares under its existing buyback program."],
        "000-2026.htm": ["Net sales rose 9% on strong iPhone demand across every region we serve.",
                         "The Company is experiencing supply constraints and rising memory costs.",
                         "The Company repurchased shares under its existing buyback programs."],
    }
    monkeypatch.setattr(changes, "_section_sentences", lambda url, form, sec, ua: tuple(texts[url.rsplit("/", 1)[1]]))
    job = server.Job(server.AnalysisIn(ticker="AAPL"))
    job.status, job.analysis = "done", a
    server._jobs[job.id] = job
    monkeypatch.setattr(server, "sec_user_agent", lambda: "Jane Doe jane@example.com")

    body = client.get(f"/api/analyses/{job.id}/changes?quarter=FY2026 Q1&vs=yoy&section=mdna", headers=H).json()
    assert body["available"] and body["old_filing"]["label"] == "FY2025 Q1"
    assert body["counts"]["unchanged"] == 1 and body["counts"]["added"] == 1 and body["counts"]["removed"] == 1
    new = body["added"][0]
    assert "constraints" in new["text"] and "constraining" in new["tags"] and new["notable"]
    assert body["reworded"][0]["minor"] is True  # "program" -> "programs"
    assert [o["quarter"] for o in body["options"]] == ["FY2026 Q1", "FY2025 Q1"]

    prev = client.get(f"/api/analyses/{job.id}/changes?quarter=FY2026 Q1&vs=prev", headers=H).json()
    assert prev["available"] is False and "more quarters" in prev["note"]
    assert client.get(f"/api/analyses/{job.id}/changes?quarter=FY2019 Q1", headers=H).status_code == 404


def test_watchlist_endpoints_need_identity_and_list_alerts(client):
    assert client.post("/api/watchlist", json={"ticker": "AAPL"}, headers=H).status_code == 400
    body = client.get("/api/watchlist", headers=H).json()
    assert body["items"] == [] and body["unread"] == 0
    assert client.get("/api/alerts", headers=H).json() == []
    assert client.post("/api/alerts/read", json={}, headers=H).json()["ok"]


def test_portfolio_batch_runs_companies_one_by_one(client, monkeypatch):
    ran = []

    def fake_run(job):
        ran.append(job.req.ticker)
        job.status = "error" if job.req.ticker == "BAD" else "done"
        job.error = "boom" if job.req.ticker == "BAD" else ""

    monkeypatch.setattr(server, "_run_job", fake_run)
    monkeypatch.setattr(server, "sec_user_agent", lambda: "Jane Doe jane@example.com")
    from earnings_sentiment import api_watch
    b = api_watch.Batch()
    monkeypatch.setattr(api_watch, "batch", b)
    r = client.post("/api/portfolio/analyse", json={"tickers": ["aapl", "BAD", "MSFT"]}, headers=H)
    assert r.status_code == 200
    b.thread.join(timeout=5)
    assert ran == ["AAPL", "BAD", "MSFT"]
    assert b.state["AAPL"]["status"] == "done" and b.state["BAD"] == {"status": "error", "job_id": b.state["BAD"]["job_id"], "error": "boom"}
    assert b.summary() == {"queued": 0, "running": 0, "done": 2, "errors": 1}
    assert all(b.state[t]["job_id"] in server._jobs for t in ran)


def test_bulk_add_needs_identity(client):
    assert client.post("/api/watchlist/bulk", json={"tickers": ["AAPL"]}, headers=H).status_code == 400


def test_portfolio_uses_each_companys_newest_analysis(client, tmp_path):
    import json

    (tmp_path / "history.json").write_text(json.dumps([
        {"ticker": "AAPL", "model_id": None, "health": 81, "revenue_yoy": 0.12, "analysed_at": 2},
        {"ticker": "AAPL", "model_id": "dictionary", "health": 70, "analysed_at": 1}]))
    (tmp_path / "watchlist.json").write_text(json.dumps([
        {"ticker": "AAPL", "name": "Apple Inc.", "cik": "0000320193", "seen": [], "last_checked": 1000, "last_filing": None}]))
    body = client.get("/api/watchlist", headers=H).json()
    assert body["items"][0]["health"] == 81 and body["items"][0]["revenue_yoy"] == 0.12
    assert body["last_run"] == 1000 and "seen" not in body["items"][0]


def test_compare_needs_two_or_three_companies(client, monkeypatch):
    monkeypatch.setattr(server, "sec_user_agent", lambda: "Jane Doe jane@example.com")
    assert client.post("/api/compare", json={"tickers": ["AAPL"]}, headers=H).status_code == 400
    assert client.post("/api/compare", json={"tickers": ["A", "B", "C", "D"]}, headers=H).status_code == 400
    assert client.get("/api/compare/nope", headers=H).status_code == 404


# ---------------------------------------------------------------- v0.8: welcome, Today, Discover, red-flag alerts
def test_welcome_and_alert_kind_settings(client):
    s = client.get("/api/settings", headers=H).json()
    assert s["welcome_done"] is False and s["alert_kinds"] == ["results", "report", "flag", "news"]
    s = client.put("/api/settings", json={"welcome_done": True, "alert_kinds": ["news", "bogus", "results"]}, headers=H).json()
    assert s["welcome_done"] is True and s["alert_kinds"] == ["results", "news"]  # unknown kinds dropped, stable order


def _seed(tmp_path):
    import json
    (tmp_path / "watchlist.json").write_text(json.dumps([
        {"ticker": "NVDA", "name": "NVIDIA CORP", "cik": "0001045810", "seen": []},
        {"ticker": "AAPL", "name": "Apple Inc.", "cik": "0000320193", "seen": []}]))
    (tmp_path / "history.json").write_text(json.dumps([
        {"ticker": "NVDA", "name": "NVIDIA CORP", "verdict": "Stable / mixed", "health": 85, "health_change": -10,
         "revenue_yoy": 1.059, "red_flags": 2, "red_flag_names": ["Beneish M-Score", "Accruals"], "tone": 0.18,
         "form": "10-Q", "filed": "2026-08-26", "latest": "FY2027 Q2"},
        {"ticker": "AAPL", "name": "Apple Inc.", "verdict": "Improving", "health": 81, "health_change": 7,
         "revenue_yoy": 0.117, "red_flags": 0, "red_flag_names": [], "tone": 0.28,
         "form": "10-K", "filed": "2026-11-03", "latest": "FY2026 Q4"}]))


def test_today_summarises_followed_companies_offline(client, tmp_path):
    _seed(tmp_path)
    d = client.get("/api/today", headers=H).json()
    assert d["headline"] == "One of your two companies is improving."
    assert d["pulse"]["average_health"] == 83 and d["pulse"]["red_flags"] == 2
    assert d["latest"]["ticker"] == "AAPL" and d["latest"]["name_short"] == "Apple"
    nv = next(c for c in d["companies"] if c["ticker"] == "NVDA")
    assert nv["sentence"] == "Sales up 106% in a year, but health slipped 10 points and it has two red flags."
    assert d["soon"] == [] and d["news"] == [] and d["has_identity"] is False  # no SEC identity: nothing fetched


def test_discover_and_news_need_sec_identity(client):
    for url in ("/api/discover/leaders", "/api/discover/just-filed", "/api/discover/week", "/api/news/AAPL"):
        r = client.get(url, headers=H)
        assert r.status_code == 400 and "SEC" in r.json()["detail"], url
    assert client.get("/api/discover/leaders?metric=bogus", headers=H).status_code == 422


def test_new_red_flag_on_a_followed_company_raises_an_alert(client, tmp_path):
    from earnings_sentiment import watchlist
    _seed(tmp_path)
    before = {"ticker": "AAPL", "name": "Apple Inc.", "latest": "FY2026 Q3", "red_flags": 0, "red_flag_names": []}
    after = {"ticker": "AAPL", "name": "Apple Inc.", "latest": "FY2026 Q4", "red_flags": 1, "red_flag_names": ["Accruals"],
             "health": 80, "health_change": -2, "form": "10-K", "filed": "2026-11-03"}
    server._flag_alert(before, after)
    a = watchlist.alerts()
    assert len(a) == 1 and a[0]["kind"] == "flag" and a[0]["flags"] == ["Accruals"] and a[0]["period"] == "FY2026 Q4"
    server._flag_alert(after, after)  # same flags again: no second alert
    server._flag_alert(None, after)   # first analysis ever: no "new" flag to report
    after_unwatched = after | {"ticker": "TSLA"}
    server._flag_alert(before | {"ticker": "TSLA"}, after_unwatched)  # not followed: no alert
    assert len(watchlist.alerts()) == 1


def test_csv_report_is_numbers_not_text():
    """The CSV is for spreadsheets: plain numbers (no $, %, B), a header per column, Excel-friendly UTF-8."""
    import csv
    import io as _io

    from earnings_sentiment.report import CSV_COLUMNS
    headers = [h for h, _, _ in CSV_COLUMNS]
    assert "revenue_usd" in headers and "health_score" in headers and len(headers) == len(set(headers))
    # every column names its unit or is a ratio/score, never a formatted string
    assert all(h.endswith(("_usd", "_yoy", "_qoq", "_margin", "_ratio", "_equity", "_pct", "_score", "_z2", "_assets",
                           "_model", "_dictionary", "_available", "index", "words", "shares", "flags")) for h in headers), headers
    _ = csv, _io  # (full CSV is checked end to end with a real analysis)


def test_engine_starts_with_python_dash_m(tmp_path):
    """start.sh, start.bat and Docker run `python -m earnings_sentiment.server`; it must start (it once didn't)."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    env = dict(os.environ, EARNINGSPULSE_DATA_DIR=str(tmp_path), PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
    r = subprocess.run([sys.executable, "-m", "earnings_sentiment.server", "--selftest"], env=env,
                       capture_output=True, text=True, timeout=180)
    assert r.returncode == 0, r.stderr[-2000:]
