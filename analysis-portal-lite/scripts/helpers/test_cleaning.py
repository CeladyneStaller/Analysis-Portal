"""Electrode cleaning (scripts/electrode_cleaning_analysis.py, reworked December 9, 2026), and where its values go:
Full Analysis, the store, FC Durability.

Checked on invented H2/N2 cleaning CVs with known answers (the repository is public; no lab data). Each cycle k of
an invented file has a hydrogen-adsorption (H_UPD) charge Q(k), the same on both sweeps and inside 0.08-0.40 V, a
double-layer current C_dl(k)·ν, a steady H2-crossover current and Pt-oxide features above 0.55 V; Q rises and C_dl
falls towards final values, as an electrode cleans.
  1. The analysis: cycles and the part-sweeps left out, the measured scan rate, the final charges and double-layer
     currents against the true ones, convergence by the rule applied to the true values, the roughness factor and
     ECSA, the notes; each case the attached script got wrong.
  2. The readouts, as the store reads values off them.
  3. The figures: their plot data, which the store keeps for the diagnostics figure, holds no NaN and few points.
  4. The workbook, and the summary rows.
  5. Full Analysis: the Pt loading, its summary rows, its Cleaning Summary sheet.
  6. Into the store: the index's values, why a blank Cycles to converge is blank, the all-cycles figure left out.
  7. FC Durability: each cleaning filed under its characterization, its roughness factor on the ECSA plot.
  8. Comparisons' Export: a workbook of cleanings, a durability ECSA comparison without the cleaning's line; then
     breaks of the comparison script that these checks must catch.
  9. Mutants of the analysis, each caught by section 1's checks.

Run on its own:  PYTHONPATH=. python scripts/helpers/test_cleaning.py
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


def close(name, got, want, rel):
    """got within a fraction `rel` of want."""
    if isinstance(got, (int, float)) and want and abs(got / want - 1) <= rel:
        _pass()
    else:
        _fail(f'  FAIL {name}: got {got!r}, want {want!r} within {rel:.2%}')


def strict_json(path):
    """A JSON file as a strict reader takes it: no NaN or Infinity."""
    def bad(c):
        raise ValueError(f'{c} in {Path(path).name}')
    return json.loads(Path(path).read_text(), parse_constant=bad)


with contextlib.redirect_stdout(io.StringIO()):
    import scripts.electrode_cleaning_analysis as EC
    import scripts.fuelcell_analysis as FA
    import scripts.fc_durability_analysis as FD
    from scripts.helpers import record as REC
    from scripts.helpers import registry as REG
    from scripts.helpers import jsonbin

warnings.filterwarnings('ignore', message='Title is more than 31 characters')
tmp = Path(tempfile.mkdtemp(prefix='clean_'))
AREA = 5.0


# ── Invented cleaning CVs ────────────────────────────────────────────────────────────────────────────────────────
def _bump(V, centre, sigma, lo=0.08, hi=0.40):
    """A Gaussian kept to [lo, hi], of unit area over V there."""
    grid = np.linspace(lo, hi, 20001)
    area = np.trapezoid(np.exp(-0.5 * ((grid - centre) / sigma) ** 2), grid)
    return np.where((V >= lo) & (V <= hi), np.exp(-0.5 * ((V - centre) / sigma) ** 2) / area, 0.0)


def _shape(V):
    return 0.45 * _bump(V, 0.15, 0.03) + 0.55 * _bump(V, 0.27, 0.035)


def cycle_values(k, q_final=25.2, q0_frac=0.6, tau_q=3.0, cdl_final=0.020, cdl0_mult=1.6, tau_dl=4.0):
    """Cycle k's H_UPD charge (mC/cm²) and double-layer capacitance (F/cm²)."""
    return (q_final * (1 - (1 - q0_frac) * np.exp(-k / tau_q)),
            cdl_final * (1 + (cdl0_mult - 1) * np.exp(-k / tau_dl)))


_SHAPE_KEYS = ('q_final', 'q0_frac', 'tau_q', 'cdl_final', 'cdl0_mult', 'tau_dl')


def trace(n_cycles, nu=0.5, dv=0.005, v_lo=0.05, v_hi=1.2, start_v=None, start_dir=+1, tail=None,
          noise_v=0.0, noise_j=0.0, seed=0, xover=0.002, stop_down=None, short_top=None, **kw):
    """t (s), V (V), j (A/cm²) and each full cycle's true Q (mC/cm²) and double-layer current (mA/cm²). `start_v`:
    a part-sweep from there in `start_dir` before the first full cycle; `tail`: an up-sweep from v_lo to `tail` V
    after the last; `stop_down`: after the last full cycle, another up-sweep, then a down-sweep that stops there;
    `short_top`: after the last full cycle, a cycle that turns there, short of v_hi."""
    rng = np.random.default_rng(seed)
    segs = []

    def sweep(a, b, k):
        segs.append((np.linspace(a, b, max(2, int(round(abs(b - a) / dv)) + 1)), 1 if b > a else -1, k))

    if start_v is not None:
        if start_dir > 0:
            sweep(start_v, v_hi, 0)
            sweep(v_hi, v_lo, 0)
        else:
            sweep(start_v, v_lo, 0)
    for k in range(n_cycles):
        sweep(v_lo, v_hi, k)
        sweep(v_hi, v_lo, k)
    if stop_down is not None:
        sweep(v_lo, v_hi, n_cycles - 1)
        sweep(v_hi, stop_down, n_cycles - 1)
    if short_top is not None:
        sweep(v_lo, short_top, n_cycles - 1)
        sweep(short_top, v_lo, n_cycles - 1)
    if tail is not None:
        sweep(v_lo, tail, n_cycles - 1)
    shape = {x: kw[x] for x in kw if x in _SHAPE_KEYS}
    Vs, js = [], []
    for i, (V, d, k) in enumerate(segs):
        V = V[1:] if i else V
        q, cdl = cycle_values(k, **shape)
        j = d * cdl * nu + d * q * 1e-3 * nu * _shape(V) + xover
        j = j + (0.006 / (1 + np.exp(-(V - 0.85) / 0.04)) if d > 0
                 else -0.020 * np.exp(-0.5 * ((V - 0.75) / 0.05) ** 2))
        Vs.append(V)
        js.append(j)
    V, j = np.concatenate(Vs), np.concatenate(js)
    t = np.arange(len(V)) * (dv / nu)
    if noise_v:
        V = V + rng.normal(0, noise_v, len(V))
    if noise_j:
        j = j + rng.normal(0, noise_j, len(j))
    truth = []
    for k in range(n_cycles):
        q, cdl = cycle_values(k, **shape)
        truth.append({'Q': q, 'DL': cdl * nu * 1000.0})
    return t, V, j, truth


def sampled(n_cycles, dt=0.0103, nu=0.5, v_lo=0.05, v_hi=1.0, phase=0.0, noise_v=0.0, seed=0, xover=0.002):
    """A continuous scan read every `dt` s, as a potentiostat logs one: its vertices fall between points, so each
    sweep's sampled vertex is off the scan's by up to a point's step. The same model as trace's; its truth too."""
    rng = np.random.default_rng(seed)
    T = 2 * (v_hi - v_lo) / nu
    t = np.arange(0.0, n_cycles * T - 1e-9, dt)
    tau = (t + phase) % T
    up = tau < T / 2
    V = np.where(up, v_lo + nu * tau, v_hi - nu * (tau - T / 2))
    q, cdl = cycle_values(np.floor((t + phase) / T))
    d = np.where(up, 1, -1)
    j = d * cdl * nu + d * q * 1e-3 * nu * _shape(V) + xover
    j = j + np.where(up, 0.006 / (1 + np.exp(-(V - 0.85) / 0.04)), -0.020 * np.exp(-0.5 * ((V - 0.75) / 0.05) ** 2))
    if noise_v:
        V = V + rng.normal(0, noise_v, len(V))
    truth = [{'Q': cycle_values(k)[0], 'DL': cycle_values(k)[1] * nu * 1000.0} for k in range(n_cycles)]
    return t, V, j, truth


