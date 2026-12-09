#!/usr/bin/env python3
"""
Electrode Cleaning Cycle Analysis (500 mV/s)
=============================================

Analyzes H2/N2 CV cleaning cycles run at high scan rate (500 mV/s as a rule). Tracks cycle-by-cycle convergence to
tell when cleaning is complete, and reports the final H_UPD charge, roughness factor and ECSA from the last cycles.

Reworked December 2026 (the portal's copy of the attached script):
  - a station CSV's `Current` is in amperes, as Full Analysis's ECSA and crossover batches read it;
  - sweeps are found at the voltage's turning points, with a reversal of 5 % of the scan's range: noise and fine
    point spacing no longer make false cycles; a cycle is a full up-sweep and the full down-sweep after it, and a
    part-sweep at either end is left out and counted, never analysed as a cycle of zeros;
  - the scan rate is measured from each file's time column (the nominal rate only where a file logs no time, or
    a time column that reads implausibly);
  - a sweep is integrated only with enough points in the H_UPD window, and from the point after its starting vertex;
  - the double-layer current is half the anodic minus the cathodic current, so the H2 crossover current cancels;
  - convergence can be found from cycle 1; the final values are the mean of the last five complete cycles;
  - the roughness factor and ECSA come from the final H_UPD charge (210 µC/cm² of Pt) and the Pt loading.

File classification:
  - Scribner (.fcd): files containing 'CV-500mVs' (case-insensitive)
  - FCTS (.csv):     files containing 'EClean'/'E-Clean'/'E_Clean' (case-insensitive)

Generates per file:
  - cleaning_cycles_<label>       3 panels: all cycles, the final cycle with the readout, cycle 1 / convergence / final
  - cleaning_diagnostics_<label>  3 panels: H_UPD charge and double-layer current against cycle, j/ν of cycle 1 and
                                  the final cycle; drawn from at most PLOT_MAX_PTS points a curve, so the portal can
                                  store its plot data (the all-cycles figure's is left out)
  - cleaning_data.xlsx            Summary, per-cycle Metrics, CV Data
"""

import glob
import math
import os

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import ScalarFormatter
from scipy.integrate import trapezoid

from scripts.helpers.plot_compare import save_with_sidecar


# ═══════════════════════════════════════════════════════════════════════
#  Settings
# ═══════════════════════════════════════════════════════════════════════

Q_H_UPD_MC = 0.210            # mC per cm² of Pt: a monolayer of H on polycrystalline Pt
NOMINAL_RATE = 0.5            # V/s: the rate assumed where a file logs no time
V_HUPD = (0.08, 0.40)         # V: the H_UPD window, as the ECSA analysis integrates it (Full Analysis's preset)
V_DL = (0.40, 0.50)           # V: the double-layer window, the H_UPD baseline
MIN_WINDOW_PTS = 20           # points a sweep needs inside the H_UPD window to be integrated
MIN_DL_PTS = 3                # points a sweep needs inside the double-layer window
N_FINAL = 5                   # complete cycles the final values are the mean of
Q_TOL, DL_TOL, CONV_WINDOW = 0.01, 0.05, 3   # convergence: Q_cathodic within 1 %, DL within 5 %, for 3 cycles
REVERSAL_FRAC, REVERSAL_MIN = 0.05, 0.02      # a turn: the voltage back by 5 % of the scan's range, at least 20 mV
FULL_SWEEP_FRAC, FULL_SWEEP_MIN = 0.05, 0.02  # a full sweep ends within this of both vertices
REST_MIN = 0.002              # V: a stretch that moves no more than this (or 5x the voltage's noise) is a rest, no sweep
RATE_NOTE_FRAC = 0.05         # a measured rate this far from the nominal one is noted
RATE_PLAUSIBLE = (0.005, 5.0)  # V/s: a measured rate outside this is a misread time column; the nominal rate stands
DL_PLAUSIBLE = (0.1, 1000.0)  # mA/cm²: a final double-layer current outside this suggests the current's unit is wrong
PLOT_MAX_PTS = 600            # points a curve of the diagnostics figure is drawn from


# ═══════════════════════════════════════════════════════════════════════
#  Header Parsing
# ═══════════════════════════════════════════════════════════════════════

def parse_fcd_header(filepath):
    """Scribner .fcd: the rows' start and the time, voltage and current columns. The column line is the line before
    'End Comments'; current is the total in A."""
    if not filepath.lower().endswith('.fcd'):
        return None
    try:
        with open(filepath, 'r', errors='replace') as f:
            lines = []
            for i, line in enumerate(f):
                lines.append(line)
                if 'End Comments' in line:
                    skip = i + 1
                    break
            else:
                return None
    except Exception:
        return None
    if len(lines) < 2:
        return None
    cols = [c.strip() for c in lines[-2].strip().split('\t')]
    result = {'skip': skip, 'delimiter': '\t', 'current_unit': 'A', 'voltage_unit': 'V'}
    for ci, name in enumerate(cols):
        if name == 'Time (Sec)':
            result['time_col'] = ci
        elif name == 'I (A)':
            result['j_col'] = ci
        elif name == 'E_Stack (V)':
            result['v_col'] = ci
    return result


