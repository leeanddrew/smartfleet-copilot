"""Night-before facts and lookups for the LLM features. Everything here is computed from `smartfleet.data` plan
functions only (forecasts, archived weather forecasts, alerts already issued, last week's actuals); nothing
reads tomorrow's actual pickups. Numbers are rounded once, here, so the briefing check can match them exactly.
"""
from datetime import date

import pandas as pd

from smartfleet import data as D

HEAVY_PRECIP_MM = 10  # daily total at or above which the briefing adds the weather caution
BLOCKS = [("overnight", 0, 6), ("morning rush", 6, 10), ("midday", 10, 16), ("evening rush", 16, 20),
          ("late evening", 20, 24)]


def hour_label(h: int) -> str:
    return f"{(h % 12) or 12} {'am' if h < 12 else 'pm'}"


def _span(start: int, end: int) -> str:
    if (start, end) == (0, 24):
        return "all day"
    return f"{hour_label(start)} to {'midnight' if end == 24 else hour_label(end)}"


def _ts(ts: pd.Timestamp) -> str:
    return f"{ts:%a} {ts.day} {ts:%b} {hour_label(ts.hour)}"


def resolve_zones(query: str) -> tuple[list[str], str | None]:
    """Zone names matching `query`: 'all', an exact name, or every zone whose name contains it
    ('Midtown' -> 4 zones, 'airport' -> JFK + LaGuardia). Returns (names, error)."""
    names = sorted(D.zones().zone_name)
    q = query.strip().lower()
    q = {"lga": "laguardia", "la guardia": "laguardia", "kennedy": "jfk", "airports": "airport",
         "the airport": "airport", "the airports": "airport", "times square": "times sq", "theatre district":
         "times sq", "theater district": "times sq", "ues": "upper east side", "uws": "upper west side",
         "wtc": "world trade center", "hudson yards": "west chelsea", "penn": "penn station",
         "madison square garden": "penn station", "msg": "penn station",
         "nolita": "little italy", "fidi": "financial district"}.get(q, q)
    if q in {"all", "all zones", "everywhere", "total", "all 49 zones"}:
        return names, None
    exact = [n for n in names if n.lower() == q]
    if exact:
        return exact, None
    hits = [n for n in names if q in n.lower()]
    if hits:
        return hits, None
    return [], (f"No modelled zone matches '{query}'. The 49 zones are 47 in Manhattan plus JFK Airport and "
                f"LaGuardia Airport; other boroughs are not covered. Zones: {', '.join(names)}")


def _plan_with_names(day: date) -> pd.DataFrame:
    return D.plan(day)


# ---------------------------------------------------------------- briefing facts (one call per day)
def day_facts(day: date) -> dict:
    p = _plan_with_names(day)
    by_hour = p.groupby("hour")[["gbm_cabs", "naive_cabs"]].sum()
    g_total, n_total = by_hour.gbm_cabs.sum(), by_hour.naive_cabs.sum()
    w = D.weather(day)
    snow = w[w.likely_snow]
    al = D.alerts_known(day)
    cal = D.calendar(day)

    # the code, not the LLM, decides whether the briefing must warn that GBM does not see weather
    reasons = (["NWS alert in force"] if not al.empty else []) + (["snow likely"] if len(snow) else []) + \
              ([f"{round(w.precip_mm.sum())} mm of precipitation"] if w.precip_mm.sum() >= HEAVY_PRECIP_MM else [])

    blocks = []
    for name, a, b in BLOCKS:
        s = by_hour.loc[a:b - 1]
        g, n = round(s.gbm_cabs.mean()), round(s.naive_cabs.mean())
        blocks.append({"block": f"{name} ({_span(a, b)})", "gbm_cabs_avg_per_hour": g,
                       "naive_cabs_avg_per_hour": n, "difference_avg_per_hour": g - n})

    z = p.groupby("zone_name")[["gbm_cabs", "naive_cabs", "diff_cabs"]].sum()
    peak_diff_hour = p.loc[p.groupby("zone_name").diff_cabs.apply(lambda s: s.abs().idxmax())].set_index("zone_name")

    def zone_rows(names):
        return [{"zone": n, "gbm_cab_hours": round(z.loc[n, "gbm_cabs"]), "naive_cab_hours": round(z.loc[n, "naive_cabs"]),
                 "difference_cab_hours": round(z.loc[n, "gbm_cabs"]) - round(z.loc[n, "naive_cabs"]),
                 "largest_hourly_difference": f"{round(peak_diff_hour.loc[n, 'diff_cabs']):+d} cabs at "
                                              f"{hour_label(int(peak_diff_hour.loc[n, 'hour']))}"} for n in names]

    order = z.diff_cabs.sort_values()
    return {
        "date": f"{day:%A} {day.day} {day:%B %Y}",
        "as_of": f"{_ts(pd.Timestamp(D.cutoff(day)))} (the night before)",
        "holiday": "public holiday" if cal["is_holiday"] else "minor holiday" if cal["is_minor_holiday"] else "none",
        "units": "cabs = forecast rides / 2.5 rides per cab-hour; cab-hours = cabs summed over the day's hours",
        "models": {"GBM": "Project 1 gradient-boosting day-ahead forecast (the recommended plan)",
                   "naive": "four-week same-hour average (the usual rule)"},
        "totals": {"gbm_cab_hours": round(g_total), "naive_cab_hours": round(n_total),
                   "difference_cab_hours": round(g_total) - round(n_total),
                   "difference_pct": round(100 * (g_total / n_total - 1)),
                   "gbm_peak": f"{round(by_hour.gbm_cabs.max())} cabs at {hour_label(int(by_hour.gbm_cabs.idxmax()))}",
                   "naive_peak": f"{round(by_hour.naive_cabs.max())} cabs at "
                                 f"{hour_label(int(by_hour.naive_cabs.idxmax()))}"},
        "by_time_of_day": blocks,
        # only zones that really go up / down; on a day where GBM is above the usual rule everywhere, cuts is "none"
        "zones_where_gbm_adds_most": zone_rows(order[order > 0].index[::-1][:4]) or "none",
        "zones_where_gbm_cuts_most": zone_rows(order[order < 0].index[:4]) or "none",
        "airports": zone_rows(["JFK Airport", "LaGuardia Airport"]),
        "weather_forecast_midtown": {
            "temp_c_min": round(w.temp_c.min()), "temp_c_max": round(w.temp_c.max()),
            "feels_like_c_min": round(w.feels_like_c.min()), "precip_mm_total": round(w.precip_mm.sum()),
            "likely_snow_hours": _span(int(snow.hour.min()), int(snow.hour.max()) + 1) if len(snow) else "none",
            "wind_kmh_max": round(w.wind_kmh.max()), "snow_depth_cm_max": round(100 * w.snow_depth_m.max())},
        "nws_alerts_in_force": [{"alert": r.alert, "areas": r.areas, "from": _ts(r.begins), "until": _ts(r.ends),
                                 "issued": _ts(r.sent)} for r in al.itertuples()] or "none",
        "weather_caution": f"yes ({', '.join(reasons)})" if reasons else "no",
    }