def write_fcd(path, t, V, j):
    """A Scribner .fcd: header lines, the column line, End Comments, tab-separated CRLF rows."""
    cols = ['Time (Sec)', 'I (A)', 'I (mA/cm2)', 'Power (Watts)', 'Power (mW/cm2)', 'E_Stack (V)', 'Cell (C)',
            'Ctrl_Mode']
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', newline='') as f:
        f.write('Format: FuelCell5\r\nDescription: CV 500 mV/s\r\nSurfaceArea: 5\r\n')
        f.write('\t'.join(cols) + '\r\nEnd Comments\r\n')
        f.writelines(f'{a:.4f}\t{c * AREA:.8f}\t{c * 1000:.5f}\t0\t0\t{v:.6f}\t80.0\t2\r\n' for a, v, c in zip(t, V, j))


def write_fcts(path, t, V, j):
    """An FCTS station CSV: the current in amperes, as the station logs it."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', newline='') as f:
        f.write('Time Stamp,Counter Electrode Voltage,Working Electrode Voltage,Current\n')
        f.writelines(f'{a:.3f},0.0,{v:.6f},{c * AREA:.8f}\n' for a, v, c in zip(t, V, j))


def true_convergence(truth, q_tol=0.01, dl_tol=0.05, window=3):
    """The rule, applied to the true values: the first cycle (1-based) from which Q and the double-layer current
    both stay within tolerance of that cycle's for `window` cycles."""
    for i in range(len(truth) - window + 1):
        q0, d0 = truth[i]['Q'], truth[i]['DL']
        if all(abs(x['Q'] / q0 - 1) < q_tol and abs(x['DL'] / d0 - 1) < dl_tol for x in truth[i:i + window]):
            return i + 1
    return None


def final(truth, key, n=5):
    return float(np.mean([x[key] for x in truth[-n:]]))


# name, writer, trace arguments, what the attached script got wrong (or what the case is for)
CASES = [
    ('scribner', write_fcd, dict(n_cycles=10), 'the plain case'),
    ('station', write_fcts, dict(n_cycles=10), 'read the station current as mA: 1000x low'),
    ('ends-partway', write_fcd, dict(n_cycles=10, tail=0.6), 'a part-cycle of zeros in the final mean'),
    ('starts-up', write_fcd, dict(n_cycles=10, start_v=0.40, start_dir=+1), 'part-sweeps first'),
    ('starts-down', write_fcd, dict(n_cycles=10, start_v=0.90, start_dir=-1), 'a DL reduction of 0'),
    ('fine-noisy', write_fcd, dict(n_cycles=10, dv=0.001, noise_v=0.0006, seed=3), 'hundreds of false cycles'),
    ('slow', write_fcd, dict(n_cycles=10, nu=0.1, dv=0.001), 'assumed 500 mV/s: Q 80% low'),
    ('crossover', write_fcd, dict(n_cycles=10, xover=0.012, cdl_final=0.010), 'the crossover as the DL current'),
    ('fifty', write_fcts, dict(n_cycles=50, start_v=0.40, start_dir=+1, tail=0.7),
     'a long cleaning that converges, part-sweeps at both ends'),
    ('clean-at-once', write_fcd, dict(n_cycles=10, q0_frac=1.0, cdl0_mult=1.0), 'convergence never before cycle 4'),
    # Found in review (December 9): the voltage moving back by less than the reversal threshold at the end of a file,
    # and part-sweeps within the vertex tolerance that miss part of the H_UPD window.
    ('ends-rising', write_fcd, dict(n_cycles=12, tail=0.10), 'a last 50 mV rise read as part of the sweep before'),
    ('stops-down', write_fcd, dict(n_cycles=10, stop_down=0.10), 'a last down-sweep stopped at 0.10 V read as full'),
    ('starts-0.10', write_fcd, dict(n_cycles=10, start_v=0.10, start_dir=+1), 'a first sweep from 0.10 V read as full'),
    ('coarse', write_fcd, dict(n_cycles=10, dv=0.05), 'integrated 8 points without a word'),
]


def analyse(EC_, name, writer, kw, loading=0.2):
    """`stamp` (s): the log's time stamps rounded to it; `tscale`: its times multiplied by it."""
    kw = dict(kw)
    stamp, tscale = kw.pop('stamp', None), kw.pop('tscale', 1.0)
    t, V, j, truth = trace(**kw)
    if stamp:
        t = np.round(t / stamp) * stamp
    t = t * tscale
    path = tmp / 'cases' / f"x{name}.{'fcd' if writer is write_fcd else 'csv'}"
    if not path.exists():
        writer(path, t, V, j)
    with contextlib.redirect_stdout(io.StringIO()):
        tt, VV, jj, _ = EC_.load_cleaning_data(str(path), AREA)
        r = EC_.analyze_cleaning(tt, VV, jj, label=name, scan_rate=0.5, geo_area=AREA, loading=loading)
    return r, truth


