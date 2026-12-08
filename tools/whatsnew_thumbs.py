"""Make the small screenshots the app's What's new sheet shows offline.

    python tools/whatsnew_thumbs.py

For every highlight image in src/earnings_sentiment/whatsnew/*.json, takes docs/images/<image>
as it was at that release's tag (or image_tag), or from the working tree for a release not yet
tagged, and writes desktop/public/whatsnew/<tag>-<name>.webp (960 px wide). Needs Pillow.
"""

from __future__ import annotations

import io
import json
import pathlib
import subprocess

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "desktop" / "public" / "whatsnew"


def image_bytes(tag: str, image: str) -> bytes | None:
    try:
        return subprocess.run(["git", "show", f"v{tag}:docs/images/{image}"], cwd=ROOT, capture_output=True, check=True).stdout
    except subprocess.CalledProcessError:
        p = ROOT / "docs" / "images" / image
        return p.read_bytes() if p.exists() else None


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for f in sorted((ROOT / "src" / "earnings_sentiment" / "whatsnew").glob("*.json")):
        notes = json.loads(f.read_text(encoding="utf-8"))
        for h in notes.get("highlights", []):
            if not h.get("image"):
                continue
            tag = h.get("image_tag") or notes["version"]
            data = image_bytes(tag, h["image"])
            if data is None:
                print("missing", tag, h["image"])
                continue
            im = Image.open(io.BytesIO(data)).convert("RGB")
            im = im.resize((960, round(im.height * 960 / im.width)), Image.LANCZOS)
            dest = OUT / f"{tag}-{pathlib.Path(h['image']).stem}.webp"
            im.save(dest, "WEBP", quality=82, method=6)
            print(dest.relative_to(ROOT), f"{dest.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
