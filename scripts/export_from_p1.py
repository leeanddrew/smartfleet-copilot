"""Export the small set of Project 1 artifacts that SmartFleet Copilot needs.

Run once from this repo, pointing at a local checkout of the Project 1 repo
(github.com/leeanddrew/ai-edge-nyc-taxi-demand) in which `python build_dataset.py`
and `notebooks/modeling.ipynb` have been run, so that `data/model_table.csv[.gz]`
and `results/cache/` exist:

    python scripts/export_from_p1.py --p1 ../ai-edge-nyc-taxi-demand

Writes to data/p1/ (committed, ~20 MB, so nobody has to rebuild the 2.5 GB P1 pipeline):

    forecasts_test.parquet   test year (Sep 2025 - Aug 2026), one row per zone-hour:
                             actual pickups + Project 1 forecasts (eval harness only sees actuals)
    cv_residuals.parquet     out-of-fold day-ahead GBM forecasts for the CV months (Mar - Aug 2025),
                             used to size forecast-error quantiles for the cab rule (no test data)
    history_hourly.parquet   every zone-hour Jan 2023 - Aug 2026: pickups, four-week normal,
                             alert flags, holiday flag; the raw material for analog-day cards
    ride_values.parquet      Project 1 value of a missed ride per zone x hour-of-day
    zones.csv                the 49 modelled zones
    manifest.json            provenance (P1 commit, input hash) + validation checks

The script re-computes Project 1's yearly error cost for the gradient-boosting model and the
four-week average and stops if they do not match the published README figures.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

GBM_DAYAHEAD = "Gradient boosting (HGB) without weather (honest day-ahead)"
COLS_TEST = {  # P1 column -> exported column
    "Gradient boosting (HGB) without weather (honest day-ahead)": "gbm_dayahead",
    "Gradient boosting (HGB)": "gbm_obs_weather",
    "Poisson GLM (log link)": "poisson_glm",
    "Four-week average": "four_week_avg",
    "Previous-week naive": "prev_week",
    "Previous-day naive": "prev_day",
}
ABL_KEY = "all planned − weather (honest day-ahead)"  # CV predictions of the day-ahead GBM
VAL_MONTHS = pd.period_range("2025-03", "2025-08", freq="M")

# Project 1 cost model (notebook section 9)
RIDES_PER_CAB_HOUR = 2.5
IDLE_COST_PER_HOUR = 17.00 + (0.1300 + 0.1104) * 7.0
PASS_THROUGH = {"Manhattan": 0.50 + 1.00 + 2.50 + 0.75, "Queens": 0.50 + 1.00 + 2.50 + 0.75 + 2.00}
P1_PUBLISHED_COST = {"gbm_obs_weather": 99.3e6, "four_week_avg": 129.2e6}  # README table 4.2


def load_cv_cache(path):
    """The CV cache pickles P1's TorchMLPRegressor; a stub class lets it unpickle without torch."""
    import __main__

    class TorchMLPRegressor:  # noqa: D401 - stub only
        def __setstate__(self, state):
            self.__dict__.update(state if isinstance(state, dict) else {})

    __main__.TorchMLPRegressor = TorchMLPRegressor
    return joblib.load(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--p1", type=Path, required=True, help="path to the Project 1 repo checkout")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "p1")
    args = ap.parse_args()
    p1, out = args.p1.resolve(), args.out
    out.mkdir(parents=True, exist_ok=True)

    table = next(p for p in [p1 / "data/model_table.csv.gz", p1 / "data/model_table.csv"] if p.exists())
    cache = p1 / "results" / "cache"
    preds_path = cache / "test_predictions.parquet"
    cv_path = sorted(cache.glob("cv_*.joblib"))[-1]

    print(f"reading {table.name} ...")
    df = pd.read_csv(table, parse_dates=["ts_hour"]).sort_values(["ts_hour", "zone_id"]).reset_index(drop=True)
    zone_names = df[["zone_id", "zone_name", "borough"]].drop_duplicates().sort_values("zone_id")
    assert len(zone_names) == 49

    # ---- 1. test-year forecasts
    tp = pd.read_parquet(preds_path)
    fc = tp[["zone_id", "ts_hour", "pickups"] + list(COLS_TEST)].rename(columns=COLS_TEST)
    for c in COLS_TEST.values():
        fc[c] = fc[c].astype("float32")
    fc["pickups"] = fc["pickups"].astype("int32")
    fc["zone_id"] = fc["zone_id"].astype("int16")

    # ---- 2. CV out-of-fold residuals (rows rebuilt exactly as in the notebook's FOLDS)
    cv = load_cv_cache(cv_path)
    dev = df[df.split == "dev"].reset_index(drop=True)
    parts = []
    for i, m in enumerate(VAL_MONTHS):
        va = dev[(dev.ts_hour >= m.start_time) & (dev.ts_hour < (m + 1).start_time)]
        y = cv["y_cv"][i]
        assert len(va) == len(y) and np.array_equal(va.pickups.to_numpy(), y), f"fold {m} misaligned"
        parts.append(va[["zone_id", "ts_hour", "pickups"]].assign(gbm_dayahead=cv["abl_pred"][ABL_KEY][i]))
    cvr = pd.concat(parts, ignore_index=True)
    cvr["gbm_dayahead"] = cvr["gbm_dayahead"].astype("float32")
    cvr["zone_id"] = cvr["zone_id"].astype("int16")

    # ---- 3. hourly history for day cards
    hist_cols = ["zone_id", "ts_hour", "split", "pickups", "same_hour_4wk", "is_holiday", "is_minor_holiday",
                 "alert_winter", "alert_heat", "alert_cold", "alert_wind", "alert_flood"]
    hist = df[hist_cols].copy()
    hist["zone_id"] = hist["zone_id"].astype("int16")
    hist["pickups"] = hist["pickups"].astype("int32")
    hist["same_hour_4wk"] = hist["same_hour_4wk"].astype("float32")
    for c in hist_cols[5:]:
        hist[c] = hist[c].astype("int8")

    # ---- 4. ride values, exactly as P1 section 9 (computed over the test year)
    test = df[df.split == "test"].reset_index(drop=True)
    w = test.dropna(subset=["fare_lag_h"]).assign(x=lambda g: g.fare_lag_h * g.lag_h)
    per = w.groupby(["zone_id", "hr"])[["x", "lag_h"]].sum()
    rv = (per.x / per.lag_h.replace(0, np.nan)).rename("total_per_trip").reset_index()
    full = pd.MultiIndex.from_product([zone_names.zone_id, range(24)], names=["zone_id", "hr"]).to_frame(index=False)
    rv = full.merge(rv, how="left").merge(zone_names[["zone_id", "borough"]])
    rv["total_per_trip"] = rv.total_per_trip.fillna(rv.groupby("zone_id").total_per_trip.transform("mean"))
    rv["ride_value"] = rv.total_per_trip - rv.borough.map(PASS_THROUGH)

    # ---- validation: reproduce P1's yearly error cost
    t = fc.assign(hr=fc.ts_hour.dt.hour).merge(rv[["zone_id", "hr", "ride_value"]], on=["zone_id", "hr"], how="left")
    days = t.ts_hour.dt.normalize().nunique()
    checks = {}
    for col, published in P1_PUBLISHED_COST.items():
        f = t[col].clip(lower=0)
        missed = (t.pickups - f).clip(lower=0)
        extra = (f - t.pickups).clip(lower=0)
        total = ((missed * t.ride_value).sum() + extra.sum() / RIDES_PER_CAB_HOUR * IDLE_COST_PER_HOUR) * 365 / days
        checks[f"cost_{col}_usd_per_yr"] = round(float(total), 0)
        ok = abs(total - published) < 0.06e6
        print(f"  check {col:16s} cost ${total / 1e6:6.2f}M/yr  (P1 README ${published / 1e6:.1f}M)  {'OK' if ok else 'MISMATCH'}")
        if not ok:
            sys.exit("Cost check failed: P1 inputs differ from the published results.")
    mae = float((fc.gbm_dayahead - fc.pickups).abs().mean())
    checks["test_mae_gbm_dayahead"] = round(mae, 3)
    print(f"  check day-ahead GBM test MAE {mae:.2f} (P1 README 13.64)")
    assert abs(mae - 13.64) < 0.01

    # ---- write
    fc.to_parquet(out / "forecasts_test.parquet", index=False)
    cvr.to_parquet(out / "cv_residuals.parquet", index=False)
    hist.to_parquet(out / "history_hourly.parquet", index=False)
    rv.to_parquet(out / "ride_values.parquet", index=False)
    zone_names.to_csv(out / "zones.csv", index=False)

    try:
        commit = subprocess.run(["git", "-C", str(p1), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = None
    h = hashlib.sha256()
    with open(table, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    manifest = {
        "source_repo": "https://github.com/leeanddrew/ai-edge-nyc-taxi-demand",
        "source_commit": commit,
        "model_table_file": table.name,
        "model_table_sha256": h.hexdigest(),
        "rows": {"forecasts_test": len(fc), "cv_residuals": len(cvr), "history_hourly": len(hist),
                 "ride_values": len(rv), "zones": len(zone_names)},
        "cost_model": {"rides_per_cab_hour": RIDES_PER_CAB_HOUR, "idle_cost_per_cab_hour": round(IDLE_COST_PER_HOUR, 4),
                       "pass_through": PASS_THROUGH},
        "checks": checks,
    }
    mpath = out / "manifest.json"  # keep entries written by scripts/export_p1_raw.py
    old = json.loads(mpath.read_text()) if mpath.exists() else {}
    manifest = {**old, **manifest, "rows": {**old.get("rows", {}), **manifest["rows"]}}
    mpath.write_text(json.dumps(manifest, indent=2) + "\n")
    for f in sorted(out.iterdir()):
        print(f"  wrote {f.name:24s} {f.stat().st_size / 1e6:6.1f} MB")


if __name__ == "__main__":
    main()
