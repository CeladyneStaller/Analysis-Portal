"""Comparisons' grouped legend, on the server (December 22, 2026): what an export says of each curve's heading, and what
the comparison's figure, its workbook, Activation's and the custom plot's make of it.

The page's own side is test_page_grouping.js. Every name and number here is invented.
  1. A curve's heading as the page sends it: read (viewstore.legend_group) and staged with its curve.
  2. The headings themselves: which curves are under each, in what order, in how many columns, in what colours.
  3. A comparison's figure: its legend under bold headings, each curve in its group's colour; its workbook's Metrics.
  4. Activation's figure and its workbook's Curves.
  5. The custom plot's workbook.
  6. With no groups, each as it was before there were any.
  7. Breaks of the four files, each of which these checks must catch.

Run:  PYTHONPATH=. python scripts/helpers/test_grouping.py
"""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import types
import warnings
from pathlib import Path

os.environ.setdefault('MPLBACKEND', 'Agg')
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import matplotlib.figure as mfig                                            # noqa: E402
import matplotlib.pyplot as plt                                             # noqa: E402
from matplotlib.colors import to_hex                                        # noqa: E402
from openpyxl import load_workbook                                          # noqa: E402

from scripts.helpers import jsonbin                                         # noqa: E402
from scripts.helpers.record import encode_sidecars                          # noqa: E402

passed = failed = 0
breaking = False


def check(name, got, want):
    global passed, failed
    if got == want:
        passed += 1
        return
    if breaking:
        raise AssertionError(name)
    failed += 1
    print(f'  FAIL {name}\n       got:  {got!r}\n       want: {want!r}')


# ── the files checked, run as modules of their own so a break of one is the others' too ──
FILES = {'scripts.helpers.plot_compare': 'scripts/helpers/plot_compare.py', 'scripts.helpers.viewstore': 'scripts/helpers/viewstore.py',
         'scripts.helpers.xlsx_export': 'scripts/helpers/xlsx_export.py', 'scripts.compare_polcurves': 'scripts/compare_polcurves.py'}
SOURCES = {name: (ROOT / p).read_text() for name, p in FILES.items()}


def modules(broken='', old='', new=''):
    """The four, one of them with `old` for `new` in it."""
    was, out = {name: sys.modules.get(name) for name in FILES}, []
    try:
        for name, p in FILES.items():
            m = types.ModuleType(name)
            m.__file__ = str(ROOT / p)
            sys.modules[name] = m
            source = SOURCES[name].replace(old, new) if name == broken else SOURCES[name]
            exec(compile(source, m.__file__, 'exec'), m.__dict__)
            out.append(m)
    finally:
        for name, m in was.items():
            if m is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = m
    return out


# ── an invented store: four samples' polarization curves, and three's break-ins ──
def polcurve(text='OCV = 0.95 V'):
    return {'plot_type': 'polcurve', 'data': {'figsize': [6, 5], 'axes': [{
        'xlabel': 'Current density (A/cm²)', 'ylabel': 'Cell voltage (V)', 'texts': [{'text': text}] if text else [],
        'axhlines': [], 'axvlines': [], 'lines': [{'x': [0, 1, 2], 'y': [0.95, 0.7, 0.6], 'label': 'measured'}]}]}}


def breakin(j=1.5):
    t = [0.0, 30.0, 60.0]
    return {'plot_type': 'activation', 'data': {'axes': [
        {'is_twin': False, 'xlabel': 'Time (min)', 'ylabel': 'Current density (A/cm²)', 'lines': [{'x': t, 'y': [0.0, j / 2, j]}],
         'texts': [{'text': f'j_max = {j:.4f} A/cm²\nV @ j_max = 0.600 V\nDuration = 60.0 min'}]},
        {'is_twin': True, 'xlabel': '', 'ylabel': 'Voltage (V)', 'lines': [{'x': t, 'y': [0.9, 0.7, 0.6]}], 'texts': []}]}}


def hold():
    """A durability test's OCV plot: a trace with its bins' high–low band."""
    t = [0.0, 10.0, 20.0]
    return {'plot_type': 'fcdur_ocv_vs_time', 'data': {'axes': [{'xlabel': 'Hold time (h)', 'ylabel': 'Hold OCV (V)', 'texts': [], 'axhlines': [], 'axvlines': [],
            'lines': [{'x': t, 'y': y, 'label': lb} for lb, y in (('95% RH', [.9, .88, .86]), ('bin low', [.89, .87, .85]), ('bin high', [.91, .89, .87]))]}]}}


