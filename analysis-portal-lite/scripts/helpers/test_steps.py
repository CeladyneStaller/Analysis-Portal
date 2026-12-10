"""A stored plot's conditions read from the name its script wrote (December 9, 2026).

The server renames every output a job keeps {sample name}-{script's short label}-{its own name}
(app.main._run_job), and the store read each plot's step (and temperature, RH, flows) from the whole name. A
sample named with a step-shaped token gave every plot of its runs that step: 261210_CT9_Q4_BOL filed everything
under q4, a run with no sample name everything under its first file's step, and a re-run of one step then displaced
the sample's other steps. Now the conditions are read past the prefix, which ends after the name's one short label
between hyphens (record.output_name); any other name is read whole, as before. A name is read by itself alone, never
with the record's sample name, which a rename or a merge changes. A record stored before is re-filed when it is next
merged (record.normalise_steps), and an admin or command-line merge's index entry gains the units it re-files.

Sample names used: 261210_CT9_Q4_BOL, and CT9-EIS-Q4_BOL (a script's label between hyphens: read whole).

  1. output_name, reading_name, name_conditions, label_in_name.
  2. plot_conditions, build_detail_record, normalise_steps.
  3. End to end through the server's own job function: Full Analysis on invented ECSA CVs.
  4. Records stored before this, merged with a new run; renamed and merged samples; admin and command-line merges.
  5. Pushes to a mocked store.
  6. Comparisons.
  7. The short labels as scripts/__init__.py has them.
  8. Breaks of the patch that these checks must catch (each run in a copy of the tree).

Every name and number is invented.
Run:  PYTHONPATH=. python scripts/helpers/test_steps.py   (--no-mutants: sections 1-7 only)
"""
import ast
import contextlib
import copy
import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix='steps_'))
os.environ.setdefault('MPLBACKEND', 'Agg')
os.environ['JOBS_DIR'] = str(TMP / 'jobs')
os.environ.update(JSONBIN_API_KEY='test', JSONBIN_COLLECTION_ID='COLL', JSONBIN_INDEX_BIN_ID='INDEX',
                  ADMIN_CODE='code', SIGNIN='off')
import numpy as np                                                       # noqa: E402

passed = failed = 0
QUIET = '--quiet' in sys.argv


def check(name, got, want):
    global passed, failed
    if got == want:
        passed += 1
    else:
        failed += 1
        if not QUIET:
            print(f'  FAIL {name}\n       got  {got!r}\n       want {want!r}')


with contextlib.redirect_stdout(io.StringIO()):
    import app.main as portal
    import scripts as SCRIPTS
    import scripts.compare_polcurves as CP
    from scripts.ecsa_analysis import generate_synthetic_cv
    from scripts.helpers import admin, jsonbin, record as REC, xlsx_export as XL

Q4, EIS = '261210_CT9_Q4_BOL', 'CT9-EIS-Q4_BOL'
SAMPLES = (Q4, EIS)
FA = 'Fuel Cell Full Analysis'


# ── 1. The name a script wrote ───────────────────────────────────────────────────────────────────────────────────
print('1. output_name')
E26 = f'{EIS}-FCAnalysis-eis_b26_S_GEIS'
HOLD = 'S-FCAnalysis-ocv_c3_S_Hold-OCV-test_80Cell'
cases = [
    ('the job prefix: the name\'s one short label between hyphens ends it', f'{Q4}-FCAnalysis-ecsa_b3_S_ECSA',
     'ecsa_b3_S_ECSA'),
    ('… a name merged in from a sample whose name starts another\'s', 'S-x-b2_foo-FCAnalysis-ecsa_b3', 'ecsa_b3'),
    ('two short labels between hyphens (one in the sample\'s name): whole', E26, E26),
    ('… one in a file\'s name: whole', HOLD, HOLD),
    ('a label the list lacks: whole', 'S_Q4-NewTool-ecsa_b3', 'S_Q4-NewTool-ecsa_b3'),
    ('a job with only a label', 'FCAnalysis-ecsa_b3_S_ECSA', 'ecsa_b3_S_ECSA'),
    ('a longer label than another\'s', 'S-PolCurveDown-polcurve_b5_80C', 'polcurve_b5_80C'),
    ('the script\'s own name keeps its hyphens', f'{Q4}-FCAnalysis-ecsa_b3_80Cell-100RH', 'ecsa_b3_80Cell-100RH'),
    ('a name with no prefix, as it is', 'polcurve_b14_80C_100RH', 'polcurve_b14_80C_100RH'),
    ('… a hyphen in it no label', 'a4_CV-500mVs_80C-100RH', 'a4_CV-500mVs_80C-100RH'),
    ('a label not between hyphens', 'ECSA_b3', 'ECSA_b3'),
    ('… nor one ending a word', 'S-MyECSA-ecsa_b3', 'S-MyECSA-ecsa_b3'),
    ('… nor one starting a word', 'S-FCAnalysisX-ecsa_b3', 'S-FCAnalysisX-ecsa_b3'),
    ('nothing', '', ''),
]
for label, name, want in cases:
    check(f'output_name: {label}', REC.output_name(name), want)
ELX = '260727_A1_E0-ElxPolCurve-polcurve'
check('reading_name: an electrolyzer script\'s plot read whole, as always (its cell is the sample\'s), by either '
      'label; a fuel-cell one past its prefix',
      [REC.reading_name(ELX), REC.name_conditions(ELX).get('step'),
       REC.written_by_electrolyzer('S_A1-ElxDurability-elx_dur'), REC.written_by_electrolyzer('S-FCAnalysis-ecsa_b3'),
       REC.reading_name(f'{Q4}-FCAnalysis-ecsa_b3')],
      [ELX, 'a1', True, False, 'ecsa_b3'])