def parse_csv_header(filepath):
    """Station or generic CSV: the time, voltage and current columns, by name. A station CSV's `Current` is in
    amperes, as Full Analysis's ECSA and crossover batches read it; a column named for mA or mA/cm² is read as such."""
    try:
        with open(filepath, 'r', errors='replace') as f:
            first_line = f.readline().strip()
    except Exception:
        return None
    if '\t' in first_line:
        delimiter = '\t'
    elif ',' in first_line:
        delimiter = ','
    else:
        return None
    cols = [c.strip().lower() for c in first_line.split(delimiter)]
    result = {'skip': 1, 'delimiter': delimiter}
    for ci, c in enumerate(cols):
        if c in ('time stamp', 'time (s)', 'time (sec)', 'time', 's'):
            result['time_col'] = ci
            break
    for ci, c in enumerate(cols):
        if 'working electrode voltage' in c or c in ('v', 'voltage', 'e (v)', 'e_stack (v)', 'cell voltage'):
            result['v_col'], result['voltage_unit'] = ci, ('mV' if 'mv' in c else 'V')
            break
    if 'v_col' not in result:
        for ci, c in enumerate(cols):
            if c in ('mv', 'voltage (mv)'):
                result['v_col'], result['voltage_unit'] = ci, 'mV'
                break
    for ci, c in enumerate(cols):
        if 'ma/cm' in c or 'ma·cm' in c:
            result['j_col'], result['current_unit'] = ci, 'mA/cm2'
            break
    if 'j_col' not in result:
        for ci, c in enumerate(cols):
            if c in ('ma', 'current (ma)', 'i (ma)'):
                result['j_col'], result['current_unit'] = ci, 'mA'
                break
    if 'j_col' not in result:
        for ci, c in enumerate(cols):
            if c in ('current', 'current (a)', 'i (a)', 'a'):
                result['j_col'], result['current_unit'] = ci, 'A'
                break
    if 'v_col' not in result or 'j_col' not in result:
        return None
    return result


# ═══════════════════════════════════════════════════════════════════════
#  Data Loading
# ═══════════════════════════════════════════════════════════════════════

def _read_columns(filepath, hdr):
    """The rows' time (or None), voltage and current columns as floats; rows that don't read are skipped."""
    use = [hdr[k] for k in ('time_col', 'v_col', 'j_col') if k in hdr]
    rows = []
    with open(filepath, 'r', errors='replace') as f:
        for _ in range(hdr['skip']):
            if not f.readline():
                break
        for line in f:
            parts = line.rstrip('\r\n').split(hdr['delimiter'])
            try:
                rows.append([float(parts[c]) for c in use])
            except (ValueError, IndexError):
                continue
    if not rows:
        return None
    a = np.asarray(rows, dtype=float)
    a = a[np.isfinite(a).all(axis=1)]
    if not len(a):
        return None
    if 'time_col' in hdr:
        return a[:, 0], a[:, 1], a[:, 2]
    return None, a[:, 0], a[:, 1]


def load_cleaning_data(filepath, geo_area=5.0):
    """(t in s or None, V in V, j in A/cm², label) from a cleaning CV file; (None, None, None, label) if unreadable."""
    label = os.path.splitext(os.path.basename(filepath))[0]
    hdr = parse_fcd_header(filepath)
    if hdr is None or 'v_col' not in hdr or 'j_col' not in hdr:
        hdr = None if filepath.lower().endswith('.fcd') else parse_csv_header(filepath)
    if hdr is None:
        print(f'    Could not parse header for {os.path.basename(filepath)}')
        return None, None, None, label
    try:
        cols = _read_columns(filepath, hdr)
    except Exception as e:                                  # noqa: BLE001
        print(f'    Error reading {os.path.basename(filepath)}: {e}')
        return None, None, None, label
    if cols is None:
        return None, None, None, label
    t, V, j = cols
    if hdr.get('voltage_unit') == 'mV':
        V = V * 0.001
    unit = hdr.get('current_unit', 'A')
    if unit == 'mA/cm2':
        j = j * 0.001
    elif unit == 'mA':
        j = j * 0.001 / geo_area
    else:
        j = j / geo_area                                    # total current in A -> A/cm²
    return t, V, j, label


# ═══════════════════════════════════════════════════════════════════════
#  Sweeps and Cycles
# ═══════════════════════════════════════════════════════════════════════

def turning_points(V, hyst):
    """Indices where the voltage turns: each extreme it reaches before moving back by more than `hyst`. The first
    and last points close the list."""
    V = np.asarray(V, dtype=float)
    n = len(V)
    if n < 2:
        return [0] if n else []
    turns = [0]
    direction, ext, hi, lo = 0, 0, 0, 0
    for i in range(1, n):
        v = V[i]
        if direction == 0:
            if v > V[hi]:
                hi = i
            if v < V[lo]:
                lo = i
            if V[hi] - V[lo] > hyst:
                first = lo if hi > lo else hi
                if first > 0:
                    turns.append(first)
                direction, ext = (1, hi) if hi > lo else (-1, lo)
        elif direction > 0:
            if v >= V[ext]:
                ext = i
            elif V[ext] - v > hyst:
                turns.append(ext)
                direction, ext = -1, i
        else:
            if v <= V[ext]:
                ext = i
            elif v - V[ext] > hyst:
                turns.append(ext)
                direction, ext = 1, i
    # The extreme in progress when the data ends closes its sweep, however little the voltage moved back after it: a
    # last rise of a few tens of mV is a sweep of its own (a part-sweep), not part of the sweep before.
    if direction and ext not in (turns[-1], n - 1):
        turns.append(ext)
    if turns[-1] != n - 1:
        turns.append(n - 1)
    return turns


def voltage_noise(V):
    """The voltage's own noise (V, a standard deviation), read off its second differences: a sweep's points step
    evenly, so what is left of them is the noise (robustly: the vertices are a few points among many)."""
    d2 = np.diff(np.asarray(V, dtype=float), 2)
    if not len(d2):
        return 0.0
    return 1.4826 * float(np.median(np.abs(d2 - np.median(d2)))) / np.sqrt(6.0)


def _scatter(x):
    """A robust standard deviation (1.4826 x the median absolute deviation)."""
    return 1.4826 * float(np.median(np.abs(x - np.median(x)))) if len(x) else 0.0