POL, POLC, ACT, ACT2 = 'polcurve_b5_80C_100RH', 'polcurve_c5_80C_50RH', 'activation_b1_80C_100RH', 'activation_b2_80C_100RH'
STORE = {f'BIN-{k}': {'schema': 2, 'job_id': f'job-{k}', 'sample_name': f'S-{k}', 'script': 'Fuel Cell Full Analysis',
                      'timestamp': '2026-12-01T10:00:00Z',
                      'metrics': {'polcurve': {POL: {'conditions': {'step': 'b5', 'T_C': 80.0, 'RH_pct': 100.0}, 'values': {}},
                                               POLC: {'conditions': {'step': 'c5', 'T_C': 80.0, 'RH_pct': 50.0}, 'values': {}}}},
                      'sidecars': encode_sidecars({POL: polcurve(), POLC: polcurve(''), ACT: breakin(1.5), ACT2: breakin(2.0),
                                                   'fcdur_ocv_vs_time': hold(), 'polcurve_d5_80C_30RH': polcurve('OCV = 0.95 V\nHFR = 0.05 Ω\nPeak P = 700 mW/cm²\nb = 60 mV/dec')})}
         for k in 'ABCDEFGHIJKL'}
INDEX = {'schema': 2, 'runs': [{**{k: r[k] for k in ('job_id', 'sample_name', 'script', 'timestamp')}, 'bin_id': b, 'Data': []} for b, r in STORE.items()]}
jsonbin._request = lambda url, *a, **k: {'record': next((r for b, r in STORE.items() if f'/{b}' in url), INDEX), 'metadata': {}}


def head(stored, hue=None, name=None, by='Test stand', place=None):
    return {'by': by, 'name': name or stored, 'stored': stored, **({} if hue is None else {'hue': hue}), **({} if place is None else {'place': place})}


# The page's shades for its light surface: a colour's own, then darker and lighter.
LIGHT = [re.findall(r'#[0-9a-f]{6}', r) for r in
         re.search(r"const GRP_SHADES = \{.*?light: \[(.*?)\] \};", (ROOT / 'app/templates/index.html').read_text(), re.S).group(1).split('],')]
MID, DARK, PALE = ([r[i] for r in LIGHT] for i in (0, 4, 2))


def lightness(h):
    """CIE L* of a colour."""
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    return 116 * (0.2126 * r + 0.7152 * g + 0.0722 * b) ** (1 / 3) - 16


tmp = Path(tempfile.mkdtemp(prefix='grouping-'))
DRAWN = []
real_savefig = mfig.Figure.savefig


def legend_of(owner):
    """A legend as drawn: its title, its columns, and each entry's words, whether it is bold, and its mark's colour."""
    owner.figure.canvas.draw() if hasattr(owner, 'figure') and owner.figure else None
    marks = [to_hex(h.get_facecolor() if hasattr(h, 'get_facecolor') else h.get_color())
             if hasattr(h, 'get_facecolor') or h.get_linestyle() != 'None' else '' for h in owner.legend_handles]
    return {'title': owner.get_title().get_text(), 'columns': owner._ncols,
            'entries': [(t.get_text(), t.get_fontweight() == 'bold', m) for t, m in zip(owner.get_texts(), marks)]}


def keep(fig, *a, **k):
    """What a saved figure shows, and whether its legend is inside it, clear of the axes and of the readouts."""
    fig.canvas.draw()
    boxes = [ax.get_tightbbox() for ax in fig.axes if ax.axison]
    legends = [lg for lg in fig.legends + [ax.get_legend() for ax in fig.axes if ax.get_legend()]]
    boxes += [t.get_window_extent() for t in fig.texts if t.get_bbox_patch()]                  # the readouts under the axes
    clear = all(lg.get_window_extent().y0 >= -1 and lg.get_window_extent().y1 <= min(b.y0 for b in boxes) + 1 for lg in legends)
    DRAWN.append({'legend': legend_of(legends[0]), 'clear': clear, 'height': round(fig.get_size_inches()[1], 2),
                  'lines': [[(to_hex(ln.get_color()), getattr(ln, '_unscaled_dash_pattern', (0, None))[1] or '-') for ln in ax.get_lines()]
                            for ax in fig.axes if ax.axison], 'texts': [t.get_text() for t in fig.texts]})
    return real_savefig(fig, *a, **k)


