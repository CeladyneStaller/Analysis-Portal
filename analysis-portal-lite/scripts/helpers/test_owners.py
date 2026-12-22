"""
Tests for who analysed a sample, who claimed it, and the settings the Analysis form is filled from (December 2026):
record.py ("Who analysed a sample"), jsonbin.note_person and the push, owners.py, admin.list_claims and
remove_claims, and the routes. JSONBin is mocked; every name and number is invented.

Run:  PYTHONPATH=. python3 scripts/helpers/test_owners.py
"""

import copy
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
TMP = Path(tempfile.mkdtemp(prefix='owners-'))
os.environ.update(JSONBIN_API_KEY='k', JSONBIN_COLLECTION_ID='c',
                  JSONBIN_INDEX_BIN_ID='IDX', ADMIN_CODE='code',
                  JOBS_DIR=str(TMP / 'jobs'), MPLBACKEND='Agg')

from scripts import SCRIPT_MENU, SCRIPT_PARAMS                      # noqa: E402
from scripts.helpers import admin, jsonbin, owners, viewstore       # noqa: E402
from scripts.helpers.record import (                                 # noqa: E402
    BUILD_KEYS, build_detail_record, build_index_entry, clean_claims, is_claimable, job_entry,
    merge_detail_record, merge_index_entry, person_email, person_name, record_analysts,
    record_jobs, union_claims,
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


def check_true(name, cond, detail=''):
    global _passed, _failed
    if cond:
        _passed += 1
    else:
        _failed += 1
        print(f"  FAIL {name} {detail}")


def refuses(name, fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError as e:
        check_true(name, True)
        return str(e)
    check(name, 'accepted', 'refused')
    return ''


ALEX, PARK = 'alex.kim@example.com', 'j.park@example.com'
TODAY = datetime.now(timezone.utc).date().isoformat()

# ═════════════════════════════════════════════════════════════════════
print("who: emails and names as kept")
check('an email trimmed, in lower case', person_email('  Alex.Kim@Example.com '), ALEX)
check('not an email: nothing',
      [person_email(x) for x in (None, 3, '', 'alex', 'a b@x.co', 'x' * 330 + '@x.co')], [''] * 6)
check('a name on one line', person_name('  Alex \n  Kim '), 'Alex Kim')
check('a name cut to 80', len(person_name('n' * 200)), 80)
check('not a name: nothing', [person_name(x) for x in (None, 4, ['a'])], ['', '', ''])

OUT = TMP / 'empty-out'
(OUT / '_plot_data').mkdir(parents=True)
r = build_detail_record(job_id='j1', sample_name='S', script='Fuel Cell Full Analysis',
                        timestamp='2027-01-08T10:00:00Z', input_files=['a.csv'], output_dir=OUT,
                        by=' Alex.Kim@Example.com', by_name=' Alex  Kim ')
check('a run keeps who analysed it', (r.get('by'), r.get('by_name')), (ALEX, 'Alex Kim'))
r0 = build_detail_record(job_id='j0', sample_name='S', script='Fuel Cell Full Analysis',
                         timestamp='2027-01-08T10:00:00Z', input_files=['a.csv'], output_dir=OUT)
check('a run without a sign-in keeps no one', ('by' in r0, 'by_name' in r0), (False, False))
r9 = build_detail_record(job_id='j9', sample_name='S', script='Fuel Cell Full Analysis',
                         timestamp='2027-01-08T10:00:00Z', input_files=['a.csv'], output_dir=OUT,
                         by='nobody', by_name='No One')
check('nor one whose email is not one (nor their name)', ('by' in r9, 'by_name' in r9), (False, False))
j = job_entry(r)
check('its job entry: the script, and who', (j['script'], j['by'], j['by_name']),
      ('Fuel Cell Full Analysis', ALEX, 'Alex Kim'))
check('a job entry of a run with no one names no one', ('by' in job_entry(r0), 'by_name' in job_entry(r0)),
      (False, False))


def run(job, ts, by=None, name=None, script='Fuel Cell Full Analysis', params=None, rows=None, claims=None):
    out = {'schema': 2, 'job_id': job, 'sample_name': 'S', 'script': script, 'timestamp': ts,
           'input_files': [f'{job}.csv'], 'metrics': {'polcurve': {f'polcurve_{job}': {
               'conditions': {'step': 'b4'}, 'values': {}}}},
           'summary': list(rows or [])}
    if by:
        out['by'] = by
    if name:
        out['by_name'] = name
    if params:
        out['params'] = dict(params)
    if claims:
        out['claims'] = claims
    return out


m1 = merge_detail_record(None, run('j1', '2026-11-24T10:00:00Z'))
m2 = merge_detail_record(m1, run('j2', '2027-01-08T10:00:00Z', ALEX, 'Alex Kim'))
check('a merge keeps who analysed each run in its entry, and no one at the top',
      ([j.get('by') for j in m2['jobs']], [j.get('by_name') for j in m2['jobs']], 'by' in m2, 'by_name' in m2),
      ([None, ALEX], [None, 'Alex Kim'], False, False))
m3 = merge_detail_record(m2, run('j3', '2027-01-09T10:00:00Z', PARK, 'J. Park'))
m4 = merge_detail_record(m3, run('j4', '2027-01-10T10:00:00Z', ALEX, 'Alex Kim'))
check('who analysed it, each once, by their latest run', record_analysts(m4), [PARK, ALEX])
shuffled = dict(m4, jobs=[m4['jobs'][1], m4['jobs'][3], m4['jobs'][2], m4['jobs'][0]])
check('by their runs\' times, whatever the order they are kept in', record_analysts(shuffled), [PARK, ALEX])
check('none for a sample stored before', record_analysts(m1), [])
check('a stored record merged into nothing keeps who analysed it',
      [j.get('by') for j in merge_detail_record(None, run('j5', '2027-01-08T10:00:00Z', ALEX))['jobs']], [ALEX])

print("claims")
check('claims as kept: an email each, once, with its date',
      clean_claims([{'e': 'Alex.Kim@example.com', 'at': '2027-01-12T09:00:00Z'}, {'e': ALEX, 'at': '2027-02-01'},
                    {'e': 'nope'}, 'x', {'e': PARK, 'at': 5}]),
      [{'e': ALEX, 'at': '2027-01-12'}, {'e': PARK, 'at': ''}])
check('not a list: none', clean_claims({'e': ALEX}), [])
check('both sides\' claims, the earlier kept',
      union_claims([{'e': ALEX, 'at': '2027-01-12'}], [{'e': ALEX, 'at': '2027-03-01'}, {'e': PARK, 'at': '2027-01-09'}]),
      [{'e': ALEX, 'at': '2027-01-12'}, {'e': PARK, 'at': '2027-01-09'}])
c1 = merge_detail_record(run('a', '2026-11-20T10:00:00Z', claims=[{'e': ALEX, 'at': '2027-01-12'}]),
                         run('b', '2026-11-21T10:00:00Z', claims=[{'e': PARK, 'at': '2027-01-09'}]))
check('a merge of two claimed records keeps both claims', [c['e'] for c in c1['claims']], [ALEX, PARK])
c2 = merge_detail_record(run('a', '2026-11-20T10:00:00Z', claims=[{'e': ALEX, 'at': '2027-01-12'}]),
                         run('b', '2027-01-21T10:00:00Z', by=PARK))
check('a push to a claimed sample keeps the claim', c2['claims'], [{'e': ALEX, 'at': '2027-01-12'}])
check('a merge with no claims keeps none',
      'claims' in merge_detail_record(run('a', '2026-11-20T10:00:00Z'), run('b', '2026-11-21T10:00:00Z')), False)

print("index entries")
e = build_index_entry(m4, 'B1')
check('an entry lists who analysed it', e.get('by'), [PARK, ALEX])
check('and none for a sample stored before', 'by' in build_index_entry(m1, 'B1'), False)
ec = build_index_entry(c1, 'B2')
check('an entry carries its claims', ec.get('claims'), [{'e': ALEX, 'at': '2027-01-12'}, {'e': PARK, 'at': '2027-01-09'}])
mi = merge_index_entry({'sample_name': 'S', 'by': [ALEX, 'Bad Email'], 'claims': [{'e': PARK, 'at': '2027-01-09'}]},
                       {'sample_name': 'S', 'by': [PARK, ALEX]})
check('a merged entry: who, the incoming order last; the claims kept', (mi['by'], mi['claims']),
      ([PARK, ALEX], [{'e': PARK, 'at': '2027-01-09'}]))
mi2 = merge_index_entry({'sample_name': 'S', 'by': [ALEX]}, {'sample_name': 'S', 'claims': [{'e': PARK, 'at': 'x'}]})
check('an incoming entry with no one keeps the stored ones', (mi2['by'], mi2['claims']), ([ALEX], [{'e': PARK, 'at': 'x'}]))
mi3 = merge_index_entry({'sample_name': 'S', 'by': ['bad']}, {'sample_name': 'S'})
check('nothing left: the keys go', ('by' in mi3, 'claims' in mi3), (False, False))
check('claimable: nobody recorded or claiming',
      [is_claimable(x) for x in ({}, {'by': [ALEX]}, {'claims': [{'e': PARK}]}, {'by': ['bad'], 'claims': [{'e': 'x'}]})],
      [True, False, False, True])

print("the index names people")
ix = {'runs': []}
jsonbin.note_person(ix, ' Alex.Kim@Example.com', 'Alex Kim')
jsonbin.note_person(ix, PARK, '')
jsonbin.note_person(ix, ALEX, '')
jsonbin.note_person(ix, 'nope', 'No One')
check('by email; a name kept when none is given; not an email: nothing', ix['people'], {ALEX: 'Alex Kim', PARK: ''})
jsonbin.note_person(ix, PARK, 'J. Park')
check('a name given later is kept', ix['people'][PARK], 'J. Park')
ix2 = {'runs': [], 'people': 'garbage'}
jsonbin.note_person(ix2, ALEX, 'Alex Kim')
check('a people that is not a map is replaced', ix2['people'], {ALEX: 'Alex Kim'})


# ═════════════════════════════════════════════════════════════════════
#  The mocked store
# ═════════════════════════════════════════════════════════════════════
BINS, INDEX, WRITES = {}, {}, []
FAIL_PUT = set()


def mock(url, method='GET', body=None, extra_headers=None):
    global INDEX
    if method == 'POST':
        bid = f'BNEW{len(BINS) + 1}'
        BINS[bid] = copy.deepcopy(body)
        return {'metadata': {'id': bid}}
    if method == 'PUT':
        for b in list(BINS):
            if url.endswith('/' + b):
                if b in FAIL_PUT:
                    raise RuntimeError('simulated write failure')
                BINS[b] = copy.deepcopy(body)
                WRITES.append(b)
                return {'record': body}
        if 'IDX' in FAIL_PUT:
            raise RuntimeError('simulated index write failure')
        INDEX = copy.deepcopy(body)
        WRITES.append('IDX')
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


def store(*records, people=None):
    """Put records in bins B1.. and their entries in the index."""
    global BINS, INDEX
    BINS, WRITES[:] = {}, []
    FAIL_PUT.clear()
    INDEX = {'schema': 2, 'runs': []}
    if people:
        INDEX['people'] = dict(people)
    for i, rec_ in enumerate(records, start=1):
        bid = f'B{i}'
        BINS[bid] = copy.deepcopy(rec_)
        INDEX['runs'].append(build_index_entry(rec_, bid))
    jsonbin._block_cache.clear()
    viewstore.clear_cache()


print("the push keeps who analysed it")


def push_output(root, plots):
    d = Path(root) / '_plot_data'
    d.mkdir(parents=True, exist_ok=True)
    for name, pt, txt in plots:
        sc = {'plot_type': pt, 'data': {'axes': [{'texts': [{'text': txt}] if txt else [],
                                                 'axhlines': [], 'axvlines': [], 'lines': []}]}}
        (d / f'{name}.json').write_text(json.dumps(sc))
    return Path(root)


PC = lambda st: (f'polcurve_{st}_G_PolarizationCurve_80.3Cell-95RH_0.2WH2', 'polcurve', 'OCV = 0.95 V')
store()
o1 = push_output(TMP / 'p1', [PC('b4')])
p1 = jsonbin.push_job_metrics(job_id='jp1', sample_name='270108_CT9-S1-BOL', script='Fuel Cell Full Analysis',
                              output_dir=o1, input_files=['a.csv'], by=ALEX, by_name='Alex Kim',
                              params={'geo_area': 25.0})
check_true('a push with who analysed it is stored', p1['pushed'], p1.get('reason'))
bid = p1['bin_id']
check('the record names them, the index entry lists them, the index names them',
      (record_jobs(BINS[bid])[0].get('by'), BINS[bid].get('by_name'), INDEX['runs'][0].get('by'), INDEX.get('people')),
      (ALEX, 'Alex Kim', [ALEX], {ALEX: 'Alex Kim'}))
o2 = push_output(TMP / 'p2', [PC('b5')])
p2 = jsonbin.push_job_metrics(job_id='jp2', sample_name='270108_CT9-S1-BOL', script='Fuel Cell Full Analysis',
                              output_dir=o2, input_files=['b.csv'], by=PARK, by_name='J. Park')
check('a second person on the same sample: both, by their latest run; both named',
      ([j.get('by') for j in BINS[bid]['jobs']], INDEX['runs'][0].get('by'), sorted(INDEX['people'])),
      ([ALEX, PARK], [ALEX, PARK], [ALEX, PARK]))
o3 = push_output(TMP / 'p3', [PC('b6')])
p3 = jsonbin.push_job_metrics(job_id='jp3', sample_name='270108_CT9-S1-BOL', script='Fuel Cell Full Analysis',
                              output_dir=o3, input_files=['c.csv'])
check('a push without a sign-in adds no one and leaves the names',
      (INDEX['runs'][0].get('by'), INDEX['people']), ([ALEX, PARK], {ALEX: 'Alex Kim', PARK: 'J. Park'}))
check('and no one is left at the record\'s top', ('by' in BINS[bid], 'by_name' in BINS[bid]), (False, False))


# ═════════════════════════════════════════════════════════════════════
print("settings: from runs")
FULL, FCD, ELXP, ELXD, ECSA = ('Fuel Cell Full Analysis', 'FC Durability', 'Electrolyzer Pol Curve',
                               'Electrolyzer Durability', 'Fuel Cell ECSA')


def stored(*runs):
    rec_ = None
    for x in runs:
        rec_ = merge_detail_record(rec_, x)
    return rec_


def fields(rec_, script, **kw):
    return owners.settings_for(rec_, script, SCRIPT_PARAMS, menu=SCRIPT_MENU, **kw)['fields']


new = stored(run('j1', '2027-01-08T10:00:00Z', ALEX, 'Alex Kim', FULL,
                 {'geo_area': 25.0, 'loading': 0.25, 'interval_s': 60.0}))
f = fields(new, FULL)
# The cell build (December 2026) is on the form too: a run that didn't record one leaves it not recorded.
NO_BUILD = {k: ('not_recorded', None) for k in BUILD_KEYS if k != 'loading'}
check('a run kept its settings: each from it', {k: (v['status'], v.get('value')) for k, v in f.items()},
      dict(NO_BUILD, geo_area=('run', 25.0), loading=('run', 0.25), interval_s=('run', 60.0)))
check('with when and which script', (f['geo_area']['at'], f['geo_area']['script']), ('2027-01-08T10:00:00Z', FULL))
check('never the name, image format or stand', [k for k in ('sample_name', 'image_format', 'stand') if k in f], [])
f = fields(new, FCD)
check('another script\'s form: the sample\'s properties carry over, its own settings don\'t',
      (f['geo_area']['value'], f['loading']['value'], f['ocv_threshold']['status'], f['hold_min_h']['status']),
      (25.0, 0.25, 'not_recorded', 'not_recorded'))
check('every durability setting accounted for: its 12, and the build\'s other 13', len(f), 12 + 13)

two = stored(run('j1', '2026-12-22T10:00:00Z', ALEX, 'Alex Kim', FCD,
                 {'geo_area': 5.0, 'loading': 0.4, 'ocv_threshold': 0.65, 'hold_min_h': 3.0}),
             run('j2', '2027-01-08T10:00:00Z', ALEX, 'Alex Kim', FULL,
                 {'geo_area': 25.0, 'interval_s': 30.0}))
f = fields(two, FCD)
check('a property from the latest run that kept it, whatever its script',
      (f['geo_area']['value'], f['geo_area']['script'], f['loading']['value'], f['loading']['script']),
      (25.0, FULL, 0.4, FCD))
check('a setting of the analysis only from a run of the same script',
      (f['ocv_threshold']['value'], f['hold_min_h']['value'], f['settle_min']['status']), (0.65, 3.0, 'not_recorded'))
check('not from another script\'s run with the same key', fields(two, 'FC Activation')['interval_s']['status'],
      'not_recorded')
sel = stored(run('j1', '2027-01-08T10:00:00Z', script=ECSA, params={'cycle': 'last', 'geo_area': 5.0}))
check('a choice is filled as it was made', fields(sel, ECSA)['cycle'], {'status': 'run', 'value': 'last',
                                                                         'at': '2027-01-08T10:00:00Z', 'script': ECSA})

print("settings: a run's script when it wasn't kept")
st = owners.form_settings(SCRIPT_PARAMS)
check('kept: as kept', owners.run_script({'script': 'X', 'params': {'a': 1}}, '', st), 'X')
check('none kept and no settings: unknown', owners.run_script({}, FULL, st), '')
check('the one form with exactly those settings',
      owners.run_script({'params': {'geo_area': 1, 'loading': 1, 'interval_s': 1}}, '', st, SCRIPT_MENU), FULL)
check('a durability run', owners.run_script({'params': {'geo_area': 1, 'ocv_threshold': 1}}, '', st, SCRIPT_MENU), FCD)
check('several fit: the record\'s own script among the smallest',
      owners.run_script({'params': {'geo_area': 1}}, 'FC Activation', st, SCRIPT_MENU), 'FC Activation')
check('several fit, the record\'s is not among them: by name',
      owners.run_script({'params': {'geo_area': 1}}, FULL, st, SCRIPT_MENU), 'EIS Analysis')
check('several fit and the menu names one: the menu\'s first',
      owners.run_script({'params': {'geo_area': 1}}, FULL, st, ['FC Activation', 'EIS Analysis']), 'FC Activation')
check('several fit, none in the menu: by name, whatever order the forms come in',
      owners.run_script({'params': {'geo_area': 1}}, FULL,
                        {'FC Activation': st['FC Activation'], 'EIS Analysis': st['EIS Analysis']}), 'EIS Analysis')
check('no form fits: unknown', owners.run_script({'params': {'zzz': 1}}, FULL, st), '')
older = {'schema': 2, 'job_id': 'j1', 'sample_name': 'S', 'script': FCD, 'timestamp': '2026-12-09T10:00:00Z',
         'metrics': {}, 'jobs': [{'job_id': 'j1', 'timestamp': '2026-12-09T10:00:00Z',
                                  'params': {'geo_area': 5.0, 'loading': 0.4, 'ocv_threshold': 0.6}}]}
check('so a run stored between the updates still fills its own form', fields(older, FCD)['ocv_threshold']['value'], 0.6)

late = stored(run('j2', '2027-01-09T10:00:00Z', ALEX, 'Alex Kim', FCD, {'geo_area': 5.0, 'ocv_threshold': 0.6}),
              run('j1', '2027-01-08T10:00:00Z', PARK, 'J. Park', FULL, {'geo_area': 5.0, 'interval_s': 30.0}))
got = owners.settings_for(late, FULL, SCRIPT_PARAMS, menu=SCRIPT_MENU)
check('the latest run is the latest by time, with its own script, whichever was stored last',
      (late['script'], got['last']['at'], got['last']['script'], got['last']['by']),
      (FULL, '2027-01-09T10:00:00Z', FCD, ALEX))
plain = stored(run('j1', '2027-01-08T10:00:00Z', script=FULL, params={'geo_area': 5.0}))
got = owners.settings_for(plain, FULL, SCRIPT_PARAMS, people={PARK: 'J. Park'},
                          entry={'bin_id': 'B9', 'claims': [{'e': PARK, 'at': '2027-01-09'}]})
check('a claim the index holds is shown, though the record has none',
      (got['claims'], got['people']), ([{'e': PARK, 'at': '2027-01-09'}], {PARK: 'J. Park'}))

print("settings: read from the results")


def ecsa_row(step, loading, area):
    return {'Analysis': 'ecsa', 'Label': step, 'step': step, 'average_RF': 40.0,
            'loading_mg_cm2': loading, 'geo_area': area}


old = run('jo', '2026-11-24T10:00:00Z', rows=[ecsa_row('b4', 0.25, 25.0), {'Analysis': 'eis', 'geo_area': 25.0}])
f = fields(old, FULL)
check('area and loading from the stored results; the rest not recorded',
      (f['geo_area'], f['loading'], f['interval_s']),
      ({'status': 'results', 'value': 25.0, 'analyses': ['ecsa', 'eis']},
       {'status': 'results', 'value': 0.25, 'analyses': ['ecsa']}, {'status': 'not_recorded'}))
mixed = run('jo', '2026-11-24T10:00:00Z', rows=[ecsa_row('b4', 0.25, 5.0), {'Analysis': 'eis', 'geo_area': 25.0}])
check('results that disagree are not filled', fields(mixed, FULL)['geo_area'],
      {'status': 'disagree', 'values': [5.0, 25.0], 'analyses': ['ecsa', 'eis']})
noisy = run('jo', '2026-11-24T10:00:00Z', rows=[ecsa_row('b4', 0.25000000000001, 25.0), ecsa_row('c4', 0.25, 25.0)])
check('a last-digit difference is one value', fields(noisy, FULL)['loading']['value'], 0.25)
fcd = run('jd', '2026-11-30T10:00:00Z', script=FCD,
          rows=[{'Analysis': 'fc_durability', 'geo_area': 5.0, 'loading': 0.4, 'Hours tested': 300.0}])
f = fields(fcd, FCD)
check('a durability test\'s summary row: its area and loading', (f['geo_area']['value'], f['loading']['value']),
      (5.0, 0.4))
check('a bare `loading` only from a durability row',
      fields(run('jx', '2026-11-30T10:00:00Z', rows=[{'Analysis': 'polcurve', 'loading': 9.0}]), FULL)['loading'],
      {'status': 'not_recorded'})
xo = run('jc', '2026-11-30T10:00:00Z', script='H2 Crossover',
         rows=[{'Analysis': 'crossover', 'geo_area': 5.0, 'membrane_thickness_um': 18.0}])
check('a crossover row\'s membrane thickness', fields(xo, 'H2 Crossover')['membrane_thickness']['value'], 18.0)
newer = stored(old, run('j2', '2027-01-08T10:00:00Z', ALEX, None, FULL, {'geo_area': 5.0}))
check('a run that kept a setting comes before the results', fields(newer, FULL)['geo_area']['value'], 5.0)


def elx(cells, script=ELXP):
    metrics = {'elx_polcurve': {}}
    for step, t, pc, pa in cells:
        metrics['elx_polcurve'][f'elx_pol_{step}'] = {'conditions': {
            'step': step, 'T_C': t, 'P_value': pc, 'P_unit': 'barg', 'P_anode_barg': pa}, 'values': {}}
    return {'schema': 2, 'job_id': 'je', 'sample_name': '261119_EL4-A1', 'script': script,
            'timestamp': '2026-11-19T10:00:00Z', 'metrics': metrics}


f = fields(elx([('a2', 80.0, 3.0, 0.0)]), ELXP)
check('an electrolyzer cell: its ID, temperature and pressures',
      {k: (v['status'], v.get('value')) for k, v in f.items()},
      dict(NO_BUILD, cell_id=('results', 'a2'), geo_area=('not_recorded', None), loading=('not_recorded', None),
           T_C=('results', 80.0), p_cathode_barg=('results', 3.0), p_anode_barg=('results', 0.0),
           eis_ref_voltage=('not_recorded', None)))
f = fields(elx([('a1', 80.0, 3.0, 0.0), ('a2', 70.0, 3.0, 0.0)]), ELXP)
check('two cells: what they disagree on is not filled', (f['cell_id']['status'], f['cell_id']['values'],
                                                          f['T_C']['status'], f['p_cathode_barg']['status']),
      ('disagree', ['a1', 'a2'], 'disagree', 'results'))
check('a cell\'s conditions fill no other form', 'T_C' in fields(elx([('a2', 80.0, 3.0, 0.0)]), ELXD), False)
kpa = elx([('a2', 80.0, 300.0, 0.0)])
kpa['metrics']['elx_polcurve']['elx_pol_a2']['conditions']['P_unit'] = 'kPa'
check('a pressure in another unit is not read as barg', fields(kpa, ELXP)['p_cathode_barg']['status'], 'not_recorded')
check('a fuel-cell bucket\'s conditions are not read as an electrolyzer\'s',
      'T_C' in owners.result_readings({'metrics': {'polcurve': {'p': {'conditions': {'T_C': 80.0}}}}}), False)
eis_too = elx([('a2', 80.0, 3.0, 0.0)])
eis_too['metrics']['elx_eis'] = {'elx_eis_a3': {'conditions': {'step': 'a3'}, 'values': {}}}
check('a cell from any electrolyzer analysis', owners.result_readings(eis_too)['cell_id'],
      {'values': ['a2', 'a3'], 'analyses': ['elx_polcurve', 'elx_eis'], 'text': True})
check('a true/false is no reading', owners.result_readings({'summary': [{'Analysis': 'ecsa', 'geo_area': True}]}), {})
OTHER = dict(SCRIPT_PARAMS, **{'Another Electrolyzer Form': [{'key': 'T_C', 'label': 'Temperature', 'type': 'number'}]})
check('a cell\'s conditions are its own script\'s settings, not another form\'s with the same field',
      owners.settings_for(elx([('a2', 80.0, 3.0, 0.0)]), 'Another Electrolyzer Form', OTHER)['fields'],
      {'T_C': {'status': 'not_recorded'}})

print("settings: the sample around them")
whole = stored(run('j1', '2026-11-24T10:00:00Z', claims=[{'e': PARK, 'at': '2027-01-09'}]),
               run('j2', '2027-01-08T10:00:00Z', ALEX, 'Alex Kim', FULL, {'geo_area': 25.0}))
s = owners.settings_for(whole, FULL, SCRIPT_PARAMS, entry={'bin_id': 'B7', 'sample_name': 'S', 'stand': 'FCTS 3'},
                        people={PARK: 'J. Park'}, menu=SCRIPT_MENU)
check('its key, name, stand, last run, who and claims, everyone named',
      (s['key'], s['name'], s['stand'], s['last'], s['by'], s['claims'], s['people']),
      ('B7', 'S', 'FCTS 3', {'at': '2027-01-08T10:00:00Z', 'script': FULL, 'by': ALEX, 'by_name': 'Alex Kim'},
       [ALEX], [{'e': PARK, 'at': '2027-01-09'}], {ALEX: 'Alex Kim', PARK: 'J. Park'}))
s2 = owners.settings_for(old, FULL, SCRIPT_PARAMS)
check('a sample from before: a last run with no one', (s2['last'], s2['by'], s2['claims'], s2['key']),
      ({'at': '2026-11-24T10:00:00Z', 'script': FULL}, [], [], 'jo'))
check('each run: when, its script, who', s['runs'],
      [{'at': '2026-11-24T10:00:00Z', 'script': FULL, 'by': ''}, {'at': '2027-01-08T10:00:00Z', 'script': FULL, 'by': ALEX}])
check('an unknown form: no fields', owners.settings_for(old, 'No Such', SCRIPT_PARAMS)['fields'], {})


# ═════════════════════════════════════════════════════════════════════
print("claims: This was mine")
S_OLD = run('jA', '2026-11-24T10:00:00Z')
S_OLD['sample_name'] = '261124_CT9-S0-BOL'
S_OLD2 = copy.deepcopy(S_OLD)
S_OLD2['sample_name'] = '261120_CT9-S0-Cond'
S_MINE = run('jB', '2027-01-08T10:00:00Z', ALEX, 'Alex Kim')
S_MINE['sample_name'] = '270108_CT9-S1-BOL'
S_CLAIMED = run('jC', '2026-11-19T10:00:00Z', claims=[{'e': PARK, 'at': '2027-01-09'}])
S_CLAIMED['sample_name'] = '261119_EL4-A1'
store(S_OLD, S_MINE, S_CLAIMED, S_OLD2, people={PARK: 'J. Park'})
out = owners.claim_samples(['B1', 'B2', 'B3', 'nope', 'B1'], 'Alex.Kim@example.com', 'Alex Kim')
check('only a sample nobody is recorded on or has claimed is claimed',
      (out['claimed'], sorted((x['key'], x['reason']) for x in out['refused'])),
      ([{'key': 'B1', 'sample_name': '261124_CT9-S0-BOL'}],
       [('B2', 'the person who analysed it is recorded'), ('B3', 'claimed by J. Park'), ('nope', 'not stored')]))
check('the claim is in the record and the index entry, dated today; the claimer named',
      (BINS['B1'].get('claims'), INDEX['runs'][0].get('claims'), INDEX['people']),
      ([{'e': ALEX, 'at': TODAY}], [{'e': ALEX, 'at': TODAY}], {PARK: 'J. Park', ALEX: 'Alex Kim'}))
check('the other samples are untouched', ('claims' in BINS['B4'], 'claims' in INDEX['runs'][3]), (False, False))
check('one write per record claimed, then the index once', WRITES, ['B1', 'IDX'])
again = owners.claim_samples(['B1'], PARK, 'J. Park')
check('a claimed sample can\'t be claimed again', (again['claimed'], again['refused'][0]['reason']),
      ([], 'claimed by Alex Kim'))
refuses('no one signed in: refused', owners.claim_samples, ['B4'], '', '')
refuses('no samples: refused', owners.claim_samples, [' ', ''], ALEX)
refuses('too many at once: refused', owners.claim_samples, [f'k{i}' for i in range(owners.MAX_CLAIM + 1)], ALEX)
store(S_OLD, S_OLD2)
BINS['B2']['jobs'] = [{'job_id': 'x', 'timestamp': 't', 'by': PARK}]
out = owners.claim_samples(['B1', 'B2'], ALEX, 'Alex Kim')
check('a record that names someone the index doesn\'t yet: refused', [x['key'] for x in out['refused']], ['B2'])
store(S_OLD, S_OLD2)
FAIL_PUT.add('B1')
out = owners.claim_samples(['B1', 'B2'], ALEX, 'Alex Kim')
check('a record that can\'t be written is refused; the rest are claimed, and only they in the index',
      ([x['key'] for x in out['claimed']], out['refused'][0]['key'], out['refused'][0]['reason'].startswith('could not'),
       ['claims' in e for e in INDEX['runs']]),
      (['B2'], 'B1', True, [False, True]))
store(S_OLD)


def rename_under_lock(names):
    # A rename that took the sample's lock first: its record and its entry are renamed when the claim gets it.
    BINS['B1']['sample_name'] = INDEX['runs'][0]['sample_name'] = 'renamed'
    return real_locked(names)


real_locked = admin._samples_locked
admin._samples_locked = rename_under_lock
try:
    out = owners.claim_samples(['B1'], ALEX)
finally:
    admin._samples_locked = real_locked
check('a sample renamed while the claim waited is refused, to be tried again, and nothing written',
      (out['claimed'], out['refused'][0]['reason'], 'claims' in BINS['B1'], WRITES), ([], 'renamed meanwhile: try again', False, []))
store(S_OLD, people={PARK: 'J. Park'})


def claimed_meanwhile(names):
    # Another claim that took the lock first: its record is written, its index write still to come.
    BINS['B1']['claims'] = [{'e': PARK, 'at': '2027-01-09'}]
    return real_locked(names)


admin._samples_locked = claimed_meanwhile
try:
    out = owners.claim_samples(['B1'], ALEX)
finally:
    admin._samples_locked = real_locked
check('a sample claimed by someone else while the claim waited is refused; the index learns of their claim',
      (out['claimed'], out['refused'][0]['reason'], BINS['B1']['claims'], INDEX['runs'][0].get('claims')),
      ([], 'claimed by J. Park', [{'e': PARK, 'at': '2027-01-09'}], [{'e': PARK, 'at': '2027-01-09'}]))

store(S_OLD, people={PARK: 'J. Park'})


def completed_meanwhile(names):
    # Another claim that took the lock first and finished: its record and its index entry both hold it.
    BINS['B1']['claims'] = INDEX['runs'][0]['claims'] = [{'e': PARK, 'at': '2027-01-09'}]
    return real_locked(names)


admin._samples_locked = completed_meanwhile
try:
    out = owners.claim_samples(['B1'], ALEX)
finally:
    admin._samples_locked = real_locked
check('a claim that finished meanwhile: refused, and the index, which has it, not written again',
      (out['claimed'], out['refused'][0]['reason'], WRITES), ([], 'claimed by J. Park', []))

print("claims: one sample's lock at a time")
store(S_OLD, S_OLD2)
seen = []
real_update = jsonbin.update_detail_bin


def watch_update(bin_id, rec_, **kw):
    mine_ = jsonbin._sample_lock(rec_['sample_name'])
    held = not mine_.acquire(blocking=False)
    if not held:
        mine_.release()
    other = '261120_CT9-S0-Cond' if rec_['sample_name'] == '261124_CT9-S0-BOL' else '261124_CT9-S0-BOL'
    lk = jsonbin._sample_lock(other)
    free = lk.acquire(blocking=False)
    if free:
        lk.release()
    seen.append((rec_['sample_name'], held, free))
    return real_update(bin_id, rec_, **kw)


jsonbin.update_detail_bin = watch_update
try:
    out = owners.claim_samples(['B1', 'B2'], ALEX, 'Alex Kim')
finally:
    jsonbin.update_detail_bin = real_update
check('each record written under its own sample\'s lock, the other sample\'s free for a push',
      seen, [('261124_CT9-S0-BOL', True, True), ('261120_CT9-S0-Cond', True, True)])
check('both claimed: each record, then its index entry', ([x['key'] for x in out['claimed']], WRITES),
      (['B1', 'B2'], ['B1', 'IDX', 'B2', 'IDX']))
store(S_OLD)
seen_idx = []
real_write = jsonbin._write_index


def watch_index(index_):
    lk = jsonbin._sample_lock('261124_CT9-S0-BOL')
    held = not lk.acquire(blocking=False)
    if not held:
        lk.release()
    seen_idx.append(held)
    return real_write(index_)


jsonbin._write_index = watch_index
try:
    owners.claim_samples(['B1'], ALEX, 'Alex Kim')
finally:
    jsonbin._write_index = real_write
check('the index entry takes the claim while the sample\'s lock is held: an admin taking it back waits for both',
      seen_idx, [True])
store(S_OLD, S_OLD2)
owners.claim_samples(['B1', 'B2'], ALEX, 'Alex Kim')
WRITES.clear()
out = owners.claim_samples(['B1'], ALEX, 'Alex Kim')
check('claimed again by the same person: theirs already, nothing written', (out['claimed'], out['refused'], WRITES),
      ([{'key': 'B1', 'sample_name': '261124_CT9-S0-BOL'}], [], []))

print("claims: an index that couldn't be written")
store(S_OLD, S_OLD2)
FAIL_PUT.add('IDX')
out = owners.claim_samples(['B1', 'B2'], ALEX, 'Alex Kim')
check('the records are claimed, the index isn\'t, and the answer says so',
      ([x['key'] for x in out['claimed']], out.get('index_error', '').startswith('RuntimeError'),
       [BINS[b].get('claims') for b in ('B1', 'B2')], ['claims' in e for e in INDEX['runs']]),
      (['B1', 'B2'], True, [[{'e': ALEX, 'at': TODAY}]] * 2, [False, False]))
FAIL_PUT.discard('IDX')
WRITES.clear()
out = owners.claim_samples(['B1', 'B2'], ALEX, 'Alex Kim')
check('claiming them again finishes it: the index catches up, no record is written again',
      ([x['key'] for x in out['claimed']], 'index_error' in out, [e.get('claims') for e in INDEX['runs']],
       INDEX['people'], WRITES),
      (['B1', 'B2'], False, [[{'e': ALEX, 'at': TODAY}]] * 2, {ALEX: 'Alex Kim'}, ['IDX', 'IDX']))
store(S_OLD)
FAIL_PUT.add('IDX')
owners.claim_samples(['B1'], ALEX, 'Alex Kim')
FAIL_PUT.discard('IDX')
out = owners.claim_samples(['B1'], PARK, 'J. Park')
check('someone else meanwhile: refused by the record, and the index catches up with it, naming no one new',
      (out['claimed'], out['refused'][0]['reason'], INDEX['runs'][0].get('claims'), INDEX.get('people')),
      ([], f'claimed by {ALEX}', [{'e': ALEX, 'at': TODAY}], None))
store(S_OLD, S_OLD2)


def deleted_meanwhile(names):
    # A delete that took the lock first, leaving the bin in place.
    if '261124_CT9-S0-BOL' in list(names):
        INDEX['runs'] = [e for e in INDEX['runs'] if e['sample_name'] != '261124_CT9-S0-BOL']
    return real_locked(names)


admin._samples_locked = deleted_meanwhile
try:
    out = owners.claim_samples(['B1', 'B2'], ALEX, 'Alex Kim')
finally:
    admin._samples_locked = real_locked
check('a sample deleted while it was claimed: refused, the others claimed',
      ([x['key'] for x in out['claimed']], [(x['key'], x['reason']) for x in out['refused']]),
      (['B2'], [('B1', 'deleted or merged meanwhile')]))

print("a merge that prefers the older member")
pk = run('jP', '2027-01-05T10:00:00Z', PARK, 'J. Park')
pk['sample_name'] = 'X-1'
ak = run('jK', '2027-01-09T10:00:00Z', ALEX, 'Alex Kim')
ak['sample_name'] = 'X-2'
store(pk, ak)
plan = admin._plan_group({'n': 1, 'keys': ['B1', 'B2'], 'keep_name': 'X-1', 'new_name': False, 'prefer': 'B1'},
                         {e['bin_id']: e for e in INDEX['runs']}, {b: copy.deepcopy(BINS[b]) for b in ('B1', 'B2')})
check('still lists who analysed it by their latest run, not by the order merged', plan['_entry']['by'], [PARK, ALEX])
ghost = dict(INDEX['runs'][0], by=['old@example.com'])
plan = admin._plan_group({'n': 1, 'keys': ['B1', 'B2'], 'keep_name': 'X-1', 'new_name': False, 'prefer': 'B1'},
                         {'B1': ghost, 'B2': INDEX['runs'][1]}, {b: copy.deepcopy(BINS[b]) for b in ('B1', 'B2')})
check('and keeps anyone an entry named that no run does, first', plan['_entry']['by'], ['old@example.com', PARK, ALEX])

print("the settings read: the name the index has")
store(S_OLD)
e1, r1 = viewstore.fetch_record_light('B1')
BINS['B1']['sample_name'] = INDEX['runs'][0]['sample_name'] = 'renamed outside'
viewstore.forget_index()
e2, r2 = viewstore.fetch_record_light('B1')
check('a sample renamed outside the portal is read again, though its timestamp didn\'t move',
      (r1['sample_name'], r2['sample_name']), ('261124_CT9-S0-BOL', 'renamed outside'))
check('and its settings take the index\'s name over the record\'s',
      owners.settings_for(dict(r1), FULL, SCRIPT_PARAMS, entry=e2)['name'], 'renamed outside')
viewstore.clear_cache()
check('clearing the views forgets the records read light too', len(viewstore._light_cache), 0)

print("a claimed sample pushed again keeps its claim")
store(S_OLD)
owners.claim_samples(['B1'], ALEX, 'Alex Kim')
o4 = push_output(TMP / 'p4', [PC('b9')])
p4 = jsonbin.push_job_metrics(job_id='jp4', sample_name='261124_CT9-S0-BOL', script=FULL, output_dir=o4,
                              input_files=['d.csv'], by=PARK, by_name='J. Park')
check_true('pushed', p4['pushed'], p4.get('reason'))
check('the claim stays in the record and the entry, beside who ran the new run',
      (BINS['B1'].get('claims'), INDEX['runs'][0].get('claims'), INDEX['runs'][0].get('by')),
      ([{'e': ALEX, 'at': TODAY}], [{'e': ALEX, 'at': TODAY}], [PARK]))


# ═════════════════════════════════════════════════════════════════════
print("admin: the claims, and taking them back")
two_claims = copy.deepcopy(S_OLD2)
two_claims['claims'] = [{'e': ALEX, 'at': '2027-01-12'}, {'e': PARK, 'at': '2027-01-13'}]
store(S_CLAIMED, two_claims, S_MINE, people={PARK: 'J. Park', ALEX: 'Alex Kim'})
lc = admin.list_claims()
check('every claim, newest first, with names',
      [(x['key'], x['e'], x['name'], x['at']) for x in lc['claims']],
      [('B2', PARK, 'J. Park', '2027-01-13'), ('B2', ALEX, 'Alex Kim', '2027-01-12'), ('B1', PARK, 'J. Park', '2027-01-09')])
check('counted', lc['total'], 3)
pv = admin.remove_claims([{'key': 'B2', 'e': 'Alex.Kim@example.com'}])
check('a preview writes nothing', (pv['applied'], pv['total'], WRITES), (False, 1, []))
ap = admin.remove_claims([{'key': 'B2', 'e': ALEX}, {'key': 'B2', 'e': ALEX}], apply=True)
check('applied: a backup first, then the record and the index; the other claim stays',
      (ap['applied'], bool(ap.get('backup')), BINS['B2'].get('claims'), INDEX['runs'][1].get('claims'), WRITES),
      (True, True, [{'e': PARK, 'at': '2027-01-13'}], [{'e': PARK, 'at': '2027-01-13'}], ['B2', 'IDX']))
admin.remove_claims([{'key': 'B2', 'e': PARK}, {'key': 'B1', 'e': PARK}], apply=True)
check('the last claim gone: no claims left at all, record or entry',
      ('claims' in BINS['B2'], 'claims' in INDEX['runs'][1], 'claims' in BINS['B1'], 'claims' in INDEX['runs'][0]),
      (False, False, False, False))
check('the sample can be claimed again', is_claimable(INDEX['runs'][1]), True)
refuses('a claim that isn\'t there: refused', admin.remove_claims, [{'key': 'B3', 'e': ALEX}])
refuses('an unknown sample: refused', admin.remove_claims, [{'key': 'B9', 'e': ALEX}])
check('items that aren\'t claims: refused, saying what a claim is',
      'named by its sample and person' in refuses('items that aren\'t claims: refused', admin.remove_claims, [{'key': 'B1'}]),
      True)
refuses('nothing chosen: refused', admin.remove_claims, [])
refuses('not a list: refused', admin.remove_claims, 'B1')


# ═════════════════════════════════════════════════════════════════════
print("routes")
import app.main as portal                                         # noqa: E402
from fastapi import HTTPException                                  # noqa: E402
from starlette.requests import Request                             # noqa: E402


def req(sess):
    return Request({'type': 'http', 'method': 'POST', 'path': '/', 'headers': [], 'portal_session': sess})


check('who is signed in, from the sign-in', portal._signed_in(req({'e': ' Alex.Kim@Example.com', 'n': 'Alex Kim'})),
      (ALEX, 'Alex Kim'))
check('no sign-in: no one', (portal._signed_in(req(None)), portal._signed_in(req({'e': 'x'}))), (None, None))
store(S_OLD, S_MINE, people={ALEX: 'Alex Kim'})
got = portal.view_run_settings('B2', script=FULL)
check('the settings route', (got['name'], got['fields']['interval_s'], got['people']),
      ('270108_CT9-S1-BOL', {'status': 'not_recorded'}, {ALEX: 'Alex Kim'}))
for what, args, code in (('an unknown script: 400', ('B2', 'No Such'), 400), ('an unknown sample: 404', ('B9', FULL), 404)):
    try:
        portal.view_run_settings(*args)
        check(what, 'answered', code)
    except HTTPException as e:
        check(what, e.status_code, code)
try:
    portal.view_claims({'keys': ['B1']}, req(None))
    check('claiming needs a sign-in', 'answered', 403)
except HTTPException as e:
    check('claiming needs a sign-in', e.status_code, 403)
for bad in ({'keys': 'B1'}, {'keys': [1]}, {}):
    try:
        portal.view_claims(bad, req({'e': ALEX, 'n': 'Alex Kim'}))
        check(f'bad keys {bad}: 400', 'answered', 400)
    except HTTPException as e:
        check(f'bad keys {bad}: 400', e.status_code, 400)
try:
    portal.view_claims({'keys': []}, req({'e': ALEX, 'n': 'Alex Kim'}))
    check('no keys: 400', 'answered', 400)
except HTTPException as e:
    check('no keys: 400', e.status_code, 400)
viewstore.fetch_index()
got = portal.view_claims({'keys': ['B1', 'B2']}, req({'e': ALEX, 'n': 'Alex Kim'}))
check('the claim route claims for who is signed in', ([x['key'] for x in got['claimed']], INDEX['runs'][0].get('claims')),
      (['B1'], [{'e': ALEX, 'at': TODAY}]))
check('and the views read the store afresh', viewstore._index_cache['data'], None)
store(S_OLD, S_OLD2, people={ALEX: 'Alex Kim'})
FAIL_PUT.add('IDX')
part = portal.view_claims({'keys': ['B2']}, req({'e': ALEX, 'n': 'Alex Kim'}))
FAIL_PUT.discard('IDX')
check('the route says when the index couldn\'t be written', ([x['key'] for x in part['claimed']],
                                                              part.get('index_error', '').startswith('RuntimeError')),
      (['B2'], True))
store(S_OLD, S_MINE, people={ALEX: 'Alex Kim'})
portal.view_claims({'keys': ['B1']}, req({'e': ALEX, 'n': 'Alex Kim'}))
before = portal.view_run_settings('B1', script=FULL)
check('the settings say who claimed it', before['claims'], [{'e': ALEX, 'at': TODAY}])
lst = portal.admin_claims({'code': 'code'})
check('the admin\'s list', [(x['key'], x['name']) for x in lst['claims']], [('B1', 'Alex Kim')])
rm = portal.admin_claims_remove({'code': 'code', 'items': [{'key': 'B1', 'e': ALEX}], 'apply': True})
check('the admin takes it back', (rm['applied'], 'claims' in INDEX['runs'][0]), (True, False))
check('and the settings read afresh say so', portal.view_run_settings('B1', script=FULL)['claims'], [])
for payload in ({'code': 'wrong'}, {}):
    try:
        portal.admin_claims(payload)
        check('the admin list needs the code', 'answered', 403)
    except HTTPException as e:
        check('the admin list needs the code', e.status_code, 403)
try:
    portal.admin_claims_remove({'code': 'code', 'items': [{'key': 'B1', 'e': ALEX}], 'apply': True})
    check('taking back a claim that isn\'t there: 400', 'answered', 400)
except HTTPException as e:
    check('taking back a claim that isn\'t there: 400', e.status_code, 400)
check('the run list names people', viewstore.list_runs(force=True)['people'], {ALEX: 'Alex Kim'})
INDEX['people'] = ['not', 'a', 'map']
check('a people that is not a map: none', viewstore.list_runs(force=True)['people'], {})

print("a job remembers who started it, for its push")
from concurrent.futures import Future                          # noqa: E402
from fastapi.testclient import TestClient                       # noqa: E402
os.environ['SIGNIN'] = 'off'


class _NoRun:
    def submit(self, *a, **k):
        return Future()


real_ex, real_who = portal.executor, portal._signed_in
portal.executor = _NoRun()
try:
    client = TestClient(portal.app)
    up0 = client.post('/api/upload', data={'script': FULL, 'params': json.dumps({'sample_name': '270112_X'})},
                      files=[('files', ('a.csv', b'1,2\n', 'text/csv'))])
    portal._signed_in = lambda request: (ALEX, 'Alex Kim')
    up1 = client.post('/api/upload', data={'script': FULL, 'params': json.dumps({'sample_name': '270112_Y'})},
                      files=[('files', ('a.csv', b'1,2\n', 'text/csv'))])
    upm = client.post('/api/upload-multi', data={'script': FULL, 'manifest': json.dumps(
        [{'folder': 'P/s1', 'sample_name': 's1', 'params': {}}, {'folder': 'P/s2', 'sample_name': 's2', 'params': {}}])},
        files=[('files', ('P/s1/a.csv', b'1\n', 'text/csv')), ('files', ('P/s2/b.csv', b'2\n', 'text/csv'))])
finally:
    portal.executor, portal._signed_in = real_ex, real_who
j0, j1 = up0.json().get('job_id'), up1.json().get('job_id')
jm = [x['job_id'] for x in upm.json().get('jobs', [])]
check('without a sign-in: no one; with one: who, beside the job and not in it',
      (up0.status_code, j0 in portal.job_by, portal.job_by.get(j1), 'by' in portal.jobs.get(j1, {})),
      (200, False, (ALEX, 'Alex Kim'), False))
check('every sample of a multi-sample upload too', [portal.job_by.get(x) for x in jm], [(ALEX, 'Alex Kim')] * 2)
seen = {}
real_push = jsonbin.push_job_metrics
jsonbin.push_job_metrics = lambda **kw: seen.update(kw) or {'pushed': False, 'reason': 'test'}
try:
    fut = Future()
    fut.set_result({'output_files': ['x.png'], 'output_groups': {}, 'script_result': {}, 'sample_name': '270112_Y'})
    portal._on_job_done(j1, fut)
    portal.push_executor.submit(lambda: None).result()
    seen0 = dict(seen)
    seen.clear()
    fut0 = Future()
    fut0.set_result({'output_files': ['x.png'], 'output_groups': {}, 'script_result': {}, 'sample_name': '270112_X'})
    portal._on_job_done(j0, fut0)
    portal.push_executor.submit(lambda: None).result()
finally:
    jsonbin.push_job_metrics = real_push
check('pushed with who analysed it, then forgotten', (seen0.get('by'), seen0.get('by_name'), j1 in portal.job_by),
      (ALEX, 'Alex Kim', False))
check('a job with no one is pushed with no one', (seen.get('by'), seen.get('by_name')), (None, None))
failj = jm[0]
fut = Future()
fut.set_exception(RuntimeError('no data'))
portal._on_job_done(failj, fut)
check('a job that failed forgets who too', failj in portal.job_by, False)

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{_passed} passed, {_failed} failed")
sys.exit(1 if _failed else 0)
