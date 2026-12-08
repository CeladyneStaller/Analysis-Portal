#!/usr/bin/env python3
"""Offline tests for the duplicates review: what a run keeps of its files and
settings (record.py), the full comparison and the wider search (dupdetect.py),
the scan, the marks and the batch merge (admin.py) and their routes (main.py).

Synthetic records only, in a mocked JSONBin: the repository is public.

Run on its own:  PYTHONPATH=. python scripts/helpers/test_dup_review.py
"""

import copy
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
TMP = Path(tempfile.mkdtemp(prefix='dupreview-'))
os.environ.update(JSONBIN_API_KEY='k', JSONBIN_COLLECTION_ID='c',
                  JSONBIN_INDEX_BIN_ID='IDX', ADMIN_CODE='code',
                  JOBS_DIR=str(TMP / 'jobs'), MPLBACKEND='Agg')

from scripts.helpers import admin, dupdetect, jsonbin, record   # noqa: E402
from scripts.helpers.record import (                               # noqa: E402
    build_detail_record, build_index_entry, content_signature, file_digest,
    files_signature, input_file_keys, job_entry, merge_detail_record,
    merge_index_entry, record_jobs, stored_params)

_passed = _failed = 0


def check(label, got, want):
    global _passed, _failed
    if got == want:
        _passed += 1
    else:
        _failed += 1
        print(f"  FAIL {label}\n       got:  {got!r}\n       want: {want!r}")


def check_true(label, cond, extra=''):
    global _passed, _failed
    if cond:
        _passed += 1
    else:
        _failed += 1
        print(f"  FAIL {label} {extra}")


def raises(label, fn, fragment):
    global _passed, _failed
    try:
        fn()
    except Exception as e:
        if fragment.lower() in str(e).lower():
            _passed += 1
        else:
            _failed += 1
            print(f"  FAIL {label}\n       raised: {e}\n       wanted: ...{fragment}...")
        return
    _failed += 1
    print(f"  FAIL {label} — did not raise")


# ── synthetic records ────────────────────────────────────────────────
#
# A unit is (analysis, step); a row carries its results and, for ECSA, the
# loading and area the analysis echoes.

def ecsa_row(step, loading, rf, q=None, area=5.0):
    q = q if q is not None else rf * 0.21
    m2g = rf / (loading * 10)          # m²/g scales as 1/loading
    return {'Label': step, 'Analysis': 'ecsa', 'step': step,
            'average_ECSA_m2_per_g': m2g, 'anodic_ECSA_m2_per_g': m2g * 1.01,
            'cathodic_ECSA_m2_per_g': m2g * 0.99, 'average_RF': rf,
            'average_ECSA_cm2': rf * area, 'Q_hupd_mC_cm2': q,
            'loading_mg_cm2': loading, 'geo_area': area}


def pol_row(step, ocv):
    return {'Label': step, 'Analysis': 'polcurve', 'step': step, 'OCV': ocv,
            'V_at_1Acm2': ocv - 0.29, 'peak_power_W_cm2': ocv - 0.22,
            'j_at_peak_power': ocv * 1.5, 'HFR_mean': 0.0475 + ocv / 100}


def rec(job, name, ts, rows, files, digests=None, params=None, stand='FCTS 1'):
    metrics = {}
    for r in rows:
        metrics.setdefault(r['Analysis'], {})[f"{r['Analysis']}_{r['step']}"] = {
            'conditions': {'step': r['step']}, 'values': {}}
    out = {'schema': 2, 'job_id': job, 'sample_name': name,
           'script': 'Fuel Cell Full Analysis', 'timestamp': ts,
           'input_files': list(files), 'metrics': metrics,
           'summary': copy.deepcopy(rows), 'stand': stand}
    if digests:
        out['content_sig'] = content_signature(digests)     # as a push stores it
    if params:
        out['params'] = dict(params)
    return out


FILES = [f'AB7/{n}' for n in ('pol_b5.csv', 'eis_b5.csv', 'cv_b5.csv', 'cv_c5.csv', 'cv_d5.csv')]


def ab7_rows(loading):
    return [pol_row('b5', 0.951), ecsa_row('b5', loading, 61.4),
            ecsa_row('c5', loading, 55.2), ecsa_row('d5', loading, 50.9)]


# ═════════════════════════════════════════════════════════════════════
print("files and settings kept with a run")

check('the folder every file shares is dropped, lower case, / separators',
      input_file_keys(['AB7/BOL/pol.csv', 'AB7\\EOL\\Pol.CSV']), ['bol/pol.csv', 'eol/pol.csv'])
check('a single file keeps its name', input_file_keys(['Run 1/pol.csv']), ['pol.csv'])
check('files picked one by one', input_file_keys(['pol.csv', 'eis.csv']), ['eis.csv', 'pol.csv'])
check('a comparison\'s "sample / file" compares by its file', input_file_keys(['S / A/f.csv']), ['f.csv'])
check('nothing for no files', (input_file_keys([]), files_signature([])), ([], ''))
check('one set of files is one signature however it was packaged',
      files_signature(['Sample_v1/pol.csv', 'Sample_v1/eis.csv']),
      files_signature(['EIS.csv', 'pol.csv']))
check_true('another set of files is another signature',
           files_signature(['pol.csv']) != files_signature(['pol.csv', 'eis.csv']))
check('a signature is 10 hex characters', len(files_signature(['pol.csv'])), 10)
check('content signature ignores the names',
      content_signature({'a.csv': 'x1', 'b.csv': 'x2'}), content_signature({'q': 'x2', 'r': 'x1'}))
check('no content signature without digests', content_signature({}), '')
check('a file digest is 16 hex characters of sha256', file_digest(b'abc'), 'ba7816bf8f01cfea')

declared = {'sample_name': 'text', 'image_format': 'select', 'stand': 'select',
            'geo_area': 'number', 'loading': 'number', 'cell_id': 'text',
            'scan_rate': 'number', 'fit': 'checkbox'}
kept = stored_params({'sample_name': 'S', 'image_format': 'png', 'stand': 'FCTS 1',
                      'geo_area': '5', 'loading': 0.2, 'cell_id': ' 007 ', 'scan_rate': 'fast',
                      'fit': True, 'undeclared': 3}, declared)
check('settings kept: declared ones, numbers as numbers, text trimmed', kept,
      {'cell_id': '007', 'fit': True, 'geo_area': 5.0, 'loading': 0.2})
check('a long text is cut', len(stored_params({'cell_id': 'x' * 200}, {'cell_id': 'text'})['cell_id']), 80)
check('a number that is not finite is not kept', stored_params({'loading': 'nan'}, {'loading': 'number'}), {})

out = TMP / 'empty-out'
(out / '_plot_data').mkdir(parents=True)
r1 = build_detail_record(job_id='j1', sample_name='S', script='Fuel Cell ECSA',
                         timestamp='2026-11-25T10:00:00Z', input_files=['a.csv'],
                         output_dir=out, params={'loading': 0.4},
                         file_digests={'a.csv': 'd1', 'b.csv': ''})
