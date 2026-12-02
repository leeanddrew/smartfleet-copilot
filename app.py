"""SmartFleet Copilot: tomorrow's dispatch dashboard with an AI briefing and ask-the-map chat.

    streamlit run app.py
"""
from datetime import date

import anthropic
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from smartfleet import chat, llm
from smartfleet import data as D
from smartfleet import events as E
from smartfleet.briefing import write_briefing
from smartfleet.event_agent import ALERT_SHARE, scout

st.set_page_config(page_title="SmartFleet Copilot", page_icon="🚕", layout="wide")

# Colors (dataviz reference palette): GBM = series 1 blue, naive = series 2 orange, actual = primary ink.
GBM_C, NAIVE_C, ACTUAL_C, MUTED = "#257de0", "#f47230", "#191919", "#666666"
# Event alerts: outlines on top of the red/blue fill, so neither red nor blue
EVENT_C = {"fewer_pickups": "#d99a00", "more_pickups": "#00a37a"}
EVENT_WORD = {"fewer_pickups": "Fewer pickups", "more_pickups": "More pickups"}
DIVERGING = [[0, "#0f4a96"], [0.25, "#84b9f3"], [0.5, "#efefef"], [0.75, "#f2a0a0"], [1, "#b3282a"]]
SEQUENTIAL = [[0, "#eaf3fe"], [0.35, "#9dc8f7"], [0.7, "#257de0"], [1, "#0e3d7e"]]
ALL_ZONES = "All 49 zones"
DEFAULT_DAY = date(2026, 1, 25)


def fmt_hour(h: int) -> str:
    return f"{(h % 12) or 12} {'am' if h < 12 else 'pm'}"


def fmt_when(ts: pd.Timestamp) -> str:
    return f"{ts:%a} {ts.day} {ts:%b}, {fmt_hour(ts.hour)}"


def fmt_span(a: int, b: int) -> str:
    return f"{fmt_hour(a)}–{'midnight' if b == 24 else fmt_hour(b)}"


def zone_centers() -> dict:
    """Rough label point per zone: the mean of its outline's vertices."""
    out = {}
    for f in D.zone_shapes()["features"]:
        g = f["geometry"]
        rings = [g["coordinates"][0]] if g["type"] == "Polygon" else [p[0] for p in g["coordinates"]]
        ring = max(rings, key=len)
        out[f["properties"]["zone_name"]] = (sum(x for x, _ in ring) / len(ring), sum(y for _, y in ring) / len(ring))
    return out


cached = st.cache_data(show_spinner=False)
plan, weather, alerts_known = cached(D.plan), cached(D.weather), cached(D.alerts_known)
reveal_actuals, reveal_cost = cached(D.reveal_actuals), cached(D.reveal_cost)
briefing_for = cached(write_briefing)  # also cached on disk by smartfleet.llm
scout_for = cached(scout)  # likewise

# ---------------------------------------------------------------- controls
first, last = D.date_range()
c1, c2, c3 = st.columns([1.1, 1.6, 3])
try:  # ?day=YYYY-MM-DD opens a given day directly (handy for demo links)
    start_day = min(max(date.fromisoformat(st.query_params.get("day", "")), first), last)
except ValueError:
    start_day = DEFAULT_DAY
day = c1.date_input("Plan for", value=start_day, min_value=first, max_value=last,
                    help="Replay mode: any day in the Project 1 test year, seen as of 6 pm the night before.")
metric = c2.radio("Map shows", ["GBM minus naive", "GBM cabs", "Naive cabs"], horizontal=True,
                  help="Naive = four-week same-hour average (today's rule). GBM = Project 1 gradient boosting.")
st.session_state.setdefault("hour", 18)
hour = c3.slider("Hour", 0, 23, format="%d:00", key="hour")

