"""Rebuilding fuel-cell entries — admin.rebuild_fuel_cell on the stores earlier code left.

The store it runs against (fixtures/fc_eras_store.json) is not hand-made: each run in it was pushed by the portal
code of the era it stands for, through that code's own main._run_job and _on_job_done, into an in-memory JSONBin,
from invented files —

  M  main before December 9: a name with a step-shaped part (…_Q4_…) filed every plot of its runs under that step
  S  December 9 to 17: each step kept; a break-in's j_max, V @ j_max and Duration in its record, none in the index
  C  December 17: the break-in's values in the index

— and beside each sample, "now": the units today's code stores for the same runs, pushed the same way from
scratch. Sidecars are reduced to their plot type and declared metadata, which is all the rebuild reads of one. The
electrolyzer eras' store (fixtures/elx_eras_store.json) stands beside it, as the samples a real store also holds.

The gate: a preview reports each entry that would change (its units before and after, the values it gains, the
plots it re-files) and writes nothing; applying it rewrites only the records it re-files, then the index once, and
leaves every entry as today's push of the same runs leaves it and everything else in it as it was. It never reads
a characterization's bin, never touches an electrolyzer unit, and leaves a sample whose electrolyzer runs are
stored under earlier rules to the electrolyzer rebuild; neither rebuild undoes the other, and a second run changes
nothing.

Run:  python3 scripts/helpers/test_fc_rebuild.py
"""

import contextlib
import copy
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.update(JSONBIN_API_KEY='k', JSONBIN_COLLECTION_ID='C',
                  JSONBIN_INDEX_BIN_ID='INDEX')

from scripts.helpers import admin, jsonbin                         # noqa: E402
from scripts.helpers.record import (                               # noqa: E402
    attach_sidecars, decode_sidecars, merge_detail_record, merged_entry_units, normalise_steps,
)

passed = failed = 0


def check(name, got, want):
    global passed, failed
    if got == want:
        passed += 1
    else:
        failed += 1
        print(f'  FAIL {name}\n       got  {got!r}\n       want {want!r}')


HERE = Path(__file__).resolve().parent / 'fixtures'
FIX = json.loads((HERE / 'fc_eras_store.json').read_text(encoding='utf-8'))
ELX = json.loads((HERE / 'elx_eras_store.json').read_text(encoding='utf-8'))
SCEN = FIX['scenarios']
Q, R, K, D, E, C = ('261204_Synth-Q_Q4_BOL', '261203_Synth-R_Q4_EOL', '261211_Synth-K', '261212_Synth-D',
                    '261213_Synth-E', '261216_Synth-C')
FC = [Q, R, K, D, E, C]
TO_REBUILD = [Q, R, K, D]
BLOCKS = {'M02', 'S02'}           # the characterization bins of R and D: their BOL break-ins' plot data
ELX_SCANNED = sorted(e['bin_id'] for e in ELX['index']['runs'] if admin._may_be_fuel_cell(e))
ELX_UNREAD = sorted(e['bin_id'] for e in ELX['index']['runs'] if not admin._may_be_fuel_cell(e))


def stored(rec):
    rec = copy.deepcopy(rec)
    attach_sidecars(rec, rec.pop('plots', {}))
    return rec


def plain(rec):
    """A record with its plot data decoded. gzip stamps the time it ran, so one record encoded twice can differ in
    bytes; its content cannot."""
    out = {k: v for k, v in rec.items() if k != 'sidecars'}
    out['sidecars'] = decode_sidecars(rec)
    return out


class Store:
    """JSONBin in memory: both eras' stores, one index. Logs calls; `fail` makes chosen calls raise."""

    def __init__(self, elx=True, creates=False):
        self.creates = creates
        self.bins = {'INDEX': {'schema': 2, 'runs': copy.deepcopy(FIX['index']['runs'])}}
        self.bins.update({b: stored(r) for b, r in FIX['records'].items()})
        if elx:
            self.bins['INDEX']['runs'] += copy.deepcopy(ELX['index']['runs'])
            self.bins.update({b: stored(r) for b, r in ELX['records'].items()})
        self.calls, self.fail = [], {}

    def __call__(self, url, method='GET', body=None, extra_headers=None):
        parts = url.rstrip('/').split('/')
        bid = parts[-2] if parts[-1] == 'latest' else parts[-1]
        self.calls.append((method, bid))
        if (method, bid) in self.fail:
            raise RuntimeError(self.fail[(method, bid)])
        if method == 'PUT':
            self.bins[bid] = json.loads(json.dumps(jsonbin.json_safe(body), allow_nan=False))
            return {}
        if self.creates and method == 'POST':
            bid = f'NEW{len(self.bins):02d}'
            self.calls[-1] = (method, bid)
            self.bins[bid] = json.loads(json.dumps(jsonbin.json_safe(body), allow_nan=False))
            return {'metadata': {'id': bid}}
        if self.creates and method == 'DELETE':
            self.bins.pop(bid, None)
            return {}
        if method != 'GET':
            raise RuntimeError(f'unexpected {method}')
        if bid not in self.bins:
            raise RuntimeError(f'404 {bid}')
        return {'record': copy.deepcopy(self.bins[bid])}

    def entry(self, sample):
        return next(e for e in self.bins['INDEX']['runs'] if e['sample_name'] == sample)

    def writes(self):
        return [(m, b) for m, b in self.calls if m != 'GET']

    def reads(self):
        return [b for m, b in self.calls if m == 'GET']