check('a record keeps its run\'s settings', r1.get('params'), {'loading': 0.4})
check('and its files\' contents as one signature, not a digest per file',
      (r1.get('content_sig'), 'file_digests' in r1), (content_signature({'x': 'd1'}), False))
r0 = build_detail_record(job_id='j0', sample_name='S', script='Fuel Cell ECSA',
                         timestamp='2026-11-25T10:00:00Z', input_files=['a.csv'], output_dir=out)
check('a run with none keeps none', ('params' in r0, 'content_sig' in r0), (False, False))

j = job_entry(rec('j5', 'S', 't5', [pol_row('b5', 0.9)], ['x/a.csv'], {'x/a.csv': 'dd'}, {'loading': 0.2}))
check('a job entry: id, time, analyses, settings, signatures, and (December) its script',
      (sorted(j), j['params'], j['files_sig'] == files_signature(['a.csv']),
       j['content_sig'] == content_signature({'a': 'dd'}), j['script']),
      (['buckets', 'content_sig', 'files_sig', 'job_id', 'params', 'script', 'timestamp'],
       {'loading': 0.2}, True, True, 'Fuel Cell Full Analysis'))
check('a record stored before carries only what it had',
      sorted(job_entry({'job_id': 'o', 'timestamp': 't', 'metrics': {}})),
      ['buckets', 'job_id', 'timestamp'])

A = rec('jA', '261125_AB7-M2-Baseline', '2026-11-25T10:12:00Z', ab7_rows(0.40), FILES,
        {f: f'd{i}' for i, f in enumerate(FILES)}, {'loading': 0.40, 'geo_area': 5.0})
B = rec('jB', '261125_AB7-M2-Baseline-fix', '2026-11-25T15:47:00Z', ab7_rows(0.20), FILES,
        {f: f'd{i}' for i, f in enumerate(FILES)}, {'loading': 0.20, 'geo_area': 5.0})
first = merge_detail_record(None, A)
check('the first write lists the run with its settings',
      [(x['job_id'], x.get('params')) for x in first['jobs']], [('jA', {'loading': 0.4, 'geo_area': 5.0})])
check('and keeps none at the top', ('params' in first, 'content_sig' in first), (False, False))
both = merge_detail_record(first, B)
check('a push adds its run with its own settings',
      [(x['job_id'], x['params']['loading']) for x in both['jobs']], [('jA', 0.4), ('jB', 0.2)])
check('a stored record merged in brings all its runs',
      [x['job_id'] for x in merge_detail_record(
          rec('jC', 'S2', 't', [pol_row('b5', 0.9)], ['c.csv']), both)['jobs']], ['jC', 'jA', 'jB'])
check('a stored record merged into nothing keeps all its runs',
      [x['job_id'] for x in merge_detail_record(None, both)['jobs']], ['jA', 'jB'])
check('a run already listed is not listed twice',
      [x['job_id'] for x in merge_detail_record(both, both)['jobs']], ['jA', 'jB'])
check('record_jobs of a first push is the run itself',
      [x['job_id'] for x in record_jobs(A)], ['jA'])

ea = build_index_entry(A, 'BA')
check('an index entry carries the run\'s signatures',
      (ea['file_sigs'], ea['content_sigs']),
      ([files_signature(FILES)], [content_signature({f: f'd{i}' for i, f in enumerate(FILES)})]))
old = rec('jO', 'Old', 't', [pol_row('b5', 0.9)], ['o1.csv', 'o2.csv'])
old['jobs'] = [{'job_id': 'jO', 'timestamp': 't', 'buckets': ['polcurve']}]
eo = build_index_entry(old, 'BO')
check('a record none of whose runs is signed is signed by all its files',
      (eo['file_sigs'], 'content_sigs' in eo), ([files_signature(['o1.csv', 'o2.csv'])], False))
check('no signature without files', 'file_sigs' in build_index_entry(
    rec('jN', 'N', 't', [pol_row('b5', 0.9)], []), 'BN'), False)
eb = build_index_entry(rec('jX', 'X', 't', [pol_row('b5', 0.9)], ['other.csv']), 'BX')
mi = merge_index_entry(ea, eb)
check('merged entries keep both runs\' signatures',
      mi['file_sigs'], [files_signature(FILES), files_signature(['other.csv'])])
many = {'file_sigs': [f's{i}' for i in range(20)]}
check('an entry keeps the newest twelve',
      merge_index_entry(many, {'file_sigs': ['new']})['file_sigs'],
      [f's{i}' for i in range(9, 20)] + ['new'])


# ═════════════════════════════════════════════════════════════════════
print("the full comparison")

cmp = dupdetect.compare_detail(A, B)
ecsa = next(x for x in cmp['analyses'] if x['analysis'] == 'ecsa')
pol = next(x for x in cmp['analyses'] if x['analysis'] == 'polcurve')
check('polcurve: one unit, five fields, all agree',
      (pol['units'], pol['fields'], pol['agreed'], pol['differed']), (1, 5, 5, 0))
check('ECSA: three units, the m²/g fields differ, the rest agree',
      (ecsa['units'], ecsa['fields'], ecsa['agreed'], ecsa['differed'], ecsa['steps_differing']),
      (3, 18, 9, 9, ['b5', 'c5', 'd5']))
check('inputs are never counted as results',
      any(d['field'] in ('loading_mg_cm2', 'geo_area') for d in cmp['differences']), False)
check('totals', (cmp['agreed'], cmp['differed']), (14, 9))
loading = next(i for i in cmp['inputs'] if i['input'] == 'loading')
check('the loading, from the rows\' echoes, which stand over the settings kept',
      (loading['a'], loading['b'], loading['same'], loading['from'], loading['label'], loading['unit']),
      (0.4, 0.2, False, 'summary rows', 'Cathode Pt loading', 'mg/cm²'))
Ap, Bp = copy.deepcopy(A), copy.deepcopy(B)
for r in Ap['summary'] + Bp['summary']:
    r.pop('loading_mg_cm2', None)
lp = next(i for i in dupdetect.compare_detail(Ap, Bp)['inputs'] if i['input'] == 'loading')
check('rows that do not echo it: the settings kept with the runs', (lp['a'], lp['b'], lp['from']),
      (0.4, 0.2, 'settings'))
area = next(i for i in cmp['inputs'] if i['input'] == 'geo_area')
check('the area the same', (area['a'], area['b'], area['same']), (5.0, 5.0, True))
check('every difference is the loading\'s ratio, inverted',
      (cmp['explained']['input'], cmp['explained']['count'], [round(r, 6) for r in cmp['explained']['ratios']]),
      ('loading', 9, [2.0]))
check('and they share one ratio', round(cmp['common_ratio'], 6), 2.0)

A0, B0 = copy.deepcopy(A), copy.deepcopy(B)
A0.pop('params'); B0.pop('params')
l0 = next(i for i in dupdetect.compare_detail(A0, B0)['inputs'] if i['input'] == 'loading')
check('without kept settings the echoes in the rows stand in',
      (l0['a'], l0['b'], l0['from'], l0['analyses']), (0.4, 0.2, 'summary rows', ['ecsa']))