cut = D.cutoff(day)
st.markdown(f"## Tomorrow's dispatch: {day:%A} {day.day} {day:%B %Y}")
st.caption(f"As of {fmt_when(pd.Timestamp(cut))} the night before · 49 zones (47 Manhattan + JFK + LaGuardia) · "
           f"cabs = forecast rides ÷ {D.RIDES_PER_CAB_HOUR:g} rides per cab-hour")

p = plan(day)
at_hour = p[p.hour == hour]

# event scout (LLM feature C): flags are validated and their numbers computed by code; the forecast is unchanged
scouted, scout_error = None, None
if llm.configured():
    try:
        with st.spinner("Scouting tomorrow's events..."):
            scouted = scout_for(day)
    except anthropic.APIError as e:
        scout_error = str(e)
flags = [f for f in scouted["flags"] if f["level"] == "alert"] if scouted else []  # map + alert boxes
watches = [f for f in scouted["flags"] if f["level"] == "watch"] if scouted else []  # weaker: listed only
live_flags = [f for f in flags if f["start_hour"] <= hour < f["end_hour"]]
by_hour = p.groupby("hour")[["gbm_cabs", "naive_cabs"]].sum()

left, right = st.columns([1.55, 1], gap="large")

# a map click (read from the widget state before the map is drawn) selects that zone; the dropdown below stays
# usable, and only a new click overrides it
pts = (st.session_state.get("map") or {}).get("selection", {}).get("points", [])
clicked = pts[0].get("location") if pts else None
if clicked is not None and clicked != st.session_state.get("last_click"):
    st.session_state.last_click = clicked
    st.session_state.zone = p.loc[p.zone_id == int(clicked), "zone_name"].iloc[0]
chosen = st.session_state.get("zone", ALL_ZONES)

