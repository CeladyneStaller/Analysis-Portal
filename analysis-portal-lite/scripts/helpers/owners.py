"""
Whose samples they are, and the settings a new analysis of one starts from (December 2026).

Since the sign-in, every run pushed keeps who analysed it (record.py, "Who analysed a sample"). A sample stored
before that names no one; whoever analysed it can claim it ("This was mine"), and only the admin takes a claim
back (admin.remove_claims). Both make the sample theirs: under "Yours" in the Sample Name search and in Analysed
by, which filters and sorts Recall, Comparisons and Trends by who analysed or claimed each sample.

The Analysis form can be filled from a stored sample: its name, and the settings of its runs (`settings_for`).
Area, Pt loading and membrane thickness are properties of the sample and come from the latest run that kept them,
whatever its script; so is the cell build, from its runs and Admin's edits (record.sample_build); every other setting is
a choice of the analysis and comes only from the latest run of the same script. Runs stored before each run kept its
settings (the duplicates update, December 8) are read from what their results carry: the summary rows' area and loading,
an electrolyzer cell's conditions and its step.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from scripts.helpers import jsonbin, registry
from scripts.helpers.record import (
    BUILD_KEYS, NOT_SETTINGS, clean_claims, is_claimable, person_email, person_name, record_analysts, record_jobs,
    sample_build, union_claims,
)

# Properties of the sample rather than choices of an analysis: filled from any script's run. Its cell build too
# (record.BUILD_KEYS), which the page keeps from the sample's index entry (record.sample_build).
SAMPLE_PROPERTIES = ('geo_area', 'loading', 'membrane_thickness') + tuple(k for k in BUILD_KEYS if k != 'loading')

# What a stored result row repeats of the settings it was analysed with: {row field: setting}. FC Durability's
# summary row keeps the loading as `loading`; the other rows as `loading_mg_cm2`.
ROW_ECHOES = {
    'geo_area': 'geo_area',
    'loading_mg_cm2': 'loading',
    'membrane_thickness_um': 'membrane_thickness',
}
FCDUR_ROW = 'fc_durability'

# An electrolyzer polarization run's cell conditions, as the form names them (the cathode pressure is kept as
# P_value in barg, the anode beside it).
ELX_CONDITIONS = {'T_C': 'T_C', 'P_anode_barg': 'p_anode_barg'}

# The most samples one claim takes.
MAX_CLAIM = 500


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _key(entry: Dict[str, Any]) -> str:
    return str(entry.get('bin_id') or entry.get('job_id') or '')


def _number(value: Any) -> Optional[float]:
    """A finite number, rounded to 6 significant digits; None otherwise."""
    if isinstance(value, bool):
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return float(f'{x:.6g}')


# ─────────────────────────────────────────────────────────────────────
#  The settings of a stored sample
# ─────────────────────────────────────────────────────────────────────

def form_settings(forms: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Set[str]]:
    """{script: the setting keys its form declares}: every field but the sample name, image format and stand."""
    out: Dict[str, Set[str]] = {}
    for script, fields in (forms or {}).items():
        out[script] = {str(f.get('key')) for f in fields or []
                       if isinstance(f, dict) and f.get('key') and f.get('key') not in NOT_SETTINGS}
    return out


def run_script(job: Dict[str, Any], record_script: str, settings: Dict[str, Set[str]],
               menu: Iterable[str] = ()) -> str:
    """The script a run was analysed with.

    Kept with each run from December 2026. A run stored between the duplicates update and then kept its settings
    but not its script: it is the script whose form declares all of them, the smallest such form first, then the
    record's own script, then the menu's order. '' when neither tells.
    """
    if job.get('script'):
        return str(job['script'])
    keys = set((job.get('params') or {}).keys())
    if not keys:
        return ''
    fits = [s for s, declared in settings.items() if keys <= declared]
    if not fits:
        return ''
    smallest = min(len(settings[s]) for s in fits)
    fits = [s for s in fits if len(settings[s]) == smallest]
    if len(fits) == 1:
        return fits[0]
    if record_script in fits:
        return record_script
    order = list(menu)
    fits.sort(key=lambda s: (order.index(s) if s in order else len(order), s))
    return fits[0]


def _rows(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    summary = record.get('summary')
    rows = summary if isinstance(summary, list) else ([summary] if summary else [])
    return [r for r in rows if isinstance(r, dict)]


def result_readings(record: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """What a sample's stored results carry of the settings they were analysed with.

    {setting: {values: [distinct values, in order seen], analyses: [analyses they came from]}}. Every summary
    row's area, loading and membrane thickness; an electrolyzer polarization cell's temperature and pressures
    from its plots' conditions, and its cell ID from its step.
    """
    out: Dict[str, Dict[str, Any]] = {}

    def add(setting: str, value: Any, analysis: str) -> None:
        x = _number(value)
        if x is None:
            return
        got = out.setdefault(setting, {'values': [], 'analyses': []})
        if x not in got['values']:
            got['values'].append(x)
        if analysis and analysis not in got['analyses']:
            got['analyses'].append(analysis)

    for row in _rows(record):
        analysis = str(row.get('Analysis') or '')
        for field, setting in ROW_ECHOES.items():
            if field in row:
                add(setting, row[field], analysis)
        if analysis == FCDUR_ROW and 'loading' in row:
            add('loading', row['loading'], analysis)

    cells: List[str] = []
    cell_from: List[str] = []
    for bucket, plots in (record.get('metrics') or {}).items():
        if registry.family(bucket) != 'elx' or not isinstance(plots, dict):
            continue
        for entry in plots.values():
            cond = (entry or {}).get('conditions') or {}
            if not isinstance(cond, dict):
                continue
            for field, setting in ELX_CONDITIONS.items():
                if field in cond:
                    add(setting, cond[field], bucket)
            if 'P_value' in cond and str(cond.get('P_unit') or 'barg') == 'barg':
                add('p_cathode_barg', cond['P_value'], bucket)
            step = str(cond.get('step') or '').strip()
            if step:
                if step not in cells:
                    cells.append(step)
                if bucket not in cell_from:
                    cell_from.append(bucket)
    if cells:
        out['cell_id'] = {'values': cells, 'analyses': cell_from, 'text': True}
    return out


def settings_for(record: Dict[str, Any], script: str, forms: Dict[str, List[Dict[str, Any]]], *,
                 entry: Optional[Dict[str, Any]] = None, people: Optional[Dict[str, str]] = None,
                 menu: Iterable[str] = ()) -> Dict[str, Any]:
    """What the `script` form gets from a stored sample.

    fields  {key: {status, ...}} for each of the form's settings:
              run           value, at (the run's time), script (the run's); a cell-build field Admin set has
                            `admin` in place of the script, and the edit's time
              results       value, analyses (the stored results it was read from)
              disagree      values (the results hold several)
              not_recorded
    name, stand, last (the latest run: at, script, by, by_name), runs (each: at, script, by), by (who analysed
    it, by their latest run), claims ([{e, at}]), and the names of everyone named (`people`).
    """
    settings = form_settings(forms)
    record_script = str(record.get('script') or '')
    jobs = sorted(record_jobs(record), key=lambda j: str(j.get('timestamp') or ''))
    scripts = [run_script(j, record_script, settings, menu) for j in jobs]
    readings = result_readings(record)
    people = dict(people or {})
    build, came = sample_build(record)

    fields: Dict[str, Any] = {}
    for f in forms.get(script) or []:
        key = str((f or {}).get('key') or '')
        if not key or key in NOT_SETTINGS:
            continue
        # The build as its index entry has it; a fuel-cell form's cathode loading, which has a default, is an
        # analysis setting and comes as the others do.
        if f.get('group') == 'build' and (key != 'loading' or f.get('default') in ('', None)):
            fields[key] = dict(came, status='run', value=build[key]) if key in build else {'status': 'not_recorded'}
            continue
        got: Optional[Dict[str, Any]] = None
        for job, run in zip(reversed(jobs), reversed(scripts)):
            params = job.get('params') or {}
            if key not in params:
                continue
            if key not in SAMPLE_PROPERTIES and run != script:
                continue
            got = {'status': 'run', 'value': params[key], 'at': str(job.get('timestamp') or ''),
                   'script': run}
            break
        if got is None and key in readings:
            r = readings[key]
            if key not in SAMPLE_PROPERTIES and not _reading_fits(key, script):
                r = None
            if r and len(r['values']) == 1:
                got = {'status': 'results', 'value': r['values'][0], 'analyses': list(r['analyses'])}
            elif r:
                got = {'status': 'disagree', 'values': list(r['values']), 'analyses': list(r['analyses'])}
        fields[key] = got or {'status': 'not_recorded'}

    last = jobs[-1] if jobs else {}
    last_run = {'at': str(last.get('timestamp') or record.get('timestamp') or ''),
                'script': scripts[-1] if scripts else record_script}
    who = person_email(last.get('by'))
    if who:
        last_run['by'] = who
        last_run['by_name'] = person_name(last.get('by_name')) or people.get(who, '')
    for job in jobs:
        e = person_email(job.get('by'))
        if e and person_name(job.get('by_name')):
            people.setdefault(e, person_name(job.get('by_name')))
    claims = union_claims(record.get('claims'), (entry or {}).get('claims'))
    named = set(record_analysts(record)) | {c['e'] for c in claims}
    return {
        'key': _key(entry or {}) or str(record.get('job_id') or ''),
        'name': str((entry or {}).get('sample_name') or record.get('sample_name') or ''),
        'script': script,
        'stand': str((entry or {}).get('stand') or record.get('stand') or ''),
        'last': last_run,
        'runs': [{'at': str(j.get('timestamp') or ''), 'script': run, 'by': person_email(j.get('by'))}
                 for j, run in zip(jobs, scripts)],
        'by': record_analysts(record),
        'claims': claims,
        'people': {e: people.get(e, '') for e in sorted(named)},
        'fields': fields,
    }


# The scripts whose own runs a non-property reading comes from: an electrolyzer polarization run's cell
# conditions are its form's settings and no other's.
_READING_SCRIPTS = {
    'T_C': {'Electrolyzer Pol Curve'},
    'p_cathode_barg': {'Electrolyzer Pol Curve'},
    'p_anode_barg': {'Electrolyzer Pol Curve'},
    'cell_id': {'Electrolyzer Pol Curve'},
}


def _reading_fits(key: str, script: str) -> bool:
    return script in _READING_SCRIPTS.get(key, set())


# ─────────────────────────────────────────────────────────────────────
#  Claims
# ─────────────────────────────────────────────────────────────────────

def _why_not(entry: Dict[str, Any], people: Dict[str, str]) -> str:
    claims = clean_claims(entry.get('claims'))
    if claims:
        c = claims[0]
        return f"claimed by {people.get(c['e']) or c['e']}"
    return 'the person who analysed it is recorded'


def _index_takes(key: str, claims: List[Dict[str, str]], who: str, name: str) -> bool:
    """The index entry of `key` takes the claims its record holds, and `who` (when given) a name in `people`:
    written only when something changes. False when no entry lists the sample now (deleted or merged away)."""
    with jsonbin._index_lock:
        index = jsonbin.fetch_index()
        present, changed, runs = False, False, []
        for r in index.get('runs') or []:
            if _key(r) == key:
                present = True
                merged = union_claims(r.get('claims'), claims)
                if merged != clean_claims(r.get('claims')):
                    r = dict(r, claims=merged)
                    changed = True
            runs.append(r)
        if not present:
            return False
        index['runs'] = runs
        if who:
            before = dict(index['people']) if isinstance(index.get('people'), dict) else None
            jsonbin.note_person(index, who, name)
            changed = changed or index.get('people') != before
        if changed:
            jsonbin._write_index(index)
        return True


def claim_samples(keys: List[str], email: str, name: str = '') -> Dict[str, Any]:
    """Claim stored samples for the signed-in person ("This was mine").

    Only a sample nobody is recorded on and nobody has claimed can be claimed. Each sample is claimed under its own
    lock, one after another, so a push to another sample never waits for the batch: its record is read, decided on
    and written, and then its index entry takes the claim, the person's name going into the index's `people`. The
    lock is held throughout, so nothing (a push, an admin taking the claim back) comes between the two writes.

    The record decides: a sample whose record already holds this person's claim (an earlier claim whose index write
    failed) counts as claimed, and one whose record holds someone else's is refused; either way the index catches up
    with the record. Returns {claimed: [{key, sample_name}], refused: [{key, sample_name, reason}]}, and
    `index_error` when a record was claimed but the index couldn't be written: claiming it again finishes it.
    """
    from scripts.helpers import admin
    who = person_email(email)
    if not who:
        raise ValueError('Sign in to claim samples.')
    wanted: List[str] = []
    for k in keys or []:
        k = str(k or '').strip()
        if k and k not in wanted:
            wanted.append(k)
    if not wanted:
        raise ValueError('No samples were chosen.')
    if len(wanted) > MAX_CLAIM:
        raise ValueError(f'At most {MAX_CLAIM} samples can be claimed at once.')

    index = jsonbin.fetch_index()
    people = {k: str(v or '') for k, v in (index.get('people') or {}).items()} \
        if isinstance(index.get('people'), dict) else {}
    by_key = {_key(e): e for e in index.get('runs') or []}
    out: Dict[str, Any] = {'claimed': [], 'refused': []}
    claimed, refused = out['claimed'], out['refused']
    today = _today()
    for k in wanted:
        e = by_key.get(k)
        sample = str((e or {}).get('sample_name') or '')
        if e is None or not e.get('bin_id'):
            refused.append({'key': k, 'sample_name': sample, 'reason': 'not stored'})
            continue
        if any(c['e'] == who for c in clean_claims(e.get('claims'))):
            claimed.append({'key': k, 'sample_name': sample})      # theirs already
            continue
        if not is_claimable(e):
            refused.append({'key': k, 'sample_name': sample, 'reason': _why_not(e, people)})
            continue
        with admin._samples_locked([sample]):
            # Decided on the record as it is under the lock: a push, a rename or another claim may have come first.
            try:
                rec = jsonbin.fetch_detail_bin(e['bin_id'], hydrate=False)
            except Exception as err:
                refused.append({'key': k, 'sample_name': sample,
                                'reason': f'could not be read ({type(err).__name__}: {err})'})
                continue
            if str(rec.get('sample_name') or '') != sample:
                refused.append({'key': k, 'sample_name': sample, 'reason': 'renamed meanwhile: try again'})
                continue
            if record_analysts(rec):
                refused.append({'key': k, 'sample_name': sample, 'reason': 'the person who analysed it is recorded'})
                continue
            held = clean_claims(rec.get('claims'))
            mine = not held or any(c['e'] == who for c in held)
            if not held:
                rec['claims'] = held = [{'e': who, 'at': today}]
                try:
                    jsonbin.update_detail_bin(e['bin_id'], rec, current_blocks=admin._blocks_of(rec))
                except Exception as err:
                    refused.append({'key': k, 'sample_name': sample,
                                    'reason': f'could not be written ({type(err).__name__}: {err})'})
                    continue
            try:
                listed = _index_takes(k, held, who if mine else '', name)
            except Exception as err:
                out['index_error'] = f'{type(err).__name__}: {err}'
                listed = True
            if not mine:
                refused.append({'key': k, 'sample_name': sample, 'reason': _why_not({'claims': held}, people)})
            elif listed:
                claimed.append({'key': k, 'sample_name': sample})
            else:
                # Deleted or merged away while it waited: its bin holds the claim, but no entry lists it.
                refused.append({'key': k, 'sample_name': sample, 'reason': 'deleted or merged meanwhile'})
    return out
