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

Environment variables (all optional, but for the sign-in's: see Sign-in):

| Variable       | Default | Description                          |
|----------------|---------|--------------------------------------|
| `PORT`         | `8000`  | Server port                          |
| `MAX_WORKERS`  | `3`     | Concurrent analysis jobs             |
| `MAX_UPLOAD_MB`| `100`   | Per-file upload size limit           |
| `JOB_TTL_HOURS`| `24`    | Hours before results are cleaned up  |
| `USAGE_URL`    | (unset) | The R&D broker, for the page's usage counts and for checking PINs |
| `USAGE_TOKEN`  | (unset) | The broker's `USAGE_POST_TOKEN`: adds the portal's counts, nothing else |
| `SIGNIN_TOKEN` | (unset) | The broker's `SIGNIN_TOKEN`: asks it about PINs, and tells it when samples change |
| `SESSION_SECRET` | (unset) | Signs the sign-in cookie; this server only. Changing it signs everyone out |
| `FRAME_ANCESTORS` | (unset) | Sites that may show the portal in a frame (your Confluence site), by origin, space- or comma-separated; unset, only the portal itself |
| `SIGNIN`       | (unset) | `off`: no sign-in at all, as before December 3 (a test portal) |
| `EXECUTION_URL` | (the live page) | The R&D suite's Execution page, which the line under a finished analysis opens |
| `ADMIN_CODE`   | (unset) | The Admin code; unset, Admin is off |

## Sign-in

Since December 3, 2026 the portal asks for the Hub's email and PIN itself (`app/signin.py`,
`app/templates/signin.html`). The R&D broker checks them (`POST /auth/pin`, with `SIGNIN_TOKEN`, a secret only the
broker and this server hold): it reads the Hub's users bin, hashes the PIN as the Hub does, and counts wrong PINs
(five lock that email for 15 minutes, each lock after that twice as long up to a day; 20 wrong tries in an hour lock a
network address). A right PIN gets a cookie signed with `SESSION_SECRET`: HttpOnly, Secure, for 30 days on that
browser, SameSite=Lax at the portal's own address and SameSite=None, Partitioned inside another site's page (a
Confluence embed signs in once there, kept for that site alone; a browser that won't keep it there is offered the
view in a new tab instead of a PIN box). Every hour the server asks the broker (`POST /auth/check`) whether the
person is still in the users bin, not disabled, and has had no PIN change or reset in the Hub since signing in (the
cookie records when that was), and ends the sign-in if not. Sign out is in the header, beside the name; Admin still
asks for its code.

Every route needs the sign-in but the sign-in page's own four (`POST /api/signin`, `POST /api/signout`,
`GET /api/signin/probe`, `GET /api/signin/me`): without it the API answers 401 (with `X-Portal-Signin`) and a page
shows the sign-in box. A request that changes anything must come from the portal's own pages (`Sec-Fetch-Site` or
`Origin`), else 403. Without `SIGNIN_TOKEN`, `SESSION_SECRET` or `USAGE_URL` the portal opens nothing and says
sign-in isn't set up; set `SIGNIN=off` for a portal meant to stay open.

Deploy: set `SIGNIN_TOKEN` (a new long random value) on the broker and deploy it first; then on this service the
same `SIGNIN_TOKEN`, a new `SESSION_SECRET`, `FRAME_ANCESTORS` (your Confluence site's address, e.g.
`https://<site>.atlassian.net`), with `USAGE_URL` already the broker's address, and deploy. No Hub change: its tile's
`#hub=` only fills in the email.

Tests (offline): `python3 scripts/helpers/test_signin.py` (the cookie, the gate, the routes, the hourly check, the
header, the counts' name) and `node scripts/helpers/test_page_signin.js` (the sign-in page and the portal page's
hook, with their mutants). The R&D repo's `calm/test/live/e2e.js --portal` runs it all for real against the broker.

## Objectives that follow the portal

Since December 24, 2026 an objective in the R&D suite's Execution can follow this portal: each sample its people analyse in
its quarter gives its values to the objective's KPIs. The broker works that out from the index this portal keeps; the
portal tells it when the index has changed (`app/objectives.py`: `POST /portal/samples` with `SIGNIN_TOKEN`, after a push,
a claim, or an admin's change) and shows what it answers under the finished analysis: which objective the sample counts toward, or why
it doesn't. Nothing waits for the answer, and nothing is lost without one: the broker asks again by itself. With
`SIGNIN=off` nothing is sent, so a test portal's samples never reach the suite.

An index entry has carried the sample's geometric area (`area`, in cm²) since the same day: an objective can count only
cells of a size. A sample stored before has none until it is analysed again or its build is edited in Admin.

`/?sample=NAME` opens Recall at that sample, with its details: the suite's Open in the portal.

Deploy the broker first (it answers 404 to this before its December 24 patch, and is then left alone for an hour). Nothing new
to set: `SIGNIN_TOKEN` and `USAGE_URL` are the sign-in's.

Tests (offline): `python3 scripts/helpers/test_objectives.py` (what is sent and when, the answers, the job, the area) and
`node scripts/helpers/test_page_objectives.js` (the line, the polling, opening a sample by its name).

## Usage counts

Since December 1, 2026 the page counts its own use for the CTO's Usage page (the R&D apps' `usage_app.html`),
as the R&D apps do (`PortalUsage` in `app/templates/index.html`): per day and person, its opening, the tab
chosen, each active minute, and its actions (`run`, `compare`, `recall`, `plot`, `overlay`, `export`,
`download`, `view`, `admin`), each also by the quarter hour it came in (for the Usage page's finer time
resolutions). Never what anyone typed, uploaded or opened, and the page says nothing about it.
It posts the counts to this server (`POST /api/usage`), a minute after the first, at 200 and when the page is
hidden; the server passes them on to the broker with `USAGE_TOKEN` and keeps nothing. With `USAGE_URL` or
`USAGE_TOKEN` unset, as on the test portal, the counts are dropped.

