"""
Tests for Admin › Cell build on the server (December 2026): what an Admin edit of a stored sample's build is and how it
counts beside the sample's runs (record.build_edits, sample_build), what keeps it (a push, one that began first, a merge
of duplicates, a rename, the rebuilds, a backup's restore), the edit itself (admin.set_build: its preview, its refusals,
what it writes and in what order, what it does when a write fails or the store has moved), its route, and what the page
then reads of it (the run list, the settings a new analysis is filled from). JSONBin is mocked; every name and number is
invented.

Run:  PYTHONPATH=. python3 scripts/helpers/test_admin_build.py
"""

import copy
import json
import os
import random
import re
import sys
import tempfile
import threading
import time
from concurrent.futures import Future
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
TMP = Path(tempfile.mkdtemp(prefix='admbuild-'))
os.environ.update(JSONBIN_API_KEY='k', JSONBIN_COLLECTION_ID='c',
                  JSONBIN_INDEX_BIN_ID='IDX', ADMIN_CODE='code',
                  JOBS_DIR=str(TMP / 'jobs'), MPLBACKEND='Agg')

from scripts import SCRIPT_MENU, SCRIPT_PARAMS                      # noqa: E402
from scripts.helpers import admin, deaths, jsonbin, owners, viewstore   # noqa: E402
from scripts.helpers.record import (                                 # noqa: E402
    BUILD_KEYS, build_detail_record, build_edits, build_index_entry, entry_build, merge_detail_record, sample_build, trim_build,
    union_build_edits,
)

_passed = 0
_failed = 0


def check(name, got, want):
    global _passed, _failed
    if got == want:
        _passed += 1
    else:
        _failed += 1
        print(f"  FAIL {name}\n       got:  {got!r}\n       want: {want!r}")


def refused(name, words, fn, *args, kind=ValueError, **kw):
    """fn refuses, saying every one of `words`."""
    try:
        got = fn(*args, **kw)
    except kind as e:
        check(name, [w for w in words if w not in str(e)], [])
        return str(e)
    except Exception as e:
        check(name, f'{type(e).__name__}: {e}', f'a {kind.__name__}')
        return ''
    check(name, f'answered {got!r}'[:200], 'refused')
    return ''


FCD, FULL, ELXP, ELXD = 'FC Durability', 'Fuel Cell Full Analysis', 'Electrolyzer Pol Curve', 'Electrolyzer Durability'
P1 = {'membrane': 'BM-15R', 'membrane_lot': 'ML-2611-04', 'anode_layer': 'GDL', 'anode_type': 'GDL-C230',
      'anode_lot': 'GL-2609-12', 'anode_tape': 'CT-Pt10-03', 'anode_tape_lot': 'CTL-2610-07', 'anode_loading': 0.1,
      'cathode_layer': 'GDE', 'cathode_type': 'GDE-P40', 'cathode_lot': 'GE-2610-03', 'loading': 0.4}
OWN = {k: v for k, v in P1.items() if k != 'loading'}           # what Admin edits of a fuel cell's


def job(ts, script, params):
    return {'job_id': 'j' + ts[8:10] + ts[11:13], 'timestamp': ts, 'script': script, 'params': dict(params)}


def rec(*jobs, edits=None):
    out = {'sample_name': '261221_BX7-S2', 'jobs': list(jobs)}
    if edits is not None:
        out['build_edits'] = edits
    return out


def edit(at, **given):
    return {'at': at, 'set': given}


# ═════════════════════════════════════════════════════════════════════
print("an edit beside the runs")
T1, T2, T3 = '2026-12-19T09:00:00Z', '2026-12-20T09:00:00Z', '2026-12-21T09:00:00Z'
R1 = job('2026-12-18T15:10:00Z', FCD, P1)
E1 = edit(T1, membrane_lot='ML-2611-05')
check('it changes the field it names and no other, and says it is Admin\'s', sample_build(rec(R1, edits=[E1])),
      (dict(P1, membrane_lot='ML-2611-05'), {'at': T1, 'admin': True}))
check('…as the index entry carries it', entry_build(rec(R1, edits=[E1])),
      {'at': T1, 'admin': True, 'values': dict(P1, membrane_lot='ML-2611-05')})
check('a field emptied is gone, whatever a run before recorded', sample_build(rec(R1, edits=[edit(T1, membrane_lot=None)]))[0],
      {k: v for k, v in P1.items() if k != 'membrane_lot'})
check('all of it emptied: no build; the loading makes none', sample_build(rec(R1, edits=[edit(T1, **{k: None for k in OWN})])), ({}, {}))
check('of two edits, each field from the later that named it, however listed',
      [sample_build(rec(R1, edits=[edit(T2, membrane='BM-3', anode_lot='GL-9'), edit(T1, membrane='BM-2', membrane_lot='ML-9')]))[0][k]
       for k in ('membrane', 'membrane_lot', 'anode_lot', 'cathode_type')], ['BM-3', 'ML-9', 'GL-9', 'GDE-P40'])
check('a layer that takes no tape, then back: the tape a run recorded doesn\'t return', [k for k in sample_build(rec(
    R1, edits=[edit(T1, anode_layer='GDE', anode_tape=None, anode_tape_lot=None), edit(T2, anode_layer='GDL')]))[0] if 'tape' in k], [])
v2, c2 = sample_build(rec(R1, job(T2, FULL, {'loading': 0.3, 'geo_area': 5.0}), edits=[E1]))
check('a later run that records no build keeps it, its loading too', (v2['membrane_lot'], v2['loading'], c2),
      ('ML-2611-05', 0.4, {'at': T1, 'admin': True}))
v3, c3 = sample_build(rec(R1, job(T2, FULL, {'cathode_layer': 'GDL', 'cathode_type': 'GDL-C230', 'loading': 0.4}), edits=[E1]))
check('a later run that records a part replaces that part, as a run after a run does',
      (v3['cathode_layer'], v3['cathode_type'], v3.get('cathode_lot'), v3['membrane_lot'], v3['anode_type'], c3),
      ('GDL', 'GDL-C230', None, 'ML-2611-05', 'GDL-C230', {'at': T2, 'script': FULL}))
v4, c4 = sample_build(rec(R1, job(T2, FCD, P1), edits=[E1]))
check('a later run with Change records the whole build: it stands', (v4, c4), (P1, {'at': T2, 'script': FCD}))
v5, c5 = sample_build(rec(R1, edits=[edit('2026-12-17T09:00:00Z', membrane='BM-OLD')]))
check('an edit from before the run that recorded the whole build no longer counts', (v5, c5), (P1, {'at': '2026-12-18T15:10:00Z', 'script': FCD}))
check('made in the second the run was stored: the edit is the newer',
      sample_build(rec(R1, edits=[edit('2026-12-18T15:10:00Z', membrane='BM-12')]))[0]['membrane'], 'BM-12')
check('a sample whose record is its one run', sample_build(dict(R1, sample_name='S', build_edits=[E1]))[0]['membrane_lot'], 'ML-2611-05')
check('no run recorded a thing: the edit alone', sample_build(rec({'timestamp': '2026-09-01T00:00:00Z'}, edits=[edit(T1, membrane='BM-12')])),
      ({'membrane': 'BM-12'}, {'at': T1, 'admin': True}))
check('edits that aren\'t any are passed over', [sample_build(rec(R1, edits=bad)) == sample_build(rec(R1)) for bad in
                                                  ('x', {}, [1, None], [{'at': T1}], [{'at': T1, 'set': 'x'}], [{'at': T1, 'set': {}}], [{'at': T1, 'set': {'geo_area': 25}}])], [True] * 7)

LATE = dict(job('2026-12-19T09:10:00Z', FULL, dict(P1, membrane_lot='ML-WRONG')), sent='2026-12-19T08:55:00Z')
check('a run sent before the edit and stored after it: the edit is the later word, on what it names', sample_build(rec(R1, LATE, edits=[E1])),
      (dict(P1, membrane_lot='ML-2611-05'), {'at': T1, 'admin': True}))
