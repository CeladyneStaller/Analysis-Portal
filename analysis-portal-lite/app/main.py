"""
Analysis Portal (Lite) — FastAPI application.

Self-contained: no database, no Redis, no cloud storage.
Jobs run in a ProcessPoolExecutor and results live in /tmp until auto-cleaned.

Routes:
  GET  /                              → Frontend UI
  GET  /api/scripts                   → Available analysis scripts
  POST /api/upload                    → Upload CSVs + start analysis
  GET  /api/jobs/{id}                 → Job status
  GET  /api/jobs                      → All jobs (for page reload recovery)
  GET  /api/download/{id}/{filename}  → Download a result file
  POST /api/usage                     → The page's usage counts, passed on to the R&D broker
  GET  /api/view/runs/{key}/settings  → A stored sample's settings, to fill the Analysis form from
  POST /api/view/claims               → Claim samples stored before who analysed them was recorded

When the stored samples change, the R&D broker is told (app/objectives.py, December 24), and what a sample just analysed
counts toward in the suite comes back with its job (`counts`).

Every route needs a sign-in (app/signin.py, December 3): the Hub's email and PIN, checked by the R&D broker.
Without one the API answers 401 and a page shows the sign-in; app/signin.py has the four routes the sign-in
page itself uses, and the settings.
"""

import hmac
import json
import os
import uuid
import shutil
import time
import traceback
import threading
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from fastapi import FastAPI, UploadFile, File, Form, Query, HTTPException, Request
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse, StreamingResponse, Response
from starlette.concurrency import run_in_threadpool

from app import signin
from app import helpwords
from app import objectives

# ═══════════════════════════════════════════════════════════════════
# Config
# ═══════════════════════════════════════════════════════════════════

MAX_WORKERS = int(os.getenv("MAX_WORKERS", "3"))
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "500"))
JOB_TTL_HOURS = int(os.getenv("JOB_TTL_HOURS", "24"))
JOBS_DIR = Path(os.getenv("JOBS_DIR", "/tmp/analysis-portal-jobs"))
JOBS_DIR.mkdir(parents=True, exist_ok=True)

# ═══════════════════════════════════════════════════════════════════
# In-memory job store
# ═══════════════════════════════════════════════════════════════════

jobs: dict = {}  # job_id → job metadata dict
# job_id → {input file: content digest}, for the push only: kept apart from
# the job, which every status poll sends whole. Taken when the job finishes.
job_digests: dict = {}
# job_id → (email, name) of who started it, from the sign-in (December 2026):
# kept apart from the job for the same reason, and taken when it finishes.
job_by: dict = {}
jobs_lock = threading.Lock()

app = FastAPI(title="Analysis Portal")
# the portal's own sign-in (December 3): around every route, and the sign-in page's four
app.add_middleware(signin.SigninGate)
app.include_router(signin.router)
executor = ProcessPoolExecutor(max_workers=MAX_WORKERS, max_tasks_per_child=1)

# Pushes to JSONBin run here, one at a time in the order jobs finish, rather
# than in the job-completion callback. That callback runs on the process
# pool's management thread, so a push made there held up the completion and
# dispatch of every other job for as long as it took — and a push can now
# wait for a sample an admin operation holds (scripts/helpers/admin.py).
push_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="push")

TEMPLATE_DIR = Path(__file__).parent / "templates"
# Help's words and notes (app/help/*.json, RELEASES.md; December 8, 2026), read and checked once, here: a file missing
# or out of shape stops the server's start with what's wrong (helpwords.HelpError) rather than serving broken help.
HELP_DATA = helpwords.payload(helpwords.load())


# ═══════════════════════════════════════════════════════════════════
# Worker function (runs in a separate process)
# ═══════════════════════════════════════════════════════════════════

def _run_job(job_id: str, script_name: str, input_dir: str, output_dir: str,
             params: dict = None) -> dict:
    """
    Executed in the process pool. Imports the script, runs it,
    renames output files with sample name prefix, and returns result.
    """
    import importlib
    import scripts

    registry = scripts.SCRIPT_REGISTRY

    if script_name not in registry:
        raise ValueError(f"Unknown script: {script_name}")

    run_fn = registry[script_name]

    # ── Resolve sample name ──
    p = params or {}
    sample_name = p.get('sample_name', '').strip()
    if not sample_name:
        # Derive from input: use first directory name or first filename
        inp = Path(input_dir)
        entries = sorted(inp.iterdir())
        if entries:
            first = entries[0]
            if first.is_dir():
                sample_name = first.name[:18]
            else:
                sample_name = first.stem[:18]
            # Linux permits characters Windows does not, so a name derived from
            # an uploaded filename can still be unusable downstream.
            sample_name = sanitise_derived_name(sample_name)

    # A sample analysed again keeps the admin's dismissals of false OCV
    # deaths: read here, from the store, so the analysis is judged with them
    # and its outputs say so. Read in the worker, not the request: JSONBin
    # blocks. A failed read leaves them to the push, which applies the stored
    # ones itself.
    if script_name == 'FC Durability':
        # Only the store's: dismissals in an upload's own parameters are not
        # the sample's.
        p = {k: v for k, v in p.items() if k != 'ocv_dismissals'}
        if sample_name:
            try:
                from scripts.helpers import deaths
                stored = deaths.stored_dismissals(sample_name)
                if stored:
                    p['ocv_dismissals'] = stored
            except Exception as e:
                print(f"[deaths] job={job_id} dismissals not read: {e}", flush=True)

    result = run_fn(input_dir=input_dir, output_dir=output_dir, params=p)

    # Script short label
    short = scripts.SCRIPT_SHORT.get(script_name, script_name.replace(' ', ''))

    # ── Rename output files with prefix ──
    out = Path(output_dir)
    prefix = f"{sample_name}-{short}" if sample_name else short

    for f in sorted(out.rglob("*"), reverse=True):  # reverse to handle files before dirs
        if not f.is_file():
            continue
        new_name = f"{prefix}-{f.name}"
        new_path = f.parent / new_name
        f.rename(new_path)

    # ── Collect and group output files ──
    all_output = [f for f in out.rglob("*") if f.is_file()]

    DIR_LABELS = {
        'ecsa': 'ECSA',
        'eis': 'EIS',
        'crossover': 'H₂ Crossover',
        'polcurve': 'Polarization Curve',
        'ocv': 'OCV',
        'durability': 'Durability',
        'activation': 'Activation',
        'cleaning': 'Electrode Cleaning',
        'CLR': 'Catalyst Layer Resistance',
    }

    grouped = {}
    flat_list = []
    for f in sorted(all_output):
        rel = f.relative_to(out)
        parts = rel.parts
        # Hide internal sidecar JSON files from the user-facing listing
        if '_plot_data' in parts:
            continue
        flat_list.append(str(rel))
        if len(parts) > 1:
            dir_key = parts[0]
            label = DIR_LABELS.get(dir_key, dir_key.replace('_', ' ').title())
        else:
            label = script_name
        grouped.setdefault(label, []).append(str(rel))

    # Clean up matplotlib and free memory before worker exits
    try:
        import matplotlib.pyplot as _plt
        _plt.close('all')
    except Exception:
        pass
    import gc
    gc.collect()

    return {
        "output_files": flat_list,
        "output_groups": grouped,
        "script_result": result or {},
        "sample_name": sample_name,
    }


