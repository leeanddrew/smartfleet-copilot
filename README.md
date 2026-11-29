# SmartFleet Copilot

A night-before dispatch dashboard for a NYC yellow-cab fleet, built on the
[Project 1 demand forecast](https://github.com/leeanddrew/ai-edge-nyc-taxi-demand). A map of the 49 busiest zones
(47 Manhattan + JFK + LaGuardia) shows where the gradient-boosting forecast (**GBM**) wants more or fewer cabs than the
usual four-week-average rule (**naive**), next to tomorrow's weather and NWS alerts. An LLM writes a short briefing
and answers plain-English questions about the plan; a labeled backtest reveals what actually happened and what each
model's errors cost. *15.071 The AI Edge, Project 2.* Plan: [`docs/project2_plan.pdf`](docs/project2_plan.pdf).

![Demo: the storm night of 25 Jan 2026, from map and AI briefing to ask-the-map and the reveal](docs/demo.gif)

## Architecture

```mermaid
flowchart LR
  P1[("data/p1/ (committed)<br/>P1 forecasts · cost model<br/>zones · weather · alerts")] --> D["smartfleet/data.py<br/>as-of guard"]
  D -->|plan, weather, alerts| V["map · zone chart<br/>tomorrow panel"]
  D -->|reveal_* only| B["backtest:<br/>actuals + $ cost"]
  D --> L["smartfleet/lookups.py<br/>day facts + 3 read-only tools"]
  L -->|facts JSON| A["briefing.py<br/>1 call per day"]
  L <-->|tool calls| C["chat.py<br/>tool-use loop"]
  A & C --> M["llm.py<br/>Anthropic SDK + disk cache"] --> API[("MIT Parley or<br/>Anthropic API")]
  V & B & A & C --> UI["app.py (Streamlit)"]
```

- **Replay mode.** TLC trip data is published months late, so the app replays any day of the P1 test year
  (Sep 2025 – Aug 2026) as seen at 6 pm the night before. `data.py` keeps actual pickups behind `reveal_*` functions
  that only the labeled backtest calls; the LLM never sees them.
- **Code computes, the LLM words.** Every number, ranking and decision (including whether the briefing must warn that
  GBM ignores weather) is computed in `lookups.py`. The briefing model may only use numbers from the facts it is given;
  the chat model answers through three read-only tools (`zone_plan`, `rank_zones`, `tomorrow_conditions`) scoped to
  the replay day. No RAG and no autonomous agent: the data is small and structured, so direct lookups suffice.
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
3. **Read the right panel:** weather forecast, NWS alerts in force at the cutoff, the AI briefing (expand *Facts the
   briefing was given* to audit it), and cab totals.
4. **Ask the map**, e.g. "How many cabs at JFK between 5 and 8 pm?" or "Why is GBM lower than the usual rule?". Each
   answer lists the lookups it used. It declines other boroughs, other dates and "what actually happened".
5. **Reveal what actually happened** adds actual pickups to the chart and the cost of each model's errors that day.

**Evaluations** (need a key; answers are cached, so reruns are free):

```bash
python eval/check_briefings.py   # E1: 30 days; every number in each briefing must appear in its facts
python eval/check_chat.py        # E2: 26 golden questions graded by code (lookups, rankings, refusals, ...)
```

| Evaluation (claude-haiku-5-5, one run each) | Result |
|---|---|
| E1 briefing numbers grounded / weather caution correct | 924 / 924, 30 / 30 days (v1 before fixes: 951 / 952, 29 / 30) |
| E2 chat golden questions passed | 26 / 26, incl. 5 / 5 required refusals and a prompt injection |

Per-case outputs are in `eval/results/`; [`eval/gallery.md`](eval/gallery.md) annotates successes and the failures
that led to fixes. These are smoke tests on one cheap model, not statistical guarantees.

## Repository

| Path | Contents |
|---|---|
| `app.py` | Streamlit UI |
| `smartfleet/` | `data.py` (as-of data access), `lookups.py` (facts, tools), `llm.py` (client, cache), `briefing.py`, `chat.py` |
| `data/p1/` | P1 exports: test-year forecasts and actuals, hourly history, ride values, zone shapes, weather forecasts, NWS alerts; `manifest.json` records the P1 commit and validation checks |
| `scripts/` | Rebuild `data/p1/` from a P1 checkout (run in the P1 environment): `export_from_p1.py` (stops unless it reproduces P1's published figures), `export_p1_raw.py` |
| `eval/` | E1, E2 scripts, results, E3 gallery |
| `docs/` | 2-page plan (`build_plan.py` builds it), `demo.gif`, and the Playwright scripts that capture both from the running app |

## Limitations

- **Not live:** replay only. Production needs a same-day trip feed (e.g. the fleet's own dispatch data).
- **Small leaks in the replay:** forecasts use data up to 24 h before each hour, so late-evening hours use a few hours
  past the 6 pm cutoff; the archived weather stitches the first hours of successive GFS runs, so it is closer to what
  happened than a true day-ahead forecast.
- **The model is blind to weather and events.** On the two 2026 storms GBM forecast 2.4× and 3.8× the rides that came.
  The briefing flags such days but cannot size the cut; explanations in the chat are context, not the model's reasoning.
