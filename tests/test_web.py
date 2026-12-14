"""Web mode: visitor lists from headers, Mac-only paths refused, fair-use limits, alerts and Mac downloads."""

from datetime import date, timedelta

from earnings_sentiment import support, watchlist, web


def test_tickers_from_headers_are_cleaned_and_capped():
    assert web.parse_tickers(" aapl,MSFT,,bad ticker,brk.b,AAPL,$x", 50) == ["AAPL", "MSFT", "BRK.B"]
    assert len(web.parse_tickers(",".join(f"T{i}" for i in range(80)), web.MAX_WATCH)) == web.MAX_WATCH
    tok = web.set_visitor("NVDA,KO", "AAPL")
    try:
        assert web.watched() == ["NVDA", "KO"] and web.recent() == ["AAPL"]
    finally:
        web.reset_visitor(tok)
    assert web.watched() == []


def test_mac_only_features_are_refused_on_the_web():
    for method, path in [("PUT", "/api/settings"), ("POST", "/api/backup"), ("GET", "/api/backup.zip"),
                         ("GET", "/api/storage"), ("POST", "/api/models/finbert/download"), ("POST", "/api/today/ai"),
                         ("POST", "/api/analyses/abc/ai"), ("POST", "/api/analyses/abc/export"), ("DELETE", "/api/alerts")]:
        assert web.blocked(method, path), (method, path)
    for method, path in [("GET", "/api/settings"), ("POST", "/api/analyses"), ("GET", "/api/analyses/abc/result"),
                         ("GET", "/api/today"), ("GET", "/api/alerts"), ("POST", "/api/watchlist"), ("GET", "/api/ai")]:
        assert not web.blocked(method, path), (method, path)


def test_rate_limiter_counts_per_visitor_within_the_window():
    rl = web.RateLimiter(2, 60)
    assert rl.allow("a", 0) and rl.allow("a", 1) and not rl.allow("a", 2)
    assert rl.allow("b", 2)            # another visitor is unaffected
    assert rl.allow("a", 61)           # the window moved on
    # a visitor can prepend anything; only the entry added by our hosting counts
    assert web.client_ip({"x-forwarded-for": "1.2.3.4, 203.0.113.9"}) == "203.0.113.9"
    assert web.client_ip({}, "198.51.100.7") == "198.51.100.7"


def test_web_alerts_come_from_recent_filings_newest_first():
    d = lambda n: (date.today() - timedelta(days=n)).isoformat()
    items = [{"ticker": "AAPL", "name": "Apple", "recent": [
                {"form": "8-K", "accession": "a1", "filed": d(3), "kind": "results"},
                {"form": "10-K", "accession": "a2", "filed": d(30), "kind": "report"}]},
             {"ticker": "KO", "name": "Coca Cola", "recent": [{"form": "8-K", "accession": "k1", "filed": d(1), "kind": "news"}]}]
    out = watchlist.web_alerts(items)
    assert [a["id"] for a in out] == ["k1", "a1", "a2"]
    assert all(a["read"] is False and a["ticker"] for a in out)


def test_web_mode_writes_nothing(monkeypatch, tmp_path):
    from earnings_sentiment import config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(watchlist, "WEB_SOURCE", lambda: [{"ticker": "AAPL"}])
    watchlist.remove("AAPL"); watchlist.mark_read(); watchlist.clear_alerts(); watchlist.add_alert({"kind": "flag"})
    assert watchlist.load() == [{"ticker": "AAPL"}] and list(tmp_path.iterdir()) == []


def test_mac_downloads_pick_each_disk_image(monkeypatch):
    monkeypatch.setattr(support, "_mac_cache", {"at": 0.0, "data": None})
    rel = {"tag_name": "v0.10.0", "html_url": "https://github.com/x/y/releases/tag/v0.10.0", "assets": [
        {"name": "EarningsPulse_0.10.0_arm64.dmg", "browser_download_url": "https://dl/arm.dmg", "size": 115_000_000},
        {"name": "EarningsPulse_0.10.0_x64.dmg", "browser_download_url": "https://dl/x64.dmg", "size": 99_000_000},
        {"name": "EarningsPulse_0.10.0_arm64.app.zip", "browser_download_url": "https://dl/arm.zip", "size": 1}]}
    d = support.mac_downloads(fetch=lambda: rel)
    assert d["version"] == "0.10.0" and d["files"]["arm64"]["url"] == "https://dl/arm.dmg" and d["files"]["x64"]["size"] == 99_000_000
    monkeypatch.setattr(support, "_mac_cache", {"at": 0.0, "data": None})
    def boom():
        raise OSError("offline")
    assert support.mac_downloads(fetch=boom)["files"] == {}  # falls back to the releases page


def test_web_alerts_follow_the_mac_rules_since_followed_and_read():
    d = lambda n: (date.today() - timedelta(days=n)).isoformat()
    items = [{"ticker": "AAPL", "name": "Apple", "recent": [
        {"form": "8-K", "accession": "new1", "filed": d(1), "kind": "news"},
        {"form": "10-K", "accession": "old1", "filed": d(30), "kind": "report"}]}]
    out = watchlist.web_alerts(items, since={"AAPL": d(5)}, read={"new1"})
    assert [a["id"] for a in out] == ["new1"] and out[0]["read"] is True   # only filings since following


def test_visitor_header_carries_follow_dates_and_read_ids():
    tok = web.set_visitor("AAPL@2026-12-01,MSFT,bad@x", "", "0000320193-26-000123,not valid!,")
    try:
        assert web.watched() == ["AAPL", "MSFT", "BAD"] and web.since() == {"AAPL": "2026-12-01"}  # a bad date is dropped
        assert web.read_ids() == {"0000320193-26-000123"}
    finally:
        web.reset_visitor(tok)


def test_finished_analyses_are_reused_on_the_web(monkeypatch, tmp_path):
    """Opening a company someone analysed in the last few hours is instant, even after the server slept."""
    from types import SimpleNamespace

    from earnings_sentiment import config, server

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(server.web, "WEB", True)
    req = server.AnalysisIn(ticker="ko", quarters=8)
    job = server.Job(req)
    job.status, job.analysis = "done", SimpleNamespace(marker="KO result")
    server._remember_finished(job)
    assert (tmp_path / "analyses" / "KO-8-default.pkl").exists()

    server._finished.clear()  # the server went to sleep: only the saved copy is left
    hit = server._reuse(server.AnalysisIn(ticker="KO", quarters=8))
    assert hit is not None and hit.status == "done" and hit.analysis.marker == "KO result"
    assert server._reuse(server.AnalysisIn(ticker="KO", quarters=8, refresh=True)) is None  # a new filing: run again
    assert server._reuse(server.AnalysisIn(ticker="KO", quarters=4)) is None  # different settings, different result


def test_app_files_are_cached_and_zipped(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from starlette.middleware.gzip import GZipMiddleware

    from earnings_sentiment.server import AppFiles

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>x</title>")
    (tmp_path / "assets" / "app-abc123.js").write_text("console.log('x');" * 200)
    app = FastAPI()
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.mount("/", AppFiles(directory=tmp_path, html=True))
    c = TestClient(app)
    js = c.get("/assets/app-abc123.js", headers={"Accept-Encoding": "gzip"})
    assert "immutable" in js.headers["cache-control"] and js.headers.get("content-encoding") == "gzip"
    assert c.get("/").headers["cache-control"] == "no-cache"