def _on_job_done(job_id: str, future):
    """Callback when a job finishes (success or failure)."""
    should_push = False
    push_args: dict = {}

    with jobs_lock:
        if job_id not in jobs:
            return
        try:
            result = future.result()
            jobs[job_id].update({
                "status": "complete",
                "message": "Analysis complete",
                "output_files": result["output_files"],
                "output_groups": result.get("output_groups", {}),
                "script_result": result["script_result"],
                "sample_name": result.get("sample_name", ""),
                "completed_at": datetime.now().isoformat(),
            })
            # Decide whether to push metrics. Skip comparison jobs (their
            # metrics live in the source runs already) and any job that
            # didn't produce output files.
            script_name = jobs[job_id].get("script", "")
            is_comparison = (script_name == "Plot Comparison"
                              or jobs[job_id].get("is_comparison"))
            if not is_comparison and result.get("output_files"):
                should_push = True
                # Isolated: this import runs in the main process, not the pool
                # worker that ran the analysis, so it can fail independently.
                # Letting it raise here would mark a successful analysis failed.
                try:
                    from scripts import SCRIPT_SHORT
                    _short = SCRIPT_SHORT.get(script_name, "")
                except Exception:
                    _short = ""
                push_args = {
                    'job_id': job_id,
                    'sample_name': jobs[job_id].get("sample_name", ""),
                    'script': script_name,
                    'output_dir': JOBS_DIR / job_id / "output",
                    'input_files': jobs[job_id].get("input_files", []),
                    'script_short': _short,
                    # Tier 1 summary scalars. Scripts that do not yet return a
                    # 'summary' key simply omit it; the record tolerates absence.
                    'summary': (result.get("script_result") or {}).get("summary"),
                    # Declared on the form; blank means it was auto-detected,
                    # in which case the record falls back to deriving the
                    # family from the file extensions.
                    'stand': (jobs[job_id].get("params") or {}).get("stand"),
                    # An FC Durability analysis's death table, which an
                    # admin's dismissal of a false death is applied to.
                    # Taken off the job's result, which every poll sends.
                    'fc_deaths': (result.get("script_result") or {}).pop("fc_deaths", None),
                    # The settings the run was analysed with and its input
                    # files' digests, kept with the run for the admin's
                    # duplicate scan (record.job_entry).
                    'params': _settings_of(script_name, jobs[job_id].get("params")),
                    'file_digests': job_digests.get(job_id) or None,
                    # Who analysed it, from the sign-in (none without one).
                    'by': (job_by.get(job_id) or ('', ''))[0] or None,
                    'by_name': (job_by.get(job_id) or ('', ''))[1] or None,
                    # When its settings were sent: an admin's edit of the
                    # sample's cell build made since is the later word.
                    'sent': _utc(jobs[job_id].get("submitted_at")),
                }
                # Set with "complete", so a poll never sees the job finished
                # with its push still to come. Cleared when the push has
                # recorded its outcome: the page keeps polling a finished job
                # until then, or a push warning would only appear after a
                # reload, and then reads the store again (viewIndexChanged).
                jobs[job_id]["push_pending"] = True
        except Exception as e:
            jobs[job_id].update({
                "status": "failed",
                "message": str(e),
                "error": traceback.format_exc(),
                "completed_at": datetime.now().isoformat(),
            })
        # The digests were for the push, which has its own copy now.
        job_digests.pop(job_id, None)
        job_by.pop(job_id, None)

    # Push to JSONBin outside the lock (an HTTP call can take up to ~20s under
    # retry; status polls must not wait for it) and off this thread.
    if should_push:
        try:
            push_executor.submit(_push_metrics, job_id, push_args)
        except RuntimeError:
            # The push thread has already been stopped: the interpreter is
            # shutting down, and the process pool is waiting for its jobs to
            # finish. Push here, as it always used to be, rather than lose it.
            _push_metrics(job_id, push_args)


def _push_metrics(job_id: str, push_args: dict):
    """Persist a finished job's metrics and record the outcome on the job."""
    stored = False
    try:
        from scripts.helpers.jsonbin import push_job_metrics
        # push_job_metrics performs its own configuration check and returns
        # a descriptive reason. Guarding this call with is_configured() made
        # an unconfigured environment completely silent — no warning, no
        # metrics_push entry, nothing to diagnose from. Always call, always
        # record the outcome.
        push_result = push_job_metrics(**push_args)
        if push_result.get('pushed'):
            stored = True
            # The views' copy of the index is up to 30 s old; a read made
            # now must find this run's entry as just written. Dropped before
            # push_pending clears, which is when the page reads it.
            try:
                from scripts.helpers import viewstore
                viewstore.forget_index()
            except Exception as e:
                print(f"[metrics] job={job_id} index cache not cleared: {e}", flush=True)
        with jobs_lock:
            if job_id in jobs:
                jobs[job_id]["metrics_push"] = push_result
                if not push_result.get('pushed'):
                    current_msg = jobs[job_id].get("message", "")
                    warning = ("Metrics push warning: "
                               + str(push_result.get('reason', 'unknown')))
                    jobs[job_id]["message"] = (
                        f"{current_msg} ({warning})" if current_msg else warning)
                elif push_result.get('dismissals_reapplied'):
                    jobs[job_id]["message"] = (
                        f"{jobs[job_id].get('message', '')} (stored with the sample's "
                        f"dismissed OCV deaths, which this job's downloads were not judged "
                        f"with: Recall shows the test as stored)").strip()
        print(f"[metrics] job={job_id} pushed={push_result.get('pushed')} "
              f"bin={push_result.get('bin_id')} "
              f"reason={push_result.get('reason')}", flush=True)
    except Exception as e:
        # Never let a metrics-push failure mark the analysis as failed.
        with jobs_lock:
            if job_id in jobs:
                jobs[job_id]["metrics_push"] = {
                    'pushed': False,
                    'reason': f'unexpected error: {e}'
                }
        print(f"[metrics] job={job_id} unexpected error: {e}", flush=True)
    finally:
        # What it counts toward in the R&D suite is asked for once it is stored, and the job goes on being polled for
        # it (counts_pending, set with the push over, so no poll sees both done). Nothing else waits for the answer.
        name = str(push_args.get('sample_name') or '')
        asked = stored and bool(name) and objectives.on()
        with jobs_lock:
            if job_id in jobs:
                if asked:
                    jobs[job_id]["counts_pending"] = True
                    jobs[job_id]["counts_say"] = objectives.expected()      # the page says it is looking it up
                jobs[job_id]["push_pending"] = False
        if asked and not objectives.tell([name], "stored", push_args.get('by') or "",
                                         then=lambda says: _counted(job_id, name, says)):
            _counted(job_id, name, None)


def _counted(job_id: str, name: str, says):
    """What the broker said the job's sample counts toward: kept on the job, for the line under it. None: no answer."""
    rows = (says or {}).get(name)
    with jobs_lock:
        if job_id in jobs:
            if rows:
                jobs[job_id]["counts"] = {"says": rows, "url": objectives.execution_url()}
            jobs[job_id]["counts_pending"] = False


# ═══════════════════════════════════════════════════════════════════
# Cleanup: remove expired jobs
# ═══════════════════════════════════════════════════════════════════

def _cleanup_old_jobs():
    """Remove jobs and their files after JOB_TTL_HOURS."""
    ttl_seconds = JOB_TTL_HOURS * 3600
    now = time.time()

    with jobs_lock:
        expired = []
        for jid, meta in jobs.items():
            job_dir = JOBS_DIR / jid
            if job_dir.exists():
                age = now - job_dir.stat().st_mtime
                if age > ttl_seconds and meta["status"] in ("complete", "failed"):
                    expired.append(jid)

        for jid in expired:
            shutil.rmtree(JOBS_DIR / jid, ignore_errors=True)
            del jobs[jid]


def _start_cleanup_timer():
    _cleanup_old_jobs()
    timer = threading.Timer(3600, _start_cleanup_timer)  # Run every hour
    timer.daemon = True
    timer.start()


@app.on_event("startup")
def startup():
    _start_cleanup_timer()


# ═══════════════════════════════════════════════════════════════════
# Routes
# ═══════════════════════════════════════════════════════════════════

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    # the page with who is signed in at the right of its header (the sign-in gate let it through), and Help's words
    page = signin.with_who((TEMPLATE_DIR / "index.html").read_text(), request.scope.get("portal_session"))
    return HTMLResponse(helpwords.inline(page, HELP_DATA))


@app.get("/api/diag/imports")
async def diag_imports():
    """Why the script registry is or is not working.

    Deliberately importable-independent: it reports an import failure instead
    of raising one, so it still answers when /api/scripts cannot. A bare 500
    says nothing, and the traceback goes to the deploy log where it is easy to
    miss.
    """
    import traceback
    out = {"ok": False, "registered": [], "missing": {}, "error": None}
    try:
        import scripts
        out["ok"] = True
        out["registered"] = sorted(scripts.SCRIPT_REGISTRY)
        out["missing"] = getattr(scripts, "MISSING_SCRIPTS", {})
        out["has_tolerant_registry"] = hasattr(scripts, "MISSING_SCRIPTS")
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
        out["traceback"] = traceback.format_exc().splitlines()[-12:]
    # The helper most likely to be deployed out of step with its callers.
    try:
        from scripts.helpers import record
        out["record_helpers"] = {
            name: hasattr(record, name)
            for name in ("stand_index", "stand_family", "stand_matches",
                         "parse_stand", "json_safe")}
    except Exception as e:
        out["record_helpers"] = f"{type(e).__name__}: {e}"
    return out