def install(**k):
    s = Store(**k)
    jsonbin._request = s
    # Characterization bins never change once written, so a read of one is kept: a fresh store forgets them.
    jsonbin._block_cache.clear()
    return s


def rebuild():
    """Prepare, then apply with what prepare handed back — as the pane does."""
    prep = admin.rebuild_fuel_cell(prepare=True)
    if not prep['keys']:
        return prep, None
    return prep, admin.rebuild_fuel_cell(apply=True, keys=prep['keys'], token=prep['token'])


def canon(units):
    return sorted(json.dumps(u, sort_keys=True) for u in units)


def view(units):
    return [(u['analysis'], u['step'], u['values']) for u in units]


def steps_filed(rec):
    """{plot (as its own file names it): the step its record files it under}."""
    out = {}
    for plots in (rec.get('metrics') or {}).values():
        for name, m in plots.items():
            out[name.split('-FCAnalysis-')[-1].split('-FCDurability-')[-1]] = (m.get('conditions') or {}).get('step', '')
    return out


def refused(fn):
    try:
        fn()
        return None
    except ValueError as e:
        return str(e)


# ── 1. The store as each era left it ─────────────────────────────────────────────────────────────────────────────
print('1. the store as each era left it')
st = install()
check('M: Q, named with _Q4_, has every plot of its run under q4',
      sorted(set(steps_filed(st.bins['M01']).values())), ['q4'])
check('... and its entry every unit', sorted({(u['Analysis'], u['step']) for u in st.entry(Q)['Data']}),
      [('activation', 'q4'), ('ecsa', 'q4')])
check('M: R, a durability run then a Full Analysis: its plots under q4 but the BOL break-ins (whose step the '
      'durability run declares), and their plot data in a characterization bin of their own',
      (steps_filed(st.bins['M03']), [r['bin'] for r in st.bins['M03']['sidecar_blocks']]),
      ({'fcdur_ocv_vs_time': 'q4', 'fcdur_timeline': 'q4',
        'activation_b1_bol_S_BreakIn_80.3Cell-100RH_1.5WH2-2.0WA': 'bol-b1',
        'activation_b2_bol_S_BreakIn_80.3Cell-100RH_1.5WH2-2.0WA': 'bol-b2',
        'ecsa_b3_Synth-R_ECSA_80Cell-100RH_0.05WH2-0.05WN2': 'q4', 'ecsa_batch_overlay': 'q4'}, ['M02']))
check('S: K\'s two break-ins, their values in the record ...',
      sorted((m['conditions']['step'], sorted(m['values'])) for m in st.bins['S01']['metrics']['activation'].values()
             if 'step' in m.get('conditions', {})),
      [('b1', ['Duration', 'V @ j_max', 'V_end', 'V_start', 'j_max']),
       ('b2', ['Duration', 'V @ j_max', 'V_end', 'V_start', 'j_max'])])
check('... none in its entry', st.entry(K)['Data'],
      [{'Analysis': 'activation', 'step': 'b1'}, {'Analysis': 'activation', 'step': 'b2'}])
check('C: today\'s push, the values in the entry', [sorted(u.get('key_values') or {}) for u in st.entry(C)['Data']],
      [['Duration', 'V @ j_max', 'j_max']])
check('the samples today\'s push stores differently: Q, R, K and D',
      [s for s in FC if canon(st.entry(s)['Data']) != canon(SCEN[s]['now'])], TO_REBUILD)


# ── 2. Preview ───────────────────────────────────────────────────────────────────────────────────────────────────
print('2. preview')
st = install()
before = copy.deepcopy(st.bins)
prev = admin.rebuild_fuel_cell()
check('writes nothing', (st.writes(), st.bins == before), ([], True))
check('reads the index once, each fuel-cell record once, no characterization\'s bin, no electrolyzer record but '
      'those whose entries name a fuel-cell unit',
      sorted(st.reads()), sorted(['INDEX'] + [SCEN[s]['bin_id'] for s in FC] + ELX_SCANNED))
check('... so never these', (BLOCKS | set(ELX_UNREAD)) & set(st.reads()), set())
check('scanned, to rebuild, current',
      (prev['scanned'], prev['total'], prev['current']), (len(FC) + len(ELX_SCANNED), 4, 3))
check('the entries to rebuild', [r['sample_name'] for r in prev['entries']], TO_REBUILD)
check('the samples whose electrolyzer runs are under earlier rules, left to the electrolyzer rebuild',
      [x['sample_name'] for x in prev['left_for_electrolyzer']],
      ['260714_E0ONE', '260714_E0E2', '260728_E1ONE', '260728_E1E2', '260811_E2ONE', '260825_E2RERUN',
       '260908_E2TWO', '260922_E2NOCELL', '260922_E2MIXCELL', '260716_MIXED'])