check('name_conditions: the step, temperature, RH and flows past the prefix, from a path, with an extension',
      REC.name_conditions(f'dir/{Q4}-FCAnalysis-ecsa_b3_S_ECSA_80Cell-100RH_0.05WH2-0.05WN2.png'),
      {'step': 'b3', 'T_C': 80.0, 'RH_pct': 100.0, 'H2_slpm': 0.05, 'N2_slpm': 0.05})
WILD = '261210_A1_95C_40RH_0.4WH2_0.6V'
WILD_NAME = f'{WILD}-PolCurve-polcurve_c5_S_PolarizationCurve_60Cell-80RH_0.2WH2-0.2WA'
check('… a sample whose name gives a temperature, RH, flow and voltage: none of them', REC.name_conditions(WILD_NAME),
      {'step': 'c5', 'T_C': 60.0, 'RH_pct': 80.0, 'H2_slpm': 0.2, 'Air_slpm': 0.2})
check('… what the whole name read', REC.parse_conditions(WILD_NAME),
      {'step': 'a1', 'T_C': 95.0, 'RH_pct': 40.0, 'H2_slpm': 0.4, 'Air_slpm': 0.2, 'V_setpoint': 0.6})
check('a label is read as it is (parse_conditions)', REC.parse_conditions('b3_S_ECSA_80Cell')['step'], 'b3')
check('label_in_name: a row\'s label in the script\'s name, not the job\'s prefix (a job named for its first file); '
      'in a name read whole, the whole name as before',
      [REC.label_in_name('b3_S_ECSA', 'b3_S_ECSA-FCAnalysis-ecsa_b5_S_ECSA'),
       REC.label_in_name('b3_S_ECSA', 'b3_S_ECSA-FCAnalysis-ecsa_b3_S_ECSA'),
       REC.label_in_name('a1_x', 'polcurve_za1_x'), REC.label_in_name('a1_x', 'polcurve_a1_x'),
       REC.label_in_name('CT9', E26)],
      [False, True, False, True, True])


# ── 2. plot_conditions, build_detail_record and normalise_steps ──────────────────────────────────────────────────
print('2. plot_conditions, build_detail_record, normalise_steps')
for s in SAMPLES:
    check(f'plot_conditions, {s}: the step of the script\'s name',
          REC.plot_conditions(f'{s}-FCAnalysis-ecsa_b3_S_ECSA').get('step'), 'b3')
    check(f'… a plot with no step: none (was q4)', REC.plot_conditions(f'{s}-FCAnalysis-ecsa_batch_overlay').get('step'),
          None)
check('… a durability plot declaring conditions but no step: none',
      REC.plot_conditions(f'{Q4}-FCDurability-fcdur_ocv_vs_time',
                          {'metadata': {'conditions': {'hold_current_A_cm2': 0.0}}}).get('step'), None)
check('… a declared step wins', REC.plot_conditions(f'{Q4}-FCDurability-ecsa_a3_bol_S_ECSA',
      {'metadata': {'conditions': {'step': 'bol-a3'}}}).get('step'), 'bol-a3')
check('an electrolyzer plot read whole, as before: by its type, and by its job\'s prefix (Jul 27\'s typed as fuel-cell '
      'plots)',
      [REC.plot_conditions('S_A1_E0-FCAnalysis-elx_polcurve_80C', {'plot_type': 'elx_polcurve', 'metadata': {}}),
       REC.plot_conditions(ELX, {'plot_type': 'polcurve', 'metadata': {}}), REC.plot_conditions(ELX)],
      [{'step': 'a1', 'T_C': 80.0}, {'step': 'a1'}, {'step': 'a1'}])


def sidecar(plot_type, declared=None):
    return {'plot_type': plot_type, 'data': {'axes': []}, 'metadata': {'conditions': declared} if declared else {}}


def outputs(d, sample, short, names):
    """An output folder as a job leaves it: each plot's data under its prefixed name."""
    shutil.rmtree(d, ignore_errors=True)
    (d / '_plot_data').mkdir(parents=True)
    for name, plot_type in names:
        (d / '_plot_data' / f'{sample}-{short}-{name}.json').write_text(json.dumps(sidecar(plot_type)))
    return d


def steps_of(rec):
    return sorted((b, REC.output_name(n), (m.get('conditions') or {}).get('step'))
                  for b, ps in rec['metrics'].items() for n, m in ps.items())


for s in SAMPLES:
    d = outputs(TMP / 'rec', s, 'FCAnalysis', [('ecsa_b3_S_ECSA_80Cell-100RH', 'ecsa_hupd'),
                                               ('eis_b26_S_GEIS_80Cell-100RH', 'eis_nyquist')])
    rec = REC.build_detail_record(job_id='j', sample_name=s, script=FA,
                                  timestamp='2026-12-09T10:00:00Z', input_files=[], output_dir=d)
    check(f'build_detail_record, {s}: each plot its own step',
          sorted((b, n.rsplit('Analysis-', 1)[-1], st) for b, n, st in steps_of(rec)),
          [('ecsa', 'ecsa_b3_S_ECSA_80Cell-100RH', 'b3'), ('eis', 'eis_b26_S_GEIS_80Cell-100RH', 'b26')])
check('jsonbin: a stored plot\'s step as its plot data is keyed',
      [jsonbin._plot_step_of(f'{s}-FCAnalysis-ecsa_b3_S_ECSA') for s in SAMPLES], ['b3', 'b3'])


def stored_before(rec):
    """A record as the whole-name reading filed it: each plot's conditions read off its whole name, the job's
    prefix included, then what its sidecar declares (every plot of these runs declares nothing)."""
    old = copy.deepcopy(rec)
    for plots in old['metrics'].values():
        for name, m in plots.items():
            m['conditions'] = REC.parse_conditions(name)
    return old


