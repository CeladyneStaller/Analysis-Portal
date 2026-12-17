"""Activation in Comparisons (December 17, 2026): the registry's three values, the index, the series the chart reads
and the comparison Export draws.

Checked on invented break-in files with known answers (the repository is public; no lab data), shaped like the
protocol the chart was built for: b1 a hold at one voltage, b2 cycling between two others, OCV at the start of
each, logged by an FCTS station (s, mV, mA, mW).
  1. The registry: j_max (ranked), V @ j_max (read with it), Duration (minutes, a sample's steps summed); a name in
     two units across analyses is left out of the unit table, and in one analysis it raises.
  2. Full Analysis: each file's figure in its time unit, with its current density and its voltage on one time axis;
     its readout against the files' own minute means.
  3. Into the store: a unit per step with its three values and conditions; the stitched figure of a sample's files
     promotes nothing beside them; a lone file with no step is kept; an FC Durability break-in under its
     characterization.
  4. The series: an activation figure sent whole when asked for (its current and voltage paired point for point),
     thinned otherwise; where each step starts, carried to the comparison only as a number of hours.
  5. Comparisons' Export: the figure of two panels in hours, joined as the chart is, each legend entry with its
     values; the workbook's Curves and Data sheets; a figure with no current density named and left out.
  6. Mutants of the Export's activation figure, each caught by section 5's checks.

Run on its own:  PYTHONPATH=. python scripts/helpers/test_activation.py
"""
import contextlib
import io
import json
import math
import os
import shutil
import sys
import tempfile
import types
import warnings
from pathlib import Path

os.environ.setdefault('MPLBACKEND', 'Agg')
import numpy as np
from openpyxl import load_workbook

passed = failed = 0
_quiet = False      # a mutant's run: count nothing, only note that a check failed
_hit = False


def _fail(msg):
    global failed, _hit
    if _quiet:
        _hit = True
        return
    failed += 1
    print(msg)


def _pass():
    global passed
    if not _quiet:
        passed += 1


def check(name, got, want):
    if got == want:
        _pass()
    else:
        _fail(f'  FAIL {name}\n       got  {got!r}\n       want {want!r}')


def near(name, got, want, tol):
    """got within `tol` of want (both numbers, or equal-length lists of them)."""
    a = got if isinstance(got, (list, tuple)) else [got]
    b = want if isinstance(want, (list, tuple)) else [want]
    if len(a) == len(b) and all(isinstance(x, (int, float)) and isinstance(y, (int, float)) and abs(x - y) <= tol
                                for x, y in zip(a, b)):
        _pass()
    else:
        _fail(f'  FAIL {name}: got {got!r}, want {want!r} within {tol:g}')


with contextlib.redirect_stdout(io.StringIO()):
    import scripts.activation_analysis as AA
    import scripts.fuelcell_analysis as FA
    import scripts.fc_durability_analysis as FD
    import scripts.compare_polcurves as CP
    from scripts.helpers import record as REC
    from scripts.helpers import registry as REG
    from scripts.helpers import jsonbin, viewstore

warnings.filterwarnings('ignore', message='Title is more than 31 characters')
tmp = Path(tempfile.mkdtemp(prefix='act_'))
AREA = 5.0
COND = '80Cell-100RH_1.5WH2-2.0WA'


# ── Invented break-ins ───────────────────────────────────────────────────────────────────────────────────────────
def _act(t_h, tau):
    """How far along its break-in a cell is, t_h hours in: 0.55 at the start, towards 1."""
    return 0.55 + 0.45 * (1 - np.exp(-t_h / tau))


J_AT = {0.60: 0.95, 0.65: 0.80, 0.80: 0.27, 0.50: 1.32}     # A/cm² at each voltage, broken in


def hold_file(hours, volts, ocv_min, t0_h=0.0, tau=2.0, seed=1):
    """A hold at `volts` after `ocv_min` minutes at OCV, logged every second: t (s), j (A/cm²), V (V)."""
    t = np.arange(0, hours * 3600, 1.0)
    rng = np.random.default_rng(seed)
    held = t >= ocv_min * 60
    j = np.where(held, J_AT[volts] * _act(t0_h + t / 3600, tau) + rng.normal(0, 0.003, t.size), 0.0004)
    return t, j, np.where(held, volts, 0.95)