@app.get("/api/scripts")
async def list_scripts():
    # Report the reason rather than letting FastAPI return a bare
    # "Internal Server Error", which strands the caller with a JSON parse
    # failure and no idea what broke.
    try:
        from scripts import SCRIPT_REGISTRY, SCRIPT_PARAMS, SCRIPT_MENU, SCRIPT_LABELS
    except Exception as e:
        raise HTTPException(
            500, f"Script registry failed to import — {type(e).__name__}: {e}. "
                 f"See /api/diag/imports for detail.")
    # The dropdown offers SCRIPT_MENU, in its order, under each script's display
    # name. The other registered scripts — "Plot Comparison", which /api/compare
    # runs, among them — are not offered, though /api/upload still runs them.
    # `labels` names every script that is shown under another name, so the page
    # can call a job or a stored run's script by the same name the menu does.
    return {
        "scripts": [
            {
                "name": name,
                "label": SCRIPT_LABELS.get(name, name),
                "description": (SCRIPT_REGISTRY[name].__doc__ or "").strip().split("\n")[0],
                "params": SCRIPT_PARAMS.get(name, []),
            }
            for name in SCRIPT_MENU
        ],
        "labels": dict(SCRIPT_LABELS),
    }


# ═══════════════════════════════════════════════════════════════════
# View tab — read-only access to the JSONBin store
# ═══════════════════════════════════════════════════════════════════

@app.get("/api/view/runs")
def view_runs(sample: str = Query(None), script: str = Query(None),
              analysis: str = Query(None), stand: str = Query(None),
              since: str = Query(None), until: str = Query(None),
              limit: int = Query(None), force: bool = Query(False)):
    """Filtered list of historical runs from the index bin.

    `force` reads the index afresh instead of from the 30 s cache, for a caller
    that must see a push made a moment ago (the upload page asking whether a
    sample is stored yet).

    A plain function, so FastAPI runs it in its thread pool: reading JSONBin
    blocks, and the upload page now asks before every upload left on "Keep
    stored stand". On the event loop a slow JSONBin held up every other
    request, the upload and the job polls included.
    """
    from scripts.helpers import viewstore
    try:
        return viewstore.list_runs(sample=sample, script=script,
                                   analysis=analysis, stand=stand,
                                   since=since, until=until, limit=limit,
                                   force=force)
    except Exception as e:
        raise HTTPException(502, f"could not read index: {e}")


@app.get("/api/view/runs/{key}")
def view_run_detail(key: str):
    """One run's detail bin: full metrics, summary, and plot inventory. A plain
    function: a long durability test is a dozen reads of the store or more,
    which on the event loop held up every other request until they were in.

    `key` identifies a run by bin id, sample name or job id. Bin id is the
    unambiguous one and is what the UI sends, since a sample may still have
    more than one entry until migration consolidates them.

    The compressed sidecar blob is dropped from the response — it can be tens of
    KB and the browser never consumes it directly. The plot inventory reports
    which plots are renderable via /api/view/render instead.
    """
    from scripts.helpers import viewstore
    try:
        detail = viewstore.fetch_detail(key)
    except KeyError:
        raise HTTPException(404, f"no indexed run matching {key}")
    except Exception as e:
        raise HTTPException(502, f"could not read detail bin: {e}")
    # The death table and the dismissals reach the page as their view.
    slim = {k: v for k, v in detail.items()
            if k not in ('sidecars', 'fc_deaths', 'ocv_dismissals', 'ocv_death_history')}
    slim['plots'] = viewstore.run_plots(key)
    # An FC Durability test's deaths and their dismissals, as Recall shows them.
    try:
        from scripts.helpers import deaths
        dv = deaths.view(detail)
        if dv is not None:
            slim['ocv_death_view'] = dv
    except Exception as e:
        print(f"[deaths] view of {key} failed: {e}", flush=True)
    return slim


@app.get("/api/view/runs/{key}/settings")
def view_run_settings(key: str, script: str = Query(...)):
    """What the `script` form gets from a stored sample: its name, and each
    setting with the run or the results it came from, or that it was not
    recorded (owners.settings_for). For "Use a past sample" on the Analysis
    form and "New analysis from this sample" in Recall.

    A plain function, as the run list is: it reads JSONBin.
    """
    from scripts import SCRIPT_PARAMS, SCRIPT_MENU
    from scripts.helpers import owners, viewstore
    if script not in SCRIPT_PARAMS:
        raise HTTPException(400, f"Unknown script: {script}")
    try:
        entry, record = viewstore.fetch_record_light(key)
        people = viewstore.index_people(viewstore.fetch_index())
    except KeyError:
        raise HTTPException(404, f"no indexed run matching {key}")
    except Exception as e:
        raise HTTPException(502, f"could not read the sample: {e}")
    return owners.settings_for(record, script, SCRIPT_PARAMS, entry=entry, people=people,
                               menu=SCRIPT_MENU)


@app.post("/api/view/claims")
def view_claims(payload: dict, request: Request):
    """Claim samples stored before the portal recorded who analysed them,
    for the signed-in person ("This was mine"): {keys} -> {claimed, refused},
    and index_error when the records were claimed but the index couldn't be
    written (claiming them again finishes it). Only a sample nobody is
    recorded on or has claimed can be; only the admin takes a claim back
    (/api/admin/claims/remove)."""
    who = _signed_in(request)
    if not who:
        raise HTTPException(403, "Sign in to claim samples.")
    keys = (payload or {}).get("keys")
    if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
        raise HTTPException(400, "keys must be a list of sample keys")
    from scripts.helpers import owners, viewstore
    try:
        out = owners.claim_samples(keys, who[0], who[1])
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"{type(e).__name__}: {e}")
    # The claims are in records whose entries keep their timestamps, which the
    # detail caches are keyed by: the views read the store afresh.
    if out.get("claimed"):
        viewstore.clear_cache()
        objectives.tell(objectives.names_in({"claimed": out["claimed"]}), "claimed", who[0])
    return out


@app.post("/api/view/render")
async def view_render(payload: dict):
    """Re-render one historical plot from its stored sidecar → PNG.

    Server-side matplotlib (fork A): reuses the comparison renderer so the output
    matches the Analysis tab exactly. A single-item overlay is just the plot.
    Only the read of the store is in a worker thread: pyplot is for one thread
    at a time, so the drawing stays on the event loop.
    """
    from scripts.helpers import viewstore
    from scripts.helpers.plot_compare import render_overlay_comparison, load_sidecar
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    key = payload.get('key') or payload.get('job_id')
    plot = payload.get('plot')
    if not key or not plot:
        raise HTTPException(400, "key and plot are required")

    render_dir = JOBS_DIR / f"view-render-{uuid.uuid4().hex[:8]}"
    try:
        written = await run_in_threadpool(viewstore.materialize_sidecars, key, render_dir, plots=[plot])
        if not written:
            raise HTTPException(
                404, f"plot {plot!r} has no stored sidecar (an electrode cleaning's "
                     f"all-cycles plot is not stored; its values remain available)")
        sidecar_path = render_dir / '_plot_data' / f'{plot}.json'
        sidecar = load_sidecar(str(sidecar_path))
        item = {'label': plot, 'sidecar': sidecar, 'filename': f'{plot}.png',
                # An FC Durability test's death lines are told apart by colour.
                'ref_colors': str((sidecar or {}).get('plot_type') or '').startswith('fcdur_')}
        out_png = render_dir / f'{plot}.png'
        fig = render_overlay_comparison([item], save_path=str(out_png),
                                        title=plot)
        if fig:
            plt.close(fig)
        if not out_png.exists():
            raise HTTPException(500, "render produced no output")
        return FileResponse(str(out_png), media_type="image/png",
                            filename=f'{plot}.png')
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"render failed: {e}")
    finally:
        # The PNG is streamed from disk by FileResponse before this runs on
        # older Starlette, so only prune the sidecar temp, not the image.
        shutil.rmtree(render_dir / '_plot_data', ignore_errors=True)