# A record as stored before, filed under the whole names' reading or under other rules.
DUR = f'{WILD}-FCDurability-fcdur_ecsa_vs_time_60Cell'
B7, B8 = f'{WILD}-FCAnalysis-ecsa_b7_S_ECSA_60Cell', f'{WILD}-FCAnalysis-ecsa_b8_S_ECSA_60Cell'
ELX_FC = 'S_A1_E0-FCAnalysis-elx_polcurve_80C'
base = {'sample_name': Q4, 'metrics': {
    'ecsa': {f'{Q4}-FCAnalysis-ecsa_b3_S_ECSA_80Cell': {'conditions': {'step': 'q4', 'T_C': 80.0}},
             f'{Q4}-FCAnalysis-ecsa_b5_S_ECSA_80Cell': {'conditions': {'step': 'x9', 'T_C': 80.0}},
             f'{Q4}-FCDurability-ecsa_a3_bol_S_ECSA': {'conditions': {'step': 'bol-a3'}},
             # a measurement kept from a sample renamed, its sidecar in a characterization's bin (not in hand): FC
             # Durability declared its step; its temperature came from the old name
             f'{WILD}-FCDurability-ecsa_a5_bol_S_ECSA': {'conditions': {'step': 'bol-a5', 'T_C': 95.0}},
             # kept from a sample renamed: B7's sidecar not in hand, B8's in hand
             B7: {'conditions': REC.parse_conditions(B7)}, B8: {'conditions': REC.parse_conditions(B8)},
             # an own name that starts with its step: the whole name gives none
             '261210_CT9-ECSA-b3_S_ECSA_80Cell': {'conditions': {'T_C': 80.0}},
             '261210_CT9-ECSA-b4_S_ECSA_80Cell': {'conditions': {'step': 'x2', 'T_C': 80.0}},
             # a prefix that can't be told
             'CT9-EIS-A_Q4_BOL-FCAnalysis-ecsa_b9_S_ECSA': {'conditions': {'step': 'q4'}}},
    'polcurve': {ELX: {'conditions': {'step': 'a1'}}},
    'fc_durability': {DUR: {'conditions': {'step': 'a1', 'T_C': 95.0}}},
    'elx_polcurve': {'260714_A1_E0-ElxPolCurve-elx_polcurve_80C': {'conditions': {'step': 'a1', 'T_C': 80.0}},
                     ELX_FC: {'conditions': {'step': 'a1', 'T_C': 80.0}}}}}
REC.attach_sidecars(base, {DUR: sidecar('fcdur_ecsa_vs_time', {'T_C': 95.0}), B8: sidecar('ecsa_hupd')})
fixed = REC.normalise_steps(base)
got = {n: m['conditions'] for ps in fixed['metrics'].values() for n, m in ps.items()}
check('normalise_steps: a step the sample\'s name gave re-filed under the plot\'s own name\'s',
      got[f'{Q4}-FCAnalysis-ecsa_b3_S_ECSA_80Cell'], {'step': 'b3', 'T_C': 80.0})
check('… a step stored under other rules, a durability step, a declared temperature: as stored; a temperature the '
      'old name gave a measurement, taken off',
      [got[f'{Q4}-FCAnalysis-ecsa_b5_S_ECSA_80Cell'], got[f'{Q4}-FCDurability-ecsa_a3_bol_S_ECSA'],
       got[f'{WILD}-FCDurability-ecsa_a5_bol_S_ECSA'], got[DUR]],
      [{'step': 'x9', 'T_C': 80.0}, {'step': 'bol-a3'}, {'step': 'bol-a5'}, {'T_C': 95.0}])
check('… its sidecar in hand or not: every condition its name gives, alike', [got[B7], got[B8]],
      [{'step': 'b7', 'T_C': 60.0}, {'step': 'b8', 'T_C': 60.0}])
check('… an own name\'s step the whole name doesn\'t give: added; one stored under other rules kept',
      [got['261210_CT9-ECSA-b3_S_ECSA_80Cell'], got['261210_CT9-ECSA-b4_S_ECSA_80Cell']],
      [{'T_C': 80.0, 'step': 'b3'}, {'step': 'x2', 'T_C': 80.0}])
check('… a name whose prefix can\'t be told, and electrolyzer plots (by name in a fuel-cell bucket, by bucket): as stored',
      [got['CT9-EIS-A_Q4_BOL-FCAnalysis-ecsa_b9_S_ECSA'], got[ELX], got[ELX_FC],
       got['260714_A1_E0-ElxPolCurve-elx_polcurve_80C']],
      [{'step': 'q4'}, {'step': 'a1'}, {'step': 'a1', 'T_C': 80.0}, {'step': 'a1', 'T_C': 80.0}])
check('… as a new run of that plot would be filed', REC.plot_conditions(DUR, REC.decode_sidecars(base)[DUR]),
      {'T_C': 95.0})
# A cleaning stored before under a name that gives a temperature: its all-cycles figure's plot data is never stored,
# its diagnostics figure's is; re-filed alike, the step is one unit, as a fresh run files it.
S95 = '261210_CT9_95C'
CYC, DIA = f'{S95}-FCAnalysis-cleaning_cycles_c2_S_EClean_80Cell', f'{S95}-FCAnalysis-cleaning_diagnostics_c2_S_EClean_80Cell'
clean = {'sample_name': S95, 'metrics': {'cleaning': {CYC: {'conditions': REC.parse_conditions(CYC)},
                                                      DIA: {'conditions': REC.parse_conditions(DIA)}}}}
REC.attach_sidecars(clean, {DIA: sidecar('cleaning_diagnostics')})
norm = REC.normalise_steps(clean)
check('a cleaning stored before under a name giving 95 °C, one figure\'s plot data stored: both figures at 80 °C, '
      'one unit', ([m['conditions'] for m in norm['metrics']['cleaning'].values()],
                   [(u['Analysis'], u['step']) for u in REC.build_index_entry(norm, 'B')['Data']]),
      ([{'step': 'c2', 'T_C': 80.0}] * 2, [('cleaning', 'c2')]))
check('… the record left as it is (the same object) when nothing needs it', REC.normalise_steps(fixed) is fixed, True)
check('… the one it was given untouched', base['metrics']['ecsa'][f'{Q4}-FCAnalysis-ecsa_b3_S_ECSA_80Cell'],
      {'conditions': {'step': 'q4', 'T_C': 80.0}})


