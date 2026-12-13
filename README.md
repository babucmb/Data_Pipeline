# Data Pipeline: API → SQLite → Analytics (Project)

A small but production-minded Python project that solves three tasks with **one shared codebase**:

| Task | Command | What it does |
|---|---|---|
| 1. API retrieval + storage | `fetch-books` | Fetches books (title, author, year) from the Open Library REST API and stores them in SQLite |
| 2. Processing + visualization | `scores-report` | Loads student scores (from an API URL or file), computes the average, draws a bar chart |
| 3. CSV import | `import-csv` | Validates and loads a users CSV (name, email) into SQLite |

Everything uses free tools only: Python standard library + `requests` + `matplotlib` (+ `pytest` for tests). No API keys.

## Architecture

```
            ┌────────────┐      ┌──────────────┐
 Open Library│ api_client │─────▶│              │
   REST API ─▶  (retry,   │      │              │      ┌───────────────┐
            │  timeout)  │      │    db.py     │◀────▶│ pipeline.db   │
            └────────────┘      │ (schema,     │      │ (SQLite, WAL) │
            ┌────────────┐      │  upserts)    │      └───────────────┘
 users.csv ─▶ importers  │─────▶│              │
            │(validation)│      └──────────────┘
            └─────┬──────┘
                  └─▶ outputs/rejected_rows.csv
            ┌────────────┐
 scores.json│ analytics  │──▶ average + outputs/scores.png
 (URL/file)─▶ (parse/stat/│
            │   plot)    │
            └────────────┘
        all driven by  cli.py  (argparse commands)
```

**Layers:** `cli` (user interface) → `api_client` / `importers` / `analytics` (logic) → `db` (storage). Each module has one job, so each is testable alone.

## Design decisions (why it is "production-style")

- **Resilient HTTP:** one `requests.Session` with timeouts and automatic retries with exponential backoff on 429/5xx. Failures become a clean `ApiError`.
- **Idempotent writes:** `INSERT ... ON CONFLICT DO UPDATE` on unique keys. Running any command twice never creates duplicates.
- **Safe SQL:** parameterized queries only (no string-built SQL), which prevents SQL injection.
- **Data integrity in the schema itself:** `NOT NULL`, `UNIQUE` (emails are case-insensitive), `CHECK` constraints, indexes, WAL mode.
- **Atomic batches:** each import is one transaction using `executemany`. All rows succeed or none do.
- **Bad data does not crash the run:** invalid CSV rows go to `rejected_rows.csv` with a line number and reason; the good rows still load. Malformed API records are skipped with a warning.
- **Headless charting:** matplotlib `Agg` backend, so it runs on servers/CI with no display.
- **Configurable:** env vars (`PIPELINE_DB`, `SCORES_SOURCE`, `BOOKS_API_URL`, ...) in `config.py`.
- **Tested:** 16 offline pytest tests (HTTP is faked, so tests are fast and deterministic).

## Setup

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Usage

```bash
python -m src.cli run-all                         # everything, in order
python -m src.cli fetch-books --query "machine learning" --limit 30
python -m src.cli import-csv data/users.csv
python -m src.cli scores-report                   # uses data/scores.json
python -m src.cli --help
pytest -q                                         # run tests
```

### Using a real API URL for scores (Task 2)

1. Put `scores.json` in your own GitHub repo.
2. Open it, click **Raw**, and copy the URL.
3. Run:
   ```bash
   python -m src.cli scores-report --source https://raw.githubusercontent.com/<user>/<repo>/main/scores.json
   ```
   Format: `{"students": [{"name": "Aarav", "score": 78}, ...]}`

### Inspect the database

```bash
sqlite3 data/pipeline.db "SELECT * FROM books LIMIT 5;"
sqlite3 data/pipeline.db "SELECT * FROM users;"
```

## Expected output

`python -m src.cli fetch-books` →
```
Books  -> received=5 inserted=5 updated=0
Title                                 | Author          | Year
--------------------------------------+-----------------+-----
Learning Python                       | Mark Lutz       | 1999
...
```
Run it again: `inserted=0 updated=5` (no duplicates).

`python -m src.cli import-csv` →
```
Users  -> received=7 inserted=6 updated=1 rejected=3
Rejected rows written to outputs/rejected_rows.csv
```
(the sample CSV has 3 deliberately bad rows and one duplicate email.)

`python -m src.cli scores-report` →
```
Students : 8
Average  : 78.88
Highest  : Meena (95)
Lowest   : Vikram (58)
Chart saved to outputs/scores.png
```
See `docs/sample_scores.png`.

## Project structure

```
data-pipeline/
├── README.md
├── requirements.txt
├── .gitignore
├── data/
│   ├── users.csv        # sample input (includes bad rows on purpose)
│   └── scores.json      # sample scores
├── src/
│   ├── config.py        # settings / env vars
│   ├── api_client.py    # resilient HTTP + book parsing
│   ├── db.py            # schema, upserts, queries
│   ├── importers.py     # CSV validation + import
│   ├── analytics.py     # scores parsing, stats, bar chart
│   └── cli.py           # command-line interface
├── tests/test_pipeline.py
├── docs/                # sample outputs
└── outputs/             # generated chart + rejected rows (git-ignored)
```

## Possible extensions

Alembic-style migrations, pagination for large API results, caching with ETags, a Dockerfile, GitHub Actions running `pytest`.