# ---------------------------------------------------------------- map
with left:
    if metric == "GBM minus naive":
        # symmetric scale fitted to the selected hour, so this hour's differences are readable
        col, scale, lim = "diff_cabs", DIVERGING, max(at_hour.diff_cabs.abs().max(), 5)
        rng, bar_title = (-lim, lim), "GBM − naive<br>cabs"
    else:
        col = "gbm_cabs" if metric == "GBM cabs" else "naive_cabs"
        # one scale for both models at this hour, so toggling GBM/naive compares like with like
        scale, rng, bar_title = SEQUENTIAL, (0, at_hour[["gbm_cabs", "naive_cabs"]].max().max()), "Cabs"
    fig = go.Figure(go.Choroplethmap(
        geojson=D.zone_shapes(), featureidkey="properties.zone_id", locations=at_hour.zone_id, z=at_hour[col],
        colorscale=scale, zmin=rng[0], zmax=rng[1], marker_line_width=0.6, marker_line_color="#ffffff",
        customdata=at_hour[["zone_name", "gbm_cabs", "naive_cabs", "diff_cabs"]].round(0),
        hovertemplate="<b>%{customdata[0]}</b><br>GBM %{customdata[1]:,.0f} cabs · naive %{customdata[2]:,.0f}"
                      "<br>difference %{customdata[3]:+,.0f}<extra></extra>",
        colorbar=dict(title=dict(text=bar_title, font=dict(size=12)), thickness=12, len=0.6, x=0.99),
        selected=dict(marker=dict(opacity=1)), unselected=dict(marker=dict(opacity=1)),  # no fading on click
    ))
    if chosen != ALL_ZONES:  # outline the selected zone
        z_sel = at_hour[at_hour.zone_name == chosen]
        fig.add_choroplethmap(geojson=D.zone_shapes(), featureidkey="properties.zone_id", locations=z_sel.zone_id,
                              z=[0] * len(z_sel), colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]],
                              showscale=False, marker_line_width=3, marker_line_color=ACTUAL_C, hoverinfo="skip")
    centers = zone_centers()
    for direction in EVENT_C:  # outline zones with an event alert at this hour, and mark them ▼ / ▲
        fz = {z: f for f in live_flags if f["direction"] == direction for z in f["zones"]}
        if not fz:
            continue
        ids = p.drop_duplicates("zone_name").set_index("zone_name").loc[list(fz), "zone_id"]
        fig.add_choroplethmap(geojson=D.zone_shapes(), featureidkey="properties.zone_id", locations=ids,
                              z=[0] * len(ids), colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]],
                              showscale=False, marker_line_width=3.5, marker_line_color=EVENT_C[direction],
                              hoverinfo="skip")
        fig.add_scattermap(lon=[centers[z][0] for z in fz], lat=[centers[z][1] for z in fz], mode="markers",
                           marker=dict(size=11, color=EVENT_C[direction]),
                           hovertext=[f"<b>{z}</b><br>{EVENT_WORD[direction]}: {f['event_name']}<br>"
                                      f"{fmt_span(f['start_hour'], f['end_hour'])}" for z, f in fz.items()],
                           hoverinfo="text", showlegend=False)
    # portrait framing: Manhattan plus both airports, so the map is tall enough to sit beside the right panel
    fig.update_layout(map=dict(style="carto-positron", center=dict(lat=40.742, lon=-73.885), zoom=10.3),
                      height=660, margin=dict(l=0, r=0, t=0, b=0))
    st.caption(f"**{metric}** at **{fmt_hour(hour)}**. Click a zone for its hourly plan."
               + (" Red: GBM stages more cabs than the usual rule; blue: fewer." if col == "diff_cabs" else "")
               + (" Gold outline and dot: an event alert at this hour (fewer pickups expected)."
                  if live_flags else f" {len(flags)} event alert(s) at other hours." if flags else ""))
    st.plotly_chart(fig, on_select="rerun", selection_mode="points", key="map", width="stretch")

    # ------------------------------------------------------------ event alerts (under the map they annotate)
    st.markdown("#### :material/campaign: Event alerts")
    if not llm.configured():
        st.info("Add your Parley key to `.env` to scout tomorrow's events.")
    elif scout_error:
        st.error(f"Event scout unavailable: {scout_error}")
    else:
        if not flags:
            st.markdown(f":material/check_circle: No event alert. None of tomorrow's {len(scouted['candidates'])} "
                        "permits and major events has a past edition that clearly cut pickups.")
        for i, f in enumerate(flags):
            a, pl = f["analog"], f["plan"]
            st.warning("  \n".join([
                f"**▼ {f['event_name']} · {fmt_span(f['start_hour'], f['end_hour'])}** · fewer pickups expected in "
                f"{', '.join(f['zones'])}",
                f["reason"],
                f"Last edition ({a['date']}): **{a['share_of_usual']:.0%}** of usual pickups (normal "
                f"{a['normal_range'][0]:.0%}–{a['normal_range'][1]:.0%}). GBM plans **{pl['gbm_cab_hours']:,}** "
                f"cab-hours here (usual rule {pl['usual_rule_cab_hours']:,}) and does not know about the event."]),
                icon=":material/event:")
            b1, b2, _ = st.columns([1, 1, 2.2])
            b1.button("Show on map", key=f"evmap_{i}", icon=":material/map:", width="stretch",
                      on_click=lambda h=f["start_hour"], z=f["zones"][0]: st.session_state.update(hour=h, zone=z))
            if f.get("source_url"):
                b2.link_button("Permit record", f["source_url"], icon=":material/open_in_new:", width="stretch")
        e1, e2 = st.columns(2)
        if watches:
            with e1.expander(f"On the radar: {len(watches)} weaker signal(s)"):
                for f in watches:
                    a = f["analog"]
                    ev = (f"last edition {a['share_of_usual']:.0%} of usual (normal {a['normal_range'][0]:.0%}–"
                          f"{a['normal_range'][1]:.0%})" if a else "no earlier edition measured")
                    st.markdown(f"**{f['event_name']}** · {fmt_span(f['start_hour'], f['end_hour'])} · "
                                f"{', '.join(f['zones'])}  \n{f['reason']} *({ev})*")
                st.caption("Not shown on the map: in the backtest, flags without a clear past effect were right "
                           "about half the time.")
        with (e2 if watches else e1).expander("How the scout decided"):
            st.caption(f"An AI agent ({scouted['model']}) reviewed {len(scouted['candidates'])} NYC event permits and "
                       "annual major events and looked up earlier editions. Code checks every flag, computes every "
                       f"number and decides what becomes an alert: last edition at or below {ALERT_SHARE:.0%} of the "
                       "usual rule and outside its normal range. The GBM forecast is not changed.")
            st.markdown(scouted["dismissed_summary"] or "(no summary)")
            for n, a_, _ in scouted["tool_calls"]:
                if n != "submit_flags":
                    st.caption(f"{n}({', '.join(f'{k}={v!r}' for k, v in a_.items())})")
            for r in scouted["rejected"]:
                st.caption(f":material/block: Rejected flag for {r.get('event_id')}: {r['rejected_because']}")