# ── 3. End to end, through the server's own job function ─────────────────────────────────────────────────────────
print('3. end to end')
FOUR = 'Time Stamp,Counter Electrode Voltage,Working Electrode Voltage,Current'


def ecsa_cv(path, cm2):
    """An ECSA CV as an FCTS station logs one (current in A), three cycles at 50 mV/s."""
    np.random.seed(1)
    V1, I1 = generate_synthetic_cv(ecsa_cm2=cm2, geo_area=5.0, scan_rate=0.05)
    V, I = np.tile(V1, 3), np.tile(I1, 3)
    t = 0.5 + np.r_[0.0, np.cumsum(np.abs(np.diff(V)) / 0.05)]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w') as fh:
        fh.write(FOUR + '\n')
        fh.writelines(f'{a:.6f},1e-05,{v:.6f},{c:.8g}\n' for a, v, c in zip(t, V, I))


STEM = '{}_S_ECSA_80Cell-100RH_0.05WH2-0.05WN2'
B35 = [('b3', 560.0), ('b5', 520.0)]


def job(name, sample, steps, stem=STEM):
    """Full Analysis on one ECSA CV a step, as the server runs a job: its result, record and output folder."""
    inp, out = TMP / name / 'in', TMP / name / 'out'
    shutil.rmtree(TMP / name, ignore_errors=True)
    for step, cm2 in steps:
        ecsa_cv(inp / f'{stem.format(step)}.csv', cm2)
    out.mkdir(parents=True)
    with contextlib.redirect_stdout(io.StringIO()):
        res = portal._run_job('j-' + name, FA, str(inp), str(out),
                              {'sample_name': sample, 'geo_area': '5.0', 'loading': '0.2', 'image_format': 'png'})
        rec = REC.build_detail_record(job_id='j-' + name, sample_name=res['sample_name'],
                                      script=FA, timestamp='2026-12-09T10:00:00Z',
                                      input_files=[], output_dir=out, summary=res['script_result'].get('summary'))
    return res, rec, out


def units(rec):
    return sorted((u.get('Analysis'), u.get('step')) for u in REC.build_index_entry(rec, 'BIN').get('Data', []))


def values_of(rec):
    """{step: its index unit's values}."""
    return {u.get('step'): u.get('key_values') or {} for u in REC.build_index_entry(rec, 'BIN').get('Data', [])}


def own(name):
    """A plot's name past its job's prefix, for these Full Analysis jobs, whatever their sample's name."""
    return name.rsplit('Analysis-', 1)[-1]


for s in SAMPLES:
    res, rec, _ = job('e2e', s, [('b3', 560.0), ('b5', 520.0)])
    check(f'{s}: each plot its own step, the overlay none', sorted((b, own(n), st) for b, n, st in steps_of(rec)),
          [('ecsa', STEM.format('ecsa_b3'), 'b3'), ('ecsa', STEM.format('ecsa_b5'), 'b5'), ('ecsa', 'ecsa_batch_overlay', None)])
    check(f'… its index units', units(rec), [('ecsa', 'b3'), ('ecsa', 'b5')])
res, rec, _ = job('blank', '', [('b3', 560.0), ('b5', 520.0)])
check('a job with no sample name, named for its first file', res['sample_name'], 'b3_S_ECSA_80Cell-1')
check('… each plot its own step, not the first file\'s', units(rec), [('ecsa', 'b3'), ('ecsa', 'b5')])
res, rec, _ = job('blank_short', '', [('b3', 560.0), ('b5', 520.0)], stem='{}_S_ECSA')
vals = values_of(rec)
check('a job with no sample name and short file names, named for its first file whole', res['sample_name'], 'b3_S_ECSA')
check('… each step its own file\'s values, not the first\'s',
      (sorted(vals), bool(vals.get('b3')), vals.get('b3') != vals.get('b5')), (['b3', 'b5'], True, True))
res, rec, _ = job('blank_c', '', [('c3', 560.0), ('c5', 520.0)], stem='{}_S_ECSA')
check('… its spreadsheet\'s Summary sheet: each row its own step, the first file\'s too (its batch overlay\'s name '
      'sorts first and starts with that file\'s name)', [r[:2] for r in XL._summary_table(rec, 'ecsa')[1]],
      [['c3_S_ECSA', 'c3'], ['c5_S_ECSA', 'c5']])


# ── 4. Records stored before this, merged ────────────────────────────────────────────────────────────────────────
print('4. records stored under the old reading; renamed and merged samples')


def rows_of(rec):
    return sorted(str(r.get('Label', ''))[:2] for r in rec.get('summary') or [])


def data_of(rec):
    return sorted(own(n)[:7] for n in REC.decode_sidecars(rec))


def fate(rec):
    """(its units, its rows' steps, its plot data's names): what a merge keeps of each, which must agree."""
    return units(rec), rows_of(rec), data_of(rec)


def eis_record(sample):
    d = outputs(TMP / 'eis_run', sample, 'FCAnalysis', [('eis_b26_S_GEIS_80Cell-100RH', 'eis_nyquist')])
    return REC.build_detail_record(job_id='je', sample_name=sample, script=FA, timestamp='2026-12-09T11:00:00Z',
                                   input_files=[], output_dir=d)