def find_sweeps(V, cover=(V_HUPD[0], V_DL[1])):
    """The monotonic sweeps between turning points, each {'start', 'end', 'dir', 'full'} (indices inclusive; dir 1
    up, -1 down; full: it runs from one vertex to the other, and down to `cover`'s lower end and up to its upper end
    where the scan's vertices reach them: the H_UPD and double-layer windows), and the lower and upper vertices (V).
    A stretch that moves by no more than the voltage's noise (a rest at a vertex) is no sweep at all."""
    V = np.asarray(V, dtype=float)
    if len(V) < 3:
        return [], None, None
    span = float(np.percentile(V, 99.5) - np.percentile(V, 0.5))
    tp = turning_points(V, max(REVERSAL_MIN, REVERSAL_FRAC * span))
    noise = voltage_noise(V)
    rest = max(REST_MIN, 5.0 * noise)
    sweeps = [{'start': a, 'end': b, 'dir': 1 if V[b] > V[a] else -1}
              for a, b in zip(tp[:-1], tp[1:]) if b - a >= 2 and abs(V[b] - V[a]) > rest]
    if not sweeps:
        return [], None, None
    lows = np.array([V[s['start']] if s['dir'] > 0 else V[s['end']] for s in sweeps])
    highs = np.array([V[s['end']] if s['dir'] > 0 else V[s['start']] for s in sweeps])
    # The scan's vertices: the medians over its sweeps across most of its range, which part-sweeps cannot pull.
    big = (highs - lows) >= 0.5 * span
    if not big.any():
        big[:] = True
    v_lo, v_hi = float(np.median(lows[big])), float(np.median(highs[big]))
    tol = max(FULL_SWEEP_MIN, FULL_SWEEP_FRAC * (v_hi - v_lo))
    # A sampled vertex falls short of the scan's by up to a point's step, the noise, and the vertices' own scatter:
    # a window's end the scan's vertices pass must be reached; one they don't, reached as nearly as they reach it.
    slack = max(1e-3, 2.0 * float(np.median(np.abs(np.diff(V)))), 4.0 * noise,
                3.0 * _scatter(lows[big]), 3.0 * _scatter(highs[big]))
    need_lo, need_hi = max(cover[0] + 1e-3, v_lo + slack), min(cover[1] - 1e-3, v_hi - slack)
    for s, lo, hi in zip(sweeps, lows, highs):
        s['full'] = bool(abs(lo - v_lo) <= tol and abs(hi - v_hi) <= tol and lo <= need_lo and hi >= need_hi)
    return sweeps, v_lo, v_hi


def find_cycles(sweeps):
    """Complete cycles, each (up-sweep, down-sweep): a full up-sweep and the full down-sweep after it. Every other
    sweep (a part-sweep at either end, a down-sweep before the first up-sweep) is left out; returns (cycles, the
    number of sweeps left out)."""
    cycles, used = [], set()
    i = 0
    while i < len(sweeps) - 1:
        a, c = sweeps[i], sweeps[i + 1]
        if a['dir'] > 0 and c['dir'] < 0 and a['full'] and c['full']:
            cycles.append((a, c))
            used.update((i, i + 1))
            i += 2
        else:
            i += 1
    return cycles, len(sweeps) - len(used)


def measured_rate(t, V, cycles):
    """|dV/dt| (V/s): the voltage the complete cycles traverse over the time they take, or None without time. A
    cycle that took far longer or shorter than the others (the log paused, or its clock jumped) is left out. A run
    of cycles is timed from its first point to its last, so coarse time stamps err by at most one stamp over the
    whole run, at any sampling phase. (Fitted sweep by sweep, sweeps of a few stamps each, 1 s stamps read a
    500 mV/s cleaning anywhere from 14 % low to 12 % high, by where the stamps fell.) A cleaning CV does not dwell at
    its vertices, so their points count as the sweep's."""
    if t is None or not cycles:
        return None
    dur = np.array([t[c['end']] - t[a['start']] for a, c in cycles], dtype=float)
    volts = np.array([abs(V[a['end']] - V[a['start']]) + abs(V[c['end']] - V[c['start']]) for a, c in cycles])
    ok = np.isfinite(dur) & (dur > 0)
    if not ok.any():
        return None
    med = float(np.median(dur[ok]))
    keep = ok & (np.abs(dur - med) <= 0.5 * med)
    total = float(dur[keep].sum())
    return float(volts[keep].sum()) / total if total > 0 else None


def _sweep_xy(V, j, sweep):
    """A sweep's points from the one after its starting vertex, which was logged at the end of the sweep before
    with that sweep's current, to its own end."""
    a, b = sweep['start'], sweep['end']
    return V[a + 1:b + 1], j[a + 1:b + 1]


# ═══════════════════════════════════════════════════════════════════════
#  Per-Cycle Metrics
# ═══════════════════════════════════════════════════════════════════════

def hupd_charge(V, j, scan_rate, v_low=V_HUPD[0], v_high=V_HUPD[1], dl_low=V_DL[0], dl_high=V_DL[1]):
    """H_UPD charge of one sweep above its double-layer baseline (mC/cm²), or None where the sweep holds too few
    points in a window to say."""
    V, j = np.asarray(V, dtype=float), np.asarray(j, dtype=float)
    bl = (V >= dl_low) & (V <= dl_high)
    win = (V >= v_low) & (V <= v_high)
    if bl.sum() < MIN_DL_PTS or win.sum() < MIN_WINDOW_PTS or not scan_rate:
        return None
    base = float(np.mean(j[bl]))
    order = np.argsort(V[win], kind='stable')
    q = trapezoid(j[win][order] - base, V[win][order]) / scan_rate
    return abs(float(q)) * 1000.0


def dl_current(V, j, dl_low=V_DL[0], dl_high=V_DL[1]):
    """Mean current of a sweep in the double-layer window (mA/cm², signed), or None."""
    m = (np.asarray(V) >= dl_low) & (np.asarray(V) <= dl_high)
    return float(np.mean(np.asarray(j)[m]) * 1000.0) if m.sum() >= MIN_DL_PTS else None


def compute_cycle_metrics(Va, ja, Vc, jc, scan_rate, v_hupd=V_HUPD, v_dl=V_DL):
    """One cycle's H_UPD charges, their ratio and double-layer currents. The double-layer current is half the anodic
    minus the cathodic current, so a steady H2 crossover current, in both, cancels; their mean is that offset, its
    asymmetry twice it."""
    qa = hupd_charge(Va, ja, scan_rate, *v_hupd, *v_dl)
    qc = hupd_charge(Vc, jc, scan_rate, *v_hupd, *v_dl)
    da, dc = dl_current(Va, ja, *v_dl), dl_current(Vc, jc, *v_dl)
    both = da is not None and dc is not None
    return {
        'Q_anodic_mC_cm2': qa,
        'Q_cathodic_mC_cm2': qc,
        'Q_ratio': qa / qc if qa and qc else None,
        'DL_anodic_mA_cm2': da,
        'DL_cathodic_mA_cm2': dc,
        'DL_mean_mA_cm2': (da - dc) / 2.0 if both else None,
        'DL_asymmetry_mA_cm2': abs(da + dc) if both else None,
    }


