"""
Generic plot sidecar writer + comparison helper.

This module enables the comparison feature for ANY plot in the portal
without per-plot code changes. Two patterns:

  1. **Save with sidecar:**

         from scripts.helpers.plot_compare import save_with_sidecar
         save_with_sidecar(fig, '/path/to/plot.png', plot_type='polcurve',
                           metadata={...})

     This both saves the figure AND writes a JSON sidecar containing the
     data extracted from each axis (lines, scatters, bars, scales, labels).

  2. **Auto-extract from existing fig.savefig calls:**

         Replace `fig.savefig(path, ...)` with
         `save_with_sidecar(fig, path, ...)` anywhere a sidecar is wanted.
         The plot_type defaults to the filename stem.

For the comparison side: `extract_axes_data(fig)` returns a list of axis
dicts that are JSON-safe and contain everything needed to overlay multiple
samples in a same-shape figure.
"""

import json
import os
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.collections import PathCollection
from matplotlib.patches import Rectangle


def _to_jsonable(obj):
    """Convert numpy / matplotlib types to JSON-safe values."""
    if obj is None:
        return None
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        v = float(obj)
        return None if np.isnan(v) or np.isinf(v) else v
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (str, int, float, bool)):
        if isinstance(obj, float) and (np.isnan(obj) or np.isinf(obj)):
            return None
        return obj
    return str(obj)


def _color_to_rgba(c):
    """Convert any matplotlib color to (r,g,b,a) tuple of floats."""
    try:
        from matplotlib.colors import to_rgba
        rgba = to_rgba(c)
        return [float(x) for x in rgba]
    except Exception:
        return [0.0, 0.0, 0.0, 1.0]