KEPT = ([('ecsa', 'b3'), ('ecsa', 'b5')], ['b3', 'b5'], ['ecsa_b3', 'ecsa_b5', 'ecsa_ba'])
KEPT_Q4 = ([('ecsa', 'b3'), ('ecsa', 'b5'), ('ecsa', 'q4')], ['b3', 'b5', 'q4'], ['ecsa_b3', 'ecsa_b5', 'ecsa_ba', 'ecsa_q4'])
STORED_BEFORE = {}
for s in SAMPLES:
    _, full, _ = job('full', s, B35)
    _, b3_run, _ = job('b3', s, [('b3', 540.0)])
    _, q4_run, _ = job('q4', s, [('q4', 500.0)])
    old = STORED_BEFORE[s] = stored_before(full)
    if s == EIS:
        check('stored before, a sample whose name has a script\'s label between hyphens: read whole, as then, and '
              'right (its Q4 follows a hyphen)', units(old), [('ecsa', 'b3'), ('ecsa', 'b5')])
    else:
        check(f'stored before, {s}: every unit q4', sorted(set(units(old))), [('ecsa', 'q4')])
    check(f'{s}, stored before, then b3 alone again: b5 kept, its plot, its row and its plot data',
          fate(REC.merge_detail_record(old, b3_run)), KEPT)
    check(f'… then a run of a real step q4: b3 and b5 kept, each with its row and plot data',
          fate(REC.merge_detail_record(old, q4_run)), KEPT_Q4)
    check(f'… then another analysis: its ECSA units set right too',
          units(REC.merge_detail_record(old, eis_record(s))),
          [('ecsa', 'b3'), ('ecsa', 'b5'), ('eis', 'b26')])
check('a stored record merged into nothing (the first of a duplicate group): set right',
      units(REC.merge_detail_record(None, STORED_BEFORE[Q4])), [('ecsa', 'b3'), ('ecsa', 'b5')])
_, blank, _ = job('blank_old', '', B35)
old_blank = stored_before(blank)
check('a job with no sample name, stored before: everything under its first file\'s step', sorted(set(units(old_blank))),
      [('ecsa', 'b3')])
_, b3_blank, _ = job('blank_b3', '', [('b3', 540.0)])
check('… then b3 again (named for it again): b5 kept, its plot, its row and its plot data',
      fate(REC.merge_detail_record(old_blank, b3_blank)), KEPT)

# Renamed: the admin changes the record's name; its plots keep theirs.
NEW = '261210_CT9_BOL'
_, new_q4, _ = job('new_q4', NEW, [('q4', 500.0)])
_, new_b3, _ = job('new_b3', NEW, [('b3', 540.0)])
_, eis_full, _ = job('eis_full', EIS, B35)
renamed = dict(copy.deepcopy(eis_full), sample_name=NEW)
m1 = REC.merge_detail_record(renamed, eis_record(NEW))
check('stored since, named with a script\'s label between hyphens, renamed, then another analysis: b3 and b5 as '
      'stored', units(m1), [('ecsa', 'b3'), ('ecsa', 'b5'), ('eis', 'b26')])
check('… then a run of a real step q4: b3 and b5 kept, each with its row and plot data',
      fate(REC.merge_detail_record(m1, new_q4)),
      (KEPT_Q4[0] + [('eis', 'b26')], KEPT_Q4[1], KEPT_Q4[2] + ['eis_b26']))
check('stored before under a Q4 name, renamed, then b3 again: re-filed (its prefix is told by its one label), b5 '
      'kept', fate(REC.merge_detail_record(dict(STORED_BEFORE[Q4], sample_name=NEW), new_b3)), KEPT)

# Admin › Duplicates: a run pushed before with no sample name (named for its first file), merged into the sample.
BLANK = 'b3_S_ECSA_80Cell-1'
rec_a, rec_b = stored_before(blank), eis_record('261210_CT9')
by_key = {'BIN_A': REC.build_index_entry(rec_a, 'BIN_A'), 'BIN_B': REC.build_index_entry(rec_b, 'BIN_B')}
by_key['BIN_A']['timestamp'], by_key['BIN_B']['timestamp'] = '2026-11-01T10:00:00Z', '2026-12-09T10:00:00Z'
with contextlib.redirect_stdout(io.StringIO()):
    plan = admin._plan_group({'n': 1, 'keys': ['BIN_A', 'BIN_B'], 'keep_name': '261210_CT9', 'new_name': False,
                              'prefer': None}, by_key, {'BIN_A': rec_a, 'BIN_B': rec_b})
check('admin merge, a no-name run stored before merged into the sample: the entry lists what the record files, b5 '
      'included; none counted dropped',
      (sorted((u['Analysis'], u['step']) for u in plan['_entry']['Data']), units(plan['_detail']),
       plan['units_dropped']),
      ([('ecsa', 'b3'), ('ecsa', 'b5'), ('eis', 'b26')], [('ecsa', 'b3'), ('ecsa', 'b5'), ('eis', 'b26')], []))
rec_q = STORED_BEFORE[Q4]
by_q = {'BIN_Q': dict(REC.build_index_entry(rec_q, 'BIN_Q'), timestamp='2026-11-01T10:00:00Z'),
        'BIN_E': dict(REC.build_index_entry(eis_record(Q4), 'BIN_E'), timestamp='2026-12-09T10:00:00Z')}
with contextlib.redirect_stdout(io.StringIO()):
    plan_q = admin._plan_group({'n': 1, 'keys': ['BIN_Q', 'BIN_E'], 'keep_name': Q4, 'new_name': False, 'prefer': None},
                               by_q, {'BIN_Q': rec_q, 'BIN_E': eis_record(Q4)})
check('admin merge, a member stored before under a Q4 name: the entry lists b3 and b5, and the preview counts no '
      'unit dropped (q4 is re-filed, not lost)',
      (sorted((u['Analysis'], u['step']) for u in plan_q['_entry']['Data']), plan_q['units_dropped']),
      ([('ecsa', 'b3'), ('ecsa', 'b5'), ('eis', 'b26')], []))
check('… each unit\'s values its own file\'s, as a push writes them',
      {u['step']: u.get('key_values') for u in plan['_entry']['Data'] if u['Analysis'] == 'ecsa'},
      {u['step']: u.get('key_values') for u in REC.build_index_entry(plan['_detail'], 'BIN_B')['Data']
       if u['Analysis'] == 'ecsa'})