check('... each with what the electrolyzer rebuild would do: rebuild it, or not (the one from before electrolyzer '
      'plots had buckets of their own)', [(x['sample_name'], x['electrolyzer']) for x in prev['left_for_electrolyzer']
                                         if x['electrolyzer'] != 'rebuild'], [('260714_E0ONE', 'old')])
check('none too large, none unreadable, none "old"', (prev['too_large'], prev['unreadable'], prev['left_as_stored']),
      ([], [], []))
size = prev['index_bytes']
check('the index now and after, beside the most the store takes in one write and what a push needs left of it',
      (size['now'] == jsonbin.index_bytes(before['INDEX']), size['after'] > size['now'], size['limit'],
       size['room'], size['warn']),
      (True, True, jsonbin.MAX_BODY_BYTES, jsonbin.MAX_BODY_BYTES - 8000, int(0.8 * jsonbin.MAX_BODY_BYTES)))
rep = {r['sample_name']: r for r in prev['entries']}
VQ = {'b1': {'j_max': 0.7465, 'V @ j_max': 0.6, 'Duration': 89.0}, 'b2': {'j_max': 1.2824, 'V @ j_max': 0.5,
                                                                          'Duration': 239.0}}
ECSA = {'Average ECSA': 51.2765}
check('Q: its units under q4, then each under its own step, the break-ins with their values',
      (view(rep[Q]['units_before']), view(rep[Q]['units_after'])),
      ([('activation', 'q4', {}), ('ecsa', 'q4', ECSA), ('ecsa', 'q4', ECSA)],
       [('activation', 'b1', VQ['b1']), ('activation', 'b2', VQ['b2']), ('ecsa', 'b3', ECSA), ('ecsa', '', ECSA)]))
check('... gaining three values (as the registry lists them), losing none; its record\'s five plots re-filed',
      ([(g['analysis'], g['name']) for g in rep[Q]['gained']], rep[Q]['removed'], rep[Q]['plots_refiled'],
       rep[Q]['record_changed'], rep[Q]['entry_changed'], isinstance(rep[Q]['body_bytes'], int)),
      ([('activation', 'j_max'), ('activation', 'V @ j_max'), ('activation', 'Duration')], [], 5, True, True, True))
check('R: its durability summary and ECSA out of q4, its BOL break-ins\' values in; four plots re-filed',
      ([(a, s) for a, s, _ in view(rep[R]['units_before'])], [(a, s) for a, s, _ in view(rep[R]['units_after'])],
       rep[R]['plots_refiled'], rep[R]['record_changed']),
      ([('fc_durability', 'q4'), ('activation', 'bol-b1'), ('activation', 'bol-b2'), ('ecsa', 'q4'), ('ecsa', 'q4')],
       [('fc_durability', ''), ('activation', 'bol-b1'), ('activation', 'bol-b2'), ('ecsa', 'b3'), ('ecsa', '')],
       4, True))
check('K and D: only their entries change — values for break-ins the records already hold',
      [(view(rep[s]['units_before']), [(a, st_, sorted(v)) for a, st_, v in view(rep[s]['units_after'])],
        rep[s]['plots_refiled'], rep[s]['record_changed'], rep[s]['body_bytes']) for s in (K, D)],
      [([('activation', 'b1', {}), ('activation', 'b2', {})],
        [('activation', 'b1', ['Duration', 'V @ j_max', 'j_max']), ('activation', 'b2', ['Duration', 'V @ j_max',
                                                                                         'j_max'])], 0, False, None),
       ([('activation', 'bol-b1', {}), ('activation', 'bol-b2', {})],
        [('activation', 'bol-b1', ['Duration', 'V @ j_max', 'j_max']),
         ('activation', 'bol-b2', ['Duration', 'V @ j_max', 'j_max'])], 0, False, None)])


# ── 3. Prepare ───────────────────────────────────────────────────────────────────────────────────────────────────
print('3. prepare')
st = install()
before = copy.deepcopy(st.bins)
prep = admin.rebuild_fuel_cell(prepare=True)
bk = prep['backup']
check('writes nothing', (st.writes(), st.bins == before), ([], True))
check('the keys of the entries it would replace, and a token', (prep['keys'], len(prep['token'])),
      ([SCEN[s]['bin_id'] for s in TO_REBUILD], 64))
check('a backup: the index as read, each entry it would replace as read, and the records it would rewrite',
      (bk['kind'], bk['version'], bk['index'] == before['INDEX'],
       [e['sample_name'] for e in bk['removed']], [e == before['INDEX']['runs'][FC.index(e['sample_name'])]
                                                   for e in bk['removed']],
       [p['bin_id'] for p in bk['purged']]),
      ('analysis-portal-backup', 1, True, TO_REBUILD, [True] * 4, ['M01', 'M03']))