@app.post("/api/view/compare")
async def view_compare(payload: dict):
    """Run a comparison across historical runs.

    Stages the selected runs' sidecars to disk, then goes through the same
    executor and job lifecycle as a live comparison — so results land in the
    Jobs list with the existing download, lightbox and compare machinery, and
    historical plots can be mixed with current ones.
    """
    import json as _json
    from scripts.helpers import viewstore

    selections = payload.get('selections') or []
    # A Comparisons chart's Export (from_chart) compares what the chart draws:
    # one plot as well, and every type it holds however few its plots. The
    # compare modal needs two plots of a type.
    least = 1 if payload.get('from_chart') is True else 2
    if len(selections) < least:
        raise HTTPException(400, "at least two selections are required" if least == 2
                            else "a selection is required")
    grouping_mode = payload.get('grouping_mode', 'plot_type')
    title = payload.get('title', '')
    image_format = payload.get('image_format', 'png')

    job_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-vcmp-" + uuid.uuid4().hex[:6]
    input_dir = JOBS_DIR / job_id / "input"
    output_dir = JOBS_DIR / job_id / "output"
    input_dir.mkdir(parents=True)
    output_dir.mkdir(parents=True)

    # Stage sidecars into per-source directories under this job's input.
    try:
        sources = await run_in_threadpool(viewstore.materialize_for_compare, selections, input_dir)
    except Exception as e:
        shutil.rmtree(JOBS_DIR / job_id, ignore_errors=True)
        raise HTTPException(502, f"could not stage historical sidecars: {e}")
    # A chart's curve no longer stored (its record stored again since the
    # chart read it) is said by name, not left out of the comparison quietly:
    # a conflict, on which the page reads the history again.
    missing = len(selections) - len(sources)
    if least == 1 and missing > 0:
        shutil.rmtree(JOBS_DIR / job_id, ignore_errors=True)
        from collections import Counter
        gone = list((Counter(str(s.get('label', '')) for s in selections)
                     - Counter(str(s.get('label', '')) for s in sources)).elements())
        names = ', '.join(gone[:3]) + (f" and {len(gone) - 3} more" if len(gone) > 3 else "")
        n = len(selections)
        which = (f"The curve on the chart ({names}) is" if n == 1 else
                 f"The {n} curves on the chart ({names}) are" if missing == n else
                 f"{missing} of the {n} curves on the chart ({names}) "
                 + ("is" if missing == 1 else "are"))
        raise HTTPException(
            409, which + " no longer stored: the store has changed since the chart was drawn.")
    if len(sources) < least:
        shutil.rmtree(JOBS_DIR / job_id, ignore_errors=True)
        raise HTTPException(
            400, "fewer than two selections had stored sidecars — an electrode "
                 "cleaning's all-cycles plots cannot be compared from history")

    # The comparison overlays plots of the same type and, for the modal, skips
    # any type with fewer than two. A selection spanning several analyses with
    # one plot each therefore produces nothing — which used to surface as a
    # failed job with a generic message, minutes later. Reject it here
    # instead. (A chart's Export draws a lone plot too, so is never rejected
    # here.)
    counts = viewstore.comparable_groups(sources)
    if not any(n >= least for n in counts.values()):
        shutil.rmtree(JOBS_DIR / job_id, ignore_errors=True)
        breakdown = ', '.join(f'{k} ×{v}' for k, v in sorted(counts.items()))
        raise HTTPException(
            400,
            "Nothing to compare: a comparison overlays plots of the same type, "
            "and no type has two or more here. Selected: " + breakdown +
            ". Pick the same plot type from two or more runs — for example the "
            "polarization curve from each of two samples.")

    samples = []
    for s in sources:
        nm = s.get('sample_name') or s['job_id']
        if nm not in samples:
            samples.append(nm)
    sanitized = '_'.join(''.join(c for c in s if c.isalnum() or c in '-_')
                         for s in samples)[:80] or 'Comparison'

    user_params = {
        'sources': _json.dumps(sources),
        'image_format': image_format,
        'title': title or f"Historical Comparison ({len(sources)} plot{'' if len(sources) == 1 else 's'})",
        'sample_name': sanitized,
        'grouping_mode': grouping_mode,
        # The fewest plots of a type the comparison draws: one for a chart's
        # Export.
        'min_group': least,
    }

    with jobs_lock:
        jobs[job_id] = {
            "job_id": job_id,
            "status": "running",
            "message": "Running historical comparison...",
            "script": "Plot Comparison",
            "input_files": [f"{s['sample_name']} / {s['filename']}"
                            for s in sources],
            "submitted_at": datetime.now().isoformat(),
            "is_comparison": True,
            "source_jobs": [s['job_id'] for s in sources],
        }

    future = executor.submit(
        _run_job, job_id, "Plot Comparison", str(input_dir), str(output_dir),
        user_params)
    future.add_done_callback(lambda f: _on_job_done(job_id, f))

    return {"job_id": job_id, "status": "running", "n_sources": len(sources)}


@app.get("/api/view/export")
def view_export(key: str = Query(...), analysis: str = Query(None),
                plot: str = Query(None)):
    """Export stored analysis data as xlsx. A plain function, as
    view_run_detail is.

    Three scopes, narrowing: the whole sample, one characterization, or one
    plot. Built entirely from the stored detail record — no source files and no
    re-rendering, so it is a data read rather than a compute job.
    """
    from fastapi.responses import Response
    from scripts.helpers import viewstore, xlsx_export

    try:
        detail = viewstore.fetch_detail(key)
    except KeyError:
        raise HTTPException(404, f"no indexed run matching {key}")
    except Exception as e:
        raise HTTPException(502, f"could not read detail bin: {e}")

    try:
        if plot:
            data = xlsx_export.build_plot_workbook(detail, plot)
        elif analysis:
            data = xlsx_export.build_analysis_workbook(detail, analysis)
        else:
            data = xlsx_export.build_sample_workbook(detail)
    except Exception as e:
        raise HTTPException(500, f"export failed: {e}")

    fname = xlsx_export.export_filename(detail, analysis or '', plot or '')
    return Response(
        content=data,
        media_type=("application/vnd.openxmlformats-officedocument"
                    ".spreadsheetml.sheet"),
        headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.post("/api/view/custom-export")
def view_custom_export(payload: dict):
    """The Comparisons custom plot's curves as an xlsx, every stored point.

    The custom plot overlays quantities of different analyses, which the
    server-side comparison (one plot type at a time) cannot draw, so its
    export is the chart's own PNG, saved in the browser, and this workbook:
    each curve read again from the plot the chart drew it from
    (viewstore.custom_plot_curves). A data read, not a job. A plain function,
    so FastAPI runs it in a worker thread: reading the store and building the
    workbook do not hold up every other request.
    """
    from fastapi.responses import Response
    from scripts.helpers import viewstore, xlsx_export

    curves = payload.get('curves') if isinstance(payload, dict) else None
    if not isinstance(curves, list) or not curves:
        raise HTTPException(400, "curves is required")
    if len(curves) > viewstore.CUSTOM_EXPORT_MAX:
        raise HTTPException(400, f"too many curves ({len(curves)}); "
                                 f"{viewstore.CUSTOM_EXPORT_MAX} is the most one export takes")
    # Each sample is a record to read; an unknown one reads the index again.
    keys = {str(c.get('key') or '') for c in curves if isinstance(c, dict)}
    if len(keys) > viewstore.CUSTOM_EXPORT_MAX_SAMPLES:
        raise HTTPException(400, f"too many samples ({len(keys)}); "
                                 f"{viewstore.CUSTOM_EXPORT_MAX_SAMPLES} is the most one export takes")
    try:
        rows = viewstore.custom_plot_curves(curves, str(payload.get('x') or ''))
        data = xlsx_export.build_custom_workbook(payload, rows)
    except Exception as e:
        raise HTTPException(502, f"could not build the workbook: {e}")
    return Response(
        content=data,
        media_type=("application/vnd.openxmlformats-officedocument"
                    ".spreadsheetml.sheet"),
        headers={"Content-Disposition": 'attachment; filename="custom-plot.xlsx"'})


@app.post("/api/view/series")
def view_series(payload: dict):
    """Plotted series for a set of stored plots, for charting in the browser.

    Every other read path returns a picture. This returns the numbers, so the
    Comparisons tab can redraw on every toggle without a round trip and without
    an executor job. Read-only; nothing is rendered or analysed. A plain
    function, run in a worker thread: its reads of the store (a JSONBin GET
    per record not cached, and one per characterization bin a curve is in, and
    decoding them) would otherwise stall every other request while they run,
    and the custom plot lists what each test stores through it.

    Each selection is {key, analysis, step} — the analysis's main plot for
    that unit — or names one plot outright with `plot`, or one type of plot
    in the unit with `plot_type` (viewstore.plot_series), or every plot of
    that type with `every` as well (viewstore.plot_series_batch).
    """
    from scripts.helpers import viewstore
    sels = payload.get('selections') or []
    if not isinstance(sels, list) or not sels:
        raise HTTPException(400, "selections is required")
    if len(sels) > 64:
        # A chart of sixty-four curves answers nothing, and the payload is the
        # part of this feature most likely to bite.
        raise HTTPException(400, f"too many selections ({len(sels)}); "
                                 f"64 is the most this returns at once")
    try:
        return viewstore.plot_series_batch(sels)
    except Exception as e:
        raise HTTPException(502, f"could not read series: {e}")


# ─────────────────────────────────────────────────────────────────────
#  Admin
# ─────────────────────────────────────────────────────────────────────
#
# The access code is read from the environment and compared here, not shipped
# to the browser. A code held in the frontend is readable by anyone who opens
# devtools and does nothing to a request that skips the modal — it guards
# against a mis-click, not against anything else, and these operations destroy
# data.
ADMIN_CODE = os.environ.get("ADMIN_CODE", "").strip()


def _require_admin(payload: dict):
    """Reject the request unless it carries the access code."""
    if not ADMIN_CODE:
        raise HTTPException(
            503, "Admin functions are disabled: ADMIN_CODE is not set on the "
                 "server. Set it in the environment to enable them.")
    got = str((payload or {}).get("code") or "").strip()
    if not hmac.compare_digest(got, ADMIN_CODE):
        raise HTTPException(403, "That code was not accepted.")


def _admin_call(fn, *a, **kw):
    """Run an admin operation, turning its refusals into 400s.

    The operations raise ValueError for the things an operator can fix — a
    name already in use, a family change not acknowledged — and those should
    reach the modal as a sentence, not as a 500.

    A change that was applied empties the View tab's caches: they would
    otherwise go on serving the index and records as they were for up to the
    index's TTL, and a rewritten record for as long as its entry's timestamp
    stays the same — which for an admin change is indefinitely.
    """
    from scripts.helpers import admin  # noqa: F401
    try:
        out = fn(*a, **kw)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"{type(e).__name__}: {e}")
    # An applied change rewrites detail bins without moving their index
    # entries' timestamps, which the views' detail cache is keyed by: the
    # views read the store afresh. `rebuilt` too: a rebuild whose index write
    # failed has still rewritten records.
    if kw.get('apply') or (isinstance(out, dict) and (out.get("applied") is True
                                                       or out.get("rebuilt"))):
        try:
            from scripts.helpers import viewstore
            viewstore.clear_cache()
        except Exception as e:
            print(f"[admin] view caches not cleared: {e}", flush=True)
        # The R&D suite's objectives read these samples too.
        if isinstance(out, dict) and (out.get("applied") is True or out.get("rebuilt")):
            objectives.tell(objectives.names_in(out), "removed" if getattr(fn, "__name__", "") == "delete_samples" else "corrected",
                            signin.WHO.get())
    return out


