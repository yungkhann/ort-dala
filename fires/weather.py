"""Daily historical weather from the Open-Meteo archive (ERA5 reanalysis).

Weather is fetched on a 1-degree grid, not for every 0.25-degree model cell.
The free API allows about 10,000 "units" a day and 5,000 an hour; one location
for one year with four daily variables costs about 10 units. A 1-degree grid
covering Kazakhstan has ~350 points, so 2 years cost ~7,500 units. Each 0.25°
cell then uses the weather of the 1° square it sits in.

Every (year, point) is cached on disk, so a rerun only fetches what is missing,
and an interrupted download carries on where it stopped.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

import numpy as np
import pandas as pd

from . import config

DAILY_VARS = ["temperature_2m_max", "precipitation_sum",
              "relative_humidity_2m_mean", "wind_speed_10m_max"]
CACHE_DIR = config.EXTERNAL_DIR / "weather"
BATCH = 10            # locations per request
LOOKBACK_DAYS = 35    # weather features look back up to 30 days before a week


def weather_point(lat, lon, deg: float = config.WEATHER_GRID_DEG) -> tuple[np.ndarray, np.ndarray]:
    """Centre of the weather square that contains each point."""
    wlat = (np.floor(np.asarray(lat) / deg) + 0.5) * deg
    wlon = (np.floor(np.asarray(lon) / deg) + 0.5) * deg
    return np.round(wlat, 3), np.round(wlon, 3)


def _cache_path(year: int, lat: float, lon: float):
    return CACHE_DIR / str(year) / f"{lat:.3f}_{lon:.3f}.parquet"


def _request(points: list[tuple[float, float]], start: date, end: date) -> list[dict]:
    q = {
        "latitude": ",".join(f"{p[0]:.3f}" for p in points),
        "longitude": ",".join(f"{p[1]:.3f}" for p in points),
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "daily": ",".join(DAILY_VARS), "timezone": "GMT",
    }
    url = f"{config.OPEN_METEO_ARCHIVE_URL}?{urllib.parse.urlencode(q)}"
    req = urllib.request.Request(url, headers={"User-Agent": "kz-fire-hotspots/0.1"})
    while True:
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                remaining = float(resp.headers.get("X-RateLimit-Remaining", 1e9))
                reset = float(resp.headers.get("X-RateLimit-Reset", 0))
                cost = float(resp.headers.get("X-RateLimit-Cost", 0))
                body = json.load(resp)
            if remaining < 1.2 * cost and reset:  # not enough left in this minute
                time.sleep(max(1.0, reset - time.time() + 1))
            return body if isinstance(body, list) else [body]
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")
            if e.code == 429:
                if "daily" in msg.lower():
                    raise RuntimeError(
                        "Open-Meteo daily limit reached. Everything fetched so far is cached; "
                        "rerun tomorrow to continue.") from e
                wait = 600 if "hourly" in msg.lower() else 65
                print(f"    rate limited ({msg.strip()[:80]}); waiting {wait}s")
                time.sleep(wait)
                continue
            raise


def fetch(points: pd.DataFrame, first_day: date, last_day: date) -> None:
    """Make sure every point has cached daily weather covering first_day..last_day."""
    first_day = first_day - timedelta(days=LOOKBACK_DAYS)
    for year in range(first_day.year, last_day.year + 1):
        start = max(first_day, date(year, 1, 1))
        end = min(last_day, date(year, 12, 31))
        todo = []
        for lat, lon in points[["wlat", "wlon"]].itertuples(index=False):
            p = _cache_path(year, lat, lon)
            if p.exists():
                have = pd.read_parquet(p, columns=["date"])["date"]
                if have.min() <= pd.Timestamp(start) and have.max() >= pd.Timestamp(end):
                    continue
            todo.append((lat, lon))
        if not todo:
            continue
        print(f"  weather {year}: {len(todo)} points to fetch ({start} .. {end})")
        for i in range(0, len(todo), BATCH):
            chunk = todo[i:i + BATCH]
            for (lat, lon), res in zip(chunk, _request(chunk, start, end)):
                d = pd.DataFrame(res["daily"]).rename(columns={"time": "date"})
                d["date"] = pd.to_datetime(d["date"])
                path = _cache_path(year, lat, lon)
                path.parent.mkdir(parents=True, exist_ok=True)
                d.to_parquet(path, index=False)
            print(f"    {min(i + BATCH, len(todo))}/{len(todo)}", flush=True)


def load(points: pd.DataFrame, first_day: date, last_day: date) -> pd.DataFrame:
    """Daily weather for every point, long format: wlat, wlon, date, variables."""
    fetch(points, first_day, last_day)
    frames = []
    for lat, lon in points[["wlat", "wlon"]].itertuples(index=False):
        for year in range(first_day.year - 1, last_day.year + 1):
            p = _cache_path(year, lat, lon)
            if p.exists():
                frames.append(pd.read_parquet(p).assign(wlat=lat, wlon=lon))
    w = pd.concat(frames, ignore_index=True).drop_duplicates(["wlat", "wlon", "date"])
    return w.sort_values(["wlat", "wlon", "date"]).reset_index(drop=True)


def weekly_features(daily: pd.DataFrame, week_starts: pd.DatetimeIndex) -> pd.DataFrame:
    """Summaries of the days *before* each week starts (no peeking into the week).

    For a week starting Monday M:
      tmax_7d   mean daily max temperature, M-7 .. M-1
      rain_7d   total precipitation,         M-7 .. M-1
      rain_30d  total precipitation,         M-30 .. M-1
      rh_7d     mean relative humidity,      M-7 .. M-1
      wind_7d   mean daily max wind speed,   M-7 .. M-1
      dry_days  days since the last day with >= 1 mm of rain (capped at 60)
    """
    out = []
    for (lat, lon), g in daily.groupby(["wlat", "wlon"], sort=False):
        g = g.set_index("date").asfreq("D")
        # value on day D summarises D-k+1 .. D; shifting the result by one day
        # and reading it at Monday M gives M-k .. M-1
        roll7 = g.rolling(7, min_periods=5)
        feats = pd.DataFrame({
            "tmax_7d": roll7["temperature_2m_max"].mean(),
            "rain_7d": roll7["precipitation_sum"].sum(),
            "rain_30d": g["precipitation_sum"].rolling(30, min_periods=25).sum(),
            "rh_7d": roll7["relative_humidity_2m_mean"].mean(),
            "wind_7d": roll7["wind_speed_10m_max"].mean(),
        })
        wet = g["precipitation_sum"] >= 1.0
        last_wet = pd.Series(np.where(wet, np.arange(len(g)), np.nan), index=g.index).ffill()
        feats["dry_days"] = np.minimum(np.arange(len(g)) - last_wet.values, 60)
        feats = feats.shift(1)  # day before Monday
        f = feats.reindex(week_starts)
        f["wlat"], f["wlon"] = lat, lon
        out.append(f.rename_axis("week_start").reset_index())
    return pd.concat(out, ignore_index=True)
