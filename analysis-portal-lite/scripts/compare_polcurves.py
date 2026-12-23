"""
Generic Plot Comparison Tool
============================
Reads sidecar JSON files written by `save_with_sidecar()` and overlays
them in a same-shape figure with distinct colors per source.

Auto-groups selected plots by `plot_type` (the filename stem) and runs
one comparison per group via the generic overlay renderer.

Custom per-type generators may be registered in COMPARISON_GENERATORS;
unknown types fall back to the generic overlay renderer.
"""

import os
import re
import json
import math
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from scripts.helpers.plot_compare import (
    find_sidecar, load_sidecar, render_overlay_comparison, is_band_edge,
    legend_groups, group_shade, group_word, heading, headed_legend
)
from scripts.helpers.record import plot_conditions as _index_conditions
from scripts.helpers.record import _strip_extension, reading_name


# The conditions the index reads (record.parse_conditions, and what a sidecar
# declares), under this script's names for them.
_INDEX_KEYS = (('T_C', 'T'), ('RH_pct', 'RH'), ('P_value', 'P_value'), ('H2_slpm', 'H2'),
               ('Air_slpm', 'Air'), ('N2_slpm', 'N2'), ('O2_slpm', 'O2'), ('V_setpoint', 'V'))
_INDEX_OF = {ours: key for key, ours in _INDEX_KEYS}
# The gases, in the order a subtitle names them where no flows are shared.
_GAS_ORDER = ('H2', 'Air', 'N2', 'O2')
_GAS_LABEL = {'H2': 'H₂', 'Air': 'Air', 'N2': 'N₂', 'O2': 'O₂'}
# Gas flows as both conventions write them: an anode-cathode pair
# (0o2H2-0o2Air, 0.2WH2-0.2WA, 0.05WN2-0.5DN2B3) or one flow (0o2H2, 0o2Air),
# W or D marking a wet or dry feed, A for air on a pair's cathode side
# (elsewhere air is spelt Air: a lone 1A, or 0o5A-1A, is more likely a
# current), and a meaningless B<n> tail, standing apart from letters and
# digits on either side. So a sample named Rev2A or Kolon_2A, or a step F3A,
# is no air flow (the index reads a gas anywhere), while flows joined to the
# RH token by '-', or followed by a download's (1), are still read.
_FLOW = r'(\d+(?:[.o]\d+)?)([WD]?)(H2|N2|O2|Air|A)'
_ONE_FLOW = r'(\d+(?:[.o]\d+)?)([WD]?)(H2|N2|O2|Air)'
_FLOWS_RE = re.compile(rf'(?<![A-Za-z0-9.])(?:{_ONE_FLOW}-{_FLOW}|{_ONE_FLOW})(?:B\d+)?(?![A-Za-z0-9])')


def _number(value):
    """A condition as a finite number, or None: what a sidecar declares can
    be any JSON value."""
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def _declared(sidecar):
    """The conditions a plot's script declared in its sidecar, or {}."""
    cond = ((sidecar or {}).get('metadata') or {}).get('conditions')
    return cond if isinstance(cond, dict) else {}


def _anode_shown(cond):
    """Whether a declared anode pressure is worth naming. An electrolyzer's
    P_value is its cathode (H2) side, so a differential run (30/0 barg) reads
    apart from a balanced one (30/30) only by its anode's."""
    return 'P_anode' in cond and not (cond.get('P_unit') == 'barg'
                                      and cond.get('P_value') == cond['P_anode'])


def _flows_of(filename):
    """The gas flows a plot's name gives (_FLOWS_RE), in the order it
    gives them (anode first), as (gas, slpm, dry): [('H2', 0.2, False),
    ('Air', 0.2, False)] from 0o2H2-0o2Air, or [('N2', 0.05, False),
    ('N2', 0.5, True)] from 0.05WN2-0.5DN2B3. A wet mark (W) counts as none:
    a humidified feed, its humidity the RH token's."""
    # Past the job's prefix, as the index reads the rest (record.reading_name): a sample's own name is no flow.
    name = _strip_extension(reading_name(os.path.basename(filename or '')))
    flows = []
    for m in _FLOWS_RE.finditer(name):
        for i in (1, 4, 7):
            value = _number((m.group(i) or '').replace('o', '.'))
            if value is not None:
                gas = 'Air' if m.group(i + 2) == 'A' else m.group(i + 2)
                flows.append((gas, value, m.group(i + 1) == 'D'))
    return flows


def _shared_flows(flows):
    """The flows every plot of a group gives alike (_flows_of), else []."""
    return flows[0] if flows and all(f == flows[0] for f in flows[1:]) else []


def _sig_number(value):
    """A number as a signature writes it: 80, or 80o3 for 80.3, 'o' standing
    for the point as in Scribner names, so the signature stays a safe part of
    the output file names."""
    return f'{value:g}'.replace('.', 'o')


def _declared_signature(sidecar):
    """Same-conditions signature from the conditions a script declared, or None.

    The electrolyzer scripts declare theirs in the sidecar (temperature and
    pressure, or hold current) and put the cell id in the filename, where the
    filename signature would read 'a1' as a protocol letter and split cells
    a1 and b1 apart. The cell is not a condition, so the step is left out.
    """
    cond = ((sidecar or {}).get('metadata') or {}).get('conditions')
    if not isinstance(cond, dict) or not cond:
        return None
    return '_'.join(f'{k}={cond[k]}' for k in sorted(cond) if k != 'step')