check('…with no edit, the run is dated as it was stored', sample_build(rec(R1, LATE)), (dict(P1, membrane_lot='ML-WRONG'), {'at': '2026-12-19T09:10:00Z', 'script': FULL}))
check('…sent after the edit, it replaces it', sample_build(rec(R1, dict(LATE, sent='2026-12-19T09:05:00Z'), edits=[E1]))[0]['membrane_lot'], 'ML-WRONG')
check('of two runs out at once, the one sent last', sample_build(rec(dict(LATE, sent='2026-12-19T08:58:00Z', timestamp='2026-12-19T09:00:00Z', params=dict(P1, membrane_lot='ML-SECOND')), LATE))[0]['membrane_lot'], 'ML-SECOND')

print("an electrolyzer's")
X1 = {'membrane': 'BM-50E', 'anode_layer': 'PTL', 'anode_type': 'PTL-T250', 'cathode_layer': 'GDE', 'cathode_type': 'GDE-P40',
      'loading': 0.4}
RX = job('2026-12-18T15:10:00Z', ELXP, X1)
check('its cathode loading is the build\'s, so an edit can set it', sample_build(rec(RX, edits=[edit(T1, loading=0.5)]))[0], dict(X1, loading=0.5))
noload = {k: v for k, v in X1.items() if k != 'loading'}
check('…and emptied there, an earlier run\'s doesn\'t come back', sample_build(rec(RX, edits=[edit(T1, loading=None)]))[0], noload)
check('an edit of that loading alone is a build, its layer with it',
      sample_build(rec(job('2026-12-01T10:00:00Z', ELXP, {'geo_area': 25.0}), edits=[edit(T1, cathode_layer='GDE', loading=0.4)])),
      ({'cathode_layer': 'GDE', 'loading': 0.4}, {'at': T1, 'admin': True}))
check('…the layer gone with the loading', sample_build(rec(edits=[edit(T1, cathode_layer='GDE', loading=0.4), edit(T2, loading=None)])), ({}, {}))

print("a fuel cell's cathode loading: what its analyses were run with")
check('from the latest of the runs before the edit made the build; one after it kept it as stored', [sample_build(rec(
    job('2026-12-16T09:00:00Z', FULL, {'loading': 0.2}), job(t, FULL, {'loading': 0.25}), edits=[edit(T1, membrane='BM-12')]))[0]
    for t in ('2026-12-17T09:00:00Z', T2)], [{'membrane': 'BM-12', 'loading': 0.25}, {'membrane': 'BM-12', 'loading': 0.2}])
check('…given by the first run after it that sends one, where none before did', [sample_build(rec(
    {'timestamp': '2026-09-01T00:00:00Z'}, *(job(f'2026-12-2{i}T09:00:00Z', FULL, {'loading': x}) for i, x in enumerate(xs)), edits=[edit(T1, membrane='BM-12')]))[0].get('loading')
    for xs in ([], [0.3], [0.3, 0.2])], [None, 0.3, 0.3])


def old(*rows, **more):
    """A sample stored before its runs kept their settings: what its results say is all there is."""
    return dict({'sample_name': '260901_BX1-S4', 'script': FULL, 'timestamp': '2026-09-01T10:00:00Z', 'summary': list(rows),
                 'build_edits': [edit(T1, membrane='BM-12')]}, **more)


ECSA = {'Analysis': 'ecsa', 'Label': 'b4', 'loading_mg_cm2': 0.3}
check('none of them kept it: what the results were worked out with', sample_build(old(ECSA, {'Analysis': 'polcurve', 'OCV': 0.95}))[0],
      {'membrane': 'BM-12', 'loading': 0.3})
check('…a durability test\'s own row too', sample_build(old({'Analysis': 'fc_durability', 'loading': 0.25}))[0]['loading'], 0.25)
check('…as the fill reads it (owners.settings_for)', [owners.settings_for(r, FULL, SCRIPT_PARAMS)['fields']['loading']['value'] == sample_build(r)[0]['loading']
                                                         for r in (old(ECSA), old({'Analysis': 'fc_durability', 'loading': 0.25}), old(ECSA, dict(ECSA, loading_mg_cm2='0.3'), dict(ECSA, loading_mg_cm2=0.1 + 0.2)))], [True] * 3)
check('results that differ, or say none: none, not a guess', ['loading' in sample_build(old(*r))[0] for r in
                                                                 ((ECSA, dict(ECSA, loading_mg_cm2=0.4)), (), ({'Analysis': 'ecsa', 'loading_mg_cm2': None},),
                                                                  ({'Analysis': 'ecsa', 'loading_mg_cm2': 'nan'},), ({'Analysis': 'other', 'loading': 0.3},))], [False] * 5)
check('…a run that kept one counts before them', sample_build(old(ECSA, params={'loading': 0.2}))[0]['loading'], 0.2)
check('it alone is still no build', sample_build(dict(old(ECSA), build_edits=[])), ({}, {}))
check('an electrolyzer\'s build has only its cathode\'s own', sample_build(old(ECSA, script=ELXP))[0], {'membrane': 'BM-12'})
STRAY = job(T2, FULL, {'loading': 0.2, 'geo_area': 25.0})
check('…also after a fuel-cell script was run on it by mistake', sample_build(rec(job('2026-12-18T15:10:00Z', ELXP, noload), STRAY))[0], noload)
MIXED = job('2026-12-18T15:10:00Z', ELXP, X1)
check('…a cathode a fuel-cell run then records has that run\'s loading or none, not the electrolyzer\'s', [sample_build(rec(MIXED, job(T2, FULL, dict({'cathode_layer': 'GDL', 'cathode_type': 'C'}, **more))))[0].get('loading')
                                                                                                         for more in ({'loading': 0.2}, {})], [0.2, None])
check('…and one that records the membrane alone leaves the cathode its own', sample_build(rec(MIXED, job(T2, FULL, {'membrane': 'BM-1', 'loading': 0.2})))[0]['loading'], 0.4)
check('…and a fuel cell\'s keeps its runs\' after an electrolyzer script was', sample_build(dict(rec(R1, job(T2, ELXP, {'T_C': 80.0})), script=ELXP))[0]['loading'], 0.4)

print("what doesn't belong in a build")
check('a bare side\'s tapes, a lone layer, empty values', trim_build(
    {'membrane': ' ', 'anode_layer': 'gde ', 'anode_type': 'GDE-1', 'anode_tape': 'CT', 'anode_tape_lot': 'CTL', 'cathode_layer': 'GDL'}),
      {'anode_layer': 'gde ', 'anode_type': 'GDE-1'})
check('a cathode with the loading it was given keeps its layer', trim_build({'cathode_layer': 'GDL', 'loading': 0.4}), {'cathode_layer': 'GDL', 'loading': 0.4})
check('…the anode\'s goes all the same', trim_build({'anode_layer': 'PTL', 'loading': 0.4}), {'loading': 0.4})

# ═════════════════════════════════════════════════════════════════════
print("two records' edits as one sample's")
A, B, C = edit(T1, membrane='A'), edit(T2, membrane='B'), edit('2026-12-18T09:00:00Z', membrane='C')
check('each once, oldest first', union_build_edits([A, B], [C, A]), [C, A, B])
many = [edit(f'2026-12-{d:02d}T{h:02d}:00:00Z', membrane=f'{d}-{h}') for d in (1, 2) for h in range(20)]
check('none dropped, however many: each may be the last word on a field', union_build_edits(many[20:], many[:20]), many)
check('none from none', (union_build_edits(None, 'x'), build_edits({})), ([], []))