def file_digest(content: bytes) -> str:
    """An input file's content digest, as its run's record keeps it."""
    from scripts.helpers.record import file_digest as digest
    return digest(content)


def _utc(stamp):
    """A job's time, which is this machine's, as the store writes its times:
    UTC, to the second. None when there is none to read."""
    try:
        return (datetime.fromisoformat(str(stamp)).astimezone(timezone.utc)
                .isoformat(timespec="seconds").replace("+00:00", "Z"))
    except ValueError:
        return None


def _settings_of(script_name: str, params: dict):
    """The settings a run was analysed with, as its record keeps them: the
    fields its form declares (scripts.SCRIPT_PARAMS), less the sample name,
    image format and stand (record.stored_params). None when there are none
    or the form cannot be read: a push never fails over them."""
    try:
        from scripts import SCRIPT_PARAMS
        from scripts.helpers.record import stored_params
        declared = {f.get("key"): f.get("type") for f in SCRIPT_PARAMS.get(script_name, [])
                    if isinstance(f, dict) and f.get("key")}
        return stored_params(params or {}, declared) or None
    except Exception as e:
        print(f"[push] the run's settings were not kept: {e}", flush=True)
        return None


# The handlers below are plain functions, not coroutines, so FastAPI runs them
# in its worker threads. Each one makes blocking JSONBin calls — a duplicate
# scan or a rebuild preview reads a record per sample — and as coroutines
# they ran on the event loop and stalled every other request, job polling
# included, until they finished. Running concurrently is safe because the
# writes take the push locks (admin.py).

@app.post("/api/admin/unlock")
def admin_unlock(payload: dict):
    """Check the access code and report what the store holds."""
    _require_admin(payload)
    from scripts.helpers import admin
    return {"ok": True, **_admin_call(admin.list_samples)}


@app.post("/api/admin/duplicates")
def admin_duplicates(payload: dict):
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.find_duplicates)


@app.post("/api/admin/merge")
def admin_merge(payload: dict):
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.merge_duplicate_group,
                       payload.get("keys") or [],
                       str(payload.get("keep_name") or ""),
                       apply=bool(payload.get("apply")))


@app.post("/api/admin/merge-groups")
def admin_merge_groups(payload: dict):
    """Merge several duplicate groups, each under its own name, reviewed first.

    A preview by default. `prepare` adds the backup of every entry and record
    the merges would replace, with a `token` that `apply` must be given back
    with the same groups: it writes only if those samples are still exactly as
    the backup holds them (admin.merge_groups).
    """
    _require_admin(payload)
    from scripts.helpers import admin
    groups = payload.get("groups")
    if not isinstance(groups, list):
        raise HTTPException(400, "groups must be a list")
    return _admin_call(admin.merge_groups, groups,
                       prepare=bool(payload.get("prepare")),
                       apply=bool(payload.get("apply")),
                       token=str(payload.get("token") or ""))


def _setting_labels() -> dict:
    """{setting: [label, unit]} from the scripts' forms, for a comparison."""
    try:
        from scripts import SCRIPT_PARAMS
    except Exception:
        return {}
    out = {}
    for fields in SCRIPT_PARAMS.values():
        for f in fields:
            if isinstance(f, dict) and f.get("key") and f["key"] not in out:
                out[f["key"]] = [str(f.get("label") or f["key"]), ""]
    return out


@app.post("/api/admin/compare")
def admin_compare(payload: dict):
    """Two stored samples compared in full, for a near miss."""
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.compare_pair, str(payload.get("a") or ""),
                       str(payload.get("b") or ""), _setting_labels())


@app.post("/api/admin/not-duplicates")
def admin_not_duplicates(payload: dict):
    """Mark pairs of samples as different, so duplicate scans skip them."""
    _require_admin(payload)
    from scripts.helpers import admin
    pairs = payload.get("pairs")
    if not isinstance(pairs, list):
        raise HTTPException(400, "pairs must be a list")
    return _admin_call(admin.mark_not_duplicates, pairs, str(payload.get("note") or ""))


@app.post("/api/admin/not-duplicates/undo")
def admin_not_duplicates_undo(payload: dict):
    """Take a pair's "not duplicates" mark away."""
    _require_admin(payload)
    from scripts.helpers import admin
    keys = payload.get("keys")
    if not isinstance(keys, list):
        raise HTTPException(400, "keys must be a list")
    return _admin_call(admin.unmark_not_duplicates, keys)


@app.post("/api/admin/rename")
def admin_rename(payload: dict):
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.rename_sample,
                       str(payload.get("key") or ""),
                       str(payload.get("new_name") or ""),
                       apply=bool(payload.get("apply")))


@app.post("/api/admin/stand")
def admin_stand(payload: dict):
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.set_stand,
                       payload.get("keys") or [],
                       str(payload.get("stand") or ""),
                       apply=bool(payload.get("apply")),
                       allow_family_change=bool(payload.get("allow_family_change")))


@app.post("/api/admin/build")
def admin_build(payload: dict):
    """Add to or edit stored samples' cell builds: {keys, set: {field: value},
    apply, token}. Without apply, what would change, and the token that stands
    for it (admin.set_build)."""
    _require_admin(payload)
    from scripts import SCRIPT_PARAMS
    from scripts.helpers import admin
    return _admin_call(admin.set_build, payload.get("keys") or [],
                       payload.get("set") or {}, SCRIPT_PARAMS,
                       apply=bool(payload.get("apply")),
                       token=str(payload.get("token") or ""))


@app.post("/api/admin/claims")
def admin_claims(payload: dict):
    """Every claim made with "This was mine"."""
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.list_claims)


@app.post("/api/admin/claims/remove")
def admin_claims_remove(payload: dict):
    """Take claims back: {items: [{key, e}], apply}."""
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.remove_claims, payload.get("items") or [],
                       apply=bool(payload.get("apply")))