def export(m, selections, out):
    """The page's Export of these curves: staged, compared, and what came of it: (the figure, its workbook)."""
    _, vs, _, cp = m
    vs.clear_cache()
    for d in ('in', 'out'):
        shutil.rmtree(tmp / d, ignore_errors=True)
    sources = vs.materialize_for_compare(selections, tmp / 'in')
    DRAWN.clear()
    mfig.Figure.savefig = keep
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), warnings.catch_warnings():
            warnings.simplefilter('ignore')
            cp.run('', str(tmp / 'out'), {'sources': json.dumps(sources), 'min_group': '1', 'image_format': 'png'})
    finally:
        mfig.Figure.savefig = real_savefig
        plt.close('all')
    book = sorted((tmp / 'out').rglob('*.xlsx'))
    return (DRAWN[0] if DRAWN else None), (load_workbook(book[0]) if book else None)


def sheet(book, name):
    return [[c.value for c in r] for r in book[name].iter_rows()] if book and name in book.sheetnames else None


def pol(k, group=None, plot=POL, label=None):
    return {'key': f'BIN-{k}', 'plot': plot, 'label': label or f'S-{k} b5', **({'group': group} if group else {})}


def checks(m):
    pc, vs, xl, cp = m

    # ── 1. what the page says of a curve ──
    read = vs.legend_group
    check('a heading as sent', read({'by': 'Test stand', 'name': 'Reference', 'stored': 'FCTS 2', 'place': 0, 'hue': 1}),
          {'by': 'Test stand', 'name': 'Reference', 'stored': 'FCTS 2', 'place': 0, 'hue': 1})
    check('its words on one line, none a cell cannot hold, cut where they run on', [read(head(s))['name'] for s in
          ('  FCTS \n\t 2 ', 'FC\x07TS\x00 2', 'x' * 500)], ['FCTS 2', 'FC TS 2', 'x' * 200])
    check('a heading with one name has it for both', [read({'by': 'Step', 'name': 'b5'}), read({'by': 'Step', 'stored': 'b5'})],
          [{'by': 'Step', 'name': 'b5', 'stored': 'b5', 'place': None, 'hue': None}] * 2)
    check('no heading: nothing said of what it is by, or of its name, or not a heading at all',
          [read(x) for x in ({'name': 'a', 'stored': 'a'}, {'by': 'Step'}, None, 'FCTS 2', [1], 5)], [None] * 6)
    check('a colour is a place in the palette, else none; which heading it is, the same', [[read(dict(head('a'), **{k: h}))[k] for h in (0, 7, 12, True, -1, 1.0, '2', None)] for k in ('hue', 'place')],
          [[0, 7, 12, None, None, None, None, None]] * 2)
    vs.clear_cache()
    staged = vs.materialize_for_compare([pol('A', head('FCTS 2', 0, place=3)), pol('B'), pol('C', {'by': ''})], tmp / 'staged')
    check('staged with its curve; one with none says nothing', [s.get('group', '-') for s in staged],
          [{'by': 'Test stand', 'name': 'FCTS 2', 'stored': 'FCTS 2', 'place': 3, 'hue': 0}, '-', '-'])

    # ── 2. the headings ──
    items = [{'group': read(g)} for g in (head('FCTS 2', 0), head('FCTS 10', 1), head('FCTS 2', 0), head('', 2, 'Not recorded'))]
    check('the curves under each, in the order the headings come', [(g['name'], at) for g, at in pc.legend_groups(items)],
          [('FCTS 2', [0, 2]), ('FCTS 10', [1]), ('Not recorded', [3])])
    check('two stands shown under one name are two', len(pc.legend_groups([{'group': read(head(s, 0, 'Ref'))} for s in ('FCTS 2', 'FCTS 3')])), 2)
    check('two people of one name are two, by their places', [at for _g, at in pc.legend_groups([{'group': read(head('J. Park', 0, by='Analysed by', place=n))} for n in (0, 1, 0)])], [[0, 2], [1]])
    check('none where a curve has none', [pc.legend_groups(x) for x in (items + [{'group': None}], [{}], [])], [[], [], []])
    check('what they are by, in a line', [pc.group_word([{'group': read(head('a', by=b))}]) for b in ('Test stand', 'Analysed by', 'Anode tape lot')]
          + [pc.group_word([{}])], ['Grouped by test stand', 'Grouped by who analysed it', 'Grouped by anode tape lot', ''])
    shade = lambda *a: to_hex(pc.group_shade(*a))
    check('one of a group has its colour; several, shades of it from dark to light', [shade(0), shade(0, 0, 1), [shade(0, i, 2) for i in (0, 1)],
          [shade(0, i, 5) for i in (0, 4)]], [MID[0], MID[0], [DARK[0], PALE[0]], [DARK[0], PALE[0]]])
    steps = [[b - a for a, b in zip(ls, ls[1:])] for ls in ([lightness(shade(h, i, 5)) for i in range(5)] for h in range(8))]
    check('…evenly: no step from one to the next under three quarters of the widest', [min(s) / max(s) > .75 for s in steps], [True] * 8)
    check('the shades are the page’s on its light surface', pc.GROUP_SHADES, list(zip(DARK, MID, PALE)))
    check('eight colours, then round again', [len({shade(h) for h in range(8)}), [shade(h) == shade(h + 8) for h in range(8)]], [8, [True] * 8])
    cols = lambda sizes, most: [''.join(c or '.' for c in col) for col in pc._legend_columns([list(c * n) for c, n in zip('abcdef', sizes)], most)]
    check('columns: no group split, in order down each, no more than asked, as level as that allows',
          [cols([3, 2, 2], 4), cols([3, 2, 2], 2), cols([3, 2, 2], 1), cols([2, 2, 2, 2, 2], 4), cols([1, 6, 1], 4), cols([4], 4)],
          [['aaa', 'bb.', 'cc.'], ['aaa.', 'bbcc'], ['aaabbcc'], ['aabb', 'ccdd', 'ee..'], ['a.....', 'bbbbbb', 'c.....'], ['aaaa']])

    # ── 3. a comparison's figure and workbook ──
    four = [pol('A', head('FCTS 2', 0, 'Reference')), pol('C', head('FCTS 2', 0, 'Reference')), pol('B', head('FCTS 10', 1)), pol('D', head('Not recorded', 2))]
    fig, book = export(m, four, 'four')
    names = [lb for lb, _b, _m in export(m, [pol('A'), pol('C'), pol('B'), pol('D')], 'plain')[0]['legend']['entries']]
    A, C, B, D = names
    check('the legend: under bold headings, each its colour, each curve a shade of it; what it is by for a title', fig['legend'],
          {'title': 'Grouped by test stand', 'columns': 3, 'entries': [
              ('Reference', True, MID[0]), (A, False, DARK[0]), (C, False, PALE[0]), ('FCTS 10', True, MID[1]), (B, False, MID[1]), ('', False, ''),
              ('Not recorded', True, MID[2]), (D, False, MID[2]), ('', False, '')]})
    check('each curve drawn as its entry is', [c for c, _d in fig['lines'][0]], [DARK[0], PALE[0], MID[1], MID[2]])
    check('the legend is in the figure, clear of its axes', fig['clear'], True)
    check('its workbook: beside each sample its group as shown and as stored', sheet(book, 'Metrics'),
          [['Sample', 'Group', 'Test stand', '[Axis 1] OCV'], [A, 'Reference', 'FCTS 2', 0.95], [C, 'Reference', 'FCTS 2', 0.95],
           [B, 'FCTS 10', 'FCTS 10', 0.95], [D, 'Not recorded', 'Not recorded', 0.95]])
    fig, _ = export(m, [dict(s, group={k: v for k, v in s['group'].items() if k != 'hue'}) for s in four], 'nohue')
    tab = [to_hex(plt.get_cmap('tab10')(i)) for i in range(4)]
    check('where the chart does not colour by group: headings with no colour, curves in the colours they had',
          [[e for e in fig['legend']['entries'] if e[0]], [c for c, _d in fig['lines'][0]]],
          [[('Reference', True, ''), (A, False, tab[0]), (C, False, tab[1]), ('FCTS 10', True, ''), (B, False, tab[2]), ('Not recorded', True, ''), (D, False, tab[3])], tab])
    odd = '_$a$ & <b> $\\foo$'
    fig, book = export(m, [pol('A', head('FCTS 2', 0, odd)), pol('B', head('FCTS 10', 1, '=1+1'))], 'odd')
    check('a heading as typed, whatever is in it: an underscore first, two dollar signs, an equals sign',
          [fig['legend']['entries'], fig['clear']], [[(odd, True, MID[0]), (A, False, MID[0]), ('=1+1', True, MID[1]), (B, False, MID[1])], True])
    check('…in the workbook as words, not a formula', [(c.value, c.data_type) for c in book['Metrics'][3][1:3]], [('=1+1', 's'), ('FCTS 10', 's')])
    fig, book = export(m, [pol(k, head('A stand with a very long name, as somebody typed it' if k == 'A' else 'FCTS 2', 0), plot=p) for k in 'ABCD' for p in (POL, POLC)], 'long')
    check('a long name: one column, still in the figure and clear', [fig['legend']['columns'], len(fig['legend']['entries']), fig['clear']], [1, 10, True])
    fig, _ = export(m, [pol(k, head('FCTS 2', 0), plot='polcurve_d5_80C_30RH') for k in 'ABCDEFGHIJKL'], 'tall')
    check('twelve curves in one group, a readout of four lines each: the legend under them all, none hidden', [len(fig['legend']['entries']), fig['clear']], [13, True])
    fig, _ = export(m, [dict(pol(k, head('FCTS 2', 0), plot='fcdur_ocv_vs_time'), band=True) for k in 'AB'], 'band')
    check('a shaded band’s own entry after them, under no heading', [e[:2] for e in fig['legend']['entries'] if e[0]][-1], ('high–low of each bin', False))
    _, book = export(m, [pol('A', head('FCTS 2', 0), label='=2+2'), pol('B', head('FCTS 2', 0))], 'formula')
    check('a sample called as a formula is words, in both sheets', [book['Metrics'].cell(2, 1).data_type, book[book.sheetnames[1]].cell(1, 1).data_type, book['Metrics'].cell(2, 1).value], ['s', 's', '=2+2'])
    fig, book = export(m, [pol(k, head('FCTS 2', 0), plot=POLC) for k in 'AB'], 'bare')
    check('curves with no readout: a Metrics sheet all the same, for their groups', [r[:3] for r in sheet(book, 'Metrics') or []],
          [['Sample', 'Group', 'Test stand']] + [[n, 'FCTS 2', 'FCTS 2'] for n, b, _m in fig['legend']['entries'] if not b])
    fig, book = export(m, four[:2] + [pol('B')], 'mixed')
    check('a curve with no heading among them: none has one', [fig['legend']['title'], any(b for _n, b, _m in fig['legend']['entries']),
          (sheet(book, 'Metrics') or [[]])[0]], ['', False, ['Sample', '[Axis 1] OCV']])

    # ── 4. activation ──
    act = lambda k, plot, g, dash: dict(pol(k, g, plot, f'S-{k} {plot[11:13]}'), dash=dash)
    runs = [act('A', ACT, head('FCTS 2', 0, 'Ref'), 0), act('A', ACT2, head('FCTS 2', 0, 'Ref'), 1), act('C', ACT, head('FCTS 2', 0, 'Ref'), 0), act('B', ACT, head('FCTS 10', 1, '_ten'), 0)]
    fig, book = export(m, runs, 'act')
    v = '   j_max 1.5000 A/cm² at 0.600 V · Duration 60 min'
    check('activation: the same headings over its curves, a sample one shade in both its steps', fig['legend']['entries'],
          [('Ref', True, MID[0]), ('S-A b1' + v, False, DARK[0]), ('S-A b2' + v.replace('1.5', '2.0'), False, DARK[0]), ('S-C b1' + v, False, PALE[0]),
           ('_ten', True, MID[1]), ('S-B b1' + v, False, MID[1])])
    check('…drawn so, each step its dash', fig['lines'][0], [(DARK[0], '-'), (DARK[0], (6, 3)), (PALE[0], '-'), (MID[1], '-')])
    check('…its voltage too; the figure says what it is grouped by', [[c for c, _d in fig['lines'][1]], fig['texts'][-1:]],
          [[DARK[0], DARK[0], PALE[0], MID[1]], ['3 samples · 4 curves · each from its file’s start · every point · grouped by test stand']])
    check('…its workbook', [r[:5] + r[-1:] for r in sheet(book, 'Curves')], [['Curve', 'Sample', 'Group', 'Test stand', 'Step', 'Points'], ['S-A b1', 'S-A', 'Ref', 'FCTS 2', 'b1', 3],
          ['S-A b2', 'S-A', 'Ref', 'FCTS 2', 'b2', 3], ['S-C b1', 'S-C', 'Ref', 'FCTS 2', 'b1', 3], ['S-B b1', 'S-B', '_ten', 'FCTS 10', 'b1', 3]])
    check('…the figure grown by its headings', [fig['height'], export(m, [{k: v for k, v in s.items() if k != 'group'} for s in runs], 'plainact')[0]['height']], [round(7 + .22 * 6, 2), round(7 + .22 * 4, 2)])
    for by in ('Step', 'Conditions'):
        _, b2 = export(m, [dict(s, group=head('b1', 0, by=by)) for s in runs[:2]], 'act' + by)
        check(f'…by {by.lower()}, which it has a column for: that one alone', sheet(b2, 'Curves')[0][:5], ['Curve', 'Sample', 'Group', 'Step', 'Conditions'])
    check('…its columns as wide as their words', [round(book['Curves'].column_dimensions[c].width) for c in 'ABCDEFG'], [30, 16, 16, 16, 16, 30, 16])
    fig, _ = export(m, [dict(s, group={k: v for k, v in s['group'].items() if k != 'hue'}) for s in runs], 'actnohue')
    check('…with no colour by group, each sample its own', [[c for c, _d in fig['lines'][0]], [m_ for _n, b, m_ in fig['legend']['entries'] if b]],
          [[tab[0], tab[0], tab[1], tab[2]], ['', '']])

    # ── 5. the custom plot's workbook ──
    src = {'analysis': 'polcurve', 'step': 'b5', 'plot_type': 'polcurve'}
    line = lambda k, g: {'key': f'BIN-{k}', 'name': f'S-{k}', 'stored': f'stored {k}', 'quantity': 'Cell voltage', 'unit': 'V', 'axis': 'Left', 'series': 'b5', 'cond': '',
                         'src': src, 'pick': {'axis': 0, 'lines': [0], 'lines_labels': ['measured']}, **({'group': g} if g else {})}

    def workbook(curves):
        vs.clear_cache()
        wb = load_workbook(io.BytesIO(xl.build_custom_workbook({'xtitle': 'j'}, vs.custom_plot_curves(curves))))
        return sheet(wb, 'Curves'), {r[0]: r[1] for r in sheet(wb, 'Custom plot') if r[0]}
    rows, info = workbook([line('A', head('BM-15R', 0, 'New', 'Membrane')), line('B', None), line('C', head('BM-12', 1, None, 'Membrane'))])
    check('the custom plot’s: each curve’s group as shown and as stored, blank for one with none', [r[:5] + r[9:10] for r in rows],
          [['Curve', 'Sample', 'Stored name', 'Group', 'Membrane', 'Condition'], [1, 'S-A', 'stored A', 'New', 'BM-15R', None], [2, 'S-B', 'stored B', None, None, None],
           [3, 'S-C', 'stored C', 'BM-12', 'BM-12', None]])
    check('…and what it is grouped by', info.get('Grouped by'), 'Membrane')

    # ── 6. with no groups, as before ──
    fig, book = export(m, [pol('A'), pol('B')], 'plain2')
    check('ungrouped: no title, nothing bold, the colours it had', [fig['legend']['title'], [e[1:] for e in fig['legend']['entries']], fig['legend']['columns'], fig['clear']],
          ['', [(False, tab[0]), (False, tab[1])], 2, True])
    check('…its workbook with no columns for groups', sheet(book, 'Metrics'), [['Sample', '[Axis 1] OCV'], [A, 0.95], [B, 0.95]])
    _, book = export(m, [pol(k, plot=POLC) for k in 'AB'], 'plain3')
    check('…and no Metrics sheet where there is no readout', 'Metrics' in book.sheetnames, False)
    fig, book = export(m, [{k: v for k, v in s.items() if k != 'group'} for s in runs], 'actplain')
    check('…activation’s', [[e[1:] for e in fig['legend']['entries']], fig['texts'][-1:], sheet(book, 'Curves')[0][:4]],
          [[(False, tab[0]), (False, tab[0]), (False, tab[1]), (False, tab[2])], ['3 samples · 4 curves · each from its file’s start · every point'], ['Curve', 'Sample', 'Step', 'Conditions']])
    rows, info = workbook([line('A', None)])
    check('…the custom plot’s', [rows[0][:4], 'Grouped by' in info], [['Curve', 'Sample', 'Stored name', 'Quantity'], False])