Who: since December 3 the server writes the signed-in person's email on every batch it passes on, whatever the
page sends (it sends no name), so the counts always carry one, embedded in Confluence too. The Hub's portal tile
still adds `#hub=` to the address; the page only takes it out.

Tests (offline): `node scripts/helpers/test_page_usage.js` (the counter and the page's hooks) and
`python3 scripts/helpers/test_usage_relay.py` (what this server passes on, and when).

## Help

Since December 8, 2026 every button describes itself: rest the pointer on one and after half a second a card says
what it does, why it's off when it is, and who can use it when that isn't everyone (`PortalHelp` in
`app/templates/index.html`). **Help**, beside Admin, opens on the tab you're on: its buttons in groups with Show me,
its guides, and on Analysis the analysis types (each script the form offers, the files it reads, what it stores and
every value its form asks for; About this script, beside Script, opens it there). Then every guide, What's new and
what the portal can do. A guide says one step at a time, rings its button and ticks the step when it happens. A dot
on Help and a one-time banner under the tabs point to notes a browser hasn't seen. Stop describing buttons, in the
card, or the switch in Help's footer turns the cards off in that browser (`portal-help-cards`); buttons that show only
an icon still show their name. Help itself sends nothing and counts nothing: the setting, the notes seen and a guide
under way are kept in the browser. Show me on a button inside a run opens the newest run first, as pressing its row
does.

The words are `app/help/*.json`: a file per tab (`analysis.json`, `recall.json`, `comparisons.json`, `trends.json`,
`admin.json` for the Admin window) and `shared.json` for the header, the small windows and Help itself. The notes are
`RELEASES.md`. The server reads and checks both as it starts (`app/helpwords.py`) and puts them in the page it serves;
a file missing or out of shape stops the start with what's wrong, so run the check below after editing either.

The rules every patch follows:

- Every `<button>`, `<a>` and clickable element carries `data-help="<key>"`, the key starting with its tab (`an.`,
  `rc.`, `cmp.`, `tr.`, `adm.`), `top.` for the header, `help.` for Help itself, or `ui.` for the shared Close and
  Cancel. A key set by script is written out in full, never built from a label. `data-help="none"` is for a
  window's backdrop, a run's row, a plot's thumbnail and a job's header, where a card would only get in the way.
- Its words go in that tab's file in `app/help/`: `label`; `does`, in a sentence or two (320 characters at most);
  `off`, when it can be turned off (or `data-off` with the reason, where the page knows it); `who`, when not
  everyone can use it; `where`, for a button that only shows once something is open; `find`, the words people search
  with; `icon` for a button that shows only an icon.
- No `title` on a keyed button: the card is its tooltip. An icon-only button keeps its `aria-label`; what a title
  said more than the name moves to `data-note`.
- A new task people do on purpose gets a guide step or a capability line; a new tab or pane gets its This tab words
  and a guide. A new script on the menu, or a new value on a script's form, gets its words in `analysis.json`'s
  `scripts`: what it's for, and whether it's checked for each sample.
- Every patch that changes the page adds a note at the top of `RELEASES.md`: `## YYYY-MM-DD · Title`, then `show:`
  (the keys that read New for 21 days), `quiet: yes` for a fix nobody needs to read about, `admin: yes` for the
  Admin window alone. Words-only changes need no note. Help never names the usage counts.
- Before delivering: `python3 scripts/helpers/test_help.py --reviewed --release` (once you've read the words of what
  changed, and with a note at the top of `RELEASES.md`), then every test.

Tests (offline): `python3 scripts/helpers/test_help.py` (the words against the page and the scripts: every button
keyed and worded, the guides' steps, the analysis types against `SCRIPT_MENU` and `SCRIPT_PARAMS`, `RELEASES.md`, and
the review and release stamps, with a fixture for each refusal and breaks of the check it must catch) and
`node scripts/helpers/test_page_help.js` (`PortalHelp` itself against a small fake page: the card's timing, words
and placement, off, Help's sections, Show me, guides, the dot and banner, with its mutants).

## Project Structure

```
analysis-portal-lite/
├── app/
│   ├── main.py           # FastAPI routes + job management
│   ├── signin.py         # The sign-in: cookie, gate around every route, its four routes
│   ├── helpwords.py      # Help's words and notes, read and checked at start, put in the page
│   ├── help/             # Help's words: a file per tab, shared.json, and the review and release stamps
│   └── templates/
│       ├── index.html    # Frontend UI
│       └── signin.html   # The sign-in page
├── scripts/
│   ├── __init__.py       # Script registry
│   ├── example.py        # Example script (replace with yours)
│   └── helpers/          # Shared utilities
│       └── __init__.py
├── requirements.txt
├── Dockerfile
├── RELEASES.md           # What's new: a note per patch that changes the page
└── README.md
```
