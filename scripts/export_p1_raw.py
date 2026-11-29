"""Export the map shapes, weather forecasts and NWS alerts the dashboard needs from Project 1's raw data.

Run once with the Project 1 environment (it has geopandas):

    ../ai-edge-nyc-taxi-demand/.venv/bin/python scripts/export_p1_raw.py --p1 ../ai-edge-nyc-taxi-demand

Writes to data/p1/ (small, committed) and adds these files to manifest.json:

    zones.geojson        the 49 modelled zones (WGS84), dissolved and simplified for a light web map
    weather_test.csv     hourly Open-Meteo GFS archived forecast for Midtown, test year, NYC local time
                         (same source, point and variables as the P1 model's weather)
    alerts_test.csv      NWS watches/warnings/advisories (IEM archive, office OKX) for Manhattan, JFK and LGA
                         that touch the test year, with send / start / end times in NYC local time
"""
import argparse
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

TEST_START, TEST_END = "2025-09-01", "2026-09-01"  # local time, end exclusive
TZ = "America/New_York"
SIMPLIFY_FT = 60  # tolerance in the shapefile's units (NY State Plane, feet); invisible at city zoom

# Same as Project 1 build_dataset.py
WEATHER_VARS = {"temperature_2m": "temp_c", "apparent_temperature": "feels_like_c", "precipitation": "precip_mm",
                "snow_depth": "snow_depth_m", "wind_speed_10m": "wind_kmh", "cloud_cover": "cloud_cover_pct"}
ALERT_UGC = {"NYZ072": "Manhattan", "NYZ178": "JFK (Southern Queens)", "NYZ176": "LGA (Northern Queens)"}
PHENOMENA = {"WS": "Winter Storm", "BZ": "Blizzard", "WW": "Winter Weather", "IS": "Ice Storm",
             "HT": "Heat", "EH": "Excessive Heat", "XH": "Extreme Heat",
             "CW": "Cold Weather", "EC": "Extreme Cold", "WC": "Wind Chill",
             "WI": "Wind", "HW": "High Wind", "TR": "Tropical Storm", "HU": "Hurricane",
             "FA": "Flood", "FF": "Flash Flood", "FL": "Flood", "CF": "Coastal Flood"}
SIGNIFICANCE = {"Y": "Advisory", "A": "Watch", "W": "Warning"}


def export_zones(p1: Path, out: Path):
    ids = pd.read_csv(out / "zones.csv")
    z = gpd.read_file(f"zip://{p1 / 'data/raw/taxi_zones.zip'}!taxi_zones/taxi_zones.shp")
    z = z[z.LocationID.isin(ids.zone_id)].dissolve(by="LocationID").reset_index()
    z["geometry"] = z.geometry.simplify(SIMPLIFY_FT, preserve_topology=True)
    z = z.rename(columns={"LocationID": "zone_id"})[["zone_id", "geometry"]].merge(ids, on="zone_id")
    z = z.to_crs(4326).sort_values("zone_id")
    assert len(z) == 49, len(z)
    gj = json.loads(z.to_json(drop_id=True))
    for f in gj["features"]:  # 5 decimals ~ 1 m; keeps the file small
        f["geometry"] = json.loads(json.dumps(f["geometry"]), parse_float=lambda x: round(float(x), 5))
    path = out / "zones.geojson"
    path.write_text(json.dumps(gj, separators=(",", ":")))
    return path, len(z)


def export_weather(p1: Path, out: Path):
    frames = [pd.DataFrame(json.loads(f.read_text())["hourly"])
              for f in sorted((p1 / "data/raw").glob("weather_gfs_global_202[56].json"))]
    w = pd.concat(frames)[["time", *WEATHER_VARS]].rename(columns=WEATHER_VARS)
    # UTC -> naive NYC local, exactly as P1: average the repeated fall-back hour, forward-fill the spring gap
    w["ts_hour"] = pd.to_datetime(w.pop("time"), utc=True).dt.tz_convert(TZ).dt.tz_localize(None)
    w = w.groupby("ts_hour").mean()
    w = w.reindex(pd.date_range(TEST_START, TEST_END, freq="h", inclusive="left"), method="ffill")
    w = w.round(2).rename_axis("ts_hour").reset_index()
    assert not w.isna().any().any(), "missing weather hours"
    path = out / "weather_test.csv"
    w.to_csv(path, index=False)
    return path, len(w)


def export_alerts(p1: Path, out: Path):
    a = pd.concat(pd.read_csv(f, dtype=str) for f in sorted((p1 / "data/raw").glob("nws_alerts_OKX_202[56].csv")))
    a = a[a.ugc.isin(ALERT_UGC) & a.phenomena.isin(PHENOMENA) & a.significance.isin(SIGNIFICANCE)]
    a = a.drop_duplicates(["ugc", "phenomena", "significance", "eventid", "vtec_year"])  # first issuance, as P1

    def local(col, fmt=None):
        return pd.to_datetime(a[col], format=fmt, utc=True).dt.tz_convert(TZ).dt.tz_localize(None)

    a = pd.DataFrame({
        "area": a.ugc.map(ALERT_UGC),
        "alert": a.phenomena.map(PHENOMENA) + " " + a.significance.map(SIGNIFICANCE),
        "level": a.significance.map({"Y": 1, "A": 2, "W": 3}),
        "sent": local("utc_prodissue"), "begins": local("utc_issue"),
        "ends": local("utc_init_expire", "%Y%m%d%H%M"),  # originally planned end, as known when sent
        "active_until": local("utc_expire"),            # when it actually stopped (expired, cancelled, upgraded)
        "product_id": a.product_id,
    })
    a = a[(a.ends > pd.Timestamp(TEST_START) - pd.Timedelta(days=1)) & (a.begins < pd.Timestamp(TEST_END))]
    a = a.sort_values(["sent", "area"]).reset_index(drop=True)
    path = out / "alerts_test.csv"
    a.to_csv(path, index=False)
    return path, len(a)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--p1", type=Path, required=True, help="path to the Project 1 repo checkout")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "p1")
    args = ap.parse_args()
    p1, out = args.p1.resolve(), args.out

    results = {"zones_geojson": export_zones(p1, out), "weather_test": export_weather(p1, out),
               "alerts_test": export_alerts(p1, out)}

    mpath = out / "manifest.json"
    manifest = json.loads(mpath.read_text())
    manifest["rows"].update({k: n for k, (_, n) in results.items()})
    manifest["raw_exports"] = {
        "script": "scripts/export_p1_raw.py",
        "weather": "Open-Meteo historical forecast API, model gfs_global, Midtown point (40.754, -73.984), NYC local",
        "alerts": "IEM watch/warning archive, office OKX, zones " + ", ".join(ALERT_UGC),
        "zone_simplify_tolerance_ft": SIMPLIFY_FT,
    }
    mpath.write_text(json.dumps(manifest, indent=2) + "\n")
    for _, (path, n) in results.items():
        print(f"  wrote {path.name:20s} {n:6d} rows  {path.stat().st_size / 1e3:7.1f} kB")


if __name__ == "__main__":
    main()