def section_1(EC_):
    """The analysis against the true values: every case, and what the attached script got wrong in each."""
    res = {}
    for name, writer, kw, _ in CASES:
        r, truth = analyse(EC_, name, writer, kw)
        res[name] = (r, truth)
        n = kw['n_cycles']
        left = (1 if kw.get('tail') is not None else 0) + (2 if kw.get('stop_down') is not None else 0) + (
            (2 if kw.get('start_dir', 1) > 0 else 1) if kw.get('start_v') is not None else 0)
        check(f'{name}: complete cycles and part-sweeps left out', (r['n_cycles'], r['half_sweeps_left_out']),
              (n, left))
        close(f'{name}: the scan rate, measured', r['scan_rate_mV_s'], kw.get('nu', 0.5) * 1000, 0.002)
        if name == 'coarse':
            continue
        for key, want in (('Q_cathodic_final_mC_cm2', final(truth, 'Q')), ('Q_anodic_final_mC_cm2', final(truth, 'Q')),
                          ('DL_final_mA_cm2', final(truth, 'DL')), ('DL_initial_mA_cm2', truth[0]['DL'])):
            close(f'{name}: {key}', r[key], want, 0.005)
        want = (1 - final(truth, 'DL') / truth[0]['DL']) * 100
        check(f'{name}: DL reduction, within 0.3 points of {want:.2f} %',
              abs(r['DL_reduction_pct'] - want) <= 0.3, True)
        check(f'{name}: convergence, by the rule on the true values', r['convergence_cycle'], true_convergence(truth))
        check(f'{name}: converged, judged', (r['converged'], r['convergence_judged']),
              (true_convergence(truth) is not None, True))
        check(f'{name}: the cycles it ran unconverged', r['cycles_unconverged'],
              None if true_convergence(truth) else n)
    # A log that stamps time to the whole second: the rate, fitted as time against voltage, is not read low.
    r, truth = analyse(EC_, 'stamps-1s', write_fcd, dict(n_cycles=20, stamp=1.0))
    close('1 s time stamps: the scan rate', r['scan_rate_mV_s'], 500.0, 0.02)
    close('…and the charge', r['Q_cathodic_final_mC_cm2'], final(truth, 'Q'), 0.02)
    # Times in ms read as seconds: an implausible rate, so the nominal one stands, and says so.
    r, truth = analyse(EC_, 'ms-as-s', write_fcd, dict(n_cycles=10, tscale=1000.0))
    check('a misread time column: the nominal rate, said', (r['scan_rate_mV_s'], r['scan_rate_measured'],
          [n.split(':')[0] for n in r['notes']]), (500.0, False, ['scan rate from the log (0.5 mV/s) is implausible']))
    close('…and the charge right', r['Q_cathodic_final_mC_cm2'], final(truth, 'Q'), 0.005)
    # One cycle: no reduction from cycle 1 to itself, and a note.
    r, _ = analyse(EC_, 'one-cycle', write_fcd, dict(n_cycles=1))
    check('one cycle: no DL reduction, no convergence judged, a note', (r['n_cycles'], r['DL_reduction_pct'],
          r['convergence_judged'], r['notes']), (1, None, False, ['only 1 complete cycle: the final values include cycle 1']))
    # A scan that turns above the H_UPD window's start: analysed, and it says what is missed.
    r, _ = analyse(EC_, 'from-0.10', write_fcd, dict(n_cycles=10, v_lo=0.10))
    check('a scan from 0.10 V: its cycles, and a note', (r['n_cycles'], r['notes']),
          (10, ['the scan turns at 0.10 V, above the H_UPD window\'s 0.08 V: the charge misses what lies below']))
    # Found in the second review (December 9). Sampled vertices: a potentiostat's points miss the scan's vertices by
    # up to a point's step, so no cycle may be lost for its vertex falling a few mV short of the median one.
    got = []
    for v_lo, noise, hupd in ((0.05, 0.0, None), (0.08, 0.0, None), (0.10, 0.0, None), (0.10, 0.001, None),
                              (0.05, 0.0, (0.05, 0.40))):
        t, V, j, truth = sampled(20, v_lo=v_lo, noise_v=noise, seed=4)
        with contextlib.redirect_stdout(io.StringIO()):
            r = EC_.analyze_cleaning(t, V, j, label='sampled', geo_area=AREA, loading=0.2,
                                     **({'v_hupd': hupd} if hupd else {}))
        got.append((r['n_cycles'], r['half_sweeps_left_out'],
                    abs(r['convergence_cycle'] - true_convergence(truth)) <= 1))
    check('points every 10.3 ms, the vertices between them: every cycle, at 0.05, 0.08 and 0.10 V, with 1 mV of noise, '
          'and with the H_UPD window from the scan\'s own vertex', got, [(20, 0, True)] * 5)
    # 1 s time stamps on a sweep of a whole number of stamps (0.05-1.05 V at 500 mV/s: 2 s), every sweep at the same
    # phase against them: the rate is read off the whole run, at every phase.
    rates = []
    for ph in (0.0, 0.25, 0.5, 0.75):
        t, V, j, truth = trace(n_cycles=20, v_hi=1.05)
        with contextlib.redirect_stdout(io.StringIO()):
            r = EC_.analyze_cleaning(np.floor(t + ph), V, j, label='locked', geo_area=AREA, loading=0.2)
        rates.append(abs(r['scan_rate_mV_s'] / 500.0 - 1) <= 0.01
                     and abs(r['Q_cathodic_final_mC_cm2'] / final(truth, 'Q') - 1) <= 0.01)
    check('1 s stamps, sweeps a whole number of stamps long: the rate and the charge within 1 % at every phase',
          rates, [True] * 4)
    # A log that paused for an hour partway through a sweep, and one whose clock went back: that cycle is left out of
    # the rate.
    t, V, j, truth = trace(n_cycles=10)
    i = len(t) // 2 + 37
    paused, reset = t.copy(), t.copy()
    paused[i:] += 3600.0
    reset[i:] -= reset[i]
    got = []
    for tt in (paused, reset):
        with contextlib.redirect_stdout(io.StringIO()):
            r = EC_.analyze_cleaning(tt, V, j, label='gap', geo_area=AREA, loading=0.2)
        got.append(abs(r['scan_rate_mV_s'] / 500.0 - 1) <= 0.01)
    check('a log paused for an hour mid-sweep, or its clock reset: the rate all the same', got, [True, True])
    # A rest at a vertex (the voltage held, wandering by 0.3 mV) is no sweep: nothing left out, the vertices its own.
    rng = np.random.default_rng(5)
    got = []
    for n in (1, 10):
        t, V, j, _ = trace(n_cycles=n, v_hi=1.0)
        rest = 0.05 + rng.normal(0, 0.0003, 30)
        V2 = np.concatenate([rest, V, 0.05 + rng.normal(0, 0.0003, 30)])
        j2 = np.concatenate([np.full(30, 0.002), j, np.full(30, 0.002)])
        t2 = np.arange(len(V2)) * 0.01
        with contextlib.redirect_stdout(io.StringIO()):
            r = EC_.analyze_cleaning(t2, V2, j2, label='rests', scan_rate=0.5, geo_area=AREA, loading=0.2)
        got.append(None if r is None else (r['n_cycles'], r['half_sweeps_left_out'], round(r['v_high_V'], 3)))
    check('a rest at each end (1 and 10 cycles): no part-sweep, the upper vertex the scan\'s', got,
          [(1, 0, 1.0), (10, 0, 1.0)])
    # The vertices are the sweeps' across the range: one cycle between two part-sweeps that reach 0.60 V.
    r, _ = analyse(EC_, 'between-parts', write_fcd, dict(n_cycles=1, start_v=0.60, start_dir=-1, tail=0.60))
    check('one cycle between two part-sweeps to 0.60 V: found, both left out', (r['n_cycles'], r['half_sweeps_left_out'],
          round(r['v_high_V'], 3)), (1, 2, 1.2))
    # A last cycle that turns at 0.495 V when the scan turns at 0.51 V misses part of the double-layer window.
    r, _ = analyse(EC_, 'short-top', write_fcd, dict(n_cycles=10, v_hi=0.51, short_top=0.495))
    check('a cycle that turns short of the double-layer window\'s top: left out', (r['n_cycles'], r['half_sweeps_left_out']),
          (10, 2))
    # A scan that turns below the double-layer window's top says so.
    r, _ = analyse(EC_, 'top-0.45', write_fcd, dict(n_cycles=10, v_hi=0.45))
    check('a scan that turns at 0.45 V: its cycles, and a note',
          (r['n_cycles'], [n for n in r['notes'] if 'double-layer window' in n]),
          (10, ["the scan turns at 0.45 V, below the double-layer window's 0.50 V"]))
    # The windows are the ones asked for: from 0.15 V, a first sweep from 0.10 V covers the H_UPD window.
    t, V, j, _ = trace(n_cycles=10, start_v=0.10, start_dir=+1)
    with contextlib.redirect_stdout(io.StringIO()):
        r = EC_.analyze_cleaning(t, V, j, label='window', geo_area=AREA, loading=0.2, v_hupd=(0.15, 0.40))
    check('an H_UPD window from 0.15 V: a first sweep from 0.10 V is a full one', (r['n_cycles'], r['half_sweeps_left_out']),
          (11, 0))
    # A double-layer value in cycle 1 alone: no reduction from it to itself.
    real, calls = EC_.compute_cycle_metrics, []

    def first_dl_only(*a, **k):
        m = real(*a, **k)
        calls.append(1)
        return m if len(calls) == 1 else dict(m, DL_mean_mA_cm2=None)
    EC_.compute_cycle_metrics = first_dl_only
    try:
        t, V, j, _ = trace(n_cycles=10)
        with contextlib.redirect_stdout(io.StringIO()):
            r = EC_.analyze_cleaning(t, V, j, label='dl1', geo_area=AREA, loading=0.2)
    finally:
        EC_.compute_cycle_metrics = real
    check('a double-layer value in cycle 1 alone: no DL reduction', (r['n_cycles'], r['DL_reduction_pct']), (10, None))
    # Generic CSVs: columns by name and unit; rows that don't read are left out.
    t, V, j, _ = trace(n_cycles=3)
    gen = tmp / 'cases' / 'generic'
    gen.mkdir(exist_ok=True)
    with open(gen / 'mv_ma.csv', 'w') as fh:
        fh.write('Time (s),Voltage (mV),Current (mA)\n')
        fh.writelines(f'{a:.4f},{v * 1000:.4f},{c * AREA * 1000:.8f}\n' for a, v, c in zip(t, V, j))
    with open(gen / 'macm2.csv', 'w') as fh:
        fh.write('time,E (V),j (mA/cm2)\n')
        for i, (a, v, c) in enumerate(zip(t, V, j)):
            fh.write(f'{a:.4f},{v:.6f},{c * 1000:.8f}\n')
            if i == 100:
                fh.write(f'{a:.4f},nan,{c * 1000:.8f}\n,,\n')
    got = []
    for name in ('mv_ma.csv', 'macm2.csv'):
        with contextlib.redirect_stdout(io.StringIO()):
            tt, VV, jj, _ = EC_.load_cleaning_data(str(gen / name), AREA)
        got.append((tt is not None and len(tt) == len(t) and bool(np.allclose(tt, t, atol=1e-3)),
                    VV is not None and len(VV) == len(V) and bool(np.allclose(VV, V, atol=1e-6)),
                    jj is not None and len(jj) == len(j) and bool(np.allclose(jj, j, rtol=1e-5, atol=1e-9))))
    check('generic CSVs: time (s), voltage in mV, current in mA or mA/cm², a row that doesn\'t read left out',
          got, [(True, True, True), (True, True, True)])
    # A current 1000x too small: the double layer reads implausibly low, and says to check the unit.
    t, V, j, _ = trace(n_cycles=10)
    write_fcd(gen / 'small.fcd', t, V, j / 1000)
    with contextlib.redirect_stdout(io.StringIO()):
        tt, VV, jj, _ = EC_.load_cleaning_data(str(gen / 'small.fcd'), AREA)
        r = EC_.analyze_cleaning(tt, VV, jj, label='small', geo_area=AREA, loading=0.2)
    check('a current 1000x too small: a note on its unit', [n.split(':')[0] for n in r['notes']],
          ['double-layer current 0.0111 mA/cm²'])
    # A sweep's points start after its starting vertex, logged with the sweep before's current.
    Vv, jv = np.array([0.5, 0.3, 0.1, 0.2, 0.4]), np.array([-1.0, -1.0, -1.0, 2.0, 2.0])
    check('a sweep starts after its vertex', [list(x) for x in EC_._sweep_xy(Vv, jv, {'start': 2, 'end': 4})],
          [[0.2, 0.4], [2.0, 2.0]])
    r, truth = res['slow']
    check('slow: says it read the measured rate', r['notes'],
          ['measured scan rate 100 mV/s, not 500: read at the measured rate'])
    r, _ = res['coarse']
    check('coarse: no charge, roughness factor or ECSA from 8 points',
          (r['Q_cathodic_final_mC_cm2'], r['Q_anodic_final_mC_cm2'], r['roughness_factor'], r['ECSA_m2_per_g']),
          (None, None, None, None))
    check('coarse: and says why', [n for n in r['notes'] if n.startswith('too few points')],
          ['too few points to integrate: 7 a sweep in the H_UPD window, 20 needed'])
    check('coarse: convergence not determined, so no unconverged count',
          (r['converged'], r['convergence_judged'], r['cycles_unconverged']), (False, False, None))
    # The roughness factor and ECSA from the final charge: 210 µC/cm² of Pt, the Pt loading.
    r, _ = res['scribner']
    q = (r['Q_anodic_final_mC_cm2'] + r['Q_cathodic_final_mC_cm2']) / 2
    check('roughness factor = final Q / 0.210 mC/cm², ECSA = RF × area, m²/g = RF / loading × 0.1',
          [round(r['Q_HUPD_final_mC_cm2'], 9), round(r['roughness_factor'], 9), round(r['ECSA_cm2'], 9),
           round(r['ECSA_m2_per_g'], 9), r['loading_mg_cm2']],
          [round(q, 9), round(q / 0.210, 9), round(q / 0.210 * AREA, 9), round(q / 0.210 / 0.2 * 0.1, 9), 0.2])
    return res


