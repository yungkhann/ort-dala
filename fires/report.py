"""Assemble the single HTML page from fires/web/ and the data payload.

MapLibre GL is downloaded once (pinned version) and inlined, so the page is a
single file. Only the basemap tiles and the web fonts load over the network;
without them the page still works, on a plain background and fallback fonts.
"""

from __future__ import annotations

import json
import shutil
import urllib.request
from datetime import date
from pathlib import Path

from . import config

WEB = Path(__file__).parent / "web"
MAPLIBRE_VERSION = "5.24.2"  # last line with a single-file (UMD) build
VENDOR = config.EXTERNAL_DIR / "vendor" / f"maplibre-gl-{MAPLIBRE_VERSION}"


def _vendor(name: str) -> str:
    path = VENDOR / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://unpkg.com/maplibre-gl@{MAPLIBRE_VERSION}/dist/{name}"
        print(f"  downloading {url}")
        part = path.with_name(path.name + ".part")
        with urllib.request.urlopen(url, timeout=120) as resp, open(part, "wb") as out:
            shutil.copyfileobj(resp, out)
        part.replace(path)
    return path.read_text(encoding="utf-8")


def _json_for_script(obj) -> str:
    # "</" inside a <script> block would end it early
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, default=str).replace("</", "<\\/")


def build(data: dict) -> str:
    data = {**data, "built": f"{date.today():%-d %B %Y}"}
    years = data["years"]
    page = (WEB / "template.html").read_text(encoding="utf-8")
    parts = {
        "__YEARS__": f"{years[0]}–{years[-1]}" if len(years) > 1 else str(years[0]),
        "__MAPLIBRE_CSS__": _vendor("maplibre-gl.css"),
        "__CSS__": (WEB / "style.css").read_text(encoding="utf-8"),
        "__DATA__": _json_for_script(data),
        "__MAPLIBRE_JS__": _vendor("maplibre-gl.js"),
        "__APP__": (WEB / "app.js").read_text(encoding="utf-8"),
    }
    # Fill the small placeholders first, the big blobs last, so text inside
    # the data or the library can never be mistaken for a placeholder.
    for key in ["__YEARS__", "__CSS__", "__MAPLIBRE_CSS__", "__APP__", "__DATA__", "__MAPLIBRE_JS__"]:
        page = page.replace(key, parts[key])
    return page


def write(page: str) -> Path:
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out = config.OUTPUT_DIR / "report.html"
    out.write_text(page, encoding="utf-8")
    print(f"  wrote {out} ({out.stat().st_size / 1e6:.1f} MB)")
    return out
