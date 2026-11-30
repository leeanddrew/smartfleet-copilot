# SmartFleet Copilot: project context

15.071 The AI Edge, Project 2 (generative / agentic AI). Due **Mon 8 Dec 2026**, Demo Day 9 Dec.
Builds on Project 1: github.com/leeanddrew/ai-edge-nyc-taxi-demand (local checkout: `../ai-edge-nyc-taxi-demand`).

## Scope (decided 29 Nov 2026): keep it simple
A stakeholder-facing Streamlit app that embeds the Project 1 model. No RAG or autonomous agents unless clearly needed.

- **Stakeholder:** fleet operations manager, the night before.
- **Replay mode:** pick any date in the test year (Sep 2025 – Aug 2026) and view it as of the night before. TLC data
  lags months, so live forecasting is impossible; say so in the README.
- **Map:** 49 zones (47 Manhattan + JFK + LGA), colored by **GBM minus naive** (four-week average) cabs. Hour slider;
  click a zone for an hourly naive-vs-GBM chart. Cabs = forecast ÷ 2.5 rides per cab-hour.
- **Tomorrow panel:** weather (archived Open-Meteo *forecasts* from P1 raw data) and NWS alert flags.
- **LLM feature A, AI briefing:** one call per day turns the computed numbers into a short dispatcher note.
- **LLM feature B, ask-the-map chat:** plain-English Q&A answered through 2–3 simple data-lookup tools.
- **LLM feature C, event scout agent** (added 30 Nov 2026, branch `feature/event-agent`): a tool-use agent reviews the
  day's NYC event permits (`data/events/`, from `scripts/export_events.py`) plus `major_events.csv` (hand-curated annual
  events with no permit), finds last year's edition, measures its effect (`events.past_effect`, only dates ≤ day − 2),
  and submits flags. Code validates every flag and computes every number; the GBM forecast is never changed. Shown as
  map outlines + an "Event alerts" panel. Evaluated by `eval/check_events.py` (E4) over all 365 test days. Scope stays
  the replay test year; no live data.
- **Backtest mode** (clearly labeled): reveal actual pickups and the $ each model's errors cost, using the P1 cost model.
- `docs/project2_plan.pdf` is the current 2-page plan, built by `docs/build_plan.py` (run with the P1 .venv, which has
  reportlab). The earlier 8-page plan (analog-day RAG, override agent) is superseded; it survives only in git history.
- Dollar framing: day-ahead GBM costs $97.3M/yr vs $129.2M for the four-week average ($31.9M saved). The P1 README's
  $99.3M / $29.8M is the observed-weather GBM, which the app does not use.

## Evaluation (proportionate)
- Briefing accuracy: automated check that every number in the briefing matches the data (~30 days incl. storms, holidays).
- ~25 golden chat questions, including ones it should refuse (Brooklyn, other dates, "what actually happened tomorrow?").
- A handful of annotated successes and failures for the README and slides.

## Data
- `data/p1/` (committed): exported by `scripts/export_from_p1.py`, validated against the P1 README ($99.3M / $129.2M
  yearly error cost, day-ahead MAE 13.64). Use `gbm_dayahead` (no observed weather) as "GBM" and `four_week_avg` as "naive".
- Zone shapes, test-year weather and NWS alerts come from P1 raw files via `scripts/export_p1_raw.py`.
- `smartfleet/data.py` keeps actual pickups behind `reveal_*` functions; plan views and (later) the LLM must not use them.
- `ride_values.parquet` comes from test-year fares (the P1 method). Fine for the $ backtest, which matches P1.

## LLM
- Access via **MIT Parley** API, **~$30 budget**. Confirmed 29 Nov: Anthropic Messages API at
  `https://parley.api.mit.edu` (official `anthropic` SDK via `ANTHROPIC_BASE_URL` / `ANTHROPIC_API_KEY` in `.env`, which
  must never be committed). Parley lists current Claude models (`claude-haiku-5-5`, `claude-sonnet-5-5`,
  `claude-opus-5-5`, ...); the app uses `LLM_MODEL`, default `claude-haiku-5-5`.
- Principle: code computes every number and decision (incl. whether to add the weather caution); the LLM only words it.
- Develop on a cheap model; cache LLM responses to disk (`data/llm_cache/`, git-ignored) so reruns cost nothing.

## Deliverables
2-min video and 5–10 slides for the ops manager; a one-page README for an ML engineer (architecture, setup, usage).