def run(job_id, ts, script, params, name='S', step='b4', **more):
    return dict({'schema': 2, 'job_id': job_id, 'sample_name': name, 'script': script, 'timestamp': ts,
                 'input_files': [f'{job_id}.csv'], 'metrics': {'polcurve': {f'polcurve_{job_id}': {
                     'conditions': {'step': step}, 'values': {}}}},
                 'summary': [{'Analysis': 'polcurve', 'Label': step, 'step': step, 'OCV': 0.951}], 'params': dict(params)}, **more)


stored = merge_detail_record(None, run('j1', '2026-12-18T10:00:00Z', FULL, P1))
stored['build_edits'] = [E1]
pushed = merge_detail_record(stored, run('j2', '2026-12-20T10:00:00Z', FULL, {'loading': 0.4}, step='c5'))
check('a run stored after keeps the edit in the record', pushed['build_edits'], [E1])
check('…and a record with none gains no empty list', 'build_edits' in merge_detail_record(
    merge_detail_record(None, run('j1', '2026-12-18T10:00:00Z', FULL, P1)), run('j2', '2026-12-20T10:00:00Z', FULL, {})), False)
other = dict(run('j3', '2026-12-17T10:00:00Z', FULL, {}, step='d5'), build_edits=[B])
check('two stored records merged keep both\'s', merge_detail_record(stored, other)['build_edits'], [E1, B])
check('…also when the first has none', merge_detail_record(run('j1', '2026-12-18T10:00:00Z', FULL, P1), other)['build_edits'], [B])
check('…or is all there is', merge_detail_record(None, other)['build_edits'], [B])
bare = dict(run('j4', '2026-12-18T10:00:00Z', FULL, {'loading': 0.4}), build_edits=[E1])
full = run('j5', '2026-12-17T10:00:00Z', FULL, P1, step='c5')
check('an edit made on one says nothing of what the other recorded: that stays', sample_build(merge_detail_record(bare, full))[0], dict(P1, membrane_lot='ML-2611-05'))
check('each edited for a part of its own: both', sample_build(merge_detail_record(
    dict(run('j6', '2026-12-18T10:00:00Z', FULL, {'loading': 0.4}), build_edits=[edit(T2, cathode_layer='GDE', cathode_type='GDE-P40')]),
    dict(run('j7', '2026-12-17T10:00:00Z', FULL, {'loading': 0.4}, step='c5'), build_edits=[edit(T1, membrane='BM-12', membrane_lot='ML-1')])))[0],
      {'membrane': 'BM-12', 'membrane_lot': 'ML-1', 'cathode_layer': 'GDE', 'cathode_type': 'GDE-P40', 'loading': 0.4})

# ═════════════════════════════════════════════════════════════════════
#  A store in memory
# ═════════════════════════════════════════════════════════════════════
BINS, INDEX, CALLS, FAIL, MEANWHILE = {}, {}, [], set(), {}


def mock(url, method='GET', body=None, extra_headers=None):
    parts = url.rstrip('/').split('/')
    bid = parts[-2] if parts[-1] == 'latest' else parts[-1]
    CALLS.append((method, bid))
    if (method, bid) in MEANWHILE:
        MEANWHILE.pop((method, bid))()
    if (method, bid) in FAIL:
        raise RuntimeError(f'planted: {method} {bid}')
    if method == 'POST':
        bid = f'BNEW{len(BINS) + 1}'
        BINS[bid] = copy.deepcopy(body)
        return {'metadata': {'id': bid}}
    if method == 'PUT':
        body = json.loads(json.dumps(jsonbin.json_safe(body)))
        if bid == 'IDX':
            INDEX.clear()
            INDEX.update(body)
        else:
            BINS[bid] = body
        return {}
    if method == 'DELETE':
        BINS.pop(bid, None)
        return {}
    if bid != 'IDX' and bid not in BINS:
        raise RuntimeError('404 bin not found')
    return {'record': copy.deepcopy(INDEX if bid == 'IDX' else BINS[bid])}


jsonbin._request = mock


def store(*records):
    BINS.clear()
    INDEX.clear()
    INDEX.update({'schema': 2, 'runs': []})
    for i, r in enumerate(records, start=1):
        BINS[f'B{i}'] = copy.deepcopy(r)
        INDEX['runs'].append(build_index_entry(r, f'B{i}'))
    jsonbin._block_cache.clear()
    viewstore.clear_cache()
    FAIL.clear()
    CALLS.clear()


def ent(key):
    return next(e for e in INDEX['runs'] if e['bin_id'] == key)


def built(key):
    return (ent(key).get('build') or {}).get('values')


def go(keys, changes, **kw):
    out = admin.set_build(keys, changes, SCRIPT_PARAMS, **kw)
    if kw.get('apply'):
        viewstore.clear_cache()                                      # as the route does, but for a refusal (main._admin_call)
    return out


def rows(out):
    return {s['sample_name']: [(c['key'], c['from'], c['to']) for c in s['changes']] for s in out['samples']}


S1 = run('j1', '2026-12-18T10:00:00Z', FULL, dict(P1, geo_area=5.0), name='261221_BX7-S1')
S2 = run('j2', '2026-12-17T10:00:00Z', FULL, dict(P1, membrane_lot='ML-2611-02', cathode_layer='GDL', cathode_type='GDL-C230',
                                                  cathode_tape='CT-Pt40-01', loading=0.3), name='261221_BX7-S2')
S3 = run('j3', '2026-12-10T10:00:00Z', FULL, {'geo_area': 5.0, 'loading': 0.25}, name='261210_BX6-S3')
S4 = {k: v for k, v in run('j4', '2026-09-01T10:00:00Z', FULL, {}, name='260901_BX1-S4').items() if k != 'params'}
X5 = run('j5', '2026-12-16T10:00:00Z', ELXP, X1, name='261216_EL5-A1')
X6 = run('j6', '2026-12-01T10:00:00Z', ELXD, {'geo_area': 25.0}, name='261201_EL4-A2')
ALL = (S1, S2, S3, S4, X5, X6)

# ═════════════════════════════════════════════════════════════════════
print("the samples Admin lists")
store(*ALL)
listed = {r['key']: r for r in admin.list_samples()['samples']}
check('whose kind of cell each is', [listed[f'B{i}']['family'] for i in range(1, 7)], ['fc'] * 4 + ['elx'] * 2)
check('what each was built from, as its entry has it', [listed[f'B{i}']['build'] == ent(f'B{i}').get('build') for i in range(1, 7)], [True] * 6)
check('…none for one from before', (listed['B3']['build'], listed['B4']['build'], listed['B6']['build']), (None, None, None))
check('an entry that names no script: by its analyses', [admin._build_family({'Data': d}) for d in
                                                          ([{'Analysis': 'elx_polcurve'}], [{'Analysis': 'elx_model_fit'}], [{'Analysis': 'polcurve'}], [])],
      ['elx', 'elx', 'fc', 'fc'])

print("a preview")
CALLS.clear()
p = go(['B1'], {'membrane_lot': ' ML-2611-05 '})
check('says what would change, and writes nothing', (rows(p), p['total'], p['applied'], 'backup' in p),
      ({'261221_BX7-S1': [('membrane_lot', 'ML-2611-04', 'ML-2611-05')]}, 1, False, False))
check('…from the index alone, in one read', CALLS, [('GET', 'IDX')])
go(['B1'], {'membrane_lot': 'ML-2611-06'})
check('…the views\' copy: another change typed reads nothing', CALLS, [('GET', 'IDX')])
check('and gives the builds stored now, for the page\'s copy', p['builds'], {'B1': ent('B1')['build']})
check('nothing asked for: the builds, no change', (go(['B1', 'B3'], {})['total'], go(['B1', 'B3'], {})['builds']),
      (0, {'B1': ent('B1')['build'], 'B3': None}))
p = go(['B1', 'B2', 'B3'], {'membrane_lot': 'ML-2611-04'})
check('several: only those it changes, each from its own', (rows(p), p['total']),
      ({'261221_BX7-S2': [('membrane_lot', 'ML-2611-02', 'ML-2611-04')], '261210_BX6-S3': [('membrane_lot', None, 'ML-2611-04')]}, 2))