# ---------------------------------------------------------------- chat tools (read-only, one day)
def zone_plan(day: date, zone: str, start_hour: int = 0, end_hour: int = 24) -> dict:
    names, err = resolve_zones(zone)
    if err:
        return {"error": err}
    if not (0 <= start_hour < end_hour <= 24):
        return {"error": "Hours must satisfy 0 <= start_hour < end_hour <= 24 (end is exclusive)."}
    p = _plan_with_names(day)
    p = p[p.zone_name.isin(names) & (p.hour >= start_hour) & (p.hour < end_hour)]
    lw = D.last_week(day)
    lw = lw[lw.zone_id.isin(p.zone_id.unique()) & (lw.hour >= start_hour) & (lw.hour < end_hour)]
    h = p.groupby("hour")[["gbm_cabs", "naive_cabs"]].sum().join(lw.groupby("hour").last_week_cabs.sum())
    return {
        "zones_included": names, "hours": _span(start_hour, end_hour),
        "hourly": [{"hour": hour_label(int(i)), "gbm_cabs": round(r.gbm_cabs), "naive_cabs": round(r.naive_cabs),
                    "same_hour_last_week_actual_cabs": round(r.last_week_cabs)} for i, r in h.iterrows()],
        "total_cab_hours_over_window": {"gbm": round(h.gbm_cabs.sum()), "naive": round(h.naive_cabs.sum()),
                                        "last_week_actual": round(h.last_week_cabs.sum()),
                                        "note": "cab-hours = cabs summed over the hours; not a number of cabs"},
    }


def rank_zones(day: date, start_hour: int = 0, end_hour: int = 24, by: str = "gbm_minus_naive", n: int = 5,
               order: str = "highest") -> dict:
    if not (0 <= start_hour < end_hour <= 24):
        return {"error": "Hours must satisfy 0 <= start_hour < end_hour <= 24 (end is exclusive)."}
    col = {"gbm_minus_naive": "diff_cabs", "gbm_cabs": "gbm_cabs", "naive_cabs": "naive_cabs"}[by]
    p = _plan_with_names(day)
    p = p[(p.hour >= start_hour) & (p.hour < end_hour)]
    z = p.groupby("zone_name")[["gbm_cabs", "naive_cabs", "diff_cabs"]].sum()
    z = z.sort_values(col, ascending=(order == "lowest")).head(max(1, min(n, 49)))
    return {"ranked_by": f"{by} cab-hours, {order} first", "hours": _span(start_hour, end_hour),
            "zones": [{"zone": i, "gbm_cab_hours": round(r.gbm_cabs), "naive_cab_hours": round(r.naive_cabs),
                       "gbm_minus_naive": round(r.gbm_cabs) - round(r.naive_cabs)} for i, r in z.iterrows()]}


def tomorrow_conditions(day: date) -> dict:
    f = day_facts(day)
    return {k: f[k] for k in ["date", "as_of", "holiday", "totals", "by_time_of_day", "weather_forecast_midtown",
                              "nws_alerts_in_force"]}