A1 = copy.deepcopy(A)
A1['params']['scan_rate'] = 0.05
B1 = copy.deepcopy(B)
B1['params']['scan_rate'] = 0.1
sr = [i for i in dupdetect.compare_detail(A1, B1, {'scan_rate': ('Scan Rate (V/s)', '')})['inputs']
      if i['input'] == 'scan_rate']
check('another kept setting that differs is listed with its form\'s label',
      [(i['label'], i['a'], i['b']) for i in sr], [('Scan Rate (V/s)', 0.05, 0.1)])
B1['params']['scan_rate'] = 0.05
check('one that does not differ is not',
      [i for i in dupdetect.compare_detail(A1, B1)['inputs'] if i['input'] == 'scan_rate'], [])
C = rec('jC', 'C', 't', [pol_row('b5', 0.951), ecsa_row('b5', 0.4, 70.0, q=99.0)], FILES)
cc = dupdetect.compare_detail(A, C)
check('results that differ by no setting\'s ratio are not explained', cc['explained'], None)
check('nor given a common ratio when they do not share one', cc['common_ratio'], None)

# A sample analysed at 0.4, then again at 0.3: its rows say 0.3, and the
# setting kept with its latest run does too.
A_re = copy.deepcopy(A)
A_re['summary'] = ab7_rows(0.30)
A_re['jobs'] = [dict(job_entry(A), job_id='j0', timestamp='2026-11-20T10:00:00Z',
                     params={'loading': 0.4, 'scan_rate': 0.05}),
                dict(job_entry(A), timestamp='2026-11-25T10:12:00Z', params={'loading': 0.3, 'scan_rate': 0.1})]
B_re = copy.deepcopy(B)
B_re['params'] = {'loading': 0.2, 'scan_rate': 0.1}
cre = dupdetect.compare_detail(A_re, B_re)
lre = next(i for i in cre['inputs'] if i['input'] == 'loading')
check('the settings the stored rows echo stand over every run\'s kept settings',
      (lre['a'], lre['b'], lre['from'], cre['explained'] and cre['explained']['count']),
      (0.3, 0.2, 'summary rows', 9))
check('a setting the rows do not echo is the latest run\'s', [i for i in cre['inputs'] if i['input'] == 'scan_rate'], [])

f = dupdetect.compare_files(A, B)
check('the same files, by name and content',
      (f['a'], f['b'], f['shared'], f['contained'], f['content_same']), (5, 5, 5, True, True))
part = rec('jP', 'P', 't', [ecsa_row('b5', 0.2, 61.4)], ['zz/cv_b5.csv'])
fp = dupdetect.compare_files(part, A)
check('a smaller set inside a larger one', (fp['shared'], fp['contained'], fp['content_same']), (1, True, False))
B2c = copy.deepcopy(B)
B2c['content_sig'] = 'other'
check('contents differing', dupdetect.compare_files(A, B2c)['content_same'], False)
fo = dupdetect.compare_files(rec('jQ', 'Q', 't', [], ['q.csv', 'cv_b5.csv']), A)
check('files only partly shared', (fo['shared'], fo['contained'], fo['a_only']), (1, False, ['q.csv']))

fl = dupdetect.compare_files(rec('jL', 'L', 't', [], ['LT5/k0.csv', 'LT5/k1.csv', 'LT5/k2.csv']),
                             rec('jM', 'M', 't', [], ['LT5/k0.csv', 'LT5/k1.csv', 'LT5b/q0.csv']))
check('the same files in another folder layout are matched by name',
      (fl['shared'], fl['a_only'], fl['b_only'], fl['contained']), (2, ['k2.csv'], ['lt5b/q0.csv'], False))
fb = dupdetect.compare_files(rec('jL', 'L', 't', [], ['S/BOL/pol.csv', 'S/EOL/pol.csv']),
                             rec('jM', 'M', 't', [], ['T/X/pol.csv', 'T/Y/pol.csv']))
check('but a name two files carry is matched by its path only', fb['shared'], 0)
check('class: the same files with a result agreeing',
      dupdetect.near_miss_class(f, cmp, ['measurements']), 'files')
check('class: the same files by content even with nothing agreeing',
      dupdetect.near_miss_class({'content_same': True}, {'agreed': 0}, ['files']), 'files')
check('class: files named alike but nothing agreeing is not "the same files"',
      dupdetect.near_miss_class({'contained': True}, {'agreed': 0}, ['name distance']), 'names')
check('class: found by name', dupdetect.near_miss_class({'contained': False}, {'agreed': 3}, ['name extension']), 'names')
check('class: otherwise different data', dupdetect.near_miss_class({'contained': False}, {'agreed': 1}, ['measurements']), 'data')


# ═════════════════════════════════════════════════════════════════════
print("the wider search")

check('edits: one substitution', dupdetect._within_edits('abcdefgh', 'abcdxfgh', 2), True)
check('edits: an insertion and a deletion', dupdetect._within_edits('abcdefgh', 'abcefghi', 2), True)
check('edits: three are too many', dupdetect._within_edits('abcdefgh', 'axcxexgh', 2), False)
check('edits: lengths three apart', dupdetect._within_edits('abcdefgh', 'abcdefghijk', 2), False)
check('edits: three at the end, the last row\'s best still two', dupdetect._within_edits('abcdefgh', 'abcdefxyz', 2), False)


def _edits(s, t):
    """The edit distance, the whole table: what the banded one must agree with."""
    prev = list(range(len(t) + 1))
    for i in range(1, len(s) + 1):
        cur = [i] + [0] * len(t)
        for j in range(1, len(t) + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (s[i - 1] != t[j - 1]))
        prev = cur
    return prev[-1]


import random                                                   # noqa: E402
rnd = random.Random(7)
words = []
for _ in range(1500):
    a = ''.join(rnd.choice('ab1c') for _ in range(rnd.randint(0, 9)))
    b = list(a)
    for _ in range(rnd.randint(0, 4)):
        op = rnd.random()
        if op < .33 and b:
            b[rnd.randrange(len(b))] = rnd.choice('ab1c')
        elif op < .66:
            b.insert(rnd.randint(0, len(b)), rnd.choice('ab1c'))
        elif b:
            del b[rnd.randrange(len(b))]
    words.append((a, ''.join(b)))
check('edits: the banded table agrees with the whole one on 1500 random pairs, for k 0 to 3',
      [(a, b, k) for a, b in words for k in range(4) if dupdetect._within_edits(a, b, k) != (_edits(a, b) <= k)], [])


def ie(name, date, key=None, **kw):
    e = {'sample_name': name, 'bin_id': key or name, 'Data': []}
    if date:
        e['run_date'] = date
    e.update(kw)
    return e


IDX = {'runs': [ie('261125_AB7-M2-Baseline', '2026-11-25'),
                ie('261125_AB7-M2-Basline', '2026-11-25'),          # one deletion
                ie('261126_AB7-M2-Basline', '2026-11-26'),          # another date
                ie('2611125_AB7-M2-Baseline', None),                # a date typed wrong
                ie('261125_AB7-M2-Baseline-fix', '2026-11-25'),     # the extension case
                ie('261125_AB7_M2_Baseline', '2026-11-25'),         # the spelling case
                ie('X-A1', None), ie('X-A2', None),
                ie('261127_AB7-M2-Baseline', '2026-11-27'),          # the same rest, another date
                ie('GSMA-Qual1-Run', None), ie('GSMA-Qual2-Run', None)]}