check('a key named twice is one sample', go(['B1', 'B1'], {'membrane': 'X'})['total'], 1)
check('a layer that takes no tape: the tape and its lot go with it, said', rows(go(['B1'], {'anode_layer': 'GDE'})),
      {'261221_BX7-S1': [('anode_layer', 'GDL', 'GDE'), ('anode_tape', 'CT-Pt10-03', None), ('anode_tape_lot', 'CTL-2610-07', None)]})
p = go(['B3'], {'anode_layer': 'GDL', 'cathode_layer': 'GDE'})
check('a layer alone, on a side with nothing stored, isn\'t kept, and which is said', (p['total'], p['same'], p['lone']),
      (0, 0, [{'side': 'anode', 'names': ['261210_BX6-S3'], 'n': 1}, {'side': 'cathode', 'names': ['261210_BX6-S3'], 'n': 1}]))
p = go(['B3'], {'anode_layer': 'GDL', 'membrane': 'BM-12'})
check('…also beside a change that is', (rows(p), p['lone']), ({'261210_BX6-S3': [('membrane', None, 'BM-12')]}, [{'side': 'anode', 'names': ['261210_BX6-S3'], 'n': 1}]))
p = go(['B1', 'B2', 'B3', 'B4'], {'cathode_layer': 'GDE'})
check('of several: those it changes, those that have it, those it isn\'t kept for', (p['total'], p['same'], p['lone']),
      (1, 1, [{'side': 'cathode', 'names': ['261210_BX6-S3', '260901_BX1-S4'], 'n': 2}]))
check('a layer with its type isn\'t alone', go(['B3'], {'anode_layer': 'GDL', 'anode_type': 'GDL-C230'})['lone'], [])
check('a side emptied loses its layer too', rows(go(['B1'], {'cathode_type': '', 'cathode_lot': None})),
      {'261221_BX7-S1': [('cathode_layer', 'GDE', None), ('cathode_type', 'GDE-P40', None), ('cathode_lot', 'GE-2610-03', None)]})
check('a loading as it would be stored: 0.10 is 0.1', (go(['B1'], {'anode_loading': '0.10'})['total'], rows(go(['B1'], {'anode_loading': '0.05'}))),
      (0, {'261221_BX7-S1': [('anode_loading', 0.1, 0.05)]}))
check('…0 is a loading', rows(go(['B1'], {'anode_loading': '0'})), {'261221_BX7-S1': [('anode_loading', 0.1, 0.0)]})
check('an electrolyzer\'s cathode loading is its build\'s', rows(go(['B5'], {'loading': '0.5'})), {'261216_EL5-A1': [('loading', 0.4, 0.5)]})
check('…alone on its cathode, with the layer it goes on', rows(go(['B6'], {'loading': '0.4', 'cathode_layer': 'GDE'})),
      {'261201_EL4-A2': [('cathode_layer', None, 'GDE'), ('loading', None, 0.4)]})
check('the changes in the table\'s order', [k for k, _, _ in rows(go(['B3'], {'cathode_type': 'GDE-P40', 'cathode_layer': 'GDE', 'membrane': 'BM-15R', 'anode_type': 'GDL-C230', 'anode_layer': 'GDL'}))['261210_BX6-S3']],
      ['membrane', 'anode_layer', 'anode_type', 'cathode_layer', 'cathode_type'])
check('and nothing was written by any', [c for c in CALLS if c[0] != 'GET'], [])

print("what it refuses")
refused('nothing ticked', ['Tick the samples'], go, [], {'membrane': 'X'})
refused('a sample not stored', ['no stored sample', 'B9'], go, ['B1', 'B9'], {'membrane': 'X'})
refused('two kinds of cell at once', ['one kind at a time'], go, ['B1', 'B5'], {'membrane': 'X'})
refused('a fuel cell\'s cathode loading, saying what to do instead', ['cathode loading', 'run the sample again with Change'], go, ['B1'], {'loading': '0.2'})
refused('a field that isn\'t the build\'s', ["'geo_area'", 'not part of a cell build'], go, ['B1'], {'geo_area': '25'})
refused('changes that aren\'t a set of fields', ['a set of cell-build fields'], go, ['B1'], ['membrane'])
refused('a layer the form doesn\'t offer', ['Anode Layer', 'GDL or GDE'], go, ['B1'], {'anode_layer': 'PTL'})
refused('…or none', ['Cathode Layer', 'GDL or GDE'], go, ['B1'], {'cathode_layer': ''})
refused('an electrolyzer\'s anode is on a PTL or PTE', ['Anode Layer', 'PTL or PTE'], go, ['B5'], {'anode_layer': 'GDL'})
refused('a loading that isn\'t a number', ['Anode Catalyst Loading', "'about 0.1'", 'not a number'], go, ['B1'], {'anode_loading': 'about 0.1'})
refused('…nor a finite one', ['not a number'], go, ['B1'], {'anode_loading': 'inf'})
refused('a loading below zero', ['-0.1', 'below 0'], go, ['B1'], {'anode_loading': '-0.1'})
refused('a name past what a run stores', ['Base Membrane', '80 characters'], go, ['B1'], {'membrane': 'M' * 81})
check('…80 is taken', go(['B1'], {'membrane': 'M' * 80})['total'], 1)
refused('a line break', ['Base Membrane Lot', 'line breaks'], go, ['B1'], {'membrane_lot': 'ML-1\nML-2'})
refused('a type for a side with no layer stored, naming the sample', ["cathode's layer", 'GDL or GDE', '261210_BX6-S3'], go, ['B1', 'B3'], {'cathode_type': 'GDE-P50'})
check('…with the layer chosen, taken', go(['B1', 'B3'], {'cathode_type': 'GDE-P50', 'cathode_layer': 'GDE'})['total'], 2)
check('…an empty one asks for none', go(['B3'], {'cathode_type': ''})['total'], 0)
refused('a tape on a side whose layer takes none, naming the sample', ['No catalyst tape goes with a GDE', 'cathode of 261221_BX7-S1'], go, ['B1', 'B2'], {'cathode_tape': 'CT-9'})
refused('…or on the one chosen', ['No catalyst tape goes with a GDE', '261221_BX7-S2'], go, ['B2'], {'cathode_tape': 'CT-9', 'cathode_layer': 'GDE'})
refused('…a PTE too', ['No catalyst tape goes with a PTE'], go, ['B5'], {'anode_tape_lot': 'CTL-9', 'anode_layer': 'PTE'})
check('…emptying it is no matter', go(['B1'], {'cathode_tape': ''})['total'], 0)
store(*[run(f'k{i}', '2026-12-10T10:00:00Z', FULL, {'loading': 0.2}, name=f'261210_N{i}') for i in range(1, 6)])
refused('five without a layer: three named, the rest counted', ['261210_N1, 261210_N2, 261210_N3 and 2 more'], go, [f'B{i}' for i in range(1, 6)], {'anode_type': 'GDL-C230'})
store(*ALL)
before = copy.deepcopy((BINS, INDEX))
refused('applied with nothing changed', ['Nothing was changed'], go, ['B1'], {}, apply=True)
refused('applied, a refusal writes nothing', ["cathode's layer"], go, ['B1', 'B3'], {'cathode_type': 'GDE-P50'}, apply=True)
check('…and nothing was', (BINS, INDEX) == before, True)

print("an edit saved")
store(*ALL)
was = copy.deepcopy(BINS)
t0 = deaths.now()
r = go(['B1', 'B3'], {'membrane_lot': 'ML-2612-01', 'cathode_layer': 'GDE', 'cathode_type': 'GDE-P50'}, apply=True)
check('saved, on both', (r['applied'], r['saved'], r['total'], r['failed'], 'index_error' in r), (True, 2, 2, [], False))
check('only what changed: each keeps the rest of its own',
      (built('B1'), built('B3')),
      (dict(P1, membrane_lot='ML-2612-01', cathode_type='GDE-P50'),
       {'membrane_lot': 'ML-2612-01', 'cathode_layer': 'GDE', 'cathode_type': 'GDE-P50', 'loading': 0.25}))