@app.post("/api/admin/repair-stands")
def admin_repair_stands(payload: dict):
    """Restore numbered stands the index lost to a derived family."""
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.repair_stands, apply=bool(payload.get("apply")))


@app.post("/api/admin/rebuild-electrolyzer")
def admin_rebuild_electrolyzer(payload: dict):
    """Rebuild electrolyzer entries stored under earlier rules.

    A preview by default, reading one record per electrolyzer sample and
    writing nothing. `prepare` adds the backup of everything the rebuild would
    replace, with the `keys` and `token` that `apply` must be given back: it
    writes only if those samples are still exactly as the backup holds them
    (admin.rebuild_electrolyzer).
    """
    _require_admin(payload)
    from scripts.helpers import admin
    keys = payload.get("keys") or []
    if not isinstance(keys, list):
        raise HTTPException(400, "keys must be a list")
    return _admin_call(admin.rebuild_electrolyzer,
                       apply=bool(payload.get("apply")),
                       prepare=bool(payload.get("prepare")),
                       keys=[str(k) for k in keys],
                       token=str(payload.get("token") or ""))


@app.post("/api/admin/rebuild-fuel-cell")
def admin_rebuild_fuel_cell(payload: dict):
    """Rebuild fuel-cell entries from their records, as a push would.

    As the electrolyzer rebuild: a preview by default, reading one record per
    fuel-cell sample and writing nothing; `prepare` adds the backup and the
    `keys` and `token` that `apply` must be given back (admin.rebuild_fuel_cell).
    """
    _require_admin(payload)
    from scripts.helpers import admin
    keys = payload.get("keys") or []
    if not isinstance(keys, list):
        raise HTTPException(400, "keys must be a list")
    return _admin_call(admin.rebuild_fuel_cell,
                       apply=bool(payload.get("apply")),
                       prepare=bool(payload.get("prepare")),
                       keys=[str(k) for k in keys],
                       token=str(payload.get("token") or ""))


@app.post("/api/admin/backup")
def admin_backup(payload: dict):
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.build_backup, payload.get("keys"))


@app.post("/api/admin/delete")
def admin_delete(payload: dict):
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.delete_samples,
                       payload.get("keys") or [],
                       purge=bool(payload.get("purge")),
                       apply=bool(payload.get("apply")))


@app.post("/api/admin/inspect-backup")
def admin_inspect_backup(payload: dict):
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.inspect_backup, payload.get("backup") or {})


@app.post("/api/admin/restore")
def admin_restore(payload: dict):
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.restore_backup,
                       payload.get("backup") or {},
                       payload.get("names") or [],
                       apply=bool(payload.get("apply")))


# ── OCV deaths: dismissing a false one (deaths.py, admin.py) ──

@app.post("/api/admin/deaths")
def admin_deaths(payload: dict):
    """FC Durability tests with an OCV death or a dismissal."""
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.list_deaths)


@app.post("/api/admin/deaths/detail")
def admin_death_detail(payload: dict):
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.death_detail, str(payload.get("key") or ""))


@app.post("/api/admin/deaths/dismiss")
def admin_death_dismiss(payload: dict):
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.dismiss_death, str(payload.get("key") or ""),
                       payload.get("event"), payload.get("start_h"),
                       str(payload.get("reason") or ""), str(payload.get("note") or ""),
                       apply=bool(payload.get("apply")))


@app.post("/api/admin/deaths/restore")
def admin_death_restore(payload: dict):
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.restore_death, str(payload.get("key") or ""),
                       str(payload.get("id") or ""), apply=bool(payload.get("apply")))


@app.post("/api/admin/deaths/settle")
def admin_death_settle(payload: dict):
    """A dismissal a rerun found no death for: move it to another death,
    keep it on file, or remove it."""
    _require_admin(payload)
    from scripts.helpers import admin
    return _admin_call(admin.settle_dismissal, str(payload.get("key") or ""),
                       str(payload.get("id") or ""), str(payload.get("action") or ""),
                       payload.get("event"), payload.get("start_h"),
                       apply=bool(payload.get("apply")))


@app.get("/api/view/cache")
async def view_cache():
    """Cache diagnostics for the view store."""
    from scripts.helpers import viewstore
    return viewstore.cache_stats()


# Characters Windows forbids in a file or directory name. Sample names become
# folder and file names on export and on the analysis stand, so a name carrying
# one of these produces files that cannot be written or opened on Windows —
# and the failure surfaces long after the analysis, somewhere unhelpful.
FORBIDDEN_NAME_CHARS = '<>:"/\\|?*'


def validate_sample_name(name):
    """Return an error message for an unusable sample name, or None.

    Only the characters Windows rejects outright. Trailing spaces and periods,
    and the reserved device names (CON, PRN, AUX, NUL, COM1-9, LPT1-9), are
    also invalid on Windows but are not checked here — they are far rarer in
    practice and rejecting them would surprise more often than it would help.
    """
    if name is None:
        return None
    text = str(name)
    if not text.strip():
        return None                      # empty is allowed; it gets derived
    bad = sorted({c for c in text if c in FORBIDDEN_NAME_CHARS})
    if bad:
        return (f'Sample name cannot contain {" ".join(bad)} — '
                f'these characters are not allowed in Windows file names. '
                f'Forbidden: {" ".join(FORBIDDEN_NAME_CHARS.replace(chr(92)*2, chr(92)))}')
    if any(ord(c) < 32 for c in text):
        return 'Sample name cannot contain control characters.'
    return None


def sanitise_derived_name(name):
    """Make a name derived from a filename safe.

    Derived names are a fallback rather than something the user typed, so a
    forbidden character is replaced instead of rejected — failing here would
    report a problem with a name nobody entered.
    """
    return ''.join('_' if (c in FORBIDDEN_NAME_CHARS or ord(c) < 32) else c
                   for c in str(name or ''))


def _signed_in(request: Request):
    """(email, name) of who is signed in, or None (SIGNIN=off, or no sign-in)."""
    from scripts.helpers.record import person_email, person_name
    sess = request.scope.get("portal_session") or {}
    email = person_email(sess.get("e"))
    return (email, person_name(sess.get("n"))) if email else None


@app.post("/api/upload")
async def upload_and_run(
    request: Request,
    script: str = Form(...),
    params: str = Form("{}"),
    files: list[UploadFile] = File(None),
    zipfile: UploadFile = File(None),
):
    import json
    import zipfile as zipmod
    from scripts import SCRIPT_REGISTRY, SCRIPT_LABELS
    if script not in SCRIPT_REGISTRY:
        raise HTTPException(400, f"Unknown script: {script}")
    # Block internal-only scripts from the upload endpoint
    INTERNAL_ONLY = {"Plot Comparison"}
    if script in INTERNAL_ONLY:
        raise HTTPException(400,
            f"'{script}' is invoked via the Compare Selected workflow, "
            f"not the upload flow. Select PNGs and click Compare instead.")
    if not files and not zipfile:
        raise HTTPException(400, "No files uploaded")

    try:
        _p = json.loads(params) if params else {}
    except Exception:
        _p = {}
    _err = validate_sample_name(_p.get('sample_name'))
    if _err:
        raise HTTPException(400, _err)

    # Parse params JSON
    try:
        user_params = json.loads(params)
    except json.JSONDecodeError:
        user_params = {}

    # Create job directories
    job_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    input_dir = JOBS_DIR / job_id / "input"
    output_dir = JOBS_DIR / job_id / "output"
    input_dir.mkdir(parents=True)
    output_dir.mkdir(parents=True)

    filenames = []
    digests = {}      # input file -> content digest, kept with the run

    if zipfile and zipfile.filename:
        # ── Zip upload: extract preserving folder structure ──
        zip_bytes = await zipfile.read()
        import io
        with zipmod.ZipFile(io.BytesIO(zip_bytes), 'r') as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                safe_path = Path(info.filename)
                if '..' in safe_path.parts:
                    continue
                dest = input_dir / safe_path
                dest.parent.mkdir(parents=True, exist_ok=True)
                data = zf.read(info)
                dest.write_bytes(data)
                filenames.append(info.filename)
                digests[info.filename] = file_digest(data)
    elif files:
        # ── Individual file upload ──
        for f in files:
            content = await f.read()
            if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
                shutil.rmtree(JOBS_DIR / job_id)
                raise HTTPException(413, f"{f.filename} exceeds {MAX_UPLOAD_MB}MB limit")
            safe_path = Path(f.filename)
            if '..' in safe_path.parts:
                continue
            dest = input_dir / safe_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
            filenames.append(f.filename)
            digests[f.filename] = file_digest(content)

    if not filenames:
        shutil.rmtree(JOBS_DIR / job_id)
        raise HTTPException(400, "No files received")

    # Register job
    with jobs_lock:
        jobs[job_id] = {
            "job_id": job_id,
            "status": "running",
            # The script by the name the dropdown gives it; `script` keeps its id.
            "message": f"Running {SCRIPT_LABELS.get(script, script)}...",
            "script": script,
            "input_files": filenames,
            # Read back when the run is pushed, to record the stand that was
            # declared on the form. Omitting it left the push deriving the
            # bare family from a file extension instead.
            "params": dict(user_params or {}),
            "submitted_at": datetime.now().isoformat(),
        }
        job_digests[job_id] = digests
        who = _signed_in(request)
        if who:
            job_by[job_id] = who

    # Submit to process pool
    future = executor.submit(
        _run_job, job_id, script, str(input_dir), str(output_dir), user_params
    )
    future.add_done_callback(lambda f: _on_job_done(job_id, f))

    return {"job_id": job_id, "status": "running", "files_received": filenames}