got = {frozenset((a['bin_id'], b['bin_id'])) for a, b in dupdetect.name_distance_prefilter(IDX)}
check_true('names a character apart on one date are proposed',
           frozenset(('261125_AB7-M2-Baseline', '261125_AB7-M2-Basline')) in got)
check_true('a name with no valid date is compared with any',
           frozenset(('2611125_AB7-M2-Baseline', '261125_AB7-M2-Baseline')) in got)
check_true('two dates apart are not',
           frozenset(('261126_AB7-M2-Basline', '261125_AB7-M2-Baseline')) not in got)
check_true('an extension is left to its own prefilter',
           not any('Baseline-fix' in ''.join(p) for p in got))
check_true('a spelling variant is left to its own prefilter',
           frozenset(('261125_AB7-M2-Baseline', '261125_AB7_M2_Baseline')) not in got)
check_true('short names are not compared', frozenset(('X-A1', 'X-A2')) not in got)
check_true('two good dates with the same rest are not paired by it',
           frozenset(('261125_AB7-M2-Baseline', '261127_AB7-M2-Baseline')) not in got)
check_true('a mistyped date is paired with each date its rest is near',
           frozenset(('2611125_AB7-M2-Baseline', '261127_AB7-M2-Baseline')) in got)
check_true('names with no date are compared within their stem',
           frozenset(('GSMA-Qual1-Run', 'GSMA-Qual2-Run')) in got)

SIDX = {'runs': [ie('S1', '2026-11-01', file_sigs=['f1'], content_sigs=['c1']),
                 ie('S2', '2026-11-03', file_sigs=['f1'], content_sigs=['c1']),
                 ie('S3', '2026-11-05', file_sigs=['f1']),
                 ie('S1', '2026-11-01', key='S1b', file_sigs=['f1']),
                 ie('G1', None, file_sigs=['g']), ie('G2', None, file_sigs=['g']),
                 ie('G3', None, file_sigs=['g']), ie('G4', None, file_sigs=['g']),
                 ie('G5', None, file_sigs=['g'])]}
sp = {frozenset((a['bin_id'], b['bin_id'])): how for a, b, how in dupdetect.signature_prefilter(SIDX)}
check('the same contents are found as such, on any date', sp.get(frozenset(('S1', 'S2'))), 'file contents')
check('the same names only, as files', sp.get(frozenset(('S1', 'S3'))), 'files')
check_true('one sample name is left to sample-keyed merging', frozenset(('S1', 'S1b')) not in sp)
check_true('a signature five entries carry says nothing', not any('G1' in k for k in sp))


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


def store(*records):
    """Put records in bins B1.. and their entries in the index."""
    global BINS, INDEX
    BINS, WRITES[:] = {}, []
    FAIL_PUT.clear()
    INDEX = {'schema': 2, 'runs': []}
    for i, r in enumerate(records, start=1):
        bid = f'B{i}'
        BINS[bid] = copy.deepcopy(r)
        INDEX['runs'].append(build_index_entry(r, bid))
    jsonbin._block_cache.clear()


def runs_named():
    return sorted(e['sample_name'] for e in INDEX['runs'])


# Five samples: the AB7 pair (same files, loading halved, a name extended),
# two exact duplicates of one cell under names spelled two ways, and a
# replicate a character from a third sample, sharing nothing with it.
D1 = rec('jD1', '261118_PX4-C2-BOL', '2026-11-19T14:02:00Z',
         [pol_row('b4', 0.9312), ecsa_row('b4', 0.3, 48.0)], ['PX4/a.csv', 'PX4/b.csv'])
D2 = rec('jD2', '261118_PX4_C2_BOL', '2026-11-21T09:40:00Z',
         [pol_row('b4', 0.9312), ecsa_row('b4', 0.3, 48.0)], ['PX4/a.csv', 'PX4/b.csv'])
R1 = rec('jR1', '261105_LT5-B1-C1', '2026-11-05T10:00:00Z', [pol_row('b4', 0.9101)], ['r1/p.csv'])
R2 = rec('jR2', '261105_LT5-B1-C2', '2026-11-05T11:00:00Z', [pol_row('b4', 0.9177)], ['r2/q.csv'])


def scan():
    return admin.find_duplicates()


print("the scan")
store(A, B, D1, D2, R1, R2)
d = scan()
check('one group: the names spelled two ways', [sorted(g['names']) for g in d['groups']],
      [['261118_PX4-C2-BOL', '261118_PX4_C2_BOL']])
g = d['groups'][0]
check('its evidence, every kind', g['evidence_kinds'],
      ['identical measurements', 'name spelled two ways', 'same files'])
check('kept for older readers: the strongest single word', g['evidence'], 'name')
check('its agreement, results only', (g['fields_agreed'], g['differs']), (11, False))
m0 = {m['sample_name']: m for m in g['members']}
check('a member as the card shows it',
      {k: m0['261118_PX4-C2-BOL'][k] for k in ('run_date', 'units', 'files', 'stand', 'date_ok', 'newest', 'n_jobs')},
      {'run_date': '2026-11-18', 'units': 2, 'files': 2, 'stand': 'FCTS 1', 'date_ok': True,
       'newest': False, 'n_jobs': 1})
check('the newest marked', m0['261118_PX4_C2_BOL']['newest'], True)
check('each unit, for the outcome line', sorted(map(tuple, m0['261118_PX4-C2-BOL']['unit_keys'])),
      [('ecsa', 'b4'), ('polcurve', 'b4')])
nm = d['near_misses']
check('the AB7 pair is a near miss, and the replicates are not', [x['names'] for x in nm],
      [['261125_AB7-M2-Baseline', '261125_AB7-M2-Baseline-fix']])
x = nm[0]
check('listed as the same files, an input differing', x['class'], 'files')
check('the headline names the loading',
      x['headline'], {'kind': 'input', 'label': 'Cathode Pt loading', 'unit': 'mg/cm²',
                      'a': 0.4, 'b': 0.2, 'more': 0})
check('with its counts', (x['agreed'], x['differed']), (14, 9))
check('found by several routes, each named once', sorted(x['via']),
      ['file contents', 'name extension'])
check('the older shape is still reported', any(r['names'][0].startswith('261125_AB7') for r in d['rejected']), True)
check('nothing skipped, nothing marked', (d['skipped_marked'], d['marks']), (0, []))

# A replicate pair a character apart is listed once something agrees.
R2b = copy.deepcopy(R2)
R2b['summary'][0]['HFR_mean'] = R1['summary'][0]['HFR_mean']
store(A, B, D1, D2, R1, R2b)
nm = scan()['near_misses']
rep = [x for x in nm if x['names'][0].startswith('261105')]
check('names a character apart are listed once a result agrees',
      [(x['via'], x['class']) for x in rep], [(['name distance'], 'names')])