both = sorted(set(decode_sidecars(before['M03'])) | set(decode_sidecars(before['M02'])))
check('... each with its plot data, its characterizations\' too, so a restore of it is whole',
      (plain(bk['purged'][0]['record']) == plain(before['M01']), sorted(decode_sidecars(bk['purged'][1]['record'])),
       {k: v for k, v in bk['purged'][1]['record'].items() if k not in ('sidecars', 'sidecar_bytes_by_bucket')}
       == {k: v for k, v in before['M03'].items() if k not in ('sidecars', 'sidecar_bytes_by_bucket')}),
      (True, both, True))
plans = admin._plan_all(before['INDEX'], [e for e in before['INDEX']['runs'] if e['sample_name'] in FC],
                        admin._plan_fc_one, hydrate=False, keep_records=False)
check('... the plans keep only the records the rebuild rewrites (a large store\'s break-ins are many)',
      [(p['entry']['sample_name'], p['status'], p['rewrite'], p['record'] is not None) for p in plans],
      [(Q, 'rebuild', True, True), (R, 'rebuild', True, True), (K, 'rebuild', False, False),
       (D, 'rebuild', False, False), (E, 'current', False, False), (C, 'current', False, False)])
st.fail[('GET', 'M02')] = 'gateway timeout'
jsonbin._block_cache.clear()
check('... a characterization\'s plot data that cannot be read for the backup: nothing prepared, said so',
      refused(lambda: admin.rebuild_fuel_cell(prepare=True)),
      f'{R}: its plot data could not all be read for the backup (RuntimeError: detail bin M03: its bol plot data '
      f'(bin M02) could not be read: gateway timeout), so nothing was written. Try again.')
st.fail.clear()
check('... saying it is the fuel-cell rebuild\'s, what it holds, and how to undo one',
      ('fuel-cell rebuild' in bk['about'], 'A record it left as it was is not in it' in bk['about'],
       'write these records and entries back' in bk['about']), (True, True, True))


# ── 4. Apply ─────────────────────────────────────────────────────────────────────────────────────────────────────
print('4. apply')
st = install()
before = copy.deepcopy(st.bins)
prep = admin.rebuild_fuel_cell(prepare=True)
st.calls.clear()
res = admin.rebuild_fuel_cell(apply=True, keys=prep['keys'], token=prep['token'])
check('rebuilt four, none failed', (res['rebuilt'], res['applied'], res['failed'], res.get('error')),
      (4, True, [], None))
check('writes the two records it re-files, then the index once: no characterization\'s bin, nothing created or '
      'deleted', st.writes(), [('PUT', 'M01'), ('PUT', 'M03'), ('PUT', 'INDEX')])
check('... reading each record it rewrites once, under the lock, the bins it lists with it',
      sorted(b for b in st.reads() if b != 'INDEX'), sorted(SCEN[s]['bin_id'] for s in TO_REBUILD))
check('every fuel-cell entry\'s units are what today\'s push of the same runs stores',
      [s for s in FC if canon(st.entry(s)['Data']) != canon(SCEN[s]['now'])], [])
check('... in a push\'s order', [s for s in FC if st.entry(s)['Data'] != SCEN[s]['now']], [])
check('... and everything else in each entry as it was',
      [s for s in FC if {k: v for k, v in st.entry(s).items() if k != 'Data'}
       != {k: v for k, v in before['INDEX']['runs'][FC.index(s)].items() if k != 'Data'}], [])
check('the current entries and every electrolyzer entry untouched',
      [e for e in st.bins['INDEX']['runs'] if e['sample_name'] not in TO_REBUILD]
      == [e for e in before['INDEX']['runs'] if e['sample_name'] not in TO_REBUILD], True)
check('each bin but the two records as it was',
      sorted(b for b in before if b != 'INDEX' and st.bins[b] != before[b]), ['M01', 'M03'])
check('Q\'s record: each plot under its own file\'s step', steps_filed(st.bins['M01']),
      {'activation_b1_Synth-Q_BreakIn_80Cell-100RH_1.5WH2-2.0WA': 'b1',
       'activation_b2_Synth-Q_BreakIn_80Cell-100RH_1.5WH2-2.0WA': 'b2', 'activation_sequential': '',
       'ecsa_b3_Synth-Q_ECSA_80Cell-100RH_0.05WH2-0.05WN2': 'b3', 'ecsa_batch_overlay': ''})


def without_steps(rec):
    rec = plain(copy.deepcopy(rec))
    for plots in rec['metrics'].values():
        for m in plots.values():
            m.get('conditions', {}).pop('step', None)
    return rec


check('... and nothing else in it changed: the same plots, values and plot data, their other conditions too',
      [without_steps(st.bins[b]) == without_steps(before[b]) for b in ('M01', 'M03')], [True, True])