res = section_1(EC)
r0, _ = analyse(EC, 'scribner', write_fcd, CASES[0][2], loading=None)
check('no Pt loading: no ECSA in m²/g, the rest as before',
      (r0['ECSA_m2_per_g'], r0['loading_mg_cm2'], round(r0['roughness_factor'], 6)),
      (None, None, round(res['scribner'][0]['roughness_factor'], 6)))
# The default H_UPD window is the ECSA analysis's, 0.08-0.40 V (decision C-1).
check('windows: H_UPD 0.08-0.40 V, double layer 0.40-0.50 V', (EC.V_HUPD, EC.V_DL), ((0.08, 0.40), (0.40, 0.50)))

# ── 2. Readouts ──────────────────────────────────────────────────────────────────────────────────────────────────
print('2. readouts')
r50 = res['fifty'][0]
kv = REC.parse_metric_kv('\n'.join(EC.readout_lines(r50)))
check('the readout, as the store reads it: names', sorted(kv),
      sorted(['Cycles', 'Half-sweeps left out', 'Scan rate', 'Convergence cycle', 'Q_anodic_final',
              'Q_cathodic_final', 'RF', 'ECSA', 'DL_initial', 'DL_final', 'DL_reduction']))
check('... and values', [kv['Cycles'], kv['Half-sweeps left out'], kv['Convergence cycle'],
                         kv['RF']['value'], kv['RF']['unit'], kv['ECSA']['unit'], kv['Scan rate']['unit']],
      [50.0, 3.0, float(r50['convergence_cycle']), round(r50['roughness_factor'], 1), 'cm²_Pt/cm²', 'm²/g', 'mV/s'])
check('the diagnostics readout leaves out the currents it plots',
      sorted(REC.parse_metric_kv('\n'.join(EC.readout_lines(r50, short=True)))),
      sorted(set(kv) - {'DL_initial', 'DL_final'}))
check('not converged: says in how many cycles',
      REC.parse_metric_kv('\n'.join(EC.readout_lines(res['scribner'][0]))).get('Convergence'),
      'not reached in 10 cycles')
coarse_kv = REC.parse_metric_kv('\n'.join(EC.readout_lines(res['coarse'][0])))
check('no charge: convergence not determined, no RF or ECSA, the charges a dash',
      (coarse_kv.get('Convergence'), 'RF' in coarse_kv, 'ECSA' in coarse_kv, coarse_kv.get('Q_anodic_final')),
      ('not determined', False, False, '— mC/cm²'))