# Names spelled two ways are grouped whatever their values: a pair the
# measurements turned down inside a group is shown on the card, not as a near miss.
D2v = copy.deepcopy(D2)
D2v['summary'][0]['OCV'] = 0.9399
store(D2v, D1)
d = scan()
check('a pair inside a group is not also a near miss',
      ([sorted(g['names']) for g in d['groups']], d['near_misses']),
      ([['261118_PX4-C2-BOL', '261118_PX4_C2_BOL']], []))
check('its card says the values differ, and where',
      (d['groups'][0]['differs'], d['groups'][0]['pairs'][0]['units_differing']), (True, [('polcurve', 'b4')]))
check('members oldest first, however the store lists them',
      [m['sample_name'] for m in d['groups'][0]['members']], ['261118_PX4-C2-BOL', '261118_PX4_C2_BOL'])

# Found by its file names and by a name a character off, with nothing
# agreeing: the shared files count for the names, as when names alone find it.
R2f = copy.deepcopy(R2)
R2f['input_files'] = ['r2/p.csv']
store(R1, R2f)
nm = scan()['near_misses']
check('more evidence does not hide a pair', [(sorted(x['via']), x['class']) for x in nm],
      [(['files', 'name distance'], 'names')])

print("marks")
store(A, B, D1, D2, R1, R2)
res = admin.mark_not_duplicates([['B2', 'B1']], note='  loading\tre-run\x07 ')
check('a mark is kept, its note cleaned', [(m['keys'], m['note'], m['names']) for m in res['marks']],
      [(['B1', 'B2'], 'loading re-run', ['261125_AB7-M2-Baseline', '261125_AB7-M2-Baseline-fix'])])
check('in the index, beside the runs', INDEX['not_duplicates'][0]['keys'], ['B1', 'B2'])
d = scan()
check('the scan skips it and says so', (d['near_misses'], d['skipped_marked']), ([], 1))
check('and lists it', [m['keys'] for m in d['marks']], [['B1', 'B2']])
check('marking it again adds nothing', admin.mark_not_duplicates([['B1', 'B2']])['marked'], 0)
raises('a pair is two entries', lambda: admin.mark_not_duplicates([['B1']]), 'two entries')
raises('two different ones', lambda: admin.mark_not_duplicates([['B1', 'B1']]), 'two different')
raises('that are stored', lambda: admin.mark_not_duplicates([['B1', 'B99']]), 'B99')
raises('something to mark', lambda: admin.mark_not_duplicates([]), 'choose the pair')
check('a long note is cut', len(admin._clean_mark_note('x' * 500)), 200)
un = admin.unmark_not_duplicates(['B2', 'B1'])
check('undo removes it, and the index keeps no empty list', (un['removed'], 'not_duplicates' in INDEX), (True, False))
check('undoing what is not marked says so', admin.unmark_not_duplicates(['B1', 'B2'])['removed'], False)
INDEX['not_duplicates'] = [{'keys': ['B1', 'GONE'], 'marked': 'x', 'note': ''},
                           {'keys': ['B3', 'B4'], 'marked': 'y', 'note': ''}]
admin.unmark_not_duplicates(['B3', 'B4'])
check('an undo drops marks naming entries no longer listed too', INDEX.get('not_duplicates'), None)
check('the pair is back in the next scan', len(scan()['near_misses']), 1)

# Marks survive every other writer of the index, and go with their entries.
admin.mark_not_duplicates([['B1', 'B2'], ['B5', 'B6']])
admin.rename_sample('B5', '261105_LT5-B1-C1x', apply=True)
check('a rename keeps the marks', len(INDEX.get('not_duplicates') or []), 2)
admin.delete_samples(['B6'], apply=True)
check('a delete drops the marks naming what it removed',
      [m['keys'] for m in INDEX.get('not_duplicates') or []], [['B1', 'B2']])
INDEX['not_duplicates'].append({'keys': ['B1', 'GONE'], 'marked': 'x', 'note': ''})
check('a mark naming an entry no longer listed is ignored by scans', [m['keys'] for m in scan()['marks']], [['B1', 'B2']])
admin.mark_not_duplicates([['B3', 'B4']])
check('and dropped at the next write of the marks',
      sorted(m['keys'] for m in INDEX['not_duplicates']), [['B1', 'B2'], ['B3', 'B4']])
d = scan()
check('a marked group is not formed', d['groups'], [])

# A group can still join a marked pair through a third entry.
D3 = copy.deepcopy(D1)
D3.update(job_id='jD3', sample_name='261118_PX4-C2-BOLx', timestamp='2026-11-22T08:00:00Z')
store(D1, D2, D3)
admin.mark_not_duplicates([['B1', 'B2']])
g = scan()['groups']
check('a group joining a marked pair through a third says so',
      [(sorted(x['keys']), x['marked_pairs']) for x in g], [(['B1', 'B2', 'B3'], [['B1', 'B2']])])

print("a push keeps the marks, and stores settings and digests")
store(A, B)
admin.mark_not_duplicates([['B1', 'B2']])
outd = TMP / 'push-out'
(outd / '_plot_data').mkdir(parents=True, exist_ok=True)
(outd / '_plot_data' / 'polcurve_b5_G_PolarizationCurve_80.3Cell-95RH_0.2WH2.json').write_text(json.dumps(
    {'plot_type': 'polcurve', 'data': {'axes': [{'texts': [{'text': 'OCV = 0.95 V'}],
                                                  'axhlines': [], 'axvlines': [], 'lines': []}]}}))
r = jsonbin.push_job_metrics(job_id='jNew', sample_name='261201_NEW-1', script='Fuel Cell ECSA',
                             output_dir=outd, input_files=['N/pol.csv'],
                             params={'loading': 0.3}, file_digests={'N/pol.csv': 'abc'})
check_true('pushed', r['pushed'], r.get('reason'))
check('the marks survive a push', [m['keys'] for m in INDEX['not_duplicates']], [['B1', 'B2']])
newrec = BINS[r['bin_id']]
check('a first push stores the run\'s settings and its files\' content signature',
      (newrec.get('params'), newrec.get('content_sig'), 'file_digests' in newrec),
      ({'loading': 0.3}, content_signature({'x': 'abc'}), False))
ne = next(e for e in INDEX['runs'] if e['sample_name'] == '261201_NEW-1')
check('and its entry is signed', (ne['file_sigs'], ne['content_sigs']),
      ([files_signature(['N/pol.csv'])], [content_signature({'x': 'abc'})]))
r2 = jsonbin.push_job_metrics(job_id='jNew2', sample_name='261201_NEW-1', script='Fuel Cell ECSA',
                              output_dir=outd, input_files=['N2/pol2.csv'],
                              params={'loading': 0.25}, file_digests={'N2/pol2.csv': 'def'})
rr = BINS[r2['bin_id']]
check('a second push lists both runs with their settings',
      [(j['job_id'], j['params']) for j in rr['jobs']], [('jNew', {'loading': 0.3}), ('jNew2', {'loading': 0.25})])
check('and keeps neither at the top', ('params' in rr, 'content_sig' in rr), (False, False))
check('each run keeps its own content signature',
      [j.get('content_sig') for j in rr['jobs']], [content_signature({'x': 'abc'}), content_signature({'x': 'def'})])