PC, VS, XL, CP = FILES
BREAKS = [
    ('a heading’s spaces kept', VS, "' '.join(_CONTROL.sub(' ', str(value.get(k) or '')).split())[:LEGEND_WORDS_MAX]", "str(value.get(k) or '')[:LEGEND_WORDS_MAX]"),
    ('what no cell can hold kept', VS, "_CONTROL.sub(' ', str(value.get(k) or ''))", "str(value.get(k) or '')"),
    ('a heading never cut', VS, ".split())[:LEGEND_WORDS_MAX]", '.split())'),
    ('a heading by nothing', VS, "if not words['by'] or not (words['name'] or words['stored']):", "if not (words['name'] or words['stored']):"),
    ('a heading with no name', VS, "if not words['by'] or not (words['name'] or words['stored']):", "if not words['by']:"),
    ('anything a heading', VS, '    if not isinstance(value, dict):\n        return None\n    words =', '    value = value if isinstance(value, dict) else {"by": "x", "name": str(value)}\n    words ='),
    ('the name lost for the stored', VS, "'name': words['name'] or words['stored'],", "'name': words['stored'],"),
    ('the stored lost for the name', VS, "'stored': words['stored'] or words['name'],", "'stored': words['name'],"),
    ('true a colour', VS, "n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else None", "n if isinstance(n, int) and n >= 0 else None"),
    ('a colour under 0', VS, "not isinstance(n, bool) and n >= 0 else None", "not isinstance(n, bool) else None"),
    ('its place lost', VS, "'place': place, 'hue': hue}", "'place': None, 'hue': hue}"),
    ('not staged', VS, "        if group:\n            source['group'] = group\n", ''),
    ('staged as sent', VS, "group = legend_group(sel.get('group'))", "group = sel.get('group')"),
    ('not on the custom plot’s curves', VS, "'group': legend_group(c.get('group')),", "'group': None,"),
    ('a heading twice', PC, "out.setdefault((g['place'], g['by'], g['stored'], g['name']), (g, []))[1].append(i)", "out.setdefault((g['place'], g['by'], g['stored'], g['name'], i), (g, []))[1].append(i)"),
    ('one name one group', PC, "(g['place'], g['by'], g['stored'], g['name'])", "(g['place'], g['by'], g['name'])"),
    ('two of one name one', PC, "(g['place'], g['by'], g['stored'], g['name'])", "(g['by'], g['stored'], g['name'])"),
    ('a wrong colour in the table', PC, "('#064852', '#0c889a', '#15a3b9')", "('#064852', '#0c889a', '#15a3ba')"),
    ('the readouts under the legend', PC, 'bottom_margin = min(0.9 if groups else 0.6,', 'bottom_margin = min(0.6,'),
    ('a band’s own entry lost', PC, "+ ([own] if own else []), ncol)", ', ncol)'),
    ('some without', PC, '        if not g:\n            return []\n', '        if not g:\n            continue\n'),
    ('who, as a field', PC, "'who analysed it' if by == 'Analysed by' else ", ''),
    ('light to dark', PC, 'i / (n - 1))', '1 - i / (n - 1))'),
    ('one alone the darkest', PC, 'return to_rgba(own)', 'return to_rgba(dark)'),
    ('the colour itself halfway', PC, "from_list('group', [dark, light])", "from_list('group', [dark, own, light])"),
    ('no colour past the eighth', PC, 'GROUP_SHADES[hue % len(GROUP_SHADES)]', 'GROUP_SHADES[min(hue, 7)]'),
    ('a group split over two columns', PC, 'if cols[-1] and len(cols[-1]) + len(b) > tall:', 'if len(cols[-1]) >= tall:'),
    ('more columns than asked', PC, 'if len(cols) <= most:', 'if True:'),
    ('columns not level', PC, '    tall = max(len(b) for b in blocks)\n    while True:', '    tall = sum(len(b) for b in blocks)\n    while True:'),
    ('columns of different lengths', PC, 'return [c + [None] * (tall - len(c)) for c in cols]', 'return cols'),
    ('a heading not bold', PC, "            text.set_fontweight('bold')\n", ''),
    ('dollar signs as maths', PC, '            text.set_parse_math(False)\n', ''),
    ('the words given with the legend', PC, "['x'] * len(entries), **how)", '[w for _m, w, _h in entries], **how)'),
    ('a mark where there is no colour', PC, "None if group['hue'] is None else Patch(facecolor=group_shade(group['hue']))", "Patch(facecolor=group_shade(group['hue'] or 0))"),
    ('headings of the stored names', PC, "group_shade(group['hue'])), group['name'], True", "group_shade(group['hue'])), group['stored'], True"),
    ('no headings on the figure', PC, '    groups = legend_groups(items)\n    max_label_len', '    groups = []\n    max_label_len'),
    ('a long heading not counted', PC, "\n                        + [len(g['name']) for g, _at in groups])", ')'),
    ('the figure not grown for them', PC, 'ncol, n_legend_rows = len(columns), len(columns[0]) + 1 ', 'ncol, n_legend_rows = len(columns), 1 '),
    ('the curves’ colours as they were', PC, "                sample_colors[i] = group_shade(g['hue'], k, len(at))", '                pass'),
    ('a colour where the chart has none', PC, "        if g['hue'] is not None:\n            for k, i in enumerate(at):", "        if True:\n            g = dict(g, hue=g['hue'] or 0)\n            for k, i in enumerate(at):"),
    ('no word of what they are by', PC, "title=group_word(items), title_fontsize=9, alignment='left', ", ''),
    ('the heading lost on the way', CP, "            'group': it.get('group'),\n        })\n    if str(plot_type)", "        })\n    if str(plot_type)"),
    ('the heading not taken from the source', CP, "'group': src.get('group') if isinstance(src.get('group'), dict) else None,", "'group': None,"),
    ('no Metrics sheet for groups alone', CP, 'if all_keys or grouped:', 'if all_keys:'),
    ('metrics over the groups', CP, 'first = 2 + len(group_heads)', 'first = 2'),
    ('the group’s columns swapped', CP, "_put(ws, ri + 2, 2, item['group']['name'])", "_put(ws, ri + 2, 2, item['group']['stored'])"),
    ('a formula', CP, "        cell.data_type = 's'\n", '        pass\n'),
    ('activation’s heading lost', CP, "dash_at=it.get('dash'), group=it.get('group'),", "dash_at=it.get('dash'), group=None,"),
    ('activation’s shades by curve', CP, "group_shade(g['hue'], runs.index(curves[i]['run']), len(runs))", "group_shade(g['hue'], at.index(i), len(at))"),
    ('activation’s shades among all the runs', CP, "runs = list(dict.fromkeys(curves[i]['run'] for i in at))", 'runs = samples'),
    ('activation coloured where the chart is not', CP, "        if g['hue'] is not None:\n            for i in at:", "        if True:\n            g = dict(g, hue=g['hue'] or 0)\n            for i in at:"),
    ('activation’s figure silent on it', CP, "+ (' · ' + group_word(curves).lower() if groups else ''),", '+ \'\','),
    ('activation’s legend as it was', CP, '            if groups:\n                lines = axj.get_lines()', '            if False:\n                lines = axj.get_lines()'),
    ('activation’s sheet with no groups', CP, "'stored': by})} if groups else {}", "'stored': by})} if False else {}"),
    ('activation’s step twice', CP, "**({} if by in heads else {'stored': by})", "'stored': by"),
    ('activation’s figure as tall as before', CP, 'fig = plt.figure(figsize=(10.5, 7.0 + 0.22 * rows))', 'fig = plt.figure(figsize=(10.5, 7.0 + 0.22 * n))'),
    ('a sample a formula', CP, '_put(ws, ri + 2, 1, s_label).font', 'ws.cell(row=ri + 2, column=1, value=s_label).font'),
    ('…over its data', CP, 'cell = _put(ws, 1, col, label)', 'cell = ws.cell(row=1, column=col, value=label)'),
    ('activation’s widths by place', CP, "= 30 if h in ('Curve', 'Conditions') else 16", '= 30 if ci in (1, 4) else 16'),
    ('the custom plot’s sheet with no groups', XL, "g = c.get('group') or {}", 'g = {}'),
    ('what the custom plot is by left out', XL, "             *([('Grouped by', by)] if by else []),\n", ''),
    ('columns for groups always', XL, "    by = next((c['group']['by'] for c in curves if c.get('group')), '')", "    by = next((c['group']['by'] for c in curves if c.get('group')), 'Group by')"),
]

try:
    checks(modules())
    base, missed = passed, []
    breaking = True
    for what, name, old, new in BREAKS:
        if SOURCES[name].count(old) != 1:
            missed.append(f'{what}: its words are in the file {SOURCES[name].count(old)} times')
            continue
        try:
            checks(modules(name, old, new))
        except Exception:                                                   # noqa: BLE001
            continue
        missed.append(what)
    breaking, passed = False, base + len(BREAKS) - len(missed)
    check('breaks not caught', missed, [])
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print(f'{passed} passed, {failed} failed ({len(BREAKS) - len(missed)} of {len(BREAKS)} breaks caught)')
sys.exit(1 if failed else 0)
