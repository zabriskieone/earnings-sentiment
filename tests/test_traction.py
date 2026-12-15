import importlib.util
import pathlib

spec = importlib.util.spec_from_file_location("traction", pathlib.Path(__file__).parent.parent / "tools" / "traction.py")
traction = importlib.util.module_from_spec(spec)
spec.loader.exec_module(traction)


def test_mac_downloads_count_only_the_mac_app_files():
    releases = [
        {"tag_name": "v0.10.1", "published_at": "2026-12-15T02:00:00Z", "assets": [
            {"name": "EarningsPulse_0.10.1_arm64.dmg", "download_count": 7},
            {"name": "EarningsPulse_0.10.1_x64.app.zip", "download_count": 2},
            {"name": "EarningsPulse_app.zip", "download_count": 50},  # the browser bundle, not the Mac app
            {"name": "SHA256SUMS", "download_count": 9}]},
        {"tag_name": "v0.10.0", "draft": True, "assets": [{"name": "x.dmg", "download_count": 99}]},
        {"tag_name": "models-v1", "assets": [{"name": "m.dmg", "download_count": 99}]},
    ]
    assert traction.mac_downloads(releases) == [("0.10.1", "2026-12-15", 9)]


def test_web_counts_use_only_method_and_path():
    def e(method, url, status=200, ts="2026-12-15T10:00:00Z"):
        return {"timestamp": ts, "httpRequest": {"requestMethod": method, "requestUrl": url, "status": status}}
    entries = [
        e("GET", "https://earningspulse.zabriskielabs.com/"),
        e("GET", "https://earningspulse.zabriskielabs.com/?utm=x", ts="2026-12-16T09:00:00Z"),
        e("GET", "https://earningspulse.zabriskielabs.com/assets/index-abc.js"),
        e("POST", "https://earningspulse.zabriskielabs.com/api/analyses"),
        e("POST", "https://earningspulse.zabriskielabs.com/api/analyses", status=429),
        e("GET", "https://earningspulse.zabriskielabs.com/api/analyses/j1/report.pdf"),
        e("GET", "https://earningspulse.zabriskielabs.com/api/analyses/j1/data.csv"),
        e("GET", "https://earningspulse.zabriskielabs.com/download/mac/arm64"),
    ]
    totals, days = traction.count_web(entries)
    assert totals["App opened"] == 2
    assert totals["Company analysed or reopened"] == 1
    assert totals["Report exported (PDF, HTML or CSV)"] == 2
    assert totals["Mac app download clicked"] == 1
    assert days == {"2026-12-15", "2026-12-16"}