ne = next(e for e in INDEX['runs'] if e['sample_name'] == '261201_NEW-1')
check('its entry is signed by both runs', ne['file_sigs'],
      [files_signature(['N/pol.csv']), files_signature(['N2/pol2.csv'])])


# ═════════════════════════════════════════════════════════════════════
print("merging groups")

store(A, B, D1, D2)
spec = [{'keys': ['B3', 'B4'], 'keep_name': '261118_PX4-C2-BOL'},
        {'keys': ['B1', 'B2'], 'keep_name': '261125_AB7-M2-Baseline'}]
pv = admin.merge_groups(spec)
check('a preview writes nothing', (pv['applied'], WRITES), (False, []))
check('two groups, four entries become two', (len(pv['groups']), pv['entries_before'], pv['entries_after']), (2, 4, 2))
g1, g2 = pv['groups']
check('the kept bin is the newest entry\'s', (g1['survivor_bin'], g1['superseded_bins']), ('B4', ['B3']))
check('the newest\'s values stand by default', g2['values_from'], 'B2')
check('and the units they replace are named', g2['values']['units_replaced'],
      [['ecsa', 'b5'], ['ecsa', 'c5'], ['ecsa', 'd5']])
check('the rest agree', g2['values']['units_agreeing'], 1)
check('the settings that changed', [(i['input'], i['a'], i['b']) for i in g2['values']['inputs_changed']],
      [('loading', 0.4, 0.2)])
check('the sample after', (g1['units_after'], g1['jobs_after'], g1['stand_after'], g1['run_date_after']),
      (2, 2, 'FCTS 1', '2026-11-18'))
pr = admin.merge_groups([dict(spec[1], prefer='B1')])
check('values from the older member when asked', pr['groups'][0]['values_from'], 'B1')
check('and its bin is the one kept: the newest\'s is left in place, holding what the merge replaced',
      (pr['groups'][0]['survivor_bin'], pr['groups'][0]['superseded_bins']), ('B1', ['B2']))

raises('an entry in two groups, named', lambda: admin.merge_groups(
    [{'keys': ['B1', 'B2'], 'keep_name': '261125_AB7-M2-Baseline'},
     {'keys': ['B2', 'B3'], 'keep_name': '261118_PX4-C2-BOL'}]),
       "'261125_AB7-M2-Baseline-fix' is in two of the groups: an entry merges into one sample only")
raises('two groups under one name', lambda: admin.merge_groups(
    [{'keys': ['B1', 'B2'], 'keep_name': 'X1', 'new_name': True},
     {'keys': ['B3', 'B4'], 'keep_name': 'X1', 'new_name': True}]), 'more than one group')
raises('a name not the group\'s, not asked for as new', lambda: admin.merge_groups(
    [{'keys': ['B1', 'B2'], 'keep_name': '261125_Other'}]), 'has to be asked for')
raises('a new name another sample has', lambda: admin.merge_groups(
    [{'keys': ['B1', 'B2'], 'keep_name': '261118_PX4-C2-BOL', 'new_name': True}]), 'already used')
raises('a new name with a character Windows refuses', lambda: admin.merge_groups(
    [{'keys': ['B1', 'B2'], 'keep_name': '261125_AB7:M2', 'new_name': True}]), 'Windows')
raises('a new name with a control character', lambda: admin.merge_groups(
    [{'keys': ['B1', 'B2'], 'keep_name': '261125_AB7\x01', 'new_name': True}]), 'control')
raises('values from outside the group', lambda: admin.merge_groups(
    [{'keys': ['B1', 'B2'], 'keep_name': '261125_AB7-M2-Baseline', 'prefer': 'B3'}]), 'not in the group')
raises('one entry is not a merge', lambda: admin.merge_groups(
    [{'keys': ['B1'], 'keep_name': '261125_AB7-M2-Baseline'}]), 'at least two')
raises('a name is needed', lambda: admin.merge_groups([{'keys': ['B1', 'B2'], 'keep_name': ' '}]), 'choose the name')
raises('nothing to merge', lambda: admin.merge_groups([]), 'choose a group')
raises('an entry no longer stored', lambda: admin.merge_groups(
    [{'keys': ['B1', 'B9'], 'keep_name': '261125_AB7-M2-Baseline'}]), 'scan again')
raises('apply without a review', lambda: admin.merge_groups(spec, apply=True), 'review the merges first')
own = admin.merge_groups([{'keys': ['B1', 'B2'], 'keep_name': '261125_AB7-M2-Baseline', 'new_name': True}])
check('a "new" name that is one of the group\'s is that name', own['groups'][0]['new_name'], False)
nn = admin.merge_groups([{'keys': ['B1', 'B2'], 'keep_name': 'AB7-M2-Final', 'new_name': True}])
check('a new name without a date loses the run date, and says so',
      (nn['groups'][0]['keep_name'], nn['groups'][0]['run_date_after'], nn['groups'][0]['run_date_lost']),
      ('AB7-M2-Final', '', True))

prep = admin.merge_groups(spec, prepare=True)
bk = prep['backup']
check('prepare writes nothing', WRITES, [])
check('its backup holds every member\'s entry and record',
      (bk['kind'], sorted(e['bin_id'] for e in bk['removed']), sorted(p['bin_id'] for p in bk['purged'])),
      ('analysis-portal-backup', ['B1', 'B2', 'B3', 'B4'], ['B1', 'B2', 'B3', 'B4']))
check_true('and the records as stored', bk['purged'][0]['record'] == BINS[bk['purged'][0]['bin_id']])
check('with a token', len(prep['token']), 64)
raises('a token for other groups is refused',
       lambda: admin.merge_groups(spec[:1], apply=True, token=prep['token']), 'store changed')
raises('or for the same entries under another name',
       lambda: admin.merge_groups([spec[0], dict(spec[1], keep_name='261125_AB7-M2-Baseline-fix')],
                                  apply=True, token=prep['token']), 'store changed')
admin.mark_not_duplicates([['B1', 'B3'], ['B2', 'B4']])   # B2 and B4 are the bins kept
res = admin.merge_groups(spec, apply=True, token=prep['token'])
check('both merged', ([m['n'] for m in res['merged']], res['failed'], res['untouched']), ([1, 2], None, []))
check('four entries become two, under the kept names', runs_named(),
      ['261118_PX4-C2-BOL', '261125_AB7-M2-Baseline'])
ab = next(e for e in INDEX['runs'] if e['sample_name'] == '261125_AB7-M2-Baseline')
check('in the newest bin', ab['bin_id'], 'B2')
check('whose record holds the newest values and both runs',
      ([round(r['loading_mg_cm2'], 2) for r in BINS['B2']['summary'] if r['Analysis'] == 'ecsa'],
       [j['job_id'] for j in BINS['B2']['jobs']]), ([0.2, 0.2, 0.2], ['jA', 'jB']))
check('superseded bins left in place', sorted(BINS), ['B1', 'B2', 'B3', 'B4'])
check('the marks naming a member go, the kept one\'s too: a merged sample is compared afresh',
      INDEX.get('not_duplicates'), None)