check('the entry says an Admin edit, and when', (ent('B1')['build'].get('admin'), 'script' in ent('B1')['build'], t0 <= ent('B1')['build']['at'] <= deaths.now()),
      (True, False, True))
check('kept in the record beside the run, whose own settings stay as it recorded them',
      ([e['set'] for e in BINS['B1']['build_edits']], BINS['B1']['params'] == was['B1']['params']),
      ([{'membrane_lot': 'ML-2612-01', 'cathode_type': 'GDE-P50'}], True))
check('nothing else of either record changed', [{k: v for k, v in BINS[k_].items() if k != 'build_edits'} == was[k_] for k_ in ('B1', 'B3')], [True, True])
check('nor any other sample, its entry or its record', ([BINS[k_] == was[k_] for k_ in ('B2', 'B4', 'B5', 'B6')], [ent(f'B{i}').get('build') == build_index_entry(was[f'B{i}'], f'B{i}').get('build') for i in (2, 4, 5, 6)]),
      ([True] * 4, [True] * 4))
check('the backup holds both as they were, and the index', (sorted(b['bin_id'] for b in r['backup']['purged']), [b['record'] == was[b['bin_id']] for b in r['backup']['purged']],
                                                             [e.get('build') for e in r['backup']['index']['runs'] if e['bin_id'] == 'B3']), (['B1', 'B3'], [True, True], [None]))
writes = [i for i, c in enumerate(CALLS) if c[0] != 'GET']
check('read, backed up, then written: each record, then the index once', [CALLS[i] for i in writes], [('PUT', 'B1'), ('PUT', 'B3'), ('PUT', 'IDX')])
check('…the backup read before the first write', len([c for c in CALLS[:writes[0]] if c == ('GET', 'B1')]), 2)
check('what it reports is what the preview said', rows(r)['261210_BX6-S3'], [('membrane_lot', None, 'ML-2612-01'), ('cathode_layer', None, 'GDE'), ('cathode_type', None, 'GDE-P50')])
CALLS.clear()
again = go(['B1', 'B3'], {'membrane_lot': 'ML-2612-01'}, apply=True)
check('the same again: nothing to do, nothing written, no backup', (again['applied'], again['total'], [c for c in CALLS if c[0] != 'GET'], 'backup' in again), (False, 0, [], False))
go(['B1'], {'anode_layer': 'GDE'}, apply=True)
check('a second edit is on top of the first, with the tape that went with the layer; both are kept', (BINS['B1']['build_edits'][-1]['set'], len(BINS['B1']['build_edits']), built('B1')['membrane_lot']),
      ({'anode_layer': 'GDE', 'anode_tape': None, 'anode_tape_lot': None}, 2, 'ML-2612-01'))
go(['B3'], {'membrane_lot': '', 'cathode_type': ''}, apply=True)
check('everything emptied: no build in the entry', ('build' in ent('B3'), BINS['B3']['build_edits'][-1]['set']), (False, {'membrane_lot': None, 'cathode_layer': None, 'cathode_type': None}))
go(['B4'], {'membrane': 'BM-12'}, apply=True)
check('a sample whose runs kept no settings', (built('B4'), ent('B4')['build']['admin']), ({'membrane': 'BM-12'}, True))
go(['B5'], {'anode_layer': 'PTE', 'loading': '0.5'}, apply=True)
check('an electrolyzer\'s', built('B5'), dict(X1, anode_layer='PTE', loading=0.5))
go(['B5'], {'loading': ''}, apply=True)
check('…its cathode loading emptied stays so', 'loading' in built('B5'), False)

print("an edit comes after everything it was made on, whatever the clock says")
store(run('jf', '2999-01-01T00:00:00Z', FULL, P1, name='ahead'))
for i, m in enumerate(('BM-12', 'BM-13', 'BM-12'), start=1):
    go(['B1'], {'membrane': m}, apply=True)
    check(f'a record ahead of this clock: {m}, edit {i}', (built('B1')['membrane'], ent('B1')['build']['at']), (m, f'2999-01-01T00:00:0{i}Z'))
clock, deaths.now = deaths.now, lambda: T3
store(*ALL)
for m in ('BM-12', 'BM-13', 'BM-12'):
    go(['B1'], {'membrane': m}, apply=True)
check('several in one second: each counts, the last one last, back to the first\'s too', (built('B1')['membrane'], [e['at'][-3:] for e in BINS['B1']['build_edits']]), ('BM-12', ['00Z', '01Z', '02Z']))
deaths.now = clock
check('a time with a fraction, one with no zone, one that isn\'t a time', [admin._edit_time({'jobs': [{'timestamp': t}]}) for t in
                                                                                 ('2999-01-01T00:00:00.250000Z', '2999-01-01T00:00:00', 'zz')], ['2999-01-01T00:00:01Z', '2999-01-01T00:00:01Z', 'zz'])

print("plot data bins of a durability test")
DUR = run('jd', '2026-12-18T10:00:00Z', FCD, P1, name='261218_BX7-S9')
DUR['metrics'] = {'fc_durability': {'fcdur_ocv': {'conditions': {}, 'values': {}}}, 'polcurve': {'polcurve_bol': {'conditions': {'step': 'bol'}, 'values': {}}}}
DUR['sidecar_blocks'] = [{'block': 'bol', 'part': 1, 'bin': 'BLK1', 'hash': 'h1', 'plots': ['polcurve_bol']}]
store(DUR)
BINS['BLK1'] = {'schema': 2, 'kind': 'sidecar_block', 'sidecars': {}}
go(['B1'], {'membrane': 'BM-12'}, apply=True)
check('listed as they were, none written or deleted', (BINS['B1']['sidecar_blocks'], [c for c in CALLS if c[0] != 'GET'], 'BLK1' in BINS),
      (DUR['sidecar_blocks'], [('PUT', 'B1'), ('PUT', 'IDX')], True))

print("when a write fails")
store(*ALL)
FAIL.add(('PUT', 'B2'))
r = go(['B1', 'B2', 'B3'], {'membrane': 'BM-99'}, apply=True)
check('the others are saved, and the one that wasn\'t is named', (r['applied'], r['saved'], [(f['sample_name'], 'planted' in f['error']) for f in r['failed']]),
      (True, 2, [('261221_BX7-S2', True)]))
check('…its entry as it was, theirs with the edit', [built(k)['membrane'] for k in ('B1', 'B2', 'B3')], ['BM-99', 'BM-15R', 'BM-99'])
FAIL.clear()
store(*ALL)
FAIL.add(('PUT', 'B1'))
r = go(['B1'], {'membrane': 'BM-99'}, apply=True)
check('none saved: not applied, the index not written', (r['applied'], r['saved'], len(r['failed']), ('PUT', 'IDX') in CALLS), (False, 0, 1, False))
store(*ALL)
FAIL.add(('PUT', 'IDX'))
r = go(['B1'], {'membrane': 'BM-99'}, apply=True)
check('the index not written: said, the record holding the edit', (r['applied'], 'planted' in r['index_error'], BINS['B1']['build_edits'][-1]['set'], built('B1')['membrane']),
      (True, True, {'membrane': 'BM-99'}, 'BM-15R'))
FAIL.clear()
CALLS.clear()
r = go(['B1'], {'membrane': 'BM-99'}, apply=True)
check('the same again finishes it, the record not written twice', (r['applied'], built('B1')['membrane'], len(BINS['B1']['build_edits']), [c for c in CALLS if c[0] == 'PUT']),
      (True, 'BM-99', 1, [('PUT', 'IDX')]))
