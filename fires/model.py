"""Part 2: will a 0.25-degree cell have at least one detection next week?

One row = one grid cell in one week (Monday to Sunday). Every feature for the
week starting on Monday M uses only information from before M.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, precision_recall_curve

from . import config, grid, weather

SEASON_HALF_WIDTH = 2      # "same season last year" = weeks t-52-2 .. t-52+2
NEVER_CAP = 60             # weeks since last detection, capped
TEST_START_MONTH = 5       # latest year: tune on Jan-Apr, test on May onwards

BASE_FEATURES = [
    "lat", "lon", "week_of_year",
    "cell_lag1", "cell_lag2", "cell_sum4", "cell_sum12", "cell_weeks_since", "cell_hist_rate",
    "nb_lag1", "nb_sum4", "ring2_sum4", "country_lag1",
    "tmax_7d", "rain_7d", "rain_30d", "rh_7d", "wind_7d", "dry_days",
]
OPTIONAL_FEATURES = ["cell_prev_year_season"]  # used only if training rows have it

FEATURE_NOTES = {
    "lat": "latitude of the cell centre",
    "lon": "longitude of the cell centre",
    "week_of_year": "week of the year, 1-53 (the season)",
    "cell_lag1": "detections in the cell last week",
    "cell_lag2": "detections in the cell two weeks ago",
    "cell_sum4": "detections in the cell over the last 4 weeks",
    "cell_sum12": "detections in the cell over the last 12 weeks",
    "cell_weeks_since": "weeks since the cell last had a detection (capped at 60)",
    "cell_hist_rate": "share of all earlier weeks in which the cell had a detection",
    "nb_lag1": "detections last week in the 8 neighbouring cells",
    "nb_sum4": "detections over the last 4 weeks in the 8 neighbouring cells",
    "ring2_sum4": "detections over the last 4 weeks in the next ring out (16 cells)",
    "country_lag1": "detections across all of Kazakhstan last week",
    "tmax_7d": "mean daily maximum temperature over the 7 days before the week (°C)",
    "rain_7d": "rain over the 7 days before the week (mm)",
    "rain_30d": "rain over the 30 days before the week (mm)",
    "rh_7d": "mean relative humidity over the 7 days before the week (%)",
    "wind_7d": "mean daily maximum wind over the 7 days before the week (km/h)",
    "dry_days": "days since the last day with at least 1 mm of rain (capped at 60)",
    "cell_prev_year_season": "detections in the cell in the same ±2 weeks one year earlier",
}


# Short plain names for sentences on the page.
FEATURE_SHORT = {
    "cell_weeks_since": "how long since the square last burned",
    "cell_hist_rate": "how often it has burned before",
    "week_of_year": "the time of year",
    "nb_lag1": "last week's fires next door",
    "nb_sum4": "the last month's fires next door",
    "country_lag1": "last week's national total",
}


@dataclass
class Part2:
    table: pd.DataFrame
    features: list[str]
    split: dict
    params: dict
    tuning: list[dict]
    threshold: float
    metrics: pd.DataFrame
    val_metrics: pd.DataFrame
    importance: pd.DataFrame
    pr_curves: dict
    weekly_map: dict
    dropped_outside: int
    ablation: dict = field(default_factory=dict)


# ---------------------------------------------------------------- the table

def _shift_sum(a: np.ndarray, lags: range) -> np.ndarray:
    """out[t] = sum of a[t-k] for k in lags; NaN where any lag is before the data."""
    out = np.zeros(a.shape, dtype=float)
    for k in lags:
        s = np.full(a.shape, np.nan)
        s[k:] = a[:-k] if k else a
        out = out + s
    return out


def _neighbour_sum(a: np.ndarray, radius: int, inner: int = 0) -> np.ndarray:
    """Sum over cells within `radius` (Chebyshev), excluding those within `inner`."""
    T, R, C = a.shape
    pad = np.pad(a, ((0, 0), (radius, radius), (radius, radius)))
    out = np.zeros(a.shape, dtype=float)
    for dr in range(-radius, radius + 1):
        for dc in range(-radius, radius + 1):
            if max(abs(dr), abs(dc)) <= inner:
                continue
            out += pad[:, radius + dr:radius + dr + R, radius + dc:radius + dc + C]
    return out


def build_table(det: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """One row per (cell inside Kazakhstan, complete week), with label and features."""
    cells = grid.country_cells()
    r0, c0 = cells["row"].min() - 2, cells["col"].min() - 2
    R, C = cells["row"].max() - r0 + 3, cells["col"].max() - c0 + 3

    last_day = det["date"].max()
    weeks = pd.date_range(det["week_start"].min(), det["week_start"].max(), freq="7D")
    weeks = weeks[weeks + pd.Timedelta(days=6) <= last_day]  # complete weeks only
    T = len(weeks)

    inside = det.set_index(["row", "col"]).index.isin(cells.set_index(["row", "col"]).index)
    dropped = int((~inside).sum())
    d = det[inside & det["week_start"].isin(weeks)]
    counts = np.zeros((T, R, C), dtype=float)
    wi = ((d["week_start"] - weeks[0]).dt.days // 7).to_numpy()
    np.add.at(counts, (wi, d["row"].to_numpy() - r0, d["col"].to_numpy() - c0), 1)

    # history features: every one is built from weeks strictly before t
    lag1 = _shift_sum(counts, range(1, 2))
    lag2 = _shift_sum(counts, range(2, 3))
    sum4 = _shift_sum(counts, range(1, 5))
    sum12 = _shift_sum(counts, range(1, 13))
    any_ = (counts > 0).astype(float)
    past_weeks = np.arange(T, dtype=float)[:, None, None]
    hist_rate = np.where(past_weeks > 0,
                         np.concatenate([np.zeros((1, R, C)), np.cumsum(any_, axis=0)[:-1]]) / np.maximum(past_weeks, 1),
                         np.nan)
    since = np.full((T, R, C), np.nan)
    last_seen = np.full((R, C), -1e9)
    for t in range(T):
        since[t] = np.minimum(t - last_seen, NEVER_CAP) if t > 0 else np.nan
        last_seen = np.where(counts[t] > 0, t, last_seen)
    nb_counts1 = _neighbour_sum(counts, 1)
    nb_lag1 = _shift_sum(nb_counts1, range(1, 2))
    nb_sum4 = _shift_sum(nb_counts1, range(1, 5))
    ring2_sum4 = _shift_sum(_neighbour_sum(counts, 2, inner=1), range(1, 5))
    country = counts.sum(axis=(1, 2))
    country_lag1 = np.concatenate([[np.nan], country[:-1]])
    lo, hi = 52 - SEASON_HALF_WIDTH, 52 + SEASON_HALF_WIDTH
    prev_season = _shift_sum(counts, range(lo, hi + 1)) if T > hi else np.full((T, R, C), np.nan)

    ri, ci = cells["row"].to_numpy() - r0, cells["col"].to_numpy() - c0
    n = len(cells)
    tab = pd.DataFrame({
        "week_start": np.repeat(weeks.values.astype("datetime64[ns]"), n),
        "row": np.tile(cells["row"].to_numpy(), T),
        "col": np.tile(cells["col"].to_numpy(), T),
        "lat": np.tile(cells["lat"].to_numpy(), T),
        "lon": np.tile(cells["lon"].to_numpy(), T),
    })
    take = lambda a: a[:, ri, ci].reshape(-1)  # noqa: E731
    tab["detections"] = take(counts).astype(int)
    tab["label"] = (tab["detections"] > 0).astype(int)
    tab["week_of_year"] = pd.DatetimeIndex(tab["week_start"]).isocalendar().week.to_numpy().astype(int)
    tab["cell_lag1"] = take(lag1)
    tab["cell_lag2"] = take(lag2)
    tab["cell_sum4"] = take(sum4)
    tab["cell_sum12"] = take(sum12)
    tab["cell_weeks_since"] = take(since)
    tab["cell_hist_rate"] = take(hist_rate)
    tab["nb_lag1"] = take(nb_lag1)
    tab["nb_sum4"] = take(nb_sum4)
    tab["ring2_sum4"] = take(ring2_sum4)
    tab["country_lag1"] = np.repeat(country_lag1, n)
    tab["cell_prev_year_season"] = take(prev_season)

    # weather: each cell uses the 1-degree weather square it sits in
    tab["wlat"], tab["wlon"] = weather.weather_point(tab["lat"], tab["lon"])
    points = tab[["wlat", "wlon"]].drop_duplicates()
    daily = weather.load(points, weeks[0].date(), (weeks[-1] + pd.Timedelta(days=6)).date())
    wf = weather.weekly_features(daily, weeks)
    wf["week_start"] = wf["week_start"].astype("datetime64[ns]")
    tab = tab.merge(wf, on=["week_start", "wlat", "wlon"], how="left")
    return tab, dropped


# ---------------------------------------------------------------- split

def make_split(tab: pd.DataFrame) -> dict:
    """Train on all earlier years; tune on Jan-Apr of the latest year; test on the rest."""
    latest = int(pd.DatetimeIndex(tab["week_start"]).year.max())

    def first_monday(y: int, m: int) -> pd.Timestamp:
        d = pd.Timestamp(y, m, 1)
        return d + pd.Timedelta(days=(7 - d.weekday()) % 7)

    val_start = first_monday(latest, 1)
    test_start = first_monday(latest, TEST_START_MONTH)
    ws = tab["week_start"]
    return {
        "train": ws < val_start, "val": (ws >= val_start) & (ws < test_start), "test": ws >= test_start,
        "dates": {"train": (ws.min(), val_start - pd.Timedelta(days=1)),
                  "val": (val_start, test_start - pd.Timedelta(days=1)),
                  "test": (test_start, ws.max() + pd.Timedelta(days=6))},
    }


# ---------------------------------------------------------------- metrics

def _at_threshold(y: np.ndarray, flagged: np.ndarray) -> dict:
    tp = int((flagged & (y == 1)).sum())
    fp = int((flagged & (y == 0)).sum())
    fn = int((~flagged & (y == 1)).sum())
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0,
            "flagged": int(flagged.sum()), "hits": tp, "false_alarms": fp, "misses": fn}


def baseline_scores(df: pd.DataFrame) -> dict[str, np.ndarray]:
    return {
        "Seasonal history": df["cell_prev_year_season"].fillna(0).to_numpy(),
        "Last week": df["cell_lag1"].fillna(0).to_numpy(),
    }


def evaluate(df: pd.DataFrame, prob: np.ndarray, threshold: float) -> tuple[pd.DataFrame, dict]:
    y = df["label"].to_numpy()
    rows, curves = [], {}
    base = baseline_scores(df)
    entries = [("LightGBM", prob, prob >= threshold)] + [(k, v, v >= 1) for k, v in base.items()]
    for name, score, flagged in entries:
        rows.append({"model": name, "pr_auc": average_precision_score(y, score), **_at_threshold(y, flagged)})
        p, r, _ = precision_recall_curve(y, score)
        keep = np.unique(np.linspace(0, len(p) - 1, min(len(p), 300)).astype(int))
        curves[name] = {"precision": np.round(p[keep], 4).tolist(), "recall": np.round(r[keep], 4).tolist()}
    # fair comparison: the model flagging exactly as many cell-weeks as "last week" does
    k = int((base["Last week"] >= 1).sum())
    top = np.zeros(len(y), dtype=bool)
    top[np.argsort(-prob, kind="stable")[:k]] = True
    rows.append({"model": "LightGBM, same number flagged as Last week",
                 "pr_auc": np.nan, **_at_threshold(y, top)})
    out = pd.DataFrame(rows)
    out.attrs["base_rate"] = float(y.mean())
    return out, curves


# ---------------------------------------------------------------- training

PARAM_GRID = [
    {"num_leaves": nl, "min_child_samples": mcs}
    for nl in (15, 31, 63) for mcs in (20, 100)
]
FIXED = dict(objective="binary", learning_rate=0.05, feature_fraction=0.8, bagging_fraction=0.8,
             bagging_freq=1, lambda_l2=1.0, verbose=-1, seed=42, deterministic=True,
             force_col_wise=True, num_threads=0)


def train(tab: pd.DataFrame, split: dict) -> tuple[lgb.Booster, list[str], dict, list[dict]]:
    features = BASE_FEATURES + [f for f in OPTIONAL_FEATURES if tab.loc[split["train"], f].notna().any()]
    tr, va = tab[split["train"]], tab[split["val"]]
    dtr = lgb.Dataset(tr[features], tr["label"], free_raw_data=False)
    dva = lgb.Dataset(va[features], va["label"], reference=dtr, free_raw_data=False)
    results, best = [], None
    for g in PARAM_GRID:
        params = {**FIXED, **g, "metric": "average_precision"}
        booster = lgb.train(params, dtr, num_boost_round=3000, valid_sets=[dva],
                            callbacks=[lgb.early_stopping(100, verbose=False)])
        ap = booster.best_score["valid_0"]["average_precision"]
        results.append({**g, "best_rounds": booster.best_iteration, "val_pr_auc": round(ap, 4)})
        print(f"    num_leaves={g['num_leaves']:>3} min_child_samples={g['min_child_samples']:>3} "
              f"-> {booster.best_iteration:>4} trees, validation PR-AUC {ap:.4f}")
        if best is None or ap > best[0]:
            best = (ap, booster, {**g, "best_rounds": booster.best_iteration})
    return best[1], features, best[2], results


def pick_threshold(y: np.ndarray, prob: np.ndarray) -> float:
    """The probability cut-off with the best F1 on the validation block."""
    p, r, t = precision_recall_curve(y, prob)
    f1 = np.where(p + r > 0, 2 * p * r / np.maximum(p + r, 1e-12), 0)[:-1]
    return float(t[int(np.argmax(f1))])


# ---------------------------------------------------------------- map data

def weekly_outcomes(df: pd.DataFrame, flagged: np.ndarray) -> dict:
    """Per test week: cells flagged and/or burned. 1 = hit, 2 = missed, 3 = false alarm."""
    d = df.assign(flag=flagged)
    d = d[(d["flag"]) | (d["label"] == 1)]
    cat = np.where(d["flag"] & (d["label"] == 1), 1, np.where(d["label"] == 1, 2, 3))
    d = d.assign(cat=cat)
    weeks = sorted(df["week_start"].unique())
    out = {"weeks": [pd.Timestamp(w).strftime("%Y-%m-%d") for w in weeks], "cells": []}
    for w in weeks:
        g = d[d["week_start"] == w]
        out["cells"].append(np.stack([g["row"], g["col"], g["cat"]], axis=1).astype(int).tolist())
    return out


WEATHER_FEATURES = ["tmax_7d", "rain_7d", "rain_30d", "rh_7d", "wind_7d", "dry_days"]


def without_weather(tab: pd.DataFrame, split: dict, features: list[str], params: dict) -> dict:
    """Same settings, weather features removed: how much does weather add?"""
    feats = [f for f in features if f not in WEATHER_FEATURES]
    tr, va, te = tab[split["train"]], tab[split["val"]], tab[split["test"]]
    dtr = lgb.Dataset(tr[feats], tr["label"])
    dva = lgb.Dataset(va[feats], va["label"], reference=dtr)
    g = {k: params[k] for k in ("num_leaves", "min_child_samples")}
    b = lgb.train({**FIXED, **g, "metric": "average_precision"}, dtr, num_boost_round=3000,
                  valid_sets=[dva], callbacks=[lgb.early_stopping(100, verbose=False)])
    prob = b.predict(te[feats], num_iteration=b.best_iteration)
    return {"test_pr_auc": round(float(average_precision_score(te["label"], prob)), 4),
            "val_pr_auc": round(float(b.best_score["valid_0"]["average_precision"]), 4)}


def run(det: pd.DataFrame) -> Part2:
    print("Building the cell-week table...")
    tab, dropped = build_table(det)
    split = make_split(tab)
    for k in ("train", "val", "test"):
        s = tab[split[k]]
        print(f"  {k:<5} {split['dates'][k][0]:%d %b %Y} – {split['dates'][k][1]:%d %b %Y}: "
              f"{len(s):,} rows, {s['label'].mean():.2%} positive")
    print("Tuning LightGBM on the validation block...")
    booster, features, params, tuning = train(tab, split)
    va, te = tab[split["val"]], tab[split["test"]]
    p_val = booster.predict(va[features], num_iteration=params["best_rounds"])
    threshold = pick_threshold(va["label"].to_numpy(), p_val)
    p_test = booster.predict(te[features], num_iteration=params["best_rounds"])
    val_metrics, _ = evaluate(va, p_val, threshold)
    metrics, curves = evaluate(te, p_test, threshold)
    imp = pd.DataFrame({"feature": features,
                        "gain": booster.feature_importance("gain", iteration=params["best_rounds"])})
    imp["share"] = imp["gain"] / imp["gain"].sum()
    imp = imp.sort_values("share", ascending=False).reset_index(drop=True)
    ablation = without_weather(tab, split, features, params)
    print(f"  without weather: test PR-AUC {ablation['test_pr_auc']:.4f}")
    tab["split"] = np.select([split["train"], split["val"], split["test"]], ["train", "val", "test"], default="")
    tab["prob"] = np.nan
    tab.loc[split["val"], "prob"] = p_val
    tab.loc[split["test"], "prob"] = p_test
    return Part2(table=tab, features=features, split=split["dates"], params=params, tuning=tuning,
                 threshold=threshold, metrics=metrics, val_metrics=val_metrics, importance=imp,
                 pr_curves=curves, weekly_map=weekly_outcomes(te, p_test >= threshold),
                 dropped_outside=dropped, ablation=ablation)


def payload(p: Part2) -> dict:
    m = p.metrics
    te = p.table[p.table["split"] == "test"]
    by_week = (te.assign(flag=te["prob"] >= p.threshold)
               .groupby("week_start").agg(actual=("label", "sum"), flagged=("flag", "sum"))
               .reset_index())
    pos = te[te["label"] == 1]
    quiet = pos["cell_sum4"].fillna(0) == 0
    flag = pos["prob"] >= p.threshold
    new_fires = {"share": round(float(quiet.mean()), 4), "n": int(len(pos)),
                 "recall_quiet": round(float(flag[quiet].mean()), 4),
                 "recall_active": round(float(flag[~quiet].mean()), 4)}
    return {
        "newFires": new_fires,
        "split": {k: [a.strftime("%Y-%m-%d"), b.strftime("%Y-%m-%d")] for k, (a, b) in p.split.items()},
        "rows": {k: int((p.table["split"] == k).sum()) for k in ("train", "val", "test")},
        "positiveRate": {k: round(float(p.table.loc[p.table["split"] == k, "label"].mean()), 4)
                         for k in ("train", "val", "test")},
        "threshold": round(p.threshold, 4),
        "params": p.params,
        "metrics": [{k: (None if (isinstance(v, float) and np.isnan(v)) else (round(v, 4) if isinstance(v, float) else v))
                     for k, v in r.items()} for r in m.to_dict("records")],
        "valMetrics": [{k: (None if (isinstance(v, float) and np.isnan(v)) else (round(v, 4) if isinstance(v, float) else v))
                        for k, v in r.items()} for r in p.val_metrics.to_dict("records")],
        "baseRate": round(m.attrs["base_rate"], 4),
        "curves": p.pr_curves,
        "importance": [{"feature": r.feature, "share": round(float(r.share), 4),
                        "note": FEATURE_NOTES.get(r.feature, ""),
                        "short": FEATURE_SHORT.get(r.feature, FEATURE_NOTES.get(r.feature, ""))}
                       for r in p.importance.itertuples()],
        "weekly": p.weekly_map,
        "weeklyCounts": {"weeks": by_week["week_start"].dt.strftime("%Y-%m-%d").tolist(),
                         "actual": by_week["actual"].astype(int).tolist(),
                         "flagged": by_week["flagged"].astype(int).tolist()},
        "deg": config.GRID_DEG,
        "droppedOutside": p.dropped_outside,
        "noWeather": p.ablation,
        "tuning": p.tuning,
        "features": p.features,
    }