def _parse_condition_signature(filename):
    """Extract a condition signature from a filename for matching, read as
    the index reads the name (_parse_full_conditions). It is used for plots
    whose sidecar declares no conditions.

    Captures:
      - Cell letter prefix: the step's letters (e.g. 'a' from 'a10', 'b' from
        'b14' or 'b17b', 'za' from 'za3')
      - Temperature (e.g. '80C'; '80o3C' from a station CSV's 80.3Cell)
      - Relative humidity (e.g. '100RH')
      - Pressure (e.g. '0kPa', '150kPa')
      - Gas flows, in the name's order (anode first), a dry feed marked D
        (e.g. '0o2H2-0o2Air'; '0o05N2-0o5DN2' for an N2/N2 step fed dry N2
        on its cathode)

    Returns a string like 'b_80C_100RH_0kPa_0o2H2-0o2Air', or '' if no
    conditions found. Two filenames with the same signature are considered
    "same conditions".

    Example:
      'polcurve_b14_IV_80C_100RH_OCV_0o3V_0o2H2_0o2Air_0kPa.png'
      → 'b_80C_100RH_0kPa_0o2H2-0o2Air'
      'polcurve_b8_IV_80C_100RH_OCV_0o3V_0o2H2_0o2Air_0kPa.png'
      → 'b_80C_100RH_0kPa_0o2H2-0o2Air'  (same: only number differs)
      'polcurve_a10_IV_80C_100RH_OCV_0o3V_0o2H2_0o2Air_0kPa.png'
      → 'a_80C_100RH_0kPa_0o2H2-0o2Air'  (different: letter differs)
      'polcurve_b9_IV_80C_100RH_OCV_0o3V_0o75H2_1Air_0kPa.png'
      → 'b_80C_100RH_0kPa_0o75H2-1Air'  (different: flows differ)
      'polcurve_b4_S_PolarizationCurve_80.3Cell-95RH_0.75WH2-1WA.png'
      → 'b_80o3C_95RH_0o75H2-1Air'  (a station CSV's name, which gives no
        pressure)
    """
    if not filename:
        return ''
    cond = _parse_full_conditions(filename)
    parts = []
    letters = re.match(r'[a-z]*', cond.get('step') or '').group()
    if letters:
        parts.append(letters)
    if 'T' in cond:
        parts.append(f"{_sig_number(cond['T'])}C")
    if 'RH' in cond:
        parts.append(f"{_sig_number(cond['RH'])}RH")
    if 'P_value' in cond:
        parts.append(f"{_sig_number(cond['P_value'])}{cond['P_unit']}")
    flows = _flows_of(filename)
    if flows:
        parts.append('-'.join(f"{_sig_number(v)}{'D' if dry else ''}{gas}" for gas, v, dry in flows))
    return '_'.join(parts)


def _parse_full_conditions(filename, sidecar=None):
    """A plot's conditions as the index files them (record.plot_conditions),
    under this script's names.

    The name is read in either convention: 80C or 80.3Cell; 0o2H2-0o2Air or
    0.2WH2-0.2WA ('o' or '.' for the point, a W or D wet/dry mark, A for
    air); 0kPa, barg, psi or bar. The step is an underscore-delimited token of
    its letters, digits and an optional letter (b14, za3, f3b), lower-cased, never a
    gas flow's 'H2' or 'N2'. What the sidecar declares wins: the electrolyzer
    cell id as the step, and its temperature and pressure, cathode and anode.

    Two departures from the index, both in gas flows. They are read only
    where they stand apart from letters and digits (_flows_of), where the
    index reads a gas anywhere, so a sample named Rev2A is no air flow. And a gas the name gives
    at two flows (an N2/N2 step's 0.05WN2-0.5WN2) is no one number: the index
    keeps the first, the anode's; a subtitle would state it for both sides, so
    it is left out. A flow the sidecar declares stands.

    Returns dict with possible keys:
      step (e.g. 'b14'), T (numeric), RH (numeric),
      P_value (numeric), P_unit (str like 'kPa'), P_anode (numeric, barg),
      H2 (numeric), Air, N2, O2, V (numeric)
    """
    if not filename:
        return {}
    got = _index_conditions(os.path.basename(filename), sidecar)
    cond = {}
    step = str(got.get('step') or '')
    if step:
        cond['step'] = step
    for key, ours in _INDEX_KEYS:
        value = _number(got.get(key))
        if value is not None:
            cond[ours] = value
    declared = _declared(sidecar)
    flows = _flows_of(filename)
    for gas in _GAS_ORDER:
        if _INDEX_OF[gas] in declared:
            continue
        cond.pop(gas, None)
        values = {v for g, v, _dry in flows if g == gas}
        if len(values) == 1:
            cond[gas] = values.pop()
    unit = got.get('P_unit')
    if 'P_value' in cond:
        if isinstance(unit, str) and unit.strip():
            cond['P_unit'] = unit.strip()
        else:
            del cond['P_value']
    anode = _number(got.get('P_anode_barg'))
    if anode is not None:
        cond['P_anode'] = anode
    return cond


def _shared_conditions(conds):
    """The conditions every plot of a group shares. Same Conditions groups
    by step letter, temperature, RH, pressure and gas flows, or by what the
    scripts declared, so the plots of a group can still differ in what that
    leaves out; its subtitle names only what they all share."""
    if not conds:
        return {}
    shared = {k: v for k, v in conds[0].items() if all(c.get(k) == v for c in conds[1:])}
    if 'P_value' not in shared or 'P_unit' not in shared:
        shared.pop('P_value', None)
        shared.pop('P_unit', None)
    return shared


def _format_conditions_subtitle(cond, flows=None):
    """Format conditions dict as a human-readable subtitle. The gases are
    the flows every plot of the group gives alike (`flows`, _shared_flows),
    in the name's order, anode first, a dry feed marked; else the conditions'.

    Example: '80°C | 100% RH | H₂: 0.2 / Air: 0.2 slpm | 0kPa'
    """
    parts = []
    if 'T' in cond:
        parts.append(f"{cond['T']:g}°C")
    if 'RH' in cond:
        parts.append(f"{cond['RH']:g}% RH")

    if flows:
        gas_parts = [f"{'dry ' if dry else ''}{_GAS_LABEL[gas]}: {v:g}" for gas, v, dry in flows]
    else:
        gas_parts = [f"{_GAS_LABEL[gas]}: {cond[gas]:g}" for gas in _GAS_ORDER if gas in cond]
    if gas_parts:
        parts.append(' / '.join(gas_parts) + ' slpm')

    pressure = []
    if 'P_value' in cond:
        pressure.append(f"{cond['P_value']:g} {cond['P_unit']}")
    if _anode_shown(cond):
        pressure.append(f"anode {cond['P_anode']:g} barg")
    if pressure:
        parts.append(', '.join(pressure))

    return ' | '.join(parts)