def find_convergence_cycle(metrics, q_tol=Q_TOL, dl_tol=DL_TOL, window=CONV_WINDOW):
    """The first cycle (0-based) from which Q_cathodic and the double-layer current both stay within tolerance of
    that cycle's for `window` cycles, or None."""
    n = len(metrics)
    for i in range(0, n - window + 1):
        span = metrics[i:i + window]
        q0, d0 = metrics[i]['Q_cathodic_mC_cm2'], metrics[i]['DL_mean_mA_cm2']
        if not q0 or not d0 or any(m['Q_cathodic_mC_cm2'] is None or m['DL_mean_mA_cm2'] is None for m in span):
            continue
        if all(abs(m['Q_cathodic_mC_cm2'] - q0) / abs(q0) < q_tol for m in span) and \
                all(abs(m['DL_mean_mA_cm2'] - d0) / abs(d0) < dl_tol for m in span):
            return i
    return None


def _final(metrics, key, n=N_FINAL):
    """The mean of the last `n` cycles that have a value for `key`, or None."""
    vals = [m[key] for m in metrics if m.get(key) is not None][-n:]
    return float(np.mean(vals)) if vals else None


# ═══════════════════════════════════════════════════════════════════════
#  One File
# ═══════════════════════════════════════════════════════════════════════

def analyze_cleaning(t, V, j, label='', scan_rate=None, geo_area=5.0, loading=None, v_hupd=V_HUPD, v_dl=V_DL):
    """Everything the analysis says of one file, or None with no complete cycle. `scan_rate` (V/s) is the nominal
    one: used only where the file logs no time, or its time column reads a rate no cleaning runs at."""
    V, j = np.asarray(V, dtype=float), np.asarray(j, dtype=float)
    t = None if t is None else np.asarray(t, dtype=float)
    sweeps, v_lo, v_hi = find_sweeps(V, cover=(v_hupd[0], max(v_hupd[1], v_dl[1])))
    cyc, left_out = find_cycles(sweeps)
    if not cyc:
        return None
    nominal = float(scan_rate) if scan_rate else NOMINAL_RATE
    measured = measured_rate(t, V, cyc)
    from_log = measured is not None
    notes = []
    if measured is None:
        rate = nominal
        notes.append(f'no time column: read at {nominal * 1000:g} mV/s')
    elif not RATE_PLAUSIBLE[0] <= measured <= RATE_PLAUSIBLE[1]:
        rate, from_log = nominal, False
        notes.append(f'scan rate from the log ({measured * 1000:.3g} mV/s) is implausible: read at '
                     f'{nominal * 1000:g} mV/s')
    else:
        rate = measured
        if abs(rate / nominal - 1) > RATE_NOTE_FRAC:
            notes.append(f'measured scan rate {rate * 1000:.0f} mV/s, not {nominal * 1000:g}: read at the measured rate')
    if v_lo > v_hupd[0] + 0.005:
        notes.append(f'the scan turns at {v_lo:.2f} V, above the H_UPD window\'s {v_hupd[0]:.2f} V: the charge misses '
                     f'what lies below')
    if v_hi < v_dl[1] - 0.005:
        notes.append(f'the scan turns at {v_hi:.2f} V, below the double-layer window\'s {v_dl[1]:.2f} V')
    if len(cyc) <= N_FINAL:
        notes.append(f'only {len(cyc)} complete cycle{"s" if len(cyc) > 1 else ""}: the final values include cycle 1')
    cycles, metrics, in_window = [], [], []
    for a, c in cyc:
        Va, ja = _sweep_xy(V, j, a)
        Vc, jc = _sweep_xy(V, j, c)
        # A cycle drawn as one loop, from its lower vertex.
        cycles.append((np.concatenate([V[a['start']:a['start'] + 1], Va, Vc]),
                       np.concatenate([j[a['start']:a['start'] + 1], ja, jc])))
        metrics.append(compute_cycle_metrics(Va, ja, Vc, jc, rate, v_hupd, v_dl))
        in_window.append(int(((Vc >= v_hupd[0]) & (Vc <= v_hupd[1])).sum()))
    if all(m['Q_cathodic_mC_cm2'] is None and m['Q_anodic_mC_cm2'] is None for m in metrics):
        notes.append(f'too few points to integrate: {int(np.median(in_window))} a sweep in the H_UPD window, '
                     f'{MIN_WINDOW_PTS} needed')
    conv = find_convergence_cycle(metrics)
    # Whether convergence could be judged at all: some CONV_WINDOW cycles in a row with both values.
    judged = any(all(m['Q_cathodic_mC_cm2'] and m['DL_mean_mA_cm2'] for m in metrics[i:i + CONV_WINDOW])
                 for i in range(len(metrics) - CONV_WINDOW + 1))
    qa, qc = _final(metrics, 'Q_anodic_mC_cm2'), _final(metrics, 'Q_cathodic_mC_cm2')
    q = (qa + qc) / 2.0 if qa is not None and qc is not None else (qa if qc is None else qc)
    dl_i = next((m['DL_mean_mA_cm2'] for m in metrics if m['DL_mean_mA_cm2'] is not None), None)
    dl_f = _final(metrics, 'DL_mean_mA_cm2')
    n_dl = sum(m['DL_mean_mA_cm2'] is not None for m in metrics)      # a reduction needs two cycles with a value
    if dl_f is not None and not DL_PLAUSIBLE[0] <= abs(dl_f) <= DL_PLAUSIBLE[1]:
        notes.append(f'double-layer current {dl_f:.3g} mA/cm²: check the current column\'s unit')
    rf = q / Q_H_UPD_MC if q is not None else None
    return {
        'label': label,
        'cycles': cycles,
        'metrics': metrics,
        'conv_idx': conv,
        'n_cycles': len(cyc),
        'half_sweeps_left_out': left_out,
        'scan_rate_mV_s': round(rate * 1000.0, 3),
        'scan_rate_measured': from_log,
        'v_low_V': v_lo, 'v_high_V': v_hi,
        'v_hupd': tuple(v_hupd), 'v_dl': tuple(v_dl),
        'convergence_cycle': conv + 1 if conv is not None else None,
        'converged': conv is not None,
        'convergence_judged': conv is not None or judged,
        # How many cycles ran without converging; None when it converged or could not be judged.
        'cycles_unconverged': len(cyc) if conv is None and judged else None,
        'Q_anodic_final_mC_cm2': qa,
        'Q_cathodic_final_mC_cm2': qc,
        'Q_HUPD_final_mC_cm2': q,
        'Q_ratio_final': _final(metrics, 'Q_ratio'),
        'roughness_factor': rf,
        'ECSA_cm2': rf * geo_area if rf is not None and geo_area else None,
        'ECSA_m2_per_g': rf / loading * 0.1 if rf is not None and loading and loading > 0 else None,
        'loading_mg_cm2': loading if loading and loading > 0 else None,
        'DL_initial_mA_cm2': dl_i,
        'DL_final_mA_cm2': dl_f,
        'DL_reduction_pct': (1.0 - dl_f / dl_i) * 100.0 if dl_i and dl_f is not None and n_dl > 1 else None,
        'geo_area': geo_area,
        'notes': notes,
    }


