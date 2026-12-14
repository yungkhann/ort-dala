"""Oblast boundaries from OpenStreetMap and point-in-region lookup."""

from __future__ import annotations

import json
import time
import urllib.request

import numpy as np
import shapely
from shapely.geometry import shape, mapping

from . import config

OBLAST_FILE = config.EXTERNAL_DIR / "kazakhstan_oblasts.geojson"
COUNTRY_FILE = config.EXTERNAL_DIR / "kazakhstan_outline.geojson"


def _fetch_osm_polygon(rel_id: int) -> dict:
    url = config.OSM_POLYGON_URL.format(rel=rel_id, params=config.OSM_POLYGON_PARAMS)
    req = urllib.request.Request(url, headers={"User-Agent": "kz-fire-hotspots/0.1"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                return json.load(resp)
        except Exception:  # noqa: BLE001 - network hiccup, retry then give up
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("unreachable")


def download_boundaries(force: bool = False) -> None:
    """Fetch each oblast polygon (and the country outline) once and cache it."""
    config.EXTERNAL_DIR.mkdir(parents=True, exist_ok=True)
    if force or not OBLAST_FILE.exists():
        features = []
        for name, (rel_id, iso) in sorted(config.OBLASTS.items()):
            print(f"  boundary: {name} (OSM relation {rel_id})")
            geom = shape(_fetch_osm_polygon(rel_id)).buffer(0)
            features.append({
                "type": "Feature",
                "properties": {"name": name, "iso": iso, "osm_relation": rel_id},
                "geometry": mapping(shapely.set_precision(geom, 1e-4)),
            })
        OBLAST_FILE.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    if force or not COUNTRY_FILE.exists():
        print("  boundary: Kazakhstan outline")
        geom = shape(_fetch_osm_polygon(config.KAZAKHSTAN_OSM_RELATION)).buffer(0)
        COUNTRY_FILE.write_text(json.dumps({
            "type": "Feature", "properties": {"name": config.COUNTRY},
            "geometry": mapping(shapely.set_precision(geom, 1e-4))}))


def load_oblasts() -> tuple[list[str], list]:
    download_boundaries()
    fc = json.loads(OBLAST_FILE.read_text())
    names = [f["properties"]["name"] for f in fc["features"]]
    geoms = [shape(f["geometry"]) for f in fc["features"]]
    return names, geoms


def load_country():
    download_boundaries()
    return shape(json.loads(COUNTRY_FILE.read_text())["geometry"])


def oblast_geojson() -> dict:
    download_boundaries()
    return json.loads(OBLAST_FILE.read_text())


def assign_oblast(lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (oblast name, matched_inside) for each point.

    Points inside an oblast polygon get that oblast. Points that fall in none
    (the three cities with their own status - Astana, Almaty, Shymkent - or a
    pixel just over the border) get the nearest oblast, and matched_inside is
    False for them so the fallback can be counted.
    """
    names, geoms = load_oblasts()
    lat = np.asarray(lat, dtype=float)
    lon = np.asarray(lon, dtype=float)
    out = np.full(lat.shape, None, dtype=object)
    for name, geom in zip(names, geoms):
        shapely.prepare(geom)
        hit = shapely.contains_xy(geom, lon, lat) & (out == None)  # noqa: E711
        out[hit] = name
    inside = out != None  # noqa: E711
    if (~inside).any():
        pts = shapely.points(lon[~inside], lat[~inside])
        dists = np.stack([shapely.distance(g, pts) for g in geoms], axis=1)
        out[~inside] = np.array(names, dtype=object)[dists.argmin(axis=1)]
    return out, inside