class Store:
    """JSONBin in memory (as test_deaths has it): bins and the index."""

    def __init__(self):
        self.index, self.bins = {'schema': 2, 'runs': []}, {}

    def __call__(self, url, method='GET', body=None, extra_headers=None):
        cp = (lambda x: json.loads(json.dumps(x)))
        if method == 'POST':
            bid = f'BIN{len(self.bins) + 1}'
            self.bins[bid] = cp(body)
            return {'record': body, 'metadata': {'id': bid}}
        if method == 'GET':
            bid = next((b for b in self.bins if f'/{b}/' in url), None)
            return {'record': cp(self.bins[bid] if bid else self.index)}
        if method == 'PUT':
            bid = next((b for b in self.bins if url.endswith(f'/{b}')), None)
            if bid:
                self.bins[bid] = cp(body)
            else:
                self.index = cp(body)
            return {'record': body}
        if method == 'DELETE':
            return {}
        raise AssertionError(method)


def cli(script, records, *args):
    """A command-line merge as run on the server, over a store of these records alone: its exit code and output,
    and the store."""
    st = Store()
    for i, (rec, ts) in enumerate(records):
        bid = f'OLD{i + 1}'
        st.bins[bid] = copy.deepcopy(rec)
        st.index['runs'].append(dict(REC.build_index_entry(rec, bid), timestamp=ts))
    saved = sys.argv, jsonbin._request, os.getcwd()
    sys.argv, jsonbin._request = [script, *args], st
    os.chdir(TMP)
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out_:
            try:
                runpy.run_path(str(Path(__file__).resolve().parent / script), run_name='__main__')
                code = 0
            except SystemExit as e:
                code = e.code
    finally:
        sys.argv, jsonbin._request = saved[0], saved[1]
        os.chdir(saved[2])
    return st, code, out_.getvalue()


def cli_units(st, sample):
    (e,) = [r for r in st.index['runs'] if r.get('sample_name') == sample]
    return (sorted((u['Analysis'], u['step']) for u in e['Data']),
            units(dict(st.bins[e['bin_id']], sample_name=sample)))


# migrate_samples: one name's two entries, the older stored before (every plot under q4).
MIG = '261213_CT9_Q4_MIG'
_, mig_full, _ = job('mig', MIG, B35)
st, code, out = cli('migrate_samples.py', [(stored_before(mig_full), '2026-11-01T10:00:00Z'),
                                          (eis_record(MIG), '2026-12-09T10:00:00Z')], '--apply')
check('migrate_samples: one name\'s two entries, the older stored before: its entry lists what its record files',
      (code, cli_units(st, MIG)),
      (0, ([('ecsa', 'b3'), ('ecsa', 'b5'), ('eis', 'b26')], [('ecsa', 'b3'), ('ecsa', 'b5'), ('eis', 'b26')])))
# find_duplicates: one sample stored before under two names, each with every plot under q4.
DA, DB = '261214_CT9_Q4_DUP', '261214_CT9_Q4_DUP2'
_, dup_a, _ = job('dup_a', DA, B35)
_, dup_b, _ = job('dup_b', DB, B35)
st, code, out = cli('find_duplicates.py', [(stored_before(dup_a), '2026-11-01T10:00:00Z'),
                                          (stored_before(dup_b), '2026-11-02T10:00:00Z')],
                    '--apply', '--group', '1', '--keep-name', DA)
check('find_duplicates: one sample stored before under two names, merged: its entry lists what its record files',
      (code, cli_units(st, DA)), (0, ([('ecsa', 'b3'), ('ecsa', 'b5')], [('ecsa', 'b3'), ('ecsa', 'b5')])))


# ── 5. Pushes to a mocked store ──────────────────────────────────────────────────────────────────────────────────
print('5. pushes')
STORE = Store()
jsonbin._request = STORE


def push(name, sample, steps):
    res, _, out = job(name, sample, steps)
    with contextlib.redirect_stdout(io.StringIO()):
        return jsonbin.push_job_metrics(job_id='j-' + name, sample_name=sample, script=FA,
                                        output_dir=out, input_files=[], summary=res['script_result'].get('summary'),
                                        stand='FCTS 2')


def stored(sample):
    entry = next(r for r in STORE.index['runs'] if r.get('sample_name') == sample)
    rec = STORE.bins[entry['bin_id']]
    return sorted({(u.get('Analysis'), u.get('step')) for u in entry.get('Data', [])}), rec


for s in SAMPLES:
    p1, p2, p3 = push('p1', s, B35), push('p2', s, [('b3', 540.0)]), push('p3', s, [('q4', 500.0)])
    idx, rec = stored(s)
    check(f'{s}: three pushes (b3 and b5; b3; a real q4)', [p.get('pushed') for p in (p1, p2, p3)], [True] * 3)
    check(f'… the index: b3, b5 and q4', idx, [('ecsa', 'b3'), ('ecsa', 'b5'), ('ecsa', 'q4')])
    check(f'… the record keeps each step\'s plot, row and plot data', fate(rec), KEPT_Q4)
# A record the store holds from before this: one push of b3 sets the whole sample right.
OLD = '261211_CT9_Q4_OLD'
_, full, _ = job('old_full', OLD, B35)
old = stored_before(full)
STORE.bins['BOLD'] = copy.deepcopy(old)
STORE.index['runs'].append(REC.build_index_entry(old, 'BOLD'))
check('a record from before in the store: its index under q4', stored(OLD)[0], [('ecsa', 'q4')])
push('old_b3', OLD, [('b3', 540.0)])
idx, rec = stored(OLD)
check('… one push of b3: the index under b3 and b5, no q4; b5 kept whole', (idx, fate(rec)),
      ([('ecsa', 'b3'), ('ecsa', 'b5')], KEPT))