# ═══════════════════════════════════════════════════════════════════════
#  Plotting
# ═══════════════════════════════════════════════════════════════════════

def _fmt(v, spec):
    return '—' if v is None else format(v, spec)


def readout_lines(r, short=False):
    """The readout, as the portal reads values off it ('Name = value unit'). `short` leaves out the double-layer
    currents, which the diagnostics figure plots."""
    lines = [f"Cycles = {r['n_cycles']}"]
    if r['half_sweeps_left_out']:
        lines.append(f"Half-sweeps left out = {r['half_sweeps_left_out']}")
    lines.append(f"Scan rate = {r['scan_rate_mV_s']:.0f} mV/s")
    lines.append(f"Convergence cycle = {r['convergence_cycle']}" if r['converged']
                 else f"Convergence = not reached in {r['n_cycles']} cycles" if r.get('convergence_judged', True)
                 else 'Convergence = not determined')
    lines += [f"Q_anodic_final = {_fmt(r['Q_anodic_final_mC_cm2'], '.2f')} mC/cm²",
              f"Q_cathodic_final = {_fmt(r['Q_cathodic_final_mC_cm2'], '.2f')} mC/cm²"]
    if r['roughness_factor'] is not None:
        lines.append(f"RF = {r['roughness_factor']:.1f} cm²_Pt/cm²")
    if r['ECSA_m2_per_g'] is not None:
        lines.append(f"ECSA = {r['ECSA_m2_per_g']:.1f} m²/g")
    if not short:
        lines += [f"DL_initial = {_fmt(r['DL_initial_mA_cm2'], '.2f')} mA/cm²",
                  f"DL_final = {_fmt(r['DL_final_mA_cm2'], '.2f')} mA/cm²"]
    if r['DL_reduction_pct'] is not None:
        lines.append(f"DL_reduction = {r['DL_reduction_pct']:.1f}%")
    return lines


def _box(ax, lines, x, y, ha, va):
    ax.text(x, y, '\n'.join(lines), transform=ax.transAxes, fontsize=8, va=va, ha=ha, family='monospace',
            bbox=dict(boxstyle='round,pad=0.4', fc='lightyellow', alpha=0.92))


def _thin(V, j, n=PLOT_MAX_PTS):
    """At most n points of a curve, evenly through it (both ends kept)."""
    if len(V) <= n:
        return V, j
    idx = np.unique(np.linspace(0, len(V) - 1, n).round().astype(int))
    return V[idx], j[idx]


def plot_cv_overlays(r, label, save_path=None):
    """3 panels: every cycle, the final cycle with the readout, cycle 1 / convergence / final."""
    cycles, conv = r['cycles'], r['conv_idx']
    n = len(cycles)
    fig, axes = plt.subplots(1, 3, figsize=(16, 5))
    ax = axes[0]
    cmap = plt.cm.viridis
    for i, (V_c, j_c) in enumerate(cycles):
        ax.plot(V_c, j_c * 1000, '-', color=cmap(i / max(n - 1, 1)), lw=0.6, alpha=0.7)
    ax.plot([], [], '-', color=cmap(0.0), lw=2, label='Cycle 1')
    ax.plot([], [], '-', color=cmap(1.0), lw=2, label=f'Cycle {n}')
    ax.set_title(f'All cycles overlaid ({n} cycles)')
    ax.legend(fontsize=9, loc='lower right')

    ax = axes[1]
    V_f, j_f = cycles[-1]
    ax.plot(V_f, j_f * 1000, '-', color='firebrick', lw=1.5)
    ax.set_title(f'Final cycle (cycle {n})')
    lo, hi = ax.get_ylim()
    ax.set_ylim(lo, hi + 0.15 * (hi - lo))                  # room for the readout over the upper vertex
    _box(ax, readout_lines(r), 0.97, 0.97, 'right', 'top')

    ax = axes[2]
    ax.plot(cycles[0][0], cycles[0][1] * 1000, '-', color='tab:blue', lw=1.4, label='Cycle 1', alpha=0.85)
    if conv is not None and 0 < conv < n - 1:
        ax.plot(cycles[conv][0], cycles[conv][1] * 1000, '-', color='tab:orange', lw=1.4,
                label=f'Convergence (cycle {conv + 1})', alpha=0.85)
    ax.plot(V_f, j_f * 1000, '-', color='firebrick', lw=1.4, label=f'Final (cycle {n})', alpha=0.85)
    ax.set_title('Cycle evolution')
    ax.legend(fontsize=9, loc='lower right')
    for ax in axes:
        ax.set_xlabel('Voltage (V)')
        ax.set_ylabel('Current density (mA/cm²)')
        ax.grid(True, alpha=0.3)
    fig.suptitle(f"Electrode Cleaning — {label} ({r['scan_rate_mV_s']:.0f} mV/s)", fontweight='bold', y=1.02)
    fig.tight_layout()
    if save_path:
        save_with_sidecar(fig, save_path, plot_type='cleaning_cycles', dpi=150)
        print(f'    Saved: {save_path}')
    return fig