# ---------------------------------------------------------------- tomorrow panel
with right:
    st.markdown("#### Tomorrow")
    w = weather(day)
    snow = w[w.likely_snow]
    icon = (":material/ac_unit:" if len(snow) else ":material/rainy:" if w.precip_mm.sum() >= 1
            else ":material/thermostat:" if w.temp_c.max() >= 32 else ":material/partly_cloudy_day:")
    precip = f"{w.precip_mm.sum():.0f} mm precipitation" + (
        f", mostly snow ({fmt_hour(snow.hour.min())}–{fmt_hour(snow.hour.max())})" if len(snow) else "")
    st.markdown(f"{icon} **{w.temp_c.min():.0f} to {w.temp_c.max():.0f} °C** (feels like {w.feels_like_c.min():.0f}) · "
                f"{precip} · wind up to {w.wind_kmh.max():.0f} km/h"
                + (f" · snow on the ground {w.snow_depth_m.max() * 100:.0f} cm" if w.snow_depth_m.max() >= 0.01 else ""))
    st.caption("Archived Open-Meteo GFS forecast for Midtown (what was forecast, not what happened).")

    al = alerts_known(day)
    if al.empty:
        st.markdown(":material/check_circle: No NWS watches, warnings or advisories in force for tomorrow.")
    for r in al.itertuples():
        box = st.error if r.level == 3 else st.warning if r.level == 2 else st.info
        box(f"**{r.alert}** ({r.areas})  \n{fmt_when(r.begins)} → {fmt_when(r.ends)} · issued {fmt_when(r.sent)}",
            icon=":material/warning:")

    st.markdown("#### :material/edit_note: AI briefing")
    if not llm.configured():
        st.info("Add your Parley key to `.env` (see `.env.example`) to get a written briefing.")
    else:
        try:
            with st.spinner("Writing tomorrow's briefing..."):
                b = briefing_for(day)
            with st.container(border=True):
                st.markdown(b["text"])
            st.caption(f"Written by {b['response']['model']} from the numbers on this page; it sees no actual "
                       "pickups. Check before acting.")
            with st.expander("Facts the briefing was given"):
                st.code(b["facts"], language="json")
        except anthropic.APIError as e:
            st.error(f"Briefing unavailable: {e}")

    peak_h = int(by_hour.gbm_cabs.idxmax())
    g, n = by_hour.loc[hour, "gbm_cabs"], by_hour.loc[hour, "naive_cabs"]
    m1, m2 = st.columns(2)
    m1.metric(f"Cabs at {fmt_hour(hour)} (GBM)", f"{g:,.0f}", f"{g - n:+,.0f} vs naive {n:,.0f}",
              delta_color="off")
    m2.metric(f"Peak: {fmt_hour(peak_h)} (GBM)", f"{by_hour.gbm_cabs.max():,.0f}",
              f"naive peak {by_hour.naive_cabs.max():,.0f}", delta_color="off", delta_arrow="off")
    day_g, day_n = by_hour.gbm_cabs.sum(), by_hour.naive_cabs.sum()
    st.markdown(f"Cab-hours tomorrow: **{day_g:,.0f}** with GBM vs **{day_n:,.0f}** with the usual rule "
                f"(**{(day_g / day_n - 1):+.0%}**).")

    top = at_hour.sort_values("diff_cabs")
    st.markdown(f"**Biggest GBM changes at {fmt_hour(hour)}** (cabs, naive → GBM)")
    c_add, c_cut = st.columns(2)
    c_add.markdown("Adds  \n" + "  \n".join(f"{r.zone_name}: **{r.diff_cabs:+.0f}** ({r.naive_cabs:.0f} → "
                                              f"{r.gbm_cabs:.0f})" for r in top.tail(3).iloc[::-1].itertuples()))
    c_cut.markdown("Cuts  \n" + "  \n".join(f"{r.zone_name}: **{r.diff_cabs:+.0f}** ({r.naive_cabs:.0f} → "
                                              f"{r.gbm_cabs:.0f})" for r in top.head(3).itertuples()))