store(A, B)
prep = admin.merge_groups([{'keys': ['B1', 'B2'], 'keep_name': '261125_AB7-M2-Final', 'new_name': True,
                            'prefer': 'B1'}], prepare=True)
admin.merge_groups([{'keys': ['B1', 'B2'], 'keep_name': '261125_AB7-M2-Final', 'new_name': True,
                     'prefer': 'B1'}], apply=True, token=prep['token'])
e = INDEX['runs'][0]
check('a new name, with the run date it gives, in the bin of the values that stand',
      (e['sample_name'], e['run_date'], e['bin_id'], BINS['B1']['sample_name']),
      ('261125_AB7-M2-Final', '2026-11-25', 'B1', '261125_AB7-M2-Final'))
check('the older member\'s values stand when asked',
      [round(r['loading_mg_cm2'], 2) for r in BINS['B1']['summary'] if r['Analysis'] == 'ecsa'], [0.4, 0.4, 0.4])
check('and the newer\'s bin is left as it was, the values it held kept',
      (BINS['B2']['sample_name'], [round(r['loading_mg_cm2'], 2) for r in BINS['B2']['summary']
                                   if r['Analysis'] == 'ecsa']), ('261125_AB7-M2-Baseline-fix', [0.2, 0.2, 0.2]))

# Two analysed in the same second: the one with the larger key counts as the
# newer, as on the page.
A_t, B_t = copy.deepcopy(A), copy.deepcopy(B)
B_t['timestamp'] = A_t['timestamp']
store(A_t, B_t)
tie = admin.merge_groups([{'keys': ['B2', 'B1'], 'keep_name': '261125_AB7-M2-Baseline'}])['groups'][0]
check('a tie on time goes to the larger key, whatever order the groups are sent in',
      (tie['values_from'], tie['survivor_bin']), ('B2', 'B2'))

store(A, B, D1, D2)
prep = admin.merge_groups(spec, prepare=True)
BINS['B1']['summary'][0]['OCV'] = 0.952                      # changed since the backup
raises('a store changed since the backup writes nothing',
       lambda: admin.merge_groups(spec, apply=True, token=prep['token']), 'store changed')
check('nothing written', WRITES, [])

store(A, B, D1, D2, R1, R2)
three = spec + [{'keys': ['B5', 'B6'], 'keep_name': '261105_LT5-B1-C1'}]
prep = admin.merge_groups(three, prepare=True)
FAIL_PUT.add('B2')
res = admin.merge_groups(three, apply=True, token=prep['token'])
check('a group that fails stops the rest; those before it stay merged',
      ([m['n'] for m in res['merged']], res['failed']['n'], res['untouched'], res['applied']),
      ([1], 2, [3], True))
check_true('and the failure says what happened', 'simulated write failure' in res['failed']['error'])
check('the index shows group 1 merged, groups 2 and 3 not', len(INDEX['runs']), 5)

# FC Durability records keep each characterization's plot data in a bin of
# its own. A read gathering it encodes it afresh, with the time in the
# compressed header: the merge token must not change with it.
from scripts.helpers.record import attach_sidecars          # noqa: E402
SC = {'plot_type': 'polcurve', 'data': {'axes': [{'title': 't', 'xlabel': 'j', 'ylabel': 'V', 'texts': [],
      'axhlines': [], 'axvlines': [], 'lines': [{'label': 'Cell voltage', 'x': [0, 1], 'y': [0.9, 0.6]}]}]}}


def dur_record(job, name, ts, steps):
    plots = {f'{name}-FCDurability-polcurve_{st.split("-")[1]}_{st.split("-")[0]}_S': st for st in steps}
    r = {'schema': 2, 'job_id': job, 'sample_name': name, 'script': 'FC Durability', 'timestamp': ts,
         'input_files': [f'{job}.csv'],
         'metrics': {'polcurve': {n: {'conditions': {'step': st}, 'values': {}} for n, st in plots.items()}}}
    sc = {}
    for n, st in plots.items():
        sc[n] = copy.deepcopy(SC)
        sc[n]['metadata'] = {'conditions': {'step': st}}
    attach_sidecars(r, sc)
    return r


def store_dur(*recs):
    global BINS, INDEX
    BINS, WRITES[:] = {}, []
    FAIL_PUT.clear()
    INDEX = {'schema': 2, 'runs': []}
    jsonbin._block_cache.clear()
    keys = []
    for r in recs:
        bid = jsonbin.create_detail_bin(r, name=r['sample_name'])
        INDEX['runs'].append(build_index_entry(jsonbin.fetch_detail_bin(bid), bid))
        keys.append(bid)
    WRITES[:] = []
    return keys


import time as _time                                          # noqa: E402
k1, k2 = store_dur(dur_record('jd1', '261001_DUR-A', '2026-10-01T10:00:00Z', ['bol-a1', '2h-c2', '4h-c2']),
                   dur_record('jd2', '261001_DUR_A', '2026-10-02T10:00:00Z', ['bol-a1', '2h-c2', '4h-c2']))
check_true('durability records stored with their plot data in bins of their own',
           all(BINS[k].get(jsonbin.BLOCKS_KEY) for k in (k1, k2)))
dspec = [{'keys': [k1, k2], 'keep_name': '261001_DUR-A'}]
prep = admin.merge_groups(dspec, prepare=True)
real_time = _time.time
_time.time = lambda: real_time() + 30                       # the review took half a minute
try:
    res = admin.merge_groups(dspec, apply=True, token=prep['token'])
finally:
    _time.time = real_time
check('a durability merge applies after the time the review took', (res['applied'], res['failed']), (True, None))
check('an FC Durability member\'s flag reaches the cards',
      [admin._member(e)['durability'] for e in INDEX['runs']], [True])
k1, k2 = store_dur(dur_record('jd1', '261001_DUR-A', '2026-10-01T10:00:00Z', ['bol-a1', '2h-c2', '4h-c2']),
                   dur_record('jd2', '261001_DUR_A', '2026-10-02T10:00:00Z', ['bol-a1']))
check('an entry holding durability measurements is a durability account, whatever ran last',
      [admin._is_durability(e) for e in (
          {'script': 'Fuel Cell Full Analysis', 'Data': [{'Analysis': 'polcurve', 'step': '150h-c40'}]},
          {'script': 'Fuel Cell Full Analysis', 'Data': [{'Analysis': 'polcurve', 'step': 'c40'}]})], [True, False])
raises('values from another run are not offered for durability',
       lambda: admin.merge_groups([{'keys': [k1, k2], 'keep_name': '261001_DUR-A', 'prefer': k1}]), 'FC Durability')
pd = admin.merge_groups([{'keys': [k1, k2], 'keep_name': '261001_DUR-A'}])['groups'][0]
check('a later, partial durability run displaces the earlier one\'s measurements, and the preview says which',
      (pd['units_dropped'], pd['units_after']), ([['polcurve', '2h-c2'], ['polcurve', '4h-c2']], 1))