def _friendly_plot_type(plot_type):
    """Map sidecar plot_type to a human-readable name for plot titles."""
    mapping = {
        'polcurve': 'Polarization Curve',
        'polcurve_overlay': 'Polarization Curve Overlay',
        'eis': 'EIS',
        'eis_fit': 'EIS Fit',
        'eis_for_ir': 'EIS (for iR Correction)',
        'nyquist': 'Nyquist',
        'nyquist_overlay': 'Nyquist Overlay',
        'crossover': 'H₂ Crossover',
        'activation': 'Activation',
        'activation_sequential': 'Activation (Sequential)',
        'ecsa_hupd': 'ECSA (HUPD)',
        'ecsa_co': 'ECSA (CO Stripping)',
        'ecsa_degradation': 'ECSA Degradation',
        'ecsa_overlay': 'ECSA Overlay',
        'ocv': 'OCV',
        'ocv_overlay': 'OCV Overlay',
        'losses_vs_cycle': 'Losses vs Cycle',
        'j_vs_cycle': 'Current Density vs Cycle',
        'model_fit': 'Model Fit',
        'ir_correction': 'iR Correction',
        'CLR_analysis': 'Catalyst Layer Resistance',
        'CLR_model_fit': 'CLR Model Fit',
        'elx_polcurve': 'Electrolyzer Polarization Curve',
        'elx_polcurve_overlay': 'Electrolyzer Polarization Curve Overlay',
        'elx_losses_vs_cycle': 'Electrolyzer Losses vs Cycle',
        'elx_j_vs_cycle': 'Electrolyzer Current Density vs Cycle',
        'elx_v_vs_cycle': 'Electrolyzer Voltage vs Cycle',
        'elx_v_and_losses_vs_cycle': 'Electrolyzer Voltage & Losses vs Cycle',
        'elx_j_and_losses_vs_cycle': 'Electrolyzer Current & Losses vs Cycle',
        'elx_ir_correction': 'Electrolyzer iR Correction',
        'elx_model_fit': 'Electrolyzer Model Fit',
        'elx_eis_fit': 'Electrolyzer EIS Fit',
        'elx_eis_for_ir': 'Electrolyzer EIS (for iR Correction)',
        'elx_eis_losses_vs_cycle': 'Electrolyzer EIS Losses vs Cycle',
        'elx_nyquist': 'Electrolyzer Nyquist',
        'elx_clr_analysis': 'Electrolyzer Catalyst Layer Resistance',
        'elx_clr_model_fit': 'Electrolyzer CLR Model Fit',
        'durability_voltage': 'Durability — Voltage vs Time',
        'durability_hfr': 'Durability — HFR vs Time',
        'durability_degradation': 'Durability — Degradation Rate',
        'durability_polcurve_evolution': 'Durability — Polcurve Evolution',
        'durability_asr_evolution': 'Durability — ASR Evolution',
        'durability_loss_evolution': 'Durability — Loss Evolution',
    }
    return mapping.get(plot_type, plot_type.replace('_', ' ').title())


def _build_clean_label(sample_name, filename, grouping_mode, sidecar=None):
    """Build a minimal-info legend label.

    grouping_mode 'plot_type' (All Together):
        {sample_name}_{step}_{T}C_{RH}RH_{P}{P_unit}, then anode{P}barg
        where a declared anode pressure differs (_anode_shown)
    grouping_mode 'plot_type_conditions' (Same Conditions):
        {sample_name}_{step}
    """
    if not sample_name:
        sample_name = 'sample'
    cond = _parse_full_conditions(filename, sidecar)
    step = cond.get('step', '')

    parts = [sample_name]
    if step:
        parts.append(step)

    if grouping_mode != 'plot_type_conditions':
        cond_parts = []
        if 'T' in cond:
            cond_parts.append(f"{cond['T']:g}C")
        if 'RH' in cond:
            cond_parts.append(f"{cond['RH']:g}RH")
        if 'P_value' in cond:
            cond_parts.append(f"{cond['P_value']:g}{cond['P_unit']}")
        if _anode_shown(cond):
            cond_parts.append(f"anode{cond['P_anode']:g}barg")
        if cond_parts:
            parts.append('_'.join(cond_parts))

    return '_'.join(parts)


def _parse_metrics_from_text(text_str):
    """Parse 'KEY = VALUE' style readouts into a dict.

    Handles patterns like:
      'OCV = 0.95 V'
      'Peak P = 560 mW/cm²'
      'V @ 1 A/cm² = 0.559 V'
      'b = 5851 mV/dec\nj₀ = 1.40e-02 A/cm²'
    """
    import re
    result = {}
    if not text_str:
        return result
    # Split on newlines, then look for "key = value" or "key: value"
    for line in text_str.split('\n'):
        line = line.strip()
        if not line:
            continue
        # Try " = " first, then ":"
        m = re.match(r'^(.+?)\s*=\s*(.+)$', line) or re.match(r'^(.+?):\s*(.+)$', line)
        if m:
            key = m.group(1).strip()
            val = m.group(2).strip()
            if key and val:
                result[key] = val
    return result


def _put(ws, row, column, value):
    """A cell, its text as text: openpyxl writes a string that begins with '='
    as a formula, and a group or a sample can be named one."""
    cell = ws.cell(row=row, column=column, value=value)
    if isinstance(cell.value, str) and cell.value.startswith('='):
        cell.data_type = 's'
    return cell