# ---------------------------------------------------------------- zone drill-down
st.divider()
names = [ALL_ZONES] + sorted(p.zone_name.unique())
zone = st.selectbox("Zone", names, key="zone")
sel = p if zone == ALL_ZONES else p[p.zone_name == zone]
hourly = sel.groupby("hour")[["gbm_cabs", "naive_cabs"]].sum()

revealed = st.toggle("**Reveal what actually happened** (backtest)", key="reveal",
                     help="Shows actual pickups and what each model's errors cost. "
                          "The manager could not have known this the night before.")

zfig = go.Figure()
zfig.add_scatter(x=hourly.index, y=hourly.naive_cabs, name="Naive (four-week average)",
                 line=dict(color=NAIVE_C, width=2))
zfig.add_scatter(x=hourly.index, y=hourly.gbm_cabs, name="GBM (Project 1)", line=dict(color=GBM_C, width=2))
if revealed:
    act = reveal_actuals(day)
    act = act[act.zone_id.isin(sel.zone_id.unique())].groupby("hour").pickups.sum() / D.RIDES_PER_CAB_HOUR
    zfig.add_scatter(x=act.index, y=act, name="Actual (cabs needed)", line=dict(color=ACTUAL_C, width=2, dash="dot"),
                     marker=dict(size=8), mode="lines+markers")
zfig.add_vline(x=hour, line=dict(color=MUTED, width=1, dash="dash"))
for f in flags:  # shade event-alert hours; label them only for one zone, where they cannot pile up
    if zone == ALL_ZONES or zone in f["zones"]:
        label = dict(annotation_text=f"▼ {f['event_name'][:40]}", annotation_position="top left",
                     annotation_font=dict(size=11, color=MUTED)) if zone != ALL_ZONES else {}
        zfig.add_vrect(x0=f["start_hour"] - 0.5, x1=f["end_hour"] - 0.5, fillcolor=EVENT_C[f["direction"]],
                       opacity=0.12, line_width=0, **label)
zfig.update_layout(
    title=dict(text=f"Cabs needed by hour · {zone}", font=dict(size=15)), height=340, hovermode="x unified",
    margin=dict(l=10, r=10, t=50, b=10), legend=dict(orientation="h", y=1.12, x=1, xanchor="right"),
    xaxis=dict(tickmode="array", tickvals=list(range(0, 24, 3)), ticktext=[fmt_hour(h) for h in range(0, 24, 3)],
               showgrid=False),
    yaxis=dict(title="cabs", rangemode="tozero", gridcolor="#ececec"), plot_bgcolor="#ffffff")
st.plotly_chart(zfig, width="stretch")

