# SmartFleet Copilot

#### Authors: Andrew Lee, Nafisah Abdulsalam, Olumayokun Awe, Ignacio Vazquez

---

A night-before dispatch dashboard for a NYC yellow-cab fleet, built on the
[Project 1 demand forecast](https://github.com/leeanddrew/ai-edge-nyc-taxi-demand). A map of the 49 busiest zones
(47 Manhattan + JFK + LaGuardia) shows where the gradient-boosting forecast (**GBM**) wants more or fewer cabs than the
usual four-week-average rule (**naive**), next to tomorrow's weather and NWS alerts. An LLM writes a short briefing
and answers plain-English questions about the plan, and an **event scout agent** flags parades, races and security
zones that will move demand in specific zones and hours; a labeled backtest reveals what actually happened and what
each model's errors cost. *15.071 The AI Edge, Project 2.* Plan: [`docs/project2_plan.pdf`](docs/project2_plan.pdf).

![Demo: St Patrick's Day 2026, from the map and the event scout's parade alert to the zone plan, the reveal, the AI briefing and ask-the-map](docs/demo.gif)

*A 48-second guided tour of St Patrick's Day 2026 (Tue 17 Mar), seen at 6 pm the night before. Smoother full-size
video: [`docs/demo.mp4`](docs/demo.mp4).*

## Architecture

```mermaid
flowchart LR
  P1[("data/p1/ (committed)<br/>P1 forecasts · cost model<br/>zones · weather · alerts")] --> D["smartfleet/data.py<br/>as-of guard"]
  D -->|plan, weather, alerts| V["map · zone chart<br/>tomorrow panel"]
  D -->|reveal_* only| B["backtest:<br/>actuals + $ cost"]
  D --> L["smartfleet/lookups.py<br/>day facts + 3 read-only tools"]
  L -->|facts JSON| A["briefing.py<br/>1 call per day"]
  L <-->|tool calls| C["chat.py<br/>tool-use loop"]
  EV[("data/events/ (committed)<br/>NYC event permits · major events<br/>precinct→zone · zone neighbors")] --> EE["smartfleet/events.py<br/>candidates · past editions · past effect"]
  D --> EE
  EE <-->|tool calls| S["event_agent.py<br/>event scout agent"]
  S -->|flags| VAL["validate + compute numbers<br/>(code)"]
  A & C & S --> M["llm.py<br/>Anthropic SDK + disk cache"] --> API[("MIT Parley or<br/>Anthropic API")]
  V & B & A & C & VAL --> UI["app.py (Streamlit)"]
```

- **Replay mode.** TLC trip data is published months late, so the app replays any day of the P1 test year
  (Sep 2025 – Aug 2026) as seen at 6 pm the night before. `data.py` keeps actual pickups behind `reveal_*` functions
  that only the labeled backtest calls; the LLM never sees them.
- **Code computes, the LLM words.** Every number, ranking and decision (including whether the briefing must warn that
  GBM ignores weather) is computed in `lookups.py`. The briefing model may only use numbers from the facts it is given;
  the chat model answers through three read-only tools (`zone_plan`, `rank_zones`, `tomorrow_conditions`) scoped to
  the replay day. No RAG: the data is small and structured, so direct lookups suffice.
- **Event scout (the one agent).** The GBM knows nothing about events, and the backtest shows they move demand:
  closures cut pickups along a route (St Patrick's 2026: Midtown Center at 41% of the GBM forecast) and push them into
  neighboring zones. Each night the agent reads the day's NYC event permits (Manhattan, filed in advance; ~250 a day,
  filtered by code to a median of 10) plus a short curated list of annual events that have no street-closure permit
  (UN General Assembly week, New Year's Eve, the Rockefeller tree lighting). It decides which events matter, finds last
  year's edition, measures what that edition did to pickups (`past_effect`: actual ÷ usual rule, with the normal range
  on ordinary weeks), and submits flags: event, zones, hours. **Code then validates every flag** (the event exists that
  day, zones are at or next to it, hours fit), computes every number shown with it, and grades it: an **alert** (map
  outline) needs a last edition at or below 70% of the usual rule and outside its normal range; anything weaker is a
  **watch**, listed but not mapped. The forecast itself is never changed.
- **Units.** Cabs = forecast rides ÷ 2.5 rides per cab-hour. GBM is P1's day-ahead model without observed weather
  (`gbm_dayahead`, test MAE 13.64). The backtest prices errors with the P1 cost model (missed ride = zone-hour fare
  value; idle cab-hour = $18.68); summed over the year it reproduces $97.3M (GBM) vs $129.2M (naive).
- **Cost control.** Each LLM request is cached on disk by a hash of its parameters (`data/llm_cache/`, git-ignored), so
  repeats are free; real calls are logged to `data/llm_cache/usage.jsonl`. Default model `claude-haiku-5-5`, about
  a tenth of a cent per briefing or answer at list prices.

## Setup

Requires **Python 3.12 or 3.13** and internet access (map tiles, LLM). No data download: everything the app reads is
committed in `data/p1/` (~16 MB). Tested from a fresh clone on Linux with Python 3.12 and 3.13.

```bash
git clone https://github.com/leeanddrew/smartfleet-copilot.git && cd smartfleet-copilot
python3.12 -m venv .venv && source .venv/bin/activate   # or python3.13; Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env          # then put your key in .env (git-ignored; never commit it)
streamlit run app.py          # http://localhost:8501
```

On Python 3.11 or older, `pip` stops with *No matching distribution found for numpy==2.5.4*. Without a newer Python,
[uv](https://docs.astral.sh/uv/) fetches one: `uv venv --python 3.13 .venv && uv pip install -r requirements.txt`, then
activate `.venv` as above.

`.env` points the official `anthropic` SDK at MIT Parley (`ANTHROPIC_BASE_URL=https://parley.api.mit.edu`) with a
Parley key. Outside MIT, delete the `ANTHROPIC_BASE_URL` line and use a standard Anthropic API key. Without any key
the dashboard still works; only the briefing and chat panels are disabled. Restart Streamlit after editing `.env`.

## Usage

1. **Pick a day** (or open `http://localhost:8501/?day=2026-01-25`). Good examples: 25 Jan and 23 Feb 2026 (winter
   storms), 4 Jul 2026 (holiday with rain), 2 Nov 2025 (NYC Marathon), 14 May 2026 (ordinary weekday).
2. **Read the map.** Choose *GBM minus naive*, *GBM cabs* or *Naive cabs* and an hour. Click a zone (or use the
   dropdown) for its hourly chart.
3. **Read the right panel:** weather forecast, NWS alerts in force at the cutoff, **event alerts** (*Show on map* jumps
   to the event's first hour and outlines its zones; *How the scout decided* lists every lookup it made), the AI briefing
   (expand *Facts the briefing was given* to audit it), and cab totals. Good event days: 17 Mar 2026 (St Patrick's),
   28 Jun 2026 (Pride), 23 Sep 2025 (UN General Assembly), 31 Dec 2025.
4. **Ask the map**, e.g. "How many cabs at JFK between 5 and 8 pm?" or "Why is GBM lower than the usual rule?". Each
   answer lists the lookups it used. It declines other boroughs, other dates and "what actually happened".
5. **Reveal what actually happened** adds actual pickups to the chart and the cost of each model's errors that day.

**Evaluations** (need a key; answers are cached, so reruns are free):

```bash
python eval/check_briefings.py   # E1: 30 days; every number in each briefing must appear in its facts
python eval/check_chat.py        # E2: 26 golden questions graded by code (lookups, rankings, refusals, ...)
python eval/check_events.py      # E4: event scout on all 365 test days, scored against actual pickups
```

| Evaluation (claude-haiku-5-5, one run each) | Result |
|---|---|
| E1 briefing numbers grounded / weather caution correct | 924 / 924, 30 / 30 days (v1 before fixes: 951 / 952, 29 / 30) |
| E2 chat golden questions passed | 26 / 26, incl. 5 / 5 required refusals and a prompt injection |
| E4 event scout, 365 days: alerts / days with an alert | 44 alerts on 36 days; 8 / 11 known big events alerted, 3 watched |
| E4 alerted zone-hours: GBM error vs the same zone-hours on ordinary weeks | 24% vs 13% (actual = 0.84 × GBM; fewer pickups than GBM on 67% of zone-hours) |

Per-case outputs are in `eval/results/`; [`eval/gallery.md`](eval/gallery.md) annotates successes and the failures
that led to fixes. These are smoke tests on one cheap model, not statistical guarantees. The alert cutoff (≤ 70% of the
usual rule last time) was chosen on the first E4 run; picked on Sep–Feb alone, it held on Mar–Aug (GBM error 29% vs
15%). A full E4 run makes about 1,000 model calls and costs about $0.70.

## Repository

| Path | Contents |
|---|---|
| `app.py` | Streamlit UI |
| `smartfleet/` | `data.py` (as-of data access), `lookups.py` (facts, tools), `llm.py` (client, cache), `briefing.py`, `chat.py`, `events.py` (event data and the scout's lookups), `event_agent.py` (the scout loop and flag validation) |
| `data/events/` | Filtered NYC event permits (Jun 2024 – Aug 2026), `major_events.csv` (hand-curated annual events), precinct→zone and zone-neighbor lookups, `manifest.json` |
| `data/p1/` | P1 exports: test-year forecasts and actuals, hourly history, ride values, zone shapes, weather forecasts, NWS alerts; `manifest.json` records the P1 commit and validation checks |
| `scripts/` | Rebuild `data/p1/` from a P1 checkout (run in the P1 environment): `export_from_p1.py` (stops unless it reproduces P1's published figures), `export_p1_raw.py`; `export_events.py` rebuilds `data/events/` from NYC Open Data (needs `shapely`) |
| `eval/` | E1, E2, E4 scripts, results, E3 gallery |
| `docs/` | 2-page plan (`build_plan.py` builds it), `demo.gif` / `demo.mp4` (`record_demo.py`: a guided tour recorded from the running app with Playwright and ffmpeg), and `capture_plan_shots.py` |

## Limitations

- **Not live:** replay only. Production needs a same-day trip feed (e.g. the fleet's own dispatch data).
- **Small leaks in the replay:** forecasts use data up to 24 h before each hour, so late-evening hours use a few hours
  past the 6 pm cutoff; the archived weather stitches the first hours of successive GFS runs, so it is closer to what
  happened than a true day-ahead forecast.
- **The model is blind to weather and events.** On the two 2026 storms GBM forecast 2.4× and 3.8× the rides that came.
  The briefing flags such days but cannot size the cut; explanations in the chat are context, not the model's reasoning.
- **Event coverage is partial.** Permits cover street events, not ticketed venues (Madison Square Garden, Javits), and
  the permit archive may include edits made after the night before. The curated annual list was written with hindsight,
  though every entry is a fixed annual event announced months ahead. Late-night airport surges (delayed flights), the
  largest single misses, are not knowable the night before. Event effects are measured from one past edition, so a
  flag's "like last time" figure is a what-if, not a forecast.