# An electrolyzer record stored under earlier rules is re-filed by a merge,
# its data kept: the review must not call its units dropped.
FIX = json.loads((Path(__file__).resolve().parent / 'fixtures' / 'elx_eras_store.json').read_text(encoding='utf-8'))
r6 = copy.deepcopy(FIX['records']['BIN006'])
attach_sidecars(r6, r6.pop('plots'))
r6b = copy.deepcopy(r6)
r6b.update(sample_name=r6['sample_name'] + '-copy', job_id='j-copy', timestamp='2026-10-08T10:00:00Z')
store(r6, r6b)
pe = admin.merge_groups([{'keys': ['B1', 'B2'], 'keep_name': r6['sample_name']}])['groups'][0]
check('units re-filed under the current rules are not reported dropped', pe['units_dropped'], [])

# The older single-group call follows the kept name's date too.
store(D1, D2)
admin.merge_duplicate_group(['B1', 'B2'], '261118_PX4-C2-BOL', apply=True)
check('the single-group merge still works, under the kept name',
      [(e['sample_name'], e['run_date']) for e in INDEX['runs']], [('261118_PX4-C2-BOL', '2026-11-18')])


# ═════════════════════════════════════════════════════════════════════
print("compare")
store(A, B)
c = admin.compare_pair('B1', 'B2', {'loading': ['ignored', ''], 'scan_rate': ['Scan Rate (V/s)', '']})
check('a pair compared in full', (c['a']['sample_name'], c['comparison']['agreed'],
                                  c['comparison']['differed'], c['comparison']['differences_total'],
                                  c['files']['both'][:2]),
      ('261125_AB7-M2-Baseline', 14, 9, 9, ['cv_b5.csv', 'cv_c5.csv']))
raises('an unknown sample', lambda: admin.compare_pair('B1', 'B9'), 'scan again')
raises('one sample with itself', lambda: admin.compare_pair('B1', 'B1'), 'two different')


# ═════════════════════════════════════════════════════════════════════
print("routes")
import app.main as portal                                         # noqa: E402

check('a run\'s settings, as its form declares them',
      portal._settings_of('Fuel Cell ECSA', {'sample_name': 'S', 'geo_area': '5', 'loading': 0.2,
                                             'stand': 'FCTS 1', 'image_format': 'png', 'nope': 1}),
      {'geo_area': 5.0, 'loading': 0.2})
check('none for a script with no form', portal._settings_of('No Such Script', {'a': 1}), None)
check('a digest as the record keeps it', portal.file_digest(b'abc'), file_digest(b'abc'))
labels = portal._setting_labels()
check('setting labels come from the forms', labels.get('loading', [''])[0], 'Cathode Pt Loading (mg/cm²)')
store(A, B)
out = portal.admin_merge_groups({'code': 'code', 'groups': [
    {'keys': ['B1', 'B2'], 'keep_name': '261125_AB7-M2-Baseline'}], 'prepare': True})
check_true('merge-groups prepares through the route', bool(out.get('token')) and bool(out.get('backup')))
out2 = portal.admin_merge_groups({'code': 'code', 'groups': [
    {'keys': ['B1', 'B2'], 'keep_name': '261125_AB7-M2-Baseline'}], 'apply': True, 'token': out['token']})
check('and applies', (out2['applied'], len(INDEX['runs'])), (True, 1))
try:
    portal.admin_merge_groups({'code': 'code', 'groups': 'x'})
    check('groups must be a list', 'accepted', 'refused')
except portal.HTTPException as e:
    check('groups must be a list', e.status_code, 400)
try:
    portal.admin_merge_groups({'code': 'wrong', 'groups': []})
    check('the code is required', 'accepted', 'refused')
except portal.HTTPException as e:
    check('the code is required', e.status_code in (401, 403), True)
store(A, B)
m = portal.admin_not_duplicates({'code': 'code', 'pairs': [['B1', 'B2']], 'note': 'n'})
check('marks through the route', m['marked'], 1)
u = portal.admin_not_duplicates_undo({'code': 'code', 'keys': ['B1', 'B2']})
check('and undoes', (u['removed'], 'not_duplicates' in INDEX), (True, False))
c = portal.admin_compare({'code': 'code', 'a': 'B1', 'b': 'B2'})
check('compares through the route', c['comparison']['differed'], 9)
try:
    portal.admin_compare({'code': 'code', 'a': 'B1', 'b': 'B7'})
    check('a bad compare is a 400', 'accepted', 'refused')
except portal.HTTPException as e:
    check('a bad compare is a 400', e.status_code, 400)

from concurrent.futures import Future                          # noqa: E402
seen_push = {}
real_push = jsonbin.push_job_metrics
jsonbin.push_job_metrics = lambda **kw: seen_push.update(kw) or {'pushed': False, 'reason': 'test'}
try:
    portal.jobs['jPush'] = {'job_id': 'jPush', 'status': 'running', 'script': 'Fuel Cell ECSA',
                            'input_files': ['P/cv.csv'],
                            'params': {'sample_name': '261201_P', 'loading': '0.3', 'image_format': 'png'}}
    portal.job_digests['jPush'] = {'P/cv.csv': 'feed'}
    fut = Future()
    fut.set_result({'output_files': ['x.png'], 'output_groups': {}, 'script_result': {},
                    'sample_name': '261201_P'})
    portal._on_job_done('jPush', fut)
    portal.push_executor.submit(lambda: None).result()
finally:
    jsonbin.push_job_metrics = real_push
check('a finished job is pushed with its settings and its files\' digests',
      (seen_push.get('params'), seen_push.get('file_digests')), ({'loading': 0.3}, {'P/cv.csv': 'feed'}))
check('and the digests go once the job is done', 'jPush' in portal.job_digests, False)
portal.jobs['jFail'] = {'job_id': 'jFail', 'status': 'running', 'script': 'Fuel Cell ECSA',
                        'input_files': ['P/cv.csv'], 'params': {}}
portal.job_digests['jFail'] = {'P/cv.csv': 'feed'}
fut = Future()
fut.set_exception(RuntimeError('no data'))
portal._on_job_done('jFail', fut)
check('a job that failed too', ('jFail' in portal.job_digests, portal.jobs['jFail']['status']), (False, 'failed'))

# An upload: the digests are kept beside the job, never in what a poll sends.
from fastapi.testclient import TestClient                       # noqa: E402
os.environ['SIGNIN'] = 'off'


class _NoRun:
    def submit(self, *a, **k):
        return Future()                                         # the analysis is not run


real_ex = portal.executor
portal.executor = _NoRun()
try:
    up = TestClient(portal.app).post('/api/upload', data={'script': 'Fuel Cell ECSA',
                                                          'params': json.dumps({'sample_name': '261201_UP'})},
                                     files=[('files', ('cv.csv', b'1,2\n3,4\n', 'text/csv'))])
finally:
    portal.executor = real_ex
jid = up.json().get('job_id')
check('an upload keeps its files\' digests for the push, outside the job',
      (up.status_code, portal.job_digests.get(jid), 'input_digests' in portal.jobs.get(jid, {})),
      (200, {'cv.csv': file_digest(b'1,2\n3,4\n')}, False))

print(f"\n{_passed} passed, {_failed} failed")
sys.exit(1 if _failed else 0)