# ---------------------------------------------------------------- ask the map (LLM feature B)
st.markdown("#### :material/chat: Ask the map")
if not llm.configured():
    st.info("Add your Parley key to `.env` to ask questions in plain English.")
else:
    convo = st.session_state.setdefault("chats", {}).setdefault(str(day), {"api": [], "shown": []})
    for role, text, calls in convo["shown"]:
        with st.chat_message(role):
            st.markdown(text)
            if calls:
                st.caption("Looked up: " + "; ".join(f"{n}({', '.join(f'{k}={v!r}' for k, v in a.items())})"
                                                    for n, a, _ in calls))
    examples = ["How many cabs at JFK between 5 and 8 pm?", "Where does GBM cut the most cabs?",
                "Why is GBM different from the usual rule tomorrow?"]
    cols = st.columns([1, 1, 1, 0.45])
    clicked = next((q for c, q in zip(cols, examples) if c.button(q, key=f"ex_{q}", width="stretch")), None)
    if cols[3].button("Clear chat", icon=":material/delete:", width="stretch"):
        st.session_state.chats.pop(str(day), None)
        st.rerun()
    question = st.chat_input(f"Ask about {day:%a} {day.day} {day:%b}, e.g. how many cabs at Penn Station at 6 pm?") or clicked
    if question:
        try:
            with st.spinner("Looking it up..."):
                out = chat.ask(day, convo["api"], question)
            convo["api"] = out["history"]
            convo["shown"] += [("user", question, []), ("assistant", out["answer"], out["tool_calls"])]
            st.rerun()
        except anthropic.APIError as e:
            st.error(f"Chat unavailable: {e}")

# ---------------------------------------------------------------- backtest
if revealed:
    st.warning("**Backtest view.** Everything below uses actual pickups, which were not known the night before.",
               icon=":material/history:")
    c = reveal_cost(day).set_index("model")
    gb, nv = c.loc["gbm"], c.loc["naive"]
    saved = nv.total_cost - gb.total_cost
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Actual pickups (49 zones)", f"{gb.actual_rides:,.0f}",
              f"GBM forecast {gb.forecast_rides:,.0f} · naive {nv.forecast_rides:,.0f}", delta_color="off",
              delta_arrow="off")
    k2.metric("Cost of GBM errors", f"${gb.total_cost:,.0f}")
    k3.metric("Cost of naive errors", f"${nv.total_cost:,.0f}")
    k4.metric("GBM saved vs naive" if saved >= 0 else "GBM cost more than naive", f"${abs(saved):,.0f}",
              f"{saved / nv.total_cost:+.0%}", delta_color="normal" if saved >= 0 else "inverse")
    tbl = pd.DataFrame({
        "Model": ["GBM (Project 1)", "Naive (four-week average)"],
        "Missed rides": [gb.missed_rides, nv.missed_rides], "Missed-ride cost": [gb.missed_cost, nv.missed_cost],
        "Idle cab-hours": [gb.idle_cab_hours, nv.idle_cab_hours], "Idle cost": [gb.idle_cost, nv.idle_cost],
        "Total cost": [gb.total_cost, nv.total_cost]})
    st.dataframe(tbl, hide_index=True, width="stretch", column_config={
        "Missed rides": st.column_config.NumberColumn(format="%,.0f"),
        "Idle cab-hours": st.column_config.NumberColumn(format="%,.0f"),
        **{k: st.column_config.NumberColumn(format="$%,.0f") for k in ["Missed-ride cost", "Idle cost", "Total cost"]}})
    st.caption(f"Project 1 cost model: a missed ride costs its zone-hour fare value (after pass-through fees); every "
               f"{D.RIDES_PER_CAB_HOUR:g} surplus forecast rides is one idle cab-hour at "
               f"${D.IDLE_COST_PER_CAB_HOUR:.2f}. Over the whole test year: GBM $97.3M vs naive $129.2M.")
