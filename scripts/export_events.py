"""Export NYC permitted events (Manhattan) and the zone geometry lookups the event agent needs.

    .venv/bin/pip install shapely        # this script only; the app does not need it
    .venv/bin/python scripts/export_events.py

Sources (NYC Open Data, public, no key):
    bkfu-528j   NYC Permitted Event Information - Historical (one row per permit-day, filed in advance)
    y76i-bdw7   Police Precincts (boundaries)

Writes to data/events/ (small, committed):
    permits.parquet       Manhattan events from mid-2024 to the end of the test year that could plausibly move
                          taxi demand: parades, races, festivals, street closures and one-off park events. The
                          ~250 daily permits for youth sports, lawn closures, markets and filming are dropped here.
                          One row per event name and day (multi-segment permits merged).
    zone_precincts.csv    which of the 49 zones each Manhattan police precinct overlaps (permits name precincts,
                          not coordinates, so this is how an event is tied to candidate zones)
    zone_neighbors.json   zones sharing a border (demand pushed out of a closure lands next door)
    manifest.json         provenance and row counts

data/events/major_events.csv is hand-written (annual events with no street-closure permit) and not touched here.
"""
import json
import re
from datetime import date
from pathlib import Path

import pandas as pd
import requests
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "events"
EVENTS_API = "https://data.cityofnewyork.us/resource/bkfu-528j.json"
PRECINCTS_API = "https://data.cityofnewyork.us/resource/y76i-bdw7.geojson"
START, END = "2024-06-01T00:00:00", "2026-09-01T00:00:00"  # one prior year of analogs + the test year
PAGE = 50_000

DROP_TYPES = ["Sport - Youth", "Sport - Adult", "Production Event", "Theater Load in and Load Outs",
              "Farmers Market", "Sidewalk Sale", "Shooting Permit", "Stickball", "Clean-Up", "Health Fair"]
CLOSURES = {"Full Street Closure", "Sidewalk and Street Closure"}
ALWAYS_KEEP = {"Parade", "Athletic Race / Tour", "Street Festival", "Single Block Festival", "Plaza Event"}
# Special Events without a street closure are mostly park bookings; keep only names that look like one-off events
NOISE = re.compile(r"lawn|closure|close |picnic|barbecue|bbq|party|celebration|miscellaneous|maintenance|construct|"
                   r"market|soccer|camp|training|practice|wedding|rowing|open run|sports|program|hold\b|class|"
                   r"tour\b|clean|fitness|yoga|walk$|birthday|baby shower|reunion|memorial service|film|photo|"
                   r"drill|meeting|rehearsal|install|load|seasonal|amplified sound|playground|gathering", re.I)
RECURRING_DAYS = 30  # a name permitted on more days than this is a programme, not an event


def fetch_events() -> pd.DataFrame:
    where = (f"event_borough='Manhattan' AND start_date_time >= '{START}' AND start_date_time < '{END}' AND "
             f"event_type not in ({', '.join(repr(t) for t in DROP_TYPES)})")
    rows, offset = [], 0
    while True:
        r = requests.get(EVENTS_API, params={"$where": where, "$order": "event_id", "$limit": PAGE,
                                             "$offset": offset}, timeout=120)
        r.raise_for_status()
        page = r.json()
        rows += page
        print(f"  fetched {len(rows):,} permit rows")
        if len(page) < PAGE:
            return pd.DataFrame(rows)
        offset += PAGE


def select(raw: pd.DataFrame) -> pd.DataFrame:
    d = raw.rename(columns={"event_name": "name", "event_type": "type", "street_closure_type": "closure",
                            "event_location": "location", "police_precinct": "precincts",
                            "community_board": "community_board"})
    d["closure"] = d.closure.fillna("N/A")
    d["start"] = pd.to_datetime(d.start_date_time)
    d["end"] = pd.to_datetime(d.end_date_time)
    d["day"] = d.start.dt.normalize()
    d["name"] = d.name.str.strip()
    days_per_name = d.groupby(d.name.str.lower()).day.nunique()
    recurring = d.name.str.lower().map(days_per_name) > RECURRING_DAYS
    special = d.type == "Special Event"
    keep = (d.type.isin(ALWAYS_KEEP)
            | (d.closure.isin(CLOSURES) & ~recurring)
            | (special & ~recurring & ~d.name.str.contains(NOISE)))
    d = d[keep].copy()

    def union(s):  # "14, 18," style lists -> "14,18"
        vals = {v.strip() for x in s.dropna() for v in str(x).split(",") if v.strip()}
        return ",".join(sorted(vals, key=lambda v: (len(v), v)))

    g = (d.sort_values("start").groupby(["name", "day"], as_index=False)
         .agg(id=("event_id", "first"), type=("type", "first"), closure=("closure", "first"),
              start=("start", "min"), end=("end", "max"), location=("location", lambda s: " ; ".join(dict.fromkeys(
                  x.strip() for x in s.dropna()))[:600]),
              precincts=("precincts", union), community_board=("community_board", union),
              n_permits=("event_id", "size")))
    g["id"] = "P" + g.id.astype(str)
    return g.drop(columns="day").sort_values(["start", "name"]).reset_index(drop=True)


def zone_geometry():
    zones = json.loads((ROOT / "data" / "p1" / "zones.geojson").read_text())
    zshape = {f["properties"]["zone_name"]: shape(f["geometry"]) for f in zones["features"]}
    prec = requests.get(PRECINCTS_API, params={"$limit": 200}, timeout=120).json()
    rows = []
    for f in prec["features"]:
        p, pg = f["properties"]["precinct"], shape(f["geometry"])
        if int(p) > 34:  # Manhattan precincts are 1-34
            continue
        for z, zg in zshape.items():
            inter = pg.intersection(zg).area
            if inter >= 0.05 * zg.area or inter >= 0.10 * pg.area:
                rows.append({"precinct": int(p), "zone_name": z})
    zp = pd.DataFrame(rows).sort_values(["precinct", "zone_name"])

    land = {z: g for z, g in zshape.items() if "Airport" not in z}
    nb = {z: sorted(o for o, og in land.items() if o != z and g.buffer(0.0007).intersects(og)) for z, g in land.items()}
    return zp, nb


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    raw = fetch_events()
    ev = select(raw)
    ev.to_parquet(OUT / "permits.parquet", index=False)
    zp, nb = zone_geometry()
    zp.to_csv(OUT / "zone_precincts.csv", index=False)
    (OUT / "zone_neighbors.json").write_text(json.dumps(nb, indent=1) + "\n")
    test = ev[ev.start >= "2025-09-01"]
    per_day = test.groupby(test.start.dt.date).size()
    manifest = {
        "exported": str(date.today()),
        "sources": {"events": EVENTS_API, "precincts": PRECINCTS_API},
        "window": [START, END], "borough": "Manhattan",
        "rows": {"permit_rows_fetched": len(raw), "events_kept": len(ev), "events_kept_test_year": len(test),
                 "zone_precinct_pairs": len(zp)},
        "test_year_events_per_day": {"median": float(per_day.median()), "max": int(per_day.max())},
        "filters": {"dropped_types": DROP_TYPES, "always_keep_types": sorted(ALWAYS_KEEP),
                    "closures_kept": sorted(CLOSURES), "recurring_name_days": RECURRING_DAYS,
                    "special_event_noise_regex": NOISE.pattern},
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest["rows"]), manifest["test_year_events_per_day"])
    unmapped = sorted(set(range(1, 35)) - set(zp.precinct))
    print("precincts with no modelled zone:", unmapped)


if __name__ == "__main__":
    main()