# ── 6. Comparisons ───────────────────────────────────────────────────────────────────────────────────────────────
print('6. comparisons')
s = Q4 + '_0.4WH2_80C'
name = f'{s}-FCAnalysis-polcurve_b14_S_PolarizationCurve_60Cell-95RH_0.2WH2-0.2WA.png'
check(f'{s}: a plot\'s conditions, its own step, temperature, RH and flows, not the sample\'s',
      CP._parse_full_conditions(name), {'step': 'b14', 'T': 60.0, 'RH': 95.0, 'H2': 0.2, 'Air': 0.2})
check('… its flows', CP._flows_of(name), [('H2', 0.2, False), ('Air', 0.2, False)])
check('… its label: the sample\'s name, then its own step', CP._build_clean_label(s, name, 'plot_type'),
      f'{s}_b14_60C_95RH')
check('… its signature for Same Conditions', CP._parse_condition_signature(name), 'b_60C_95RH_0o2H2-0o2Air')
name = f'{EIS}-FCAnalysis-polcurve_b14_S_PolarizationCurve_60Cell-95RH_0.2WH2-0.2WA.png'
check('a sample whose name has a script\'s label between hyphens: its plots\' names read whole, as before',
      CP._parse_full_conditions(name), {'step': 'b14', 'T': 60.0, 'RH': 95.0, 'H2': 0.2, 'Air': 0.2})
check('an electrolyzer plot stored without its sidecar: its cell in its signature, as the index reads it',
      CP._parse_condition_signature('260727_A1_E0-ElxPolCurve-polcurve_80C.png'),
      CP._parse_condition_signature('260727_A1_E0_polcurve_80C.png'))


# ── 7. The short labels ──────────────────────────────────────────────────────────────────────────────────────────
print('7. short labels')
src = (ROOT / 'scripts' / '__init__.py').read_text()
i = src.index('SCRIPT_SHORT = {')
shorts = ast.literal_eval(src[i + len('SCRIPT_SHORT = '):src.index('}', i) + 1])
check('record.OUTPUT_SHORTS: every script\'s short label, as scripts/__init__.py has them',
      sorted(REC.OUTPUT_SHORTS), sorted(shorts.values()))
check('… every script the portal registers has one', sorted(n for n in SCRIPTS.SCRIPT_REGISTRY
                                                            if n not in SCRIPTS.SCRIPT_SHORT), [])

# The page reads a plot's name as reading_name does (ownPlotName, its run detail's rows): the same answer on names
# made from samples, labels and own names that hold labels, hyphens and steps.
PAGE = (ROOT / 'app' / 'templates' / 'index.html').read_text()


def page_decl(head):
    """A top-level declaration of the page, from its start to the end of its statement or body."""
    i = PAGE.index('\n' + head) + 1
    if head.startswith('function'):
        depth, j = 0, PAGE.index('{', i)
        while True:
            depth += {'{': 1, '}': -1}.get(PAGE[j], 0)
            if depth == 0:
                return PAGE[i:j + 1]
            j += 1
    return PAGE[i:PAGE.index(';\n', i) + 1]


import random                                                            # noqa: E402
rnd = random.Random(9)
parts = ['CT9', 'Q4', 'EIS', 'OCV', 'S1', 'A1', 'x', 'FCAnalysis', 'ElxPolCurve', 'b3', '80C']
owns = ['ecsa_b3_S_ECSA', 'ocv_c3_S_Hold-OCV-test', 'polcurve_b14_80Cell-95RH', 'elx_polcurve_80C', 'b3_S_ECSA', 'x']
cases = []
for _ in range(400):
    sample = rnd.choice(['_', '-']).join(rnd.sample(parts, rnd.randint(0, 3)))
    short = rnd.choice(list(REC.OUTPUT_SHORTS) + ['NewTool'])
    name = f'{sample}-{short}-{rnd.choice(owns)}' if sample else f'{short}-{rnd.choice(owns)}'
    cases.append(name)
script = (page_decl('const OUTPUT_SHORTS =') + '\n' + page_decl('const OUTPUT_ELX_SHORTS =') + '\n'
          + page_decl('function ownPlotName(') + '\nconst cases = JSON.parse(require("fs").readFileSync(0, "utf8"));\n'
          'process.stdout.write(JSON.stringify(cases.map(n => ownPlotName(n))));')
r = subprocess.run(['node', '-e', script], input=json.dumps(cases), capture_output=True, text=True, timeout=60)
page = json.loads(r.stdout) if r.returncode == 0 else r.stderr
check('the page\'s ownPlotName reads every name as record.reading_name does (400 names)',
      [c for c, p in zip(cases, page if isinstance(page, list) else []) if p != REC.reading_name(c)]
      if isinstance(page, list) else page, [])