def export_comparison_excel(items, plot_type, filepath):
    """Side-by-side Excel: Metrics sheet + one sheet per source axis."""
    wb = Workbook()
    wb.remove(wb.active)

    hdr_font = Font(bold=True, color="FFFFFF")
    hdr_fill = PatternFill("solid", fgColor="1F4E79")
    label_fill = PatternFill("solid", fgColor="2E75B6")
    label_font = Font(bold=True, color="FFFFFF")

    ref_axes = items[0]['sidecar'].get('data', {}).get('axes', [])
    primary_axes = [a for a in ref_axes if not a.get('is_twin')]

    # ─────────────────────────────────────────────────────────────────
    # Sheet 1: Metrics summary parsed from plot text annotations + ref lines
    # ─────────────────────────────────────────────────────────────────
    sample_metrics = {}  # {sample_label: {metric_key: value}}
    for item in items:
        s_label = item['label']
        sample_metrics[s_label] = {}
        s_axes = [a for a in item['sidecar'].get('data', {}).get('axes', [])
                  if not a.get('is_twin')]
        for ax_idx, s_ax in enumerate(s_axes):
            ax_title = primary_axes[ax_idx].get('title', '') if ax_idx < len(primary_axes) else ''
            ax_prefix = f'[{ax_title}] ' if ax_title else f'[Axis {ax_idx+1}] '
            # 1. Parse from text box annotations
            for txt in s_ax.get('texts', []):
                parsed = _parse_metrics_from_text(txt.get('text', ''))
                for k, v in parsed.items():
                    sample_metrics[s_label][f'{ax_prefix}{k}'] = v
            # 2. Parse from axhline/axvline labels (e.g. EIS HFR markers)
            for ref_line in s_ax.get('axhlines', []) + s_ax.get('axvlines', []):
                lbl = (ref_line.get('label') or '').strip()
                if lbl and '=' in lbl:
                    parsed = _parse_metrics_from_text(lbl)
                    for k, v in parsed.items():
                        sample_metrics[s_label][f'{ax_prefix}{k}'] = v

    # Collect union of all metric keys across samples
    all_keys = []
    seen = set()
    for s_label, mets in sample_metrics.items():
        for k in mets:
            if k not in seen:
                all_keys.append(k)
                seen.add(k)

    # Under a grouped legend's headings (December 2026), each sample's: as it
    # shows, and beside it what is stored, headed by what that is.
    grouped = legend_groups(items)
    group_heads = ['Group', grouped[0][0]['by']] if grouped else []
    first = 2 + len(group_heads)                       # the first metric's column
    if all_keys or grouped:  # only create Metrics sheet if any metrics found, or groups to give
        ws = wb.create_sheet('Metrics')
        # Header row: Sample | (Group | what it is by |) metric1 | metric2 | ...
        ws.cell(row=1, column=1, value='Sample').font = hdr_font
        ws.cell(row=1, column=1).fill = hdr_fill
        ws.cell(row=1, column=1).alignment = Alignment(horizontal='center')
        for ki, k in enumerate(group_heads + all_keys):
            c = ws.cell(row=1, column=ki + 2, value=k)
            c.font = hdr_font
            c.fill = hdr_fill
            c.alignment = Alignment(horizontal='center', wrap_text=True)
            ws.column_dimensions[get_column_letter(ki + 2)].width = 22
        ws.column_dimensions['A'].width = 28
        # Data rows
        for ri, item in enumerate(items):
            s_label = item['label']
            _put(ws, ri + 2, 1, s_label).font = Font(bold=True)
            if grouped:
                _put(ws, ri + 2, 2, item['group']['name'])
                _put(ws, ri + 2, 3, item['group']['stored'])
            for ki, k in enumerate(all_keys):
                v = sample_metrics.get(s_label, {}).get(k, '')
                # Try numeric conversion
                try:
                    # Strip units (e.g. "0.95 V" → 0.95)
                    import re as _re
                    m = _re.match(r'^([-+]?\d+\.?\d*(?:[eE][-+]?\d+)?)', str(v).strip())
                    if m:
                        ws.cell(row=ri + 2, column=ki + first, value=float(m.group(1)))
                    else:
                        ws.cell(row=ri + 2, column=ki + first, value=str(v))
                except Exception:
                    ws.cell(row=ri + 2, column=ki + first, value=str(v))
        ws.row_dimensions[1].height = 30

    # ─────────────────────────────────────────────────────────────────
    # Per-axis trace data sheets
    # ─────────────────────────────────────────────────────────────────
    for ax_idx, ref_ax in enumerate(primary_axes):
        sheet_name = f'Axis {ax_idx + 1}'
        if ref_ax.get('title'):
            t = _SHEET_UNSAFE.sub('-', str(ref_ax['title']))[:25]
            sheet_name = f'A{ax_idx + 1} - {t}'[:31]
        ws = wb.create_sheet(sheet_name)

        col = 1
        for item in items:
            label = item['label']
            s_axes = [a for a in item['sidecar'].get('data', {}).get('axes', [])
                      if not a.get('is_twin')]
            if ax_idx >= len(s_axes):
                continue
            s_ad = s_axes[ax_idx]
            traces = s_ad.get('lines', []) + s_ad.get('scatters', [])
            # A sample drawn without its high–low band leaves the band's
            # edges out here too.
            if item.get('band') is False:
                traces = [t for t in traces if not is_band_edge(t)]
            if not traces:
                continue

            n_cols_per_sample = 2 * len(traces)
            col_end = col + n_cols_per_sample - 1

            cell = _put(ws, 1, col, label)
            cell.font = label_font
            cell.fill = label_fill
            cell.alignment = Alignment(horizontal='center')
            if col_end > col:
                ws.merge_cells(start_row=1, start_column=col,
                               end_row=1, end_column=col_end)

            xlabel = s_ad.get('xlabel', 'x')
            ylabel = s_ad.get('ylabel', 'y')

            for ti, trace in enumerate(traces):
                trace_label = trace.get('label') or f'Series {ti + 1}'
                tcol = col + 2 * ti
                tc = ws.cell(row=2, column=tcol, value=trace_label)
                tc.font = Font(bold=True, italic=True, color="333333")
                tc.alignment = Alignment(horizontal='center')
                ws.merge_cells(start_row=2, start_column=tcol,
                               end_row=2, end_column=tcol + 1)
                for cc, h in enumerate([xlabel, ylabel]):
                    hc = ws.cell(row=3, column=tcol + cc, value=h)
                    hc.font = hdr_font
                    hc.fill = hdr_fill
                    hc.alignment = Alignment(horizontal='center')
                    ws.column_dimensions[get_column_letter(tcol + cc)].width = 14

                xs = trace.get('x', [])
                ys = trace.get('y', [])
                for ri, (x, y) in enumerate(zip(xs, ys)):
                    if x is not None and isinstance(x, (int, float)):
                        ws.cell(row=ri + 4, column=tcol, value=round(float(x), 6))
                    elif x is not None:
                        ws.cell(row=ri + 4, column=tcol, value=x)
                    if y is not None and isinstance(y, (int, float)):
                        ws.cell(row=ri + 4, column=tcol + 1, value=round(float(y), 6))
                    elif y is not None:
                        ws.cell(row=ri + 4, column=tcol + 1, value=y)

            col = col_end + 2

    if not wb.sheetnames:
        wb.create_sheet('Empty')
    wb.save(filepath)
    print(f"  Excel exported: {filepath}")


# Characters a sheet name cannot hold (openpyxl refuses them).
_SHEET_UNSAFE = re.compile(r'[\\/*?:\[\]]')

# FC Durability's ECSA plot carries the electrode cleaning's roughness factor beside the ECSA CV's (December 2026),
# a line and its earlier repeats named so; a comparison of the plot leaves them out, as Comparisons' chart does.
_CLEANING_SERIES = re.compile(r'^Cleaning\b')


def _without_cleaning(sidecar):
    """A copy of an ECSA-vs-time sidecar without the cleaning's series."""
    import copy
    out = copy.deepcopy(sidecar)
    for ax in (out.get('data') or {}).get('axes', []):
        for k in ('lines', 'scatters'):
            ax[k] = [x for x in ax.get(k) or [] if not _CLEANING_SERIES.match(str(x.get('label') or ''))]
    return out


