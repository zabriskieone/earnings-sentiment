"""Update check, backup/restore and diagnostics (offline)."""

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from earnings_sentiment import __version__, config, models, server, support

H = {"X-EP-Token": "secret-token"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(server, "TOKEN", "secret-token")
    monkeypatch.setattr(models, "fetch_manifest", lambda force=False: [])
    return TestClient(server.app)


def test_parse_version():
    assert support.parse_version("v0.10.2") > support.parse_version("0.9.9")
    assert support.parse_version("0.4.1") == (0, 4, 1)
    assert support.parse_version("1.0.0-beta") == (1, 0, 0)
    assert support.parse_version("") == ()


def release(tag):
    return {"tag_name": tag, "html_url": "https://github.com/x/y/releases/tag/" + tag, "published_at": "2026-12-07T00:00:00Z",
            "body": "notes", "assets": [{"name": f"EarningsPulse_{tag[1:]}_{a}.dmg", "browser_download_url": f"https://dl/{a}.dmg"}
                                        for a in ("arm64", "x64")]}


def test_update_check_offers_this_macs_download(monkeypatch):
    support._update_cache.update(at=0, data=None)
    r = support.check_update(force=True, fetch=lambda: release("v99.0.0"))
    assert r["newer"] and r["latest"] == "99.0.0" and r["download_url"] == f"https://dl/{support.arch()}.dmg"
    same = support.check_update(force=True, fetch=lambda: release("v" + __version__))
    assert not same["newer"]


def test_update_check_failure_is_quiet():
    def boom():
        raise OSError("offline")
    r = support.check_update(force=True, fetch=boom)
    assert r["current"] == __version__ and "error" in r and "newer" not in r


def test_backup_round_trip(client, tmp_path):
    (tmp_path / "watchlist.json").write_text(json.dumps([{"ticker": "AAPL"}]))
    (tmp_path / "settings.json").write_text(json.dumps({"theme": "dark", "sec_user_agent": "Jane Doe jane@example.com"}))
    data = client.get("/api/backup.zip", headers=H).content
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert "manifest.json" in names and "watchlist.json" in names and "cache" not in " ".join(names)

    # change things, then restore
    (tmp_path / "watchlist.json").write_text(json.dumps([{"ticker": "MSFT"}]))
    (tmp_path / "settings.json").write_text(json.dumps({"theme": "light", "text_scale": 1.3}))
    r = client.post("/api/backup/restore", content=data, headers=H | {"Content-Type": "application/zip"})
    assert r.status_code == 200, r.text
    assert json.loads((tmp_path / "watchlist.json").read_text()) == [{"ticker": "AAPL"}]
    s = json.loads((tmp_path / "settings.json").read_text())
    assert s["theme"] == "dark" and s["text_scale"] == 1.3  # merged, not replaced
    undo = r.json()["undo_file"]
    assert "MSFT" in zipfile.ZipFile(undo).read("watchlist.json").decode()


def test_restore_from_path_and_rejects_junk(client, tmp_path):
    p = tmp_path / "b.zip"
    p.write_bytes(support.make_backup())
    assert client.post("/api/backup/restore", json={"path": str(p)}, headers=H).status_code == 200
    bad = client.post("/api/backup/restore", content=b"not a zip", headers=H | {"Content-Type": "application/zip"})
    assert bad.status_code == 400 and "isn't a .zip" in bad.json()["detail"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("watchlist.json", "[]")
    assert client.post("/api/backup/restore", content=buf.getvalue(), headers=H | {"Content-Type": "application/zip"}).status_code == 400
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.json", json.dumps({"app": "EarningsPulse"}))
        z.writestr("watchlist.json", json.dumps({"not": "a list"}))
    r = client.post("/api/backup/restore", content=buf.getvalue(), headers=H | {"Content-Type": "application/zip"})
    assert r.status_code == 400 and "wrong shape" in r.json()["detail"]


def test_diagnostics_hide_identity(client, tmp_path):
    client.put("/api/settings", json={"sec_name": "Jane Doe", "sec_email": "jane@example.com"}, headers=H)
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "engine.log").write_text("started for Jane Doe jane@example.com\nother@foo.org failed\n")
    text = client.get("/api/diagnostics", headers=H).json()["text"]
    assert "jane@example.com" not in text and "Jane" not in text and "other@foo.org" not in text
    assert text.startswith("EarningsPulse diagnostics") and "Portfolio companies: 0" in text


def test_settings_text_scale_and_tour(client):
    r = client.put("/api/settings", json={"text_scale": 9, "tour_done": True}, headers=H).json()
    assert r["text_scale"] == 1.5 and r["tour_done"] is True


def test_every_version_number_matches():
    """pyproject, the engine, the app, Tauri and Cargo must all carry the same version."""
    import json
    import re
    from pathlib import Path

    from earnings_sentiment import __version__
    root = Path(__file__).resolve().parents[1]
    found = {
        "pyproject.toml": re.search(r'(?m)^version = "([^"]+)"', (root / "pyproject.toml").read_text()).group(1),
        "package.json": json.loads((root / "desktop/package.json").read_text())["version"],
        "tauri.conf.json": json.loads((root / "desktop/src-tauri/tauri.conf.json").read_text())["version"],
        "Cargo.toml": re.search(r'(?m)^version = "([^"]+)"', (root / "desktop/src-tauri/Cargo.toml").read_text()).group(1),
    }
    assert all(v == __version__ for v in found.values()), found


def test_lock_file_covers_every_direct_dependency():
    """requirements.lock must pin each package in requirements.txt (regenerate it after editing that file)."""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    direct = {re.split(r"[<>=!~\[ ;]", line.strip())[0].lower().replace("_", "-")
              for line in (root / "requirements.txt").read_text(encoding="utf-8").splitlines()
              if line.strip() and not line.startswith("#")}
    pinned = {line.split("==")[0].strip().lower().replace("_", "-")
              for line in (root / "requirements.lock").read_text(encoding="utf-8").splitlines() if "==" in line}
    assert direct <= pinned, direct - pinned