# ── 3. Figures ───────────────────────────────────────────────────────────────────────────────────────────────────
print('3. figures')
LONG = 'a2_' + 'Synth-A-' * 9 + 'EClean50x_80Cell-100RH_0.4WH2-0.4WN2'      # past the attached script's 60
fig_dir = tmp / 'figs'
paths = {name: str(tmp / 'cases' / f"x{name}.{'fcd' if w is write_fcd else 'csv'}") for name, w, _, _ in CASES}
with contextlib.redirect_stdout(io.StringIO()):
    figs = EC.run_batch([paths['fifty'], paths['coarse'], paths['fine-noisy']], [LONG, 'coarse', 'fine'],
                        save_dir=str(fig_dir), loading=0.2, image_ext='png')
check('three files, three results', len(figs), 3)
check('each file\'s two figures and their plot data, named by the whole label',
      sorted(p.name for p in fig_dir.rglob('*') if p.is_file() and p.suffix in ('.png', '.json')),
      sorted([f'cleaning_{k}_{n}.{x}' for k in ('cycles', 'diagnostics') for n in (LONG, 'coarse', 'fine')
              for x in ('png', 'json')]))
side = {p.stem: strict_json(p) for p in (fig_dir / '_plot_data').glob('*.json')}
check('... every one strict JSON: no NaN where the coarse file has no charge', len(side), 6)
check('... plot types', sorted({s['plot_type'] for s in side.values()}), ['cleaning_cycles', 'cleaning_diagnostics'])
diag = side[f'cleaning_diagnostics_{LONG}']['data']['axes']
check('diagnostics: the three panels', [a['ylabel'] for a in diag],
      ['Q_H_UPD (mC/cm²)', 'Double-layer current (mA/cm²)', 'j/ν (mF/cm²)'])
check('... their lines', [[ln['label'] for ln in a['lines']] for a in diag],
      [['Q anodic', 'Q cathodic'], ['Double-layer current'], ['Cycle 1', 'Final (cycle 50)']])
check('... the convergence marker, not a second value (no "=")',
      [ln.get('label') for a in diag for ln in a['axvlines']],
      [f"Convergence (cycle {r50['convergence_cycle']})"] * 2)
check('... the values read off it are the readout\'s', REC.extract_values(side[f'cleaning_diagnostics_{LONG}']),
      REC.parse_metric_kv('\n'.join(EC.readout_lines(figs[0], short=True))))
size = (fig_dir / '_plot_data' / f'cleaning_diagnostics_{LONG}.json').stat().st_size
check('... the 50-cycle diagnostics plot data under 80 KB (the store keeps it)', size < 80_000, True)


def figures_core(EC_, out):
    """The coarse file's diagnostics plot data, strict JSON with a note for each panel it has no values for; the
    1 mV-a-point file's curves thinned."""
    shutil.rmtree(out, ignore_errors=True)
    with contextlib.redirect_stdout(io.StringIO()):
        EC_.run_batch([paths['coarse'], paths['fine-noisy']], ['coarse', 'fine'], save_dir=str(out), loading=0.2,
                      image_ext='png')
    cd = strict_json(out / '_plot_data' / 'cleaning_diagnostics_coarse.json')['data']['axes']
    notes = lambda axes: [(len(a['lines']), [t['text'].split(':')[0] for t in a['texts'] if 'not computed' in t['text']])
                          for a in axes[:2]]
    check('coarse: no charge line, a note in its place; its double layer (3 points a sweep) drawn', notes(cd),
          [(0, ['H_UPD charge not computed']), (1, [])])
    with contextlib.redirect_stdout(io.StringIO()):
        t, V, j, _ = EC_.load_cleaning_data(paths['coarse'], AREA)
        r = EC_.analyze_cleaning(t, V, j, label='coarse', geo_area=AREA, loading=0.2)
        r['metrics'] = [dict(m, DL_mean_mA_cm2=None) for m in r['metrics']]
        EC_.plot_diagnostics(r, 'no double layer', save_path=str(out / 'cleaning_diagnostics_nodl.png'))
    check('... nor a double layer: a note there too',
          notes(strict_json(out / '_plot_data' / 'cleaning_diagnostics_nodl.json')['data']['axes']),
          [(0, ['H_UPD charge not computed']), (0, ['Double-layer current not computed'])])
    fine = strict_json(out / '_plot_data' / 'cleaning_diagnostics_fine.json')['data']['axes'][2]['lines']
    check('... a 2,300-point cycle drawn from at most 600', [len(ln['x']) <= EC_.PLOT_MAX_PTS for ln in fine],
          [True, True])


figures_core(EC, tmp / 'figs_core')
with contextlib.redirect_stdout(io.StringIO()):
    none = EC.run_batch([paths['scribner']], ['plain'], save_dir=str(tmp / 'noimg'), loading=0.2, image_ext=None)
check('No Images: a result and the workbook, no figure', (len(none), sorted(p.name for p in (tmp / 'noimg').rglob('*'))),
      (1, ['cleaning_data.xlsx']))

# ── 4. Workbook and summary rows ─────────────────────────────────────────────────────────────────────────────────
print('4. workbook and summary rows')
wb = load_workbook(fig_dir / 'cleaning_data.xlsx')
check('the workbook\'s sheets', wb.sheetnames[:1], ['Summary'])
ws = wb['Summary']
check('... its Summary header', [c.value for c in ws[1]][:len(EC.SUMMARY_COLUMNS)], [h for h, _, _ in EC.SUMMARY_COLUMNS])
conv_col = [h for h, _, _ in EC.SUMMARY_COLUMNS].index('Convergence cycle') + 1
check('... convergence: the cycle, or not determined', [ws.cell(row=k, column=conv_col).value for k in (2, 3)],
      [r50['convergence_cycle'], 'Not determined'])
check('... not reached', EC.summary_cell(res['scribner'][0], 'convergence_cycle', None), 'Not reached')
row = EC.summary_row(figs[0])
check('a summary row: finite numbers only, its analysis, convergence',
      (row['Analysis'], row['Label'], row['converged'], 'cycles_unconverged' in row,
       all(isinstance(v, (int, float)) and math.isfinite(v) for k, v in row.items()
           if k not in ('Label', 'Analysis', 'converged'))),
      ('cleaning', LONG, True, False, True))
check('... a coarse file\'s: no charge, no count of unconverged cycles',
      sorted(set(EC.summary_row(figs[1])) & {'Q_cathodic_final_mC_cm2', 'roughness_factor', 'cycles_unconverged'}), [])
check('... one that ran without converging: how many cycles',
      EC.summary_row(res['scribner'][0]).get('cycles_unconverged'), 10)

# ── 5. Full Analysis ─────────────────────────────────────────────────────────────────────────────────────────────
print('5. Full Analysis')
check('Full Analysis\'s summary keys for cleaning are the module\'s', FA._SUMMARY_KEYS.get('cleaning'), EC.SUMMARY_KEYS)
fa_in, fa_out = tmp / 'fa_in', tmp / 'fa_out'
fa_in.mkdir(parents=True)
shutil.copy(paths['fifty'], fa_in / 'a2_Synth-A_EClean50x_80Cell-100RH_0.4WH2-0.4WN2.csv')
with contextlib.redirect_stdout(io.StringIO()):
    fa = FA.run(str(fa_in), str(fa_out), {'geo_area': '5.0', 'loading': '0.4', 'image_format': 'png'})