store(*ALL)
FAIL.add(('GET', 'B2'))
refused('a record that can\'t be read: nothing written', ['planted: GET B2'], go, ['B1', 'B2'], {'membrane': 'BM-99'}, apply=True, kind=RuntimeError)
check('…and nothing was', [c for c in CALLS if c[0] != 'GET'], [])
store(*ALL)
real = jsonbin.fetch_detail_bin
jsonbin.fetch_detail_bin = lambda b, strict=True, hydrate=True: real(b, strict=strict, hydrate=hydrate) if not hydrate else (_ for _ in ()).throw(RuntimeError('no plot data'))
refused('one the backup can\'t hold: nothing written', ['261221_BX7-S1', 'could not be read for the backup', 'nothing was changed'], go, ['B1'], {'membrane': 'BM-99'}, apply=True, kind=RuntimeError)
jsonbin.fetch_detail_bin = real
check('…and nothing was', [c for c in CALLS if c[0] != 'GET'], [])
INDEX['runs'][2].pop('bin_id')
INDEX['runs'][2]['job_id'] = 'jnobin'
refused('an entry with no record', ['261210_BX6-S3', 'no stored record'], go, ['jnobin'], {'membrane': 'BM-99'}, apply=True)
limit = jsonbin.MAX_BODY_BYTES
store(*ALL)
jsonbin.MAX_BODY_BYTES = jsonbin.index_bytes(INDEX) + admin.INDEX_HEADROOM + 20
refused('an index it would fill: nothing written', ['The index would grow to', 'nothing was written'], go, ['B3', 'B4'], {'membrane': 'BM-99', 'membrane_lot': 'ML-99'}, apply=True)
check('…and nothing was', [c for c in CALLS if c[0] != 'GET'], [])
jsonbin.MAX_BODY_BYTES = jsonbin.index_bytes(INDEX) + admin.INDEX_HEADROOM - 500
check('…one already past it: an edit that shrinks it is taken', go(['B1'], {'membrane': 'B', 'membrane_lot': ''}, apply=True)['applied'], True)
# Once it is large its entries are sent packed (jsonbin.INDEX_PACK_OVER), and that size counts: the index past the limit
# as plain JSON, as the store's was in December 2026, takes the edit.
packs = jsonbin.INDEX_PACK_OVER
store(*ALL)
size = len(json.dumps(INDEX).encode())
jsonbin.MAX_BODY_BYTES = size + admin.INDEX_HEADROOM
refused('an index as large as it may get, sent as it is: refused', ['The index would grow to', 'nothing was written'], go, ['B3', 'B4'], {'membrane': 'BM-99', 'membrane_lot': 'ML-99'}, apply=True)
jsonbin.INDEX_PACK_OVER = size - 1
r = go(['B3', 'B4'], {'membrane': 'BM-99', 'membrane_lot': 'ML-99'}, apply=True)
check('…sent packed: saved', (r['applied'], r['saved'], 'index_error' in r), (True, 2, False))
now = jsonbin.fetch_index()
check('…the index packed in the store, both builds in it, the other samples as they were',
      (len(INDEX['runs']), len(json.dumps(INDEX)) < size, [e['build']['values'].get('membrane_lot') for e in now['runs'] if e['bin_id'] in ('B3', 'B4')],
       [e for e in now['runs'] if e['bin_id'] not in ('B3', 'B4')] == [build_index_entry(BINS[b], b) for b in ('B1', 'B2', 'B5', 'B6')]),
      (1, True, ['ML-99', 'ML-99'], True))
check('…and Admin lists every sample from it', sorted(x['sample_name'] for x in admin.list_samples()['samples']), sorted(r_['sample_name'] for r_ in ALL))
jsonbin.MAX_BODY_BYTES = jsonbin.index_bytes(now) + admin.INDEX_HEADROOM + 4
CALLS.clear()
try:
    said = str(go(['B1'], {'membrane_lot': 'ML-7Q2X9-K4V8J3'}, apply=True))
except ValueError as e:
    said = str(e)
grown = int((re.search(r'The index would grow to ([\d,]+) B', said) or ['', '0'])[1].replace(',', ''))
check('…packed and still too large: refused, by the size it would be sent at', (jsonbin.MAX_BODY_BYTES - admin.INDEX_HEADROOM < grown < size, 'nothing was written' in said), (True, True))
check('…and nothing was', [c for c in CALLS if c[0] != 'GET'], [])
jsonbin.INDEX_PACK_OVER = packs
jsonbin.MAX_BODY_BYTES = limit

print("only what its preview showed")
store(*ALL)
seen = go(['B1', 'B3'], {'membrane_lot': 'ML-A'})
check('saved with the preview\'s token', go(['B1', 'B3'], {'membrane_lot': 'ML-A'}, apply=True, token=seen['token'])['applied'], True)
store(*ALL)
seen = go(['B1', 'B3'], {'membrane_lot': 'ML-A'})
go(['B1'], {'membrane': 'BM-99', 'membrane_lot': 'ML-B'}, apply=True)
viewstore.fetch_index()
CALLS.clear()
refused('another admin\'s edit since of what it would replace', ['have changed since', 'nothing was saved', 'save again'], go, ['B1', 'B3'], {'membrane_lot': 'ML-A'}, apply=True, token=seen['token'])
check('…nothing written, their edit there', ([c for c in CALLS if c[0] != 'GET'], built('B1')['membrane_lot'], 'membrane_lot' in (built('B3') or {})), ([], 'ML-B', False))
CALLS.clear()
now = go(['B1', 'B3'], {'membrane_lot': 'ML-A'})
read = list(CALLS)
check('…and the next preview reads the store again, to be saved as it says', (rows(now)['261221_BX7-S1'], read, go(['B1', 'B3'], {'membrane_lot': 'ML-A'}, apply=True, token=now['token'])['saved']),
      ([('membrane_lot', 'ML-B', 'ML-A')], [('GET', 'IDX')], 2))
store(*ALL)
seen = go(['B1'], {'membrane_lot': 'ML-A'})
go(['B1'], {'membrane': 'BM-99'}, apply=True)
check('a change of another field since: saved, theirs kept', (go(['B1'], {'membrane_lot': 'ML-A'}, apply=True, token=seen['token'])['applied'], built('B1')['membrane'], built('B1')['membrane_lot']), (True, 'BM-99', 'ML-A'))
check('the token stands for the changes, whichever order the samples were ticked in', [go(k_, {'membrane': m})['token'] == go(['B1', 'B2'], {'membrane': 'BM-7'})['token']
                                                                                          for k_, m in ((['B2', 'B1'], 'BM-7'), (['B1', 'B2', 'B1'], 'BM-7'), (['B1'], 'BM-7'), (['B1', 'B2'], 'BM-8'))], [True, True, False, False])

print("the record decides, as it is under the lock")
store(*ALL)
BINS['B1'] = merge_detail_record(BINS['B1'], run('j9', '2026-12-20T10:00:00Z', FULL, dict(P1, anode_type='GDL-NEW'), name='261221_BX7-S1', step='c5'))
go(['B1'], {'membrane_lot': 'ML-2612-01'}, apply=True)
check('a run its entry doesn\'t show yet isn\'t undone', (built('B1')['anode_type'], built('B1')['membrane_lot']), ('GDL-NEW', 'ML-2612-01'))
store(*ALL)
BINS['B2'] = merge_detail_record(BINS['B2'], run('j9', '2026-12-20T10:00:00Z', FULL, dict(P1), name='261221_BX7-S2', step='c5'))
refused('one that can\'t take the edit now refuses it for all', ['No catalyst tape goes with a GDE', '261221_BX7-S2'], go, ['B2'], {'cathode_tape': 'CT-9'}, apply=True)
check('…nothing written', [c for c in CALLS if c[0] != 'GET'], [])
lk = jsonbin._sample_lock('261221_BX7-S1')
store(*ALL)
for what, kw, want in (('an edit waits for a push holding its sample, then goes on', {'apply': True}, (False, True)), ('a preview doesn\'t', {}, (True, True))):
    done = threading.Event()
    lk.acquire()
    try:
        threading.Thread(target=lambda: (go(['B1'], {'membrane': 'BM-7'}, **kw), done.set()), daemon=True).start()
        early = done.wait(1.0)
    finally:
        lk.release()
    check(what, (early, done.wait(5)), want)

