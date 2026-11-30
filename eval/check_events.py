"""E4: event scout backtest. Runs the agent on every day of the test year, then scores its flags against what
actually happened (actual pickups are read here, after the fact, never by the agent).

    .venv/bin/python eval/check_events.py [--model claude-haiku-5-5] [--workers 6]

Scores
  validity     flags submitted vs rejected by the validator (unknown event, zones not near it, bad hours, and
               "more pickups" spillover flags, which the app does not show)
  level        code grades each valid flag "alert" (last edition <= 70% of usual and below its normal range) or
               "watch"; every score below is reported per level
  direction    share of flagged zone-hours where actual pickups moved the flagged way relative to GBM
  error lift   GBM error on flagged zone-hours vs the same zone-hours on the four previous same weekdays
  what-if $    diagnostic: on flagged zone-hours with a past edition, the P1 cost of GBM's errors vs the cost of
               "usual rule x last time's share of usual". It overshoots, which is why the app shows no such number
  recall       known big events of the test year: flagged or not
Writes eval/results/events_<model>.csv (one row per flag, with scores). Agent calls are cached on disk, so a rerun
only costs the days not yet run.
"""
import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from smartfleet import data as D  # noqa: E402
from smartfleet import events as E  # noqa: E402
from smartfleet import llm  # noqa: E402
from smartfleet.event_agent import scout  # noqa: E402

# Big events of the test year (from public calendars), and a word their flag's event name must contain
KNOWN = [("2025-09-23", "UN General Assembly", "general assembly"), ("2025-10-13", "Columbus Day Parade", "columbus"),
         ("2025-10-31", "Village Halloween Parade", "halloween"), ("2025-11-02", "NYC Marathon", "marathon"),
         ("2025-11-11", "Veterans Day Parade", "veteran"), ("2025-11-27", "Macy's Thanksgiving Parade", "thanksgiving"),
         ("2025-12-03", "Rockefeller tree lighting", "tree lighting"), ("2025-12-31", "New Year's Eve", "new year"),
         ("2026-03-17", "St Patrick's Day Parade", "patrick"), ("2026-06-14", "Puerto Rican Day Parade", "puerto"),
         ("2026-06-28", "Pride March", "pride")]
CONF_ORDER = {"high": 0, "medium": 1, "low": 2}


def zone_hours(flags: pd.DataFrame) -> pd.DataFrame:
    """One row per flagged (day, zone, hour); where flags overlap, the most confident one wins."""
    rows = [{"day": f.day, "zone_name": z, "hour": h, "flag_id": f.flag_id, "direction": f.direction,
             "level": f.level, "confidence": f.confidence, "share": f.share}
            for f in flags.itertuples() for z in f.zones for h in range(f.start_hour, f.end_hour)]
    zh = pd.DataFrame(rows)
    zh["rank"] = (zh.level != "alert") * 10 + zh.confidence.map(CONF_ORDER)
    return zh.sort_values("rank").drop_duplicates(["day", "zone_name", "hour"]).drop(columns="rank")


