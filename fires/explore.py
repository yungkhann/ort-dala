"""Part 1: summary tables, plain-language findings, and the data the page draws.

Nothing here draws a chart. The page (fires/web/) renders everything in the
browser from the compact JSON built by `payload()`.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import shapely
from shapely.geometry import mapping
from shapely.ops import polylabel

from . import config, grid, regions

MONTHS = [calendar.month_abbr[m] for m in range(1, 13)]
DRYLANDS = {"Ulytau", "Mangystau", "Kyzylorda", "Atyrau"}  # desert / semi-desert oblasts

# Kazakh names, shown next to the English ones.
OBLAST_KK = {
    "Abai": "Абай", "Akmola": "Ақмола", "Aktobe": "Ақтөбе", "Almaty Region": "Алматы",
    "Atyrau": "Атырау", "East Kazakhstan": "Шығыс Қазақстан", "Jambyl": "Жамбыл",
    "Karaganda": "Қарағанды", "Kostanay": "Қостанай", "Kyzylorda": "Қызылорда",
    "Mangystau": "Маңғыстау", "North Kazakhstan": "Солтүстік Қазақстан",
    "Pavlodar": "Павлодар", "Turkistan": "Түркістан", "Ulytau": "Ұлытау",
    "West Kazakhstan": "Батыс Қазақстан", "Zhetisu": "Жетісу",
}

# A few major cities for map labels: (name, lat, lon, rank). Rank 1 shows first.
CITIES = [
    ("Astana", 51.169, 71.449, 1), ("Almaty", 43.238, 76.946, 1), ("Shymkent", 42.341, 69.590, 1),
    ("Karaganda", 49.806, 73.085, 2), ("Aktobe", 50.283, 57.167, 2), ("Oskemen", 49.948, 82.628, 2),
    ("Kostanay", 53.214, 63.624, 3), ("Kyzylorda", 44.853, 65.509, 3), ("Atyrau", 47.094, 51.924, 3),
    ("Pavlodar", 52.287, 76.967, 3),
]


@dataclass
class Part1:
    detections: pd.DataFrame
    cleaning: list[dict]
    region_fallback: int
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    findings: list[dict] = field(default_factory=list)
    cells: dict = field(default_factory=dict)


def add_region_and_cell(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    df = df.copy()
    df["oblast"], inside = regions.assign_oblast(df["latitude"].values, df["longitude"].values)
    row, col = grid.cell_index(df["latitude"], df["longitude"])
    df["row"], df["col"] = row, col
    df["cell"] = grid.cell_id(row, col)
    df["week_start"] = df["date"] - pd.to_timedelta(df["date"].dt.weekday, unit="D")
    return df, int((~inside).sum())


# ---------------------------------------------------------------- tables

def build_tables(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    years = sorted(df["year"].unique())
    by_month = (pd.crosstab(df["month"], df["year"])
                .reindex(range(1, 13), fill_value=0).reindex(columns=years, fill_value=0))
    by_month.index = MONTHS
    by_region = pd.crosstab(df["oblast"], df["year"]).reindex(columns=years, fill_value=0)
    by_region["Total"] = by_region.sum(axis=1)
    by_region = by_region.sort_values("Total", ascending=False)
    dn = (pd.crosstab(df["month"], df["daynight"])
          .reindex(range(1, 13), fill_value=0).reindex(columns=["Day", "Night"], fill_value=0))
    dn.index = MONTHS
    dn_frp = df.groupby("daynight")["frp"].agg(detections="size", median_frp="median",
                                               mean_frp="mean").reindex(["Day", "Night"])
    daily = (df.groupby(["year", df["date"].dt.dayofyear]).size()
             .rename("n").reset_index().rename(columns={"date": "doy"}))
    cumulative = {}
    for y in years:
        s = daily[daily["year"] == y].set_index("doy")["n"].reindex(range(1, 367), fill_value=0)
        cumulative[y] = s.cumsum()
    return {"by_month": by_month, "by_region": by_region, "daynight_month": dn,
            "daynight_frp": dn_frp, "cumulative": pd.DataFrame(cumulative)}


def concentration(df: pd.DataFrame) -> dict:
    """How few cells hold half of all detections."""
    n = len(df)
    per_cell = df["cell"].value_counts()
    half = int((per_cell.cumsum() < n / 2).sum()) + 1
    return {"n_cells": len(grid.country_cells()), "ever": int(len(per_cell)), "half": half,
            "per_cell": per_cell}


# ---------------------------------------------------------------- findings

def _pct(a: float, b: float) -> str:
    return f"{100 * a / b:.0f}%"


def build_findings(df: pd.DataFrame, t: dict[str, pd.DataFrame], conc: dict) -> list[dict]:
    """Each finding: a headline and one or two sentences, plus the visual that backs it."""
    n = len(df)
    years = sorted(df["year"].unique())
    out: list[dict] = []

    m = t["by_month"].sum(axis=1)
    best, i = max((m.iloc[k] + m.iloc[k + 1], k) for k in range(11))
    autumn = m.loc[["Sep", "Oct"]].sum()
    out.append({
        "id": "season", "visual": "months",
        "title": f"Nearly half of all detections come in {calendar.month_name[i + 1]} and "
                 f"{calendar.month_name[i + 2]}",
        "text": (f"{best:,} of {n:,} ({_pct(best, n)}) fall in those two months, when dry grass and "
                 f"crop stubble are burned after the snow melts. A smaller peak follows the harvest: "
                 f"September and October hold {_pct(autumn, n)}."),
    })

    if len(years) >= 2:
        a, b = years[-2], years[-1]
        na, nb = int((df["year"] == a).sum()), int((df["year"] == b).sum())
        reg = t["by_region"]
        top3 = (reg[b] - reg[a]).sort_values(ascending=False).head(3)
        names = list(top3.index)
        out.append({
            "id": "years", "visual": "cumulative",
            "title": f"{b} had {nb / na:.1f} times as many detections as {a}",
            "text": (f"{nb:,} against {na:,}. The gap opens in March and April, and three oblasts, "
                     f"{names[0]}, {names[1]} and {names[2]}, account for "
                     f"{_pct(top3.sum(), nb - na)} of the increase."),
        })

    reg = t["by_region"]["Total"]
    top3 = reg.head(3)
    out.append({
        "id": "oblasts", "visual": "oblasts",
        "title": f"{reg.index[0]} leads, and three oblasts hold {_pct(top3.sum(), n)} of detections",
        "text": (f"{reg.index[0]} has {reg.iloc[0]:,}, followed by {reg.index[1]} ({reg.iloc[1]:,}) and "
                 f"{reg.index[2]} ({reg.iloc[2]:,}). {reg.index[-1]}"
                 + (", an arid oblast with little to burn," if reg.index[-1] in DRYLANDS else "")
                 + f" has the fewest: {reg.iloc[-1]:,}."),
    })

    out.append({
        "id": "concentration", "visual": "cells",
        "title": f"Half of all detections fall in {conc['half']:,} squares, "
                 f"{_pct(conc['half'], conc['n_cells'])} of the country",
        "text": (f"Splitting Kazakhstan into {conc['n_cells']:,} squares of about 25 km, "
                 f"{conc['ever']:,} had at least one detection. Fires keep returning to the same "
                 f"places, which is what the forecast in Part 2 builds on."),
    })

    dn = t["daynight_frp"]
    out.append({
        "id": "daynight", "visual": "daynight",
        "title": f"{_pct(dn.loc['Day', 'detections'], n)} of detections come from the afternoon pass",
        "text": (f"The satellite crosses at about 13:30 and 01:30 local solar time. Fires seen in the "
                 f"afternoon are also hotter: their median fire radiative power is "
                 f"{dn.loc['Day', 'median_frp']:.1f} MW, against {dn.loc['Night', 'median_frp']:.1f} MW at night."),
    })
    return out


def caveats(df: pd.DataFrame) -> list[str]:
    years = sorted(df["year"].unique())
    out = [
        "A detection is one 375 m pixel that looked unusually hot on one satellite pass. One fire can "
        "produce dozens of detections and is counted again on every pass while it burns.",
        "Clouds and smoke hide fires from the satellite, so a quiet week can be a cloudy week.",
        "The satellite passes about twice a day; short fires between passes are missed.",
    ]
    if 2024 in years and 2025 in years:
        out.append("Spring 2024 brought severe flooding to northern Kazakhstan, which may have limited "
                   "spring burning that year and so explain part of the 2025 increase. This project "
                   "does not test that.")
    return out


# ---------------------------------------------------------------- page data

def _round_geom(g, tol: float, prec: float = 1e-3) -> dict:
    return mapping(shapely.set_precision(shapely.simplify(g, tol, preserve_topology=True), prec))


def payload(p: Part1) -> dict:
    """Everything the page needs, as compact JSON-ready structures."""
    df = p.detections.sort_values("frp")  # hottest last, so they draw on top
    t = p.tables
    weeks = pd.date_range(df["week_start"].min(), df["week_start"].max(), freq="7D")
    week_idx = ((df["week_start"] - weeks[0]).dt.days // 7).astype(int)
    day0 = weeks[0]
    oblast_names = sorted(config.OBLASTS)
    ob_idx = {n: i for i, n in enumerate(oblast_names)}
    hhmm = df["datetime_utc"].dt.hour * 100 + df["datetime_utc"].dt.minute
    det = {
        "lat": (df["latitude"] * 1e4).round().astype(int).tolist(),
        "lon": (df["longitude"] * 1e4).round().astype(int).tolist(),
        "w": week_idx.tolist(),
        "d": (df["date"] - day0).dt.days.astype(int).tolist(),
        "t": hhmm.astype(int).tolist(),
        "frp": (df["frp"] * 10).round().astype(int).tolist(),
        "o": df["oblast"].map(ob_idx).astype(int).tolist(),
        "n": (df["daynight"] == "Night").astype(int).tolist(),
    }
    counts = df.groupby(week_idx).size().reindex(range(len(weeks)), fill_value=0)

    names, geoms = regions.load_oblasts()
    kz = regions.load_country()
    oblast_fc = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": nm},
         "geometry": _round_geom(g, 0.01)} for nm, g in zip(names, geoms)]}
    labels = []
    for nm, g in zip(names, geoms):
        pt = polylabel(max(getattr(g, "geoms", [g]), key=lambda x: x.area), 0.05)
        labels.append({"name": nm, "kk": OBLAST_KK.get(nm, ""), "lat": round(pt.y, 3),
                       "lon": round(pt.x, 3), "area": round(g.area, 2)})
    kz_simple = shapely.simplify(kz, 0.01, preserve_topology=True)
    minx, miny, maxx, maxy = kz.bounds

    conc = p.cells
    per_cell = conc["per_cell"]
    top = per_cell.head(conc["half"])
    deg = config.GRID_DEG

    def cells_of(idx) -> list[list[int]]:
        rc = [tuple(map(int, c.split("_"))) for c in idx]
        return [[r, c] for r, c in rc]

    by_region = t["by_region"]
    years = [int(y) for y in by_region.columns if y != "Total"]
    dn = t["daynight_frp"]
    cum = t["cumulative"]
    return {
        "years": years,
        "weeks": [w.strftime("%Y-%m-%d") for w in weeks],
        "weekCounts": counts.astype(int).tolist(),
        "day0": day0.strftime("%Y-%m-%d"),
        "oblastNames": oblast_names,
        "det": det,
        "bounds": [round(minx, 3), round(miny, 3), round(maxx, 3), round(maxy, 3)],
        "outline": mapping(shapely.set_precision(kz_simple, 1e-3)),
        "oblasts": oblast_fc,
        "labels": labels,
        "cities": [{"name": c[0], "lat": c[1], "lon": c[2], "rank": c[3]} for c in CITIES],
        "months": {"labels": MONTHS, "series": {str(y): t["by_month"][y].astype(int).tolist() for y in years}},
        "cumulative": {str(y): cum[y].iloc[:366 if calendar.isleap(y) else 365].astype(int).tolist()
                       for y in years},
        "regions": [{"name": nm, "kk": OBLAST_KK.get(nm, ""),
                     **{str(y): int(r[y]) for y in years}, "total": int(r["Total"])}
                    for nm, r in by_region.iterrows()],
        "cells": {"deg": deg, "top": cells_of(top.index), "other": cells_of(per_cell.index[conc["half"]:]),
                  "topShare": round(float(top.sum() / len(df)), 3), "half": conc["half"],
                  "nCells": conc["n_cells"], "ever": conc["ever"]},
        "daynight": {k: {"n": int(dn.loc[k, "detections"]), "median": round(float(dn.loc[k, "median_frp"]), 1)}
                     for k in ["Day", "Night"]},
        "findings": p.findings,
        "caveats": caveats(p.detections),
        "cleaning": p.cleaning,
        "regionFallback": p.region_fallback,
        "total": int(len(df)),
        "raw": int(p.cleaning[0]["rows_before"]),
        "sources": sorted(df["source_file"].unique().tolist()),
    }


def run(df: pd.DataFrame, cleaning: list[dict]) -> Part1:
    df, fallback = add_region_and_cell(df)
    p = Part1(detections=df, cleaning=cleaning, region_fallback=fallback)
    p.tables = build_tables(df)
    p.cells = concentration(df)
    p.findings = build_findings(df, p.tables, p.cells)
    return p