# ═════════════════════════════════════════════════════════════════════
print("what keeps an edit")
import app.main as portal                                              # noqa: E402


def output(name):
    d = TMP / name / '_plot_data'
    d.mkdir(parents=True, exist_ok=True)
    sc = {'plot_type': 'polcurve', 'data': {'axes': [{'texts': [{'text': 'OCV = 0.95 V'}], 'axhlines': [], 'axvlines': [], 'lines': []}]}}
    (d / f'polcurve_{name}_G_PolarizationCurve_80.3Cell-95RH_0.2WH2.json').write_text(json.dumps(sc))
    return d.parent


def push(name, script, form, sample):
    return jsonbin.push_job_metrics(job_id='j-' + name, sample_name=sample, script=script, output_dir=output(name),
                                    input_files=[f'{name}.csv'], params=portal._settings_of(script, form), sent=(SENT or [None])[0])


SENT = []
store(*ALL)
clock, deaths.now = deaths.now, lambda: '2026-12-21T09:00:00Z'       # an edit made some time before the runs below
go(['B1'], {'membrane': 'BM-12', 'membrane_lot': 'ML-2606-07'}, apply=True)
deaths.now = clock
got = push('b5', FULL, {'loading': '0.35', 'geo_area': '5', 'membrane': '', 'anode_type': ''}, '261221_BX7-S1')
check('a run on a build kept as stored', (got['pushed'], got['merged'], built('B1')['membrane'], built('B1')['loading'], ent('B1')['build'].get('admin')),
      (True, True, 'BM-12', 0.4, True))
got = push('b6', FULL, dict({k: str(v) for k, v in P1.items()}, membrane='BM-20'), '261221_BX7-S1')
check('a run with Change, later, replaces it, as it would a run\'s', (built('B1')['membrane'], built('B1')['membrane_lot'], ent('B1')['build'].get('script'), 'admin' in ent('B1')['build']),
      ('BM-20', 'ML-2611-04', FULL, False))
store(*ALL)
sent = deaths.now()
time.sleep(1.1)
go(['B1'], {'membrane_lot': 'ML-RIGHT'}, apply=True)
time.sleep(1.1)
SENT.append(sent)
got = push('b9', FULL, dict({k: str(v) for k, v in P1.items()}, membrane_lot='ML-WRONG'), '261221_BX7-S1')
SENT.clear()
late = BINS['B1']['jobs'][-1]
check('a run sent before the edit, analysed while it was made, stored after it: the edit stands', (got['merged'], late['sent'] == sent, late['timestamp'] > BINS['B1']['build_edits'][0]['at'] > sent, built('B1')['membrane_lot']),
      (True, True, True, 'ML-RIGHT'))
check('…and its record keeps the sending with the run alone', 'sent' in BINS['B1'], False)
one_run = lambda name, **kw: build_detail_record(job_id='j-' + name, sample_name='261222_BX8-S1', script=FULL, input_files=[f'{name}.csv'], output_dir=output(name), **kw)
first = one_run('c1', timestamp='2026-12-22T10:00:00Z', sent='2026-12-22T09:58:00Z')
both = merge_detail_record(first, one_run('c2', timestamp='2026-12-22T11:00:00Z', sent='2026-12-22T10:59:00Z'))
check('a sample\'s first run has its sending on the record; once a second is stored each run has its own',
      (first.get('sent'), 'sent' in both, [j.get('sent') for j in both['jobs']]), ('2026-12-22T09:58:00Z', False, ['2026-12-22T09:58:00Z', '2026-12-22T10:59:00Z']))
check('a sending no earlier than the storing (a clock set back) isn\'t kept', ['sent' in one_run('c3', timestamp='2026-12-22T10:00:00Z', sent=x) for x in ('2026-12-22T10:00:01Z', '2026-12-22T10:00:00Z', None)], [False] * 3)
store(*ALL)
began = threading.Thread(target=lambda: push('b8', FULL, {k: str(v) for k, v in P1.items()}, '261210_BX6-S3'))
MEANWHILE[('GET', 'B3')] = lambda: (began.start(), time.sleep(1.2))    # its time taken, it waits for the sample
go(['B3'], {'membrane_lot': 'ML-2612-01'}, apply=True)
began.join(20)
check('a run that began while the edit was being written, stored after it: the run\'s build, with the edit\'s field',
      (len(BINS['B3']['jobs']), BINS['B3']['jobs'][-1]['timestamp'] < BINS['B3']['build_edits'][0]['at'], built('B3')), (2, True, dict(P1, membrane_lot='ML-2612-01')))
store(*ALL)
go(['B3'], {'membrane': 'BM-12'}, apply=True)
admin.rename_sample('B3', '261210_BX6-S33', apply=True)
check('a rename', (built('B3')['membrane'], ent('B3')['build']['admin']), ('BM-12', True))
admin.set_stand(['B3'], 'FCTS 2', apply=True)
check('a change of stand', built('B3')['membrane'], 'BM-12')
prep = admin.rebuild_fuel_cell(prepare=True)
if prep.get('keys'):
    admin.rebuild_fuel_cell(apply=True, keys=prep['keys'], token=prep['token'])
check('the fuel-cell rebuild', built('B3')['membrane'], 'BM-12')
file = admin.build_backup(['B3'])
admin.delete_samples(['B3'], purge=True, apply=True)
back = admin.restore_backup(file, ['261210_BX6-S33'], apply=True)
back_key = next(e['bin_id'] for e in INDEX['runs'] if e['sample_name'] == '261210_BX6-S33')
check('a backup\'s restore', (built(back_key)['membrane'], BINS[back_key]['build_edits'][0]['set']), ('BM-12', {'membrane': 'BM-12'}))
store(*ALL)
go(['B3'], {'membrane': 'BM-12'}, apply=True)
push('b7', FULL, {'loading': '0.2'}, '261210_BX6-S3x')
dup = next(e['bin_id'] for e in INDEX['runs'] if e['sample_name'] == '261210_BX6-S3x')
admin.merge_duplicate_group(['B3', dup], '261210_BX6-S3', apply=True)
one = next(e for e in INDEX['runs'] if e['sample_name'] == '261210_BX6-S3')
check('Admin\'s merge of duplicates, whichever bin it keeps', (one['bin_id'], one['build']['values'], one['build']['admin'], len(BINS[one['bin_id']]['build_edits'])),
      (dup, {'membrane': 'BM-12', 'loading': 0.2}, True, 1))

S1x = run('j1x', '2026-12-17T10:00:00Z', FULL, P1, name='261210_BX6-S3y', step='c5')
store(*ALL, S1x)
go(['B3'], {'membrane_lot': 'ML-2612-01'}, apply=True)
admin.merge_duplicate_group(['B3', 'B7'], '261210_BX6-S3', apply=True)
check('…with what the other\'s runs recorded, but for the field edited', next(e for e in INDEX['runs'] if e['sample_name'] == '261210_BX6-S3')['build']['values'],
      dict(P1, membrane_lot='ML-2612-01'))