def _panels_by_label(items):
    """Each item's panels in the first item's order, paired by y label.

    The overlay pairs the n-th panel of every sample with the n-th of the
    first. An FC Durability plot stores only the panels that have lines, and
    a panel's quantity has changed between versions (j @ 0.6 V became
    j @ 0.65 V), so the n-th panels of two stored tests need not be the same
    quantity. Paired by label, a sample without one of the first's panels
    draws nothing on it. A label's first line names the quantity; a second
    says how it was worked out (the decay panel's rate window, set on the
    form), and two samples worked out differently still share the panel.
    Returns copies; the sidecars are left as they are.
    """
    def panels(sc):
        return [a for a in (sc.get('data') or {}).get('axes', []) if not a.get('is_twin')]

    def has_data(a):
        return bool(a.get('lines') or a.get('scatters') or a.get('bars'))

    def quantity(a):
        return str(a.get('ylabel') or '').split('\n')[0].strip()

    ref = [a for a in panels(items[0]['sidecar']) if has_data(a)]
    out = []
    for it in items:
        own, used, aligned = panels(it['sidecar']), set(), []
        for ra in ref:
            i = next((i for i, a in enumerate(own) if i not in used and has_data(a)
                      and quantity(a) == quantity(ra)), None)
            if i is None:
                aligned.append({k: ra.get(k) for k in ('subplot_pos', 'title', 'xlabel', 'ylabel')}
                               | {'lines': [], 'scatters': [], 'bars': [], 'axhlines': [],
                                  'axvlines': [], 'texts': []})
            else:
                used.add(i)
                aligned.append(own[i])
        sc = dict(it['sidecar'], data=dict(it['sidecar'].get('data') or {}, axes=aligned))
        out.append(dict(it, sidecar=sc))
    return out


def _compare_generic(items, output_dir, params):
    """Default generator: overlay + Excel. Writes outputs into a
    subfolder named after the plot_type so the portal UI auto-groups them."""
    plot_type = items[0]['sidecar'].get('plot_type', 'plot')
    fname_suffix = params.get('_filename_suffix', '')
    grouping_mode = params.get('grouping_mode', 'plot_type')
    image_format = params.get('image_format', 'png')

    # Build friendly title (e.g. 'Polarization Curve Comparison').
    # If user provided a custom title in the modal, prefer that.
    user_title = params.get('title', '').strip()
    friendly = _friendly_plot_type(plot_type)
    if user_title and not user_title.startswith('Comparison ('):
        # User typed something custom — use it as-is (no friendly mapping)
        title = user_title
    else:
        title = f'{friendly} Comparison'

    # Subtitle: only for "Same Conditions" mode — the conditions every item
    # of the group shares, read as the index reads them, and the flows they
    # all give alike.
    subtitle = None
    if grouping_mode == 'plot_type_conditions':
        cond = _shared_conditions([_parse_full_conditions(it.get('filename', ''), it.get('sidecar'))
                                   for it in items])
        flows = _shared_flows([_flows_of(it.get('filename', '')) for it in items])
        if any(_INDEX_OF[gas] in _declared(it.get('sidecar')) for it in items for gas in _GAS_ORDER):
            flows = []   # a declared flow wins over the name's: the conditions name the gases
        subtitle = _format_conditions_subtitle(cond, flows)

    # Build per-row labels:
    #   - If the source dict carries a non-empty 'label' (user typed an
    #     override in the modal), use it verbatim.
    #   - Otherwise auto-generate the clean default from
    #     sample_name + filename + grouping_mode.
    # This allows mixed rows: some manually labeled, others auto-defaulted.
    clean_items = []
    for it in items:
        sample_name = it.get('sample_name', '') or ''
        filename = it.get('filename', '')
        user_label = (it.get('label') or '').strip()
        if user_label:
            label_to_use = user_label
        else:
            label_to_use = _build_clean_label(sample_name, filename, grouping_mode, it['sidecar'])
        clean_items.append({
            'label': label_to_use,
            'filename': filename,
            'sidecar': it['sidecar'],
            'sample_name': sample_name,
            'band': it.get('band') is not False,
            'group': it.get('group'),
        })
    if str(plot_type).startswith('fcdur'):
        clean_items = _panels_by_label(clean_items)

    # Group outputs by plot_type into subfolders so the portal UI can
    # display "Activation", "Polarization Curve", "EIS", etc. as separate
    # buckets when a single comparison job spans multiple plot types.
    subfolder = _plot_type_to_subfolder(plot_type)
    sub_dir = os.path.join(output_dir, subfolder)
    os.makedirs(sub_dir, exist_ok=True)

    print(f"    {len(clean_items)} samples (output → {subfolder}/):")
    for it in clean_items:
        print(f"      - {it['label']}")
    if subtitle:
        print(f"    Subtitle: {subtitle}")

    out_files = []

    if image_format and image_format != 'none':
        plot_path = os.path.join(sub_dir,
                                 f'{plot_type}{fname_suffix}.{image_format}')
        try:
            fig = render_overlay_comparison(clean_items, save_path=plot_path,
                                             title=title, subtitle=subtitle)
            if fig:
                plt.close(fig)
                out_files.append(os.path.relpath(plot_path, output_dir))
        except Exception as e:
            print(f"    ✗ Failed to render comparison: {e}")
            import traceback; traceback.print_exc()

    try:
        xlsx_path = os.path.join(sub_dir,
                                 f'{plot_type}{fname_suffix}.xlsx')
        export_comparison_excel(clean_items, plot_type, xlsx_path)
        out_files.append(os.path.relpath(xlsx_path, output_dir))
    except Exception as e:
        print(f"    ✗ Failed to export Excel: {e}")
        import traceback; traceback.print_exc()

    return out_files


def _plot_type_to_subfolder(plot_type):
    """Map a sidecar plot_type to an output subfolder name.

    Different plot_types from the same characterization share a folder so
    the portal UI buckets them together. E.g., 'eis', 'eis_fit',
    'nyquist', 'nyquist_overlay' all live in 'eis/'.
    """
    pt = (plot_type or 'plot').lower()
    # Explicit mapping for known characterization buckets
    if pt.startswith('activation'):
        return 'activation'
    if pt.startswith('crossover') or 'h2x' in pt:
        return 'crossover'
    if pt.startswith('elx'):
        # Same rule as record.plot_bucket: the catalyst-layer (CLR) plots are
        # fitted from the impedance spectra.
        return ('elx_eis' if ('eis' in pt or 'nyquist' in pt or 'clr' in pt)
                else 'elx_polcurve')
    if pt.startswith('eis') or pt.startswith('nyquist'):
        return 'eis'
    if pt.startswith('ecsa'):
        return 'ecsa'
    if pt.startswith('ocv'):
        return 'ocv'
    if pt.startswith('polcurve'):
        return 'polcurve'
    if pt.startswith('durability'):
        return 'durability'
    if pt.startswith('clr') or pt.startswith('coth'):
        return 'CLR'
    if pt in ('losses_vs_cycle', 'j_vs_cycle', 'model_fit', 'ir_correction'):
        return 'polcurve'
    # Fallback: use the plot_type itself as the folder name (sanitized)
    safe = ''.join(c if c.isalnum() or c in '-_' else '_' for c in pt)
    return safe or 'other'


