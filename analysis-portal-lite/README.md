# Analysis Portal (Lite)

A lightweight web portal for your team to upload CSV data, run Python analysis
scripts, and download results. No database, no cloud storage — just FastAPI
with temporary local file storage.

## Architecture

```
Browser  →  FastAPI  →  ProcessPoolExecutor  →  Your Python Scripts
               ↕                                   (CSVs in → PNGs + Excel out)
          /tmp/jobs/
        (auto-cleaned)
```

- Jobs run in a background process pool so multiple team members can submit concurrently
- Results are stored locally and auto-cleaned after 24 hours (configurable)
- No Redis, no database, no cloud accounts required

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run
uvicorn app.main:app --host 0.0.0.0 --port 8000

# Or with auto-reload during development
uvicorn app.main:app --reload --port 8000
```

Visit `http://localhost:8000`

### Docker (optional)

```bash
docker build -t analysis-portal .
docker run -p 8000:8000 analysis-portal
```

## Adding Your Analysis Scripts

1. Place your script in `scripts/`
2. Add a `run(input_dir, output_dir) -> dict` wrapper function
3. Register it in `scripts/__init__.py`

### Script Contract

```python
def run(input_dir: str, output_dir: str) -> dict:
    """
    Args:
        input_dir:  Path to folder containing uploaded CSV files
        output_dir: Path to folder where you write PNGs and Excel files

    Returns:
        dict with metadata, e.g. {"files": ["plot.png"], "status": "success"}
    """
```

Your scripts can import from each other and from `scripts.helpers` freely.

### Example: registering a script

```python
# scripts/__init__.py
from scripts.polarization import run as polarization_run
from scripts.durability import run as durability_run

SCRIPT_REGISTRY = {
    "Polarization Curves": polarization_run,
    "Durability Report": durability_run,
}
```

## Configuration

Environment variables (all optional):

| Variable       | Default | Description                          |
|----------------|---------|--------------------------------------|
| `PORT`         | `8000`  | Server port                          |
| `MAX_WORKERS`  | `3`     | Concurrent analysis jobs             |
| `MAX_UPLOAD_MB`| `100`   | Per-file upload size limit           |
| `JOB_TTL_HOURS`| `24`    | Hours before results are cleaned up  |
| `USAGE_URL`    | (unset) | The R&D broker, for the page's usage counts |
| `USAGE_TOKEN`  | (unset) | The broker's `USAGE_POST_TOKEN`: adds the portal's counts, nothing else |

## Usage counts

Since December 1, 2026 the page counts its own use for the CTO's Usage page (the R&D apps' `usage_app.html`),
as the R&D apps do (`PortalUsage` in `app/templates/index.html`): per day and person, its opening, the tab
chosen, each active minute, and its actions (`run`, `compare`, `recall`, `plot`, `overlay`, `export`,
`download`, `view`, `admin`), each also by the quarter hour it came in (for the Usage page's finer time
resolutions). Never what anyone typed, uploaded or opened, and the page says nothing about it.
It posts the counts to this server (`POST /api/usage`), a minute after the first, at 200 and when the page is
hidden; the server passes them on to the broker with `USAGE_TOKEN` and keeps nothing. With `USAGE_URL` or
`USAGE_TOKEN` unset, as on the test portal, the counts are dropped.

Who: the Hub's portal tile opens this address with the Hub sign-in after `#hub=` (base64 of
`{email, expiresAt}`), a part of the address that never reaches a server. The page keeps it in that browser
until the sign-in ends and takes it out of the address at once, so later visits from a bookmark count by name
too. Embedded in Confluence, or in a browser that hasn't come through the tile, the counts carry no name.

Tests (offline): `node scripts/helpers/test_page_usage.js` (the counter, who it names, and the page's hooks) and
`python3 scripts/helpers/test_usage_relay.py` (what this server passes on, and when).

## Project Structure

```
analysis-portal-lite/
├── app/
│   ├── main.py           # FastAPI routes + job management
│   └── templates/
│       └── index.html    # Frontend UI
├── scripts/
│   ├── __init__.py       # Script registry
│   ├── example.py        # Example script (replace with yours)
│   └── helpers/          # Shared utilities
│       └── __init__.py
├── requirements.txt
├── Dockerfile
└── README.md
```