hyd = jsonbin.fetch_detail_bin('M03')
check('R\'s record still lists its characterization\'s bin, and a full read gets every plot\'s data back',
      ([r['bin'] for r in st.bins['M03']['sidecar_blocks']], sorted(decode_sidecars(hyd)),
       hyd['metrics']['activation'] == before['M03']['metrics']['activation']),
      (['M02'], sorted(set(decode_sidecars(stored(FIX['records']['M03']))) | set(decode_sidecars(
          stored(FIX['records']['M02'])))), True))
st.calls.clear()
again = admin.rebuild_fuel_cell()
check('a second scan: nothing to rebuild, every fuel-cell sample current (the six, and the electrolyzer eras\' '
      'one), nothing written', (again['total'], again['current'], st.writes()), (0, len(FC) + 1, []))
check('the old prepare cannot be applied again', refused(lambda: admin.rebuild_fuel_cell(
    apply=True, keys=prep['keys'], token=prep['token'])),
    'The store changed after the backup was taken, so nothing was written. Scan again.')
check('... and wrote nothing', st.writes(), [])


# ── 5. Beside the electrolyzer rebuild ───────────────────────────────────────────────────────────────────────────
print('5. beside the electrolyzer rebuild')


def elx_rebuild():
    p = admin.rebuild_electrolyzer(prepare=True)
    return admin.rebuild_electrolyzer(apply=True, keys=p['keys'], token=p['token']) if p['keys'] else p


def elx_part(st):
    return ([e for e in st.bins['INDEX']['runs'] if e['sample_name'] not in FC],
            {b: plain(st.bins[b]) for b in ELX['records']})


only = install()
elx_rebuild()
alone = elx_part(only)
st = install()
rebuild()
elx_rebuild()
check('the electrolyzer rebuild does the same after the fuel-cell rebuild as without it', elx_part(st) == alone,
      True)
check('... and leaves the fuel-cell entries as the fuel-cell rebuild left them',
      [s for s in FC if canon(st.entry(s)['Data']) != canon(SCEN[s]['now'])], [])
st.calls.clear()
after = admin.rebuild_fuel_cell()
check('after both, the fuel-cell rebuild finds nothing; the one sample the electrolyzer rebuild left as stored '
      'stays left to it', (after['total'], [x['sample_name'] for x in after['left_for_electrolyzer']], st.writes()),
      (0, ['260714_E0ONE'], []))
check('... nor the electrolyzer rebuild', admin.rebuild_electrolyzer()['total'], 0)

# A sample of both kinds: an electrolyzer cell stored under today's rules, and K's break-ins as December 9's code
# left them. Its electrolyzer units are kept as they are, where they are; its fuel-cell ones are rebuilt.
st = install()
elx_rebuild()
P1 = '260811_E2P1'
pe = st.entry(P1)
k_rec = stored(FIX['records']['S01'])
st.bins[pe['bin_id']] = merge_detail_record(st.bins[pe['bin_id']], k_rec)
elx_units = copy.deepcopy(pe['Data'])
pe['Data'] = elx_units + copy.deepcopy(FIX['index']['runs'][FC.index(K)]['Data'])
st.calls.clear()
prev = admin.rebuild_fuel_cell()
check('a sample of both kinds, its electrolyzer part current: to rebuild', [r['sample_name'] for r in prev['entries']],
      TO_REBUILD + [P1])
pushed = merged_entry_units(copy.deepcopy(pe), st.bins[pe['bin_id']], pe['bin_id'])['Data']
rebuild()
check('... its units as a push leaves them, in its order: the break-ins with their values, the electrolyzer units '
      'as they were', (st.entry(P1)['Data'] == pushed, canon([u for u in st.entry(P1)['Data']
                                                               if admin._elx_unit(u['Analysis'])]) == canon(elx_units),
                       [(u['Analysis'], u['step'], sorted(u.get('key_values') or {})) for u in st.entry(P1)['Data']
                        if not admin._elx_unit(u['Analysis'])]),
      (True, True, [('activation', 'b1', ['Duration', 'V @ j_max', 'j_max']),
                    ('activation', 'b2', ['Duration', 'V @ j_max', 'j_max'])]))
check('... its record not written (nothing in it re-filed)', ('PUT', pe['bin_id']) in st.writes(), False)

# The other way round: K's break-ins stored first, the electrolyzer cell merged in after, as a push merges one.
st = install()
elx_rebuild()
pe = st.entry(P1)
st.bins[pe['bin_id']] = merge_detail_record(stored(FIX['records']['S01']), st.bins[pe['bin_id']])
pe['Data'] = copy.deepcopy(FIX['index']['runs'][FC.index(K)]['Data']) + pe['Data']
pushed = merged_entry_units(copy.deepcopy(pe), st.bins[pe['bin_id']], pe['bin_id'])['Data']
check('... stored fuel cell first: rebuilt, in a push\'s order (its break-ins first, as its record files them)',
      (P1 in [r['sample_name'] for r in admin.rebuild_fuel_cell()['entries']], rebuild()[1]['rebuilt'],
       st.entry(P1)['Data'] == pushed, admin._elx_unit(st.entry(P1)['Data'][0]['Analysis'])), (True, 5, True, False))