def plot_diagnostics(r, label, save_path=None):
    """3 panels: H_UPD charge against cycle with the readout, the double-layer current against cycle, j/ν of cycle 1
    and the final cycle. Each curve from at most PLOT_MAX_PTS points: the portal stores this figure's plot data."""
    metrics, conv, cycles = r['metrics'], r['conv_idx'], r['cycles']
    k = np.arange(1, len(metrics) + 1)
    col = lambda key: np.array([np.nan if m[key] is None else m[key] for m in metrics], dtype=float)
    fig, axes = plt.subplots(1, 3, figsize=(16, 5))

    def drawn(ax, y, *fmt, **style):
        """A line through the cycles that have a value; the plot data the portal stores holds no gap (NaN)."""
        keep = np.isfinite(y)
        if keep.any():
            ax.plot(k[keep], y[keep], *fmt, **style)
        return bool(keep.any())

    def none_here(ax, what):
        ax.text(0.5, 0.5, f'{what} not computed:\ntoo few points in its window', transform=ax.transAxes,
                ha='center', va='center', fontsize=10, color='gray')

    ax = axes[0]
    q_a = drawn(ax, col('Q_anodic_mC_cm2'), 'o-', color='tab:blue', lw=1.2, ms=4, label='Q anodic')
    q_c = drawn(ax, col('Q_cathodic_mC_cm2'), 's-', color='tab:red', lw=1.2, ms=4, label='Q cathodic')
    if not (q_a or q_c):
        none_here(ax, 'H_UPD charge')
    if conv is not None:
        ax.axvline(conv + 1, color='gray', ls='--', lw=1, label=f'Convergence (cycle {conv + 1})')
    ax.set_xlabel('Cycle number')
    ax.set_ylabel('Q_H_UPD (mC/cm²)')
    ax.set_title('H_UPD charge vs cycle')
    if ax.get_legend_handles_labels()[0]:
        ax.legend(fontsize=9, loc='center right')
    _box(ax, readout_lines(r, short=True), 0.97, 0.03, 'right', 'bottom')

    ax = axes[1]
    dl = col('DL_mean_mA_cm2')
    if np.isfinite(dl).any() and np.nanmin(dl) > 0:
        ax.set_yscale('log')
        ax.yaxis.set_major_formatter(ScalarFormatter())
        ax.yaxis.set_minor_formatter(ScalarFormatter())
    if not drawn(ax, dl, 'o-', color='tab:green', lw=1.2, ms=4, label='Double-layer current'):
        none_here(ax, 'Double-layer current')
    if conv is not None:
        ax.axvline(conv + 1, color='gray', ls='--', lw=1, label=f'Convergence (cycle {conv + 1})')
    ax.set_xlabel('Cycle number')
    ax.set_ylabel('Double-layer current (mA/cm²)')
    ax.set_title('Double-layer current vs cycle')
    if ax.get_legend_handles_labels()[0]:
        ax.legend(fontsize=9, loc='upper right')

    ax = axes[2]
    rate = r['scan_rate_mV_s'] / 1000.0
    for (V_c, j_c), color, name in ((cycles[0], 'tab:blue', 'Cycle 1'),
                                    (cycles[-1], 'firebrick', f'Final (cycle {len(cycles)})')):
        Vt, jt = _thin(V_c, j_c)
        ax.plot(Vt, jt / rate * 1000.0, '-', color=color, lw=1.1, label=name)
    ax.set_xlabel('Voltage (V)')
    ax.set_ylabel('j/ν (mF/cm²)')
    ax.set_title('Scan-rate normalized, cycle 1 and final')
    ax.legend(fontsize=9, loc='lower right')
    for ax in axes:
        ax.grid(True, alpha=0.3, which='both')
    fig.suptitle(f'Cleaning Diagnostics — {label}', fontweight='bold', y=1.02)
    fig.tight_layout()
    if save_path:
        save_with_sidecar(fig, save_path, plot_type='cleaning_diagnostics', dpi=150)
        print(f'    Saved: {save_path}')
    return fig


# ═══════════════════════════════════════════════════════════════════════
#  Excel Output
# ═══════════════════════════════════════════════════════════════════════

SUMMARY_COLUMNS = [
    ('Label', 'label', None),
    ('Complete cycles', 'n_cycles', None),
    ('Half-sweeps left out', 'half_sweeps_left_out', None),
    ('Scan rate (mV/s)', 'scan_rate_mV_s', 1),
    ('Convergence cycle', 'convergence_cycle', None),
    ('Final Q anodic (mC/cm²)', 'Q_anodic_final_mC_cm2', 4),
    ('Final Q cathodic (mC/cm²)', 'Q_cathodic_final_mC_cm2', 4),
    ('Final Q ratio', 'Q_ratio_final', 4),
    ('Roughness factor (cm²_Pt/cm²)', 'roughness_factor', 2),
    ('ECSA (cm²_Pt)', 'ECSA_cm2', 2),
    ('ECSA (m²/g)', 'ECSA_m2_per_g', 2),
    ('Pt loading (mg/cm²)', 'loading_mg_cm2', None),
    ('Initial DL (mA/cm²)', 'DL_initial_mA_cm2', 4),
    ('Final DL (mA/cm²)', 'DL_final_mA_cm2', 4),
    ('DL reduction (%)', 'DL_reduction_pct', 2),
    ('Geo area (cm²)', 'geo_area', None),
    ('Notes', 'notes', None),
]