def extract_axes_data(fig):
    """
    Extract plot data from every axis in a figure.

    Returns a list of axis dicts:
        [{
          'index': 0,
          'rows': 1, 'cols': 4,  # subplot grid layout
          'subplot_pos': (1, 1),  # row, col within grid (1-indexed)
          'title': str,
          'xlabel': str, 'ylabel': str,
          'xscale': 'linear'|'log', 'yscale': 'linear'|'log',
          'xlim': [lo, hi], 'ylim': [lo, hi],
          'lines': [
            {'x': [...], 'y': [...], 'label': str,
             'color': [r,g,b,a], 'linestyle': str, 'linewidth': float,
             'marker': str, 'markersize': float, 'alpha': float}
          ],
          'scatters': [{'x': [...], 'y': [...], 'label': str,
                        'color': [...], 'sizes': [...], 'marker': str}],
          'bars': [{'x': [...], 'heights': [...], 'widths': [...],
                    'color': [...], 'label': str}],
          'axhlines': [{'y': float, 'color': [...], 'linestyle': str}],
          'axvlines': [{'x': float, 'color': [...], 'linestyle': str}],
          'has_twin': bool,
          'is_twin': bool,
        }]
    """
    axes = fig.get_axes()
    n_axes = len(axes)
    if n_axes == 0:
        return []

    # Detect subplot grid layout from the first axis
    try:
        gs = axes[0].get_gridspec()
        n_rows = gs.nrows
        n_cols = gs.ncols
    except Exception:
        n_rows = 1
        n_cols = n_axes

    # Identify twin axes (shared x/y)
    twin_pairs = {}
    for i, ax in enumerate(axes):
        for j, ax2 in enumerate(axes):
            if i >= j:
                continue
            try:
                if ax.get_shared_x_axes().joined(ax, ax2) and ax.bbox.bounds == ax2.bbox.bounds:
                    twin_pairs[j] = i  # ax2 is twin of ax
            except Exception:
                pass

    out = []
    for i, ax in enumerate(axes):
        try:
            ss = ax.get_subplotspec()
            row, col = ss.rowspan.start + 1, ss.colspan.start + 1
        except Exception:
            row, col = 1, i + 1

        ad = {
            'index': i,
            'rows': n_rows,
            'cols': n_cols,
            'subplot_pos': [row, col],
            'title': str(ax.get_title()) or None,
            'xlabel': str(ax.get_xlabel()) or None,
            'ylabel': str(ax.get_ylabel()) or None,
            'xscale': ax.get_xscale(),
            'yscale': ax.get_yscale(),
            'xlim': list(ax.get_xlim()),
            'ylim': list(ax.get_ylim()),
            'lines': [],
            'scatters': [],
            'bars': [],
            'axhlines': [],
            'axvlines': [],
            'is_twin': i in twin_pairs,
            'twin_of': twin_pairs.get(i),
            'has_legend': ax.get_legend() is not None,
        }

        # Lines (from ax.plot())
        for line in ax.get_lines():
            xd = line.get_xdata()
            yd = line.get_ydata()
            line_label = line.get_label() if not line.get_label().startswith('_') else None
            # Skip axhline/axvline disguised as lines (length 2 with constant val)
            try:
                if len(xd) == 2 and len(yd) == 2:
                    if yd[0] == yd[1] and xd[0] != xd[1]:
                        ad['axhlines'].append({
                            'y': float(yd[0]),
                            'color': _color_to_rgba(line.get_color()),
                            'linestyle': line.get_linestyle(),
                            'label': line_label,
                        })
                        continue
                    if xd[0] == xd[1] and yd[0] != yd[1]:
                        ad['axvlines'].append({
                            'x': float(xd[0]),
                            'color': _color_to_rgba(line.get_color()),
                            'linestyle': line.get_linestyle(),
                            'label': line_label,
                        })
                        continue
            except Exception:
                pass

            ad['lines'].append({
                'x': _to_jsonable(np.asarray(xd)),
                'y': _to_jsonable(np.asarray(yd)),
                'label': line_label,
                'color': _color_to_rgba(line.get_color()),
                'linestyle': line.get_linestyle(),
                'linewidth': float(line.get_linewidth()),
                'marker': str(line.get_marker()),
                'markersize': float(line.get_markersize()),
                'alpha': float(line.get_alpha()) if line.get_alpha() is not None else 1.0,
            })

        # Scatter plots
        for coll in ax.collections:
            if isinstance(coll, PathCollection):
                offsets = coll.get_offsets()
                if offsets is not None and len(offsets) > 0:
                    arr = np.asarray(offsets)
                    if arr.ndim == 2 and arr.shape[1] == 2:
                        x = arr[:, 0]
                        y = arr[:, 1]
                        sizes = coll.get_sizes()
                        ad['scatters'].append({
                            'x': _to_jsonable(x),
                            'y': _to_jsonable(y),
                            'sizes': _to_jsonable(sizes),
                            'label': coll.get_label() if coll.get_label() and
                                     not coll.get_label().startswith('_') else None,
                        })

        # Bars / patches
        bar_xs, bar_heights, bar_widths, bar_colors = [], [], [], []
        for patch in ax.patches:
            if isinstance(patch, Rectangle):
                x = patch.get_x() + patch.get_width() / 2
                bar_xs.append(float(x))
                bar_heights.append(float(patch.get_height()))
                bar_widths.append(float(patch.get_width()))
                bar_colors.append(_color_to_rgba(patch.get_facecolor()))
        if bar_xs:
            ad['bars'].append({
                'x': bar_xs,
                'heights': bar_heights,
                'widths': bar_widths,
                'color': bar_colors,
            })

        # Text annotations (e.g. "OCV = 0.95V" boxes inside plots)
        ad['texts'] = []
        for txt in ax.texts:
            try:
                text_str = txt.get_text()
                if not text_str or not text_str.strip():
                    continue
                pos = txt.get_position()
                # transform may be 'data', 'axes' (axes fraction), 'figure'
                trans = txt.get_transform()
                # Determine if axes-fraction coords (most common for
                # readout boxes via transform=ax.transAxes)
                is_axes_frac = (trans == ax.transAxes)
                ad['texts'].append({
                    'text': text_str,
                    'x': float(pos[0]),
                    'y': float(pos[1]),
                    'in_axes_fraction': bool(is_axes_frac),
                    'ha': txt.get_ha(),
                    'va': txt.get_va(),
                    'fontsize': float(txt.get_fontsize()) if txt.get_fontsize() else 9.0,
                })
            except Exception:
                pass

        out.append(ad)

    return out


def save_with_sidecar(fig, save_path, plot_type=None, metadata=None,
                      sidecar_subdir='_plot_data', **savefig_kwargs):
    """
    Save a matplotlib figure AND write a sidecar JSON with extracted plot data.

    Drop-in replacement for fig.savefig() — same args plus optional
    plot_type and metadata dicts.

    plot_type defaults to the filename stem (e.g. 'polcurve' for 'polcurve.png').
    """
    if not save_path:
        return
    # Save the figure first
    if 'bbox_inches' not in savefig_kwargs:
        savefig_kwargs['bbox_inches'] = 'tight'
    fig.savefig(save_path, **savefig_kwargs)

    # Determine plot_type
    if plot_type is None:
        plot_type = os.path.splitext(os.path.basename(save_path))[0]

    # Extract axis data
    try:
        axes_data = extract_axes_data(fig)
    except Exception as e:
        print(f"  Warning: failed to extract axes data for sidecar: {e}")
        axes_data = []

    # Capture suptitle if present
    sup = None
    try:
        if fig._suptitle is not None:
            sup = fig._suptitle.get_text()
    except Exception:
        pass

    payload = {
        'plot_type': plot_type,
        'data': {
            'axes': axes_data,
            'figsize': list(fig.get_size_inches()),
            'suptitle': sup,
        },
        'metadata': _to_jsonable(metadata or {}),
    }

    # Write sidecar to subdirectory
    plot_dir = os.path.dirname(save_path)
    plot_name = os.path.splitext(os.path.basename(save_path))[0]
    sidecar_dir = os.path.join(plot_dir, sidecar_subdir)
    os.makedirs(sidecar_dir, exist_ok=True)
    sidecar_path = os.path.join(sidecar_dir, f'{plot_name}.json')

    try:
        with open(sidecar_path, 'w') as f:
            json.dump(payload, f, indent=2, allow_nan=False, default=str)
    except Exception as e:
        print(f"  Warning: failed to write sidecar JSON {sidecar_path}: {e}")


