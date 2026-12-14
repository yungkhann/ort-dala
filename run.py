"""Command-line entry point.

    python run.py download --years 2024 2025   # fetch Kazakhstan CSVs from FIRMS
    python run.py explore                      # Part 1 only: clean, explore, write the report
    python run.py predict                      # Parts 1 and 2: adds the forecast to the report
"""

from __future__ import annotations

import argparse

import pandas as pd

from fires import config, data, explore, model, report


def cmd_download(args) -> None:
    data.download_country_csvs(args.years)


def load_clean() -> tuple[pd.DataFrame, list[dict]]:
    paths = data.collect_country_csvs()
    print("Input files:\n  " + "\n  ".join(p.name for p in paths))
    df, steps = data.clean(data.load_raw(paths))
    print("Cleaning:")
    for s in steps:
        print(f"  {s['step']:<22} removed {s['removed']:>7,}  ->  {s['rows_after']:,} rows")
    return df, steps


def run_part1() -> explore.Part1:
    df, steps = load_clean()
    print("Exploring...")
    p1 = explore.run(df, steps)
    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    p1.detections.to_parquet(config.PROCESSED_DIR / "detections_clean.parquet", index=False)
    tables_dir = config.OUTPUT_DIR / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)
    for name, t in p1.tables.items():
        t.to_csv(tables_dir / f"{name}.csv")
    pd.DataFrame(p1.cleaning).to_csv(tables_dir / "cleaning.csv", index=False)
    print("Findings:")
    for f in p1.findings:
        print(f"  - {f['title']}")
    return p1


def cmd_explore(args) -> None:
    p1 = run_part1()
    report.write(report.build(explore.payload(p1)))


def cmd_predict(args) -> None:
    p1 = run_part1()
    p2 = model.run(p1.detections)
    p2.table.to_parquet(config.PROCESSED_DIR / "model_table.parquet", index=False)
    tables_dir = config.OUTPUT_DIR / "tables"
    p2.metrics.to_csv(tables_dir / "test_metrics.csv", index=False)
    p2.val_metrics.to_csv(tables_dir / "validation_metrics.csv", index=False)
    p2.importance.to_csv(tables_dir / "feature_importance.csv", index=False)
    pd.DataFrame(p2.tuning).to_csv(tables_dir / "tuning.csv", index=False)
    print("Test block:")
    print(p2.metrics.round(3).to_string(index=False))
    report.write(report.build({**explore.payload(p1), "part2": model.payload(p2)}))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("download", help="download yearly Kazakhstan CSVs from NASA FIRMS")
    d.add_argument("--years", type=int, nargs="+", default=[2024, 2025])
    d.set_defaults(func=cmd_download)
    e = sub.add_parser("explore", help="Part 1: clean, explore and write outputs/report.html")
    e.set_defaults(func=cmd_explore)
    pr = sub.add_parser("predict", help="Parts 1 and 2: also train the forecast and add it to the report")
    pr.set_defaults(func=cmd_predict)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
