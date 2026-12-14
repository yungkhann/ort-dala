"""Find, extract, load and clean the FIRMS hot-pixel detections.

A FIRMS row is one *detection*: a 375 m satellite pixel that looked hotter than
its surroundings during one overpass. One fire can light up many pixels, and a
long fire shows up on many days, so counts here are detections (hot pixels),
never "number of fires".
"""

from __future__ import annotations

import re
import shutil
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

from . import config

# viirs-snpp_2024_Kazakhstan.csv  ->  product "viirs-snpp", year 2024
_NAME_RE = re.compile(r"(?P<product>[a-z0-9-]+)_(?P<year>\d{4})_(?P<country>[A-Za-z_ ]+)\.csv$")


def _country_tag() -> str:
    return config.COUNTRY.replace(" ", "_")


def download_country_csvs(years: list[int], raw_dir: Path = config.RAW_DIR) -> list[Path]:
    """Download the per-country yearly CSV straight from FIRMS (a few MB each)."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    for year in years:
        url = config.FIRMS_COUNTRY_CSV_URL.format(year=year, country=_country_tag())
        dest = raw_dir / Path(url).name
        if dest.exists():
            print(f"  already have {dest.name}")
        else:
            print(f"  downloading {url}")
            # write to a .part file and rename only when complete, so an
            # interrupted download is never mistaken for a finished one
            part = dest.with_name(dest.name + ".part")
            try:
                with urllib.request.urlopen(url, timeout=120) as resp, open(part, "wb") as out:
                    shutil.copyfileobj(resp, out)
            except BaseException:
                part.unlink(missing_ok=True)
                raise
            part.replace(dest)
        saved.append(dest)
    return saved


def collect_country_csvs(raw_dir: Path = config.RAW_DIR) -> list[Path]:
    """Return one Kazakhstan CSV per (product, year), extracting from zips if needed.

    Looks in raw_dir for
      * all-countries zips: only the members named *_Kazakhstan.csv are
        extracted (into raw_dir/extracted), the rest is left inside the zip;
      * Kazakhstan CSVs that are already extracted.
    Works for any number of years.
    """
    raw_dir.mkdir(parents=True, exist_ok=True)
    suffix = f"_{_country_tag()}.csv"
    found: dict[tuple[str, int], Path] = {}

    for zpath in sorted(raw_dir.glob("*.zip")):
        with zipfile.ZipFile(zpath) as zf:
            members = [m for m in zf.namelist() if m.endswith(suffix)]
            for member in members:
                dest = config.EXTRACTED_DIR / Path(member).name
                if not dest.exists():
                    config.EXTRACTED_DIR.mkdir(parents=True, exist_ok=True)
                    with zf.open(member) as src, open(dest, "wb") as out:
                        shutil.copyfileobj(src, out)
                    print(f"  extracted {member} from {zpath.name}")
        if not members:
            print(f"  warning: no {suffix} inside {zpath.name}")

    for csv in sorted(raw_dir.rglob(f"*{suffix}")):
        m = _NAME_RE.search(csv.name)
        if not m:
            continue
        key = (m["product"], int(m["year"]))
        found.setdefault(key, csv)  # same file in two places: keep the first

    return [found[k] for k in sorted(found)]


def load_raw(paths: list[Path]) -> pd.DataFrame:
    """Read and stack the yearly CSVs, checking the columns we rely on exist."""
    if not paths:
        raise FileNotFoundError(
            f"No *_{_country_tag()}.csv files or all-countries zips in {config.RAW_DIR}. "
            "Run `python run.py download` or drop the FIRMS files there."
        )
    frames = []
    for p in paths:
        df = pd.read_csv(p, dtype={"acq_time": str, "confidence": str, "daynight": str})
        missing = [c for c in config.REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            raise ValueError(f"{p.name} is missing columns {missing}; has {list(df.columns)}")
        df["source_file"] = p.name
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def _is_low_confidence(conf: pd.Series) -> pd.Series:
    """VIIRS uses l/n/h; MODIS uses 0-100. Handle both."""
    as_num = pd.to_numeric(conf, errors="coerce")
    text_low = conf.astype(str).str.strip().str.lower().isin(config.DROP_CONFIDENCE)
    num_low = as_num.notna() & (as_num < config.NUMERIC_CONFIDENCE_MIN)
    return text_low | num_low


def clean(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    """Apply the filters in order and record how many rows each one removes."""
    steps: list[dict] = []
    df = raw

    def record(name: str, why: str, before: int, after: int) -> None:
        steps.append({"step": name, "why": why, "rows_before": before,
                      "removed": before - after, "rows_after": after})

    n = len(df)
    df = df.drop_duplicates(subset=["latitude", "longitude", "acq_date", "acq_time"])
    record("Drop duplicate rows", "same pixel, date and time listed twice", n, len(df))

    n = len(df)
    df = df[df["type"] == config.KEEP_TYPE]
    record("Keep type = 0 only",
           "drops static land sources (gas flares, industry), volcanoes and offshore", n, len(df))

    n = len(df)
    df = df[~_is_low_confidence(df["confidence"])]
    record("Drop low confidence", "confidence = l (low)", n, len(df))

    df = df.copy()
    hhmm = df["acq_time"].astype(str).str.zfill(4)
    df["datetime_utc"] = pd.to_datetime(df["acq_date"] + " " + hhmm, format="%Y-%m-%d %H%M")
    df["date"] = df["datetime_utc"].dt.normalize()
    df["year"] = df["date"].dt.year
    df["month"] = df["date"].dt.month
    df["daynight"] = df["daynight"].str.upper().map({"D": "Day", "N": "Night"})
    keep = ["latitude", "longitude", "datetime_utc", "date", "year", "month",
            "daynight", "confidence", "frp", "bright_ti4", "source_file"]
    df = df[[c for c in keep if c in df.columns]].reset_index(drop=True)
    return df, steps