print("any edit of any sample: stored as its preview said")
rnd = random.Random(7)
VALUES = {'fc': {'membrane': ['BM-1', 'BM-2'], 'membrane_lot': ['ML-1', 'ML-2'], 'anode_layer': ['GDL', 'GDE'], 'anode_type': ['T1', 'T2'], 'anode_lot': ['L1', 'L2'],
                 'anode_tape': ['CT-1', 'CT-2'], 'anode_tape_lot': ['CTL-1', 'CTL-2'], 'anode_loading': [0.1, 0.2], 'cathode_layer': ['GDL', 'GDE'], 'cathode_type': ['T3', 'T4'],
                 'cathode_lot': ['L3', 'L4'], 'cathode_tape': ['CT-3'], 'cathode_tape_lot': ['CTL-3'], 'loading': [0.3, 0.4]}}
VALUES['elx'] = dict(VALUES['fc'], anode_layer=['PTL', 'PTE'])


def some(fam, share):
    return {k: rnd.choice(v) for k, v in VALUES[fam].items() if rnd.random() < share}


wrong, saved, taken = [], 0, 0
for i in range(400):
    fam = rnd.choice(['fc', 'elx'])
    script = {'fc': [FULL, FCD], 'elx': [ELXP, ELXD]}[fam]
    store(run('r0', '2026-12-01T10:00:00Z', rnd.choice(script), some(fam, rnd.choice([0, 0.3, 1])), name='R'))
    for n in range(1, 5):
        if rnd.random() < 0.4:
            BINS['B1'] = merge_detail_record(BINS['B1'], run(f'r{n}', f'2026-12-{n + 1:02d}T10:00:00Z', rnd.choice(script), some(fam, rnd.choice([0, 0.3, 1])), name='R', step=f'c{n}'))
            INDEX['runs'] = [build_index_entry(BINS['B1'], 'B1')]
            viewstore.clear_cache()
        given = {k: rnd.choice([v, v, '']) if not k.endswith('_layer') else v for k, v in some(fam, 0.3).items() if fam == 'elx' or k != 'loading'}
        try:
            seen = go(['B1'], given)
        except ValueError:
            taken += 1
            continue
        want = dict(built('B1') or {}, **{c: t for _, c_ in rows(seen).items() for c, _, t in c_})
        want = {k: v for k, v in want.items() if v is not None}
        if seen['total']:
            go(['B1'], given, apply=True, token=seen['token'])
            saved += 1
        got = built('B1') or {}
        if fam == 'fc':                                                # its runs' loading shows only beside a build
            got, want = ({k: v for k, v in d.items() if k != 'loading'} for d in (got, want))
        if got != want or entry_build(BINS['B1']) != ent('B1').get('build'):
            wrong.append((i, n, given, got, want))
check(f'400 samples, their runs and edits at random ({saved} saved, {taken} refused)', (wrong[:1], saved > 500, taken > 100), ([], True, True))

# ═════════════════════════════════════════════════════════════════════
print("the route, and what the page reads after")
from fastapi import HTTPException                                      # noqa: E402
store(*ALL)
for payload in ({'code': 'wrong', 'keys': ['B1']}, {'keys': ['B1']}):
    refused_as = None
    try:
        portal.admin_build(payload)
    except HTTPException as e:
        refused_as = e.status_code
    check('it needs the admin code', refused_as, 403)
check('without apply, a preview', (portal.admin_build({'code': 'code', 'keys': ['B1'], 'set': {'membrane': 'BM-12'}})['applied'], built('B1')['membrane']), (False, 'BM-15R'))
try:
    portal.admin_build({'code': 'code', 'keys': ['B1'], 'set': {'loading': '0.2'}})
    check('a refusal is a 400 with its sentence', 'answered', 400)
except HTTPException as e:
    check('a refusal is a 400 with its sentence', (e.status_code, 'run the sample again with Change' in e.detail), (400, True))
was = portal.admin_build({'code': 'code', 'keys': ['B1'], 'set': {'membrane': 'BM-12'}})
try:
    portal.admin_build({'code': 'code', 'keys': ['B1'], 'set': {'membrane': 'BM-13'}, 'apply': True, 'token': was['token']})
    check('so is one of what a preview didn\'t show', 'answered', 400)
except HTTPException as e:
    check('so is one of what a preview didn\'t show', (e.status_code, 'have changed since' in e.detail, built('B1')['membrane']), (400, True, 'BM-15R'))
viewstore.list_runs()
portal.view_run_settings('B5', script=ELXD)
done = portal.admin_build({'code': 'code', 'keys': ['B5'], 'set': {'loading': '0.5', 'membrane': 'BM-51E'}, 'apply': True})
check('applied: the backup comes back with it', (done['applied'], done['backup']['kind']), (True, 'analysis-portal-backup'))
seen = next(e for e in viewstore.list_runs()['runs'] if e['bin_id'] == 'B5')
check('the run list has the new build at once', (seen['build']['values']['membrane'], seen['build']['admin']), ('BM-51E', True))
f = portal.view_run_settings('B5', script=ELXD)['fields']
check('so do the settings a new analysis is filled from, with the edit\'s time',
      ({k: f['membrane'][k] for k in ('status', 'value', 'admin')}, f['membrane']['at'] == seen['build']['at'], f['loading']['value'], 'script' in f['membrane']),
      ({'status': 'run', 'value': 'BM-51E', 'admin': True}, True, 0.5, False))
portal.admin_build({'code': 'code', 'keys': ['B5'], 'set': {'loading': ''}, 'apply': True})
check('an electrolyzer\'s loading emptied isn\'t filled from the run before', portal.view_run_settings('B5', script=ELXD)['fields']['loading'], {'status': 'not_recorded'})
portal.admin_build({'code': 'code', 'keys': ['B1'], 'set': {'membrane_lot': ''}, 'apply': True})
g = portal.view_run_settings('B1', script=FCD)['fields']
check('a fuel cell\'s loading is still its runs\'', ({k: g['loading'][k] for k in ('status', 'value', 'script')}, g['membrane_lot'], g['geo_area']['value']),
      ({'status': 'run', 'value': 0.4, 'script': FULL}, {'status': 'not_recorded'}, 5.0))
check('every field of each form still answered', [sorted(portal.view_run_settings(k_, script=s_)['fields']) == sorted(
    x['key'] for x in SCRIPT_PARAMS[s_] if x['key'] not in ('sample_name', 'image_format', 'stand')) for k_, s_ in (('B1', FCD), ('B1', FULL), ('B5', ELXP), ('B5', ELXD))], [True] * 4)
check('the build\'s fields are the forms\'', [list(admin._build_form(SCRIPT_PARAMS, fam)) for fam in ('fc', 'elx')], [list(BUILD_KEYS)] * 2)
check('…and the menu\'s four forms are where they come from', [s_ for s_ in SCRIPT_PARAMS if any(x.get('group') == 'build' for x in SCRIPT_PARAMS[s_])], [s_ for s_ in SCRIPT_PARAMS if s_ in SCRIPT_MENU])

# What the portal hands the store of a finished job: when it was sent.
took = []
real_push = jsonbin.push_job_metrics
jsonbin.push_job_metrics = lambda **kw: (took.append(kw), {'pushed': False, 'reason': 'test'})[1]
portal.jobs['jsent'] = {'job_id': 'jsent', 'status': 'running', 'script': FULL, 'input_files': ['a.csv'], 'params': {'loading': '0.4'}, 'sample_name': 'S',
                        'submitted_at': datetime(2026, 12, 21, 9, 30, 5, 250000, tzinfo=timezone.utc).astimezone().replace(tzinfo=None).isoformat()}
done = Future()
done.set_result({'status': 'complete', 'output_files': ['x.png'], 'script_result': {}})
portal._on_job_done('jsent', done)
for _ in range(100):
    if took:
        break
    time.sleep(0.05)
jsonbin.push_job_metrics = real_push
check('a finished job is stored with when it was sent, in UTC', (took or [{}])[0].get('sent'), '2026-12-21T09:30:05Z')
check('…none when that isn\'t known', [portal._utc(x) for x in (None, '', 'soon')], [None, None, None])

print(f"\n{_passed} passed, {_failed} failed")
sys.exit(1 if _failed else 0)