# An old unit the record still files but no longer builds (the stitched figure's, under an earlier rule): kept, where
# a push keeps it, before the units it builds.
st = install(elx=False)
st.entry(K)['Data'] = [{'Analysis': 'activation', 'step': ''}] + st.entry(K)['Data']
pushed = merged_entry_units(copy.deepcopy(st.entry(K)), st.bins['S01'], 'S01')['Data']
rebuild()
check('an old unit its record still files, though it builds none: kept first, as a push keeps it',
      (st.entry(K)['Data'] == pushed, st.entry(K)['Data'][0]), (True, {'Analysis': 'activation', 'step': ''}))

# The same sample with an electrolyzer unit under earlier rules: left to the electrolyzer rebuild, untouched.
st = install()
elx_rebuild()
pe = st.entry(P1)
st.bins[pe['bin_id']] = merge_detail_record(st.bins[pe['bin_id']], k_rec)
pe['Data'] = [{'Analysis': 'elx_model_fit', 'step': ''}] + pe['Data'] + copy.deepcopy(
    FIX['index']['runs'][FC.index(K)]['Data'])
kept = copy.deepcopy(pe)
prev = admin.rebuild_fuel_cell()
check('... an electrolyzer unit under earlier rules beside them: left to the electrolyzer rebuild',
      (P1 in [x['sample_name'] for x in prev['left_for_electrolyzer']], P1 in [r['sample_name'] for r in
                                                                             prev['entries']]), (True, False))
rebuild()
check('... and left as it was', st.entry(P1) == kept, True)

# An entry an electrolyzer script wrote last, its units fuel-cell ones: scanned, from what the index says.
st = install(elx=False)
st.entry(K)['script'] = 'Electrolyzer Pol Curve'
st.bins['S01']['script'] = 'Electrolyzer Pol Curve'
prev = admin.rebuild_fuel_cell()
check('an entry an electrolyzer script stored last, holding fuel-cell units and no electrolyzer runs the '
      'electrolyzer rebuild would change: scanned, and rebuilt',
      ('S01' in st.reads(), [x['sample_name'] for x in prev['left_for_electrolyzer']],
       K in [r['sample_name'] for r in prev['entries']]), (True, [], True))
check('... an entry of electrolyzer units alone is not read', admin._may_be_fuel_cell(
    {'script': 'Electrolyzer Pol Curve', 'Data': [{'Analysis': 'elx_eis', 'step': 'a1'}]}), False)


# What tells the rebuild a sample holds electrolyzer runs: each sign alone.
E0 = next(e for e in ELX['index']['runs'] if e['sample_name'] == '260714_E0ONE')
fc_entry, fc_rec = FIX['index']['runs'][FC.index(K)], stored(FIX['records']['S01'])
signs = {
    'nothing but fuel-cell runs': (fc_entry, fc_rec),
    'the script that stored the entry last': (dict(fc_entry, script='Electrolyzer Durability'), fc_rec),
    '... or the record': (fc_entry, dict(fc_rec, script='Electrolyzer Pol Curve')),
    '... or any of the record\'s runs': (fc_entry, dict(fc_rec, jobs=[{'script': 'Electrolyzer Pol Curve'}])),
    'a bucket of theirs': (fc_entry, dict(fc_rec, metrics=dict(fc_rec['metrics'], elx_eis={}))),
    'a unit of theirs': (dict(fc_entry, Data=fc_entry['Data'] + [{'Analysis': 'elx_eis', 'step': 'a1'}]), fc_rec),
    'a plot type they had before their own buckets, filed in a fuel-cell one':
        (dict(E0, script='FC Polarization Curve'), dict(stored(ELX['records'][E0['bin_id']]),
                                                         script='FC Polarization Curve', jobs=[])),
}
check('a sample holds electrolyzer runs: by each sign alone', {k: admin._holds_electrolyzer(*v)
                                                                 for k, v in signs.items()},
      {k: k != 'nothing but fuel-cell runs' for k in signs})
st = install()
e0 = st.entry('260714_E0ONE')
e0['script'] = st.bins[e0['bin_id']]['script'] = 'FC Polarization Curve'
check('... so an entry from the morning electrolyzer runs had no buckets of their own, a fuel-cell script storing '
      'it last, is left to the electrolyzer rebuild', '260714_E0ONE' in [
          x['sample_name'] for x in admin.rebuild_fuel_cell()['left_for_electrolyzer']], True)


# ── 6. What is left as stored ────────────────────────────────────────────────────────────────────────────────────
print('6. what is left as stored')
st = install(elx=False)
st.fail[('GET', 'S01')] = 'gateway timeout'
prev = admin.rebuild_fuel_cell()
check('a record that cannot be read: reported, the rest go on',
      ([(u['sample_name'], u['error']) for u in prev['unreadable']], [r['sample_name'] for r in prev['entries']]),
      ([(K, 'could not read the record (RuntimeError: gateway timeout)')], [Q, R, D]))
prep, res = rebuild()
check('... and left as it is', (res['rebuilt'], st.entry(K) == FIX['index']['runs'][FC.index(K)]), (3, True))

