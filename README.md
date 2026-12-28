# Mini Clinical Data Platform

Turns four raw clinical CSV files into one cleaned, pseudonymized DuckDB database that
researchers can query for patient counts.

The raw files are linked by patient ID, contain identifying details and need checking before
research use. This project cleans them, protects identities and answers aggregate questions such as:

> How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at
> least one HbA1c above 5.7% after their first metformin date?

## Architecture
CSV files -> ingestion checks -> cleaning -> pseudonymization -> DuckDB -> queries -> CLI and API

Built with Python, DuckDB, FastAPI and pytest.

## Project structure
    src/ingest.py     file and column checks, loading as text
    src/clean.py      cleaning rules and rejection log
    src/database.py   pseudonymization and database schema
    src/run.py        builds the database
    src/queries.py    every query a researcher may run
    src/guard.py      differencing guard
    src/api.py        web API
    src/index.html    web page
    tests/            automated tests
    DESIGN.md         design decisions

## Setup
    python3 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt

Put `patients.csv`, `conditions.csv`, `medications.csv` and `observations.csv` in one folder.
The data is never committed.

## One command
    python3 src/run.py path/to/data_folder && python3 src/queries.py

    Replace `path/to/data_folder` with any folder containing `patients.csv`, `conditions.csv`,
    `medications.csv` and `observations.csv` in the same layout.

This runs two steps:
1. `run.py` checks, cleans and pseudonymizes the data, then creates:
   - `output/clinical.duckdb`: the research database
   - `output/rejection_log.csv`: every rejected or removed row, with its reason
   - `output/pipeline_report.txt`: what each stage did
2. `queries.py` prints the answer to the research question (66 on the supplied data).

## Queries
    python3 src/queries.py list
    python3 src/queries.py diagnosis 44054006
    python3 src/queries.py drug metformin
    python3 src/queries.py lab 4548-4
    python3 src/queries.py bands
    python3 src/queries.py cohort diagnosis=44054006 drug=metformin

## API and web page
    DATA_DIR=data uvicorn api:app --app-dir src

Open http://127.0.0.1:8000 (API documentation at `/docs`). `DATA_DIR` is the input folder.

- `GET /research`: the research answer
- `GET /count?filter=drug=metformin`: patient count; repeat `filter` for up to 3 conditions
- `GET /values`: values available to filter on

## Testing
The tests use small made-up datasets, so they don't need the real data.

Correct inputs: the whole pipeline and edge cases (18th birthday, same-day test, exactly 5.7,
unit conversion, earliest prescription, counting each patient once):

    python3 -m pytest tests/test_correct_inputs.py -v

Bad inputs: wrong unit, impossible date, unknown patient, a query built to single out one
patient, implausible value, missing file and disallowed queries:

    python3 -m pytest tests/test_bad_inputs.py -v

All tests:

    python3 -m pytest -v

To see the singling-out protection on the supplied data, run in this order:

    python3 src/run.py data
    python3 src/queries.py cohort diagnosis=44054006 drug=metformin
    python3 src/queries.py cohort diagnosis=44054006 drug=metformin lab=4548-4

The first cohort is released (215). The second is refused because it is too close to the first.

## Privacy
Patient IDs are replaced, only counts are returned, and small or revealing groups are refused.
The data is pseudonymized, not anonymous.

## Limitations
The API has no authentication, the differencing guard is partial, and this is a research tool,
not for clinical decisions. See `DESIGN.md`.

## AI assistance
Built with help from Claude and ChatGPT. The log is in `DESIGN.md`.

## Configuration
Set `PSEUDONYM_KEY` to keep the same made-up IDs between runs. Never commit the key.