def cycling_file(hours, ocv_min=2, hold_min=10, t0_h=1.5, tau=2.0, seed=2):
    """Holds of `hold_min` minutes alternating 0.80 and 0.50 V after `ocv_min` minutes at OCV."""
    t = np.arange(0, hours * 3600, 1.0)
    rng = np.random.default_rng(seed)
    after = np.clip(t / 60.0 - ocv_min, 0, None)
    v = np.where((after // hold_min) % 2 == 0, 0.80, 0.50)
    j = np.where(v == 0.80, J_AT[0.80], J_AT[0.50]) * _act(t0_h + t / 3600, tau) + rng.normal(0, 0.003, t.size)
    ocv = t < ocv_min * 60
    return t, np.where(ocv, 0.0004, j), np.where(ocv, 0.95, v)


def write_fcts(path, t, j, v):
    """The FCTS layout a break-in is logged in: s, mV, mA, mW."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w') as fh:
        fh.write('s,mV,mA,mW\n')
        fh.writelines(f'{a:.0f},{u * 1000:.2f},{c * AREA * 1000:.4f},{u * c * AREA * 1000:.4f}\n'
                      for a, c, u in zip(t, j, v))


def minute_means(t, j, v, step=60.0):
    """The file's one-minute means as the analysis keeps them: a mean of every point within half a minute of each
    whole minute from its start (activation_analysis.resample_activation), written out again here."""
    g = np.arange(t[0], t[-1] + step * 0.01, step)
    inside = [(t >= x - step / 2) & (t < x + step / 2) for x in g]
    return g, np.array([j[m].mean() for m in inside]), np.array([v[m].mean() for m in inside])


def read_back(path):
    """A file as written (mV and mA to the digits logged): t (s), j (A/cm²), V (V)."""
    a = np.loadtxt(path, delimiter=',', skiprows=1)
    return a[:, 0], a[:, 2] * 0.001 / AREA, a[:, 1] * 0.001


def known(k):
    """File k's readout values, from its minute means: j_max, V @ j_max, Duration (min)."""
    g, jm, vm = minute_means(*LOGGED[k])
    i = int(np.argmax(jm))
    return jm[i], vm[i], (g[-1] - g[0]) / 60.0


# What each file is: (folder, name, data). Sample A: a 1.5 h hold at 0.60 V and 8 h of cycling (480 minutes: more
# than the 400 points a chart is otherwise sent); sample B: one 1 h hold at 0.65 V whose name has no step.
FILES = {
    'b1': ('A', f'b1_261216_Synth-A_BreakIn_{COND}.csv', hold_file(1.5, 0.60, 3)),
    'b2': ('A', f'b2_261216_Synth-A_BreakIn_{COND}.csv', cycling_file(8.0)),
    'lone': ('B', f'261216_Synth-B_BreakIn_{COND}.csv', hold_file(1.0, 0.65, 2, seed=5)),
}
for _, (d, name, (t, j, v)) in FILES.items():
    write_fcts(tmp / d / name, t, j, v)
LOGGED = {k: read_back(tmp / d / name) for k, (d, name, _) in FILES.items()}


# ── 1. Registry ──────────────────────────────────────────────────────────────────────────────────────────────────
print('1. the registry')
ms = REG.METRICS['activation']
check('three values: j_max, V @ j_max, Duration; their units; j_max ranked higher-better, the others not',
      [(m['name'], m['unit'], m['better'], m['index']) for m in ms],
      [('j_max', 'A/cm²', 1, True), ('V @ j_max', 'V', 0, True), ('Duration', 'min', 0, True)])
check('... read from the summary fields, then the readout',
      [m['sources'] for m in ms], [['j_max_A_cm2', 'j_max'], ['V_at_j_max', 'V @ j_max'], ['duration_min', 'Duration']])
check('... V @ j_max read with j_max, Duration a sum (A-8 b), no other metric either',
      ([(m['name'], m.get('follows'), m.get('total')) for m in ms],
       [(a, m['name']) for a, xs in REG.METRICS.items() for m in xs if ('follows' in m or 'total' in m) and a != 'activation']),
      ([('j_max', None, None), ('V @ j_max', 'j_max', None), ('Duration', None, True)], []))
check('... and sent to the page with them', [(m.get('follows'), m.get('total')) for m in REG.as_json()['metrics']['activation']],
      [(None, None), ('j_max', None), (None, True)])
check('Activation a fuel-cell analysis, its stitched figure named as the batch plot that promotes nothing',
      {k: REG.ANALYSES['activation'].get(k) for k in ('label', 'family', 'batch_plot')},
      {'label': 'Activation', 'family': 'fc', 'batch_plot': 'activation_sequential'})
check('... the only analysis with one', [a for a, x in REG.ANALYSES.items() if x.get('batch_plot')], ['activation'])
units = REG.key_value_units()
check('the unit table: j_max and V @ j_max in theirs; Duration (minutes here, an electrolyzer test\'s hours) in none',
      (units.get('j_max'), units.get('V @ j_max'), 'Duration' in units, units.get('Hours tested')),
      ('A/cm²', 'V', False, 'h'))
check('... as the record documents it', REC.KEY_VALUE_UNITS == units, True)
check('... the electrolyzer test\'s Duration still in hours under its own analysis',
      [m['unit'] for a, xs in REG.METRICS.items() for m in xs if m['name'] == 'Duration' and a != 'activation'], ['h'])
REG.METRICS['activation'].append(REG._metric('j_max', ['x'], 'mA/cm²'))
try:
    REG.key_value_units()
    got = 'no error'
except ValueError as e:
    got = str(e)
finally:
    REG.METRICS['activation'].pop()
check('one analysis naming a value twice in two units: an error', got,
      "registry: 'j_max' is stored in A/cm² and in mA/cm² under 'activation'")


# ── 2. Full Analysis ─────────────────────────────────────────────────────────────────────────────────────────────
print('2. Full Analysis')
fa = {}
for d in ('A', 'B'):
    with contextlib.redirect_stdout(io.StringIO()):
        fa[d] = FA.run(str(tmp / d), str(tmp / f'out{d}'), {'geo_area': str(AREA), 'loading': '0.2', 'image_format': 'png'})
side = {p.stem: json.loads(p.read_text()) for p in (tmp / 'outA').rglob('_plot_data/*activation*.json')}
b1n, b2n = (f'activation_{FILES[k][1][:-4]}' for k in ('b1', 'b2'))
check('a figure per file and one of both, stitched', sorted(side), sorted([b1n, b2n, 'activation_sequential']))


def axes_of(sc):
    return [(a.get('ylabel'), a.get('xlabel'), bool(a.get('is_twin'))) for a in sc['data']['axes']]


check('each: current density on the first axis, its voltage on the twin; time in minutes for 1.5 h, hours for 8 h',
      [axes_of(side[b1n]), axes_of(side[b2n])],
      [[('Current density (A/cm²)', 'Time (min)', False), ('Voltage (V)', None, True)],
       [('Current density (A/cm²)', 'Time (hr)', False), ('Voltage (V)', None, True)]])
jl, vl = (side[b2n]['data']['axes'][i]['lines'][0] for i in (0, 1))
check('... the two lines on one x, a point a minute: 480 in 8 h', (len(jl['x']), jl['x'] == vl['x']), (480, True))
g, jm, vm = minute_means(*LOGGED['b2'])
near('... the stored points the file\'s minute means (current density)', max(abs(a - b) for a, b in zip(jl['y'], jm)), 0, 1e-9)
near('... and voltage', max(abs(a - b) for a, b in zip(vl['y'], vm)), 0, 1e-9)
check('... a minute that straddles two holds stored as their mean (as Held at must allow for)',
      sum(1 for y in vl['y'] if 0.6 < y < 0.7) > 40, True)
for k, n in (('b1', b1n), ('b2', b2n)):
    vals = CP._parse_metrics_from_text(side[n]['data']['axes'][0]['texts'][0]['text'])
    jmax, vat, dur = known(k)
    near(f'{k}: its readout\'s j_max, the largest minute mean', CP._act_value(vals, 'j_max'), jmax, 6e-5)
    near(f'{k}: ... V @ j_max, that minute\'s voltage', CP._act_value(vals, 'V @ j_max'), vat, 6e-4)
    near(f'{k}: ... Duration, the minutes from its first to its last', CP._act_value(vals, 'Duration'), dur, 0.051)
check('Full Analysis writes no activation summary row (the index reads the readouts)',
      [r for r in fa['A']['summary'] if r.get('Analysis') == 'activation'], [])


# ── 3. Into the store ────────────────────────────────────────────────────────────────────────────────────────────
print('3. the store')


class Capture:
    """JSONBin, answering every call and keeping what was sent."""
    def __init__(self):
        self.calls = []

    def __call__(self, url, method='GET', body=None, extra_headers=None):
        self.calls.append((method, url, body))
        if method == 'POST':
            return {'metadata': {'id': f'BIN{len(self.calls)}'}}
        if method == 'GET':
            return {'record': {'schema': 2, 'runs': []}}
        return {'record': body}


os.environ.update(JSONBIN_API_KEY='k', JSONBIN_COLLECTION_ID='C', JSONBIN_INDEX_BIN_ID='I')
real_request = jsonbin._request


def push(out_dir, sample, script, summary):
    cap = jsonbin._request = Capture()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            jsonbin.push_job_metrics(job_id='j-' + sample, sample_name=sample, script=script, output_dir=out_dir,
                                     input_files=['in.csv'], script_short='FCAnalysis', summary=summary)
    finally:
        jsonbin._request = real_request
    detail = next(b for m, _, b in cap.calls if m == 'POST')
    entry = next(b for m, _, b in cap.calls if m == 'PUT' and isinstance(b, dict) and 'runs' in b)['runs'][0]
    return detail, entry


detA, entA = push(tmp / 'outA', '261216_Synth-A', 'Fuel Cell Full Analysis', fa['A']['summary'])
act = [d for d in entA['Data'] if d['Analysis'] == 'activation']
want = []
for k in ('b1', 'b2'):
    jmax, vat, dur = known(k)
    want.append((k, {'T_C': 80.0, 'RH_pct': 100.0, 'H2_slpm': 1.5, 'Air_slpm': 2.0},
                 {'j_max': round(jmax, 4), 'V @ j_max': round(vat, 3), 'Duration': round(dur, 1)}))
check('a unit per step, its conditions and its three values; none for the stitched figure',
      [(d['step'], d['Conditions'], d.get('key_values')) for d in act], want)
check('... the stitched figure kept in the record all the same, its values with it',
      sorted(detA['metrics']['activation']['activation_sequential']['values']) and 'activation_sequential' in
      REC.decode_sidecars(detA), True)
detB, entB = push(tmp / 'outB', '261216_Synth-B', 'Fuel Cell Full Analysis', fa['B']['summary'])
jmax, vat, dur = known('lone')
check('a lone file whose name has no step: its unit kept, with its values',
      [(d['step'], d.get('key_values')) for d in entB['Data'] if d['Analysis'] == 'activation'],
      [('', {'j_max': round(jmax, 4), 'V @ j_max': round(vat, 3), 'Duration': round(dur, 1)})])
seq = detA['metrics']['activation']['activation_sequential']
step_b1 = detA['metrics']['activation'][b1n]
lone = {'conditions': {}, 'values': {k: dict(v) for k, v in step_b1['values'].items()}}
lone['values']['j_max'] = {'value': 1.234, 'unit': 'A/cm²'}
check('_analysis_units: the stitched figure, by its name, promotes nothing and joins no file\'s unit',
      [(u['Analysis'], u['step'], sorted(u.get('key_values') or {})) for u in REC._analysis_units({
          'activation': {b1n: step_b1, 'activation_sequential': seq},
          'polcurve': {'pc_b4': {'conditions': {'step': 'b4'}, 'values': {'OCV': {'value': 0.95, 'unit': 'V'}}},
                       'pc_all': {'conditions': {}, 'values': {'OCV': {'value': 0.97, 'unit': 'V'}}}}})],
      [('activation', 'b1', ['Duration', 'V @ j_max', 'j_max']), ('polcurve', 'b4', ['OCV']), ('polcurve', '', ['OCV'])])
check('... named as stored, behind a job\'s prefix, too',
      [u['step'] for u in REC._analysis_units({'activation': {b1n: step_b1, '261216_Synth-A-FCAnalysis-activation_sequential': seq}})],
      ['b1'])
check('... a file with no step or conditions in its name, beside it and a step: its own unit, its own values',
      [(u['step'], (u.get('key_values') or {}).get('j_max')) for u in REC._analysis_units({'activation': {
          b1n: step_b1, 'activation_sequential': seq, 'activation_261216_Synth-A_BreakIn': lone}})],
      [('b1', step_b1['values']['j_max']['value']), ('', 1.234)])
check('... alone, the only one of its analysis, the same',
      [(u['step'], sorted(u.get('key_values') or {})) for u in REC._analysis_units({'activation': {'x': lone}})],
      [('', ['Duration', 'V @ j_max', 'j_max'])])
check('... a name that only begins as the stitched figure\'s is a file\'s',
      [(u['step'], bool(u.get('key_values'))) for u in REC._analysis_units({'activation': {
          b1n: step_b1, 'activation_sequential_rerun': lone}})],
      [('b1', True), ('', True)])
check('... nor one with conditions in its name (a file, not the stitched figure)',
      [(u['step'], bool(u.get('key_values'))) for u in REC._analysis_units({'activation': {
          b1n: step_b1, 'x': {'conditions': {'T_C': 80.0}, 'values': step_b1['values']}}})],
      [('b1', True), ('', True)])

# FC Durability: the break-ins under the BOL characterization.
FOUR = 'Time Stamp,Counter Electrode Voltage,Working Electrode Voltage,Current'
dur_in = tmp / 'dur'
for k, data in (('b1', hold_file(1.5, 0.60, 3, seed=11)), ('b2', cycling_file(4.0, seed=12))):
    write_fcts(dur_in / f'{k}_S_BreakIn_80.3Cell-100RH_1.5WH2-2.0WA.csv', *data)
for step in ('c10', 'c20'):
    with open(dur_in / f'{step}_S_OCV_95Cell-30RH_0.1WH2-0.2WA.csv', 'w') as fh:
        fh.write(FOUR + '\n')
        fh.writelines(f'{a:.6f},1e-05,0.900000,0\n' for a in np.arange(30, 7170 + 1e-9, 30.0))
with contextlib.redirect_stdout(io.StringIO()):
    fd = FD.run(str(dur_in), str(tmp / 'dur_out'), {'image_format': 'png', 'geo_area': AREA, 'loading': 0.2})
detD, entD = push(tmp / 'dur_out', '261216_Synth-D', 'FC Durability', fd['summary'])
check('FC Durability: each break-in a unit under BOL, with its three values; no stitched one',
      [(d['step'], sorted(d.get('key_values') or {})) for d in entD['Data'] if d['Analysis'] == 'activation'],
      [('bol-b1', ['Duration', 'V @ j_max', 'j_max']), ('bol-b2', ['Duration', 'V @ j_max', 'j_max'])])


# ── 4. The series ────────────────────────────────────────────────────────────────────────────────────────────────
print('4. the series')
STORE = {'BIN-A': detA, 'BIN-D': detD}
INDEX = {'schema': 2, 'runs': [dict(entA, bin_id='BIN-A'), dict(entD, bin_id='BIN-D')]}


def serve(url, method='GET', body=None, extra_headers=None):
    for bin_id, rec in STORE.items():
        if f'/{bin_id}/' in url or url.endswith(f'/{bin_id}'):
            return {'record': rec, 'metadata': {}}
    return {'record': INDEX, 'metadata': {}}


jsonbin._request = serve
viewstore.clear_cache()
try:
    ask = dict(analysis='activation', step='b2', plot_type='activation')
    whole = viewstore.plot_series('BIN-A', full=True, **ask)
    thin = viewstore.plot_series('BIN-A', **ask)
    j_w, v_w = (a['lines'][0] for a in whole['axes'])
    check('asked for whole, the 8 h cycling\'s figure comes as stored: 480 points a line, paired on one x',
          (whole['plot'], [a['is_twin'] for a in whole['axes']], len(j_w['x']), j_w['x'] == v_w['x'],
           'decimated' in j_w), (b2n, [False, True], 480, True, False))
    check('... otherwise thinned to bucket extremes, each line apart', (thin['axes'][0]['lines'][0].get('decimated'),
          len(thin['axes'][0]['lines'][0]['x']) <= 402), (True, True))
    check('... and in a batch, as the chart asks', len(viewstore.plot_series_batch([dict(ask, key='BIN-A', full=True)])
                                                      ['series'][0]['axes'][1]['lines'][0]['x']), 480)
    offs = [1.5, 0, 0.0, True, False, -0.25, float('nan'), float('inf'), '1.5', None]
    dashes = [1, 0, 3, True, False, -1, 1.0, float('nan'), '2', None]
    staged = viewstore.materialize_for_compare([{'key': 'BIN-A', 'plot': b2n, 'label': str(i), 'offset_h': o, 'dash': d}
                                                for i, (o, d) in enumerate(zip(offs, dashes))]
                                               + [{'key': 'BIN-A', 'plot': b1n}], tmp / 'staged')
    check('where a step starts: carried only as a number of hours at or over 0',
          [(s['label'], s.get('offset_h')) for s in staged],
          [('0', 1.5), ('1', 0.0), ('2', 0.0)] + [(str(i), None) for i in range(3, 10)] + [('', None)])
    check('its dash on the chart: carried only as a whole number at or over 0',
          [s.get('dash') for s in staged], [1, 0, 3] + [None] * 8)
    check('... staged with its plot type', {s['plot_type'] for s in staged}, {'activation'})
finally:
    jsonbin._request = real_request


# ── 5. Comparisons' Export ───────────────────────────────────────────────────────────────────────────────────────
print('5. the comparison export')
import matplotlib.figure as _mfig  # noqa: E402

DRAWN = []
_real_savefig = _mfig.Figure.savefig


def _keep(fig, *a, **k):
    """What a saved figure shows: its axes' labels and lines, its texts and legend."""
    DRAWN.append({'labels': [(ax.get_xlabel(), ax.get_ylabel()) for ax in fig.axes],
                  'lines': [[(ln.get_xdata()[0], ln.get_color(), (getattr(ln, '_unscaled_dash_pattern', (0, None))[1] or '-'),
                              len(ln.get_xdata())) for ln in ax.get_lines()] for ax in fig.axes],
                  'texts': [t.get_text() for t in fig.texts],
                  'legend': [t.get_text() for ax in fig.axes if ax.get_legend() for t in ax.get_legend().get_texts()]})
    return _real_savefig(fig, *a, **k)


b1_end = 89 / 60
EXP = {}


def export_checks(CP_):
    """Comparisons' Export of a sample's two break-ins joined, apart, and with a figure that has no current density."""
    log = io.StringIO()

    def export(sources, out):
        shutil.rmtree(out, ignore_errors=True)
        DRAWN.clear()
        _mfig.Figure.savefig = _keep
        try:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(io.StringIO()):
                CP_.run('', str(out), {'sources': json.dumps(sources), 'min_group': '1', 'image_format': 'png'})
        finally:
            _mfig.Figure.savefig = _real_savefig
        return [load_workbook(b) for b in sorted(out.rglob('*.xlsx'))], sorted(out.rglob('*.png'))

    src = {s['label']: s for s in staged}
    joined = [dict(src[''], label='Synth-A b1', offset_h=0.0, dash=0), dict(src['0'], label='Synth-A b2', offset_h=b1_end, dash=1)]
    books, pngs = export(joined, tmp / 'cmp_joined')
    check('Export: one figure, one workbook, named for the type', ([p.name for p in pngs], len(books)),
          (['activation.png'], 1))
    fig = DRAWN[0] if DRAWN else {'labels': [], 'lines': [], 'texts': [], 'legend': []}
    check('... two panels on one time axis: current density above, voltage below, from the first step\'s start',
          fig['labels'][:2], [('', 'Current density (A/cm²)'), ('Time from the first step’s start (h)', 'Cell voltage (V)')])
    check('... the subtitle', fig['texts'][-1:], ['1 sample · 2 curves · steps joined end to end · every point'])
    lines = fig['lines'][:2]
    check('... each curve in both panels, every point, b2 from where b1 ends; the sample\'s colour, the step\'s dash',
          [[(round(x0, 6), c, ls, n) for x0, c, ls, n in panel] for panel in lines],
          [[(0.0, 'C0', '-', 90), (round(b1_end, 6), 'C0', (6, 3), 480)]] * 2)
    jmax1, vat1, dur1 = known('b1')
    check('... each legend entry its values', fig['legend'],
          [f'Synth-A b1   j_max {round(jmax1, 4):.4f} A/cm² at {round(vat1, 3):.3f} V · Duration {round(dur1, 1):g} min',
           f'Synth-A b2   j_max {round(known('b2')[0], 4):.4f} A/cm² at 0.500 V · Duration 479 min'])
    wb = books[0] if books else None
    rows = [[c.value for c in r] for r in wb['Curves'].iter_rows()] if wb else []
    check('the workbook: Curves and Data', wb and wb.sheetnames, ['Curves', 'Data'])
    words = [[x for i, x in enumerate(r) if i not in (4, 5, 6, 7)] for r in rows]
    nums = [x for r in rows[1:] for i, x in enumerate(r) if i in (4, 5, 6, 7)]
    check('... a row per curve: its sample, step, conditions, stored time unit and points',
          words, [['Curve', 'Sample', 'Step', 'Conditions', 'Stored time unit', 'Points'],
                  ['Synth-A b1', '261216_Synth-A', 'b1', '80°C | 100% RH | H₂: 1.5 / Air: 2 slpm', 'min', 90],
                  ['Synth-A b2', '261216_Synth-A', 'b2', '80°C | 100% RH | H₂: 1.5 / Air: 2 slpm', 'hr', 480]]
          if wb else None)
    near('... its values as its readout gives them, and where it starts (b2 where b1 ends)', nums,
         [round(jmax1, 4), round(vat1, 3), round(dur1, 1), 0.0, round(known('b2')[0], 4), 0.5, 479.0, b1_end], 1e-12)
    d = wb['Data'] if wb else None
    col = lambda c, n: [d.cell(3 + i, c).value for i in range(n)] if d else []
    g1, jm1, vm1 = minute_means(*LOGGED['b1'])
    g2, jm2, vm2 = minute_means(*LOGGED['b2'])
    check('... Data: each curve\'s hours, current density and voltage, every point, b1\'s minutes as hours',
          d and [d.cell(1, 1).value, [d.cell(2, c).value for c in (1, 2, 3)], d.cell(1, 4).value, d.max_row],
          ['Synth-A b1', ['Time (h)', 'Current density (A/cm²)', 'Cell voltage (V)'], 'Synth-A b2', 482])
    near('... b1\'s hours', col(1, 90), list(g1 / 3600), 1e-9)
    near('... b2\'s, from where b1 ends', col(4, 480), list(g2 / 3600 + b1_end), 1e-9)
    near('... their current densities', col(2, 90) + col(5, 480), list(jm1) + list(jm2), 1e-12)
    near('... and voltages', col(3, 90) + col(6, 480), list(vm1) + list(vm2), 1e-12)

    apart = [dict(src[''], label='Synth-A b1'), dict(src['3'], label='Synth-A b2'),
             dict(src['3'], label='Synth-A b2 again', offset_h=True)]
    # The chart's dashes where it sends them (FC Durability's bol-b1, bol-b2: dotted, dash-dot), and its join where
    # every start is 0 (one step a sample); a run of the same name another colour.
    other = tmp / 'other_run'
    shutil.rmtree(other, ignore_errors=True)
    shutil.copytree(src['']['output_dir'], other)
    books, _ = export([dict(src[''], label='Synth-A b1', offset_h=0.0, dash=2),
                       dict(src['3'], label='Synth-A again b2 x', output_dir=str(other), dash=True),
                       dict(src['3'], label='Synth-A again b2', output_dir=str(other), offset_h=0.0, dash=3)], tmp / 'cmp_dash')
    fig = DRAWN[0] if DRAWN else {'labels': [], 'lines': [[]], 'texts': []}
    check('the chart\'s dash for each step; each run its colour, a sample stored twice too; a true no dash (its place)',
          [(c, ls) for _, c, ls, _ in fig['lines'][0]], [('C0', (2, 3)), ('C1', '-'), ('C1', (9, 3, 2, 3))])
    check('... joined where the chart said so, though every start is 0',
          (fig['labels'][1:2], fig['texts'][-1:]),
          ([('Time from the first step’s start (h)', 'Cell voltage (V)')],
           ['2 samples · 3 curves · steps joined end to end · every point']))
    check('... the dashes the chart\'s, in its order', [d if isinstance(d, str) else d[1] for d in CP_._ACT_DASHES],
          ['-', (6, 3), (2, 3), (9, 3, 2, 3), (1, 3), (12, 4), (4, 2, 1, 2)])
    books, _ = export(apart, tmp / 'cmp_apart')
    fig = DRAWN[0] if DRAWN else {'labels': [], 'lines': [], 'texts': []}
    check('apart: each from its file\'s start, the axis and subtitle saying so; a true or false is no start',
          (fig['labels'][1:2], fig['texts'][-1:], [round(p[0], 6) for p in (fig['lines'] or [[]])[0]],
           [r[7].value for r in books[0]['Curves'].iter_rows(min_row=2)] if books else None),
          ([('Time from the file’s start (h)', 'Cell voltage (V)')], ['1 sample · 3 curves · each from its file’s start · every point'],
           [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]))

    # A figure stored as activation that holds no current density: named, left out.
    odd = tmp / 'odd'
    shutil.rmtree(odd, ignore_errors=True)
    shutil.copytree(src['']['output_dir'], odd)
    sp = next(odd.rglob(f'{b1n}.json'))
    sc = json.loads(sp.read_text())
    sc['data']['axes'][0]['ylabel'] = 'Power density (W/cm²)'
    sp.write_text(json.dumps(sc))
    books, _ = export([dict(src[''], label='odd b1', output_dir=str(odd)), dict(src['0'], label='Synth-A b2')],
                      tmp / 'cmp_odd')
    check('a figure with no current density: left out, and the Curves sheet says so',
          books and [[c.value for c in r][:1] for r in books[0]['Curves'].iter_rows(min_row=2) if r[0].value],
          [['Synth-A b2'], ['Not drawn (no current density or time unit stored): odd b1']])
    log.seek(0)
    log.truncate()
    try:
        export([dict(src[''], label='odd b1', output_dir=str(odd))], tmp / 'cmp_none')
        got = 'compared'
    except RuntimeError as e:
        got = str(e).splitlines()[0]
    check('... none with one: not compared, its log saying why',
          (got, 'Generator failed: No activation figure here has a current density to draw.' in log.getvalue(),
           '✗ odd b1: no current density, or no time unit, in its stored figure' in log.getvalue()),
          ("No comparison outputs generated. Check that the selected plots' sidecars are valid.", True, True))
    EXP['done'] = True


export_checks(CP)
check('the hours a stored time unit is', [CP._act_hours_per(x) for x in ('Time (hr)', 'Time (min)', 'Time (s)', 'Time (h)',
                                                                       'Time', 'Time (days)', None)],
      [1.0, 1 / 60, 1 / 3600, 1.0, None, None, None])
check('a readout\'s number, its unit left off', [CP._act_value({'a': '479.0 min', 'b': '0.5000 A/cm²', 'c': '—'}, k)
                                                 for k in 'abcd'], [479.0, 0.5, None, None])


# ── 6. Mutants of the Export's figure ────────────────────────────────────────────────────────────────────────────
CP_MUTANTS = [
    ('minutes read as hours', "_ACT_HOURS = {'hr': 1.0, 'h': 1.0, 'min': 1 / 60, 's': 1 / 3600}",
     "_ACT_HOURS = {'hr': 1.0, 'h': 1.0, 'min': 1.0, 's': 1 / 3600}"),
    ('the voltage not read', "and str(a.get('ylabel') or '').lower().startswith('voltage')), None)", "and False), None)"),
    ('a step\'s start ignored in the figure', "            axj.plot([t + c['offset'] for t in c['t']], c['j'],",
     "            axj.plot(c['t'], c['j'],"),
    ('a step\'s start ignored in the workbook', "                wd.cell(row=3 + i, column=col, value=t + c['offset'])",
     "                wd.cell(row=3 + i, column=col, value=t)"),
    ('a true taken for an hour', "given = isinstance(off, (int, float)) and not isinstance(off, bool) and math.isfinite(off) and off >= 0",
     "given = isinstance(off, (int, float)) and math.isfinite(off) and off >= 0"),
    ('no values in the legend', "        return c['label'] + ('   ' + ' · '.join(bits) if bits else '')", "        return c['label']"),
    ('the axis says unjoined when joined at 0', "    joined = any(c['joined'] for c in curves)", "    joined = any(c['offset'] > 0 for c in curves)"),
    ('the axis says joined when apart', "    joined = any(c['joined'] for c in curves)", "    joined = True"),
    ('a figure left out unsaid', "        if skipped:\n            ws.cell(row=len(curves) + 3,", "        if False:\n            ws.cell(row=len(curves) + 3,"),
    ('dash by place, not the chart\'s', "        at = d if isinstance(d, int) and not isinstance(d, bool) and d >= 0 else places.get(c['run'], 0)",
     "        at = places.get(c['run'], 0)"),
    ('a true taken for a dash', "        at = d if isinstance(d, int) and not isinstance(d, bool) and d >= 0 else places.get(c['run'], 0)",
     "        at = d if isinstance(d, int) and d >= 0 else places.get(c['run'], 0)"),
    ('colour by sample name, not run', "                           run=it.get('run') or sample, dash_at=it.get('dash'),",
     "                           run=sample, dash_at=it.get('dash'),"),
    ('colour by curve, not run', "        c['colour'] = f'C{samples.index(c[\"run\"]) % 10}'", "        c['colour'] = f'C{curves.index(c) % 10}'"),
    ('the chart\'s last dash missing', ", (0, (12, 4)), (0, (4, 2, 1, 2))]", ", (0, (12, 4))]"),
    ('no run passed to the figure', "            'run': src.get('output_dir', ''),\n", ''),
    ('no dash passed to the figure', "            'dash': src.get('dash'),\n", ''),
    ('the current density from any axis', "    main = next((a for a in axes if not a.get('is_twin')\n                 and str(a.get('ylabel') or '').lower().startswith('current density')), None)",
     "    main = next((a for a in axes if not a.get('is_twin')), None)"),
    ('the start column left blank', "_act_value(c['values'], 'Duration'), c['offset'], c['unit'], len(c['t'])], 1):",
     "_act_value(c['values'], 'Duration'), None, c['unit'], len(c['t'])], 1):"),
    ('not every point', "            for i, (t, j) in enumerate(zip(c['t'], c['j'])):", "            for i, (t, j) in enumerate(zip(c['t'][::2], c['j'][::2])):"),
    ('activation compared by the generic overlay', "    'activation': _compare_activation,\n", ''),
]


def cp_mutants():
    global _quiet, _hit
    src = Path(CP.__file__).read_text()
    for label, a, b in CP_MUTANTS:
        if src.count(a) != 1:
            check(f'export mutant anchor found once: {label}', src.count(a), 1)
            continue
        mod = types.ModuleType('scripts.compare_polcurves_mutant')
        mod.__file__ = CP.__file__
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(src.replace(a, b), CP.__file__, 'exec'), mod.__dict__)
        _quiet, _hit = True, False
        EXP.clear()
        try:
            export_checks(mod)
        except Exception:                                     # noqa: BLE001
            _hit = True
        _quiet = False
        check(f'export mutant caught: {label}', _hit or not EXP, True)


print('6. mutants')
cp_mutants()

shutil.rmtree(tmp, ignore_errors=True)
print(f'\n{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
