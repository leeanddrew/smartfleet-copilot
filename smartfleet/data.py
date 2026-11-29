"""Data access for the dashboard, split by what the manager may know.

Plan functions (`plan`, `weather`, `alerts_known`) return only what was known the night before: Project 1
forecasts, archived weather forecasts, and NWS alerts already issued by the cutoff. Actual pickups live behind
the `reveal_*` functions, which only the clearly labeled backtest view calls (and the LLM never will).
"""
import json
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[1] / "data" / "p1"
MODELS = {"gbm": "gbm_dayahead", "naive": "four_week_avg"}  # app name -> P1 column
CUTOFF_TIME = time(18, 0)  # "the night before" = 6 pm on the previous day


@lru_cache
def manifest() -> dict:
    return json.loads((DATA / "manifest.json").read_text())


RIDES_PER_CAB_HOUR = manifest()["cost_model"]["rides_per_cab_hour"]       # 2.5
IDLE_COST_PER_CAB_HOUR = manifest()["cost_model"]["idle_cost_per_cab_hour"]  # $18.68


@lru_cache
def _forecasts() -> pd.DataFrame:
    fc = pd.read_parquet(DATA / "forecasts_test.parquet", columns=["zone_id", "ts_hour", "pickups", *MODELS.values()])
    fc["day"] = fc.ts_hour.dt.normalize()
    fc["hour"] = fc.ts_hour.dt.hour
    return fc


@lru_cache
def zones() -> pd.DataFrame:
    return pd.read_csv(DATA / "zones.csv")


@lru_cache
def zone_shapes() -> dict:
    return json.loads((DATA / "zones.geojson").read_text())


@lru_cache
def _ride_values() -> pd.DataFrame:
    return pd.read_parquet(DATA / "ride_values.parquet", columns=["zone_id", "hr", "ride_value"]).rename(
        columns={"hr": "hour"})


def date_range() -> tuple[date, date]:
    fc = _forecasts()
    return fc.day.min().date(), fc.day.max().date()


def cutoff(day: date) -> datetime:
    return datetime.combine(day - timedelta(days=1), CUTOFF_TIME)


def _day_rows(day: date) -> pd.DataFrame:
    fc = _forecasts()
    rows = fc[fc.day == pd.Timestamp(day)]
    if rows.empty:
        raise ValueError(f"{day} is outside the replay period {date_range()}")
    return rows


# ---------------------------------------------------------------- known the night before
def plan(day: date) -> pd.DataFrame:
    """Per zone-hour: forecast rides and cabs for each model. No actual pickups."""
    d = _day_rows(day)[["zone_id", "hour", *MODELS.values()]].rename(columns={v: k for k, v in MODELS.items()})
    for m in MODELS:
        d[f"{m}_cabs"] = d[m] / RIDES_PER_CAB_HOUR
    d["diff_cabs"] = d.gbm_cabs - d.naive_cabs
    return d.merge(zones(), on="zone_id").reset_index(drop=True)


@lru_cache
def _weather() -> pd.DataFrame:
    return pd.read_csv(DATA / "weather_test.csv", parse_dates=["ts_hour"])


def weather(day: date) -> pd.DataFrame:
    """Hourly archived Open-Meteo forecast for Midtown on `day` (NYC local time)."""
    w = _weather()
    w = w[w.ts_hour.dt.normalize() == pd.Timestamp(day)].copy()
    w["hour"] = w.ts_hour.dt.hour
    w["likely_snow"] = (w.precip_mm > 0) & (w.temp_c <= 1.0)  # P1 definition
    return w.reset_index(drop=True)


@lru_cache
def _alerts() -> pd.DataFrame:
    return pd.read_csv(DATA / "alerts_test.csv", parse_dates=["sent", "begins", "ends", "active_until"])


def alerts_known(day: date) -> pd.DataFrame:
    """NWS alerts in force at the cutoff (issued, not yet expired/cancelled/upgraded) that cover part of `day`.
    One row per alert, with the affected areas joined."""
    a, cut = _alerts(), pd.Timestamp(cutoff(day))
    start, end = pd.Timestamp(day), pd.Timestamp(day) + pd.Timedelta(days=1)
    a = a[(a.sent <= cut) & (a.active_until > cut) & (a.begins < end) & (a.ends > start)]
    if a.empty:
        return a.assign(areas=[])
    return (a.groupby(["alert", "level", "sent", "begins", "ends"], as_index=False)
            .agg(areas=("area", lambda s: ", ".join(sorted(x.split(" ")[0] for x in s))))
            .sort_values(["level", "begins"], ascending=[False, True]).reset_index(drop=True))


@lru_cache
def _history() -> pd.DataFrame:
    h = pd.read_parquet(DATA / "history_hourly.parquet",
                        columns=["zone_id", "ts_hour", "pickups", "is_holiday", "is_minor_holiday"])
    return h[h.ts_hour >= pd.Timestamp("2025-08-01")].assign(day=lambda d: d.ts_hour.dt.normalize(),
                                                              hour=lambda d: d.ts_hour.dt.hour)


def calendar(day: date) -> dict:
    """Holiday flags for `day` (a calendar fact, known in advance)."""
    h = _history()
    rows = h[h.day == pd.Timestamp(day)]
    return {"is_holiday": bool(rows.is_holiday.max()), "is_minor_holiday": bool(rows.is_minor_holiday.max())}


def last_week(day: date) -> pd.DataFrame:
    """Actual pickups on the same weekday one week earlier: fully known by the night-before cutoff."""
    h = _history()
    d = h[h.day == pd.Timestamp(day - timedelta(days=7))][["zone_id", "hour", "pickups"]]
    return d.assign(last_week_cabs=d.pickups / RIDES_PER_CAB_HOUR).drop(columns="pickups").reset_index(drop=True)


# ---------------------------------------------------------------- backtest only (after the fact)
def reveal_actuals(day: date) -> pd.DataFrame:
    """Actual pickups per zone-hour. Backtest view only; never shown in the plan or sent to the LLM."""
    return _day_rows(day)[["zone_id", "hour", "pickups"]].reset_index(drop=True)


def reveal_cost(day: date) -> pd.DataFrame:
    """Project 1 cost model for one day, per model: missed rides are priced at the zone-hour ride value,
    surplus forecast rides become idle cab-hours at $18.68 each."""
    d = _day_rows(day).merge(_ride_values(), on=["zone_id", "hour"])
    out = []
    for name, col in MODELS.items():
        f = d[col].clip(lower=0)
        missed = (d.pickups - f).clip(lower=0)
        idle_cab_hours = (f - d.pickups).clip(lower=0) / RIDES_PER_CAB_HOUR
        out.append({"model": name, "forecast_rides": f.sum(), "actual_rides": d.pickups.sum(),
                    "missed_rides": missed.sum(), "missed_cost": (missed * d.ride_value).sum(),
                    "idle_cab_hours": idle_cab_hours.sum(), "idle_cost": idle_cab_hours.sum() * IDLE_COST_PER_CAB_HOUR})
    c = pd.DataFrame(out)
    c["total_cost"] = c.missed_cost + c.idle_cost
    return c
