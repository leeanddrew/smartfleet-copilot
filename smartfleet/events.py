"""Event data for the event scout: permitted events and annual major events, tied to the 49 zones.

Everything here is known by the night-before cutoff. Permits are filed in advance, and the annual major events
(data/events/major_events.csv) are announced months ahead. `past_effect` reads actual pickups, but only for
dates at least two days before the replay day, which were history by then (the same rule P1's lag features use).
"""
import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import pandas as pd

from smartfleet import data as D

EV = Path(__file__).resolve().parents[1] / "data" / "events"
PERMIT_URL = "https://data.cityofnewyork.us/resource/bkfu-528j.json?event_id={}"
HISTORY_START = date(2024, 6, 1)  # first day of the exported permits; analogs before it cannot be searched
NORMAL_WEEKS = 12  # "normal range" = same window on the previous 12 same weekdays


@lru_cache
def zone_names() -> list[str]:
    return sorted(D.zones().zone_name)


@lru_cache
def neighbors() -> dict[str, list[str]]:
    return json.loads((EV / "zone_neighbors.json").read_text())


@lru_cache
def _precinct_zones() -> dict[int, list[str]]:
    zp = pd.read_csv(EV / "zone_precincts.csv")
    return zp.groupby("precinct").zone_name.apply(list).to_dict()


def _zones_for(precincts: str) -> list[str]:
    out = []
    for p in str(precincts).split(","):
        if p.strip().isdigit():
            out += _precinct_zones().get(int(p), [])
    return sorted(set(out))


@lru_cache
def all_events() -> pd.DataFrame:
    """Permits and major events in one table: id, name, type, closure, start, end, location, zones, source."""
    p = pd.read_parquet(EV / "permits.parquet")
    # some permits end "01:00" on their start date when they mean after midnight (2025 Village Halloween Parade)
    p.loc[p.end <= p.start, "end"] += pd.Timedelta(days=1)
    p["zones"] = p.precincts.map(_zones_for)
    p["source"] = "NYC permit"
    m = pd.read_csv(EV / "major_events.csv", parse_dates=["start", "end"])
    m["zones"] = m.zones.str.split(";")
    m["closure"] = "Security / crowd zone"
    m["source"] = "Annual major event (curated)"
    cols = ["id", "name", "type", "closure", "start", "end", "location", "zones", "source"]
    ev = pd.concat([p[cols + ["precincts"]], m[cols + ["note"]]], ignore_index=True)
    ev = ev[ev.zones.map(len) > 0]  # events wholly outside the 49 modelled zones cannot move them
    return ev.sort_values(["start", "name"]).reset_index(drop=True)


def _on_day(ev: pd.DataFrame, day: date) -> pd.DataFrame:
    s, e = pd.Timestamp(day), pd.Timestamp(day) + pd.Timedelta(days=1)
    return ev[(ev.start < e) & (ev.end > s)]


def _hours(r, day: date) -> tuple[int, int]:
    """The event's hours on `day`, as [start, end) in 0-24."""
    s = max(r.start, pd.Timestamp(day))
    e = min(r.end, pd.Timestamp(day) + pd.Timedelta(days=1))
    end = 24 if e >= pd.Timestamp(day) + pd.Timedelta(days=1) else e.hour + (e.minute > 0)
    return s.hour, max(end, s.hour + 1)


def _hm(h: int) -> str:
    return "midnight" if h in (0, 24) else f"{(h % 12) or 12} {'am' if h < 12 else 'pm'}"


def _row(r, day: date, long: bool = False) -> dict:
    a, b = _hours(r, day)
    out = {"event_id": r.id, "name": r.name, "type": r.type, "closure": r.closure,
           "hours_on_day": f"{_hm(a)} to {_hm(b)}", "start_hour": a, "end_hour": b,
           "candidate_zones": list(r.zones), "location": (r.location or "")[: 600 if long else 160]}
    if long:
        out |= {"source": r.source, "starts": f"{r.start:%a} {r.start.day} {r.start:%b %Y %H:%M}",
                "ends": f"{r.end:%a} {r.end.day} {r.end:%b %Y %H:%M}"}
        if isinstance(getattr(r, "note", None), str):
            out["note"] = r.note
    return out


# ---------------------------------------------------------------- agent tools
def candidates(day: date) -> list[dict]:
    """Every event touching `day` that is tied to a modelled zone (the agent's starting list)."""
    return [_row(r, day) for r in _on_day(all_events(), day).itertuples()]


def event_details(day: date, event_id: str) -> dict:
    ev = all_events()
    hit = ev[ev.id == event_id]
    if hit.empty:
        return {"error": f"No event {event_id!r}. Use an event_id from the candidate list."}
    r = next(hit.itertuples())
    out = _row(r, day, long=True)
    near = ev[(ev.name.str.lower() == r.name.lower()) & (ev.start.dt.date - r.start.date()).abs().le(timedelta(3))]
    if len(near) > 1:
        out["same_event_other_days"] = [f"{x.start:%a} {x.start.day} {x.start:%b %H:%M}-{x.end:%H:%M}" for x in near.itertuples()
                                        if x.id != r.id]
    out["neighbors_of_candidate_zones"] = sorted({n for z in r.zones for n in neighbors().get(z, [])} - set(r.zones))
    return out