# ═══════════════════════════════════════════════════════════════════════
#  Activation (December 2026)
# ═══════════════════════════════════════════════════════════════════════
#
# Comparisons' Activation chart, compared from the stored figures: each
# break-in file's current density above and its cell voltage below (the twin
# axis the generic overlay leaves out), on one time axis in hours whatever unit
# each figure was stored in (activation_analysis._select_time_unit: hr, min or s
# by the file's length). A step its chart joined to its sample's earlier ones
# starts where the chart drew it (offset_h); every other starts at 0, and a
# chart that joined them sends a start for each. Colour is the run (a sample,
# in the chart's order), dash the step's as the chart dashes it (dash, the
# step's place among the chart's), else its place among the run's.
# Every stored point is drawn. Each legend entry carries its curve's j_max,
# V @ j_max and Duration as its readout gives them. Under a grouped legend (December
# 2026) the entries are under its headings, a run a shade of its group's colour where
# the chart colours by group. The workbook has a Curves sheet (a
# row per curve) and a Data sheet (each curve's hours, current density and
# voltage, every stored point).
_ACT_HOURS = {'hr': 1.0, 'h': 1.0, 'min': 1 / 60, 's': 1 / 3600}
_ACT_DASHES = ['-', (0, (6, 3)), (0, (2, 3)), (0, (9, 3, 2, 3)), (0, (1, 3)), (0, (12, 4)), (0, (4, 2, 1, 2))]   # CMP_DASH


def _act_hours_per(xlabel):
    """Hours per unit of a stored activation figure's time axis, from its label ('Time (min)'), or None."""
    m = re.search(r'\((hr|h|min|s)\)\s*$', str(xlabel or '').strip())
    return _ACT_HOURS[m.group(1)] if m else None


def _act_read(sidecar):
    """A stored activation figure as {'t': hours, 'j': A/cm², 'tv': hours, 'v': V, 'unit': stored time unit,
    'values': its readout}, or None when it has no current density or no time unit to read."""
    axes = (sidecar.get('data') or {}).get('axes') or []
    main = next((a for a in axes if not a.get('is_twin')
                 and str(a.get('ylabel') or '').lower().startswith('current density')), None)
    if main is None:
        return None
    per = _act_hours_per(main.get('xlabel'))
    jl = next((ln for ln in main.get('lines') or [] if ln.get('x')), None)
    if per is None or jl is None:
        return None
    twin = next((a for a in axes if a.get('is_twin')
                 and str(a.get('ylabel') or '').lower().startswith('voltage')), None)
    vl = next((ln for ln in (twin or {}).get('lines') or [] if ln.get('x')), None)
    n = min(len(jl['x']), len(jl.get('y') or []))
    out = {'t': [float(x) * per for x in jl['x'][:n]], 'j': [float(y) for y in jl['y'][:n]],
           'tv': [], 'v': [], 'unit': re.search(r'\((\w+)\)\s*$', str(main.get('xlabel')).strip()).group(1),
           'values': {}}
    if vl is not None:
        m = min(len(vl['x']), len(vl.get('y') or []))
        out['tv'] = [float(x) * per for x in vl['x'][:m]]
        out['v'] = [float(y) for y in vl['y'][:m]]
    for txt in main.get('texts') or []:
        out['values'].update(_parse_metrics_from_text(txt.get('text', '')))
    return out


def _act_value(values, key):
    """A readout's number, its unit left off ('479.0 min' is 479.0), or None."""
    m = re.match(r'^\s*([-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)', str(values.get(key, '')))
    return float(m.group(1)) if m else None