def summary_cell(r, key, digits):
    """A Summary cell's value: rounded, notes joined, 'Not reached' for a convergence never reached ('Not
    determined' where too few cycles had values to tell)."""
    v = r.get(key)
    if key == 'notes':
        return '; '.join(v or [])
    if key == 'convergence_cycle' and v is None:
        return 'Not reached' if r.get('convergence_judged', True) else 'Not determined'
    if v is None:
        return None
    return round(float(v), digits) if digits is not None else v


def _save_cleaning_excel(results, filepath):
    """Summary, per-cycle Metrics and CV Data sheets."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    hf = Font(bold=True)
    hfill = PatternFill('solid', fgColor='D9E1F2')
    label_fill = PatternFill('solid', fgColor='E2EFDA')

    def head(ws, row, col, text, fill=hfill):
        cell = ws.cell(row=row, column=col, value=text)
        cell.font, cell.fill, cell.alignment = hf, fill, Alignment(horizontal='center')
        return cell

    ws = wb.active
    ws.title = 'Summary'
    for c, (h, _, _) in enumerate(SUMMARY_COLUMNS, 1):
        head(ws, 1, c, h)
        ws.column_dimensions[get_column_letter(c)].width = max(len(h) + 2, 14)
    for i, r in enumerate(results, 2):
        for c, (_, key, digits) in enumerate(SUMMARY_COLUMNS, 1):
            v = summary_cell(r, key, digits)
            if v is not None:
                ws.cell(row=i, column=c, value=v)
    ws.column_dimensions['A'].width = 40

    ws2 = wb.create_sheet('Metrics')
    keys = [('Cycle', None), ('Q_anodic (mC/cm²)', 'Q_anodic_mC_cm2'), ('Q_cathodic (mC/cm²)', 'Q_cathodic_mC_cm2'),
            ('Q_ratio', 'Q_ratio'), ('DL_anodic (mA/cm²)', 'DL_anodic_mA_cm2'),
            ('DL_cathodic (mA/cm²)', 'DL_cathodic_mA_cm2'), ('DL_mean (mA/cm²)', 'DL_mean_mA_cm2'),
            ('DL_asymmetry (mA/cm²)', 'DL_asymmetry_mA_cm2')]
    col = 1
    for r in results:
        end = col + len(keys) - 1
        head(ws2, 1, col, r['label'], label_fill)
        ws2.merge_cells(start_row=1, start_column=col, end_row=1, end_column=end)
        for ci, (h, _) in enumerate(keys):
            head(ws2, 2, col + ci, h)
            ws2.column_dimensions[get_column_letter(col + ci)].width = max(len(h) + 2, 14)
        for i, m in enumerate(r['metrics']):
            ws2.cell(row=i + 3, column=col, value=i + 1)
            for ci, (_, key) in enumerate(keys[1:], 1):
                if m.get(key) is not None:
                    ws2.cell(row=i + 3, column=col + ci, value=round(m[key], 4))
        col = end + 2

    ws3 = wb.create_sheet('CV Data')
    col = 1
    for r in results:
        cycles, conv = r['cycles'], r['conv_idx']
        n = len(cycles)
        picks = [0] + ([conv] if conv is not None and 0 < conv < n - 1 else [])
        picks += [i for i in range(max(0, n - N_FINAL), n) if i not in picks]
        for sel in picks:
            V_c, j_c = cycles[sel]
            tag = ('Cycle 1' if sel == 0 else f'Convergence (cycle {conv + 1})' if sel == conv else f'Cycle {sel + 1}')
            head(ws3, 1, col, f"{r['label']} — {tag}", label_fill)
            ws3.merge_cells(start_row=1, start_column=col, end_row=1, end_column=col + 1)
            for ci, h in enumerate(['V (V)', 'j (mA/cm²)']):
                head(ws3, 2, col + ci, h)
                ws3.column_dimensions[get_column_letter(col + ci)].width = 14
            for k in range(len(V_c)):
                ws3.cell(row=k + 3, column=col, value=round(float(V_c[k]), 5))
                ws3.cell(row=k + 3, column=col + 1, value=round(float(j_c[k]) * 1000, 5))
            col += 3
    wb.save(filepath)
    print(f'    Excel: {filepath}')


# ═══════════════════════════════════════════════════════════════════════
#  File Classification
# ═══════════════════════════════════════════════════════════════════════

CLEANING_KEYWORDS = ['CV-500MVS', 'ECLEAN', 'E-CLEAN', 'E_CLEAN']
EXCLUDE_KEYWORDS = ['FILTERDATA']


def classify_cleaning_files(folder):
    """Electrode-cleaning CV files in a folder (recursive): [(path, label)]."""
    extensions = ['*.csv', '*.txt', '*.tsv', '*.fcd', '*.CSV', '*.TXT', '*.TSV', '*.FCD']
    all_files = []
    for ext in extensions:
        all_files.extend(glob.glob(os.path.join(folder, '**', ext), recursive=True))
    all_files = sorted(set(all_files))
    all_files = [fp for fp in all_files if not any(ex in os.path.basename(fp).upper() for ex in EXCLUDE_KEYWORDS)]
    return [(fp, os.path.splitext(os.path.basename(fp))[0]) for fp in all_files
            if any(kw in os.path.basename(fp).upper() for kw in CLEANING_KEYWORDS)]


def plot_name(label):
    """A file's plots are named by its whole label, as the ECSA batch names its plots."""
    return label.replace(' ', '_').replace('/', '-').replace('\\', '-')


# ═══════════════════════════════════════════════════════════════════════
#  Batch Processing
# ═══════════════════════════════════════════════════════════════════════

