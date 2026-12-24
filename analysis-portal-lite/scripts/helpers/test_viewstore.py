"""
Offline harness for viewstore.py. JSONBin transport is mocked.

Run:  python3 scripts/helpers/test_viewstore.py
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.helpers import jsonbin, viewstore, xlsx_export  # noqa: E402
from scripts.helpers.record import encode_sidecars  # noqa: E402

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


# ─────────────────────────────────────────────────────────────────────
#  Fixtures
# ─────────────────────────────────────────────────────────────────────

def sidecar(plot_type, text=''):
    return {'plot_type': plot_type, 'data': {'axes': [{
        'texts': [{'text': text}] if text else [],
        'axhlines': [], 'axvlines': [],
        'lines': [{'x': [0, 1], 'y': [1, 0], 'label': 'L'}]}]}}


DETAILS = {
    'job-A': {
        'schema': 2, 'job_id': 'job-A', 'sample_name': '260126_FCS6',
        'script': 'FC Polarization Curve', 'timestamp': '2026-05-01T10:00:00Z',
        'metrics': {'polcurve': {
            'polcurve_b14_80C_100RH': {
                'conditions': {'step': 'b14', 'T_C': 80.0},
                'values': {'OCV': {'value': 0.95, 'unit': 'V'}}}}},
        'sidecars': encode_sidecars(
            {'polcurve_b14_80C_100RH': sidecar('polcurve', 'OCV = 0.95 V')}),
    },
    'job-B': {
        'schema': 2, 'job_id': 'job-B', 'sample_name': '260421_GSMA-Qual-1',
        'script': 'Fuel Cell Full Analysis', 'timestamp': '2026-07-22T22:26:04Z',
        'metrics': {
            'polcurve': {'polcurve_b4_80C_95RH': {
                'conditions': {'step': 'b4'}, 'values': {}}},
            # Cleaning metrics are present but its sidecar was excluded at
            # write time, so this plot must report renderable: False.
            'cleaning': {'cleaning_cycles_a4': {
                'conditions': {}, 'values': {'Cycles': 50.0}}},
        },
        'sidecars': encode_sidecars(
            {'polcurve_b4_80C_95RH': sidecar('polcurve')}),
    },
}

INDEX = {'schema': 2, 'runs': [
    {'job_id': 'job-A', 'sample_name': '260126_FCS6',
     'script': 'FC Polarization Curve', 'timestamp': '2026-05-01T10:00:00Z',
     'bin_id': 'BIN-A',
     'Data': [{'Analysis': 'polcurve', 'step': 'b14',
               'Conditions': {'T_C': 80.0}, 'key_values': {'OCV': 0.95}}]},
    {'job_id': 'job-B', 'sample_name': '260421_GSMA-Qual-1',
     'script': 'Fuel Cell Full Analysis', 'timestamp': '2026-07-22T22:26:04Z',
     'bin_id': 'BIN-B',
     'Data': [{'Analysis': 'polcurve', 'step': 'b4', 'Conditions': {}},
              {'Analysis': 'cleaning', 'step': '', 'Conditions': {}}]},
]}

BIN_TO_JOB = {'BIN-A': 'job-A', 'BIN-B': 'job-B'}
_calls = []


def mock_request(url, method='GET', body=None, extra_headers=None):
    _calls.append((method, url))
    for bin_id, job_id in BIN_TO_JOB.items():
        if f'/{bin_id}/' in url:
            return {'record': DETAILS[job_id], 'metadata': {}}
    return {'record': INDEX, 'metadata': {}}


jsonbin._request = mock_request
jsonbin._JSONBIN_BASE = 'https://api.jsonbin.io/v3/b'


def reset():
    viewstore.clear_cache()
    _calls.clear()


# ─────────────────────────────────────────────────────────────────────

print("listing and filters")
reset()
res = viewstore.list_runs()
check('all runs', res['total'], 2)
check('newest first', [r['job_id'] for r in res['runs']], ['job-B', 'job-A'])

check('sample substring', viewstore.list_runs(sample='GSMA')['total'], 1)
check('sample case-insensitive', viewstore.list_runs(sample='gsma')['total'], 1)
check('sample no match', viewstore.list_runs(sample='zzz')['total'], 0)
check('script exact', viewstore.list_runs(script='FC Polarization Curve')['total'], 1)
check('analysis present in Data',
      viewstore.list_runs(analysis='cleaning')['total'], 1)
check('analysis in both', viewstore.list_runs(analysis='polcurve')['total'], 2)
check('since filter', viewstore.list_runs(since='2026-06-01')['total'], 1)
check('until filter', viewstore.list_runs(until='2026-06-01')['total'], 1)
check('range excludes both',
      viewstore.list_runs(since='2026-06-01', until='2026-06-02')['total'], 0)
check('combined filters',
      viewstore.list_runs(sample='FCS6', analysis='polcurve')['total'], 1)

r = viewstore.list_runs(limit=1)
check('limit caps returned', r['returned'], 1)
check('limit preserves total', r['total'], 2)

print("ordering by experiment date")
# The index entries were analysed in one batch but the experiments span months,
# so ordering must follow run_date where it exists.
_orig = INDEX['runs']
INDEX['runs'] = [
    {'job_id': 'old-exp', 'sample_name': '260407_BM1', 'script': 'S',
     'timestamp': '2026-07-23T18:00:00Z', 'run_date': '2026-04-07',
     'bin_id': 'B1', 'Data': []},
    {'job_id': 'new-exp', 'sample_name': '260511_Gen2', 'script': 'S',
     'timestamp': '2026-07-22T10:00:00Z', 'run_date': '2026-05-11',
     'bin_id': 'B2', 'Data': []},
    {'job_id': 'undated', 'sample_name': 'NoPrefix', 'script': 'S',
     'timestamp': '2026-07-23T19:00:00Z', 'bin_id': 'B3', 'Data': []},
]
viewstore.clear_cache()
order = [r['job_id'] for r in viewstore.list_runs()['runs']]
check('newest experiment first, undated falls back to analysis date',
      order, ['undated', 'new-exp', 'old-exp'])
check_true('run_date beats a later analysis timestamp',
           order.index('new-exp') < order.index('old-exp'))
INDEX['runs'] = _orig
viewstore.clear_cache()

print("facets")
f = viewstore.list_runs()['facets']
check('sample facet', f['samples'], ['260126_FCS6', '260421_GSMA-Qual-1'])
check('analysis facet', f['analyses'], ['cleaning', 'polcurve'])
check('script facet', len(f['scripts']), 2)

print("index caching")
reset()
viewstore.list_runs()
n1 = len(_calls)
viewstore.list_runs()
viewstore.list_runs()
check('index fetched once within TTL', len(_calls), n1)
viewstore.list_runs(force=True)
check_true('force refetches', len(_calls) > n1)

print("detail fetch and cache")
reset()
d = viewstore.fetch_detail('job-A')
check('right record', d['job_id'], 'job-A')
n_after_first = len(_calls)
viewstore.fetch_detail('job-A')
check('second fetch served from cache', len(_calls), n_after_first)

stats = viewstore.cache_stats()
check('one cached', stats['detail_cached'], 1)
check('capacity reported', stats['detail_capacity'], viewstore.DETAIL_CACHE_SIZE)

raised = False
try:
    viewstore.fetch_detail('job-missing')
except KeyError:
    raised = True
check_true('unknown job raises KeyError', raised)

# LRU eviction: shrink the cache and confirm the oldest goes first.
orig = viewstore.DETAIL_CACHE_SIZE
viewstore.DETAIL_CACHE_SIZE = 1
reset()
viewstore.fetch_detail('job-A')
viewstore.fetch_detail('job-B')
check('evicted to capacity', viewstore.cache_stats()['detail_cached'], 1)
check_true('newest retained',
           any('BIN-B' in k for k in viewstore.cache_stats()['detail_keys']))
viewstore.DETAIL_CACHE_SIZE = orig

print("keying by bin id, sample and job")
reset()
# bin_id is unambiguous; sample_name and job_id resolve too.
check('resolve by bin id', viewstore.fetch_detail('BIN-A')['job_id'], 'job-A')
check('resolve by job id', viewstore.fetch_detail('job-A')['job_id'], 'job-A')
check('resolve by sample name',
      viewstore.fetch_detail('260126_FCS6')['job_id'], 'job-A')
raised = False
try:
    viewstore.fetch_detail('nothing-like-this')
except KeyError:
    raised = True
check_true('unknown key raises', raised)

# Merging rewrites a bin in place, so the cache must key on the entry's
# timestamp rather than treating detail records as immutable.
reset()
viewstore.fetch_detail('BIN-A')
n_before = len(_calls)
viewstore.fetch_detail('BIN-A')
check('unchanged entry is served from cache', len(_calls), n_before)
INDEX['runs'][0]['timestamp'] = '2026-08-01T00:00:00Z'   # simulate a merge
viewstore.clear_cache()
_calls.clear()
viewstore.fetch_detail('BIN-A')
first = len(_calls)
INDEX['runs'][0]['timestamp'] = '2026-08-02T00:00:00Z'   # merged again
viewstore._index_cache['at'] = 0                          # index TTL expires
viewstore.fetch_detail('BIN-A')
check_true('a merged bin is re-read rather than served stale',
           len(_calls) > first)
INDEX['runs'][0]['timestamp'] = '2026-05-01T10:00:00Z'
reset()

print("a durability record's characterizations, from their own bins")
# A record that lists characterization bins is read whole: its own plots and
# every measurement's. One whose bin cannot be read has its plots listed but
# not drawn, and is not kept, so the next read tries again.
DUR_MAIN = {
    'schema': 2, 'job_id': 'job-D', 'sample_name': '260601_DUR-1', 'script': 'FC Durability',
    'timestamp': '2026-08-02T00:00:00Z',
    'metrics': {'fc_durability': {'260601_DUR-1-FCDurability-fcdur_timeline': {'conditions': {}, 'values': {}}},
                'polcurve': {'260601_DUR-1-FCDurability-polcurve_a6_bol_S': {
                    'conditions': {'step': 'bol-a6'}, 'values': {}},
                             '260601_DUR-1-FCDurability-polcurve_c5_2h_S': {
                    'conditions': {'step': '2h-c5'}, 'values': {}}}},
    'sidecars': encode_sidecars({'260601_DUR-1-FCDurability-fcdur_timeline': sidecar('fcdur_timeline')}),
    jsonbin.BLOCKS_KEY: [
        {'block': '2h', 'part': 1, 'bin': 'BLK-2H', 'hash': 'h2', 'plots': ['260601_DUR-1-FCDurability-polcurve_c5_2h_S']},
        {'block': 'bol', 'part': 1, 'bin': 'BLK-BOL', 'hash': 'hb', 'plots': ['260601_DUR-1-FCDurability-polcurve_a6_bol_S']}],
}
BLOCK_BINS = {
    'BLK-2H': {'kind': jsonbin.BLOCK_KIND, 'block': '2h', 'part': 1,
               'sidecars': encode_sidecars({'260601_DUR-1-FCDurability-polcurve_c5_2h_S': sidecar('polcurve', 'OCV = 0.93 V')})},
    'BLK-BOL': {'kind': jsonbin.BLOCK_KIND, 'block': 'bol', 'part': 1,
                'sidecars': encode_sidecars({'260601_DUR-1-FCDurability-polcurve_a6_bol_S': sidecar('polcurve', 'OCV = 0.95 V')})},
}
unreadable = set()


def mock_with_blocks(url, method='GET', body=None, extra_headers=None):
    for b, rec in BLOCK_BINS.items():
        if f'/{b}/' in url:
            _calls.append((method, url))
            if b in unreadable:
                raise RuntimeError(f'JSONBin HTTP 404 on GET {url}')
            return {'record': rec, 'metadata': {}}
    if '/BIN-D/' in url:
        _calls.append((method, url))
        return {'record': DUR_MAIN, 'metadata': {}}
    return mock_request(url, method, body, extra_headers)


INDEX['runs'].append({'job_id': 'job-D', 'sample_name': '260601_DUR-1', 'script': 'FC Durability',
                      'timestamp': '2026-08-02T00:00:00Z', 'bin_id': 'BIN-D', 'Data': []})
jsonbin._request = mock_with_blocks
try:
    reset()
    jsonbin._block_cache.clear()
    from scripts.helpers.record import decode_sidecars as _dec
    whole = viewstore.fetch_detail('BIN-D')
    check('read whole: the record\'s own plot data and each characterization\'s',
          sorted(_dec(whole)), sorted(['260601_DUR-1-FCDurability-fcdur_timeline',
                                       '260601_DUR-1-FCDurability-polcurve_a6_bol_S',
                                       '260601_DUR-1-FCDurability-polcurve_c5_2h_S']))
    check('... every plot drawable', [p_['renderable'] for p_ in viewstore.run_plots('BIN-D')], [True] * 3)
    reset()
    jsonbin._block_cache.clear()
    unreadable.add('BLK-2H')
    part = viewstore.fetch_detail('BIN-D')
    n_part = len(_calls)
    viewstore.fetch_detail('BIN-D')
    check('a characterization that cannot be read: named, its plots listed but not drawn, '
          'the record read again next time',
          ([m['block'] for m in part.get('sidecars_missing') or []],
           {p_['plot']: p_['renderable'] for p_ in viewstore.run_plots('BIN-D')}
           ['260601_DUR-1-FCDurability-polcurve_c5_2h_S'],
           len(_calls) > n_part, viewstore.cache_stats()['detail_cached']),
          (['2h'], False, True, 0))
    unreadable.clear()
    viewstore.fetch_detail('BIN-D')
    n_ok = len(_calls)
    viewstore.fetch_detail('BIN-D')
    check('... and kept once it is read whole', (len(_calls), viewstore.cache_stats()['detail_cached']),
          (n_ok, 1))
finally:
    jsonbin._request = mock_request
    INDEX['runs'].pop()
    unreadable.clear()
    reset()

print("a chart's read of a long test: its own record, and the bins that hold what is drawn")
# Two long tests, a short one and an unreadable one, on a store that says what
# it was asked for, and how much at once.
import tempfile as _tf  # noqa: E402
import threading as _threading  # noqa: E402
import time as _time  # noqa: E402
from concurrent.futures import ThreadPoolExecutor as _pool  # noqa: E402

LONG = '260602_LONG-{}-FCDurability-'
OCV_ASK = {'analysis': 'fc_durability', 'step': '', 'plot_type': 'fcdur_ocv_vs_time', 'full': True}


def curve_of(plot_type, y):
    sc = sidecar(plot_type)
    sc['data']['axes'][0]['lines'][0]['y'] = [y, 0]
    return sc


def long_test(i, blocks=('bol', '2h', '10h')):
    """(record, its bins) of a test whose OCV starts at `i`, a pol curve and an
    EIS measured at each of `blocks`."""
    p = LONG.format(i)
    bins, refs, files = {}, [], {'polcurve': {}, 'eis': {}}
    for n, b in enumerate(blocks):
        held = {f'{p}polcurve_c5_{b}_S': curve_of('polcurve', i + (n + 1) / 10),
                f'{p}eis_c5_{b}_S': curve_of('eis', i + (n + 1) / 100)}
        for name, sc in held.items():
            files[sc['plot_type']][name] = {'conditions': {'step': f'{b}-c5'}, 'values': {}}
        bins[f'BLK-{i}-{b}'] = {'kind': jsonbin.BLOCK_KIND, 'block': b, 'part': 1, 'sidecars': encode_sidecars(held)}
        refs.append({'block': b, 'part': 1, 'bin': f'BLK-{i}-{b}', 'hash': f'{i}{b}', 'plots': sorted(held)})
    own = {f'{p}fcdur_timeline': curve_of('fcdur_timeline', i), f'{p}fcdur_ocv_vs_time': curve_of('fcdur_ocv_vs_time', i)}
    return {'schema': 2, 'job_id': f'job-L{i}', 'sample_name': f'260602_LONG-{i}', 'script': 'FC Durability',
            'timestamp': f'2026-12-1{i}T00:00:00Z',
            'metrics': {'fc_durability': {n: {'conditions': {}, 'values': {}} for n in own}, **files},
            'sidecars': encode_sidecars(own), jsonbin.BLOCKS_KEY: refs}, bins


STORE, READ, OUT_NOW, MOST, LAG = {}, [], [0], [0], [0.0]
_lk = _threading.Lock()


def slow_store(url, method='GET', body=None, extra_headers=None):
    bid = url.rstrip('/').replace('/latest', '').split('/')[-1]
    with _lk:
        READ.append(bid)
        OUT_NOW[0] += 1
        MOST[0] = max(MOST[0], OUT_NOW[0])
    try:
        _time.sleep(LAG[0])
        if bid in unreadable:
            raise RuntimeError('JSONBin call failed after 3 attempts: timed out')
        return {'record': STORE.get(bid, LONG_INDEX), 'metadata': {}}
    finally:
        with _lk:
            OUT_NOW[0] -= 1


LONG_INDEX = {'schema': 2, 'runs': []}
for i in range(1, 7):
    STORE[f'BIN-L{i}'], more = long_test(i)
    STORE.update(more)
    LONG_INDEX['runs'].append({'job_id': f'job-L{i}', 'sample_name': f'260602_LONG-{i}', 'script': 'FC Durability',
                               'timestamp': f'2026-12-1{i}T00:00:00Z', 'bin_id': f'BIN-L{i}', 'Data': []})


def cold():
    reset()
    jsonbin._block_cache.clear()
    READ.clear()
    MOST[0] = 0


def first_y(answer):
    return [s['axes'][0]['lines'][0]['y'][0] for s in answer['series']]


def bins_read():
    return sorted(b for b in READ if b in STORE)


jsonbin._request = slow_store
try:
    cold()
    got = viewstore.plot_series_batch([dict(OCV_ASK, key='BIN-L1')])
    check("a test's OCV: its own record is all that is read", (first_y(got), got['missing'], bins_read()),
          ([1], [], ['BIN-L1']))
    READ.clear()
    viewstore.plot_series_batch([dict(OCV_ASK, key='BIN-L1')])
    check('... and nothing the next time', READ, [])
    cold()
    got = viewstore.plot_series_batch([{'key': 'BIN-L1', 'analysis': 'polcurve', 'step': '2h-c5'}])
    check("one characterization's curve: the bin it is in as well, and no other",
          (first_y(got), bins_read()), ([1.2], ['BIN-L1', 'BLK-1-2h']))
    got = viewstore.plot_series_batch([{'key': 'BIN-L1', 'plot': LONG.format(1) + 'eis_c5_10h_S'}])
    check('... asked for by its name too', (first_y(got), bins_read()), ([1.03], ['BIN-L1', 'BLK-1-10h', 'BLK-1-2h']))
    cold()
    every = [{'key': 'BIN-L1', 'analysis': a, 'step': f'{b}-c5'} for b in ('10h', 'bol', '2h') for a in ('eis', 'polcurve')]
    n_bins, _of_bin = [], jsonbin.decode_sidecars
    jsonbin.decode_sidecars = lambda d: (n_bins.append(1), _of_bin(d))[1]
    got = viewstore.plot_series_batch(every + [dict(OCV_ASK, key='BIN-L1')])
    jsonbin.decode_sidecars = _of_bin
    check('all of them and its OCV, in the order asked: each bin read once, and decoded once',
          (first_y(got), bins_read(), len(n_bins)), ([1.03, 1.3, 1.01, 1.1, 1.02, 1.2, 1],
                                                     ['BIN-L1', 'BLK-1-10h', 'BLK-1-2h', 'BLK-1-bol'], 3))
    whole = _dec(jsonbin.fetch_detail_bin('BIN-L1'))
    check('... the curves a whole read of the record gives', first_y(got)[:6],
          [whole[f"{LONG.format(1)}{s['analysis']}_c5_{s['step'].split('-')[0]}_S"]['data']['axes'][0]['lines'][0]['y'][0]
           for s in every])
    cold()
    asks = [dict(OCV_ASK, key='BIN-L2'), {'key': 'BIN-L2', 'analysis': 'polcurve', 'step': 'bol-c5', 'plot_type': 'polcurve', 'every': True}]
    check("every plot of a type in a characterization's unit: the bin it is in",
          (first_y(viewstore.plot_series_batch(asks)), bins_read()), ([2, 2.1], ['BIN-L2', 'BLK-2-bol']))

    # a bin a later analysis displaced a plot in is kept for another it still holds, listed before the new one (_carried)
    was = STORE['BIN-L3']
    p3 = LONG.format(3)
    STORE['BLK-3-new'] = {'kind': jsonbin.BLOCK_KIND, 'block': 'bol', 'part': 1,
                          'sidecars': encode_sidecars({f'{p3}polcurve_c5_bol_S': curve_of('polcurve', 33)})}
    STORE['BIN-L3'] = dict(was, **{jsonbin.BLOCKS_KEY: was[jsonbin.BLOCKS_KEY] + [
        {'block': 'bol', 'part': 1, 'bin': 'BLK-3-new', 'hash': 'n', 'plots': [f'{p3}polcurve_c5_bol_S']}]})
    STORE['BIN-L3']['metrics'] = dict(was['metrics'], eis={n: v for n, v in was['metrics']['eis'].items() if '2h' not in n})
    pol3, eis3, gone3 = ({'key': 'BIN-L3', 'plot': p3 + n} for n in ('polcurve_c5_bol_S', 'eis_c5_bol_S', 'eis_c5_2h_S'))
    for order in ((pol3, eis3), (eis3, pol3)):
        cold()
        got = viewstore.plot_series_batch(list(order))
        check('a plot analysed again is read from the later of the two bins that list it, whichever is read first',
              {s['plot'][len(p3):]: s['axes'][0]['lines'][0]['y'][0] for s in got['series']},
              {'polcurve_c5_bol_S': 33, 'eis_c5_bol_S': 3.01})
    got = viewstore.plot_series_batch([gone3])
    check('... and one the record no longer files is not stored, whatever a bin still holds',
          (got['series'], [m['reason'] for m in got['missing']]), ([], ['no stored plot data']))

    # a characterization past the transport limit is in parts, each listing its own plots
    keep4, p4 = STORE['BIN-L4'], LONG.format(4)
    refs4 = [r for r in keep4[jsonbin.BLOCKS_KEY] if r['block'] != '2h']
    for part, (name, y) in enumerate(((f'{p4}eis_c5_2h_S', 4.5), (f'{p4}polcurve_c5_2h_S', 4.6)), 1):
        STORE[f'BLK-4-part{part}'] = {'kind': jsonbin.BLOCK_KIND, 'block': '2h', 'part': part, 'sidecars': encode_sidecars({name: curve_of(name[len(p4):].split('_')[0], y)})}
        refs4.append({'block': '2h', 'part': part, 'bin': f'BLK-4-part{part}', 'hash': str(part), 'plots': [name]})
    STORE['BIN-L4'] = dict(keep4, **{jsonbin.BLOCKS_KEY: refs4})
    for part, (analysis, y) in enumerate((('eis', 4.5), ('polcurve', 4.6)), 1):
        cold()
        got = viewstore.plot_series_batch([{'key': 'BIN-L4', 'analysis': analysis, 'step': '2h-c5'}])
        check(f'a characterization in two parts: a plot is read from the part it is in ({part})', (first_y(got), bins_read()), ([y], ['BIN-L4', f'BLK-4-part{part}']))
    STORE['BIN-L4'] = keep4
    # an old record's plot data is not packed, so read as it is: what is read beside it is not put into the record kept
    keep5 = STORE['BIN-L5']
    STORE['BIN-L5'] = dict(keep5, sidecars=_dec(keep5))
    cold()
    viewstore.plot_series_batch([{'key': 'BIN-L5', 'analysis': 'polcurve', 'step': '2h-c5'}])
    check('a record kept is left as it was read', sorted(viewstore.fetch_record_light('BIN-L5')[1]['sidecars']), sorted(_dec(keep5)))
    STORE['BIN-L5'] = keep5

    # what could not be read says so, and is read again
    cold()
    unreadable.add('BLK-1-2h')
    asks = [{'key': 'BIN-L1', 'analysis': 'polcurve', 'step': '2h-c5'}, {'key': 'BIN-L1', 'analysis': 'polcurve', 'step': 'bol-c5'},
            {'key': 'BIN-L1', 'analysis': 'eis', 'step': '2h-c5'}, dict(OCV_ASK, key='BIN-L1')]
    got = viewstore.plot_series_batch(asks)
    check('a characterization that cannot be read: its curves say why, none that they are not stored; the rest are drawn',
          (first_y(got), [(m['step'], m['analysis'], m['reason']) for m in got['missing']]),
          ([1.1, 1], [('2h-c5', a, 'RuntimeError: JSONBin call failed after 3 attempts: timed out') for a in ('polcurve', 'eis')]))
    check('... it is tried once, not once a curve', READ.count('BLK-1-2h'), 1)
    got = viewstore.plot_series_batch([{'key': 'BIN-L1', 'analysis': 'polcurve', 'step': '2h-c5', 'plot_type': 'polcurve', 'every': True}])
    check('... every plot of a type in it too', (got['series'], [m['reason'][-9:] for m in got['missing']]), ([], ['timed out']))
    unreadable.clear()
    READ.clear()
    got = viewstore.plot_series_batch(asks)
    check('... and is read when next asked for, with the record that lists it', (first_y(got), got['missing'], READ),
          ([1.2, 1.1, 1.02, 1], [], ['BIN-L1', 'BLK-1-2h']))
    # analysed again, its index entry not written (a push that failed, or is under way): the bin it had is gone
    keep1, p1 = STORE['BIN-L1'], LONG.format(1)
    cold()
    viewstore.plot_series_batch([dict(OCV_ASK, key='BIN-L1')])
    gone1 = STORE.pop('BLK-1-2h')
    STORE['BLK-1-again'] = dict(gone1, sidecars=encode_sidecars({f'{p1}polcurve_c5_2h_S': curve_of('polcurve', 11.2),
                                                                 f'{p1}eis_c5_2h_S': curve_of('eis', 11.02)}))
    STORE['BIN-L1'] = dict(keep1, **{jsonbin.BLOCKS_KEY: [dict(r, bin='BLK-1-again') if r['bin'] == 'BLK-1-2h' else r
                                                          for r in keep1[jsonbin.BLOCKS_KEY]]})
    unreadable.add('BLK-1-2h')
    again = [viewstore.plot_series_batch(asks[:1]) for _ in range(2)]
    check('a bin replaced since the record was read: not found at first, then read from the record as it now is',
          [(first_y(a), len(a['missing'])) for a in again], [([], 1), ([11.2], 0)])
    unreadable.clear()
    STORE['BIN-L1'], STORE['BLK-1-2h'] = keep1, gone1
    cold()
    viewstore.fetch_record_light('BIN-L1')
    STORE['BIN-L1'], old1 = dict(keep1, **{jsonbin.BLOCKS_KEY: [dict(r, bin='BLK-1-again') if r['bin'] == 'BLK-1-2h' else r
                                                                for r in keep1[jsonbin.BLOCKS_KEY]]}), STORE.pop('BLK-1-2h')
    unreadable.add('BLK-1-2h')
    check('... the record read whole too', [len(viewstore.fetch_detail('BIN-L1').get('sidecars_missing') or []) for _ in range(2)], [1, 0])
    unreadable.clear()
    STORE['BIN-L1'], STORE['BLK-1-2h'] = keep1, old1
    # analysed again: its index entry's timestamp moves, and the push drops the index read before
    cold()
    was = viewstore.plot_series_batch([dict(OCV_ASK, key='BIN-L1')]), _dec(viewstore.fetch_detail('BIN-L1'))
    STORE['BIN-L1'] = dict(keep1, sidecars=encode_sidecars({f'{p1}fcdur_ocv_vs_time': curve_of('fcdur_ocv_vs_time', 77)}))
    LONG_INDEX['runs'][0]['timestamp'] = '2026-12-20T00:00:00Z'
    viewstore.forget_index()
    now = viewstore.plot_series_batch([dict(OCV_ASK, key='BIN-L1')]), _dec(viewstore.fetch_detail('BIN-L1'))
    check('a test analysed again is drawn from its new record, and opened in Recall from it',
          ([first_y(w[0]) for w in (was, now)], [w[1][f'{p1}fcdur_ocv_vs_time']['data']['axes'][0]['lines'][0]['y'][0] for w in (was, now)]),
          ([[1], [77]], [1, 77]))
    STORE['BIN-L1'], LONG_INDEX['runs'][0]['timestamp'] = keep1, '2026-12-11T00:00:00Z'
    # an admin change made while a read of the record is out, which keeps its timestamp
    _read = jsonbin.fetch_detail_bin

    def across(bin_id, **kw):
        rec = _read(bin_id, **kw)
        STORE['BIN-L1'] = dict(keep1, script='changed')
        viewstore.clear_cache()
        return rec
    for what, read in (('for a chart', lambda: viewstore.fetch_record_light('BIN-L1')[1]), ('whole', lambda: viewstore.fetch_detail('BIN-L1'))):
        cold()
        STORE['BIN-L1'], jsonbin.fetch_detail_bin = keep1, across
        read()
        jsonbin.fetch_detail_bin = _read
        check(f'a record read {what} across a change of it is not kept: the next read has the change', read()['script'], 'changed')
    STORE['BIN-L1'] = keep1
    cold()
    unreadable.update(['BLK-1-2h', 'BLK-1-bol', 'BLK-1-10h'])
    got = viewstore.plot_series_batch([dict(OCV_ASK, key='BIN-L1')])
    check("a test's OCV is drawn with none of its characterizations readable", (first_y(got), got['missing']), ([1], []))
    unreadable.clear()
    cold()
    unreadable.add('BIN-L4')
    got = viewstore.plot_series_batch([dict(OCV_ASK, key=f'BIN-L{i}') for i in (4, 5, 6)])
    check('a record that cannot be read costs its own curves alone, and says why',
          (first_y(got), [m['key'] for m in got['missing']], 'timed out' in got['missing'][0]['reason']), ([5, 6], ['BIN-L4'], True))
    unreadable.clear()
    keep5 = STORE['BIN-L5']
    STORE['BIN-L5'] = dict(keep5, metrics={'fc_durability': ['not as stored']})
    cold()
    got = viewstore.plot_series_batch([dict(OCV_ASK, key=f'BIN-L{i}') for i in (4, 5, 6)])
    check('... and so does one that is not as a record should be', (first_y(got), [m['key'] for m in got['missing']]), ([4, 6], ['BIN-L5']))
    STORE['BIN-L5'] = keep5

    # several at once, no more than READS_AT_ONCE
    cold()
    LAG[0] = 0.05
    t0 = _time.time()
    got = viewstore.plot_series_batch([dict(OCV_ASK, key=f'BIN-L{i}') for i in (6, 2, 5, 1, 4, 3)])
    took = _time.time() - t0
    check('six tests: answered in the order asked, one read each and one of the index',
          (first_y(got), len(bins_read()), sum(b not in STORE for b in READ)), ([6, 2, 5, 1, 4, 3], 6, 1))
    check('... as many at once as it may, and no more', MOST[0], viewstore.READS_AT_ONCE)
    check_true('... so in less than one after another', took < 6 * LAG[0], f'(took {took:.2f} s)')
    cold()
    viewstore.plot_series_batch([{'key': 'BIN-L1', 'analysis': 'polcurve', 'step': f'{b}-c5'} for b in ('bol', '2h', '10h')])
    check("one test's characterizations at once too", MOST[0], 3)
    cold()
    viewstore.fetch_index()
    LAG[0] = 0.03
    with _pool(5) as five:
        got = list(five.map(lambda i: viewstore.plot_series_batch(
            [{'key': f'BIN-L{i}', 'analysis': 'polcurve', 'step': f'{b}-c5'} for b in ('bol', '2h', '10h')] + [dict(OCV_ASK, key=f'BIN-L{i % 6 + 1}')]), range(1, 6)))
    check('five requests at once: all answered, with no more than 8 reads out over the whole portal',
          ([len(g['series']) for g in got], MOST[0] <= 8, MOST[0] > viewstore.READS_AT_ONCE), ([4] * 5, True, True))
    LAG[0] = 0.0

    # another chart type of the same tests: nothing is read again
    for i in range(7, 12):
        STORE[f'BIN-L{i}'], more = long_test(i, blocks=[f'{h}h' for h in range(10, 25)])
        STORE.update(more)
        LONG_INDEX['runs'].append(dict(LONG_INDEX['runs'][0], job_id=f'job-L{i}', sample_name=f'260602_LONG-{i}', bin_id=f'BIN-L{i}'))
    asks = {a: [{'key': f'BIN-L{i}', 'analysis': a, 'step': f'{h}h-c5'} for i in range(7, 12) for h in range(10, 25)] for a in ('polcurve', 'eis')}
    cold()
    n = [(len(viewstore.plot_series_batch(asks[a])['series']), len(bins_read())) for a in ('polcurve', 'eis', 'polcurve')]
    check('five tests of fifteen characterizations: read for their pol curves, not again for their spectra', n, [(75, 80)] * 3)

    # opened in Recall, with its pictures
    cold()
    viewstore.fetch_detail('BIN-L1')
    with _tf.TemporaryDirectory() as d:
        for n_ in ('polcurve_c5_bol_S', 'fcdur_ocv_vs_time'):
            viewstore.materialize_sidecars('BIN-L1', Path(d), plots=[LONG.format(1) + n_])
    check('a test opened in Recall and its pictures drawn: its record and each of its bins read once', sorted(b for b in READ if b in STORE),
          ['BIN-L1', 'BLK-1-10h', 'BLK-1-2h', 'BLK-1-bol'])

    # what a download and the comparison take
    cold()
    with _tf.TemporaryDirectory() as d:
        names = viewstore.materialize_sidecars('BIN-L1', Path(d), plots=[LONG.format(1) + 'polcurve_c5_bol_S', 'none such'])
        check('one plot staged: its bin alone', (names, bins_read()), ([LONG.format(1) + 'polcurve_c5_bol_S'], ['BIN-L1', 'BLK-1-bol']))
        check('all of them staged with none named', len(viewstore.materialize_sidecars('BIN-L1', Path(d))), 8)
    cold()
    with _tf.TemporaryDirectory() as d:
        picks = [{'key': k, 'plot': LONG.format(i) + n} for n in ('fcdur_ocv_vs_time', 'polcurve_c5_2h_S') for i, k in ((1, 'BIN-L1'), (2, 'BIN-L2'))]
        src = viewstore.materialize_for_compare(picks, Path(d))
        check('a comparison stages what it draws, each record and bin read once',
              ([(s['sample_name'], s['plot_type'], (Path(s['output_dir']) / '_plot_data' / s['filename'].replace('.png', '.json')).exists())
                for s in src], sorted(b for b in READ if b in STORE)),
              ([(f'260602_LONG-{i}', t, True) for t in ('fcdur_ocv_vs_time', 'polcurve') for i in (1, 2)],
               ['BIN-L1', 'BIN-L2', 'BLK-1-2h', 'BLK-2-2h']))
        cold()
        unreadable.add('BLK-2-2h')
        try:
            viewstore.materialize_for_compare(picks, Path(d))
            said = 'staged without it'
        except Exception as e:                              # noqa: BLE001
            said = str(e)
        check('... and says so when one cannot be read, rather than leaving it out', 'timed out' in said, True)
        unreadable.clear()
    cold()
    rows = viewstore.custom_plot_curves([
        {'key': k, 'src': src, 'pick': {'axis': 0, 'lines': [0], 'lines_labels': ['L']}}
        for k, src in (('BIN-L1', OCV_ASK), ('BIN-L2', {'analysis': 'polcurve', 'step': '10h-c5'}))])
    check("the custom plot's workbook reads what it holds and no more", ([bool(r['parts']) for r in rows], bins_read()),
          ([True, True], ['BIN-L1', 'BIN-L2', 'BLK-2-10h']))
finally:
    jsonbin._request = mock_request
    unreadable.clear()
    jsonbin._block_cache.clear()
    LAG[0] = 0.0
    reset()

print("plot inventory")
reset()
plots = viewstore.run_plots('job-B')
check('both plots listed', len(plots), 2)
by_name = {p['plot']: p for p in plots}
check_true('stored sidecar is renderable',
           by_name['polcurve_b4_80C_95RH']['renderable'])
check_true('excluded cleaning sidecar is not renderable',
           not by_name['cleaning_cycles_a4']['renderable'])
check('cleaning metrics still present',
      by_name['cleaning_cycles_a4']['values'], {'Cycles': 50.0})
check('analysis tagged', by_name['cleaning_cycles_a4']['analysis'], 'cleaning')

print("materialisation")
reset()
tmp = tempfile.mkdtemp()
try:
    written = viewstore.materialize_sidecars('job-A', Path(tmp))
    check('one sidecar written', written, ['polcurve_b14_80C_100RH'])
    path = Path(tmp) / '_plot_data' / 'polcurve_b14_80C_100RH.json'
    check_true('written in analysis-output layout', path.exists())
    check('content round-trips', json.loads(path.read_text())['plot_type'],
          'polcurve')

    # find_sidecar must locate it — this is the whole point of the layout.
    from scripts.helpers.plot_compare import find_sidecar
    found = find_sidecar(tmp, 'polcurve_b14_80C_100RH.png')
    check_true('find_sidecar locates the materialised file', bool(found),
               f'(got {found!r})')

    # Requesting an unstored plot yields nothing rather than erroring.
    none_written = viewstore.materialize_sidecars(
        'job-B', Path(tmp) / 'b', plots=['cleaning_cycles_a4'])
    check('unstored plot skipped', none_written, [])
finally:
    shutil.rmtree(tmp)

print("compare staging")
reset()
tmp = tempfile.mkdtemp()
try:
    sources = viewstore.materialize_for_compare([
        {'job_id': 'job-A', 'plot': 'polcurve_b14_80C_100RH'},
        {'job_id': 'job-B', 'plot': 'polcurve_b4_80C_95RH'},
        # Not stored — must be dropped rather than producing a broken source.
        {'job_id': 'job-B', 'plot': 'cleaning_cycles_a4'},
    ], Path(tmp))
    check('unstored selection dropped', len(sources), 2)
    check('sample names attached',
          sorted(s['sample_name'] for s in sources),
          ['260126_FCS6', '260421_GSMA-Qual-1'])
    check_true('per-run directories',
              sources[0]['output_dir'] != sources[1]['output_dir'])
    check_true('filenames carry an extension',
               all(s['filename'].endswith('.png') for s in sources))

    from scripts.helpers.plot_compare import find_sidecar
    check_true('every staged source resolves',
               all(find_sidecar(s['output_dir'], s['filename'])
                   for s in sources))

    check('label defaults empty', sources[0]['label'], '')
    labelled = viewstore.materialize_for_compare(
        [{'job_id': 'job-A', 'plot': 'polcurve_b14_80C_100RH',
          'label': 'baseline'}], Path(tmp) / 'l')
    check('label passed through', labelled[0]['label'], 'baseline')
finally:
    shutil.rmtree(tmp)

print("RH cycles axis")
# FC Durability stores, with a test that cycles RH, its hold hours against RH
# cycles completed; Comparisons' Export can stage a durability plot against
# cycles off it. Here a first hold cycles RH for 2 h (50 an hour) and a second
# holds it steady for 1 h.
MAP = {'plot_type': 'fcdur_rh_cycles', 'data': {'axes': [{
    'xlabel': 'Hold hours (h)', 'ylabel': 'RH cycles', 'texts': [], 'axhlines': [],
    'axvlines': [{'x': 2.0}],
    'lines': [{'x': [0.0, 1.0, 2.0, 3.0], 'y': [0, 50, 100, 100],
               'label': 'RH cycles completed'}]}]}}


def ocv_plot():
    return {'plot_type': 'fcdur_ocv_vs_time', 'data': {'axes': [{
        'xlabel': 'Hold time (h)', 'ylabel': 'Hold OCV (V)', 'xlim': [-0.15, 3.15],
        'texts': [{'text': 'OCV loss = 1 %', 'x': 0.02, 'y': 0.9, 'in_axes_fraction': True},
                  {'text': 'death', 'x': 2.75, 'y': 0.7, 'in_axes_fraction': False}],
        'axhlines': [{'y': 0.7}], 'axvlines': [{'x': 2.0}, {'x': 2.75}],
        'lines': [{'x': [0.5, 1.5], 'y': [0.95, 0.94], 'label': '100↔0% RH cycling'},
                  {'x': [2.5], 'y': [0.93], 'label': '30% RH'}],
        'scatters': [{'x': [0.5, 1.5], 'y': [0.9, 0.9], 'label': 'bin low'}]}]}}


check('the map: hours and cycles, in order',
      viewstore.rh_cycle_map({'m': MAP, 'o': ocv_plot()}), ([0.0, 1.0, 2.0, 3.0], [0.0, 50.0, 100.0, 100.0]))
stepped = json.loads(json.dumps(MAP))
stepped['data']['axes'][0]['lines'][0].update(x=[0.0, 1.0, 0.5, 2.0, None], y=[0, 50, 25, 100, 120])
check('... a point stepping back in hours, or missing a number, left out',
      viewstore.rh_cycle_map({'m': stepped}), ([0.0, 1.0, 2.0], [0.0, 50.0, 100.0]))
short = json.loads(json.dumps(MAP))
short['data']['axes'][0]['lines'][0].update(x=[0.0], y=[0])
renamed = json.loads(json.dumps(MAP))
renamed['data']['axes'][0]['lines'][0]['label'] = 'cycles'
check('... none from one point, another line, or a test without the plot',
      [viewstore.rh_cycle_map(s) for s in ({'m': short}, {'m': renamed}, {'o': ocv_plot()}, {})],
      [None, None, None, None])
H, C = viewstore.rh_cycle_map({'m': MAP})
check('cycles at an hour: straight between points, held at the ends, a gap passed through',
      [viewstore.cycles_at(H, C, h) for h in (-1, 0, 0.5, 1.0, 1.25, 2.5, 3.0, 9.0, None)],
      [0.0, 0.0, 25.0, 50.0, 62.5, 100.0, 100.0, 100.0, None])
moved = viewstore.sidecar_on_cycles(ocv_plot(), H, C)['data']['axes'][0]
check('a plot against cycles: lines, points, vertical lines, text placed by data, range, label',
      ([ln['x'] for ln in moved['lines']], moved['scatters'][0]['x'],
       [v['x'] for v in moved['axvlines']], [t['x'] for t in moved['texts']],
       moved['xlim'], moved['xlabel'], moved['ylabel'], moved['axhlines']),
      ([[25.0, 75.0], [100.0]], [25.0, 75.0], [100.0, 100.0], [0.02, 100.0],
       [0.0, 100.0], 'RH cycles', 'Hold OCV (V)', [{'y': 0.7}]))

_orig = INDEX['runs']
INDEX['runs'] = _orig + [
    {'job_id': 'job-C', 'sample_name': '261001_CYC', 'script': 'FC Durability',
     'timestamp': '2026-10-01T10:00:00Z', 'bin_id': 'BIN-C',
     'Data': [{'Analysis': 'fc_durability', 'step': '', 'Conditions': {}}]},
    {'job_id': 'job-D', 'sample_name': '261002_STEADY', 'script': 'FC Durability',
     'timestamp': '2026-10-02T10:00:00Z', 'bin_id': 'BIN-D',
     'Data': [{'Analysis': 'fc_durability', 'step': '', 'Conditions': {}}]}]
BIN_TO_JOB.update({'BIN-C': 'job-C', 'BIN-D': 'job-D'})
long_map = json.loads(json.dumps(MAP))
long_map['data']['axes'][0]['lines'][0].update(x=[k / 100 for k in range(901)],
                                               y=[min(k, 450) for k in range(901)])
for job, sample, plots in (('job-C', '261001_CYC', {'ocv': ocv_plot(), 'cyc': MAP}),
                           ('job-D', '261002_STEADY', {'ocv': ocv_plot()}),
                           ('job-L', '261003_LONG', {'cyc': long_map})):
    DETAILS[job] = {
        'schema': 2, 'job_id': job, 'sample_name': sample, 'script': 'FC Durability',
        'metrics': {'fc_durability': {f'{sample}-FCDurability-{k}': {
            'conditions': {'step': ''}, 'values': {}} for k in plots}},
        'sidecars': encode_sidecars({f'{sample}-FCDurability-{k}': v for k, v in plots.items()})}
INDEX['runs'].append({'job_id': 'job-L', 'sample_name': '261003_LONG', 'script': 'FC Durability',
                      'timestamp': '2026-10-03T10:00:00Z', 'bin_id': 'BIN-L',
                      'Data': [{'Analysis': 'fc_durability', 'step': '', 'Conditions': {}}]})
BIN_TO_JOB['BIN-L'] = 'job-L'
reset()
tmp = tempfile.mkdtemp()
try:
    ask = {'analysis': 'fc_durability', 'step': '', 'plot_type': 'fcdur_rh_cycles', 'full': True}
    got = viewstore.plot_series_batch([dict(ask, key='BIN-L'), dict(ask, key='BIN-D')])
    line = got['series'][0]['axes'][0]['lines'][0]
    check('the map sent whole to the chart, 901 points not thinned; a test without one missing',
          (len(line['x']), line.get('decimated', False), [m['key'] for m in got['missing']]),
          (901, False, ['BIN-D']))
    OCV_C, OCV_D = '261001_CYC-FCDurability-ocv', '261002_STEADY-FCDurability-ocv'
    sources = viewstore.materialize_for_compare([
        {'key': 'BIN-C', 'plot': OCV_C, 'label': 'cycled', 'x': 'cycles'},
        {'key': 'BIN-C', 'plot': OCV_C, 'label': 'again', 'x': 'cycles'},
        {'key': 'BIN-D', 'plot': OCV_D, 'label': 'steady', 'x': 'cycles'},
        {'key': 'BIN-A', 'plot': 'polcurve_b14_80C_100RH', 'label': 'polcurve', 'x': 'cycles'},
    ], Path(tmp))
    check('staged against cycles: the cycling test (once for both), not the steady one; '
          'not a durability plot, as stored',
          [(s['label'], s['plot_type']) for s in sources],
          [('cycled', 'fcdur_ocv_vs_time'), ('again', 'fcdur_ocv_vs_time'), ('polcurve', 'polcurve')])
    from scripts.helpers.plot_compare import find_sidecar, load_sidecar
    staged = [load_sidecar(find_sidecar(s['output_dir'], s['filename']))['data']['axes'][0]
              for s in sources]
    check('... its x read off its own map, converted once',
          ([ln['x'] for ln in staged[0]['lines']], [v['x'] for v in staged[0]['axvlines']],
           staged[0]['xlabel'], staged[1]['lines'][0]['x']),
          ([[25.0, 75.0], [100.0]], [100.0, 100.0], 'RH cycles', [25.0, 75.0]))
    check('... the polcurve staged as stored', (staged[2]['lines'][0]['x'], staged[2].get('xlabel')),
          ([0, 1], None))
    plain = viewstore.materialize_for_compare([
        {'key': 'BIN-C', 'plot': OCV_C}, {'key': 'BIN-D', 'plot': OCV_D, 'x': 'hours'}], Path(tmp) / 'h')
    check('... and on hold hours, every test as stored',
          [load_sidecar(find_sidecar(s['output_dir'], s['filename']))['data']['axes'][0]['lines'][0]['x']
           for s in plain], [[0.5, 1.5], [0.5, 1.5]])
    both = viewstore.materialize_for_compare([
        {'key': 'BIN-C', 'plot': OCV_C, 'x': 'cycles'}, {'key': 'BIN-C', 'plot': OCV_C},
        {'key': 'BIN-C', 'plot': '261001_CYC-FCDurability-cyc', 'x': 'cycles'}], Path(tmp) / 'b')
    check('... the same plot asked for on both axes staged both ways; a plot not against hold '
          'hours (the map itself) as stored',
          [(lambda a: (a['lines'][0]['x'][:2], a.get('xlabel')))(
              load_sidecar(find_sidecar(s['output_dir'], s['filename']))['data']['axes'][0]) for s in both],
          [([25.0, 75.0], 'RH cycles'), ([0.5, 1.5], 'Hold time (h)'), ([0.0, 1.0], 'Hold hours (h)')])
finally:
    shutil.rmtree(tmp)
    INDEX['runs'] = _orig
    for b, j in (('BIN-C', 'job-C'), ('BIN-D', 'job-D'), ('BIN-L', 'job-L')):
        BIN_TO_JOB.pop(b)
        DETAILS.pop(j)
    reset()

print("custom plot: points, labels and the workbook")
# The Comparisons custom plot reads what other charts leave out: the points an
# FC Durability plot marks values with (R_short on its own twin axis, a hold's
# few OCV decay windows), and, to list what a sample stores, labels alone.
XOVER = {'plot_type': 'fcdur_xover_vs_time', 'data': {'axes': [
    {'xlabel': 'Hold hours (h)', 'ylabel': 'H₂ crossover (mA/cm²)', 'texts': [], 'axhlines': [],
     'lines': [{'x': [0.0, 1.0, 2.0], 'y': [2.9, 3.0, 3.1], 'label': 'Crossover, 100% RH, window mean'},
               {'x': [0.0, 1.0, 2.0], 'y': [2.7, None, 2.8], 'label': 'Crossover, 50% RH, window mean'}],
     'scatters': [{'x': [0.0], 'y': [2.95], 'label': 'Crossover, 100% RH, earlier repeats'}]},
    {'ylabel': 'R_short (Ω·cm²), ◆; DOE target ≥ 1,000 (dash-dot)', 'is_twin': True,
     'scatters': [{'x': [1.0, 2.0], 'y': [9000.0, 4000.0], 'label': 'R_short'}]}]}}
OCVD = {'plot_type': 'fcdur_ocv_vs_time', 'data': {'axes': [
    {'ylabel': 'Hold OCV (V)', 'texts': [], 'axhlines': [],
     'lines': [{'x': [0.5, 1.5], 'y': [0.95, 0.94], 'label': '100↔0% RH cycling'}],
     'scatters': [{'x': [0.5, 1.5], 'y': [0.9, 0.9], 'label': 'bin low'},
                  {'x': [0.5, 1.5], 'y': [0.99, 0.98], 'label': 'bin high'},
                  {'x': [0.2, 1.9], 'y': [0.96, 0.93], 'label': 'settled start and end (30-min medians)'}]},
    {'xlabel': 'Hold hours (h)', 'ylabel': 'OCV decay (μV/h)\n10 h windows',
     'lines': [{'x': [0.5, 1.0, 1.5], 'y': [300.0, 320.0, 340.0], 'label': None}],
     'scatters': [{'x': [2.5], 'y': [500.0], 'label': None}]}]}}
POL = {'plot_type': 'polcurve', 'data': {'axes': [
    {'xlabel': 'Current density (A/cm²)', 'ylabel': 'Voltage (V)', 'title': 'Polarization Curve',
     'lines': [{'x': [0.0, 0.5, 1.0], 'y': [0.95, 0.75, 0.6], 'label': 'Cell voltage'},
               {'x': [0.0, 0.5, 1.0], 'y': [0.95, 0.78, 0.66], 'label': 'iR-free voltage'}]},
    {'ylabel': 'Power density (mW/cm²)', 'is_twin': True,
     'lines': [{'x': [0.0, 0.5, 1.0], 'y': [0.0, 375.0, 600.0], 'label': 'Power density'}]}]}}
# A short first hold, its decay windows few enough to be stored as points,
# then a long one whose windows are a line: the points come first in x.
OCVQ = {'plot_type': 'fcdur_ocv_vs_time', 'data': {'axes': [
    {'ylabel': 'Hold OCV (V)', 'lines': [{'x': [0.5, 8.0], 'y': [0.95, 0.9], 'label': '30% RH'}]},
    {'xlabel': 'Hold hours (h)', 'ylabel': 'OCV decay (μV/h)\n10 h windows',
     'lines': [{'x': [5.0, 6.0, 7.0], 'y': [300.0, 320.0, 340.0], 'label': None}],
     'scatters': [{'x': [2.5], 'y': [900.0], 'label': None}]}]}}
# Holds stored out of x order, each band's edges listed apart from its hold:
# the middle hold has a gap in its values and in its low edge, the last
# hold's edges are on an x of their own, so it has no band; a hold listed
# after them has a low edge and no high, and another edges with no number.
OCVB = {'plot_type': 'fcdur_ocv_vs_time', 'data': {'axes': [
    {'ylabel': 'Hold OCV (V)', 'lines': [
        {'x': [5.0, 6.0, 7.0], 'y': [0.93, None, 0.91], 'label': '30% RH'},
        {'x': [0.5, 1.0], 'y': [0.95, 0.94], 'label': '30% RH'},
        {'x': [9.0, 10.0], 'y': [0.9, 0.89], 'label': '30% RH'},
        {'x': [5.0, 6.0, 7.0], 'y': [0.9, 0.88, None], 'label': 'bin low'},
        {'x': [0.5, 1.0], 'y': [0.92, 0.93], 'label': 'bin low'},
        {'x': [0.5, 1.0], 'y': [0.97, 0.96], 'label': 'bin high'},
        {'x': [5.0, 6.0, 7.0], 'y': [0.95, 0.94, 0.93], 'label': 'bin high'},
        {'x': [9.0, 10.5], 'y': [0.88, 0.87], 'label': 'bin low'},
        {'x': [9.0, 10.5], 'y': [0.92, 0.91], 'label': 'bin high'},
        {'x': [12.0, 13.0], 'y': [0.88, 0.87], 'label': '30% RH'},
        {'x': [12.0, 13.0], 'y': [0.85, 0.84], 'label': 'bin low'},
        {'x': [14.0, 15.0], 'y': [0.86, 0.85], 'label': '30% RH'},
        {'x': [14.0, 15.0], 'y': [None, None], 'label': 'bin low'},
        {'x': [14.0, 15.0], 'y': [None, None], 'label': 'bin high'}]},
    {'xlabel': 'Hold hours (h)', 'ylabel': 'OCV decay (μV/h)\n10 h windows',
     'lines': [{'x': [5.0, 6.0, 7.0], 'y': [300.0, 320.0, 340.0], 'label': None}]}]}}
_orig = INDEX['runs']
INDEX['runs'] = _orig + [
    {'job_id': 'job-X', 'sample_name': '261005_XO', 'script': 'FC Durability',
     'timestamp': '2026-10-05T10:00:00Z', 'bin_id': 'BIN-X',
     'Data': [{'Analysis': 'fc_durability', 'step': '', 'Conditions': {}}]},
    {'job_id': 'job-S', 'sample_name': '261006_STEADY', 'script': 'FC Durability',
     'timestamp': '2026-10-06T10:00:00Z', 'bin_id': 'BIN-S',
     'Data': [{'Analysis': 'fc_durability', 'step': '', 'Conditions': {}}]},
    {'job_id': 'job-P', 'sample_name': '261007_POL', 'script': 'FC Polarization Curve',
     'timestamp': '2026-10-07T10:00:00Z', 'bin_id': 'BIN-P',
     'Data': [{'Analysis': 'polcurve', 'step': 'b4', 'Conditions': {}}]},
    {'job_id': 'job-Q', 'sample_name': '261008_ORDER', 'script': 'FC Durability',
     'timestamp': '2026-10-08T10:00:00Z', 'bin_id': 'BIN-Q',
     'Data': [{'Analysis': 'fc_durability', 'step': '', 'Conditions': {}}]},
    {'job_id': 'job-B', 'sample_name': '261009_BAND', 'script': 'FC Durability',
     'timestamp': '2026-10-09T10:00:00Z', 'bin_id': 'BIN-B',
     'Data': [{'Analysis': 'fc_durability', 'step': '', 'Conditions': {}}]}]
for job, sample, bucket, plots in (
        ('job-X', '261005_XO', 'fc_durability', {'xo': XOVER, 'ocv': OCVD, 'cyc': MAP}),
        ('job-S', '261006_STEADY', 'fc_durability', {'xo': XOVER}),
        ('job-P', '261007_POL', 'polcurve', {'b4': POL}),
        ('job-Q', '261008_ORDER', 'fc_durability', {'ocv': OCVQ}),
        ('job-B', '261009_BAND', 'fc_durability', {'ocv': OCVB})):
    BIN_TO_JOB['BIN-' + job[-1]] = job
    DETAILS[job] = {
        'schema': 2, 'job_id': job, 'sample_name': sample, 'script': 'S',
        'metrics': {bucket: {f'{sample}-{k}': {
            'conditions': {'step': 'b4' if bucket == 'polcurve' else ''}, 'values': {}}
            for k in plots}},
        'sidecars': encode_sidecars({f'{sample}-{k}': v for k, v in plots.items()})}
reset()
try:
    FD = {'analysis': 'fc_durability', 'step': ''}
    plain = viewstore.plot_series('BIN-X', plot_type='fcdur_xover_vs_time', **FD)
    check('asked for as before, the R_short axis (points only) is left out, and no axis has points',
          ([a['ylabel'] for a in plain['axes']], any('points' in a for a in plain['axes']),
           [ln['label'] for ln in plain['axes'][0]['lines']]),
          (['H₂ crossover (mA/cm²)'], False,
           ['Crossover, 100% RH, window mean', 'Crossover, 50% RH, window mean']))
    pts = viewstore.plot_series('BIN-X', plot_type='fcdur_xover_vs_time', points=True, **FD)
    check('with points: each axis its points, and the R_short axis with only its points',
          [(a['ylabel'][:7], [ln['label'] for ln in a['lines']],
            [(p['label'], p['x'], p['y']) for p in a['points']]) for a in pts['axes']],
          [('H₂ cros', ['Crossover, 100% RH, window mean', 'Crossover, 50% RH, window mean'],
            [('Crossover, 100% RH, earlier repeats', [0.0], [2.95])]),
           ('R_short', [], [('R_short', [1.0, 2.0], [9000.0, 4000.0])])])
    ocv = viewstore.plot_series('BIN-X', plot_type='fcdur_ocv_vs_time', points=True, **FD)
    check('... a band\'s edges stay lines, not points; unlabelled decay windows come as lines '
          'and points with an empty label',
          [([ln['label'] for ln in a['lines']], [p['label'] for p in a['points']]) for a in ocv['axes']],
          [(['100↔0% RH cycling', 'bin low', 'bin high'], ['settled start and end (30-min medians)']),
           ([''], [''])])
    lab = viewstore.plot_series('BIN-X', plot_type='fcdur_xover_vs_time', points=True,
                                labels=True, **FD)
    check('labels alone: every line and point its label and stored count, no numbers',
          [(a['lines'], a['points']) for a in lab['axes']],
          [([{'label': 'Crossover, 100% RH, window mean', 'n': 3},
             {'label': 'Crossover, 50% RH, window mean', 'n': 3}],
            [{'label': 'Crossover, 100% RH, earlier repeats', 'n': 1}]),
           ([], [{'label': 'R_short', 'n': 2}])])
    batch = viewstore.plot_series_batch([dict(FD, key='BIN-X', plot_type='fcdur_xover_vs_time',
                                              points=True, labels=True),
                                         dict(FD, key='BIN-X', plot_type='fcdur_xover_vs_time',
                                              points='yes')])
    check('the batch passes points and labels on, only as true',
          ([len(a['points']) for a in batch['series'][0]['axes']], 'n' in batch['series'][0]['axes'][0]['lines'][0],
           len(batch['series'][1]['axes']), 'points' in batch['series'][1]['axes'][0]),
          ([1, 1], True, 1, False))
    long_pts = json.loads(json.dumps(XOVER))
    long_pts['data']['axes'][1]['scatters'][0].update(x=list(range(1000)), y=[float(v) for v in range(1000)])
    DETAILS['job-S']['sidecars'] = encode_sidecars({'261006_STEADY-xo': long_pts})
    reset()
    thin = viewstore.plot_series('BIN-S', plot_type='fcdur_xover_vs_time', points=True, **FD)['axes'][1]['points'][0]
    whole = viewstore.plot_series('BIN-S', plot_type='fcdur_xover_vs_time', points=True, stored=True,
                                  **FD)['axes'][1]['points'][0]
    check('points thinned as lines are; read for an export, every stored point',
          (thin.get('decimated'), len(thin['x']) <= viewstore.MAX_SERIES_POINTS + 2,
           whole.get('decimated', False), len(whole['x'])), (True, True, False, 1000))
    DETAILS['job-S']['sidecars'] = encode_sidecars({'261006_STEADY-xo': XOVER})
    reset()

    def curve(key, src, pick, **kw):
        return dict({'key': key, 'name': kw.pop('name', 'shown'), 'stored': 'stored', 'quantity': 'q',
                     'unit': 'u', 'axis': 'Left', 'series': 's', 'cond': 'c', 'src': src, 'pick': pick}, **kw)
    XO = dict(FD, plot_type='fcdur_xover_vs_time', points=True)
    OC = dict(FD, plot_type='fcdur_ocv_vs_time', points=True)
    PO = {'analysis': 'polcurve', 'step': 'b4'}
    got = viewstore.custom_plot_curves([
        curve('BIN-X', XO, {'axis': 1, 'points': [0], 'points_labels': ['R_short']}),
        curve('BIN-X', XO, {'axis': 0, 'lines': [1], 'lines_labels': ['Crossover, 50% RH, window mean']}),
        curve('BIN-X', OC, {'axis': 1, 'lines': [0], 'lines_labels': [''], 'points': [0],
                            'points_labels': ['']}),
        curve('BIN-P', PO, {'axis': 0, 'lines': [0], 'lines_labels': ['Cell voltage'], 'power': True}),
        curve('BIN-P', PO, {'axis': 0, 'lines': [1], 'lines_labels': ['Cell voltage']}),
        curve('BIN-P', PO, {'axis': 5, 'lines': [0], 'lines_labels': ['Cell voltage']}),
        curve('BIN-A', {'analysis': 'polcurve', 'step': 'zz'}, {'axis': 0, 'lines': [0]}),
    ])
    check('the workbook\'s curves: points and lines where the chart found them, a point without '
          'both numbers left out, the decay windows as lines and points, a power curve j·V in mW/cm²',
          [c['parts'] for c in got[:4]],
          [[[[1.0, 9000.0], [2.0, 4000.0]]], [[[0.0, 2.7], [2.0, 2.8]]],
           [[[0.5, 300.0], [1.0, 320.0], [1.5, 340.0]], [[2.5, 500.0]]],
           [[[0.0, 0.0], [0.5, 0.75 * 0.5 * 1000.0], [1.0, 600.0]]]])
    check('... one whose label has moved, or whose axis is gone, or whose plot is not stored, '
          'has no points and says why',
          [(c['parts'], c['reason']) for c in got[4:]],
          [([], 'not found in its stored plot (stored again since?)'),
           ([], 'not found in its stored plot (stored again since?)'),
           ([], 'no stored plot data')])
    check('... its descriptive fields as sent', (got[0]['key'], got[0]['name'], got[0]['stored'],
                                                got[0]['axis']), ('BIN-X', 'shown', 'stored', 'Left'))
    cyc = viewstore.custom_plot_curves([
        curve('BIN-X', XO, {'axis': 0, 'lines': [0], 'lines_labels': ['Crossover, 100% RH, window mean']}),
        curve('BIN-S', XO, {'axis': 0, 'lines': [0], 'lines_labels': ['Crossover, 100% RH, window mean']}),
    ], 'cyc')
    check('against RH cycles: hours read off the test\'s own map; a test without one says so',
          [(c['parts'], c['reason']) for c in cyc],
          [([[[0.0, 2.9], [50.0, 3.0], [100.0, 3.1]]], ''), ([], 'no RH cycles counted')])

    from openpyxl import load_workbook
    import io as _io
    wbk = load_workbook(_io.BytesIO(xlsx_export.build_custom_workbook(
        {'xtitle': 'Hold time (h)', 'layout': 'overlaid', 'exported': '15 Oct 2026',
         'axes': [{'side': 'Left axis', 'text': 'R_short (Ω·cm²)'}]}, got[:2] + got[4:5])))
    check('workbook sheets', wbk.sheetnames, ['Custom plot', 'Curves', 'Data'])
    rows_c = [[c.value for c in r] for r in wbk['Curves'].iter_rows()]
    check('Curves: one row per curve as the legend named it, with its stored name; '
          'one with no points says why',
          [r[:3] + r[8:] for r in rows_c],
          [['Curve', 'Sample', 'Stored name', 'Points', 'Note'], [1, 'shown', 'stored', 2, None],
           [2, 'shown', 'stored', 2, None],
           [3, 'shown', 'stored', 0, 'not exported: not found in its stored plot (stored again since?)']])
    data = [[c.value for c in r] for r in wbk['Data'].iter_rows()]
    check('Data: a block per curve with points, x and y columns with their titles',
          data[:4], [['1. shown · q · s', None, None, '2. shown · q · s', None],
                     ['Hold time (h)', 'q (u)', None, 'Hold time (h)', 'q (u)'],
                     [1, 9000, None, 0, 2.7], [2, 4000, None, 2, 2.8]])
    info = {r[0].value: r[1].value for r in wbk['Custom plot'].iter_rows() if r[0].value}
    check('the plot described', (info.get('x'), info.get('Left axis'), info.get('Curves')),
          ('Hold time (h)', 'R_short (Ω·cm²)', '3, 2 with points'))
    check_true('... its note names no band where no curve has one (review, 16 Oct)',
               not any('bin' in str(r[0].value) for r in wbk['Custom plot'].iter_rows() if r[0].value),
               [r[0].value for r in wbk['Custom plot'].iter_rows()])
    # Log x (5 Nov): the Custom plot sheet names x as the chart does, with its
    # scale; the Data sheet's x columns keep the quantity's title, the values
    # being the stored ones whatever the scale.
    wbx = load_workbook(_io.BytesIO(xlsx_export.build_custom_workbook(
        {'xtitle': 'Hold time (h)', 'xaxis': 'Hold time (h, log)'}, got[1:2])))
    infox = {r[0].value: r[1].value for r in wbx['Custom plot'].iter_rows() if r[0].value}
    datax = [[c.value for c in r] for r in wbx['Data'].iter_rows()]
    check('a log x: the Custom plot sheet names x as the chart does; the Data sheet\'s x columns as stored, '
          'its point at 0 h among them (review, 5 Nov)',
          (infox.get('x'), datax[1][0], [r[0] for r in datax[2:]]), ('Hold time (h, log)', 'Hold time (h)', [0, 2]))
    wbn = load_workbook(_io.BytesIO(xlsx_export.build_custom_workbook(
        {'xtitle': 'RH cycles', 'xaxis': ''}, got[:1])))
    check('... with no such name sent, x as titled',
          {r[0].value: r[1].value for r in wbn['Custom plot'].iter_rows() if r[0].value}.get('x'), 'RH cycles')

    # Parts in x order: a short hold's decay windows (points) before a long
    # one's (a line), though a pick lists lines first.
    OQ = dict(FD, plot_type='fcdur_ocv_vs_time', points=True)
    order = viewstore.custom_plot_curves([curve('BIN-Q', OQ, {
        'axis': 1, 'lines': [0], 'lines_labels': [''], 'points': [0], 'points_labels': ['']})])
    check('a curve\'s parts in x order, whatever kind each is stored as',
          order[0]['parts'], [[[2.5, 900.0]], [[5.0, 300.0], [6.0, 320.0], [7.0, 340.0]]])
    wbq = load_workbook(_io.BytesIO(xlsx_export.build_custom_workbook(
        {'xtitle': 'Hold time (h)'}, [dict(order[0], name='=1+1', stored='=HYPERLINK("x")')])))
    dq = [[c for c in r] for r in wbq['Data'].iter_rows()]
    cq = [[c for c in r] for r in wbq['Curves'].iter_rows()]
    check('... each part numbered in its y column\'s title, x beside y',
          [c.value for c in dq[1]], ['Hold time (h)', 'q (u), part 1 of 2', 'Hold time (h)', 'q (u), part 2 of 2'])
    check('names that begin with = are written as text, not formulas',
          [(c.value, c.data_type) for c in cq[1][1:3]] + [(dq[0][0].value, dq[0][0].data_type)],
          [('=1+1', 's'), ('=HYPERLINK("x")', 's'), ('1. =1+1 · q · s', 's')])

    # A Hold OCV curve whose high–low band the chart shades (16 Oct, 17:36):
    # each part's bin low and bin high, paired as the chart pairs them.
    OB = dict(FD, plot_type='fcdur_ocv_vs_time', points=True)
    holds = {'axis': 0, 'lines': [0, 1, 2], 'lines_labels': ['30% RH'] * 3}
    bnd = viewstore.custom_plot_curves([
        curve('BIN-B', OB, holds, band=True),
        curve('BIN-B', OB, holds, band=False),
        curve('BIN-B', OB, holds),
        curve('BIN-Q', OB, {'axis': 0, 'lines': [0], 'lines_labels': ['30% RH']}, band=True),
        curve('BIN-B', OB, {'axis': 1, 'lines': [0], 'lines_labels': ['']}, band=True)])
    check('a band shaded: each hold\'s bin low and high paired by its own x, each pair once, in x order '
          'with its hold; a value with no number left out with its band, and a point with an edge that is '
          'not a number left blank, as the chart leaves it unshaded; a hold whose edges are on another x has none',
          (bnd[0]['parts'], bnd[0]['bands'], bnd[0]['band']),
          ([[[0.5, 0.95], [1.0, 0.94]], [[5.0, 0.93], [7.0, 0.91]], [[9.0, 0.9], [10.0, 0.89]]],
           [[[0.92, 0.97], [0.93, 0.96]], [[0.9, 0.95], [None, None]], None], 'shaded'))
    check('... turned off on the chart, or a curve with none, the same parts and no band; '
          'shaded with none stored, or on a line with no edges, says so',
          [(c['parts'] == bnd[0]['parts'], c['bands'], c['band']) for c in bnd[1:3]]
          + [(c['bands'], c['band']) for c in bnd[3:]],
          [(True, [None, None, None], 'not shaded'), (True, [None, None, None], ''),
           ([None], 'none stored'), ([None], 'none stored')])
    twice = viewstore.custom_plot_curves([
        curve('BIN-B', OB, {'axis': 0, 'lines': [1, 1], 'lines_labels': ['30% RH'] * 2}, band=True)])
    check('... a pair of edges goes to one trace only (a hold picked twice has its band once)',
          twice[0]['bands'], [[[0.92, 0.97], [0.93, 0.96]], None])
    half = viewstore.custom_plot_curves([
        curve('BIN-B', OB, {'axis': 0, 'lines': [9], 'lines_labels': ['30% RH']}, band=True)])
    check('... and a low edge with no high is no band', (half[0]['parts'], half[0]['bands'], half[0]['band']),
          ([[[12.0, 0.88], [13.0, 0.87]]], [None], 'none stored'))
    blank = viewstore.custom_plot_curves([
        curve('BIN-B', OB, {'axis': 0, 'lines': [11], 'lines_labels': ['30% RH']}, band=True),
        curve('BIN-X', OC, {'axis': 0, 'lines': [0], 'lines_labels': ['100↔0% RH cycling'], 'points': [0],
                            'points_labels': ['settled start and end (30-min medians)']}, band=True)])
    check('... nor are edges with no number in them (review, 16 Oct)', (blank[0]['bands'], blank[0]['band']),
          ([None], 'none stored'))
    check('... and a curve\'s points have no band, its line beside them in x order keeping its own',
          (blank[1]['parts'], blank[1]['bands'], blank[1]['band']),
          ([[[0.2, 0.96], [1.9, 0.93]], [[0.5, 0.95], [1.5, 0.94]]], [None, [[0.9, 0.99], [0.9, 0.98]]], 'shaded'))
    cyb = viewstore.custom_plot_curves([
        curve('BIN-X', OC, {'axis': 0, 'lines': [0], 'lines_labels': ['100↔0% RH cycling']}, band=True)], 'cyc')
    check('... against RH cycles, its x read off the map and its band as it was',
          (cyb[0]['parts'], cyb[0]['bands'], cyb[0]['band']),
          ([[[25.0, 0.95], [75.0, 0.94]]], [[[0.9, 0.99], [0.9, 0.98]]], 'shaded'))
    wbb = load_workbook(_io.BytesIO(xlsx_export.build_custom_workbook(
        {'xtitle': 'Hold time (h)'},
        [dict(bnd[0], quantity='Hold OCV', unit='V'), dict(bnd[1], quantity='Hold OCV', unit='V'),
         got[0], dict(bnd[3], quantity='Hold OCV', unit='V')])))
    rows_b = [[c.value for c in r] for r in wbb['Curves'].iter_rows()]
    check('Curves, a curve with a band among them: a High–low band column says of each whether its '
          'bins\' lows and highs are in Data',
          [r[8:] for r in rows_b],
          [['Points', 'High–low band', 'Note'], [6, 'shaded: bin low and high in Data', None],
           [6, 'not shaded on the chart: left out', None], [2, None, None], [2, 'none stored now', None]])
    db = [[c.value for c in r] for r in wbb['Data'].iter_rows()]
    check('Data: beside each banded hold\'s values its bin low and bin high, titled with the unit and the '
          'part; a hold with no band, x and y alone',
          (db[1][:10], [r[:10] for r in db[2:4]]),
          (['Hold time (h)', 'Hold OCV (V), part 1 of 3', 'bin low (V), part 1 of 3', 'bin high (V), part 1 of 3',
            'Hold time (h)', 'Hold OCV (V), part 2 of 3', 'bin low (V), part 2 of 3', 'bin high (V), part 2 of 3',
            'Hold time (h)', 'Hold OCV (V), part 3 of 3'],
           [[0.5, 0.95, 0.92, 0.97, 5, 0.93, 0.9, 0.95, 9, 0.9],
            [1, 0.94, 0.93, 0.96, 7, 0.91, None, None, 10, 0.89]]))
    check('... the band turned off: x and y alone', db[1][11:17],
          ['Hold time (h)', 'Hold OCV (V), part 1 of 3', 'Hold time (h)', 'Hold OCV (V), part 2 of 3',
           'Hold time (h)', 'Hold OCV (V), part 3 of 3'])
    info_b = [r[0].value for r in wbb['Custom plot'].iter_rows() if r[0].value]
    check_true('the note says a shaded band\'s lows and highs are in the data',
               any('each bin\'s low and high' in str(v) for v in info_b), info_b)
    wbo = load_workbook(_io.BytesIO(xlsx_export.build_custom_workbook(
        {'xtitle': 'Hold time (h)'}, [dict(bnd[1], quantity='Hold OCV', unit='V')])))
    info_o = [r[0].value for r in wbo['Custom plot'].iter_rows() if r[0].value]
    check_true('... and says nothing of bands where none is shaded (second review, 16 Oct)',
               not any('bin' in str(v) for v in info_o)
               and [c.value for c in wbo['Curves'][1]][8:11] == ['Points', 'High–low band', 'Note'], info_o)

    # Reads: a record read and decoded once per batch or export, a plot once
    # per export, and a key that cannot be read failing once.
    _decode, _series = viewstore.decode_sidecars, viewstore.plot_series
    n_dec, n_ser = [], []
    viewstore.decode_sidecars = lambda d: (n_dec.append(1), _decode(d))[1]
    viewstore.plot_series = lambda *a, **k: (n_ser.append(1), _series(*a, **k))[1]
    try:
        reset()
        b4 = viewstore.plot_series_batch([
            dict(FD, key='BIN-X', plot_type='fcdur_xover_vs_time', points=True, labels=True),
            dict(FD, key='BIN-X', plot_type='fcdur_ocv_vs_time', points=True, labels=True),
            dict(FD, key='BIN-X', plot_type='fcdur_xover_vs_time', points=True),
            dict(FD, key='BIN-S', plot_type='fcdur_xover_vs_time', points=True)])
        check('a batch decodes each record once, however many of its plots it asks for',
              (len(b4['series']), len(n_dec)), (4, 2))
        reset()
        bad = viewstore.plot_series_batch([dict(FD, key='NOPE', plot_type='fcdur_xover_vs_time'),
                                           dict(FD, key='NOPE', plot_type='fcdur_ocv_vs_time')])
        check('... and a key it cannot read fails once: the index read again once, both missing',
              ([m['reason'][:8] for m in bad['missing']], sum(1 for _m, u in _calls if '/BIN-' not in u)),
              (['KeyError', 'KeyError'], 2))
        n_dec.clear()
        n_ser.clear()
        reset()
        twice = viewstore.custom_plot_curves([
            curve('BIN-X', XO, {'axis': 0, 'lines': [0], 'lines_labels': ['Crossover, 100% RH, window mean']}),
            curve('BIN-X', XO, {'axis': 0, 'lines': [1], 'lines_labels': ['Crossover, 50% RH, window mean']}),
            curve('BIN-X', XO, {'axis': 1, 'points': [0], 'points_labels': ['R_short']}),
            curve('BIN-S', XO, {'axis': 0, 'lines': [0], 'lines_labels': ['Crossover, 100% RH, window mean']}),
            curve('NOPE', XO, {'axis': 0, 'lines': [0], 'lines_labels': ['x']}),
            curve('NOPE', XO, {'axis': 0, 'lines': [1], 'lines_labels': ['y']})], 'cyc')
        check('an export reads each plot once and decodes each record once, its map included',
              (len(n_ser), len(n_dec), [bool(c['parts']) for c in twice]),
              (3, 2, [True, True, True, False, False, False]))
        check('... a key it cannot read says so for each of its curves',
              [c['reason'][:20] for c in twice[4:]], ['could not be read (K'] * 2)
    finally:
        viewstore.decode_sidecars, viewstore.plot_series = _decode, _series
finally:
    INDEX['runs'] = _orig
    for b in ('BIN-X', 'BIN-S', 'BIN-P', 'BIN-Q', 'BIN-B'):
        DETAILS.pop(BIN_TO_JOB.pop(b))
    reset()

print("a long read holds up no other request")
# A long test opened in Recall, downloaded, drawn or compared is a dozen slow
# reads of the store; a curve asked for meanwhile is answered without waiting.
import asyncio  # noqa: E402
import os  # noqa: E402
from concurrent.futures import Future  # noqa: E402

_jobs = _tf.mkdtemp()
os.environ.update(JOBS_DIR=_jobs, SIGNIN='off', MPLBACKEND='Agg')
import httpx  # noqa: E402

import app.main as portal  # noqa: E402


class _NoRun:
    """In place of the job executor: a comparison is staged, not drawn."""
    def submit(self, *a, **k):
        return Future()


async def beside(method, url, **kw):
    """(the long request's status, whether a short test's OCV was answered before it)."""
    order = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=portal.app), base_url='http://portal') as web:
        async def ask(name, wait, m, u, **k):
            await asyncio.sleep(wait)
            r = await web.request(m, u, **k)
            order.append(name)
            return r.status_code
        long, short = await asyncio.gather(
            ask('long', 0, method, url, **kw),
            ask('short', 0.02, 'POST', '/api/view/series', json={'selections': [dict(OCV_ASK, key='BIN-L6')]}))
    return long, short, order


jsonbin._request, portal.executor, _ex = slow_store, _NoRun(), portal.executor
try:
    for what, method, url, kw in (
            ('its run opened in Recall', 'GET', '/api/view/runs/BIN-L1', {}),
            ('its workbook', 'GET', '/api/view/export?key=BIN-L1', {}),
            ('a plot of it drawn', 'POST', '/api/view/render', {'json': {'key': 'BIN-L1', 'plot': LONG.format(1) + 'polcurve_c5_2h_S'}}),
            ('a comparison of its plots', 'POST', '/api/view/compare', {'json': {'from_chart': True, 'selections': [
                {'key': 'BIN-L1', 'plot': LONG.format(1) + f'polcurve_c5_{b}_S'} for b in ('bol', '2h', '10h')]}})):
        cold()
        viewstore.fetch_index()
        LAG[0] = 0.25
        check(f'{what}: a curve asked for meanwhile comes first', asyncio.run(beside(method, url, **kw)), (200, 200, ['short', 'long']))
        LAG[0] = 0.0
finally:
    jsonbin._request, portal.executor = mock_request, _ex
    LAG[0] = 0.0
    shutil.rmtree(_jobs, ignore_errors=True)
    reset()

print(f"\n{_passed} passed, {_failed} failed")
sys.exit(1 if _failed else 0)