fa_rows = [r for r in fa['summary'] if r.get('Analysis') == 'cleaning']
check('one cleaning row', len(fa_rows), 1)
close('... its ECSA from the Pt loading asked for (0.4 mg/cm²)', fa_rows[0].get('ECSA_m2_per_g'),
      fa_rows[0]['roughness_factor'] / 0.4 * 0.1, 1e-9)
check('... the cleaning\'s figures under cleaning/',
      sorted(p.name for p in (fa_out / 'cleaning').glob('*.png')),
      sorted(f'cleaning_{k}_a2_Synth-A_EClean50x_80Cell-100RH_0.4WH2-0.4WN2.png' for k in ('cycles', 'diagnostics')))
fws = load_workbook(fa_out / 'fuelcell_summary.xlsx')
check('... a Cleaning Summary sheet in Full Analysis\'s workbook', 'Cleaning Summary' in fws.sheetnames, True)
check('... with the cleaning workbook\'s columns', [c.value for c in fws['Cleaning Summary'][1]],
      [h for h, _, _ in EC.SUMMARY_COLUMNS])
check('... and its row', fws['Cleaning Summary'].cell(row=2, column=conv_col).value, r50['convergence_cycle'])

# ── 6. Into the store ────────────────────────────────────────────────────────────────────────────────────────────
print('6. the store')
check('the index\'s cleaning entries: three values (decision C-2) and why one is blank',
      [n for n, _ in REC.KEY_VALUES['cleaning']],
      ['Final ECSA', 'Cycles to converge', 'DL reduction', 'Cycles run'])
check('... the fourth only says why Cycles to converge is blank',
      [m.get('explains') for m in REG.METRICS['cleaning'] if m['name'] == 'Cycles run'],
      [['Cycles to converge', 'Not reached in {} cycles']])
check('... no other metric explains anything', [m['name'] for ms in REG.METRICS.values() for m in ms if 'explains' in m],
      ['Cycles run'])
kv50 = REC.build_key_values('cleaning', {}, EC.summary_row(r50))
check('a converged file: its three values', sorted(kv50), ['Cycles to converge', 'DL reduction', 'Final ECSA'])
kv10 = REC.build_key_values('cleaning', {}, EC.summary_row(res['scribner'][0]))
check('one that did not converge: the cycles it ran instead', (sorted(kv10), kv10.get('Cycles run')),
      (['Cycles run', 'DL reduction', 'Final ECSA'], 10.0))
check('a coarse one: its double layer only, and no reason given (convergence not determined)',
      sorted(REC.build_key_values('cleaning', {}, EC.summary_row(figs[1]))), ['DL reduction'])
check('the store leaves out the all-cycles figure, by plot type',
      [jsonbin.sidecar_excluded({'plot_type': t}) for t in ('cleaning_cycles', 'cleaning_diagnostics', 'ecsa')],
      [True, False, False])
saved = set(jsonbin.SIDECAR_EXCLUDE_BUCKETS)
jsonbin.SIDECAR_EXCLUDE_BUCKETS.clear()
jsonbin.SIDECAR_EXCLUDE_BUCKETS.add('cleaning')
check('... or, configured by bucket, both', [jsonbin.sidecar_excluded({'plot_type': t})
                                             for t in ('cleaning_cycles', 'cleaning_diagnostics')], [True, True])
jsonbin.SIDECAR_EXCLUDE_BUCKETS.clear()
jsonbin.SIDECAR_EXCLUDE_BUCKETS.update(saved)
kept, dropped = REC.select_sidecars({'cleaning_cycles_x': {'plot_type': 'cleaning_cycles'},
                                     'cleaning_diagnostics_x': {'plot_type': 'cleaning_diagnostics'}},
                                    10 ** 9, exclude_buckets={'cleaning_cycles'})
check('record.select_sidecars: by plot type too', (sorted(kept), sorted(dropped)),
      (['cleaning_diagnostics_x'], ['cleaning_cycles_x']))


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
cap = jsonbin._request = Capture()
try:
    with contextlib.redirect_stdout(io.StringIO()):
        push = jsonbin.push_job_metrics(job_id='j', sample_name='261209_Synth-A', script='Fuel Cell Full Analysis',
                                        output_dir=fa_out, input_files=['in.csv'], script_short='FCAnalysis',
                                        summary=fa['summary'])
finally:
    jsonbin._request = real_request
detail = next(b for m, _, b in cap.calls if m == 'POST')
entry = next(b for m, _, b in cap.calls if m == 'PUT' and isinstance(b, dict) and 'runs' in b)['runs'][0]
check('a push: stored, the diagnostics figure kept and the all-cycles one left out',
      (push['pushed'], sorted(REC.decode_sidecars(detail))),
      (True, ['cleaning_diagnostics_a2_Synth-A_EClean50x_80Cell-100RH_0.4WH2-0.4WN2']))
check('... the all-cycles figure\'s values kept all the same',
      sorted(detail['metrics']['cleaning']['cleaning_cycles_a2_Synth-A_EClean50x_80Cell-100RH_0.4WH2-0.4WN2']['values'])
      == sorted(kv), True)
unit = [d for d in entry['Data'] if d['Analysis'] == 'cleaning']
check('... one index unit, under its step, with its three values',
      [(d['step'], sorted(d['key_values'])) for d in unit], [('a2', ['Cycles to converge', 'DL reduction', 'Final ECSA'])])

# ── 7. FC Durability ─────────────────────────────────────────────────────────────────────────────────────────────
print('7. FC Durability')
FOUR = 'Time Stamp,Counter Electrode Voltage,Working Electrode Voltage,Current'
dur, dur_out = tmp / 'dur', tmp / 'dur_out'
dur.mkdir()


def hold(step):
    """A 2 h OCV hold, logged every 30 s."""
    with open(dur / f'{step}_S_OCV_95Cell-30RH_0.1WH2-0.2WA.csv', 'w') as fh:
        fh.write(FOUR + '\n')
        fh.writelines(f'{a:.6f},1e-05,0.900000,0\n' for a in np.arange(30, 7170 + 1e-9, 30.0))


def cleaning(step, scale, n=10, seed=0):
    t, V, j, _ = trace(n_cycles=n, seed=seed, noise_j=0.0004)
    write_fcts(dur / f'{step}_S_EClean{n}x_80.3Cell-100RH_0.4WH2-0.4WN2.csv', t, V, j * scale)


cleaning('a2', 1.0)
cleaning('a5', 0.97, seed=2)         # a second cleaning at BOL: on the plot, the earlier one is a hollow point
hold('c10')
hold('c20')
cleaning('c22', 0.9, seed=3)
with contextlib.redirect_stdout(io.StringIO()):
    fd = FD.run(str(dur), str(dur_out), {'image_format': 'png', 'geo_area': 5.0, 'loading': 0.2})
rows = {r['Label'].split('_')[0] + '_' + r['Label'].split('_')[1]: r for r in fd['summary'][1:]
        if r.get('Analysis') == 'cleaning'}
check('each cleaning filed as a measurement, by when it was taken', (fd['measurements'], sorted(rows)),
      (3, ['a2_bol', 'a5_bol', 'c22_4h']))
check('... its plot data with its step declared',
      sorted(strict_json(p)['metadata']['conditions']['step'] for p in (dur_out / 'cleaning' / '_plot_data').glob('*.json')),
      ['4h-c22', '4h-c22', 'bol-a2', 'bol-a2', 'bol-a5', 'bol-a5'])