# ═══════════════════════════════════════════════════════════════════
#  Generic comparison renderer
# ═══════════════════════════════════════════════════════════════════

def find_sidecar(output_dir, filename):
    """Locate sidecar JSON for a saved plot.

    Handles filenames containing subfolder paths
    (e.g. 'polcurve/foo.png' → 'output_dir/polcurve/_plot_data/foo.json').
    """
    p = Path(output_dir)
    if not p.exists():
        return None
    fn_path = Path(filename)
    parent = fn_path.parent
    base = fn_path.stem
    if str(parent) != '.':
        candidate = p / parent / '_plot_data' / f'{base}.json'
        if candidate.exists():
            return candidate
    candidate = p / '_plot_data' / f'{base}.json'
    if candidate.exists():
        return candidate
    for cand in p.rglob(f'{base}.json'):
        if '_plot_data' in cand.parts:
            return cand
    return None


def load_sidecar(sidecar_path):
    try:
        with open(sidecar_path, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"  ✗ Failed to load sidecar {sidecar_path}: {e}")
        return None


# ── High–low bands ──────────────────────────────────────────────────
# A plot can shade a band around a line, from each bin's lowest to its highest
# sample (the FC Durability OCV plot does). The sidecar keeps lines and
# scatters but not fills, so such a plot also draws the band's two edges,
# labelled BAND_LOW and BAND_HIGH. The redraw pairs each low with a high of the
# same x and shades between them in the sample's colour. An item with
# 'band': False leaves its bands out, edges included.
BAND_LOW, BAND_HIGH = 'bin low', 'bin high'
BAND_ALPHA = 0.2


def is_band_edge(trace):
    """True for a stored line or scatter that is one edge of a band."""
    return trace.get('label') in (BAND_LOW, BAND_HIGH)


def band_pairs(traces):
    """The bands among stored traces: ([(low, high)], unpaired edges).

    A low pairs with the first high not yet taken whose x is identical to its
    own, point for point; a band whose edges disagree in x has no shape to
    shade, so its edges come back unpaired.
    """
    lows = [t for t in traces if t.get('label') == BAND_LOW]
    highs = [t for t in traces if t.get('label') == BAND_HIGH]
    pairs, taken = [], set()
    for lo in lows:
        x = lo.get('x') or []
        if len(lo.get('y') or []) != len(x):
            continue
        for j, hi in enumerate(highs):
            if (j not in taken and x and hi.get('x') == x
                    and len(hi.get('y') or []) == len(x)):
                pairs.append((lo, hi))
                taken.add(j)
                break
    paired = {id(t) for pair in pairs for t in pair}
    return pairs, [t for t in lows + highs if id(t) not in paired]


def _floats(values):
    return np.array([np.nan if v is None else v for v in values], dtype=float)


def _axis_bands(ad):
    """band_pairs over one stored axis' lines and scatters."""
    return band_pairs(list(ad.get('lines', [])) + list(ad.get('scatters', [])))


def _shades_band(item, n_axes):
    """True when an item's redraw shades a band on one of its first n_axes
    primary axes (the ones the overlay draws)."""
    if item.get('band') is False:
        return False
    axes = [a for a in item['sidecar'].get('data', {}).get('axes', [])
            if not a.get('is_twin', False)][:n_axes]
    return any(_axis_bands(a)[0] for a in axes)


def _ref_line_keys(items, n_axes):
    """The labelled vertical lines a plot that keeps its lines' colours
    (`ref_colors`) draws, one legend key per label: from its first n_axes
    primary axes, of the first sample, which the reference lines come from."""
    if not items or not items[0].get('ref_colors'):
        return []
    axes = [a for a in items[0]['sidecar'].get('data', {}).get('axes', [])
            if not a.get('is_twin', False)][:n_axes]
    out, seen = [], set()
    for a in axes:
        for vl in a.get('axvlines', []):
            label = vl.get('label')
            if not label or str(label).startswith('_') or not vl.get('color') or label in seen:
                continue
            seen.add(label)
            out.append(vl)
    return out