def cost(pred: pd.Series, actual: pd.Series, ride_value: pd.Series) -> float:
    missed = (actual - pred.clip(lower=0)).clip(lower=0)
    idle = (pred.clip(lower=0) - actual).clip(lower=0) / D.RIDES_PER_CAB_HOUR
    return float((missed * ride_value).sum() + idle.sum() * D.IDLE_COST_PER_CAB_HOUR)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=llm.model())
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    if not llm.configured():
        sys.exit("No ANTHROPIC_API_KEY in .env")

    first, last = D.date_range()
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    E.all_events(), E._history(), D.plan(first), D.last_week(first)  # warm caches before threading
    with ThreadPoolExecutor(args.workers) as pool:
        runs = dict(zip(days, pool.map(lambda d: scout(d, model=args.model), days)))
    print(f"ran {len(runs)} days")

    # ---- flags table
    rows = []
    for d, r in runs.items():
        for i, f in enumerate(r["flags"]):
            a = f["analog"] or {}
            rows.append({"day": d, "flag_id": f"{d}#{i}", "event_id": f["event_id"], "event_name": f["event_name"],
                         "level": f["level"], "direction": f["direction"], "confidence": f["confidence"],
                         "zones": f["zones"],
                         "start_hour": f["start_hour"], "end_hour": f["end_hour"], "reason": f["reason"],
                         "analog_date": a.get("date"), "share": a.get("share_of_usual"),
                         "analog_outside_normal": a.get("outside_normal"), **f["plan"]})
    flags = pd.DataFrame(rows)
    rejected = [(d, f["rejected_because"]) for d, r in runs.items() for f in r["rejected"]]
    status = pd.Series([r["status"] for r in runs.values()]).value_counts()

    # ---- score flagged zone-hours against actuals (after the fact)
    fc = D._forecasts().merge(D.zones()[["zone_id", "zone_name"]], on="zone_id")
    fc["date"] = fc.day.dt.date
    fc = fc.drop(columns=["day", "ts_hour"])
    fc = fc.merge(D._ride_values(), on=["zone_id", "hour"])
    zh = zone_hours(flags).merge(fc, left_on=["day", "zone_name", "hour"], right_on=["date", "zone_name", "hour"])
    zh["moved_flagged_way"] = (zh.pickups < zh.gbm_dayahead) == (zh.direction == "fewer_pickups")
    per_flag = zh.groupby("flag_id").agg(actual_rides=("pickups", "sum"), gbm_rides=("gbm_dayahead", "sum"),
                                         direction_hit=("moved_flagged_way", "mean"))
    flags = flags.merge(per_flag, left_on="flag_id", right_index=True, how="left")
    flags["actual_cab_hours"] = (flags.actual_rides / D.RIDES_PER_CAB_HOUR).round()
    flags["actual_vs_gbm"] = (flags.actual_rides / flags.gbm_rides).round(2)

    # error lift: same zone-hours on the 4 previous same weekdays (inside the test year)
    ref = pd.concat([zh[["day", "zone_name", "hour"]].assign(date=zh.day - timedelta(weeks=k)) for k in range(1, 5)])
    ref = ref.merge(fc, on=["date", "zone_name", "hour"])
    err = lambda x: (x.pickups - x.gbm_dayahead).abs().sum() / x.gbm_dayahead.sum()  # noqa: E731

    # what-if $: est = usual rule x last time's share, on zone-hours whose flag had a past edition
    w = zh[zh.share.notna()].copy()
    w["est"] = w.four_week_avg * w.share
    usd_gbm, usd_est = cost(w.gbm_dayahead, w.pickups, w.ride_value), cost(w.est, w.pickups, w.ride_value)

    out = Path(__file__).with_name("results")
    out.mkdir(exist_ok=True)
    flags.to_csv(out / f"events_{args.model}.csv", index=False)

    # ---- report
    print(f"\n== {args.model}: {len(flags)} flags on {flags.day.nunique()}/{len(days)} days; "
          f"{len(rejected)} rejected by the validator; run status {status.to_dict()}")
    if rejected:
        print("   rejected:", pd.Series([why.split(":")[0] for _, why in rejected]).value_counts().to_dict())
    for level in ["alert", "watch"]:
        g, fl = zh[zh.level == level], flags[flags.level == level]
        r = ref.merge(g[["day", "zone_name", "hour"]].drop_duplicates(), on=["day", "zone_name", "hour"])
        if g.empty:
            print(f"\n   {level}: none")
            continue
        print(f"\n   {level}: {len(fl)} flags on {fl.day.nunique()} days, {len(g):,} zone-hours")
        print(f"     direction right on {g.moved_flagged_way.mean():.0%} of zone-hours; actual / GBM = "
              f"{g.pickups.sum() / g.gbm_dayahead.sum():.2f}")
        print(f"     GBM error (|actual - GBM| / GBM) {err(g):.0%} vs {err(r):.0%} on the same zone-hours the four "
              "previous weeks")
        print("     by model confidence:", {c: f"{x.moved_flagged_way.mean():.0%} of {len(x):,}"
                                           for c, x in g.groupby("confidence")})
    print(f"\n   what-if diagnostic on {len(w):,} zone-hours with a past edition: GBM error cost ${usd_gbm:,.0f} vs "
          f"'usual rule x last time's share' ${usd_est:,.0f} ({usd_est / usd_gbm - 1:+.0%})")
    print("\n   known big events (best level flagged):")
    for d, label, word in KNOWN:
        f = flags[(flags.day == date.fromisoformat(d)) & flags.event_name.str.lower().str.contains(word)]
        lv = "alert" if (f.level == "alert").any() else "watch" if len(f) else "missed"
        print(f"     {d} {label:28s} {lv}")
    other = flags[~flags.day.isin([date.fromisoformat(d) for d, _, _ in KNOWN])]
    print(f"\n   other days: {other[other.level == 'alert'].day.nunique()} with an alert, "
          f"{other.day.nunique()} with any flag")


if __name__ == "__main__":
    main()