check('... its row in the durability\'s Full Analysis workbook',
      load_workbook(dur_out / 'fuelcell_summary.xlsx')['Cleaning Summary'].max_row, 4)
ecsa_plot = strict_json(dur_out / '_plot_data' / 'fcdur_ecsa_vs_time.json')['data']['axes'][0]
check('the ECSA plot, with no ECSA CVs: the cleaning\'s roughness factor alone, dashed',
      [(ln['label'], ln['x'], ln['linestyle']) for ln in ecsa_plot['lines']],
      [('Cleaning, 500 mV/s, final cycles', [0.0, 4.0], '--')])
check('... the last cleaning of each characterization on the line',
      [round(v, 4) for v in ecsa_plot['lines'][0]['y']],
      [round(rows['a5_bol']['roughness_factor'], 4), round(rows['c22_4h']['roughness_factor'], 4)])
check('... an earlier one beside it, hollow', [(s['label'], s['x'], [round(v, 4) for v in s['y']])
                                              for s in ecsa_plot['scatters']],
      [('Cleaning, earlier repeats', [0.0], [round(rows['a2_bol']['roughness_factor'], 4)])])
m = FD.Measurements(labels={'p1': 'L1', 'p2': 'L2'}, results={'cleaning': [
    {'label': 'L1', 'roughness_factor': 100.0, 'scan_rate_mV_s': 498.0},
    {'label': 'L2', 'roughness_factor': float('nan'), 'scan_rate_mV_s': 100.0}]})
tl = types.SimpleNamespace(files=[types.SimpleNamespace(path='p1', H_start_h=0.0, interval=0),
                                  types.SimpleNamespace(path='p2', H_start_h=4.0, interval=1)])
check('cleaning_points: a roughness factor not computed is left out; the rate, set as a CV is',
      FD.cleaning_points(tl, m), ([(0.0, 0, 100.0)], 'Cleaning, 500 mV/s, final cycles'))
m.results['cleaning'][1]['roughness_factor'] = 90.0
check('... cleanings at different rates: none named', FD.cleaning_points(tl, m)[1], 'Cleaning, final cycles')


# ── 8. Comparisons' Export ───────────────────────────────────────────────────────────────────────────────────────
print('8. the comparison export')
with contextlib.redirect_stdout(io.StringIO()):
    import scripts.compare_polcurves as CP


def _src(d, name, sample):
    return {'label': '', 'filename': f'{name}.png', 'output_dir': str(d), 'sample_name': sample}


# FC Durability's ECSA plot as a test with ECSA CVs has it: their roughness factor and, beside it, the cleaning's.
dur_cmp = tmp / 'dur_cmp'
(dur_cmp / '_plot_data').mkdir(parents=True)
_ecsa = strict_json(dur_out / '_plot_data' / 'fcdur_ecsa_vs_time.json')
_ecsa['data']['axes'][0]['lines'].insert(0, {'label': 'ECSA, 100% RH', 'x': [0.0, 4.0], 'y': [61.0, 58.5]})
(dur_cmp / '_plot_data' / 'fcdur_ecsa_vs_time.json').write_text(json.dumps(_ecsa))


def export_checks(CP_):
    """Comparisons' Export (compare_polcurves.run with one plot enough) of cleanings, of a panel title a sheet name
    cannot hold, and of FC Durability's ECSA plot."""
    def export(sources, out):
        shutil.rmtree(out, ignore_errors=True)
        with contextlib.redirect_stdout(io.StringIO()):
            CP_.run('', str(out), {'sources': json.dumps(sources), 'min_group': '1', 'image_format': 'png'})
        return {b.name: load_workbook(b) for b in out.rglob('*.xlsx')}

    books = export([_src(fig_dir, f'cleaning_diagnostics_{LONG}', 'Synth-A'),
                    _src(fig_dir, 'cleaning_diagnostics_fine', 'Synth-B')], tmp / 'cmp_clean')
    check('Export of two cleanings: a workbook, each panel a sheet',
          {n: b.sheetnames for n, b in books.items()},
          {'cleaning_diagnostics.xlsx': ['Metrics', 'A1 - H_UPD charge vs cycle', 'A2 - Double-layer current vs c',
                                         'A3 - Scan-rate normalized, cyc']})
    wb = books.get('cleaning_diagnostics.xlsx')
    check('... cycle 1 and the final cycle, j/ν, of both',
          wb and [c.value for c in wb.worksheets[-1][2] if c.value],
          ['Cycle 1', f"Final (cycle {figs[0]['n_cycles']})", 'Cycle 1', f"Final (cycle {figs[2]['n_cycles']})"])
    side = strict_json(fig_dir / '_plot_data' / 'cleaning_diagnostics_fine.json')
    side['data']['axes'][0]['title'] = 'H2/N2 CV: last [cycle]'
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            CP_.export_comparison_excel([{'label': 'x', 'sidecar': side}], 'crossover', str(tmp / 'unsafe.xlsx'))
        got = load_workbook(tmp / 'unsafe.xlsx').sheetnames[1]
    except Exception as e:                                    # noqa: BLE001
        got = f'{type(e).__name__}: {e}'
    check('a panel title no sheet name can hold (a crossover\'s "H2/N2 CV", an ECSA\'s "mC/cm²"): its sheet all the same',
          got, 'A1 - H2-N2 CV- last -cycle-')
    books = export([_src(dur_cmp, 'fcdur_ecsa_vs_time', 'Synth-A')], tmp / 'cmp_dur')
    wb = next(iter(books.values()), None)
    check('Export of the durability ECSA chart: the ECSA CVs\' roughness factor, not the cleaning\'s line or its repeats',
          wb and [c.value for ws in wb for c in ws[2] if c.value], ['ECSA, 100% RH'])
    try:
        export([_src(dur_out, 'fcdur_ecsa_vs_time', 'Synth-B')], tmp / 'cmp_dur_none')
        got = 'compared'
    except RuntimeError as e:
        got = str(e).split('\n')[0]
    check('... a test with cleanings and no ECSA CV: not compared (an empty sheet), and said', got,
          "Nothing to compare: these durability tests have no ECSA CV. Their ECSA plots hold only the electrode "
          "cleaning's roughness factor, which a comparison of ECSA leaves out.")