st = install(elx=False)
st.bins['INDEX']['runs'].append(dict(copy.deepcopy(st.entry(K)), sample_name='261211_Synth-K2'))
prev = admin.rebuild_fuel_cell()
check('two entries naming one bin: both reported, neither rebuilt',
      ([u['sample_name'] for u in prev['unreadable']], [r['sample_name'] for r in prev['entries']]),
      ([K, '261211_Synth-K2'], [Q, R, D]))

st = install(elx=False)
limit, sized = jsonbin.MAX_BODY_BYTES, admin._index_size
# The records over the limit, the index taken as fitting (its own limit is checked below).
jsonbin.MAX_BODY_BYTES = 100
admin._index_size = lambda index, plans: dict(sized(index, plans), after=0, room=0)
try:
    prep, res = rebuild()
finally:
    jsonbin.MAX_BODY_BYTES, admin._index_size = limit, sized
check('a record over the size limit once re-filed: left as it is, entry and all, and reported',
      ([x['sample_name'] for x in prep['too_large']], [isinstance(x['body_bytes'], int) for x in prep['too_large']],
       st.entry(Q) == FIX['index']['runs'][0], ('PUT', 'M01') in st.writes()), ([Q, R], [True, True], True, False))
check('... one not re-filed is rebuilt all the same: its record is not written', (res['rebuilt'], [
    canon(st.entry(s)['Data']) == canon(SCEN[s]['now']) for s in (K, D)]), (2, [True, True]))

st = install(elx=False)
prep = admin.rebuild_fuel_cell(prepare=True)
st.fail[('PUT', 'M01')] = 'gateway timeout'
res = admin.rebuild_fuel_cell(apply=True, keys=prep['keys'], token=prep['token'])
check('a record that cannot be written: reported, its entry left; the rest rebuilt, the index written once',
      ([(f['sample_name'], f['error']) for f in res['failed']], res['rebuilt'],
       st.entry(Q) == FIX['index']['runs'][0], [w for w in st.writes() if w[1] == 'INDEX']),
      ([(Q, 'RuntimeError: gateway timeout')], 3, True, [('PUT', 'INDEX')]))
st.fail.clear()
check('... and a second run rebuilds it', (rebuild()[1]['rebuilt'], canon(st.entry(Q)['Data']) ==
                                          canon(SCEN[Q]['now'])), (1, True))

st = install(elx=False)
prep = admin.rebuild_fuel_cell(prepare=True)
st.fail[('PUT', 'INDEX')] = 'gateway timeout'
res = admin.rebuild_fuel_cell(apply=True, keys=prep['keys'], token=prep['token'])
check('the index that cannot be written: the records re-filed, the entries not; said so',
      (res['rebuilt'], res.get('applied'), 'Scan and rebuild again to finish' in res.get('error', ''),
       [canon(st.entry(s)['Data']) == canon(SCEN[s]['now']) for s in TO_REBUILD]),
      (4, False, True, [False] * 4))
st.fail.clear()
prev = admin.rebuild_fuel_cell()
check('... the next scan finds the same four, their records already re-filed',
      ([r['sample_name'] for r in prev['entries']], [r['record_changed'] for r in prev['entries']]),
      (TO_REBUILD, [False] * 4))
rebuild()
check('... and finishes them', [canon(st.entry(s)['Data']) == canon(SCEN[s]['now']) for s in FC], [True] * 6)

st = install(elx=False)
# An index grown large by another sample's units, so that every record fits under a limit it outgrows.
st.bins['INDEX']['runs'].append({'sample_name': '260101_Synth-Big', 'script': 'Electrolyzer Pol Curve',
                                 'bin_id': 'BIG', 'Data': [{'Analysis': 'elx_eis', 'step': f'a{i}', 'Conditions': {
                                     'T_C': 80.0, 'V_setpoint': 250.0}, 'key_values': {'HFR': 0.0341}}
                                     for i in range(400)]})
prev = admin.rebuild_fuel_cell()
grown = prev['index_bytes']['after']
check('(every record re-filed fits under a limit the index outgrows)',
      max(len(json.dumps(normalise_steps(st.bins[b]), ensure_ascii=False).encode()) for b in ('M01', 'M03'))
      < prev['index_bytes']['now'] < grown, True)
jsonbin.MAX_BODY_BYTES = grown + 8000
try:
    check('an index that would grow to the limit less what a push needs: prepared', admin.rebuild_fuel_cell(
        prepare=True)['keys'] != [], True)
finally:
    jsonbin.MAX_BODY_BYTES = limit
jsonbin.MAX_BODY_BYTES = grown + 8000 - 1
try:
    check('... a byte closer: the preview says so', (lambda s_: s_['after'] > s_['room'])(
        admin.rebuild_fuel_cell()['index_bytes']), True)
    check('... prepare refuses', refused(lambda: admin.rebuild_fuel_cell(prepare=True)),
          f'The index would grow to {grown:,} B, within 8,000 B of the {grown + 8000 - 1:,} B the store takes in one '
          f'write, which a push needs room in, so nothing was written.')
