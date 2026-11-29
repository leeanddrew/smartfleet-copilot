# SmartFleet Copilot

An LLM agent that turns a day-ahead taxi-demand forecast into a reviewed nightly fleet plan.

Each night a fleet operations manager decides how many cabs to stage in each NYC zone tomorrow. The
[Project 1 forecast](https://github.com/leeanddrew/ai-edge-nyc-taxi-demand) is accurate on normal days, but it
cannot read: on the two 2026 winter storms it predicted 2.4–3.8× the rides that came, and it misses parades,
marathons and road closures. SmartFleet Copilot reads tomorrow's NWS alerts and NYC event permits, retrieves
similar past days, proposes adjustments backed by that evidence, and hands the manager a briefing to approve.

> **Status: work in progress** (15.071 The AI Edge, Project 2, due 8 Dec 2026). The full plan is in
> [`docs/project2_plan.pdf`](docs/project2_plan.pdf). This README becomes the one-page technical guide
> (architecture, setup, usage, results) as the build progresses.

## Repository

| Path | Contents |
|---|---|
| `data/p1/` | Project 1 artifacts exported by `scripts/export_from_p1.py` (committed, ~16 MB; see below) |
| `scripts/` | Data export and fetch scripts |
| `smartfleet/` | Application package (tools, retrieval, agent): in progress |
| `eval/` | Evaluation harness: in progress |
| `docs/` | Project plan |

## Data from Project 1

`data/p1/` holds what the copilot needs from Project 1, so the 2.5 GB P1 pipeline never has to be rebuilt:

| File | Rows | Contents |
|---|---:|---|
| `forecasts_test.parquet` | 429,240 | Test year (Sep 2025 – Aug 2026), per zone-hour: actual pickups (for evaluation only) and P1 forecasts, incl. the day-ahead gradient-boosting model `gbm_dayahead` (test MAE 13.64) |
| `cv_residuals.parquet` | 216,384 | Out-of-fold day-ahead forecasts for Mar – Aug 2025, used to size forecast-error quantiles |
| `history_hourly.parquet` | 1,504,741 | Every zone-hour from Jan 2023: pickups, four-week normal, NWS alert flags, holidays |
| `ride_values.parquet` | 1,176 | P1 value of a missed ride per zone × hour of day |
| `zones.csv` | 49 | The modelled zones (47 Manhattan + JFK + LaGuardia) |
| `manifest.json` | – | Source commit, input hash, validation checks |

To regenerate, from a Project 1 checkout where the data pipeline and notebook have been run (use the P1 environment):

```bash
python scripts/export_from_p1.py --p1 ../ai-edge-nyc-taxi-demand
```

The script stops unless it reproduces the P1 README figures: yearly error cost of \$99.3M (gradient boosting) and
\$129.2M (four-week average), and day-ahead test MAE of 13.64.

## Setup

Requires Python 3.12+.

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then add your LLM API key (MIT Parley); never commit .env
```

All data sources are public: NYC TLC trip records, NWS alerts via the Iowa Environmental Mesonet, and NYC Open
Data permitted events. None of them needs an API key; only the LLM does.