@app.post("/api/compare")
async def compare_jobs(
    sources: str = Form(...),
    title: str = Form(""),
    image_format: str = Form("png"),
    show_raw: str = Form("true"),
    show_irfree: str = Form("true"),
    grouping_mode: str = Form("plot_type"),
):
    """
    Run a comparison across selected PNGs from multiple jobs.

    sources: JSON string of [{"job_id", "label", "filename"}, ...]
    The filename refers to a specific PNG in the job's output directory.
    Auto-groups by sidecar plot_type and runs the matching generator(s).
    """
    import json as _json

    try:
        sources_list = _json.loads(sources)
    except _json.JSONDecodeError:
        raise HTTPException(400, "Invalid sources JSON")

    if not sources_list or len(sources_list) < 2:
        raise HTTPException(400, "Need at least 2 plots to compare")

    script = "Plot Comparison"

    # Validate sources and resolve their output directories + sidecars
    with jobs_lock:
        validated_sources = []
        for src in sources_list:
            jid = src.get('job_id')
            # Preserve empty string vs missing key — empty means "use script's
            # auto-generated clean default" while a non-empty value is the
            # user's explicit override.
            label = src.get('label', '')
            if label is None:
                label = ''
            label = str(label).strip()
            filename = src.get('filename', '')
            if not filename:
                raise HTTPException(400, f"Source missing filename: {src}")
            if jid not in jobs:
                raise HTTPException(404, f"Job not found: {jid}")
            job = jobs[jid]
            if job.get('status') != 'complete':
                raise HTTPException(400,
                    f"Job {jid} not completed (status: {job.get('status')})")
            output_dir = JOBS_DIR / jid / "output"
            if not output_dir.exists():
                raise HTTPException(404, f"Output directory not found for job {jid}")
            # Sanity check: sidecar exists for this filename
            fn_path = Path(filename)
            base = fn_path.stem
            parent = fn_path.parent
            sidecar = None
            if str(parent) != '.':
                candidate = output_dir / parent / '_plot_data' / f'{base}.json'
                if candidate.exists():
                    sidecar = candidate
            if sidecar is None:
                candidate = output_dir / '_plot_data' / f'{base}.json'
                if candidate.exists():
                    sidecar = candidate
            if sidecar is None:
                # Last resort: recursive search
                for cand in output_dir.rglob(f'{base}.json'):
                    if '_plot_data' in cand.parts:
                        sidecar = cand
                        break
            if sidecar is None:
                raise HTTPException(400,
                    f"No sidecar JSON for {filename} in job {jid}. "
                    f"This plot does not yet support comparison or the analysis "
                    f"was run before sidecar support was added.")
            validated_sources.append({
                'job_id': jid,
                'label': label,  # may be '' — script will then auto-generate
                'filename': filename,
                'output_dir': str(output_dir),
                'sample_name': src.get('sample_name', '') or jid,
            })

    # Create new job for the comparison
    job_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-cmp-" + uuid.uuid4().hex[:6]
    input_dir = JOBS_DIR / job_id / "input"
    output_dir = JOBS_DIR / job_id / "output"
    input_dir.mkdir(parents=True)
    output_dir.mkdir(parents=True)

    # Build sample_name for filename prefixing:
    #   - If user provided a title, use that (sanitized)
    #   - Otherwise, join the distinct source sample names with '_'
    title_clean = title.strip()
    if title_clean:
        # Sanitize for filename: keep alphanumerics, dashes, underscores, spaces
        safe_chars = []
        for ch in title_clean:
            if ch.isalnum() or ch in '-_ ':
                safe_chars.append(ch)
        comparison_sample_name = ''.join(safe_chars).strip()[:80]
        if not comparison_sample_name:
            comparison_sample_name = 'Comparison'
    else:
        # Join distinct source sample names. Look up each source job's
        # sample_name from the jobs registry so we get the original
        # sample identifier rather than the per-PNG label.
        with jobs_lock:
            seen = []
            for src in validated_sources:
                jid = src['job_id']
                src_job = jobs.get(jid, {})
                src_sample = src_job.get('sample_name') or jid
                if src_sample not in seen:
                    seen.append(src_sample)
        # Sanitize each, then join with underscore
        sanitized = []
        for s in seen:
            safe = ''.join(c for c in s if c.isalnum() or c in '-_')
            if safe:
                sanitized.append(safe)
        comparison_sample_name = '_'.join(sanitized) if sanitized else 'Comparison'
        if len(comparison_sample_name) > 80:
            comparison_sample_name = comparison_sample_name[:77] + '...'

    user_params = {
        'sources': _json.dumps(validated_sources),
        'show_raw': show_raw,
        'show_irfree': show_irfree,
        'image_format': image_format,
        'title': title or f"Comparison ({len(validated_sources)} plots)",
        'sample_name': comparison_sample_name,
        'grouping_mode': grouping_mode,
    }

    with jobs_lock:
        jobs[job_id] = {
            "job_id": job_id,
            "status": "running",
            "message": f"Running {script}...",
            "script": script,
            "input_files": [f"{s['label']} / {s['filename']}" for s in validated_sources],
            "submitted_at": datetime.now().isoformat(),
            "is_comparison": True,
            "source_jobs": [s['job_id'] for s in validated_sources],
        }

    future = executor.submit(
        _run_job, job_id, script, str(input_dir), str(output_dir), user_params
    )
    future.add_done_callback(lambda f: _on_job_done(job_id, f))

    return {"job_id": job_id, "status": "running",
            "n_sources": len(validated_sources)}


def _json_safe(value):
    """Coerce a value into something FastAPI can actually serialise.

    Starlette renders responses with json.dumps(allow_nan=False), so a single
    NaN or infinity anywhere in a job record raises and the whole request comes
    back as a 500 — even though the endpoint itself did nothing wrong. Analyses
    legitimately produce non-finite numbers (an empty mean, a Tafel fit that
    did not converge, a division by zero), and numpy scalars other than float64
    are not serialisable either.

    Non-finite numbers become null rather than being dropped: the key stays
    visible so a consumer can tell the difference between "not computed" and
    "not applicable".
    """
    import math as _math
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return value if _math.isfinite(value) else None
    if isinstance(value, int):
        return value
    if value is None or isinstance(value, str):
        return value
    # numpy scalars and anything else exotic: take the plain Python value if
    # one is offered, else fall back to a string so the response still renders.
    item = getattr(value, 'item', None)
    if callable(item):
        try:
            return _json_safe(item())
        except Exception:
            pass
    tolist = getattr(value, 'tolist', None)
    if callable(tolist):
        try:
            return _json_safe(tolist())
        except Exception:
            pass
    return str(value)


@app.get("/api/jobs")
async def all_jobs():
    with jobs_lock:
        return _json_safe({"jobs": list(jobs.values())})


@app.get("/api/jobs/{job_id}")
async def job_status(job_id: str):
    with jobs_lock:
        if job_id not in jobs:
            raise HTTPException(404, "Job not found")
        return _json_safe(jobs[job_id])