def _draw_bands(ax, pairs, loose, scatters, color):
    """Shade an axis' bands, and draw their edges faintly over the shading,
    as the source plot does. Both go under everything else the redraw draws:
    its scatters (markers such as settled values) sit at zorder 1, lines at 2."""
    for lo, hi in pairs:
        ax.fill_between(_floats(lo['x']), _floats(lo['y']), _floats(hi['y']),
                        color=color, alpha=BAND_ALPHA, lw=0, zorder=0.8)
    as_points = {id(sc) for sc in scatters}
    for edge in [t for pair in pairs for t in pair] + loose:
        if id(edge) in as_points:
            ax.scatter(_floats(edge['x']), _floats(edge['y']), color=color, s=10,
                       alpha=0.3, lw=0, zorder=0.9)
            continue
        marker = edge.get('marker')
        ax.plot(_floats(edge['x']), _floats(edge['y']), color=color, linestyle='-',
                linewidth=edge.get('linewidth', 0.4), alpha=edge.get('alpha', 0.3),
                marker=None if marker in (None, 'None', 'none', '') else marker,
                markersize=edge.get('markersize', 3), zorder=0.9)


# ── Groups ──────────────────────────────────────────────────────────
# A Comparisons chart whose legend is grouped says of each curve which heading
# it is under (an item's 'group', viewstore.legend_group; December 2026). The
# figure's legend has the same headings over the same curves, and where the
# chart colours by group so does the figure: a heading's colour is its place
# in the page's palette (CMP_PAL), its curves shades of it from dark to light.
# Each colour is given dark, its own and light: the page's on its light surface
# (GRP_SHADES), as the figure is on white.
GROUP_SHADES = [('#05476d', '#0683c6', '#339ce1'), ('#700214', '#bf3d43', '#da5c5d'),
                ('#004e23', '#089149', '#0fab57'), ('#553e04', '#9c750e', '#bc8d06'),
                ('#4d1775', '#8b4ec2', '#a36bda'), ('#2b4300', '#588200', '#6c9e01'),
                ('#064852', '#0c889a', '#15a3b9'), ('#633000', '#b55f05', '#d6751e')]


def group_shade(hue, i=0, n=1):
    """The i-th of n shades of a group's colour, evenly from its darkest to its
    lightest; one alone is the colour itself, as its heading has it."""
    from matplotlib.colors import LinearSegmentedColormap, to_rgba
    dark, own, light = GROUP_SHADES[hue % len(GROUP_SHADES)]
    if n < 2:
        return to_rgba(own)
    return LinearSegmentedColormap.from_list('group', [dark, light])(i / (n - 1))


def legend_groups(items):
    """The items under their headings: [(group, [their places in items])], in
    the order the headings first come. [] where not every item has one."""
    out = {}
    for i, item in enumerate(items):
        g = item.get('group')
        if not g:
            return []
        out.setdefault((g['place'], g['by'], g['stored'], g['name']), (g, []))[1].append(i)
    return list(out.values())


def group_word(items):
    """What the items are grouped by, in a line: "Grouped by test stand"; ''
    for no groups."""
    groups = legend_groups(items)
    if not groups:
        return ''
    by = groups[0][0]['by']
    return 'Grouped by ' + ('who analysed it' if by == 'Analysed by' else by[:1].lower() + by[1:])


def heading(group):
    """A group's heading as an entry of headed_legend: a patch of its colour,
    where it has one, and its name."""
    from matplotlib.patches import Patch
    return None if group['hue'] is None else Patch(facecolor=group_shade(group['hue'])), group['name'], True


def headed_legend(owner, entries, **how):
    """A legend on a figure or an axes with headings among its entries, each
    (its mark or None, its words, whether it is a heading). The words are set
    once the legend is made: given with it, an entry whose words begin with an
    underscore is left out, and a heading typed with two dollar signs is read
    as maths."""
    from matplotlib.lines import Line2D
    legend = owner.legend([Line2D([], [], linestyle='none') if mark is None else mark for mark, _words, _head in entries],
                          ['x'] * len(entries), **how)
    for text, (_mark, words, head) in zip(legend.get_texts(), entries):
        if head:
            text.set_fontweight('bold')
            text.set_parse_math(False)
        text.set_text(words)
    return legend


def _legend_columns(blocks, most):
    """Blocks of legend entries in at most `most` columns, no block split, in
    order down each column, as level as that allows: [[entries]], every column
    filled to the same length with None."""
    tall = max(len(b) for b in blocks)
    while True:
        cols = [[]]
        for b in blocks:
            if cols[-1] and len(cols[-1]) + len(b) > tall:
                cols.append([])
            cols[-1] += b
        if len(cols) <= most:
            tall = max(len(c) for c in cols)
            return [c + [None] * (tall - len(c)) for c in cols]
        tall += 1


