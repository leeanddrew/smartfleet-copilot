# SmartFleet Copilot

A dispatch dashboard for NYC yellow-cab fleets that puts the
[Project 1 demand forecast](https://github.com/leeanddrew/ai-edge-nyc-taxi-demand) in front of the people who use it.

Each night a fleet operations manager decides how many cabs to stage in each zone tomorrow. SmartFleet Copilot shows
tomorrow's dispatch on a map of the 49 busiest zones, comparing the gradient-boosting forecast with the usual
four-week-average rule, alongside tomorrow's weather and NWS alerts. An LLM writes a short briefing for the
dispatcher and answers plain-English questions about the plan. A labeled backtest mode reveals what actually
happened and what each model's mistakes cost.

> **Status: work in progress** (15.071 The AI Edge, Project 2, due 8 Dec 2026). This README becomes the one-page
> technical guide (architecture, setup, usage, results) as the build progresses.

## Repository

| Path | Contents |
|---|---|
| `data/p1/` | Project 1 artifacts exported by `scripts/export_from_p1.py` (committed, ~16 MB; see below) |
| `app.py` | Streamlit dashboard |
| `smartfleet/data.py` | Data access: night-before plan vs after-the-fact `reveal_*` functions |
| `scripts/` | Data export scripts (run once, in the Project 1 environment) |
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
| `zones.geojson` | 49 | Zone shapes for the map (WGS84, dissolved and simplified, 24 kB) |
| `weather_test.csv` | 8,760 | Hourly archived Open-Meteo GFS forecast for Midtown, test year, NYC local time |
| `alerts_test.csv` | 147 | NWS watches, warnings and advisories for Manhattan, JFK and LGA with send / start / end times |
| `manifest.json` | – | Source commit, input hash, validation checks |

To regenerate, from a Project 1 checkout where the data pipeline and notebook have been run (use the P1 environment):

```bash
python scripts/export_from_p1.py --p1 ../ai-edge-nyc-taxi-demand   # forecasts, history, cost model (needs model table)
python scripts/export_p1_raw.py  --p1 ../ai-edge-nyc-taxi-demand   # zone shapes, weather, alerts (raw files only)
```

The script stops unless it reproduces the P1 README figures: yearly error cost of \$99.3M (gradient boosting) and
\$129.2M (four-week average), and day-ahead test MAE of 13.64.

## Setup

Requires Python 3.12+.

```bash
python3.13 -m venv .venv && source .venv/bin/activate   # or: uv venv --python 3.13 .venv
pip install -r requirements.txt
cp .env.example .env   # then add your LLM API key (MIT Parley); never commit .env
streamlit run app.py   # opens http://localhost:8501; add ?day=2026-01-25 to open a given day
```

## Usage

Pick a day in the test year (Sep 2025 – Aug 2026); the app shows it as the fleet manager would have seen it at
6 pm the night before. TLC publishes trip data months late, so live forecasting is impossible; this is replay mode.

- **Map:** the 49 zones colored by GBM minus naive cabs (or either model's cabs) at the chosen hour. Cabs = forecast
  rides ÷ 2.5 rides per cab-hour. GBM is P1's honest day-ahead gradient boosting (`gbm_dayahead`); naive is the
  four-week same-hour average. Click a zone (or use the dropdown) for its hourly chart.
- **Tomorrow panel:** the archived weather forecast, NWS alerts already issued and still in force at the cutoff, and
  cab totals for both models.
- **Reveal what actually happened:** a clearly labeled backtest that adds actual pickups and prices each model's
  errors with the P1 cost model. Summed over the year it reproduces \$97.3M (GBM) vs \$129.2M (naive).

Caveats: the day-ahead forecasts use data up to 24 hours before each hour, so the forecasts for late evening use a
few hours past the 6 pm cutoff. The weather archive stitches the first hours of successive GFS runs, so it is
closer to what happened than a true day-ahead forecast would be.

All data sources are public: NYC TLC trip records, NWS alerts via the Iowa Environmental Mesonet, and NYC Open
Data permitted events. None of them needs an API key; only the LLM does.