@app.get("/api/download/{job_id}/{filepath:path}")
async def download_result(job_id: str, filepath: str):
    # Resolve and validate path to prevent traversal
    base = JOBS_DIR / job_id / "output"
    file_path = (base / filepath).resolve()

    # Ensure the resolved path is still inside the output directory
    if not str(file_path).startswith(str(base.resolve())):
        raise HTTPException(400, "Invalid path")

    if not file_path.exists():
        raise HTTPException(404, "File not found")

    media_types = {
        "png": "image/png",
        "jpg": "image/jpeg",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "csv": "text/csv",
        "pdf": "application/pdf",
    }
    ext = file_path.suffix.lstrip(".").lower()
    media_type = media_types.get(ext, "application/octet-stream")

    return FileResponse(
        file_path,
        media_type=media_type,
        filename=file_path.name,
    )


@app.get("/api/download-zip/{job_id}")
async def download_zip(job_id: str, group: str = Query(None)):
    """Download all results (or a group) as a ZIP file."""
    import zipfile
    import io

    with jobs_lock:
        if job_id not in jobs:
            raise HTTPException(404, "Job not found")
        job = jobs[job_id]

    base = JOBS_DIR / job_id / "output"
    if not base.exists():
        raise HTTPException(404, "Output directory not found")

    # Get the file list for the requested group
    groups = job.get("output_groups", {})
    sample = job.get("sample_name", "")
    if group and group in groups:
        file_list = groups[group]
        prefix = f"{sample}-" if sample else ""
        zip_name = f"{prefix}{group.lower().replace(' ', '_').replace('₂', '2')}_results.zip"
    else:
        file_list = job.get("output_files", [])
        zip_name = f"{sample}_results.zip" if sample else f"results_{job_id}.zip"

    if not file_list:
        raise HTTPException(404, "No files to download")

    # Build ZIP in memory
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for rel_path in file_list:
            file_path = (base / rel_path).resolve()
            if not str(file_path).startswith(str(base.resolve())):
                continue
            if file_path.exists():
                zf.write(file_path, arcname=rel_path)

    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_name}"'},
    )


# ═══════════════════════════════════════════════════════════════════
# Multi-sample upload
# ═══════════════════════════════════════════════════════════════════

@app.post("/api/upload-multi")
async def upload_multi(
    request: Request,
    script: str = Form(...),
    manifest: str = Form(...),
    files: list[UploadFile] = File(None),
    zipfile: UploadFile = File(None),
):
    """
    Upload all files from a parent folder and split into per-sample jobs.

    manifest is a JSON array:
    [{"folder": "Parent/BOL", "sample_name": "BOL", "params": {...}}, ...]
    """
    import json
    import zipfile as zipmod
    from scripts import SCRIPT_REGISTRY, SCRIPT_LABELS

    if script not in SCRIPT_REGISTRY:
        raise HTTPException(400, f"Unknown script: {script}")

    try:
        samples = json.loads(manifest)
    except json.JSONDecodeError:
        raise HTTPException(400, "Invalid manifest JSON")

    if not samples:
        raise HTTPException(400, "No samples defined")

    # Read all file contents into memory, grouped by sample folder
    file_data = {}  # folder_prefix → [(relative_path, bytes)]

    if zipfile and zipfile.filename:
        # ── Zip upload: extract and group ──
        import io
        zip_bytes = await zipfile.read()
        with zipmod.ZipFile(io.BytesIO(zip_bytes), 'r') as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                fname = info.filename
                content = zf.read(info)
                for sample in samples:
                    folder = sample["folder"]
                    if fname == folder or fname.startswith(folder + "/"):
                        file_data.setdefault(folder, []).append((fname, content))
                        break
    elif files:
        # ── Individual file upload ──
        for f in files:
            content = await f.read()
            if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
                raise HTTPException(413, f"{f.filename} exceeds {MAX_UPLOAD_MB}MB limit")
            for sample in samples:
                folder = sample["folder"]
                if f.filename == folder or f.filename.startswith(folder + "/"):
                    file_data.setdefault(folder, []).append((f.filename, content))
                    break
    else:
        raise HTTPException(400, "No files uploaded")

    # Validate every name before creating any job, so a bad name in the tenth
    # sample does not leave nine jobs already running.
    for _s in samples:
        _err = validate_sample_name(_s.get('sample_name'))
        if _err:
            raise HTTPException(
                400, f"{_err} (sample folder: {_s.get('folder', '?')})")

    # Create one job per sample
    job_results = []
    for sample in samples:
        folder = sample["folder"]
        sample_name = sample.get("sample_name", folder.split("/")[-1][:18])
        params = sample.get("params", {})
        params["sample_name"] = sample_name

        job_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        input_dir = JOBS_DIR / job_id / "input"
        output_dir = JOBS_DIR / job_id / "output"
        input_dir.mkdir(parents=True)
        output_dir.mkdir(parents=True)

        # Write files for this sample
        sample_files = file_data.get(folder, [])
        filenames = []
        digests = {}
        for filepath, content in sample_files:
            safe_path = Path(filepath)
            if '..' in safe_path.parts:
                continue
            dest = input_dir / safe_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
            filenames.append(filepath)
            digests[filepath] = file_digest(content)

        if not filenames:
            continue  # skip empty samples

        # Register job
        with jobs_lock:
            jobs[job_id] = {
                "job_id": job_id,
                "status": "running",
                "message": f"Running {SCRIPT_LABELS.get(script, script)} on {sample_name}...",
                "script": script,
                "input_files": filenames,
                # Same reason as the single-sample path: the push reads the
                # declared stand back out of here.
                "params": dict(params or {}),
                "submitted_at": datetime.now().isoformat(),
            }
            job_digests[job_id] = digests
            who = _signed_in(request)
            if who:
                job_by[job_id] = who

        # Submit to process pool
        future = executor.submit(
            _run_job, job_id, script, str(input_dir), str(output_dir), params
        )
        future.add_done_callback(lambda f, jid=job_id: _on_job_done(jid, f))

        job_results.append({"job_id": job_id, "sample_name": sample_name,
                            "files": len(filenames)})

    if not job_results:
        raise HTTPException(400, "No files matched any sample folders")

    return {"jobs": job_results}


# ═══════════════════════════════════════════════════════════════════
# Usage counts — passed on to the R&D broker (December 1, 2026)
# ═══════════════════════════════════════════════════════════════════
# The page counts its own use for the CTO's Usage page (PortalUsage in index.html) and posts the counts here, a
# minute's worth at a time. They go on to the R&D broker's usage store, which keeps them; nothing is kept here.
# USAGE_URL is the broker (https://web-production-b17a2.up.railway.app) and USAGE_TOKEN the broker's
# USAGE_POST_TOKEN, which adds the portal's counts and can do nothing else. Either unset (the test portal): the
# counts are dropped. The page gets 204 at once; the batch goes on afterwards, one at a time, and one that fails
# is dropped. Nothing on the page waits on it.

USAGE_URL = os.getenv("USAGE_URL", "").strip().rstrip("/")
USAGE_TOKEN = os.getenv("USAGE_TOKEN", "").strip()
USAGE_MAX_BYTES = 64 * 1024          # 200 counts and their quarter hours are about 40 KB
usage_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="usage")


def _usage_batch(raw: bytes, email: str):
    """The page's batch as the broker takes it, or None. Always as the portal's own counts, and in the name of who
    is signed in (December 3), whatever the page says: the broker checks the rest (the days, the names, how
    many)."""
    try:
        body = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(body, dict) or not isinstance(body.get("counts"), list):
        return None
    batch = {"client": "portal-1", "email": email, "app": "portal",
             "src": body.get("src"), "dev": body.get("dev"), "counts": body["counts"]}
    # the same counts by the quarter hour (December 1), when they're a list; the day counts go either way
    if isinstance(body.get("slots"), list):
        batch["slots"] = body["slots"]
    return batch


def _pass_on_usage(batch: dict) -> None:
    try:
        req = urllib.request.Request(
            USAGE_URL + "/usage", data=json.dumps(batch).encode("utf-8"), method="POST",
            headers={"Authorization": "Bearer " + USAGE_TOKEN, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            r.read()
    except Exception as e:  # the broker away or refusing: the counts are dropped, as the page would drop them
        print(f"[usage] counts not passed on: {type(e).__name__} {getattr(e, 'code', '')}".rstrip(), flush=True)


@app.post("/api/usage", status_code=204)
async def usage(request: Request):
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > USAGE_MAX_BYTES:
            return Response(status_code=204)
    batch = _usage_batch(raw, (request.scope.get("portal_session") or {}).get("e", ""))
    if batch and USAGE_URL and USAGE_TOKEN:
        usage_executor.submit(_pass_on_usage, batch)
    return Response(status_code=204)
