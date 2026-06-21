# NBA ADP Monitor

First functional draft for an NBA scheduling monitoring system based on Athletic
Duty Periods (ADP). The tool ingests one CSV per team, converts game and travel
events into duty periods, applies configurable rules, and writes a flag report.

## Data Model

Each CSV row is a duty period:

- `GDP`: Game Duty Period
- `TDP`: Travel Duty Period

Required columns:

```csv
team,period_id,period_type,start_datetime,end_datetime,start_timezone,end_timezone,opponent,home_away,host_city,origin_city,destination_city,notes
```

`period_id` is recommended. If it is blank, the program generates one using the
team, period type, start timestamp, and source row number.

Datetimes must be local wall-clock values without timezone offsets. Timezones are
provided in `start_timezone` and `end_timezone`, for example:

```text
America/Los_Angeles
America/Denver
```

## ADP Calculation

The base event interval is expanded using buffers from `config/rules.yaml`:

```text
effective_start = start_datetime - pre_buffer
effective_end = end_datetime + post_buffer
ADP = effective_end - effective_start
```

Buffers are configurable by period type and apply to every team.

For `TDP` rows, the loader recalculates the base travel duration from
`origin_city` and `destination_city` using the travel model in
`src/nba_adp_monitor/travel.py` and the `travel` parameters in
`config/rules.yaml`. The CSV `start_datetime` and `end_datetime` on TDP rows
are not used as the travel window source of truth. The loader anchors travel to
the following scheduled event, targets arrival by
`travel.target_arrival_before_event_minutes`, and moves the window later only
when the previous scheduled event leaves insufficient room. TDP pre/post
buffers are still applied only from the main configuration, not from the travel
module.

## Current Provisional Rules

Rules are configured in `config/rules.yaml`. Each rule has an `enabled` switch
and named parameters:

```yaml
rules:
  max_single_adp:
    enabled: true
    limit_minutes: 840
```

The rule engine rejects unknown rule names, missing parameters, and misspelled
parameters so manual YAML edits fail early.

Operational rules:

- `max_single_adp`: flags a single GDP or TDP whose calculated ADP is above
  `limit_minutes`. Output flag: `MAX_SINGLE_ADP_EXCEEDED`.
- `min_rest_between_periods`: compares consecutive effective duty periods for
  the same team. If the rest interval is below `minimum_minutes`, the second
  period is flagged. If the interval is negative, the periods overlap. Output
  flags: `MIN_REST_VIOLATION`, `DUTY_PERIOD_OVERLAP`.
- `min_rest_after_travel_before_game`: applies when a TDP is immediately
  followed by a GDP. If rest is below `minimum_minutes`, the GDP is flagged.
  Output flag: `LOW_REST_AFTER_TRAVEL_BEFORE_GAME`.
- `timezone_violation`: applies only to TDP. If the start and end timezone UTC
  offsets differ by at least `minimum_timezone_delta_hours`, ADP is capped at
  `limit_minutes`. Output flag: `TIMEZONE_ADP_CAP_EXCEEDED`.
- `late_night_duty_end`: flags any GDP or TDP whose effective duty end lands
  between `start_minute_of_day` and `end_minute_of_day` in the period end
  timezone. Output flag: `LATE_NIGHT_DUTY_END`.
- `weekly_adp_cap`: sums ADP in any rolling 168-hour period and flags the
  duty period that makes the total exceed 60 duty hours. Output flag:
  `WEEKLY_ADP_CAP_EXCEEDED`.
- `monthly_adp_cap`: sums ADP in any rolling 672-hour period and flags the
  duty period that makes the total exceed 190 duty hours. Output flag:
  `MONTHLY_ADP_CAP_EXCEEDED`.
- `max_consecutive_duty_days`: flags the first duty period on the day where a
  team exceeds `limit_days` consecutive days with at least one duty period.
  Output flag: `MAX_CONSECUTIVE_DUTY_DAYS_EXCEEDED`.

Data validation flags:

- `MISSING_COUNTERPART_GAME`: a GDP row has no matching opponent GDP row.
- `GAME_HOST_CITY_MISMATCH`: both team CSVs contain the game, but disagree on
  `host_city`.
- `GAME_HOME_AWAY_MISMATCH`: both team CSVs mark the same side as `HOME` or
  `AWAY`.
- `GAME_END_TIME_MISMATCH`: both team CSVs contain the same game start, but
  disagree on `end_datetime`.

## Quick Start on macOS

Install `uv`:

```bash
brew install uv
```

Clone the repository and enter the project directory:

```bash
git clone <repo-url>
cd nba-adp-monitor
```

The repository includes `.python-version` set to Python 3.12. Create the local
virtual environment and install the locked dependencies:

```bash
uv sync --locked
```

`uv` creates and manages `.venv` for this project. You do not need to activate
the environment manually or run `pip install` yourself.

Run the CLI against the bundled sample data:

```bash
uv run nba-adp-monitor data/teams --rules config/rules.yaml --out reports
```

Outputs:

- `reports/flags.csv`
- `reports/summary.json`

The implementation is organized as a Python package so the Streamlit front end
reuses the same ingestion, rule evaluation, and reporting logic.

Run the frontend:

```bash
uv run nba-adp-frontend
```

Open <http://127.0.0.1:8501> in a browser. If port `8501` is already in use,
run `uv run nba-adp-frontend --port 8502` and open <http://127.0.0.1:8502>.

If this repository was copied or moved with an existing `.venv`, recreate the
environment before running commands:

```bash
rm -rf .venv nba_adp_monitor.egg-info src/nba_adp_monitor.egg-info
uv sync --locked
```

If Streamlit reports `ModuleNotFoundError: No module named 'nba_adp_monitor'`,
the most common cause is running a global or previously activated `streamlit`
binary instead of the one managed by `uv` for this project. Check the environment
with:

```bash
uv run python -c "import sys, nba_adp_monitor.config; print(sys.executable); print(nba_adp_monitor.config.__file__)"
```

The printed `config.py` path should be inside this repository at
`src/nba_adp_monitor/config.py`. Use the Streamlit command below instead of
running `streamlit run ...` directly from the shell.

## Basketball-Reference Import

The repository includes a reproducible importer for the 2024-25 regular-season
schedule from Basketball-Reference monthly schedule pages:

```bash
uv run python scripts/import_basketball_reference_schedule.py --season-end-year 2025 --rules config/rules.yaml --out data/teams
```

The importer uses Basketball-Reference `LOG` values as the real game duration
for GDP rows. It writes two GDP rows per game, one for each team, and infers TDP
rows from city changes between consecutive games. Basketball-Reference does not
publish team travel legs in that schedule table, so TDP rows are modelled
assumptions and are marked as inferred in the CSV notes.

## Streamlit Frontend

```bash
uv run nba-adp-frontend
```

The frontend loads the bundled team CSV files by default. It can also accept
uploaded team CSV files and a rules YAML file, then shows summary metrics,
loaded duty periods, rule settings, buffer settings, and an evaluation timeline
with affected and related periods.

## Tests

```bash
uv run python -m unittest discover -s tests
```
