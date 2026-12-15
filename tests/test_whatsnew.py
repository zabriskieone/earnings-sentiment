"""What's new notes: valid files, the right versions after an update, and the GitHub page."""

import json
import pathlib
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from earnings_sentiment import __version__, config, models, server, support, whatsnew

ROOT = pathlib.Path(__file__).resolve().parent.parent
OPEN_TARGETS = {"today", "discover", "alerts", "portfolio", "models", "guide", "tour", "palette", "whatsnew"}


def test_every_notes_file_is_complete_and_friendly():
    notes = whatsnew.load_all()
    assert notes and notes[0]["version"] == __version__  # the running version always has notes
    for n in notes:
        assert set(n) >= {"version", "date", "title", "summary", "highlights", "improvements", "fixes"}, n["version"]
        assert 2 <= len(n["highlights"]) <= 5 and len(n["title"]) <= 40
        for h in n["highlights"]:
            assert h["title"] and h["text"] and len(h["text"]) <= 200
            if h.get("open"):
                what = h["open"].split(":")[0]
                assert what in OPEN_TARGETS | {"analyze", "settings"}, h["open"]
            if h.get("image"):
                assert (ROOT / "docs" / "images" / h["image"]).exists(), h["image"]


def test_since_shows_the_versions_you_missed():
    assert [n["version"] for n in whatsnew.since("0.8.1", "0.8.1")] == []
    assert [n["version"] for n in whatsnew.since("0.6.0", "0.8.1")] == ["0.8.1", "0.8.0", "0.7.0"]
    assert [n["version"] for n in whatsnew.since(None, "0.8.1")] == ["0.8.3", "0.8.2", "0.8.1", "0.8.0", "0.7.0"][2:]  # unknown: this series and the last
    assert [n["version"] for n in whatsnew.since("0.8.0", "0.8.3")] == ["0.8.3", "0.8.2", "0.8.1"]
    assert whatsnew.image_url("0.5.0", "app-tour.png", "0.6.0").endswith("/v0.6.0/docs/images/app-tour.png")


def test_release_page_renders_highlights_and_install():
    out = subprocess.run([sys.executable, str(ROOT / "tools" / "release_notes.py"), "0.8.0", "--signed"],
                         capture_output=True, encoding="utf-8", check=True).stdout
    assert out.startswith("# A front door for your companies")
    assert "### Discover" in out and "/v0.8.0/docs/images/app-discover.png" in out
    assert "notarised by Apple" in out and "install-app.sh" in out
    bare = subprocess.run([sys.executable, str(ROOT / "tools" / "release_notes.py"), "9.9.9"],
                          capture_output=True, encoding="utf-8", check=True).stdout
    assert bare.startswith("## Install EarningsPulse 9.9.9") and "Open Anyway" in bare


def test_update_check_carries_the_next_versions_notes(monkeypatch):
    monkeypatch.setattr(support, "__version__", "0.8.0")
    notes = json.loads((ROOT / "src/earnings_sentiment/whatsnew/0.8.1.json").read_text())
    rel = {"tag_name": "v0.8.1", "html_url": "u", "published_at": "2026-12-09T00:00:00Z", "assets": []}
    d = support.check_update(force=True, fetch=lambda: rel, fetch_notes=lambda v: notes)
    assert d["newer"] and d["whatsnew"]["title"] == notes["title"]
    shot = next(h for h in d["whatsnew"]["highlights"] if h.get("image"))
    assert shot["image_url"].endswith("/v0.8.1/docs/images/" + shot["image"])
    d = support.check_update(force=True, fetch=lambda: rel, fetch_notes=lambda v: (_ for _ in ()).throw(OSError("offline")))
    assert d["newer"] and d["whatsnew"] is None  # no notes file: the banner falls back to the release page


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(server, "TOKEN", "t")
    monkeypatch.setattr(models, "fetch_manifest", lambda force=False: [])
    return TestClient(server.app)


def test_whatsnew_endpoint_and_seen_setting(client):
    H = {"X-EP-Token": "t"}
    d = client.get("/api/whatsnew", headers=H).json()
    assert d["current"] == __version__ and d["seen"] is None and d["show"] and len(d["all"]) >= len(d["show"])
    assert client.put("/api/settings", json={"whatsnew_seen": "not a version"}, headers=H).json()["whatsnew_seen"] is None
    assert client.put("/api/settings", json={"whatsnew_seen": __version__}, headers=H).json()["whatsnew_seen"] == __version__
    assert client.get("/api/whatsnew", headers=H).json()["show"] == []