# Height of one line of the readout box under a comparison, in inches: 7-pt
# monospace at the default 1.2 line spacing is 8.4 pt, about 0.117 in. Sized
# at 0.10 in, a tall readout (two FC Durability samples, about 22 lines) ran
# into the legend below it.
READOUT_LINE_IN = 0.12


def render_overlay_comparison(items, save_path=None, title=None,
                               subtitle=None, sample_label_in_legend=True):
    """
    Generic comparison renderer that overlays N samples' axis data on a
    same-shape figure.

    items : list of {'label': str, 'sidecar': dict, 'band': bool (optional),
                     'group': dict (optional)}
            — a sample's high–low bands are shaded unless its 'band' is False;
            items that all have a 'group' are under their headings in the
            legend, in its colour where it has one (legend_groups)
    title : str — main figure title (rendered as suptitle)
    subtitle : str | None — optional secondary title (smaller, below main)
    """
    if not items:
        return None

    # Use first sample as the layout reference
    ref = items[0]['sidecar'].get('data', {})
    ref_axes = ref.get('axes', [])
    if not ref_axes:
        print("  No axes data in reference sidecar")
        return None

    # Filter out twin axes (they share position with their parent)
    primary_axes = [a for a in ref_axes if not a.get('is_twin', False)]

    # Filter out axes with no plot data (e.g. colorbars, empty placeholders)
    def _has_data(a):
        return (len(a.get('lines', [])) > 0 or
                len(a.get('scatters', [])) > 0 or
                len(a.get('bars', [])) > 0)
    primary_axes = [a for a in primary_axes if _has_data(a)]

    if not primary_axes:
        print("  No axes with data in reference sidecar")
        return None

    n_primary = len(primary_axes)

    # Compute actual layout from filtered axes positions
    rows_used = sorted(set(a.get('subplot_pos', [1, 1])[0] for a in primary_axes))
    cols_used = sorted(set(a.get('subplot_pos', [1, 1])[1] for a in primary_axes))
    n_rows_eff = len(rows_used)
    n_cols_eff = len(cols_used)
    # Fallback: if all in same row use 1 × n
    if n_rows_eff == 1 and n_cols_eff == 1 and n_primary > 1:
        n_cols_eff = n_primary
    figsize = ref.get('figsize', [4 * n_cols_eff, 4 * n_rows_eff])
    # Cap figsize to reasonable bounds
    figsize = [min(figsize[0], 5 * n_cols_eff + 2),
               min(figsize[1], 5 * n_rows_eff + 1)]

    # Pre-scan items: count max readout lines per axis to size figure
    # and pre-compute legend rows so we can grow the figure to accommodate
    n_samples = len(items)
    # A shaded band gets one key in the legend, after the samples.
    shaded = any(_shades_band(item, n_primary) for item in items)
    # A plot that keeps its lines' colours names its labelled lines too.
    ref_keys = _ref_line_keys(items, n_primary)
    n_entries = n_samples + (1 if shaded else 0) + len(ref_keys)
    groups = legend_groups(items)
    max_label_len = max([len(item['label']) for item in items]
                        + [len(str(vl['label'])) for vl in ref_keys]
                        + [len(g['name']) for g, _at in groups])
    # At most 4 columns, fewer if names are long
    if max_label_len > 30:
        ncol = 1
    elif max_label_len > 18:
        ncol = min(2, n_entries)
    else:
        ncol = min(4, n_entries)
    n_legend_rows = (n_entries + ncol - 1) // ncol
    # Under headings: each group's entries together in one column, its heading
    # over them, then what the figure adds of its own.
    columns = None
    if groups:
        own = [('own', k) for k in range(n_entries - n_samples)]
        columns = _legend_columns([[('group', g)] + [('item', i) for i in at] for g, at in groups]
                                  + ([own] if own else []), ncol)
        ncol, n_legend_rows = len(columns), len(columns[0]) + 1       # and the legend's own title

    # Estimate max readout lines across all axes
    max_readout_lines = 0
    for ai_check, ad in enumerate(primary_axes):
        per_axis_total = 0
        for item in items:
            s_axes = [a for a in item['sidecar'].get('data', {}).get('axes', [])
                      if not a.get('is_twin')]
            if ai_check >= len(s_axes):
                continue
            s_ax_check = s_axes[ai_check]
            sample_n_lines = 0
            for t in s_ax_check.get('texts', []):
                txt_str = t.get('text', '').strip()
                if txt_str:
                    sample_n_lines += len(txt_str.split('\n'))
            for ref_line in s_ax_check.get('axhlines', []) + s_ax_check.get('axvlines', []):
                lbl = (ref_line.get('label') or '').strip()
                if lbl and '=' in lbl:
                    sample_n_lines += 1
            if sample_n_lines > 0:
                # +1 for sample header line
                per_axis_total += 1 + sample_n_lines
        if per_axis_total > max_readout_lines:
            max_readout_lines = per_axis_total

    # Grow figure height to accommodate title/subtitle above + readouts + legend below.
    # Title ~ 0.35in, subtitle ~ 0.25in (when present).
    title_in = 0.35 if title else 0
    subtitle_in = 0.25 if subtitle else 0
    top_extra = title_in + subtitle_in + (0.10 if (title or subtitle) else 0)
    bottom_extra = (max_readout_lines * READOUT_LINE_IN + n_legend_rows * 0.22 + 0.3)
    figsize = [figsize[0], figsize[1] + top_extra + bottom_extra]

    fig, axes = plt.subplots(n_rows_eff, n_cols_eff, figsize=tuple(figsize),
                             squeeze=False)

    # Map original (row, col) → (new_row, new_col) based on used positions
    row_map = {orig: new for new, orig in enumerate(rows_used)}
    col_map = {orig: new for new, orig in enumerate(cols_used)}

    flat_axes = []
    for ax_data in primary_axes:
        row, col = ax_data.get('subplot_pos', [1, 1])
        new_r = row_map[row]
        new_c = col_map[col]
        flat_axes.append(axes[new_r, new_c])

    # Hide unused subplot slots
    used = set()
    for a in primary_axes:
        row, col = a.get('subplot_pos', [1, 1])
        used.add((row_map[row], col_map[col]))
    for r in range(n_rows_eff):
        for c in range(n_cols_eff):
            if (r, c) not in used:
                axes[r, c].axis('off')

    # Distinct color per sample
    cmap = plt.get_cmap('tab10')
    sample_colors = [cmap(i % 10) for i in range(len(items))]
    for g, at in groups:
        if g['hue'] is not None:
            for k, i in enumerate(at):
                sample_colors[i] = group_shade(g['hue'], k, len(at))

    # Overlay each sample's primary axes
    for sample_idx, item in enumerate(items):
        s_label = item['label']
        s_sidecar = item['sidecar'].get('data', {})
        s_axes = [a for a in s_sidecar.get('axes', []) if not a.get('is_twin', False)]

        # Match s_axes to primary_axes by index
        for ai, ax_target in enumerate(flat_axes):
            if ai >= len(s_axes):
                continue
            s_ad = s_axes[ai]
            color = sample_colors[sample_idx]

            # A band's edges are drawn as its shading, not styled as series,
            # and a line a band surrounds (one with the band's x) is drawn
            # solid at its own alpha, band shown or not: dashed or faded, it
            # breaks up across the shading.
            pairs, loose = _axis_bands(s_ad)
            if item.get('band') is not False:
                _draw_bands(ax_target, pairs, loose, s_ad.get('scatters', []), color)
            band_x = [lo['x'] for lo, _ in pairs]
            for ln in s_ad.get('lines', []):
                if not is_band_edge(ln) and ln.get('x') in band_x:
                    marker = ln.get('marker')
                    ax_target.plot(_floats(ln['x']), _floats(ln['y']), color=color,
                                   linestyle='-', linewidth=ln.get('linewidth', 1.5) * 0.9,
                                   marker=None if marker in (None, 'None', 'none', '') else marker,
                                   markersize=ln.get('markersize', 5),
                                   alpha=ln.get('alpha', 1.0))
            visible_lines = [ln for ln in s_ad.get('lines', [])
                             if not is_band_edge(ln) and ln.get('x') not in band_x]

            # Detect if axis has many lines of same kind (e.g. cycles overlay).
            # If >5 unlabeled lines, treat as "many cycles" — show one label
            # per sample for the first line only, draw all in same color/style.
            many_lines = len(visible_lines) > 5

            for li, ln in enumerate(visible_lines):
                if many_lines:
                    # Only label first line, no style variation
                    label = s_label if (ai == 0 and li == 0) else None
                    ls = ln.get('linestyle', '-')
                    if ls in ('None', 'none', ''):
                        ls = '-'
                    alpha = 0.4 if li > 0 else 0.9  # de-emphasize secondary lines
                else:
                    line_styles = ['-', '--', '-.', ':']
                    ls = line_styles[li % len(line_styles)] if len(visible_lines) > 1 else '-'
                    if ai == 0 and li == 0:
                        label = s_label
                    elif ai == 0 and len(visible_lines) > 1:
                        orig = ln.get('label') or f'series {li+1}'
                        if orig and not orig.startswith('_'):
                            label = f'{s_label} ({orig})'
                        else:
                            label = None
                    else:
                        label = None
                    alpha = ln.get('alpha', 1.0)

                marker = ln.get('marker', 'None')
                if marker in ('None', 'none', None, ''):
                    marker = None

                ax_target.plot(
                    ln['x'], ln['y'],
                    color=color,
                    linestyle=ls,
                    linewidth=ln.get('linewidth', 1.5) * 0.9,
                    marker=marker,
                    markersize=ln.get('markersize', 5),
                    alpha=alpha,
                    label=label,
                )

            # Scatters
            plain = [sc for sc in s_ad.get('scatters', []) if not is_band_edge(sc)]
            for sci, sc in enumerate(plain):
                ax_target.scatter(sc['x'], sc['y'], color=color,
                                  s=20, alpha=0.7,
                                  label=s_label if (ai == 0 and sci == 0
                                                     and not visible_lines) else None)

            # Bars: side-by-side grouping
            n_samples = len(items)
            for bi, br in enumerate(s_ad.get('bars', [])):
                xs = np.array(br.get('x', []), dtype=float)
                heights = np.array(br.get('heights', []))
                widths = np.array(br.get('widths', []))
                if len(xs) == 0:
                    continue
                w = widths.mean() if len(widths) else 0.8
                offset = (sample_idx - (n_samples - 1) / 2) * (w / n_samples)
                ax_target.bar(xs + offset, heights, width=w / n_samples,
                              color=color, alpha=0.8,
                              label=s_label if (ai == 0 and bi == 0
                                                and not visible_lines) else None)

            # Reference lines (only from first sample to avoid duplicates)
            if sample_idx == 0:
                for hl in s_ad.get('axhlines', []):
                    ax_target.axhline(hl['y'], color='gray',
                                       linestyle=hl.get('linestyle', '--'),
                                       linewidth=0.8, alpha=0.5)
                for vl in s_ad.get('axvlines', []):
                    # A plot whose vertical lines mean something by their
                    # colour -- an FC Durability test's death, later deaths
                    # and dismissed deaths -- keeps it (`ref_colors`).
                    own = item.get('ref_colors') and vl.get('color')
                    ax_target.axvline(vl['x'], color=tuple(vl['color']) if own else 'gray',
                                       linestyle=vl.get('linestyle', '--'),
                                       linewidth=1.3 if own else 0.8,
                                       alpha=0.9 if own else 0.5)

    # Apply axis labels/titles/scales from reference
    for ai, ax_target in enumerate(flat_axes):
        if ai >= len(primary_axes):
            continue
        ad = primary_axes[ai]
        if ad.get('xlabel'):
            ax_target.set_xlabel(ad['xlabel'], fontsize=11)
        if ad.get('ylabel'):
            ax_target.set_ylabel(ad['ylabel'], fontsize=11)
        if ad.get('title'):
            ax_target.set_title(ad['title'], fontsize=11)
        try:
            if ad.get('xscale') == 'log':
                ax_target.set_xscale('log')
            if ad.get('yscale') == 'log':
                ax_target.set_yscale('log')
        except Exception:
            pass
        ax_target.grid(True, alpha=0.3)
        # Note: per-axis legend deliberately not shown - we use a single
        # figure-level legend at the bottom (added after the loop) to avoid
        # long sample names shrinking the plot area.

        # Collect readouts per axis: from text annotations AND from
        # axhline/axvline labels (e.g. EIS uses 'HFR = 0.05 Ω' as a vline label)
        per_sample_texts = []  # [(sample_label, [text strings])]
        for sample_idx, item in enumerate(items):
            s_label = item['label']
            s_ax_list = [a for a in item['sidecar'].get('data', {}).get('axes', [])
                         if not a.get('is_twin')]
            if ai >= len(s_ax_list):
                continue
            s_ax = s_ax_list[ai]
            sample_lines = []
            # 1. Text box annotations (most common)
            for t in s_ax.get('texts', []):
                txt_str = t.get('text', '').strip()
                if txt_str:
                    sample_lines.append(txt_str)
            # 2. axhline/axvline labels containing '=' (e.g. HFR markers)
            for ref_line in s_ax.get('axhlines', []) + s_ax.get('axvlines', []):
                lbl = (ref_line.get('label') or '').strip()
                if lbl and '=' in lbl:
                    sample_lines.append(lbl)
            if sample_lines:
                per_sample_texts.append((s_label, sample_lines))

        # Stash per-axis readouts for rendering after layout is finalized
        if per_sample_texts:
            if not hasattr(fig, '_axis_readouts'):
                fig._axis_readouts = {}
            fig._axis_readouts[ai] = per_sample_texts

    # (Title and subtitle are rendered later via fig.text after layout
    # is finalized, so they can be precisely positioned without overlapping.)

    # Figure-level legend at the bottom: one entry per sample with its color.
    # Single legend keeps long sample names from shrinking the plot area.
    from matplotlib.lines import Line2D
    legend_handles = [
        Line2D([0], [0], color=sample_colors[i], lw=2.5,
               marker='o', markersize=6,
               label=item['label'])
        for i, item in enumerate(items)
    ]
    if shaded:
        # One neutral key for the bands, which take each sample's colour.
        from matplotlib.patches import Patch
        legend_handles.append(Patch(facecolor='0.6', alpha=0.35, edgecolor='0.6',
                                    lw=0.4, label='high–low of each bin'))
    for vl in ref_keys:
        legend_handles.append(Line2D([0], [0], color=tuple(vl['color']),
                                     linestyle=vl.get('linestyle', '--'), lw=1.3,
                                     label=str(vl['label'])))
    # Its columns were laid out above, before the figure was sized (ncol,
    # n_legend_rows).

    # Compute readout box height needs (approx 0.025 fig fraction per line, per axis)
    readouts = getattr(fig, '_axis_readouts', {})
    max_readout_lines = 0
    if readouts:
        for ai, per_sample_texts in readouts.items():
            n_lines = sum(1 + sum(len(ln.split('\n')) for ln in lines)
                          for _, lines in per_sample_texts)
            if n_lines > max_readout_lines:
                max_readout_lines = n_lines

    plt.tight_layout()
    # Reserve bottom space for x-labels + readouts + legend.
    # Heights are in figure-fraction (0-1). Convert from inches:
    #   1 figure fraction = figsize[1] inches
    fig_h_in = figsize[1]
    xlabel_in = 0.5  # x-label area
    readout_in = max_readout_lines * READOUT_LINE_IN + (0.15 if max_readout_lines else 0)
    legend_in = n_legend_rows * 0.22 + 0.10
    bottom_margin = (xlabel_in + readout_in + legend_in + 0.15) / fig_h_in
    # A group is never split over two columns, so a legend with headings can be
    # tall: it is given all it takes, as the figure was sized for it.
    bottom_margin = min(0.9 if groups else 0.6, max(0.10, bottom_margin))

    # Reserve top margin for title + subtitle so they don't overlap chart area.
    title_in = 0.35 if title else 0
    subtitle_in = 0.30 if subtitle else 0
    top_padding_in = 0.10 if (title or subtitle) else 0
    top_margin_used = (title_in + subtitle_in + top_padding_in) / fig_h_in
    top_margin = max(0.05, min(0.25, top_margin_used))
    fig.subplots_adjust(bottom=bottom_margin, top=1.0 - top_margin)

    # Render title + optional subtitle as fig.text (more position control than suptitle).
    # Top of title at y=0.99, descending downwards.
    if title:
        title_y = 1.0 - (title_in * 0.5) / fig_h_in
        fig.text(0.5, title_y, title,
                 ha='center', va='center',
                 fontsize=14, fontweight='bold')
    if subtitle:
        subtitle_y = 1.0 - (title_in + subtitle_in * 0.5) / fig_h_in
        fig.text(0.5, subtitle_y, subtitle,
                 ha='center', va='center',
                 fontsize=11, color='#444', style='italic')

    # Render readouts below each axis. Position: below x-labels.
    readout_top_y = bottom_margin - (xlabel_in / fig_h_in)
    for ai, per_sample_texts in readouts.items():
        if ai >= len(flat_axes):
            continue
        ax_target = flat_axes[ai]
        bbox = ax_target.get_position()
        ax_x_center = (bbox.x0 + bbox.x1) / 2

        combined_lines = []
        for s_label, lines in per_sample_texts:
            combined_lines.append(f'━ {s_label} ━')
            for ln in lines:
                for sub in ln.split('\n'):
                    combined_lines.append(f'  {sub}')
        combined_text = '\n'.join(combined_lines)

        fig.text(
            ax_x_center, readout_top_y, combined_text,
            ha='center', va='top',
            fontsize=7,
            family='monospace',
            bbox=dict(boxstyle='round,pad=0.35',
                      fc='lightyellow', alpha=0.92, ec='#888'),
        )

    # Place legend at the very bottom
    how = dict(
        loc='lower center',
        ncol=ncol,
        fontsize=9,
        framealpha=0.95,
        bbox_to_anchor=(0.5, 0.005),
        frameon=True,
    )
    if columns:
        entry = {'group': heading,
                 'item': lambda i: (legend_handles[i], items[i]['label'], False),
                 'own': lambda k: (legend_handles[n_samples + k], legend_handles[n_samples + k].get_label(), False)}
        headed_legend(fig, [entry[e[0]](e[1]) if e else (None, '', False) for col in columns for e in col],
                      title=group_word(items), title_fontsize=9, alignment='left', **how)
    else:
        fig.legend(handles=legend_handles, **how)

    if save_path:
        fig.savefig(save_path, bbox_inches='tight', dpi=150)
        print(f"  Plot saved: {save_path}")
    return fig