# ── 8. Mutants ───────────────────────────────────────────────────────────────────────────────────────────────────
REC_PY, JB_PY, CP_PY = 'scripts/helpers/record.py', 'scripts/helpers/jsonbin.py', 'scripts/compare_polcurves.py'
AD_PY, FD_PY, MS_PY = 'scripts/helpers/admin.py', 'scripts/helpers/find_duplicates.py', 'scripts/helpers/migrate_samples.py'
KEEP = '__import__("scripts.helpers.record", fromlist=["x"]).keep_filed_units(merged_entry, merged_detail)'
MUTANTS = [
    (REC_PY, 'no prefix taken off', "    return name[cuts[0][1]:] if len(cuts) == 1 else name", '    return name'),
    (REC_PY, 'a short label only at the start', "_OUTPUT_CUT_RE = re.compile(rf'(?:^|-)({_OUTPUT_SHORT})(?=-)')",
     "_OUTPUT_CUT_RE = re.compile(rf'^({_OUTPUT_SHORT})(?=-)')"),
    (REC_PY, 'a short label ending a word', "_OUTPUT_CUT_RE = re.compile(rf'(?:^|-)({_OUTPUT_SHORT})(?=-)')",
     "_OUTPUT_CUT_RE = re.compile(rf'({_OUTPUT_SHORT})(?=-)')"),
    (REC_PY, 'two short labels: the first ends the prefix', "    return name[cuts[0][1]:] if len(cuts) == 1 else name",
     "    return name[cuts[0][1]:] if cuts else name"),
    (REC_PY, 'two short labels: the last ends the prefix', "    return name[cuts[0][1]:] if len(cuts) == 1 else name",
     "    return name[cuts[-1][1]:] if cuts else name"),
    (REC_PY, 'an electrolyzer script\'s plot read past its prefix',
     '    return name if written_by_electrolyzer(name) else output_name(name)', '    return output_name(name)'),
    (REC_PY, 'one electrolyzer label unknown', "_ELX_SHORTS = ('ElxPolCurve', 'ElxDurability')",
     "_ELX_SHORTS = ('ElxPolCurve',)"),
    (REC_PY, 'plot_conditions reads the whole name',
     '    cond = parse_conditions(plot_name) if elx else name_conditions(plot_name)', '    cond = parse_conditions(plot_name)'),
    (REC_PY, 'an electrolyzer plot by type read past the prefix',
     '    cond = parse_conditions(plot_name) if elx else name_conditions(plot_name)', '    cond = name_conditions(plot_name)'),
    (REC_PY, 'a merge reads stored names whole', "    return str(name_conditions(name).get('step') or '')",
     "    return str(parse_conditions(name).get('step') or '')"),
    (REC_PY, 'a merge keys stored plot data by the whole name', "                  str(name_conditions(name).get('step') or ''))",
     "                  str(parse_conditions(name).get('step') or ''))"),
    (REC_PY, 'a label looked for in the whole name', "        return False\n    name = reading_name(name)", '        return False'),
    (REC_PY, 'no re-filing of a record stored before', "    if not isinstance(record, dict) or not record.get('metrics'):\n        return record\n    sidecars",
     "    if True:\n        return record\n    sidecars"),
    (REC_PY, 're-filing over a declared condition', '                if k in declared or own.get(k) == whole.get(k):',
     '                if own.get(k) == whole.get(k):'),
    (REC_PY, 'only the step re-filed where a plot\'s data isn\'t in hand',
     '                if k in declared or own.get(k) == whole.get(k):',
     "                if k in declared or own.get(k) == whole.get(k) or (k != 'step' and not isinstance(sc, dict)):"),
    (REC_PY, 're-filing a step stored under other rules', '                if k in whole and stored.get(k) != whole[k]:\n                    continue\n',
     ''),
    (REC_PY, 'a step only the own name gives not added', '                if k not in whole and k in stored:',
     '                if k not in whole:'),
    (REC_PY, 'a step given by other rules overwritten', '                if k not in whole and k in stored:\n                    continue\n', ''),
    (REC_PY, 're-filing an electrolyzer plot', "        if not isinstance(plots, dict) or registry.family(plot_bucket(bucket)) == 'elx':",
     '        if not isinstance(plots, dict):'),
    (REC_PY, 'a stored record merged into nothing not re-filed', '    incoming = normalise_steps(normalise_electrolyzer(incoming))',
     '    incoming = normalise_electrolyzer(incoming)'),
    (REC_PY, 'a merged entry without the record\'s own units',
     "                     if (u.get('Analysis', ''), u.get('step', '')) not in have] + built",
     "                     if (u.get('Analysis', ''), u.get('step', '')) not in have]"),
    (JB_PY, 'a push keys prior plot data by the whole name',
     "    from scripts.helpers.record import name_conditions\n    return str(name_conditions(plot_name).get('step') or '')",
     "    from scripts.helpers.record import parse_conditions\n    return str(parse_conditions(plot_name).get('step') or '')"),
    (CP_PY, 'a comparison reads flows from the whole name',
     "    name = _strip_extension(reading_name(os.path.basename(filename or '')))",
     "    name = _strip_extension(os.path.basename(filename or ''))"),
    (AD_PY, 'admin merge: the entry its members\' units only', '    merged_entry_units(merged_entry, merged_detail, survivor)',
     '    ' + KEEP),
    (AD_PY, 'admin merge: re-filed units counted dropped',
     '        before |= touched_units(normalise_steps(normalise_electrolyzer(records[_key(m)])))',
     '        before |= touched_units(normalise_electrolyzer(records[_key(m)]))'),
    (FD_PY, 'find_duplicates: the entry its members\' units only', '    merged_entry_units(merged_entry, merged_detail, survivor_bin)',
     '    ' + KEEP),
    (MS_PY, 'migrate_samples: the entry its members\' units only',
     "    merged_entry_units(merged_entry, merged_detail, merged_entry['bin_id'])", '    ' + KEEP),
]


def _run_mutant(rel, a, b):
    """One break in its own copy of the tree: None when its anchor is not there exactly once, else whether these
    checks (sections 1-7) failed on it."""
    top = Path(tempfile.mkdtemp(prefix='steps_mut_'))
    try:
        work = top / 'tree'
        shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        path = work / rel
        src = path.read_text()
        if src.count(a) != 1:
            return None
        path.write_text(src.replace(a, b))
        r = subprocess.run([sys.executable, str(work / 'scripts' / 'helpers' / Path(__file__).name), '--no-mutants',
                            '--quiet'], cwd=work, capture_output=True, text=True, timeout=900,
                           env=dict(os.environ, PYTHONPATH=str(work), PYTHONDONTWRITEBYTECODE='1'))
        return r.returncode != 0
    finally:
        shutil.rmtree(top, ignore_errors=True)


def mutants():
    """Each break, in a copy of the tree, two at a time: these checks must fail on it."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pool:
        runs = [(label, pool.submit(_run_mutant, rel, a, b)) for rel, label, a, b in MUTANTS]
        for label, fut in runs:
            caught = fut.result()
            if caught is None:
                check(f'mutant anchor found once: {label}', False, True)
            else:
                check(f'mutant caught: {label}', caught, True)


if '--no-mutants' not in sys.argv:
    print('8. mutants')
    mutants()

shutil.rmtree(TMP, ignore_errors=True)
print(f'\n{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