def _compare_activation(items, output_dir, params):
    """Comparisons' Activation chart compared from the stored figures: a figure of two panels and its workbook."""
    plot_type = 'activation'
    fname_suffix = params.get('_filename_suffix', '')
    image_format = params.get('image_format', 'png')
    user_title = params.get('title', '').strip()
    title = user_title if user_title and not user_title.startswith('Comparison (') else 'Activation Comparison'

    curves, skipped = [], []
    for it in items:
        got = _act_read(it['sidecar'])
        label = (it.get('label') or '').strip() or _build_clean_label(
            it.get('sample_name', '') or '', it.get('filename', ''), 'plot_type', it['sidecar'])
        if got is None:
            print(f"    ✗ {label}: no current density, or no time unit, in its stored figure")
            skipped.append(label)
            continue
        off = it.get('offset_h')
        given = isinstance(off, (int, float)) and not isinstance(off, bool) and math.isfinite(off) and off >= 0
        cond = _parse_full_conditions(it.get('filename', ''), it['sidecar'])
        sample = it.get('sample_name', '') or label
        curves.append(dict(got, label=label, sample=sample, offset=float(off) if given else 0.0, joined=given,
                           run=it.get('run') or sample, dash_at=it.get('dash'), group=it.get('group'),
                           step=cond.pop('step', ''), cond=_format_conditions_subtitle(cond, _flows_of(it.get('filename', '')))))
    if not curves:
        raise RuntimeError('No activation figure here has a current density to draw.')

    # Colour by run, in the order the chart lists them; dash as the chart dashes the step, else its place among its
    # run's.
    samples, places = [], {}
    for c in curves:
        if c['run'] not in samples:
            samples.append(c['run'])
        c['colour'] = f'C{samples.index(c["run"]) % 10}'
        d = c['dash_at']
        at = d if isinstance(d, int) and not isinstance(d, bool) and d >= 0 else places.get(c['run'], 0)
        c['dash'] = _ACT_DASHES[at % len(_ACT_DASHES)]
        places[c['run']] = places.get(c['run'], 0) + 1
    joined = any(c['joined'] for c in curves)
    groups = legend_groups(curves)
    for g, at in groups:
        runs = list(dict.fromkeys(curves[i]['run'] for i in at))
        if g['hue'] is not None:
            for i in at:
                curves[i]['colour'] = group_shade(g['hue'], runs.index(curves[i]['run']), len(runs))

    sub_dir = os.path.join(output_dir, _plot_type_to_subfolder(plot_type))
    os.makedirs(sub_dir, exist_ok=True)
    out_files = []
    print(f"    {len(curves)} curves (output → activation/):")
    for c in curves:
        print(f"      - {c['label']}" + (f" from {c['offset']:g} h" if c['offset'] else ''))

    def legend_text(c):
        # The curve's name, then its readout's values, as the chart's legend row gives them.
        jm, vm, du = (_act_value(c['values'], k) for k in ('j_max', 'V @ j_max', 'Duration'))
        bits = []
        if jm is not None:
            bits.append(f'j_max {jm:.4f} A/cm²' + (f' at {vm:.3f} V' if vm is not None else ''))
        if du is not None:
            bits.append(f'Duration {du:g} min')
        return c['label'] + ('   ' + ' · '.join(bits) if bits else '')

    if image_format and image_format != 'none':
        plot_path = os.path.join(sub_dir, f'{plot_type}{fname_suffix}.{image_format}')
        try:
            n, rows = len(curves), len(curves) + len(groups)
            fig = plt.figure(figsize=(10.5, 7.0 + 0.22 * rows))
            gs = fig.add_gridspec(4, 1, height_ratios=[2.1, 1.0, 0.1, 0.1 + 0.13 * rows], hspace=0.12,
                                  left=0.09, right=0.97, top=0.9, bottom=0.01)
            axj = fig.add_subplot(gs[0])
            axv = fig.add_subplot(gs[1], sharex=axj)
            axt = fig.add_subplot(gs[3])
            axt.axis('off')
            for c in curves:
                axj.plot([t + c['offset'] for t in c['t']], c['j'], color=c['colour'], ls=c['dash'], lw=1.1,
                         label=legend_text(c))
                if c['v']:
                    axv.plot([t + c['offset'] for t in c['tv']], c['v'], color=c['colour'], ls=c['dash'], lw=1.0)
            axj.set_ylabel('Current density (A/cm²)')
            axv.set_ylabel('Cell voltage (V)')
            axv.set_xlabel('Time from the first step’s start (h)' if joined else 'Time from the file’s start (h)')
            for a in (axj, axv):
                a.grid(True, alpha=0.3)
            plt.setp(axj.get_xticklabels(), visible=False)
            fig.suptitle(title, fontsize=15, fontweight='bold', y=0.975)
            fig.text(0.5, 0.935, f"{len(samples)} sample{'' if len(samples) == 1 else 's'} · {n} curve{'' if n == 1 else 's'} · "
                     + ('steps joined end to end' if joined else 'each from its file’s start') + ' · every point'
                     + (' · ' + group_word(curves).lower() if groups else ''),
                     ha='center', fontsize=10.5)
            how = dict(loc='upper center', ncol=1, fontsize=9, bbox_to_anchor=(0.5, 1.0), handlelength=3.2)
            if groups:
                lines = axj.get_lines()                      # a curve each, in their order
                headed_legend(axt, [e for g, at in groups for e in
                                    [heading(g), *((lines[i], legend_text(curves[i]), False) for i in at)]], **how)
            else:
                axt.legend(*axj.get_legend_handles_labels(), **how)
            fig.savefig(plot_path, dpi=150)
            plt.close(fig)
            out_files.append(os.path.relpath(plot_path, output_dir))
        except Exception as e:
            print(f"    ✗ Failed to render the activation comparison: {e}")
            import traceback; traceback.print_exc()

    try:
        xlsx_path = os.path.join(sub_dir, f'{plot_type}{fname_suffix}.xlsx')
        wb = Workbook()
        ws = wb.active
        ws.title = 'Curves'
        hdr_font, hdr_fill = Font(bold=True, color='FFFFFF'), PatternFill('solid', fgColor='1F4E79')
        heads = ['Curve', 'Sample', 'Step', 'Conditions', 'j_max (A/cm²)', 'V @ j_max (V)', 'Duration (min)',
                 'Starts at (h)', 'Stored time unit', 'Points']
        # Each curve's group as it shows, and what is stored for it unless the
        # sheet has that already (a step, conditions).
        by = groups[0][0]['by'] if groups else ''
        group_heads = {'name': 'Group', **({} if by in heads else {'stored': by})} if groups else {}
        heads[2:2] = group_heads.values()
        for ci, h in enumerate(heads, 1):
            cell = ws.cell(row=1, column=ci, value=h)
            cell.font, cell.fill = hdr_font, hdr_fill
            ws.column_dimensions[get_column_letter(ci)].width = 30 if h in ('Curve', 'Conditions') else 16
        for ri, c in enumerate(curves, 2):
            for ci, v in enumerate([c['label'], c['sample'], *(c['group'][k] for k in group_heads), c['step'], c['cond'],
                                    _act_value(c['values'], 'j_max'), _act_value(c['values'], 'V @ j_max'),
                                    _act_value(c['values'], 'Duration'), c['offset'], c['unit'], len(c['t'])], 1):
                _put(ws, ri, ci, v)
        if skipped:
            ws.cell(row=len(curves) + 3, column=1, value='Not drawn (no current density or time unit stored): '
                    + ', '.join(skipped))
        wd = wb.create_sheet('Data')
        for k, c in enumerate(curves):
            col = 1 + 3 * k
            wd.cell(row=1, column=col, value=c['label']).font = Font(bold=True)
            for i, h in enumerate(['Time (h)', 'Current density (A/cm²)', 'Cell voltage (V)']):
                cell = wd.cell(row=2, column=col + i, value=h)
                cell.font, cell.fill = hdr_font, hdr_fill
                wd.column_dimensions[get_column_letter(col + i)].width = 16
            same = c['tv'] == c['t']
            for i, (t, j) in enumerate(zip(c['t'], c['j'])):
                wd.cell(row=3 + i, column=col, value=t + c['offset'])
                wd.cell(row=3 + i, column=col + 1, value=j)
                if same and i < len(c['v']):
                    wd.cell(row=3 + i, column=col + 2, value=c['v'][i])
            if not same:
                # A voltage logged at other times than the current (never by the activation script) is its own
                # column of times.
                for i, (t, v) in enumerate(zip(c['tv'], c['v'])):
                    wd.cell(row=3 + len(c['t']) + 1 + i, column=col, value=t + c['offset'])
                    wd.cell(row=3 + len(c['t']) + 1 + i, column=col + 2, value=v)
        wb.save(xlsx_path)
        out_files.append(os.path.relpath(xlsx_path, output_dir))
    except Exception as e:
        print(f"    ✗ Failed to export the activation workbook: {e}")
        import traceback; traceback.print_exc()
    return out_files


COMPARISON_GENERATORS = {
    # Override generic for specific plot types here if needed.
    'activation': _compare_activation,
}


