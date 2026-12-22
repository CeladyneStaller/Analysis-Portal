"""
Tests for the cell build on the Analysis form (December 2026): the menu's forms (scripts._sample, _build_fields), the
settings a run keeps of them (main._settings_of, record.stored_params), a sample's build from its runs
(record.sample_build) and its copy in the index entry (build_index_entry, merge_index_entry, a push, Admin's merge of
duplicates), the run list that carries it to the page, and the settings a new analysis is filled from
(owners.SAMPLE_PROPERTIES). JSONBin is mocked; every name and number is invented.

Run:  PYTHONPATH=. python3 scripts/helpers/test_sample_build.py
"""

import copy
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
TMP = Path(tempfile.mkdtemp(prefix='sbuild-'))
os.environ.update(JSONBIN_API_KEY='k', JSONBIN_COLLECTION_ID='c',
                  JSONBIN_INDEX_BIN_ID='IDX', ADMIN_CODE='code',
                  JOBS_DIR=str(TMP / 'jobs'), MPLBACKEND='Agg')

from scripts import SCRIPT_MENU, SCRIPT_PARAMS                      # noqa: E402
from scripts.helpers import admin, jsonbin, owners, viewstore       # noqa: E402
from scripts.helpers.record import (                                 # noqa: E402
    BARE_LAYERS, BUILD_ENTERED, BUILD_KEYS, BUILD_LOADING_ENTERED, build_index_entry, entry_build, merge_detail_record,
    merge_index_entry, record_jobs, sample_build, stored_params,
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


FCD, FULL, ELXP, ELXD = 'FC Durability', 'Fuel Cell Full Analysis', 'Electrolyzer Pol Curve', 'Electrolyzer Durability'
BUILD = ['membrane', 'membrane_lot', 'anode_layer', 'anode_type', 'anode_lot', 'anode_tape', 'anode_tape_lot',
         'anode_loading', 'cathode_layer', 'cathode_type', 'cathode_lot', 'cathode_tape', 'cathode_tape_lot', 'loading']


def fields(script, group=None):
    return [f for f in SCRIPT_PARAMS[script] if group is None or f.get('group') == group]


def keys(script, group=None):
    return [f['key'] for f in fields(script, group)]


def field(script, key):
    return next(f for f in SCRIPT_PARAMS[script] if f['key'] == key)


# ═════════════════════════════════════════════════════════════════════
print("the forms")
check('the menu', SCRIPT_MENU, [FCD, FULL, ELXP, ELXD])
check('the Sample row of each', [keys(s, 'sample') for s in SCRIPT_MENU],
      [['sample_name', 'stand', 'geo_area'], ['sample_name', 'stand', 'geo_area'],
       ['sample_name', 'cell_id', 'geo_area'], ['sample_name', 'geo_area']])
check('the cell build of each, in the table\'s order', [keys(s, 'build') for s in SCRIPT_MENU], [BUILD] * 4)
check('the build keys, as the record knows them', list(BUILD_KEYS), BUILD)
check('Parameters: the rest, as before', [[f['key'] for f in SCRIPT_PARAMS[s] if not f.get('group')] for s in SCRIPT_MENU],
      [['image_format', 'ocv_threshold', 'xover_threshold', 'xover_window_lo', 'xover_window_hi', 'hold_min_h',
        'settle_min', 'ocv_window_min', 'ocv_persist_min', 'rate_window_h', 'ocv_plot_bin_min'],
       ['image_format', 'interval_s'], ['image_format', 'T_C', 'p_cathode_barg', 'p_anode_barg', 'eis_ref_voltage'],
       ['image_format', 'eis_ref_voltage', 'data_interval_min']])
check('the layers: GDL or GDE; an electrolyzer anode PTL or PTE',
      [[o['value'] for o in field(s, k)['options']] for s in (FCD, ELXP) for k in ('anode_layer', 'cathode_layer')],
      [['GDL', 'GDE'], ['GDL', 'GDE'], ['PTL', 'PTE'], ['GDL', 'GDE']])
check('…an anode starting on the first, a cathode on a GDE (the mockup\'s new sample)',
      [field(s, k)['default'] for s in SCRIPT_MENU for k in ('anode_layer', 'cathode_layer')],
      ['GDL', 'GDE', 'GDL', 'GDE', 'PTL', 'GDE', 'PTL', 'GDE'])
check('the labels', [field(FULL, k)['label'] for k in BUILD],
      ['Base Membrane', 'Base Membrane Lot', 'Anode Layer', 'Anode Type', 'Anode Lot', 'Anode Catalyst Tape',
       'Anode Catalyst Tape Lot', 'Anode Catalyst Loading (mg Pt/cm²)', 'Cathode Layer', 'Cathode Type', 'Cathode Lot',
       'Cathode Catalyst Tape', 'Cathode Catalyst Tape Lot', 'Cathode Catalyst Loading (mg Pt/cm²)'])
check('an electrolyzer anode\'s loading is iridium', field(ELXP, 'anode_loading')['label'],
      'Anode Catalyst Loading (mg Ir/cm²)')
check('text but the layers and loadings', [field(FCD, k)['type'] for k in BUILD],
      ['text', 'text', 'select', 'text', 'text', 'text', 'text', 'number', 'select', 'text', 'text', 'text', 'text',
       'number'])
check('the cathode\'s loading keeps its defaults and bounds',
      [{x: field(s, 'loading').get(x) for x in ('default', 'step', 'min', 'max')} for s in SCRIPT_MENU],
      [{'default': 0.4, 'step': 0.01, 'min': 0.01, 'max': 10}, {'default': 0.2, 'step': 0.01, 'min': 0, 'max': None},
       {'default': '', 'step': 0.01, 'min': 0, 'max': None}, {'default': '', 'step': 0.01, 'min': 0, 'max': None}])
check('an anode loading starts empty', [field(s, 'anode_loading')['default'] for s in SCRIPT_MENU], [''] * 4)
check('the stands as before', [len(field(s, 'stand')['options']) for s in (FCD, FULL)], [7, 8])
check('scripts off the menu unchanged: no groups, the old loading',
      ([f.get('group') for s in SCRIPT_PARAMS if s not in SCRIPT_MENU for f in SCRIPT_PARAMS[s] if f.get('group')],
       field('Fuel Cell ECSA', 'loading')['label']),
      ([], 'Cathode Pt Loading (mg/cm²)'))
check('the shared fields not changed by the groups', [f.get('group') for f in SCRIPT_PARAMS['Fuel Cell ECSA'][:3]],
      [None, None, None])
check('every key once in each form', [len(keys(s)) == len(set(keys(s))) for s in SCRIPT_MENU], [True] * 4)

# ═════════════════════════════════════════════════════════════════════
print("what a run keeps of it")
import app.main as portal                                              # noqa: E402

FORM = {'sample_name': '261221_BX7-S2', 'image_format': 'png', 'stand': 'FCTS 2', 'geo_area': '5',
        'membrane': ' BM-15R ', 'membrane_lot': 'ML-2611-04', 'anode_layer': 'GDL', 'anode_type': 'GDL-C230',
        'anode_lot': 'GL-2609-12', 'anode_tape': 'CT-Pt10-03', 'anode_tape_lot': 'CTL-2610-07', 'anode_loading': '0.1',
        'cathode_layer': 'GDE', 'cathode_type': 'GDE-P40', 'cathode_lot': 'GE-2610-03', 'cathode_tape': '',
        'cathode_tape_lot': '', 'loading': '0.2', 'interval_s': '60'}
kept = portal._settings_of(FULL, FORM)
check('a run keeps its build with its settings: text trimmed, loadings as numbers, nothing empty', kept,
      {'anode_layer': 'GDL', 'anode_loading': 0.1, 'anode_lot': 'GL-2609-12', 'anode_tape': 'CT-Pt10-03',
       'anode_tape_lot': 'CTL-2610-07', 'anode_type': 'GDL-C230', 'cathode_layer': 'GDE', 'cathode_lot': 'GE-2610-03',
       'cathode_type': 'GDE-P40', 'geo_area': 5.0, 'interval_s': 60.0, 'loading': 0.2, 'membrane': 'BM-15R',
       'membrane_lot': 'ML-2611-04'})
check('an electrolyzer form keeps its cathode\'s loading now', portal._settings_of(ELXD, {'loading': '0.4', 'geo_area': '25'}),
      {'geo_area': 25.0, 'loading': 0.4})
check('a long name cut to 80', len(portal._settings_of(FCD, {'membrane': 'M' * 200})['membrane']), 80)
check('a loading that isn\'t a number is not kept', portal._settings_of(FCD, {'anode_loading': 'about 0.1'}), None)


# ═════════════════════════════════════════════════════════════════════
print("a sample's build, from its runs")


def job(ts, script, params):
    return {'job_id': 'j' + ts[8:10] + ts[11:13], 'timestamp': ts, 'script': script, 'params': dict(params)}


def rec(*jobs):
    return {'sample_name': '261221_BX7-S2', 'jobs': list(jobs)}


P1 = {'membrane': 'BM-15R', 'membrane_lot': 'ML-2611-04', 'anode_layer': 'GDL', 'anode_type': 'GDL-C230',
      'anode_lot': 'GL-2609-12', 'anode_tape': 'CT-Pt10-03', 'anode_tape_lot': 'CTL-2610-07', 'anode_loading': 0.1,
      'cathode_layer': 'GDE', 'cathode_type': 'GDE-P40', 'cathode_lot': 'GE-2610-03', 'loading': 0.4,
      'geo_area': 5.0}
r1 = rec(job('2026-12-18T15:10:00Z', FCD, P1))
values, came = sample_build(r1)
check('one run: its build, and where it came from', (values, came),
      ({k: P1[k] for k in BUILD if k in P1}, {'at': '2026-12-18T15:10:00Z', 'script': FCD}))
check('…in the table\'s order', list(values), [k for k in BUILD if k in P1])
check('…as its index entry carries it', entry_build(r1), {'at': '2026-12-18T15:10:00Z', 'script': FCD,
                                                          'values': values})
r2 = rec(job('2026-12-18T15:10:00Z', FCD, P1), job('2026-12-19T09:00:00Z', FULL, {'loading': 0.2, 'geo_area': 5.0}))
v2, c2 = sample_build(r2)
check('a later run with only the loading (a fuel-cell run always sends one) kept the build as stored: its loading too',
      (v2['cathode_type'], v2['membrane'], v2['loading'], c2), ('GDE-P40', 'BM-15R', 0.4, came))
BARE = {'membrane': 'BM-1', 'anode_layer': 'GDL', 'cathode_layer': 'GDE'}
LOAD = lambda day, x: job(f'2026-12-{day}T09:00:00Z', FULL, {'loading': x})
loading_of = lambda *jobs: sample_build(rec(*jobs))[0].get('loading')
check('…it gives one to a build that has none, which the next leaves',
      [loading_of(job('2026-12-10T09:00:00Z', FULL, BARE), *(LOAD(11 + i, x) for i, x in enumerate(xs))) for xs in ([], [0.3], [0.3, 0.2])], [None, 0.3, 0.3])
check('…before there is a build, the latest counts', loading_of(LOAD(10, 0.2), LOAD(11, 0.3), job('2026-12-12T09:00:00Z', FULL, {'membrane': 'BM-1'}), LOAD(13, 0.2)), 0.3)
check('…a run that records any of the build brings its own', loading_of(job('2026-12-10T09:00:00Z', FULL, dict(BARE, loading=0.4)), job('2026-12-11T09:00:00Z', FULL, {'membrane': 'BM-2', 'loading': 0.5})), 0.5)
check('a loading changed on a run still out, and a build kept as stored meanwhile: the change stands, whichever is stored first',
      [loading_of(job('2026-12-10T09:00:00Z', FULL, P1), *jobs) for a, b in [('2026-12-11T09:20:00Z', '2026-12-11T09:05:00Z'), ('2026-12-11T09:05:00Z', '2026-12-11T09:20:00Z')]
       for jobs in [(dict(job(a, FCD, dict(P1, loading=0.5)), sent='2026-12-11T09:00:00Z'), dict(job(b, FULL, {'loading': 0.4}), sent='2026-12-11T09:02:00Z'))]], [0.5, 0.5])
r3 = rec(job('2026-12-18T15:10:00Z', FCD, P1),
         job('2026-12-20T09:00:00Z', FULL, {'anode_layer': 'GDE', 'anode_type': 'GDE-P30', 'loading': 0.3}))
v3, c3 = sample_build(r3)
check('a later anode replaces the anode whole: its lot, tape and loading go, the membrane and cathode stay',
      ({k: v3.get(k) for k in BUILD[2:8]}, v3['membrane'], v3['cathode_type'], v3['loading']),
      ({'anode_layer': 'GDE', 'anode_type': 'GDE-P30', 'anode_lot': None, 'anode_tape': None, 'anode_tape_lot': None,
        'anode_loading': None}, 'BM-15R', 'GDE-P40', 0.3))
check('…from that run, the newest part', c3, {'at': '2026-12-20T09:00:00Z', 'script': FULL})
r4 = rec(job('2026-12-18T15:10:00Z', FCD, P1), job('2026-12-21T09:00:00Z', FCD, dict(P1, membrane_lot='', membrane='BM-15R')))
check('a field emptied on the form goes with its part', 'membrane_lot' in sample_build(r4)[0], False)
r5 = rec(job('2026-12-18T15:10:00Z', FCD, dict(P1, cathode_layer='GDL', cathode_tape='CT-Pt40-01',
                                                cathode_tape_lot='CTL-2611-02')),
         job('2026-12-19T15:10:00Z', FCD, {'cathode_layer': 'GDE', 'cathode_type': 'GDE-P40'}))
check('a bare layer has no tape, whatever an earlier run recorded',
      {k: sample_build(r5)[0].get(k) for k in ('cathode_layer', 'cathode_type', 'cathode_tape', 'cathode_tape_lot')},
      {'cathode_layer': 'GDE', 'cathode_type': 'GDE-P40', 'cathode_tape': None, 'cathode_tape_lot': None})
r6 = rec(job('2026-12-18T15:10:00Z', ELXP, {'anode_layer': 'PTE', 'anode_type': 'PTE-Ir20', 'anode_tape': 'CT-x',
                                             'anode_tape_lot': 'CTL-x', 'cathode_layer': 'gde', 'cathode_type': 'GDE-P40',
                                             'cathode_tape_lot': 'CTL-y'}))
check('a PTE too, and a layer however written', sorted(sample_build(r6)[0]),
      ['anode_layer', 'anode_type', 'cathode_layer', 'cathode_type'])
check('the bare layers', sorted(BARE_LAYERS), ['GDE', 'PTE'])
r7 = rec(job('2026-12-18T15:10:00Z', FULL, {'anode_layer': 'GDL', 'cathode_layer': 'GDE', 'loading': 0.2}))
check('layers and a loading alone make no build (the form always sends them)', (sample_build(r7), entry_build(r7)),
      (({}, {}), None))
check('what makes one', list(BUILD_ENTERED), [k for k in BUILD if not k.endswith('_layer') and k != 'loading'])
r8 = rec(job('2026-12-18T15:10:00Z', FULL, {'anode_layer': 'GDL'}),
         job('2026-12-17T15:10:00Z', FULL, {'anode_layer': 'GDE', 'anode_type': 'GDE-P30'}))
check('a part comes from the latest run that entered something of it, a lone layer later not counted',
      sample_build(r8)[0], {'anode_layer': 'GDE', 'anode_type': 'GDE-P30'})
r9 = rec(job('2026-12-18T15:10:00Z', FULL, {'anode_tape': 'CT-1', 'anode_layer': 'GDE'}))
check('a tape on a bare layer only: no build', sample_build(r9), ({}, {}))
check('no runs, no settings, settings not a map: none',
      [sample_build({}), sample_build({'jobs': [{'timestamp': 'x'}]}), sample_build({'jobs': [{'params': 'x'}]})],
      [({}, {}), ({}, {}), ({}, {})])
first = {'job_id': 'j1', 'timestamp': '2026-12-18T15:10:00Z', 'script': FCD, 'params': {'membrane': 'BM-15R'}}
check('a sample\'s first push, its record its one run', sample_build(first),
      ({'membrane': 'BM-15R'}, {'at': '2026-12-18T15:10:00Z', 'script': FCD}))
check('a run that kept no script: where it came from without one',
      sample_build(rec({'timestamp': '2026-12-18T15:10:00Z', 'params': {'membrane': 'BM-1'}}))[1],
      {'at': '2026-12-18T15:10:00Z'})
r10 = rec(job('2026-12-18T15:10:00Z', FULL, {'membrane': 'BM-new'}), job('2026-12-17T15:10:00Z', FULL, {'membrane': 'BM-old'}))
check('runs out of order: the latest by time', sample_build(r10)[0], {'membrane': 'BM-new'})
r11 = rec(job('2026-12-18T15:10:00Z', FCD, {'membrane': 'BM-15R', 'loading': 0.4}),
          job('2026-12-19T15:10:00Z', FULL, {'geo_area': 5.0}))
check('the loading from the latest run that recorded one', sample_build(r11)[0], {'membrane': 'BM-15R', 'loading': 0.4})

# A run with both layers recorded the whole build (a build kept as stored or opened by Change sends both).
W1 = job('2026-12-18T15:10:00Z', FCD, P1)
cleared = {k: v for k, v in P1.items() if not k.startswith('anode_') or k == 'anode_layer'}
v12, c12 = sample_build(rec(W1, job('2026-12-19T09:00:00Z', FULL, cleared)))
check('Change, the anode emptied: the anode goes, layer and all; the rest as the run had it',
      ([k for k in v12 if k.startswith('anode')], v12['membrane'], v12['cathode_type'], c12['at']),
      ([], 'BM-15R', 'GDE-P40', '2026-12-19T09:00:00Z'))
check('Change, everything emptied: no build', sample_build(rec(W1, job('2026-12-19T09:00:00Z', FULL, {
    'anode_layer': 'GDL', 'cathode_layer': 'GDE', 'loading': 0.4}))), ({}, {}))
v13, _ = sample_build(rec(job('2026-12-17T10:00:00Z', FULL, {'membrane_lot': 'ML-OLD', 'membrane': 'BM-OLD'}),
                          job('2026-12-18T15:10:00Z', FCD, dict(cleared, membrane='BM-15R', membrane_lot='')),
                          job('2026-12-19T09:00:00Z', FULL, {'anode_type': 'GDL-NEW'})))
check('runs before a whole one don\'t count; runs after add to it part by part',
      (v13.get('membrane'), v13.get('membrane_lot'), v13.get('anode_type'), v13.get('anode_layer')),
      ('BM-15R', None, 'GDL-NEW', None))
check('…its loading too: one it recorded none of isn\'t taken from before it',
      sample_build(rec(job('2026-12-17T10:00:00Z', FULL, {'loading': 0.2}),
                       job('2026-12-18T15:10:00Z', FULL, {'membrane': 'BM-1', 'anode_layer': 'GDL', 'cathode_layer': 'GDE'})))[0], {'membrane': 'BM-1'})
check('a side left with its layer alone has no layer (a tape on a GDE was all it had)',
      sorted(sample_build(rec(job('2026-12-18T15:10:00Z', FULL, {
          'membrane': 'BM-1', 'anode_layer': 'GDE', 'anode_tape': 'CT-1', 'cathode_layer': 'GDE'})))[0]), ['membrane'])
check('the forms whose cathode loading has no default', sorted(BUILD_LOADING_ENTERED),
      sorted(s_ for s_ in SCRIPT_MENU if field(s_, 'loading')['default'] == ''))
v14, c14 = sample_build(rec(job('2026-12-18T15:10:00Z', ELXP, {'loading': 0.35, 'geo_area': 25.0})))
check('an electrolyzer\'s cathode loading alone is a build', (v14, c14),
      ({'loading': 0.35}, {'at': '2026-12-18T15:10:00Z', 'script': ELXP}))
v15, c15 = sample_build(rec(job('2026-12-18T15:10:00Z', ELXP, {'membrane': 'BM-50E', 'loading': 0.3}),
                            job('2026-12-19T15:10:00Z', ELXD, {'loading': 0.35})))
check('…and a later one changes it, from that run', (v15, c15['at']),
      ({'membrane': 'BM-50E', 'loading': 0.35}, '2026-12-19T15:10:00Z'))

# An electrolyzer's cathode loading is something of its cathode: a side with it keeps its layer (Admin's edit needs it,
# December 21; it was lost before).
CELL = {'anode_layer': 'PTL', 'anode_type': 'PTL-T250', 'cathode_layer': 'GDE', 'loading': 0.4}
check('an electrolyzer\'s cathode with only a layer and a loading keeps its layer',
      [sample_build(rec(job('2026-12-18T15:10:00Z', s_, CELL)))[0] for s_ in (ELXP, ELXD)], [CELL, CELL])
check('…a fuel cell\'s doesn\'t: its loading is sent by every run',
      sample_build(rec(job('2026-12-18T15:10:00Z', FULL, CELL)))[0],
      {'anode_layer': 'PTL', 'anode_type': 'PTL-T250', 'loading': 0.4})
check('…a later run\'s loading brings its own cathode, layer and all',
      sample_build(rec(job('2026-12-18T15:10:00Z', ELXP, dict(CELL, cathode_type='GDE-P40')),
                       job('2026-12-19T15:10:00Z', ELXD, {'cathode_layer': 'GDL', 'loading': 0.35})))[0],
      {'anode_layer': 'PTL', 'anode_type': 'PTL-T250', 'cathode_layer': 'GDL', 'loading': 0.35})
check('…and a later cathode without one leaves it empty, as it does the cathode\'s lot',
      sample_build(rec(job('2026-12-18T15:10:00Z', ELXP, dict(CELL, cathode_lot='GE-1')),
                       job('2026-12-19T15:10:00Z', ELXD, {'cathode_layer': 'GDE', 'cathode_type': 'GDE-P40'})))[0],
      {'anode_layer': 'PTL', 'anode_type': 'PTL-T250', 'cathode_layer': 'GDE', 'cathode_type': 'GDE-P40'})

check('every key is a sample property, filled from any script\'s run',
      [k for k in BUILD if k not in owners.SAMPLE_PROPERTIES], [])

# ═════════════════════════════════════════════════════════════════════
print("its index entry")
full_rec = {'job_id': 'j1', 'sample_name': '261221_BX7-S2', 'script': FCD, 'timestamp': '2026-12-18T15:10:00Z',
            'metrics': {}, 'params': P1}
e1 = build_index_entry(full_rec, 'B1')
check('an entry carries the build', e1['build'], {'at': '2026-12-18T15:10:00Z', 'script': FCD,
                                                  'values': {k: P1[k] for k in BUILD if k in P1}})
e0 = build_index_entry(dict(full_rec, params={'loading': 0.4}), 'B1')
check('none without one', 'build' in e0, False)
check('a merged entry takes the incoming\'s, built from the whole record', merge_index_entry(e0, e1)['build'], e1['build'])
check('and drops a stored one the incoming record no longer has', 'build' in merge_index_entry(e1, e0), False)
check('a first entry keeps its own', merge_index_entry(None, e1)['build'], e1['build'])
check('the merge doesn\'t share the incoming\'s copy', [merge_index_entry(None, e1)['build'] is e1['build'],
                                                       merge_index_entry(e0, e1)['build'] is e1['build']], [False, False])

# ═════════════════════════════════════════════════════════════════════
#  The mocked store, as test_owners has it
# ═════════════════════════════════════════════════════════════════════
BINS, INDEX = {}, {}


def mock(url, method='GET', body=None, extra_headers=None):
    global INDEX
    if method == 'POST':
        bid = f'BNEW{len(BINS) + 1}'
        BINS[bid] = copy.deepcopy(body)
        return {'metadata': {'id': bid}}
    if method == 'PUT':
        for b in list(BINS):
            if url.endswith('/' + b):
                BINS[b] = copy.deepcopy(body)
                return {'record': body}
        INDEX = copy.deepcopy(body)
        return {'record': body}
    if method == 'DELETE':
        return {}
    for b in BINS:
        if f'/{b}/' in url or url.endswith('/' + b):
            return {'record': copy.deepcopy(BINS[b])}
    if url.endswith('/latest') and not url[:-len('/latest')].endswith('IDX'):
        raise RuntimeError('404 bin not found')
    return {'record': copy.deepcopy(INDEX)}


jsonbin._request = mock


def store(*records):
    global BINS, INDEX
    BINS = {}
    INDEX = {'schema': 2, 'runs': []}
    for i, rec_ in enumerate(records, start=1):
        BINS[f'B{i}'] = copy.deepcopy(rec_)
        INDEX['runs'].append(build_index_entry(rec_, f'B{i}'))
    jsonbin._block_cache.clear()
    viewstore.clear_cache()


def output(name):
    d = TMP / name / '_plot_data'
    d.mkdir(parents=True, exist_ok=True)
    sc = {'plot_type': 'polcurve', 'data': {'axes': [{'texts': [{'text': 'OCV = 0.95 V'}], 'axhlines': [],
                                                      'axvlines': [], 'lines': []}]}}
    (d / f'polcurve_{name}_G_PolarizationCurve_80.3Cell-95RH_0.2WH2.json').write_text(json.dumps(sc))
    return d.parent


def push(name, script, form, sample='261221_BX7-S2'):
    return jsonbin.push_job_metrics(job_id='j-' + name, sample_name=sample, script=script, output_dir=output(name),
                                    input_files=[f'{name}.csv'], params=portal._settings_of(script, form))


print("the push keeps it in the entry")
store()
p1 = push('b4', FULL, FORM)
check('a run with a build is stored', p1['pushed'], True)
ent = INDEX['runs'][0]
check('its entry carries the build, from that run', (ent['build']['values']['anode_type'], ent['build']['script'],
                                                     ent['build']['values']['loading']), ('GDL-C230', FULL, 0.2))
at1 = ent['build']['at']
p2 = push('b5', FULL, {'loading': '0.4', 'geo_area': '5'})
ent = INDEX['runs'][0]
check('a second run with only a loading: one entry, the build kept, its loading too',
      (len(INDEX['runs']), ent['build']['values']['cathode_type'], ent['build']['values']['loading'], ent['build']['at']),
      (1, 'GDE-P40', 0.2, at1))
p3 = push('b6', FULL, dict(FORM, membrane='BM-12', membrane_lot=''))
ent = INDEX['runs'][0]
check('a run with the membrane changed: the membrane whole from it, the rest as it was',
      ('membrane_lot' in ent['build']['values'], ent['build']['values']['membrane'],
       ent['build']['values']['anode_type'], ent['build']['values']['loading']),
      (False, 'BM-12', 'GDL-C230', 0.2))
check('the record keeps every run\'s settings', [j['params'].get('membrane') for j in record_jobs(BINS[p1['bin_id']])],
      ['BM-15R', None, 'BM-12'])
p4 = push('b7', FULL, {'loading': '0.2'}, sample='261221_BX7-S9')
check('a sample with no build: no build in its entry',
      'build' in next(e for e in INDEX['runs'] if e['sample_name'] == '261221_BX7-S9'), False)
listed = viewstore.list_runs(force=True)['runs']
check('the run list carries it to the page, as the entry has it',
      sorted((e['sample_name'], e.get('build') == next(x.get('build') for x in INDEX['runs']
                                                       if x['sample_name'] == e['sample_name'])) for e in listed),
      [('261221_BX7-S2', True), ('261221_BX7-S9', True)])
check('…one with, one without', sorted((e['sample_name'], 'build' in e) for e in listed),
      [('261221_BX7-S2', True), ('261221_BX7-S9', False)])

# ═════════════════════════════════════════════════════════════════════
print("the settings a new analysis is filled from")


def merged(*runs):
    out = None
    for x in runs:
        out = merge_detail_record(out, x)
    return out


def run(job_id, ts, script, params):
    return {'schema': 2, 'job_id': job_id, 'sample_name': 'S', 'script': script, 'timestamp': ts,
            'input_files': [f'{job_id}.csv'], 'metrics': {'polcurve': {f'polcurve_{job_id}': {
                'conditions': {'step': 'b4'}, 'values': {}}}}, 'summary': [], 'params': dict(params)}


two = merged(run('j1', '2026-12-18T10:00:00Z', FCD, {'membrane': 'BM-15R', 'cathode_type': 'GDE-P40', 'loading': 0.4}),
             run('j2', '2026-12-19T10:00:00Z', ELXP, {'T_C': 80.0}))
f = owners.settings_for(two, ELXD, SCRIPT_PARAMS, menu=SCRIPT_MENU)['fields']
check('another script\'s form gets the sample\'s build, as it gets its area',
      ({k: (f[k]['status'], f[k].get('value')) for k in ('membrane', 'cathode_type', 'loading')}, f['anode_type']['status']),
      ({'membrane': ('run', 'BM-15R'), 'cathode_type': ('run', 'GDE-P40'), 'loading': ('run', 0.4)}, 'not_recorded'))
check('…and every field of its form is accounted for', sorted(f), sorted(k for k in keys(ELXD) if k not in
                                                                         ('sample_name', 'image_format', 'stand')))

# ═════════════════════════════════════════════════════════════════════
print("Admin's merge of duplicates")
a = run('ja', '2026-12-18T10:00:00Z', FCD, {'membrane': 'BM-15R', 'anode_type': 'GDL-C230', 'anode_layer': 'GDL'})
a['sample_name'] = '261221_BX7-S2'
b = run('jb', '2026-12-19T10:00:00Z', FULL, {'cathode_type': 'GDE-P40', 'cathode_layer': 'GDE', 'loading': 0.2})
b['sample_name'] = '261221_BX7-S2 '
store(a, b)
check('before: each entry describes its own runs', [sorted(e['build']['values']) for e in INDEX['runs']],
      [['anode_layer', 'anode_type', 'membrane'], ['cathode_layer', 'cathode_type', 'loading']])
done = admin.merge_duplicate_group(['B1', 'B2'], '261221_BX7-S2', apply=True)
check('merged', (done['applied'], len(INDEX['runs'])), (True, 1))
check('the merged entry\'s build is the merged record\'s: both parts, from the newer run',
      INDEX['runs'][0]['build'], {'at': '2026-12-19T10:00:00Z', 'script': FULL, 'values': {
          'membrane': 'BM-15R', 'anode_layer': 'GDL', 'anode_type': 'GDL-C230', 'cathode_layer': 'GDE',
          'cathode_type': 'GDE-P40', 'loading': 0.2}})
c = run('jc', '2026-12-19T11:00:00Z', FULL, {'loading': 0.2})
c['sample_name'] = '261221_BX7-S3'
d = run('jd', '2026-12-19T12:00:00Z', FULL, {'geo_area': 5.0})
d['sample_name'] = '261221_BX7-S3 '
store(c, d)
admin.merge_duplicate_group(['B1', 'B2'], '261221_BX7-S3', apply=True)
check('two without one: none after', 'build' in INDEX['runs'][0], False)

# The command-line merges (find_duplicates, migrate_samples) give it as Admin's does: the older of two entries holds
# the build, the newer none.
import contextlib                                                      # noqa: E402
import io                                                              # noqa: E402
import runpy                                                           # noqa: E402

ROW = {'Label': 'b4', 'Analysis': 'polcurve', 'step': 'b4', 'OCV': 0.951, 'V_at_1Acm2': 0.661}


def same_run(name, job_id, ts, params):
    return dict(run(job_id, ts, FULL, params), sample_name=name, input_files=['b4_pol.csv'], summary=[dict(ROW)])


def cli(script, *args):
    saved = sys.argv, os.getcwd()
    sys.argv = [script, *args]
    os.chdir(TMP)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                runpy.run_path(str(Path(__file__).resolve().parent / script), run_name='__main__')
                return 0
            except SystemExit as e:
                return e.code
    finally:
        sys.argv = saved[0]
        os.chdir(saved[1])


for script, other, args in (('find_duplicates.py', '261221_BX7_S2', ('--apply', '--group', '1', '--keep-name', '261221_BX7-S2')),
                            ('migrate_samples.py', '261221_BX7-S2', ('--apply',))):
    store(same_run('261221_BX7-S2', 'ja', '2026-12-18T10:00:00Z', {'membrane': 'BM-15R', 'anode_type': 'GDL-C230',
                                                                     'anode_layer': 'GDL', 'loading': 0.2}),
          same_run(other, 'jb', '2026-12-19T10:00:00Z', {'loading': 0.2}))
    code = cli(script, *args)
    check(f'{script}: one entry, with the merged record\'s build', (code, [(e['sample_name'], e.get('build')) for e in INDEX['runs']]),
          (0, [('261221_BX7-S2', {'at': '2026-12-18T10:00:00Z', 'script': FULL, 'values': {
              'membrane': 'BM-15R', 'anode_layer': 'GDL', 'anode_type': 'GDL-C230', 'loading': 0.2}})]))

# ═════════════════════════════════════════════════════════════════════
print("records stored before: no build")
for name in ('fc_eras_store.json', 'elx_eras_store.json'):
    fx = json.loads((Path(__file__).parent / 'fixtures' / name).read_text())
    built = [k for k, r in fx['records'].items() if 'build' in build_index_entry(r, k)]
    check(f'{name}: no entry gains a build', built, [])

print(f"\n{_passed} passed, {_failed} failed")
sys.exit(1 if _failed else 0)
