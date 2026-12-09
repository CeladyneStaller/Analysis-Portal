"""
Offline harness for record.py. No network, no fixtures on disk beyond a tmpdir.

Run:  python3 scripts/helpers/test_record.py
Exit code is non-zero if any assertion fails.
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.helpers.record import (  # noqa: E402
    build_detail_record, build_index_entry, detail_bin_name,
    parse_conditions, parse_metric_kv, plot_bucket, build_key_values,
    is_comparison_script, load_sidecars, decode_sidecars, strip_sidecars,
    parse_run_date, parse_stand, json_safe,
    STAND_OPTIONS, STAND_FAMILY_FILTERS, is_family_filter,
    stand_family, stand_index, stand_matches, merge_detail_record, merge_index_entry, touched_units,
    KEY_VALUE_UNITS,
    select_sidecars, sidecar_bucket_sizes, sidecar_sizes, attach_sidecars,
    SCHEMA_VERSION, SIDECAR_ENCODING,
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


def entry_size(entry):
    return len(json.dumps(entry, ensure_ascii=False).encode()) + 2


# ─────────────────────────────────────────────────────────────────────
#  Sidecar fixtures
# ─────────────────────────────────────────────────────────────────────

def sidecar(plot_type, texts=(), axvlines=(), lines=()):
    return {
        'plot_type': plot_type,
        'data': {'axes': [{
            'title': '', 'texts': [{'text': t} for t in texts],
            'axhlines': [], 'axvlines': [{'label': l} for l in axvlines],
            'lines': [{'label': l} for l in lines],
        }]},
    }


FIXTURES = {
    'polcurve_b14_IV_80C_100RH_0o3V_0o2H2_0o2Air_0kPa': sidecar(
        'polcurve',
        texts=['OCV = 0.950 V\nPeak P = 560 mW/cm²\nV @ 1 A/cm² = 0.559 V']),
    'polcurve_c10_IV_60C_50RH_0o2H2_0o5Air_150kPa': sidecar(
        'polcurve', texts=['OCV = 0.940 V\nPeak P = 512 mW/cm²']),
    'eis_b14_80C_100RH': sidecar('eis', axvlines=['HFR = 0.0450 Ω·cm²']),
    'crossover_a2_80C_100RH_0o2H2_0o2N2': sidecar(
        'crossover', texts=['|j_xover| = 1.200 mA/cm2\nH2 flux = 8.6 nmol/cm2/s']),
    'cleaning_cycles_s1_CV-500mVs': sidecar(
        'cleaning_cycles',
        texts=['Cycles = 15\nConvergence = cycle 12\nDL_reduction = 60.2%']),
    'ecsa_hupd_a2_80C_100RH': sidecar('ecsa_hupd', texts=['RF = 12.1']),
    # Aggregate view: no conditions in the filename, no promoted values.
    'polcurve_batch_overlay': sidecar('polcurve_overlay'),
}


def write_fixtures(root, names):
    d = Path(root) / 'output' / '_plot_data'
    d.mkdir(parents=True, exist_ok=True)
    for n in names:
        (d / f'{n}.json').write_text(json.dumps(FIXTURES[n]))
    return Path(root) / 'output'


# ─────────────────────────────────────────────────────────────────────

print("parse_metric_kv")
check('unit parsed', parse_metric_kv('OCV = 0.95 V'),
      {'OCV': {'value': 0.95, 'unit': 'V'}})
check('bare number', parse_metric_kv('Cycles = 15'), {'Cycles': 15.0})
check('non-numeric', parse_metric_kv('Convergence = cycle 12'),
      {'Convergence': 'cycle 12'})
check('scientific', parse_metric_kv('j₀ = 1.20e-06 A/cm²'),
      {'j₀': {'value': 1.2e-06, 'unit': 'A/cm²'}})
check('percent unit', parse_metric_kv('DL_reduction = 60.2%'),
      {'DL_reduction': {'value': 60.2, 'unit': '%'}})

print("parse_conditions")
c = parse_conditions('polcurve_b14_IV_80C_100RH_0o3V_0o2H2_0o2Air_0kPa')
check('step', c.get('step'), 'b14')
check('T normalised', c.get('T_C'), 80.0)
check('RH normalised', c.get('RH_pct'), 100.0)
check('gas decoded', c.get('H2_slpm'), 0.2)
check('air decoded', c.get('Air_slpm'), 0.2)
check('pressure', (c.get('P_value'), c.get('P_unit')), (0.0, 'kPa'))
check('V setpoint', c.get('V_setpoint'), 0.3)

# Regression: the permissive step pattern used elsewhere matches 'H2' in a gas
# spec when no real step is present. Token anchoring must prevent that.
check('no false step from gas token',
      parse_conditions('eis_80C_100RH_0o2H2').get('step'), None)
check('no false step from sample name',
      parse_conditions('260126_FCS6_polcurve').get('step'), None)
check('sparse ok', parse_conditions('eis_b14_80C_100RH'),
      {'step': 'b14', 'T_C': 80.0, 'RH_pct': 100.0})
check('empty ok', parse_conditions('cleaning_cycles_CV-500mVs'), {})
# Multi-letter sample prefixes must not match: 'FCS6' is 3 letters + digit.
check('multi-letter token is not a step',
      parse_conditions('260126_FCS6-PolCurve-polcurve_80C').get('step'), None)
# Known limitation: a single-letter+digits token is a valid step shape, so a
# sample label of the same shape is indistinguishable. Pinned deliberately.
check('single-letter sample label reads as step (known)',
      parse_conditions('cleaning_cycles_s1_CV-500mVs').get('step'), 's1')

print("parse_conditions — both naming conventions")
# Convention A: 'o' decimal marker. Must not regress.
check('convention A parses fully',
      parse_conditions('polcurve_c6_IV_80C_60RH_0o3V_0o4H2_0o4Air_100kPa.png'),
      {'step': 'c6', 'T_C': 80.0, 'RH_pct': 60.0, 'P_value': 100.0,
       'P_unit': 'kPa', 'H2_slpm': 0.4, 'Air_slpm': 0.4, 'V_setpoint': 0.3})

# Convention B: literal decimals, Cell suffix, W/D marker, A for air.
check('convention B parses fully',
      parse_conditions(
          'polcurve_b17b_GSMA-1_PolarizationCurve_80.3Cell-95RH_0.2WH2-0.2WA.png'),
      {'step': 'b17b', 'T_C': 80.3, 'RH_pct': 95.0,
       'H2_slpm': 0.2, 'Air_slpm': 0.2})
check('integer Cell temperature',
      parse_conditions('ocv_a0_X_83Cell-100RH_0.2WN2-0.2DN2B3.png').get('T_C'), 83.0)
check('dry marker accepted',
      parse_conditions('ocv_a0_X_83Cell-100RH_0.2DN2.png').get('N2_slpm'), 0.2)
check('meaningless B3 suffix does not block the gas match',
      parse_conditions('ocv_b21b_X_80.3Cell-100RH_0.05WN2B3.png').get('N2_slpm'), 0.05)

# Trailing-letter steps. Without these, distinct measurements collapse into one
# index unit — b21b through b24b all merged before this was fixed.
for st in ('b17b', 'b21b', 'b45b', 'c6', 'a10', 't1'):
    check(f'step {st}', parse_conditions(
        f'ocv_{st}_GSMA-1_OCV_80.3Cell-50RH_0.05WH2.png').get('step'), st)

# os.path.splitext splits on the last dot, which here is a decimal point: it
# would strip '.2WA' as an extension and silently drop a real gas flow.
check('decimal point is not treated as an extension',
      parse_conditions('polcurve_b4_X_80.3Cell-95RH_0.2WH2-0.2WA').get('Air_slpm'), 0.2)
check('a real extension is still stripped',
      parse_conditions('polcurve_b4_X_80.3Cell-95RH_0.2WH2-0.2WA.png').get('Air_slpm'), 0.2)

# Must not read sample-name fragments as steps.
check('date prefix and sample name are not steps',
      parse_conditions('polcurve_260126_FCS6_IV_80C.png').get('step'), None)
check('multi-letter fragment is not a step',
      parse_conditions('ocv_260511_Gen2-260506_OCV_80C_100RH.png').get('step'), None)

print("run_date")
for name, want in (("260421_GSMA-Qual-1", "2026-04-21"),
                   ("260511_Gen2-260506", "2026-05-11"),   # anchored: not 05-06
                   ("260407_BM1-Qual1", "2026-04-07"),
                   ("260126_FCS6", "2026-01-26"),
                   ("260421", "2026-04-21")):
    check(f'run_date {name}', parse_run_date(name), want)
# Not a date, or not recoverable — must return None so the consumer can fall
# back to the analysis timestamp knowingly.
for name in ("NoDatePrefix-Cell7", "269999_Bad", "123456_X", "260230_BadDay",
             "2604211_TooLong", "", None):
    check(f'run_date rejects {name!r}', parse_run_date(name), None)

print("stand precedence on merge")
from scripts.helpers import record  # noqa: E402
# A push left on Auto-detect derives only the bare family from a file
# extension. Letting that overwrite a declared number demoted runs that had
# been recorded on a numbered stand, and nothing said so.
check('a derived family does not demote a number',
      record.better_stand('Scribner 1', 'Scribner'), 'Scribner 1')
check('whichever side it arrives on',
      record.better_stand('Scribner', 'Scribner 1'), 'Scribner 1')
check('a different number is a real correction and is taken',
      record.better_stand('Scribner 1', 'Scribner 2'), 'Scribner 2')
check('so is a family change',
      record.better_stand('Scribner 1', 'FCTS 2'), 'FCTS 2')
check('even a derived one, or a wrong stand could not be fixed by re-push',
      record.better_stand('Scribner 1', 'FCTS'), 'FCTS')
check('an empty incoming keeps what is stored',
      record.better_stand('FCTS 3', ''), 'FCTS 3')
check('and an empty stored takes the incoming',
      record.better_stand('', 'FCTS 3'), 'FCTS 3')
check('nothing either side stays nothing', record.better_stand('', ''), None)

# stand_number is not stand_index: the latter is the 0/1 parser code and is
# the same for every stand in a family.
check('stand_number reads the number', record.stand_number('FCTS 3'), 3)
check('and is None for a bare family', record.stand_number('FCTS'), None)
check_true('while stand_index stays the parser code',
           record.stand_index('Scribner 1') == record.stand_index('Scribner'))

e1 = {'sample_name': 'S', 'stand': 'Scribner 1', 'Data': []}
e2 = {'sample_name': 'S', 'stand': 'Scribner', 'Data': []}
check('merge_index_entry keeps the numbered stand',
      record.merge_index_entry(e1, e2).get('stand'), 'Scribner 1')

print("test stand")
# Derived from the data format, mirroring the portal's own auto-detection.
for files, want in ((['a.fcd', 'b.fcd'], 'Scribner'),
                    (['a.csv', 'b.csv'], 'FCTS'),
                    (['a.fcd', 'b.csv'], 'Scribner'),   # any FCD wins
                    (['a.txt', 'b.tsv'], 'FCTS'),
                    (['b17b_G_PolarizationCurve_80.3Cell-95RH_0.2WH2-0.2WA.csv'], 'FCTS')):
    check(f'stand from {files[0][-5:]}', parse_stand(files), want)
for files in (['a.xlsx'], [], None):
    check(f'stand unknown for {files!r}', parse_stand(files), None)

print("json safety")
# FastAPI renders with allow_nan=False, so a single NaN anywhere in a job
# record turns /api/jobs/<id> into a 500. Nothing non-finite may escape.
import math as _m
check('NaN becomes null', json_safe({'a': float('nan')}), {'a': None})
check('inf becomes null', json_safe({'a': float('inf')}), {'a': None})
check('-inf becomes null', json_safe({'a': float('-inf')}), {'a': None})
check('finite untouched', json_safe({'a': 0.95}), {'a': 0.95})
check('nested', json_safe({'m': {'p': [1.0, float('nan')]}}),
      {'m': {'p': [1.0, None]}})
check('strings and bools untouched', json_safe({'s': 'x', 'b': True}),
      {'s': 'x', 'b': True})
try:
    import numpy as _np
    check('numpy int', json_safe({'n': _np.int64(7)}), {'n': 7})
    check('numpy float', json_safe({'n': _np.float64(1.5)}), {'n': 1.5})
    check('numpy array', json_safe({'n': _np.array([1, 2])}), {'n': [1, 2]})
    check('numpy NaN', json_safe({'n': _np.float64('nan')}), {'n': None})
except ImportError:
    pass
# The whole point: the result must survive a strict encode.
import json as _json
_json.dumps(json_safe({'a': float('nan'), 'b': [float('inf')]}), allow_nan=False)
check_true('sanitised output survives allow_nan=False encoding', True)

# key_values must never promote a non-finite number into the index.
check('NaN not promoted', build_key_values('polcurve', {}, {'OCV': float('nan')}), {})
check('inf not promoted', build_key_values('polcurve', {}, {'OCV': float('inf')}), {})
check('finite still promoted',
      build_key_values('polcurve', {}, {'OCV': 0.9}), {'OCV': 0.9})

print("numbered test stands")
check('six stands offered', len(STAND_OPTIONS), 6)
# The number identifies the stand; it must not change how files are parsed.
for v, fam, idx in (('Scribner 1', 'Scribner', 0), ('Scribner 2', 'Scribner', 0),
                    ('FCTS 1', 'FCTS', 1), ('FCTS 4', 'FCTS', 1),
                    ('Scribner', 'Scribner', 0), ('FCTS', 'FCTS', 1),
                    ('0', 'Scribner', 0), ('1', 'FCTS', 1),
                    (0, 'Scribner', 0), (1, 'FCTS', 1)):
    check(f'family of {v!r}', stand_family(v), fam)
    check(f'parse index of {v!r}', stand_index(v), idx)
for v in (None, '', 'nonsense'):
    check(f'no family for {v!r}', stand_family(v), None)
    check(f'index falls back for {v!r}', stand_index(v), 0)

# Matching is exact. A bare family is its own value, not a wildcard over the
# numbered stands in it — a numbered filter answers "these ran on that stand",
# not "these plus some that might have". Bare families stay selectable because
# index_facets offers any still recorded as their own option.
for sel in ('Scribner 1', 'Scribner 2'):
    check_true(f'bare Scribner does not match {sel}',
               not stand_matches('Scribner', sel))
for sel in ('FCTS 1', 'FCTS 2', 'FCTS 3', 'FCTS 4'):
    check_true(f'bare FCTS does not match {sel}',
               not stand_matches('FCTS', sel))
check_true('a bare family matches itself', stand_matches('Scribner', 'Scribner'))
check_true('legacy Scribner does not match an FCTS stand',
           not stand_matches('Scribner', 'FCTS 1'))
# A numbered stand is specific.
check_true('Scribner 1 matches itself', stand_matches('Scribner 1', 'Scribner 1'))
check_true('Scribner 1 does not match Scribner 2',
           not stand_matches('Scribner 1', 'Scribner 2'))
check_true('no selection matches everything', stand_matches('anything', None))

# 'All Scribner' / 'All FCTS' are the inverse of the behaviour removed earlier:
# the filter is the wildcard and names itself as one, rather than a bare-family
# entry quietly answering a numbered filter.
check('two family filters', len(STAND_FAMILY_FILTERS), 2)
check('recognised', is_family_filter('All Scribner'), 'Scribner')
check('recognised', is_family_filter('All FCTS'), 'FCTS')
for v in ('Scribner', 'Scribner 1', 'All', 'all scribner', None, ''):
    check(f'{v!r} is not a family filter', is_family_filter(v), None)

for entry in ('Scribner', 'Scribner 1', 'Scribner 2'):
    check_true(f'All Scribner selects {entry}',
               stand_matches(entry, 'All Scribner'))
for entry in ('FCTS', 'FCTS 1', 'FCTS 2', 'FCTS 3', 'FCTS 4'):
    check_true(f'All FCTS selects {entry}', stand_matches(entry, 'All FCTS'))
check_true('All Scribner excludes FCTS',
           not stand_matches('FCTS 3', 'All Scribner'))
check_true('All FCTS excludes Scribner',
           not stand_matches('Scribner 1', 'All FCTS'))
check_true('an entry with no stand is not selected by a family filter',
           not stand_matches(None, 'All Scribner'))
# The narrow filters are unaffected.
check_true('a numbered filter stays exact',
           not stand_matches('Scribner', 'Scribner 1'))
check_true('an entry with no stand matches nothing specific',
           not stand_matches(None, 'FCTS 1'))

print("plot_bucket")
for pt, want in (('polcurve_down', 'polcurve'), ('ir_correction', 'polcurve'),
                 ('nyquist', 'eis'), ('ecsa_hupd', 'ecsa'),
                 ('cleaning_diagnostics', 'cleaning'),
                 ('durability_hfr', 'durability'), ('CLR_analysis', 'CLR')):
    check(f'{pt}', plot_bucket(pt), want)
# FC Durability: every plot in one bucket, ahead of the crossover rule, which
# would otherwise take any type containing 'h2x'.
for pt in ('fcdur_timeline', 'fcdur_ocv_vs_time', 'fcdur_xover_vs_time',
           'fcdur_hfr_vs_time', 'fcdur_ecsa_vs_time', 'fcdur_perf_vs_time',
           'fcdur_polcurve_evolution', 'fcdur_xover_evolution',
           'fcdur_nyquist_evolution', 'fcdur_ecsa_evolution', 'fcdur_h2x_cv'):
    check(f'{pt}', plot_bucket(pt), 'fc_durability')

print("key_values sourcing")
check('from parsed values',
      build_key_values('polcurve', {'OCV': {'value': 0.95, 'unit': 'V'}}, {}),
      {'OCV': 0.95})
check('summary wins over parsed',
      build_key_values('polcurve', {'OCV': {'value': 0.95, 'unit': 'V'}},
                       {'OCV': 0.88}),
      {'OCV': 0.88})
# Regression: the summary carries the results-dict name while the parsed values
# carry the display name. A name-ordered search would prefer the annotation and
# silently lose precision; source-ordered search must prefer the summary.
check('summary wins under a different candidate name',
      build_key_values('polcurve',
                       {'V @ 1 A/cm²': {'value': 0.607, 'unit': 'V'}},
                       {'V_at_1Acm2': 0.6074496081374499}),
      {'V @ 1 A/cm²': 0.60745})
check('parsed used when summary lacks every candidate',
      build_key_values('polcurve',
                       {'V @ 1 A/cm²': {'value': 0.607, 'unit': 'V'}},
                       {'Label': 'x'}),
      {'V @ 1 A/cm²': 0.607})
# Rounding is by significant figures so small magnitudes survive.
check('long float rounded', build_key_values(
    'polcurve', {}, {'OCV': 0.8992422222222223}), {'OCV': 0.899242})
check('small magnitude preserved', build_key_values(
    'crossover', {}, {'j_xover_mA_cm2': 0.00000123456789}),
    {'|j_xover|': 1.23457e-06})
check('crossover raw results key accepted',
      build_key_values('crossover', {}, {'j_xover_mA_cm2': 1.2}),
      {'|j_xover|': 1.2})
# Current density at fixed voltages: promoted from the summary, sparse by
# design. A missing key must mean "curve did not reach that voltage", so the
# whitelist must never invent one.
check('j@V promoted from summary',
      build_key_values('polcurve', {}, {'j_at_0.65V': 0.8641009}),
      {'j @ 0.65 V': 0.864101})
check('all five j@V targets promoted',
      sorted(build_key_values('polcurve', {}, {
          'j_at_0.7V': 0.70, 'j_at_0.65V': 0.86, 'j_at_0.6V': 1.02,
          'j_at_0.5V': 1.34, 'j_at_0.4V': 1.66}).keys()),
      ['j @ 0.4 V', 'j @ 0.5 V', 'j @ 0.6 V', 'j @ 0.65 V', 'j @ 0.7 V'])
check('absent j@V targets stay absent',
      sorted(build_key_values('polcurve', {}, {
          'j_at_0.7V': 0.70, 'j_at_0.65V': 0.86}).keys()),
      ['j @ 0.65 V', 'j @ 0.7 V'])
check('j@V units documented',
      [KEY_VALUE_UNITS.get(f'j @ {v:g} V') for v in (0.7, 0.65, 0.6, 0.5, 0.4)],
      ['A/cm²'] * 5)
check('ecsa from summary only',
      build_key_values('ecsa', {'RF': 12.1}, {'average_ECSA_m2_per_g': 44.4}),
      {'Average ECSA': 44.4})
check('no ecsa without summary', build_key_values('ecsa', {'RF': 12.1}, {}), {})
check('non-numeric rejected',
      build_key_values('crossover', {'|j_xover|': 'n/a'}, {}), {})
# FC Durability: the plan's decision 7 keys, from the summary row; text
# fields (Verdict, Death cause, Death bracket) never reach the index, and an
# alive sample has no Hours to death.
FCDUR_ROW = {'Analysis': 'fc_durability', 'Label': 'fcdur', 'Hours tested': 149.99940841500802,
             'Hold files': 15, 'OCV initial': 0.92294, 'OCV final': 0.79275, 'OCV loss': 14.106,
             'OCV decay rate': 495.9, 'OCV min': 0.79266, 'j_xover initial': 3.7118,
             'j_xover final': 9.4221, 'R_short final': 9014.2, 'Verdict': 'alive'}
check('fc_durability key values from the summary row',
      build_key_values('fc_durability', {}, FCDUR_ROW),
      {'Hours tested': 149.999, 'OCV initial': 0.92294, 'OCV decay rate': 495.9,
       'OCV loss': 14.106, 'j_xover initial': 3.7118, 'j_xover final': 9.4221,
       'R_short final': 9014.2})
check('... Hours to death once dead',
      build_key_values('fc_durability', {}, dict(FCDUR_ROW, **{'Hours to death': 12.0,
                                                               'Verdict': 'dead'}))
      .get('Hours to death'), 12.0)
check('... units', [KEY_VALUE_UNITS.get(k) for k in (
          'Hours tested', 'Hours to death', 'OCV initial', 'OCV decay rate', 'OCV loss',
          'j_xover initial', 'j_xover final', 'R_short final', 'RH cycles tested',
          'RH cycles to death')],
      ['h', 'h', 'V', 'μV/h', '%', 'mA/cm²', 'mA/cm²', 'Ω·cm²', 'cycles', 'cycles'])
# A test that cycles RH also counts its lifetime in cycles: tested always,
# to death once dead; the cycle length and its rule stay in the record.
check('... RH cycles tested, and to death once dead, for a test that cycles RH',
      [build_key_values('fc_durability', {}, dict(FCDUR_ROW, **extra)) for extra in (
          {'RH cycles tested': 2000, 'RH cycle (s)': 75.0},
          {'RH cycles tested': 2000, 'RH cycles to death': 1234, 'Hours to death': 25.7,
           'Verdict': 'dead'})],
      [dict(build_key_values('fc_durability', {}, FCDUR_ROW), **{'RH cycles tested': 2000}),
       dict(build_key_values('fc_durability', {}, FCDUR_ROW),
            **{'RH cycles tested': 2000, 'RH cycles to death': 1234, 'Hours to death': 25.7})])

print("detail record — single analysis")
tmp = tempfile.mkdtemp()
try:
    out = write_fixtures(tmp, ['polcurve_b14_IV_80C_100RH_0o3V_0o2H2_0o2Air_0kPa'])
    rec = build_detail_record(
        job_id='20260430-220515-a3f1c2', sample_name='260126_FCS6',
        script='FC Polarization Curve', timestamp='2026-04-30T22:05:15Z',
        input_files=['cellA.fcd'], output_dir=out)
    check('schema', rec['schema'], SCHEMA_VERSION)
    check('bucket present', list(rec['metrics'].keys()), ['polcurve'])
    plot = list(rec['metrics']['polcurve'].values())[0]
    check('per-plot conditions', plot['conditions']['T_C'], 80.0)
    check('per-plot values', plot['values']['OCV'], {'value': 0.95, 'unit': 'V'})
    check_true('top conditions populated when uniform',
               rec['conditions'] is not None and rec['conditions']['T_C'] == 80.0)
    check_true('sidecars embedded (tier 3)', 'sidecars' in rec)
    check_true('no summary key when absent', 'summary' not in rec)

    idx = build_index_entry(rec, '6a17582221f9ee59d292d410')
    check('one Data element', len(idx['Data']), 1)
    check('Analysis', idx['Data'][0]['Analysis'], 'polcurve')
    check('step hoisted out of Conditions', idx['Data'][0]['step'], 'b14')
    check_true('step removed from Conditions',
               'step' not in idx['Data'][0]['Conditions'])
    check('key_values', idx['Data'][0]['key_values'],
          {'OCV': 0.95, 'V @ 1 A/cm²': 0.559})
    sz = entry_size(idx)
    # Grown deliberately since the original 393 B: run_date, stand and the
    # five j@V key_values were each added on purpose. The bound is here to
    # catch unintended bloat, not to freeze the contract.
    check_true('single-run entry stays compact', 340 <= sz <= 560, f'(got {sz} B)')
    print(f"       single polcurve index entry: {sz} B")
finally:
    shutil.rmtree(tmp)

print("detail record — multi-condition (top-level conditions must be null)")
tmp = tempfile.mkdtemp()
try:
    out = write_fixtures(tmp, [
        'polcurve_b14_IV_80C_100RH_0o3V_0o2H2_0o2Air_0kPa',
        'polcurve_c10_IV_60C_50RH_0o2H2_0o5Air_150kPa'])
    rec = build_detail_record(
        job_id='j2', sample_name='260126_FCS6', script='FC Polarization Curve',
        timestamp='2026-04-30T22:05:15Z', input_files=[], output_dir=out)
    check_true('top conditions null when mixed', rec['conditions'] is None)
    idx = build_index_entry(rec, 'bin2')
    check('two Data elements', len(idx['Data']), 2)
    steps = sorted(d['step'] for d in idx['Data'])
    check('both steps present', steps, ['b14', 'c10'])
    temps = sorted(d['Conditions']['T_C'] for d in idx['Data'])
    check('conditions not blended', temps, [60.0, 80.0])
finally:
    shutil.rmtree(tmp)

print("detail record — full analysis fan-out")
tmp = tempfile.mkdtemp()
try:
    out = write_fixtures(tmp, list(FIXTURES.keys()))
    rec = build_detail_record(
        job_id='j3', sample_name='260126_FCS6',
        script='Fuel Cell Full Analysis', timestamp='2026-04-30T22:05:15Z',
        input_files=['a.fcd', 'b.fcd'], output_dir=out,
        summary=[{'Label': 'cellA', 'average_ECSA_m2_per_g': 44.4}])
    check_true('summary embedded (tier 1)', 'summary' in rec)
    buckets = sorted(rec['metrics'].keys())
    check('all buckets', buckets,
          ['cleaning', 'crossover', 'ecsa', 'eis', 'polcurve'])

    idx = build_index_entry(rec, 'bin3')
    check('six analysis units', len(idx['Data']), 6)
    by = {(d['Analysis'], d['step']): d for d in idx['Data']}
    check('eis key_values', by[('eis', 'b14')]['key_values'], {'HFR': 0.045})
    check('crossover key_values', by[('crossover', 'a2')]['key_values'],
          {'|j_xover|': 1.2})
    check('ecsa promoted from summary',
          by[('ecsa', 'a2')]['key_values'], {'Average ECSA': 44.4})
    # Known ambiguity: 's1' in 'cleaning_cycles_s1_CV-500mVs' is a sample label,
    # not a protocol step, but is indistinguishable from one by filename alone —
    # both are a single letter followed by digits. Recorded as current behaviour
    # rather than guessed away; see delivery notes.
    # Since December 2026 a cleaning's values reach the index; this old readout
    # says 'Convergence = cycle 12', not the rework's 'Convergence cycle = 12',
    # so it gives its double-layer reduction alone.
    check('cleaning key_values: its DL reduction',
          by[('cleaning', 's1')].get('key_values'), {'DL reduction': 60.2})
    sz = entry_size(idx)
    check_true('full-analysis entry ~1000 B', 700 <= sz <= 1400, f'(got {sz} B)')
    print(f"       full-analysis index entry:  {sz} B")

    detail_sz = len(json.dumps(rec, ensure_ascii=False).encode())
    print(f"       detail record with sidecars: {detail_sz:,} B")
    check_true('detail record well under 10 MB', detail_sz < 10_000_000)

    check_true('bin name capped',
               len(detail_bin_name(rec, 'FCAnalysis')) <= 128)
finally:
    shutil.rmtree(tmp)

print("aggregate plots (batch overlays)")
tmp = tempfile.mkdtemp()
try:
    # A real measurement plus its batch overlay. The overlay must not add a
    # degenerate unit, and must not defeat the uniform-conditions test.
    out = write_fixtures(tmp, [
        'polcurve_b14_IV_80C_100RH_0o3V_0o2H2_0o2Air_0kPa',
        'polcurve_batch_overlay'])
    rec = build_detail_record(
        job_id='j6', sample_name='260126_FCS6', script='FC Polarization Curve',
        timestamp='2026-04-30T22:05:15Z', input_files=[], output_dir=out)
    check_true('overlay does not null top conditions',
               rec['conditions'] is not None
               and rec['conditions'].get('T_C') == 80.0)
    check_true('overlay still recorded in metrics',
               'polcurve_batch_overlay' in rec['metrics']['polcurve'])
    idx = build_index_entry(rec, 'bin6')
    check('overlay suppressed from index', len(idx['Data']), 1)
    check('surviving unit is the measurement', idx['Data'][0]['step'], 'b14')

    # A bucket whose only plot has no parseable conditions must survive, or the
    # run vanishes from the index entirely.
    out2 = write_fixtures(tmp, ['cleaning_cycles_s1_CV-500mVs'])
    rec2 = build_detail_record(
        job_id='j7', sample_name='s', script='FC Electrode Cleaning',
        timestamp='t', input_files=[], output_dir=out2)
    idx2 = build_index_entry(rec2, 'bin7')
    check_true('lone condition-less bucket survives',
               any(d['Analysis'] == 'cleaning' for d in idx2['Data']))
finally:
    shutil.rmtree(tmp)

print("comparison exclusion")
check_true('registry name', is_comparison_script('Plot Comparison'))
check_true('legacy name', is_comparison_script('Compare Polcurves'))
check_true('substring match', is_comparison_script('Polcurve Comparison v2'))
check_true('compare prefix', is_comparison_script('Compare Anything'))
check_true('regular script not excluded',
           not is_comparison_script('FC Polarization Curve'))
check_true('none tolerated', not is_comparison_script(None))
check_true('empty tolerated', not is_comparison_script(''))

tmp = tempfile.mkdtemp()
try:
    out = write_fixtures(tmp, ['polcurve_b14_IV_80C_100RH_0o3V_0o2H2_0o2Air_0kPa'])
    # A comparison job must be refused outright, loudly.
    raised = False
    try:
        build_detail_record(
            job_id='jc', sample_name='A_B', script='Plot Comparison',
            timestamp='t', input_files=[], output_dir=out)
    except ValueError:
        raised = True
    check_true('comparison job refused', raised)

    # Comparison sidecars are skipped even inside an otherwise normal job.
    d = Path(out) / '_plot_data'
    (d / 'polcurve_cmp_flagged.json').write_text(json.dumps(
        {'plot_type': 'polcurve', 'comparison': True,
         'data': {'axes': [{'texts': [{'text': 'OCV = 0.1 V'}],
                            'axhlines': [], 'axvlines': [], 'lines': []}]}}))
    (d / 'polcurve_cmp_bytype.json').write_text(json.dumps(
        {'plot_type': 'polcurve_comparison',
         'data': {'axes': [{'texts': [{'text': 'OCV = 0.2 V'}],
                            'axhlines': [], 'axvlines': [], 'lines': []}]}}))
    (d / 'polcurve_cmp_meta.json').write_text(json.dumps(
        {'plot_type': 'polcurve', 'metadata': {'comparison': True},
         'data': {'axes': [{'texts': [{'text': 'OCV = 0.3 V'}],
                            'axhlines': [], 'axvlines': [], 'lines': []}]}}))

    # Regression: 'polcurve_hfrcompare' is the EIS-vs-current-interrupt
    # analysis, not comparison output. A substring match on 'compare' would
    # discard it and silently lose a real measurement.
    (d / 'polcurve_hfrcmp_real.json').write_text(json.dumps(
        {'plot_type': 'polcurve_hfrcompare',
         'data': {'axes': [{'texts': [{'text': 'OCV = 0.9 V'}],
                            'axhlines': [], 'axvlines': [], 'lines': []}]}}))

    sc = load_sidecars(out)
    check_true('hfrcompare analysis NOT excluded',
               'polcurve_hfrcmp_real' in sc)
    check('only real plots load', len(sc), 2)
    check_true('flagged sidecar excluded', 'polcurve_cmp_flagged' not in sc)
    check_true('plot_type sidecar excluded', 'polcurve_cmp_bytype' not in sc)
    check_true('metadata sidecar excluded', 'polcurve_cmp_meta' not in sc)

    rec = build_detail_record(
        job_id='j8', sample_name='260126_FCS6', script='FC Polarization Curve',
        timestamp='t', input_files=[], output_dir=out)
    # Two legitimate plots survive: the polcurve and the hfrcompare analysis.
    # The three comparison-flagged sidecars are gone.
    check('only legitimate plots in metrics',
          len(rec['metrics']['polcurve']), 2)
    idx = build_index_entry(rec, 'bin8')
    b14 = [d for d in idx['Data'] if d['step'] == 'b14']
    check('measurement unit present', len(b14), 1)
    check('index unaffected by comparison sidecars',
          b14[0]['key_values']['OCV'], 0.95)
finally:
    shutil.rmtree(tmp)

print("per-unit summary matching")
tmp = tempfile.mkdtemp()
try:
    # Two polcurves at different steps, each with its own summary row. Before
    # label matching, both units reported the first row's values.
    d = Path(tmp) / 'output' / '_plot_data'
    d.mkdir(parents=True)
    for step, ocv in (('b17', 0.910), ('b20', 0.880)):
        (d / f'polcurve_{step}_IV_80C_95RH.json').write_text(json.dumps(
            sidecar('polcurve')))
    rec = build_detail_record(
        job_id='jm', sample_name='GSMA-1', script='Fuel Cell Full Analysis',
        timestamp='t', input_files=[], output_dir=Path(tmp) / 'output',
        summary=[
            {'Label': 'b17_IV_80C_95RH', 'Analysis': 'polcurve',
             'OCV': 0.910, 'j_at_0.65V': 0.86},
            {'Label': 'b20_IV_80C_95RH', 'Analysis': 'polcurve',
             'OCV': 0.880, 'j_at_0.65V': 0.70},
        ])
    idx = build_index_entry(rec, 'binm')
    by_step = {u['step']: (u.get('key_values') or {}) for u in idx['Data']}
    check('b17 gets its own OCV', by_step.get('b17', {}).get('OCV'), 0.91)
    check('b20 gets its own OCV', by_step.get('b20', {}).get('OCV'), 0.88)
    check('b17 gets its own j@V', by_step.get('b17', {}).get('j @ 0.65 V'), 0.86)
    check('b20 gets its own j@V', by_step.get('b20', {}).get('j @ 0.65 V'), 0.70)
    check_true('units are not identical',
               by_step.get('b17') != by_step.get('b20'))

    # A single unmatched row is unambiguous and still applies.
    rec2 = build_detail_record(
        job_id='js', sample_name='s', script='FC Polarization Curve',
        timestamp='t', input_files=[], output_dir=Path(tmp) / 'output',
        summary=[{'Label': 'totally-different-name', 'OCV': 0.77}])
    idx2 = build_index_entry(rec2, 'bins')
    check_true('lone unmatched row still applied',
               any((u.get('key_values') or {}).get('OCV') == 0.77
                   for u in idx2['Data']))

    # Several unmatched rows are ambiguous — refuse rather than misattribute.
    rec3 = build_detail_record(
        job_id='ja', sample_name='s', script='Fuel Cell Full Analysis',
        timestamp='t', input_files=[], output_dir=Path(tmp) / 'output',
        summary=[{'Label': 'nope-one', 'OCV': 0.11},
                 {'Label': 'nope-two', 'OCV': 0.22}])
    idx3 = build_index_entry(rec3, 'bina')
    check_true('ambiguous rows are not guessed',
               all('OCV' not in (u.get('key_values') or {}) for u in idx3['Data']))
finally:
    shutil.rmtree(tmp)

print("run_date on the index entry")
tmp = tempfile.mkdtemp()
try:
    out = write_fixtures(tmp, ['polcurve_b14_IV_80C_100RH_0o3V_0o2H2_0o2Air_0kPa'])
    rec = build_detail_record(
        job_id='jd', sample_name='260421_GSMA-Qual-1',
        script='FC Polarization Curve', timestamp='2026-07-22T22:26:04Z',
        input_files=[], output_dir=out)
    idx = build_index_entry(rec, 'bind')
    check('run_date emitted', idx.get('run_date'), '2026-04-21')
    check('analysis timestamp preserved', idx.get('timestamp'),
          '2026-07-22T22:26:04Z')

    rec2 = build_detail_record(
        job_id='jd2', sample_name='NoDatePrefix-Cell7',
        script='FC Polarization Curve', timestamp='2026-07-22T22:26:04Z',
        input_files=[], output_dir=out)
    idx2 = build_index_entry(rec2, 'bind2')
    check_true('run_date omitted when unrecoverable', 'run_date' not in idx2)
finally:
    shutil.rmtree(tmp)

print("stand on the index entry")
tmp = tempfile.mkdtemp()
try:
    out = write_fixtures(tmp, ['polcurve_b14_IV_80C_100RH_0o3V_0o2H2_0o2Air_0kPa'])
    rec = build_detail_record(
        job_id='js', sample_name='260421_S', script='X', timestamp='t',
        input_files=['run.csv'], output_dir=out)
    check('stand emitted', build_index_entry(rec, 'b').get('stand'), 'FCTS')
    rec2 = build_detail_record(
        job_id='js', sample_name='260421_S', script='X', timestamp='t',
        input_files=['run.fcd'], output_dir=out)
    check('scribner detected', build_index_entry(rec2, 'b').get('stand'), 'Scribner')
    rec3 = build_detail_record(
        job_id='js', sample_name='260421_S', script='X', timestamp='t',
        input_files=[], output_dir=out)
    check_true('stand omitted when unknown',
               'stand' not in build_index_entry(rec3, 'b'))
finally:
    shutil.rmtree(tmp)

print("declared stand on the index entry")
tmp = tempfile.mkdtemp()
try:
    out = write_fixtures(tmp, ['polcurve_b14_IV_80C_100RH_0o3V_0o2H2_0o2Air_0kPa'])
    # Declared wins: it carries the number, which derivation cannot recover.
    rec = build_detail_record(
        job_id='j', sample_name='260101_S', script='X', timestamp='t',
        input_files=['run.csv'], output_dir=out, stand='Scribner 2')
    check('declared stand recorded',
          build_index_entry(rec, 'b').get('stand'), 'Scribner 2')
    check_true('and stored on the detail record too', rec.get('stand') == 'Scribner 2')
    # Blank falls back to deriving the family from the file extensions.
    rec2 = build_detail_record(
        job_id='j', sample_name='260101_S', script='X', timestamp='t',
        input_files=['run.csv'], output_dir=out, stand=None)
    check('blank derives the family',
          build_index_entry(rec2, 'b').get('stand'), 'FCTS')
    # A meaningless value must not be recorded as if it were a stand.
    rec3 = build_detail_record(
        job_id='j', sample_name='260101_S', script='X', timestamp='t',
        input_files=['run.fcd'], output_dir=out, stand='nonsense')
    check('unrecognised value falls back to derivation',
          build_index_entry(rec3, 'b').get('stand'), 'Scribner')
finally:
    shutil.rmtree(tmp)

print("Conditions trim")
tmp = tempfile.mkdtemp()
try:
    d = Path(tmp) / 'output' / '_plot_data'
    d.mkdir(parents=True)
    # One polcurve (promotes key_values) and three OCV plots (do not).
    (d / 'polcurve_b17b_X_80.3Cell-95RH_0.2WH2-0.2WA.json').write_text(json.dumps(
        sidecar('polcurve', ['OCV = 0.95 V'])))
    for st, rh in (('b21b', 100), ('b22b', 100), ('b23b', 50)):
        (d / f'ocv_{st}_X_80.3Cell-{rh}RH_0.05WH2.json').write_text(
            json.dumps(sidecar('ocv')))
    rec = build_detail_record(
        job_id='jt', sample_name='s', script='Fuel Cell Full Analysis',
        timestamp='t', input_files=[], output_dir=Path(tmp) / 'output')
    idx = build_index_entry(rec, 'bint')

    withkv = [u for u in idx['Data'] if u.get('key_values')]
    nokv = [u for u in idx['Data'] if not u.get('key_values')]
    check('key-value unit keeps Conditions',
          all('Conditions' in u for u in withkv), True)
    check('key-less units drop Conditions',
          any('Conditions' in u for u in nokv), False)
    check('trimmed units keep Analysis and step',
          all(set(u) == {'Analysis', 'step'} for u in nokv), True)
    # Steps differ, so all three OCV units survive the trim distinctly.
    check('distinct steps survive the trim',
          sorted(u['step'] for u in nokv), ['b21b', 'b22b', 'b23b'])

    # Conditions must remain intact in the detail bin — run detail reads them.
    ocv_plots = rec['metrics']['ocv']
    check_true('detail bin keeps per-plot conditions',
               all(p['conditions'].get('T_C') == 80.3 for p in ocv_plots.values()))
finally:
    shutil.rmtree(tmp)

print("sidecar compression")
tmp = tempfile.mkdtemp()
try:
    out = write_fixtures(tmp, list(FIXTURES.keys()))
    comp = build_detail_record(
        job_id='jz', sample_name='s', script='FC Polarization Curve',
        timestamp='t', input_files=[], output_dir=out)
    plain = build_detail_record(
        job_id='jz', sample_name='s', script='FC Polarization Curve',
        timestamp='t', input_files=[], output_dir=out,
        compress_sidecars=False)

    check('compressed by default', comp['sidecars']['encoding'],
          SIDECAR_ENCODING)
    check_true('carries plot count', comp['sidecars']['n_plots'] > 0)
    check('round-trip lossless', decode_sidecars(comp), plain['sidecars'])
    check('plain form decodes too', decode_sidecars(plain), plain['sidecars'])
    check('no sidecars decodes to empty', decode_sidecars({'schema': 2}), {})
    check_true('compression shrinks the record',
               len(json.dumps(comp, ensure_ascii=False).encode())
               < len(json.dumps(plain, ensure_ascii=False).encode()))

    stripped = strip_sidecars(comp, 'too big')
    check_true('strip removes sidecars', 'sidecars' not in stripped)
    check('strip records why', stripped['sidecars_omitted'], 'too big')
    check_true('strip keeps metrics', bool(stripped['metrics']))
    check_true('strip keeps conditions key', 'conditions' in stripped)
finally:
    shutil.rmtree(tmp)

print("sidecar selection")
SC = {
    'cleaning_cycles_a4': {'plot_type': 'cleaning_cycles',
                           'data': {'axes': [{'lines': [{'y': list(range(400))}]}]}},
    'cleaning_diag_a4': {'plot_type': 'cleaning_diagnostics',
                         'data': {'axes': [{'lines': [{'y': list(range(300))}]}]}},
    'polcurve_b14': {'plot_type': 'polcurve',
                     'data': {'axes': [{'lines': [{'y': [1, 2, 3]}]}]}},
    'eis_b14': {'plot_type': 'eis',
                'data': {'axes': [{'lines': [{'y': [1, 2]}]}]}},
}
buckets = sidecar_bucket_sizes(SC)
check('buckets accounted', sorted(buckets), ['cleaning', 'eis', 'polcurve'])
check_true('cleaning is largest', list(buckets)[0] == 'cleaning')
check_true('sizes ranked descending',
           list(sidecar_sizes(SC).values()) == sorted(
               sidecar_sizes(SC).values(), reverse=True))

kept, dropped = select_sidecars(SC, budget_bytes=10**9,
                                exclude_buckets={'cleaning'})
check('cleaning excluded by bucket', sorted(kept), ['eis_b14', 'polcurve_b14'])
check('both cleaning plots dropped', len(dropped), 2)

kept, dropped = select_sidecars(SC, budget_bytes=10**9, exclude_buckets=set())
check('nothing excluded when set empty', len(kept), 4)
check('nothing dropped', dropped, [])

# Budget retention keeps the smallest first, so a tight budget buys the most
# plots rather than one heavy one.
kept, dropped = select_sidecars(SC, budget_bytes=200, exclude_buckets=set())
check_true('small plots survive a tight budget',
           'eis_b14' in kept and 'polcurve_b14' in kept)
check_true('heavy plots dropped first', 'cleaning_cycles_a4' in dropped)

kept, dropped = select_sidecars(SC, budget_bytes=0, exclude_buckets=set())
check('zero budget keeps nothing', kept, {})
check('zero budget drops all', len(dropped), 4)

rec = {'schema': 2, 'metrics': {}}
attach_sidecars(rec, {'polcurve_b14': SC['polcurve_b14']})
check_true('attach adds sidecars', 'sidecars' in rec)
check_true('attach adds bucket accounting', 'sidecar_bytes_by_bucket' in rec)
check('attach round-trips', decode_sidecars(rec),
      {'polcurve_b14': SC['polcurve_b14']})
attach_sidecars(rec, {})
check_true('attach with none clears', 'sidecars' not in rec)
check_true('attach with none clears accounting',
           'sidecar_bytes_by_bucket' not in rec)

print("edge cases")
tmp = tempfile.mkdtemp()
try:
    empty = Path(tmp) / 'output'
    empty.mkdir(parents=True)
    rec = build_detail_record(
        job_id='j4', sample_name='', script='OCV Analysis',
        timestamp='2026-04-30T22:05:15Z', input_files=None, output_dir=empty)
    check('no sidecars -> empty metrics', rec['metrics'], {})
    check_true('no sidecars -> conditions null', rec['conditions'] is None)
    check_true('no sidecars key', 'sidecars' not in rec)
    idx = build_index_entry(rec, 'bin4')
    check('empty Data', idx['Data'], [])

    rec2 = build_detail_record(
        job_id='j5', sample_name='s', script='x',
        timestamp='t', input_files=[], output_dir=Path(tmp) / 'missing')
    check('missing dir tolerated', rec2['metrics'], {})
finally:
    shutil.rmtree(tmp)

print("merge — detail record")

def _mk(plots, job, ts, script='X', sample='260421_GSMA-Qual-1'):
    """A detail record from a set of (plot_name, plot_type, readout) triples."""
    tmp = tempfile.mkdtemp()
    try:
        d = Path(tmp) / 'o' / '_plot_data'
        d.mkdir(parents=True)
        for name, pt, txt in plots:
            (d / f'{name}.json').write_text(json.dumps(sidecar(pt, [txt] if txt else [])))
        return build_detail_record(
            job_id=job, sample_name=sample, script=script, timestamp=ts,
            input_files=[f'{job}.csv'], output_dir=Path(tmp) / 'o')
    finally:
        shutil.rmtree(tmp)

XO = lambda st: (f'crossover_{st}_G_H2X_80.3Cell-100RH_0.4WH2-0.4WN2',
                 'crossover', '|j_xover| = 1.2 mA/cm2')
PC = lambda st: (f'polcurve_{st}_G_PolarizationCurve_80.3Cell-95RH_0.2WH2-0.2WA',
                 'polcurve', 'OCV = 0.95 V')
EI = lambda st: (f'eis_{st}_G_GEIS_80.3Cell-100RH_0.05WH2', 'eis', None)

check('touched_units reads (analysis, step)',
      touched_units(_mk([XO('a6'), PC('b17b')], 'j', 't')),
      {('crossover', 'a6'), ('polcurve', 'b17b')})

# Case 2.1 — crossover exists, then Full Analysis covering one of its steps.
first = _mk([XO('a6'), XO('b28b')], 'job-1', '2026-07-20T10:00:00Z')
second = _mk([PC('b17b'), EI('a12'), XO('a6')], 'job-2', '2026-07-23T10:00:00Z')
m = merge_detail_record(first, second)
check('2.1 untouched step survives', ('crossover', 'b28b') in touched_units(m), True)
check('2.1 covered step replaced', ('crossover', 'a6') in touched_units(m), True)
check('2.1 new buckets added',
      sorted(m['metrics'].keys()), ['crossover', 'eis', 'polcurve'])
check('2.1 crossover holds both steps', len(m['metrics']['crossover']), 2)

# Case 2.2 — Full Analysis exists, then a standalone crossover.
full = _mk([PC('b17b'), PC('c6'), EI('a12'), XO('a6'), XO('b28b')],
           'job-3', '2026-07-23T10:00:00Z')
xo = _mk([XO('a6')], 'job-4', '2026-07-24T09:00:00Z', script='H2 Crossover')
m2 = merge_detail_record(full, xo)
check('2.2 nothing else disturbed', touched_units(m2), touched_units(full))
check('2.2 polcurve intact', len(m2['metrics']['polcurve']), 2)
check('2.2 eis intact', len(m2['metrics']['eis']), 1)
check('2.2 sidecars follow the same rule', len(decode_sidecars(m2)), 5)

# Provenance must survive records written before the `jobs` field existed.
chain = merge_detail_record(merge_detail_record(first, second), xo)
check('provenance accumulates',
      [j['job_id'] for j in chain['jobs']], ['job-1', 'job-2', 'job-4'])
check('input_files union deduped',
      sorted(chain['input_files']), ['job-1.csv', 'job-2.csv', 'job-4.csv'])
check_true('stale size-omission marker cleared',
           'sidecars_omitted' not in chain)

# First write for a sample: nothing to merge into.
solo = merge_detail_record(None, first)
check('first write seeds provenance',
      [j['job_id'] for j in solo['jobs']], ['job-1'])

# A row that names its analysis is matched to that analysis's plots. Here the
# sample name holds 'fcdur', so the stepped pol-curve plot contains the FC
# Durability label too; it must not lend that row its step, or the row
# outlives every re-push (a dead verdict surviving an alive re-analysis).
FD = lambda: ('260601_fcdur_MEA7-FCDurability-fcdur_timeline', 'fcdur_timeline', None)
PCF = ('260601_fcdur_MEA7-FCAnalysis-polcurve_c03_80C', 'polcurve', 'OCV = 0.95 V')
old = _mk([PCF, FD()], 'job-5', '2026-08-01T00:00:00Z', sample='260601_fcdur_MEA7')
old['summary'] = [{'Analysis': 'polcurve', 'Label': 'polcurve_c03', 'OCV': 0.95},
                  {'Analysis': 'fc_durability', 'Label': 'fcdur', 'Verdict': 'dead'}]
new = _mk([FD()], 'job-6', '2026-08-02T00:00:00Z', sample='260601_fcdur_MEA7')
new['summary'] = [{'Analysis': 'fc_durability', 'Label': 'fcdur', 'Verdict': 'alive'}]
m3 = merge_detail_record(old, new)
check('a re-push replaces its own row even when another plot holds its label',
      [(r['Analysis'], r.get('Verdict')) for r in m3['summary']],
      [('polcurve', None), ('fc_durability', 'alive')])

# A stand declared on a re-push replaces the stored one (V5); the forms'
# default, "Keep stored stand", declares none and keeps it. A record never
# holds a derived stand, so an Auto-detect push keeps it too.
s1 = dict(first, stand='FCTS 2')
check('a stand declared on a re-push replaces the stored one (V5)',
      merge_detail_record(s1, dict(second, stand='Scribner 1')).get('stand'), 'Scribner 1')
check('... within a family too', merge_detail_record(s1, dict(second, stand='FCTS 4')).get('stand'),
      'FCTS 4')
check('... one declaring none keeps it', merge_detail_record(s1, second).get('stand'), 'FCTS 2')
check('... and a first stand is taken', merge_detail_record(first, dict(second, stand='FCTS 3'))
      .get('stand'), 'FCTS 3')

# The index derives a family from the files only for scripts whose files can
# tell the stands apart: FC Durability reads the same CSVs on both.
undeclared = dict(second, input_files=['a1_S_OCV_80Cell-100RH_0.1WH2-0.2WA.csv'])
check('an undeclared stand is derived from the files',
      build_index_entry(dict(undeclared, script='Fuel Cell ECSA'), 'b').get('stand'), 'FCTS')
check('... but never for FC Durability',
      'stand' in build_index_entry(dict(undeclared, script='FC Durability'), 'b'), False)
check('... whose declared stand is kept',
      build_index_entry(dict(undeclared, script='FC Durability', stand='Scribner 2'), 'b')
      .get('stand'), 'Scribner 2')

print("merge — index entry")

def _ent(job, ts, units, bin_id='BIN', script='Fuel Cell Full Analysis'):
    return {'job_id': job, 'sample_name': '260421_GSMA-Qual-1', 'script': script,
            'timestamp': ts, 'bin_id': bin_id, 'run_date': '2026-04-21',
            'Data': [{'Analysis': a, 'step': st,
                      **({'key_values': kv} if kv else {})} for a, st, kv in units]}

# The live duplicate: a degraded push then its retry.
e1 = _ent('j1', '2026-07-22T21:58:41Z',
          [('polcurve', 'b17b', {'OCV': 0.95}), ('cleaning', 'a4', None)])
e2 = _ent('j2', '2026-07-22T22:26:04Z',
          [('polcurve', 'b17b', {'OCV': 0.951}), ('cleaning', 'a4', None)])
me = merge_index_entry(e1, e2)
check('duplicate collapses to one set of units', len(me['Data']), 2)
check('retry value wins',
      [u['key_values']['OCV'] for u in me['Data'] if u['Analysis'] == 'polcurve'][0],
      0.951)
check('job_id is the last writer', me['job_id'], 'j2')
check('n_jobs counts contributors', me['n_jobs'], 2)
check('run_date is a property of the sample', me['run_date'], '2026-04-21')

# Additive: a new step is added rather than replacing.
e3 = _ent('j3', '2026-07-24T09:00:00Z',
          [('crossover', 'b39b', {'|j_xover|': 1.4})], script='H2 Crossover')
ma = merge_index_entry(me, e3)
check('new step appended', len(ma['Data']), 3)
check('script reflects the last writer', ma['script'], 'H2 Crossover')
check('n_jobs increments again', ma['n_jobs'], 3)

first_entry = merge_index_entry(None, e1)
check('first entry gets n_jobs 1', first_entry['n_jobs'], 1)

print("durability measurements: steps, characterization blocks, displacement")
from scripts.helpers.record import (  # noqa: E402
    CHAR_STEP_RE, bare_step, char_block, char_token, displaced_by, split_sidecars, stored_key,
    stored_plot_keys,
)

check('char_block: the characterization of a measurement step, else nothing',
      [char_block(x) for x in ('bol-a4', '150h-c40', '20_84h-c22-2', 'bol-b21b', 'c22', '', None,
                               'bol', '150h-', '150hc40', 'BOL-a4', '150h-c40-x', 'fcdur')],
      ['bol', '150h', '20_84h', 'bol', '', '', '', '', '', '', '', '', ''])
check('char_token: the protocol step inside it',
      [char_token(x) for x in ('150h-c40', 'bol-b21b-2', '20_84h-ab3', 'c40', '')],
      ['c40', 'b21b', 'ab3', '', ''])
check('bare_step: a plain step as a measurement names it, leading zeros dropped',
      [bare_step(x) for x in ('c03', 'A01', 'b21b', 'c40', 'ab007c', 'fcdur', '150h-c3', '', None, 'c')],
      ['c3', 'a1', 'b21b', 'c40', 'ab7c', '', '', '', '', ''])


def _dsc(pt, step=None, txt=None):
    """A sidecar, its step declared when given (as FC Durability declares a
    measurement's)."""
    sc = sidecar(pt, [txt] if txt else [])
    if step is not None:
        sc['metadata'] = {'conditions': {'step': step}}
    return sc


own, blocks = split_sidecars({
    'S-FCDurability-polcurve_bol_a6_S_PolarizationCurve_80C': _dsc('polcurve', 'bol-a6'),
    'S-FCDurability-crossover_150h_c41_S_H2X_80C': _dsc('crossover', '150h-c41'),
    'S-FCDurability-eis_150h-2_c43_S_GEIS_80C': _dsc('eis', '150h-c43-2'),
    'S-FCDurability-fcdur_timeline': _dsc('fcdur_timeline'),
    'S-FCDurability-polcurve_batch_overlay': _dsc('polcurve_overlay'),
    'S-FCAnalysis-polcurve_c40_S_PolarizationCurve_80C': _dsc('polcurve'),
})
check('split_sidecars: each measurement with its characterization; the rest stay with the record',
      (sorted(own), {b: sorted(v) for b, v in blocks.items()}),
      (['S-FCAnalysis-polcurve_c40_S_PolarizationCurve_80C', 'S-FCDurability-fcdur_timeline',
        'S-FCDurability-polcurve_batch_overlay'],
       {'bol': ['S-FCDurability-polcurve_bol_a6_S_PolarizationCurve_80C'],
        '150h': ['S-FCDurability-crossover_150h_c41_S_H2X_80C',
                 'S-FCDurability-eis_150h-2_c43_S_GEIS_80C']}))
check('... none for nothing', split_sidecars(None), ({}, {}))

dur_in = {'script': 'FC Durability', 'metrics': {
    'polcurve': {'p': {'conditions': {'step': '150h-c22'}}},
    'fc_durability': {'f': {'conditions': {}}}}}
gone = displaced_by(dur_in)
check('a durability run displaces what it covers, every earlier measurement, and a Full Analysis '
      'of the same files under the bare step (zero-padded or not)',
      [gone(k) for k in (('polcurve', '150h-c22'), ('fc_durability', ''), ('polcurve', 'bol-a6'),
                         ('eis', '300h-c50-2'), ('polcurve', 'c22'), ('polcurve', 'c022'))],
      [True] * 6)
check('... but not another analysis\'s step, another step, an OCV or a stepless overlay',
      [gone(k) for k in (('eis', 'c22'), ('polcurve', 'c2'), ('ocv', 'c22'), ('polcurve', ''),
                         ('polcurve', 'c22b'), ('polcurve', 'b22'))],
      [False] * 6)
fa_in = {'script': 'Fuel Cell Full Analysis', 'metrics': {
    'polcurve': {'p': {'conditions': {'step': 'c22'}}}}}
gone_fa = displaced_by(fa_in)
check('a Full Analysis displaces its own steps only, never a durability measurement',
      [gone_fa(k) for k in (('polcurve', 'c22'), ('polcurve', '150h-c22'), ('polcurve', 'bol-a6'))],
      [True, False, False])
stored_dur = dict(dur_in, script='Fuel Cell Full Analysis')
check('a stored record holding a durability run\'s measurements is that account whoever wrote it last: '
      'merged, it displaces an earlier one\'s',
      [displaced_by(stored_dur)(k) for k in (('polcurve', '150h-c22'), ('polcurve', 'bol-a6'),
                                              ('polcurve', 'c22'), ('eis', '300h-c50'), ('eis', 'c50'))],
      [True, True, True, True, False])
# A kind whose Full Analysis batch failed in the run is spared: its earlier
# measurements stay; the others go as before.
from scripts.helpers.record import FA_FAILED_KEY, keep_filed_units  # noqa: E402
failed_in = dict(dur_in, summary=[{'Analysis': 'fc_durability', 'Label': 'fcdur',
                                   FA_FAILED_KEY: 'eis, ecsa'}])
gone_f = displaced_by(failed_in)
check('... but for a kind whose Full Analysis batch failed in the run, named in its durability row',
      [gone_f(k) for k in (('eis', 'bol-a5'), ('ecsa', '150h-c36'), ('polcurve', 'bol-a6'),
                           ('crossover', '300h-c41'), ('polcurve', '150h-c22'))],
      [False, False, True, True, True])
check('... named in no other row', [displaced_by(dict(dur_in, summary=[
    {'Analysis': 'polcurve', 'Label': 'x', FA_FAILED_KEY: 'eis'}]))(('eis', 'bol-a5'))], [True])
# An index entry kept to the units its record files.
ent = {'Data': [{'Analysis': 'polcurve', 'step': 'bol-a6'}, {'Analysis': 'polcurve', 'step': '2h-c5'},
                {'Analysis': 'fc_durability', 'step': ''}]}
rec_f = {'metrics': {'polcurve': {'p': {'conditions': {'step': 'bol-a6'}}},
                     'fc_durability': {'f': {'conditions': {}}}}}
check('keep_filed_units: an entry\'s units those its record files, in place',
      (keep_filed_units(ent, rec_f) is ent, [(u['Analysis'], u['step']) for u in ent['Data']]),
      (True, [('polcurve', 'bol-a6'), ('fc_durability', '')]))

# A measurement's plot is keyed by the step its plot data declares; any other
# fuel-cell plot by its name, as always.
rec_k = {'metrics': {'polcurve': {
    'S-FCDurability-polcurve_bol_a6_S_PolarizationCurve_80C': {'conditions': {'step': 'bol-a6'}},
    'S-FCAnalysis-polcurve_c40_S_PolarizationCurve_80C': {'conditions': {'step': 'c40'}}}}}
sc_k = {'S-FCDurability-polcurve_bol_a6_S_PolarizationCurve_80C': _dsc('polcurve', 'bol-a6'),
        'S-FCAnalysis-polcurve_c40_S_PolarizationCurve_80C': _dsc('polcurve')}
keys_k = stored_plot_keys(rec_k, sc_k)
check('stored_key: a measurement by its declared step, another plot by its name',
      [stored_key(n, ('polcurve', parse_conditions(n).get('step') or ''), keys_k) for n in sorted(sc_k)],
      [('polcurve', 'c40'), ('polcurve', 'bol-a6')])


def _mkd(plots, job, ts, script='FC Durability', sample='260601_DUR-9'):
    """A detail record from (plot_name, plot_type, readout, declared step)."""
    tmp = tempfile.mkdtemp()
    try:
        d = Path(tmp) / 'o' / '_plot_data'
        d.mkdir(parents=True)
        for name, pt, txt, step in plots:
            (d / f'{name}.json').write_text(json.dumps(_dsc(pt, step, txt)))
        return build_detail_record(job_id=job, sample_name=sample, script=script, timestamp=ts,
                                   input_files=[f'{job}.csv'], output_dir=Path(tmp) / 'o')
    finally:
        shutil.rmtree(tmp)


S9 = '260601_DUR-9'
# A measurement as FC Durability names it: the file's step, then when it was
# taken, then the rest of the file's name (fc_durability_analysis.
# measurement_labels).
M = lambda kind, pt, block, st, txt: (f'{S9}-FCDurability-{kind}_{st}_{block}_S_{kind.upper()}_80.3Cell-100RH',
                                       pt, txt, f"{block.replace('_', '-')}-{st}" if block else None)
FDT = (f'{S9}-FCDurability-fcdur_timeline', 'fcdur_timeline', None, None)
fa = _mkd([(f'{S9}-FCAnalysis-polcurve_c40_S_POLCURVE_80.3Cell-100RH', 'polcurve', 'OCV = 0.95 V', None),
           (f'{S9}-FCAnalysis-ocv_c10_S_OCV_80.3Cell-100RH', 'ocv', None, None),
           (f'{S9}-FCAnalysis-eis_c43_S_EIS_80.3Cell-100RH', 'eis', None, None)],
          'job-fa', '2026-08-01T00:00:00Z', script='Fuel Cell Full Analysis')
fa['summary'] = [{'Analysis': 'polcurve', 'Label': 'c40_S_POLCURVE_80.3Cell-100RH', 'OCV': 0.95},
                 {'Analysis': 'eis', 'Label': 'c43_S_EIS_80.3Cell-100RH', 'HFR': 0.05}]
d1 = _mkd([FDT, M('ecsa', 'ecsa_hupd', 'bol', 'a4', 'RF = 60'),
           M('polcurve', 'polcurve', '150h', 'c40', 'OCV = 0.94 V'),
           M('crossover', 'crossover', '150h', 'c41', '|j_xover| = 3.0 mA/cm2')],
          'job-d1', '2026-08-02T00:00:00Z')
d1['summary'] = [{'Analysis': 'fc_durability', 'Label': 'fcdur', 'Verdict': 'alive'},
                 {'Analysis': 'ecsa', 'Label': 'a4_bol_S_ECSA_80.3Cell-100RH', 'average_RF': 60.0},
                 {'Analysis': 'polcurve', 'Label': 'c40_150h_S_POLCURVE_80.3Cell-100RH', 'OCV': 0.94},
                 {'Analysis': 'crossover', 'Label': 'c41_150h_S_CROSSOVER_80.3Cell-100RH',
                  'j_xover_mA_cm2': 3.0}]
check('a durability record: each measurement under its step, the trend plots stepless',
      sorted(touched_units(d1)),
      [('crossover', '150h-c41'), ('ecsa', 'bol-a4'), ('fc_durability', ''), ('polcurve', '150h-c40')])
m1 = merge_detail_record(fa, d1)
check('a durability run after a Full Analysis of its files: the measurements it files replace that '
      'analysis\'s, which it does not have stay (an OCV step, an EIS it did not file)',
      sorted(touched_units(m1)),
      [('crossover', '150h-c41'), ('ecsa', 'bol-a4'), ('eis', 'c43'), ('fc_durability', ''),
       ('ocv', 'c10'), ('polcurve', '150h-c40')])
check('... rows likewise', sorted((r['Analysis'], r['Label']) for r in m1['summary']),
      [('crossover', 'c41_150h_S_CROSSOVER_80.3Cell-100RH'), ('ecsa', 'a4_bol_S_ECSA_80.3Cell-100RH'),
       ('eis', 'c43_S_EIS_80.3Cell-100RH'), ('fc_durability', 'fcdur'),
       ('polcurve', 'c40_150h_S_POLCURVE_80.3Cell-100RH')])
check('... and plot data', sorted(decode_sidecars(m1)), sorted(
    [n for n in decode_sidecars(d1)] + [f'{S9}-FCAnalysis-ocv_c10_S_OCV_80.3Cell-100RH',
                                        f'{S9}-FCAnalysis-eis_c43_S_EIS_80.3Cell-100RH']))
# Re-run with the hours moved (a folder left out, say) and one crossover gone:
# the run is the test's whole account, so nothing of the first one's stays.
d2 = _mkd([FDT, M('ecsa', 'ecsa_hupd', 'bol', 'a4', 'RF = 61'),
           M('polcurve', 'polcurve', '148h', 'c40', 'OCV = 0.93 V')],
          'job-d2', '2026-08-03T00:00:00Z')
d2['summary'] = [{'Analysis': 'fc_durability', 'Label': 'fcdur', 'Verdict': 'dead'},
                 {'Analysis': 'ecsa', 'Label': 'a4_bol_S_ECSA_80.3Cell-100RH', 'average_RF': 61.0},
                 {'Analysis': 'polcurve', 'Label': 'c40_148h_S_POLCURVE_80.3Cell-100RH', 'OCV': 0.93}]
m2 = merge_detail_record(m1, d2)
check('a durability re-run replaces every measurement the first one filed, whatever its hours',
      sorted(touched_units(m2)),
      [('ecsa', 'bol-a4'), ('eis', 'c43'), ('fc_durability', ''), ('ocv', 'c10'),
       ('polcurve', '148h-c40')])
check('... rows', sorted((r['Analysis'], r['Label'], r.get('Verdict') or r.get('OCV') or r.get('average_RF')
                          or r.get('HFR')) for r in m2['summary']),
      [('ecsa', 'a4_bol_S_ECSA_80.3Cell-100RH', 61.0), ('eis', 'c43_S_EIS_80.3Cell-100RH', 0.05),
       ('fc_durability', 'fcdur', 'dead'), ('polcurve', 'c40_148h_S_POLCURVE_80.3Cell-100RH', 0.93)])
check('... plot data', sorted(decode_sidecars(m2)), sorted(
    [n for n in decode_sidecars(d2)] + [f'{S9}-FCAnalysis-ocv_c10_S_OCV_80.3Cell-100RH',
                                        f'{S9}-FCAnalysis-eis_c43_S_EIS_80.3Cell-100RH']))
# A Full Analysis after it keeps the measurements: its own steps are bare.
fa2 = _mkd([(f'{S9}-FCAnalysis-polcurve_c40_S_POLCURVE_80.3Cell-100RH', 'polcurve', 'OCV = 0.92 V', None)],
           'job-fa2', '2026-08-04T00:00:00Z', script='Fuel Cell Full Analysis')
fa2['summary'] = [{'Analysis': 'polcurve', 'Label': 'c40_S_POLCURVE_80.3Cell-100RH', 'OCV': 0.92}]
m3 = merge_detail_record(m2, fa2)
check('a Full Analysis after a durability run leaves its measurements',
      sorted(touched_units(m3)),
      [('ecsa', 'bol-a4'), ('eis', 'c43'), ('fc_durability', ''), ('ocv', 'c10'),
       ('polcurve', '148h-c40'), ('polcurve', 'c40')])
# The file measured twice: the durability's row and the Full Analysis's each
# go with their own plot -- neither label is in the other's plot name -- so a
# Full Analysis run again replaces its own row and only its own.
fa3 = _mkd([(f'{S9}-FCAnalysis-polcurve_c40_S_POLCURVE_80.3Cell-100RH', 'polcurve', 'OCV = 0.91 V', None)],
           'job-fa3', '2026-08-05T00:00:00Z', script='Fuel Cell Full Analysis')
fa3['summary'] = [{'Analysis': 'polcurve', 'Label': 'c40_S_POLCURVE_80.3Cell-100RH', 'OCV': 0.91}]
m4 = merge_detail_record(m3, fa3)
check('... and run again replaces its own row, not the measurement\'s',
      sorted((r['Label'], r.get('OCV')) for r in m4['summary'] if r['Analysis'] == 'polcurve'),
      [('c40_148h_S_POLCURVE_80.3Cell-100RH', 0.93), ('c40_S_POLCURVE_80.3Cell-100RH', 0.91)])
kv4 = {u['step']: (u.get('key_values') or {}).get('OCV') for u in build_index_entry(m4, 'B')['Data']
       if u['Analysis'] == 'polcurve'}
check('... each unit with its own row\'s values', kv4, {'148h-c40': 0.93, 'c40': 0.91})
check('every measurement step a durability run writes is one the store reads as one',
      all(CHAR_STEP_RE.match(x) for x in ('bol-a4', '150h-c40', '20_84h-c22-2', '0_5h-ab12c', '1000h-z9')),
      True)

print("steps past z: za to zz, then zza to zzz")
# The protocol's steps run a to z, then za to zz, then zza to zzz. Read with
# one letter, every step from za on was no step at all, and a run's plots past
# z at one condition collapsed into one index unit (December 2026).
PAST_Z = ('y5', 'z12', 'za3', 'zb10', 'zy4', 'zz7', 'zza1', 'zzb2', 'zzz2', 'zzza1',
          'z3b', 'za3b', 'zz1b', 'zza12c')
check('a station step past z is a step, however far the protocol runs',
      [parse_conditions(f'261008_SYN-S1-FCAnalysis-polcurve_{s}_SYN-S1_PolarizationCurve_'
                        f'80Cell-95RH_0.2WH2-0.2WA.png').get('step') for s in PAST_Z],
      list(PAST_Z))
check('... a Scribner step too, upper case read as lower',
      [parse_conditions(f'ocv_{s}_Purge_25C-Dry_0o5N2-0o5N2_0kPa.png').get('step')
       for s in ('za3', 'ZZA1', 'ZzB2', 'zzz2B')],
      ['za3', 'zza1', 'zzb2', 'zzz2b'])
NOT_STEPS = ('Gen2', 'Rev2A', 'Ramp0', 'shutdown1', 'MEA7', 'FCS6', 'cm2', 'ELX1',
             'az3', 'aza1', 'zaz1', 'za', 'zzz')
check('... but no other run of letters: sample-name fragments, words, a letter before a z',
      [parse_conditions(f'261008_{t}_SYN-S1_OCV_80Cell-95RH.png').get('step') for t in NOT_STEPS],
      [None] * len(NOT_STEPS))
check('... and a step after such a fragment is still found',
      parse_conditions('261008_SYN-S1_Rev2A_za3_OCV_80Cell-95RH.png').get('step'), 'za3')
# Known limitation: a Z, then a letter and digits, has a step's shape past z,
# so a sample label of that shape reads as one. Pinned deliberately.
check('a Z, a letter and digits reads as a step (known)',
      parse_conditions('261008_Zn2_SYN-S1_OCV_80Cell-95RH.png').get('step'), 'zn2')

tmp = tempfile.mkdtemp()
try:
    d = Path(tmp) / 'output' / '_plot_data'
    d.mkdir(parents=True)
    ocv_z = {'z9': 0.95, 'za1': 0.94, 'za2': 0.93, 'zb1': 0.92, 'zz1': 0.91, 'zza1': 0.90,
             'zzz2': 0.89}
    for st in ocv_z:
        (d / f'polcurve_{st}_IV_80C_95RH.json').write_text(json.dumps(sidecar('polcurve')))
    rec_z = build_detail_record(
        job_id='jz', sample_name='SYN-S1', script='Fuel Cell Full Analysis',
        timestamp='t', input_files=[], output_dir=Path(tmp) / 'output',
        summary=[{'Label': f'{st}_IV_80C_95RH', 'Analysis': 'polcurve', 'OCV': v}
                 for st, v in ocv_z.items()])
    check('steps past z at one condition are index units of their own, each with its own values',
          sorted((u['step'], (u.get('key_values') or {}).get('OCV'))
                 for u in build_index_entry(rec_z, 'binz')['Data']),
          sorted(ocv_z.items()))
finally:
    shutil.rmtree(tmp)

# A row goes with the plot whose name holds its label. Past z, one step's
# label is inside a later step's plot name when the rest of the file name is
# the same (a1's in za1's, za1's in zza1's), so a label counts only where it
# starts a part of the name.
from scripts.helpers.record import _annotate_summary_rows, label_in_name  # noqa: E402
TZ = '_SYN-S1_PolarizationCurve_80Cell-95RH_0.2WH2-0.2WA'
check('label_in_name: a label where it starts a part of the name, never inside a later step\'s',
      [label_in_name(lab, name) for lab, name in (
          (f'za1{TZ}', f'SYN-S1-FCAnalysis-polcurve_za1{TZ}'),
          (f'za1{TZ}', f'SYN-S1-FCAnalysis-polcurve_zza1{TZ}'),
          (f'a1{TZ}', f'SYN-S1-FCAnalysis-polcurve_za1{TZ}'),
          (f'a1{TZ}', f'polcurve_a1{TZ}_tafel'),
          (f'a1{TZ}', f'a1{TZ}'),
          ('fcdur', 'S-FCDurability-fcdur_timeline'),
          ('', 'polcurve_a1'),
          ('1_IV', 'polcurve_b11_IV'),
          (f'za1{TZ}', f'polcurve_zza1{TZ}_za1{TZ}'))],
      [True, False, False, True, True, True, False, False, True])


def _fa_z(steps_ocv, job, ts, analysis=True):
    """A Full Analysis record of pol curves at the given steps, one summary row
    each, every file named alike but for its step; its rows without their
    Analysis, as a standalone script writes them, when `analysis` is false."""
    tmp = tempfile.mkdtemp()
    try:
        d = Path(tmp) / 'o' / '_plot_data'
        d.mkdir(parents=True)
        for st, _ in steps_ocv:
            (d / f'SYN-S1-FCAnalysis-polcurve_{st}{TZ}.json').write_text(json.dumps(sidecar('polcurve')))
        return build_detail_record(
            job_id=job, sample_name='SYN-S1', script='Fuel Cell Full Analysis', timestamp=ts,
            input_files=[], output_dir=Path(tmp) / 'o',
            summary=[dict({'Analysis': 'polcurve'} if analysis else {}, Label=f'{st}{TZ}', OCV=v)
                     for st, v in steps_ocv])
    finally:
        shutil.rmtree(tmp)


for analysis in (True, False):
    m_z = merge_detail_record(
        merge_detail_record(_fa_z([('zza1', 0.91)], 'jz1', '2026-12-01T00:00:00Z', analysis),
                            _fa_z([('a1', 0.95), ('za1', 0.93)], 'jz2', '2026-12-02T00:00:00Z', analysis)),
        _fa_z([('zza1', 0.80)], 'jz3', '2026-12-03T00:00:00Z', analysis))
    how = 'rows naming their analysis' if analysis else 'rows naming no analysis'
    check(f'a re-run of zza1 replaces its own row and keeps a1\'s and za1\'s, whose labels its plot name '
          f'holds ({how})',
          sorted((r['Label'].split('_')[0], r.get('OCV')) for r in m_z['summary']),
          [('a1', 0.95), ('za1', 0.93), ('zza1', 0.8)])
    check(f'... and each unit has its own row\'s values ({how})',
          sorted((u['step'], (u.get('key_values') or {}).get('OCV'))
                 for u in build_index_entry(m_z, 'binm')['Data']),
          [('a1', 0.95), ('za1', 0.93), ('zza1', 0.8)])

# A record stored before steps ran past z filed za1's and za2's plots with no
# step, or another token's (h2x, from a crossover file's H2X). Run again, its
# rows go with the steps their plots stand for now, so the new rows replace
# them in one push; merged with another record of its time (find_duplicates,
# migrate_samples), with the steps both were stored with, as before.
def _old_rules(rec, step='h2x'):
    """A record as the one-letter reader filed it: za1's and za2's plots under
    another token's step (h2x), or with none, as a pol curve's name gave them."""
    for name, e in rec['metrics']['polcurve'].items():
        if '_za' in name:
            if step:
                e['conditions']['step'] = step
            else:
                e['conditions'].pop('step', None)
    return rec


for analysis in (True, False):
    how = 'rows naming their analysis' if analysis else 'rows naming no analysis'
    m_o = merge_detail_record(
        _old_rules(_fa_z([('a1', 0.95), ('za1', 0.93), ('za2', 0.92)], 'jo', '2026-11-01T00:00:00Z', analysis)),
        _fa_z([('za1', 0.83), ('za2', 0.82)], 'jn', '2026-12-05T00:00:00Z', analysis))
    check(f'a run again of a record stored before steps ran past z replaces its rows in one push ({how})',
          sorted((r['Label'].split('_')[0], r.get('OCV')) for r in m_o['summary']),
          [('a1', 0.95), ('za1', 0.83), ('za2', 0.82)])
    check(f'... and its units show the new values ({how})',
          sorted((u['step'], (u.get('key_values') or {}).get('OCV'))
                 for u in build_index_entry(m_o, 'bino')['Data']),
          [('a1', 0.95), ('za1', 0.83), ('za2', 0.82)])
    for old_step in ('h2x', ''):
        m_oo = merge_detail_record(
            _old_rules(_fa_z([('za1', 0.75), ('za2', 0.76)], 'jo1', '2026-10-01T00:00:00Z', analysis), old_step),
            _old_rules(_fa_z([('za1', 0.77), ('za2', 0.78)], 'jo2', '2026-10-02T00:00:00Z', analysis), old_step))
        check(f'two records stored before steps ran past z, merged: the later one\'s rows replace the earlier\'s '
              f'(stored {old_step or "with no step"}, {how})',
              sorted((r['Label'].split('_')[0], r.get('OCV')) for r in m_oo['summary']),
              [('za1', 0.77), ('za2', 0.78)])
check('... while a durability measurement\'s row keeps its declared step, an electrolyzer cell\'s its cell',
      [a['_step'] for a in _annotate_summary_rows({
          'metrics': {'polcurve': {'S-FCDurability-polcurve_c22_150h_S_X': {'conditions': {'step': '150h-c22'}}},
                      'elx_polcurve': {'S-ElxPolCurve-polcurve_a1-rev2': {'conditions': {'step': 'cell-7'}}}},
          'summary': [{'Analysis': 'polcurve', 'Label': 'c22_150h_S_X'},
                      {'Analysis': 'elx_polcurve', 'Label': 'polcurve_a1-rev2'}]})],
      ['150h-c22', 'cell-7'])

# The workbook's Summary sheet puts each row with its own plot's step, and a
# row whose plot was not drawn with none, never a later step's.
from scripts.helpers import xlsx_export as _XZ  # noqa: E402
rec_x = {'metrics': {'polcurve': {f'SYN-S1-FCAnalysis-polcurve_{s}{TZ}': {
             'conditions': parse_conditions(f'SYN-S1-FCAnalysis-polcurve_{s}{TZ}'), 'values': {}}
             for s in ('za1', 'zza1')}},
         'summary': [{'Analysis': 'polcurve', 'Label': f'{s}{TZ}', 'OCV': v}
                     for s, v in (('a1', 0.95), ('za1', 0.93), ('zza1', 0.91))]}
check('xlsx: each row\'s step its own plot\'s, none for a row whose plot was not drawn',
      [(r[0].split('_')[0], r[1]) for r in _XZ._summary_table(rec_x, 'polcurve')[1]],
      [('a1', ''), ('za1', 'za1'), ('zza1', 'zza1')])
rec_b = {'metrics': {'polcurve': {'SYN-S1-polcurve_za1_X': {'conditions': {'step': 'za1'}}},
                     'crossover': {'SYN-S1-crossover_a1_X': {'conditions': {'step': 'a1'}}}},
         'summary': [{'Label': 'a1_X', 'j': 1.0}]}
check('xlsx: a row naming no analysis goes with the analysis whose plot it names, not one where a '
      'later step\'s name holds it',
      [len(_XZ._summary_rows_for(rec_b, b)) for b in ('polcurve', 'crossover')], [0, 1])
check('label_in_name: a character that is no ASCII letter or digit starts a part, as the page has it',
      [label_in_name('a1_X', n) for n in ('polcurve_éa1_X', 'polcurve_²a1_X', 'polcurve_Ra1_X')],
      [True, True, False])

check('a durability measurement past z is one: its characterization, its protocol step, the bare step',
      [(char_block(x), char_token(x), bare_step(char_token(x)))
       for x in ('150h-za3', 'bol-zz1', '20_84h-zza1', '150h-zzz2-2', '0_5h-zza012c')],
      [('150h', 'za3', 'za3'), ('bol', 'zz1', 'zz1'), ('20_84h', 'zza1', 'zza1'),
       ('150h', 'zzz2', 'zzz2'), ('0_5h', 'zza012c', 'zza12c')])
check('... and one filed under the two-letter rule still reads back',
      [char_block('150h-ab3'), char_token('bol-ab3-2'), bare_step('ab007c')], ['150h', 'ab3', 'ab7c'])
check('... but a step that only looks like one is none: an electrolyzer cell typed bol-mea1 or 500h-cell2',
      [(char_block(x), bare_step(x.partition('-')[2])) for x in ('bol-mea1', '500h-cell2', '150h-abc1', 'bol-zab1')],
      [('', '')] * 4)
gone_elx = displaced_by({'script': 'Electrolyzer Pol Curve', 'metrics': {
    'elx_polcurve': {'p': {'conditions': {'step': 'bol-mea2'}}}}})
check('... so a run of one such cell leaves another\'s alone, as no durability account would',
      [gone_elx(k) for k in (('elx_polcurve', 'bol-mea1'), ('elx_polcurve', '500h-cell1'),
                             ('elx_polcurve', 'bol-mea2'))],
      [False, False, True])
gone_z = displaced_by({'script': 'FC Durability', 'metrics': {
    'polcurve': {'p': {'conditions': {'step': '150h-za3'}}},
    'crossover': {'x': {'conditions': {'step': 'bol-zza1'}}}}})
check('a durability run displaces a Full Analysis of its steps past z, zero-padded or not',
      [gone_z(k) for k in (('polcurve', 'za3'), ('polcurve', 'za03'), ('crossover', 'zza1'),
                           ('crossover', 'ZZA01'))],
      [True] * 4)
check('... but not a step beside them: z3, zb3, zza3, za3b, zz1, zzb1',
      [gone_z(k) for k in (('polcurve', 'z3'), ('polcurve', 'zb3'), ('polcurve', 'zza3'),
                           ('polcurve', 'za3b'), ('crossover', 'zz1'), ('crossover', 'zzb1'))],
      [False] * 6)

print("xlsx export")
from scripts.helpers import xlsx_export as _X
from openpyxl import load_workbook as _lw
import io as _io

check('sheet name sanitised',
      _X.safe_sheet_name('Power density (mW/cm²)'), 'Power density (mW-cm²)')
check('sheet name truncated to 31',
      len(_X.safe_sheet_name('x' * 60)), 31)
_used = set()
check('duplicate sheet names disambiguated',
      [_X.safe_sheet_name('Panel', _used), _X.safe_sheet_name('Panel', _used)],
      ['Panel', 'Panel (2)'])

tmp = tempfile.mkdtemp()
try:
    d = Path(tmp) / 'o' / '_plot_data'
    d.mkdir(parents=True)
    (d / 'polcurve_b4_IV_80C_95RH.json').write_text(json.dumps({
        'plot_type': 'polcurve', 'data': {'axes': [{
            'title': 'Polarization Curve', 'xlabel': 'j', 'ylabel': 'V',
            'texts': [{'text': 'OCV = 0.95 V'}], 'axhlines': [], 'axvlines': [],
            'lines': [{'label': 'Cell voltage', 'x': [0, 1, 2], 'y': [0.9, 0.7, 0.5]}]}]}}))
    # Cleaning has metrics but no sidecar — the exclusion case.
    (d / 'cleaning_cycles_a4.json').write_text(json.dumps({
        'plot_type': 'cleaning_cycles', 'data': {'axes': [{
            'texts': [{'text': 'Cycles = 50'}], 'axhlines': [], 'axvlines': [],
            'lines': []}]}}))
    rec = build_detail_record(
        job_id='jx', sample_name='260421_GSMA-Qual-1',
        script='Fuel Cell Full Analysis', timestamp='2026-07-22T22:26:04Z',
        input_files=['a.fcd'], output_dir=Path(tmp) / 'o',
        summary=[{'Label': 'b4_IV_80C_95RH', 'Analysis': 'polcurve', 'OCV': 0.9}])

    wb = _lw(_io.BytesIO(_X.build_sample_workbook(rec)))
    check_true('sample workbook has Sample Info', 'Sample Info' in wb.sheetnames)
    check_true('sample workbook has a polcurve Summary',
               any('polcurve Summary' == n for n in wb.sheetnames))
    check_true('sample workbook has a polcurve Data',
               any('polcurve Data' == n for n in wb.sheetnames))
    # Values must be the plotted values, not rounded or re-derived.
    ws = wb['polcurve Data']
    col = [ws.cell(row=r, column=2).value for r in range(3, 6)]
    check('data sheet carries the plotted series', col, [0.9, 0.7, 0.5])

    # A bucket with no stored sidecar still gets a sheet, saying why.
    cl = [n for n in wb.sheetnames if n.startswith('cleaning Data')]
    check('cleaning gets a Data sheet', len(cl), 1)
    check_true('cleaning sheet explains the omission',
               'not stored' in str(wb[cl[0]].cell(row=3, column=1).value))

    wb2 = _lw(_io.BytesIO(_X.build_analysis_workbook(rec, 'polcurve')))
    check_true('analysis workbook is scoped',
               all('cleaning' not in n for n in wb2.sheetnames))

    wb3 = _lw(_io.BytesIO(_X.build_plot_workbook(rec, 'polcurve_b4_IV_80C_95RH')))
    check_true('plot workbook has Plot Info', 'Plot Info' in wb3.sheetnames)
    check_true('plot workbook has Readouts', 'Readouts' in wb3.sheetnames)
    check_true('plot workbook has a panel sheet',
               'Polarization Curve' in wb3.sheetnames)

    check('filename for a sample', _X.export_filename(rec),
          '260421_GSMA-Qual-1.xlsx')
    check('filename for an analysis', _X.export_filename(rec, 'polcurve'),
          '260421_GSMA-Qual-1_polcurve.xlsx')
finally:
    shutil.rmtree(tmp)

print(f"\n{_passed} passed, {_failed} failed")
sys.exit(1 if _failed else 0)