export_checks(CP)
CP_MUTANTS = [
    ('a sheet named by a raw title', "            t = _SHEET_UNSAFE.sub('-', str(ref_ax['title']))[:25]", "            t = str(ref_ax['title'])[:25]"),
    ('the cleaning\'s line compared with the ECSA CVs', "            sidecar = _without_cleaning(sidecar)\n", "            pass\n"),
    ('a generic message for a test with no ECSA CV', "    if not by_group and skipped and all(s.endswith('(no ECSA CV)') for s in skipped):",
     '    if False:'),
    ('a test with no ECSA CV compared as an empty sheet',
     '                skipped.append(f"{label}/{filename} (no ECSA CV)")\n                continue\n', '                pass\n'),
    ('its earlier repeats left in', "        for k in ('lines', 'scatters'):\n            ax[k] = [x for x",
     "        for k in ('lines',):\n            ax[k] = [x for x"),
    ('the ECSA CVs taken for the cleaning\'s', "_CLEANING_SERIES = re.compile(r'^Cleaning\\b')",
     "_CLEANING_SERIES = re.compile(r'Cleaning|ECSA')"),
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
        try:
            export_checks(mod)
        except Exception:                                     # noqa: BLE001
            _hit = True
        _quiet = False
        check(f'export mutant caught: {label}', _hit, True)


cp_mutants()


# ── 9. Mutants ───────────────────────────────────────────────────────────────────────────────────────────────────
# Each breaks the analysis the way the attached script did (or a step of the rework), and section 1's checks must
# catch it.
MUTANTS = [
    ('a station current read as mA', "if c in ('current', 'current (a)', 'i (a)', 'a'):\n                result['j_col'], result['current_unit'] = ci, 'A'",
     "if c in ('current', 'current (a)', 'i (a)', 'a'):\n                result['j_col'], result['current_unit'] = ci, 'mA'"),
    ('no reversal threshold: noise makes cycles', 'REVERSAL_FRAC, REVERSAL_MIN = 0.05, 0.02', 'REVERSAL_FRAC, REVERSAL_MIN = 0.0, 0.0'),
    ('integrated from the vertex', 'return V[a + 1:b + 1], j[a + 1:b + 1]', 'return V[a:b + 1], j[a:b + 1]'),
    ('NaN drawn into the plot data', 'keep = np.isfinite(y)', 'keep = np.ones(len(y), bool)', 'figures'),
    ('curves not thinned', '    if len(V) <= n:\n        return V, j', '    if True:\n        return V, j', 'figures'),
    ('the double layer from the anodic sweep alone', "'DL_mean_mA_cm2': (da - dc) / 2.0 if both else None",
     "'DL_mean_mA_cm2': da if both else None"),
    ('the final values from every cycle', "vals = [m[key] for m in metrics if m.get(key) is not None][-n:]",
     "vals = [m[key] for m in metrics if m.get(key) is not None]"),
    ('the final values from the last three', 'N_FINAL = 5 ', 'N_FINAL = 3 '),
    ('convergence never at cycle 1', 'for i in range(0, n - window + 1):', 'for i in range(1, n - window + 1):'),
    ('the nominal scan rate, not the measured', '        rate = measured\n', '        rate = nominal\n'),
    ('any number of points integrated', 'MIN_WINDOW_PTS = 20 ', 'MIN_WINDOW_PTS = 2 '),
    ('the Pt loading ignored', "'ECSA_m2_per_g': rf / loading * 0.1 if", "'ECSA_m2_per_g': rf / 0.4 * 0.1 if"),
    ('another charge per cm² of Pt', 'Q_H_UPD_MC = 0.210 ', 'Q_H_UPD_MC = 0.220 '),
    ('part-sweeps analysed as cycles', "if a['dir'] > 0 and c['dir'] < 0 and a['full'] and c['full']:",
     "if a['dir'] > 0 and c['dir'] < 0:"),
    ('part-sweeps not counted', 'return cycles, len(sweeps) - len(used)', 'return cycles, 0'),
    ('the charge with no double-layer baseline', 'q = trapezoid(j[win][order] - base, V[win][order]) / scan_rate',
     'q = trapezoid(j[win][order], V[win][order]) / scan_rate'),
    ('a voltage in mV not scaled', "    if hdr.get('voltage_unit') == 'mV':\n        V = V * 0.001\n", ''),
    ('mA/cm² read as total mA', "    if unit == 'mA/cm2':\n        j = j * 0.001\n", "    if unit == 'mA/cm2':\n        j = j * 0.001 / geo_area\n"),
    ('mA read as A', "    elif unit == 'mA':\n        j = j * 0.001 / geo_area", "    elif unit == 'mA':\n        j = j / geo_area"),
    ('rows that don\'t read kept', '    a = a[np.isfinite(a).all(axis=1)]\n', ''),
    ('"Time (s)" not a time column', "if c in ('time stamp', 'time (s)', 'time (sec)', 'time', 's'):",
     "if c in ('time stamp', 'time (sec)', 'time', 's'):"),
    ('no note on the current\'s unit', "        notes.append(f'double-layer current {dl_f:.3g} mA/cm²: check the current column\\'s unit')\n", '        pass\n'),
    ('the last extreme left open', '    if direction and ext not in (turns[-1], n - 1):\n        turns.append(ext)\n', ''),
    ('a full sweep need not cover the windows', ' and lo <= need_lo and hi >= need_hi', ''),
    ('the rate cycle by cycle (the median of their rates)', '    return float(volts[keep].sum()) / total if total > 0 else None',
     '    return float(np.median(volts[keep] / dur[keep]))'),
    ('a paused cycle kept in the rate', '    keep = ok & (np.abs(dur - med) <= 0.5 * med)', '    keep = ok'),
    ('no slack for a sampled vertex', '    need_lo, need_hi = max(cover[0] + 1e-3, v_lo + slack), min(cover[1] - 1e-3, v_hi - slack)',
     '    need_lo, need_hi = max(cover[0], v_lo) + 1e-3, min(cover[1], v_hi) - 1e-3'),
    ('a rest counted as a part-sweep', ' if b - a >= 2 and abs(V[b] - V[a]) > rest]', ' if b - a >= 2]'),
    ('the vertices from every sweep', '    big = (highs - lows) >= 0.5 * span\n', '    big = np.ones(len(sweeps), bool)\n'),
    ('a full sweep need not reach the double-layer window\'s top', ' and hi >= need_hi)', ')'),
    ('the windows asked for not used', '    sweeps, v_lo, v_hi = find_sweeps(V, cover=(v_hupd[0], max(v_hupd[1], v_dl[1])))',
     '    sweeps, v_lo, v_hi = find_sweeps(V)'),
    ('no note on a scan that turns below the double-layer window',
     "        notes.append(f'the scan turns at {v_hi:.2f} V, below the double-layer window\\'s {v_dl[1]:.2f} V')\n", '        pass\n'),
    ('a reduction from one value', ' and n_dl > 1 else None,', ' and len(cyc) > 1 else None,'),
    ('any measured rate believed', '    elif not RATE_PLAUSIBLE[0] <= measured <= RATE_PLAUSIBLE[1]:', '    elif False:'),
    ('a reduction from one cycle', ' and n_dl > 1 else None,', ' else None,'),
    ('no note on few cycles', "        notes.append(f'only {len(cyc)} complete cycle{\"s\" if len(cyc) > 1 else \"\"}: the final values include cycle 1')\n", '        pass\n'),
    ('the unconverged count when it converged', "'cycles_unconverged': len(cyc) if conv is None and judged else None",
     "'cycles_unconverged': len(cyc)"),
    ('convergence judged with no values', "'convergence_judged': conv is not None or judged,",
     "'convergence_judged': True,"),
]


def mutants():
    global _quiet, _hit
    src = Path(EC.__file__).read_text()
    for label, a, b, *what in MUTANTS:
        if src.count(a) != 1:
            check(f'mutant anchor found once: {label}', src.count(a), 1)
            continue
        mod = types.ModuleType('scripts.electrode_cleaning_mutant')
        mod.__file__ = EC.__file__
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(src.replace(a, b), EC.__file__, 'exec'), mod.__dict__)
        _quiet, _hit = True, False
        try:
            (figures_core if what else section_1)(mod, *([tmp / 'mutant_figs'] if what else []))
        except Exception:                                     # noqa: BLE001
            _hit = True
        _quiet = False
        check(f'mutant caught: {label}', _hit, True)


print('9. mutants')
mutants()

shutil.rmtree(tmp, ignore_errors=True)
print(f'\n{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