def run_batch(filepaths, labels, save_dir=None, scan_rate=NOMINAL_RATE, geo_area=5.0, loading=None,
              v_hupd_low=V_HUPD[0], v_hupd_high=V_HUPD[1], v_dl_low=V_DL[0], v_dl_high=V_DL[1], image_ext='png'):
    """Analyze electrode-cleaning CV files and draw their figures. `scan_rate` (V/s) is the nominal rate, used only
    for a file that logs no time or whose time column reads implausibly; `image_ext` None draws nothing. Returns one
    result dict a file analysed."""
    if save_dir:
        os.makedirs(save_dir, exist_ok=True)
    v_hupd, v_dl = (float(v_hupd_low), float(v_hupd_high)), (float(v_dl_low), float(v_dl_high))
    print(f'\n  Processing {len(filepaths)} files...')
    print(f'  Nominal scan rate: {scan_rate * 1000:.0f} mV/s (each file read at its measured rate)')
    print(f'  Geometric area: {geo_area:.2f} cm²' + (f'; Pt loading {loading:g} mg/cm²' if loading else ''))
    print(f'  H_UPD window: {v_hupd[0]:.3f}–{v_hupd[1]:.3f} V')
    print(f'  DL window:    {v_dl[0]:.3f}–{v_dl[1]:.3f} V\n')

    results = []
    for i, (fp, lbl) in enumerate(zip(filepaths, labels)):
        print(f'  [{i + 1}/{len(filepaths)}] {lbl}')
        t, V, j, _ = load_cleaning_data(fp, geo_area=geo_area)
        if V is None or len(V) < 100:
            print('    Skipped: no valid data')
            continue
        r = analyze_cleaning(t, V, j, label=lbl, scan_rate=scan_rate, geo_area=geo_area, loading=loading,
                             v_hupd=v_hupd, v_dl=v_dl)
        if r is None:
            print('    Skipped: no complete cycle')
            continue
        conv = (f"cycle {r['convergence_cycle']}" if r['converged']
                else 'NOT REACHED' if r['convergence_judged'] else 'NOT DETERMINED')
        print(f"    {r['n_cycles']} cycles ({r['half_sweeps_left_out']} half-sweeps left out), "
              f"{r['scan_rate_mV_s']:.0f} mV/s, convergence: {conv}")
        print(f"    Final Q_cathodic: {_fmt(r['Q_cathodic_final_mC_cm2'], '.3f')} mC/cm²; "
              f"RF {_fmt(r['roughness_factor'], '.1f')}; ECSA {_fmt(r['ECSA_m2_per_g'], '.1f')} m²/g")
        print(f"    DL: {_fmt(r['DL_initial_mA_cm2'], '.3f')} → {_fmt(r['DL_final_mA_cm2'], '.3f')} mA/cm²")
        for note in r['notes']:
            print(f'    Note: {note}')
        results.append(r)
        if save_dir and image_ext:
            name = plot_name(lbl)
            for draw, kind in ((plot_cv_overlays, 'cycles'), (plot_diagnostics, 'diagnostics')):
                try:
                    draw(r, lbl, save_path=os.path.join(save_dir, f'cleaning_{kind}_{name}.{image_ext}'))
                except Exception as e:                      # noqa: BLE001
                    print(f'    Plot failed: {e}')
                plt.close('all')

    if not results:
        print('\n  No valid files processed.')
        return []
    if save_dir:
        try:
            _save_cleaning_excel(results, os.path.join(save_dir, 'cleaning_data.xlsx'))
        except Exception as e:                              # noqa: BLE001
            print(f'  Excel export failed: {e}')
    return results


# Scalars of a result, as the summary row and Full Analysis's summary carry them (fuelcell_analysis._SUMMARY_KEYS).
SUMMARY_KEYS = ('n_cycles', 'half_sweeps_left_out', 'scan_rate_mV_s', 'convergence_cycle', 'Q_anodic_final_mC_cm2',
                'Q_cathodic_final_mC_cm2', 'Q_HUPD_final_mC_cm2', 'Q_ratio_final', 'roughness_factor', 'ECSA_cm2',
                'ECSA_m2_per_g', 'loading_mg_cm2', 'DL_initial_mA_cm2', 'DL_final_mA_cm2', 'DL_reduction_pct',
                'geo_area', 'cycles_unconverged')


def summary_row(r):
    """A result's summary row: its label, its analysis and the scalars it has (JSON-safe: finite numbers only)."""
    row = {'Label': r.get('label', ''), 'Analysis': 'cleaning'}
    for k in SUMMARY_KEYS:
        v = r.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            row[k] = float(v) if isinstance(v, float) else v
    row['converged'] = bool(r.get('converged'))
    return row


# ═══════════════════════════════════════════════════════════════════════
#  Portal Entry Point
# ═══════════════════════════════════════════════════════════════════════

def run(input_dir: str, output_dir: str, params: dict = None) -> dict:
    """Portal entry point: every electrode-cleaning file in input_dir."""
    from pathlib import Path
    from scripts.helpers.conditions import img_ext_from_params
    p = params or {}
    image_ext = img_ext_from_params(p)

    matched = classify_cleaning_files(input_dir)
    if not matched:
        raise RuntimeError(f"No electrode-cleaning files found in {input_dir}. Filenames must contain one of: "
                           f"{', '.join(CLEANING_KEYWORDS)} (case-insensitive).")
    loading = p.get('loading')
    results = run_batch(
        [fp for fp, _ in matched], [lbl for _, lbl in matched], save_dir=str(output_dir),
        scan_rate=float(p.get('scan_rate', NOMINAL_RATE)), geo_area=float(p.get('geo_area', 5.0)),
        loading=float(loading) if loading not in (None, '') else None,
        v_hupd_low=float(p.get('v_hupd_low', V_HUPD[0])), v_hupd_high=float(p.get('v_hupd_high', V_HUPD[1])),
        v_dl_low=float(p.get('v_dl_low', V_DL[0])), v_dl_high=float(p.get('v_dl_high', V_DL[1])),
        image_ext=image_ext)

    output_files = [str(f.relative_to(Path(output_dir))) for f in Path(output_dir).rglob('*') if f.is_file()]
    if not output_files:
        raise RuntimeError(f"Electrode cleaning analysis produced no output. Found {len(matched)} candidate "
                           f"file(s) but all were skipped.")
    return {'status': 'success', 'files_processed': len(results), 'files_produced': output_files,
            'summary': [summary_row(r) for r in results]}