finally:
    jsonbin.MAX_BODY_BYTES = limit
prep = admin.rebuild_fuel_cell(prepare=True)
st.calls.clear()
jsonbin.MAX_BODY_BYTES = grown + 8000 - 1
try:
    check('... and so does apply, if it grew past it since, before any record is written',
          (refused(lambda: admin.rebuild_fuel_cell(apply=True, keys=prep['keys'], token=prep['token'])) is not None,
           st.writes()), (True, []))
finally:
    jsonbin.MAX_BODY_BYTES = limit

st = install(elx=False)
prep = admin.rebuild_fuel_cell(prepare=True)
st.fail[('GET', 'S01')] = 'gateway timeout'
st.calls.clear()
check('a record that cannot be read under the lock: named, and nothing written',
      (refused(lambda: admin.rebuild_fuel_cell(apply=True, keys=prep['keys'], token=prep['token'])), st.writes()),
      (f'{K}: could not read the record (RuntimeError: gateway timeout) — so nothing was written. Scan again.', []))

st = install(elx=False)
prep = admin.rebuild_fuel_cell(prepare=True)
st.fail[('PUT', 'M01')] = st.fail[('PUT', 'M03')] = 'gateway timeout'
st.fail[('PUT', 'INDEX')] = 'gateway timeout'
res = admin.rebuild_fuel_cell(apply=True, keys=prep['keys'], token=prep['token'])
check('the index that cannot be written after no record was: said so, not counted as records rewritten',
      res.get('error'), 'The index could not be written (RuntimeError: gateway timeout), so nothing was rebuilt. '
                        'Scan and rebuild again.')

st = install(elx=False)
st.entry(E).pop('Data')
st.bins['S04']['metrics'], st.bins['S04']['summary'] = {}, []
prev = admin.rebuild_fuel_cell()
check('an entry with no units, whose record builds none: current, not given an empty list',
      (E in [r['sample_name'] for r in prev['entries']], [u['sample_name'] for u in prev['unreadable']],
       prev['current']), (False, [], 2))

# Restore from this backup: a record the rebuild rewrote comes back whole; one it left is not in it.
st = install(elx=False, creates=True)
prep, res = rebuild()
bk = prep['backup']
keys = {s: next(admin._key(e) for e in st.bins['INDEX']['runs'] if e['sample_name'] == s) for s in (R, K)}
admin.delete_samples([keys[R], keys[K]], purge=True, apply=True)
info = {i['sample_name']: (i['state'], i['has_record']) for i in admin.inspect_backup(bk)['items']}
check('after both are purged: R, whose record the rebuild rewrote, can be restored; K, whose it did not, cannot',
      (info[R], info[K], 'M02' in st.bins), (('purged', True), ('lost', False), False))
out = admin.restore_backup(bk, [R], apply=True)
back = jsonbin.fetch_detail_bin(out['restoring'][0]['new_bin_id'])
check('... R restored whole: every plot with its data, its BOL break-ins\' in a characterization bin of its own',
      (sorted(decode_sidecars(back)), len(back.get('sidecar_blocks') or [])), (both, 1))
check('... as it was before the rebuild (the backup holds it so), which a rebuild sets right again',
      (sorted({u['step'] for u in st.entry(R)['Data'] if u['Analysis'] == 'ecsa'}),
       rebuild()[1]['rebuilt'], canon(st.entry(R)['Data']) == canon(SCEN[R]['now'])), (['q4'], 1, True))

st = install(elx=False)
prep = admin.rebuild_fuel_cell(prepare=True)
st.entry(K)['stand'] = 'Scribner 2'
st.calls.clear()
check('a sample changed after the backup: nothing written', (refused(lambda: admin.rebuild_fuel_cell(
    apply=True, keys=prep['keys'], token=prep['token'])), st.writes()),
    ('The store changed after the backup was taken, so nothing was written. Scan again.', []))
st = install(elx=False)
prep = admin.rebuild_fuel_cell(prepare=True)
st.bins['S01']['claims'] = [{'e': 'someone@example.com', 'at': '2026-12-17'}]
st.calls.clear()
check('... a record changed after the backup, its entry not: nothing written either',
      (refused(lambda: admin.rebuild_fuel_cell(apply=True, keys=prep['keys'], token=prep['token'])), st.writes()),
      ('The store changed after the backup was taken, so nothing was written. Scan again.', []))
check('apply without prepare: refused', refused(lambda: admin.rebuild_fuel_cell(apply=True)),
      'prepare the rebuild first: its backup has to be taken before anything is written')

st = install(elx=False)
held = []
real_locked = admin._samples_locked


@contextlib.contextmanager
def noting(names):
    held.append(sorted(names))
    with real_locked(names):
        yield


admin._samples_locked = noting
try:
    rebuild()
finally:
    admin._samples_locked = real_locked
check('apply holds the four samples it rewrites, no others', held, [sorted(TO_REBUILD)])

print(f'\n{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