def run(input_dir, output_dir, params=None):
    p = params or {}
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    sources_raw = p.get('sources', '[]')
    if isinstance(sources_raw, str):
        try:
            sources = json.loads(sources_raw)
        except Exception as e:
            raise RuntimeError(f"Invalid sources JSON: {e}")
    else:
        sources = sources_raw

    if not sources:
        raise RuntimeError("No sources provided")

    # Grouping mode:
    #   'plot_type'             — group by plot_type only (default — all data combined)
    #   'plot_type_conditions'  — also split by parsed condition signature
    grouping_mode = p.get('grouping_mode', 'plot_type')
    # A Comparisons chart's Export compares one plot as well (min_group 1),
    # and so every type it holds; otherwise a type needs two plots to be
    # drawn.
    min_group = 1 if str(p.get('min_group', '')) == '1' else 2

    print(f"\n{'='*60}")
    print(f"  Plot Comparison")
    print(f"{'='*60}")
    print(f"  Total selected: {len(sources)}")
    print(f"  Grouping mode: {grouping_mode}")

    # Map: group_key → list of items
    # group_key is either plot_type or (plot_type, condition_sig)
    by_group = {}
    skipped = []
    for src in sources:
        label = src.get('label', src.get('job_id', '?'))
        filename = src.get('filename', '')
        output_dir_s = src.get('output_dir', '')

        sidecar_path = find_sidecar(output_dir_s, filename)
        if sidecar_path is None:
            print(f"  ✗ {label} ({filename}): no sidecar")
            skipped.append(f"{label}/{filename}")
            continue
        sidecar = load_sidecar(sidecar_path)
        if sidecar is None:
            skipped.append(f"{label}/{filename}")
            continue

        plot_type = sidecar.get('plot_type', 'unknown')
        if plot_type == 'fcdur_ecsa_vs_time':
            sidecar = _without_cleaning(sidecar)
            if not any(ax.get('lines') or ax.get('scatters') for ax in (sidecar.get('data') or {}).get('axes', [])):
                print(f"  ✗ {label} ({filename}): no ECSA CV, only the electrode cleaning's roughness factor")
                skipped.append(f"{label}/{filename} (no ECSA CV)")
                continue

        if grouping_mode == 'plot_type_conditions':
            cond_sig = _declared_signature(sidecar)
            if cond_sig is None:
                cond_sig = _parse_condition_signature(filename)
            group_key = (plot_type, cond_sig)
        else:
            group_key = (plot_type, '')

        by_group.setdefault(group_key, []).append({
            'label': label,
            'filename': filename,
            'sidecar': sidecar,
            'sample_name': src.get('sample_name', ''),
            # False leaves this sample's high–low bands out of the figure and
            # the workbook; anything else draws them as stored.
            'band': src.get('band') is not False,
            # Where an activation step starts when its chart joined its
            # sample's steps end to end, in hours; its dash on the chart; the
            # run it is of (December 2026).
            'offset_h': src.get('offset_h'),
            'dash': src.get('dash'),
            'run': src.get('output_dir', ''),
            # The heading it is under in the chart's legend, where that is
            # grouped (viewstore.legend_group, December 2026).
            'group': src.get('group') if isinstance(src.get('group'), dict) else None,
        })

    if not by_group and skipped and all(s.endswith('(no ECSA CV)') for s in skipped):
        raise RuntimeError(
            "Nothing to compare: these durability tests have no ECSA CV. Their ECSA plots hold only the "
            "electrode cleaning's roughness factor, which a comparison of ECSA leaves out."
            + f"\nSkipped: {', '.join(skipped)}")
    if not by_group:
        raise RuntimeError(
            "No comparable plot data found. Re-run source analyses with the "
            "latest scripts that write sidecar JSON files."
            + (f"\nSkipped: {', '.join(skipped)}" if skipped else "")
        )

    print(f"\n  Grouped:")
    for (ptype, csig), items in by_group.items():
        sig_part = f" [{csig}]" if csig else ""
        print(f"    {ptype}{sig_part}: {len(items)} items")

    all_output_files = []
    for (plot_type, cond_sig), items in by_group.items():
        if len(items) < min_group:
            sig_part = f" [{cond_sig}]" if cond_sig else ""
            print(f"\n  Skipping '{plot_type}{sig_part}': only {len(items)} item")
            continue
        gen = COMPARISON_GENERATORS.get(plot_type, _compare_generic)
        # Pass condition sig in params so output filenames include it
        gen_params = dict(p)
        if cond_sig:
            gen_params['_filename_suffix'] = f'_{cond_sig}'
            gen_params['_title_suffix'] = f' [{cond_sig}]'
        sig_part = f" [{cond_sig}]" if cond_sig else ""
        print(f"\n  Generating '{plot_type}{sig_part}' comparison...")
        try:
            out_files = gen(items, str(out), gen_params)
            all_output_files.extend(out_files)
        except Exception as e:
            print(f"    ✗ Generator failed: {e}")
            import traceback; traceback.print_exc()

    if not all_output_files:
        # Same Conditions can leave every group a single plot (two curves at
        # 80.3 and 95 degrees): say so, not that the sidecars may be bad. Not
        # where lone plots are drawn too (min_group 1): each was, and drew
        # nothing.
        if (min_group == 2 and grouping_mode == 'plot_type_conditions'
                and all(len(v) < 2 for v in by_group.values())):
            per_type = {}
            for (ptype, _sig), group in by_group.items():
                per_type[ptype] = per_type.get(ptype, 0) + len(group)
            if any(n >= 2 for n in per_type.values()):
                groups = ', '.join(f'{ptype} [{csig}]' if csig else ptype for ptype, csig in by_group)
                raise RuntimeError(
                    "Nothing to compare under Same Conditions: no two plots of one type share "
                    "their conditions (step letter, temperature, RH, pressure and gas flows, or "
                    f"what their scripts declared). Groups: {groups}. Compare All Together "
                    "overlays them anyway.")
        raise RuntimeError(
            "No comparison outputs generated. Check that "
            + ("≥2 plots of the same type were selected and their sidecars are valid."
               if min_group == 2 else "the selected plots' sidecars are valid."))

    # Collect all output files (recursively, since each plot type now goes
    # into its own subfolder for the portal UI grouping).
    output_files = [str(f.relative_to(out)) for f in out.rglob('*')
                    if f.is_file() and '_plot_data' not in f.parts]
    return {
        'status': 'success',
        'files_produced': output_files,
        'plot_types': sorted(set(k[0] for k in by_group.keys())),
    }