def find_past_events(day: date, query: str, limit: int = 10) -> dict:
    """Earlier events whose name contains every word of `query`, up to two days before `day`. Matches within three
    weeks of the same date a year earlier (where an annual event's last edition is) come first, then the latest."""
    words = [w for w in query.lower().replace("'", "").split() if len(w) > 2]
    if not words:
        return {"error": "Give one or more distinctive words from the event name, e.g. 'pride march'."}
    ev = all_events()
    last = pd.Timestamp(day - timedelta(days=2))
    names = ev.name.str.lower().str.replace("'", "", regex=False)
    hit = ev[(ev.start < last + pd.Timedelta(days=1)) & names.map(lambda n: all(w in n for w in words))]
    year_ago = pd.Timestamp(day) - pd.DateOffset(years=1)
    hit = hit.assign(last_year=(hit.start - year_ago).abs() <= pd.Timedelta(days=21))
    hit = (hit.sort_values("start", ascending=False).drop_duplicates(subset=["name"], keep="first")
           .sort_values(["last_year", "start"], ascending=False).head(limit))
    return {"searched": f"events from {HISTORY_START.day} {HISTORY_START:%b %Y} to {last.day} {last:%b %Y} with names containing {words}",
            "matches": [{"event_id": r.id, "name": r.name, "date": f"{r.start:%Y-%m-%d}", "weekday": f"{r.start:%A}",
                         "about_a_year_earlier": bool(r.last_year),
                         "hours": f"{_hm(_hours(r, r.start.date())[0])} to {_hm(_hours(r, r.start.date())[1])}",
                         "candidate_zones": list(r.zones)} for r in hit.itertuples()] or "none"}


@lru_cache
def _history() -> pd.DataFrame:
    h = pd.read_parquet(D.DATA / "history_hourly.parquet", columns=["zone_id", "ts_hour", "pickups", "same_hour_4wk"])
    h = h.merge(D.zones()[["zone_id", "zone_name"]], on="zone_id")
    h["day"] = h.ts_hour.dt.date
    h["hour"] = h.ts_hour.dt.hour
    return h


def past_effect(day: date, past_date: str, zones: list[str], start_hour: int, end_hour: int) -> dict:
    """On an earlier date, actual pickups in `zones` over [start_hour, end_hour) as a share of the usual rule
    (four-week same-hour average), per zone and combined, with the normal range of that share on ordinary
    same weekdays before it."""
    try:
        pd_ = date.fromisoformat(past_date)
    except ValueError:
        return {"error": "past_date must be YYYY-MM-DD."}
    if pd_ > day - timedelta(days=2):
        return {"error": f"past_date must be on or before {day - timedelta(days=2)} (later days are not yet known)."}
    if pd_ < HISTORY_START:
        return {"error": f"No history before {HISTORY_START}."}
    bad = [z for z in zones if z not in zone_names()]
    if bad or not zones:
        return {"error": f"Unknown zone names {bad}. Use exact names from candidate_zones."}
    if not (0 <= start_hour < end_hour <= 24):
        return {"error": "Hours must satisfy 0 <= start_hour < end_hour <= 24 (end is exclusive)."}
    h = _history()
    w = h[h.zone_name.isin(zones) & (h.hour >= start_hour) & (h.hour < end_hour)]
    on = w[w.day == pd_]
    if on.empty:
        return {"error": f"No pickups data for {past_date}."}

    def share(x):
        return round(float(x.pickups.sum() / max(x.same_hour_4wk.sum(), 1)), 2)

    ref_days = [pd_ - timedelta(weeks=k) for k in range(1, NORMAL_WEEKS + 1)]
    ref = w[w.day.isin(ref_days)].groupby("day").apply(share, include_groups=False)
    return {
        "past_date": f"{pd_:%A} {pd_.day} {pd_:%B %Y}", "hours": f"{_hm(start_hour)} to {_hm(end_hour)}",
        "combined": {"actual_pickups": int(on.pickups.sum()), "usual_rule_pickups": int(round(on.same_hour_4wk.sum())),
                     "share_of_usual": share(on),
                     "normal_range_share": [round(float(ref.quantile(0.1)), 2), round(float(ref.quantile(0.9)), 2)]},
        "by_zone": {z: share(g) for z, g in on.groupby("zone_name")},
        "note": "share_of_usual = actual / usual rule. Normal range = 10th-90th percentile of the same share on the "
                f"previous {NORMAL_WEEKS} same weekdays.",
    }


def permit_url(event_id: str) -> str | None:
    return PERMIT_URL.format(event_id[1:]) if event_id.startswith("P") else None
