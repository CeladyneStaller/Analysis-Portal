"""
Offline harness for jsonbin.py. _request is mocked, so no network is touched.

Run:  python3 scripts/helpers/test_jsonbin.py
Exit code is non-zero if any assertion fails.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.helpers import jsonbin  # noqa: E402

_real_request = jsonbin._request          # before any mock stands in for it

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
#  Mock transport
# ─────────────────────────────────────────────────────────────────────

class Mock:
    """Records every call and returns scripted responses."""

    def __init__(self, index_runs=None, fail_on=None, new_bin_id='NEWBIN'):
        self.calls = []
        self.index_runs = list(index_runs or [])
        self.fail_on = fail_on or set()   # e.g. {'POST', 'PUT', 'GET'}
        self.new_bin_id = new_bin_id
        self.written_index = None

    def __call__(self, url, method='GET', body=None, extra_headers=None):
        self.calls.append({'url': url, 'method': method, 'body': body,
                           'headers': extra_headers or {}})
        if method in self.fail_on:
            raise RuntimeError(f"simulated {method} failure")
        if method == 'POST':
            return {'record': body, 'metadata': {'id': self.new_bin_id}}
        if method == 'GET':
            return {'record': {'schema': 2, 'runs': self.index_runs},
                    'metadata': {}}
        if method == 'PUT':
            self.written_index = body
            return {'record': body, 'metadata': {}}
        raise AssertionError(f'unexpected method {method}')


def _body(mock, method):
    """Body of the first call made with a given method."""
    return next(c['body'] for c in mock.calls if c['method'] == method)


def install(mock):
    jsonbin._request = mock


def configure(on=True):
    if on:
        os.environ['JSONBIN_API_KEY'] = 'testkey'
        os.environ['JSONBIN_COLLECTION_ID'] = 'COLL123'
        os.environ['JSONBIN_INDEX_BIN_ID'] = 'INDEX456'
    else:
        for k in ('JSONBIN_API_KEY', 'JSONBIN_COLLECTION_ID',
                  'JSONBIN_INDEX_BIN_ID'):
            os.environ.pop(k, None)


# ─────────────────────────────────────────────────────────────────────
#  Fixture output dir
# ─────────────────────────────────────────────────────────────────────

SIDECAR = {
    'plot_type': 'polcurve',
    'data': {'axes': [{
        'texts': [{'text': 'OCV = 0.950 V\nV @ 1 A/cm² = 0.559 V'}],
        'axhlines': [], 'axvlines': [], 'lines': [],
    }]},
}


def make_output(root):
    d = Path(root) / 'output' / '_plot_data'
    d.mkdir(parents=True, exist_ok=True)
    name = 'polcurve_b14_IV_80C_100RH_0o2H2_0o2Air_0kPa'
    (d / f'{name}.json').write_text(json.dumps(SIDECAR))
    return Path(root) / 'output'


def push(out, **kw):
    args = dict(job_id='20260430-220515-a3f1c2', sample_name='260126_FCS6',
                script='FC Polarization Curve', output_dir=out,
                input_files=['cellA.fcd'], script_short='PolCurve')
    args.update(kw)
    return jsonbin.push_job_metrics(**args)


# ─────────────────────────────────────────────────────────────────────

print("configuration")
configure(False)
check_true('unconfigured', not jsonbin.is_configured())
tmp = tempfile.mkdtemp()
try:
    out = make_output(tmp)
    r = push(out)
    check_true('skips when unconfigured', r['pushed'] is False)
    check_true('names the missing vars',
               'JSONBIN_API_KEY' in r['reason']
               and 'JSONBIN_COLLECTION_ID' in r['reason']
               and 'JSONBIN_INDEX_BIN_ID' in r['reason'], f"({r['reason']})")
finally:
    shutil.rmtree(tmp)

configure(True)
check_true('configured', jsonbin.is_configured())

print("happy path")
tmp = tempfile.mkdtemp()
try:
    out = make_output(tmp)
    m = Mock(); install(m)
    r = push(out)

    check_true('pushed', r['pushed'], f"({r['reason']})")
    check('bin id returned', r['bin_id'], 'NEWBIN')
    check('index length', r['n_runs'], 1)
    # The index is read first, to look the sample up, and read again under the
    # lock for the write, so an admin change written in between is not undone
    # — a new sample costs GET, POST, GET, PUT.
    check('four calls', [c['method'] for c in m.calls], ['GET', 'POST', 'GET', 'PUT'])
    check_true('a new sample is not reported as merged', not r['merged'])

    post = next(c for c in m.calls if c['method'] == 'POST')
    check('POST to bins root', post['url'], jsonbin._JSONBIN_BASE)
    check('collection header', post['headers'].get('X-Collection-Id'), 'COLL123')
    check('private on create', post['headers'].get('X-Bin-Private'), 'true')
    check_true('bin name set', post['headers'].get('X-Bin-Name', '').startswith(
        '260126_FCS6-PolCurve-'))
    check('detail body is schema 2', post['body']['schema'], 2)
    check_true('detail carries sidecars (tier 3)', 'sidecars' in post['body'])

    get = next(c for c in m.calls if c['method'] == 'GET')
    check('GET latest index', get['url'],
          f"{jsonbin._JSONBIN_BASE}/INDEX456/latest")

    put = next(c for c in m.calls if c['method'] == 'PUT')
    check('PUT index', put['url'], f"{jsonbin._JSONBIN_BASE}/INDEX456")
    check_true('PUT sends no X-Bin-Private',
               'X-Bin-Private' not in put['headers'])
    check('one run appended', len(put['body']['runs']), 1)
    entry = put['body']['runs'][0]
    check('entry points at detail bin', entry['bin_id'], 'NEWBIN')
    check('entry Data', len(entry['Data']), 1)
    check('entry key_values', entry['Data'][0]['key_values'],
          {'OCV': 0.95, 'V @ 1 A/cm²': 0.559})
    size = len(json.dumps(entry, ensure_ascii=False).encode())
    check_true('entry compact', size < 600, f'({size} B)')
finally:
    shutil.rmtree(tmp)

print("append preserves existing runs")
tmp = tempfile.mkdtemp()
try:
    out = make_output(tmp)
    m = Mock(index_runs=[{'job_id': 'older'}]); install(m)
    r = push(out)
    check('index length', r['n_runs'], 2)
    check('existing run kept', m.written_index['runs'][0]['job_id'], 'older')
    check('new run appended last',
          m.written_index['runs'][1]['job_id'], '20260430-220515-a3f1c2')
    check('schema preserved', m.written_index['schema'], 2)
finally:
    shutil.rmtree(tmp)

print("comparison exclusion")
tmp = tempfile.mkdtemp()
try:
    out = make_output(tmp)
    m = Mock(); install(m)
    r = push(out, script='Plot Comparison')
    check_true('not pushed', r['pushed'] is False)
    check_true('reason names comparison', 'comparison' in r['reason'])
    check('no HTTP calls at all', len(m.calls), 0)
finally:
    shutil.rmtree(tmp)

print("failure handling")
tmp = tempfile.mkdtemp()
try:
    out = make_output(tmp)

    # Detail bin creation fails: nothing written, no orphan.
    m = Mock(fail_on={'POST'}); install(m)
    r = push(out)
    check_true('create failure reported', r['pushed'] is False)
    check_true('no bin id on create failure', r['bin_id'] is None)
    check_true('reason mentions detail bin',
               'detail bin creation failed' in r['reason'], f"({r['reason']})")

    # Index append fails after the bin exists: fork D says keep the orphan.
    m = Mock(fail_on={'PUT'}); install(m)
    r = push(out)
    check_true('append failure reported', r['pushed'] is False)
    check('orphan bin id surfaced', r['bin_id'], 'NEWBIN')
    check_true('reason names the orphan',
               'orphan detail bin NEWBIN retained' in r['reason'],
               f"({r['reason']})")
    check_true('a created bin is described as an orphan',
               'orphan' in r['reason'])

    # Index read fails: same orphan treatment.
    m = Mock(fail_on={'GET'}); install(m)
    r = push(out)
    # A failing GET breaks the sample lookup first; the run still lands in a
    # new bin, and the index write then fails on the same GET.
    check_true('read failure still creates the bin', r['bin_id'] == 'NEWBIN')
    check_true('read failure is reported', not r['pushed'] and bool(r['reason']))
finally:
    shutil.rmtree(tmp)

print("sidecar selection and size guard")
tmp = tempfile.mkdtemp()
try:
    out = make_output(tmp)
    d = Path(out) / '_plot_data'
    # A heavy cleaning sidecar alongside the light polcurve one.
    (d / 'cleaning_cycles_a4_EClean50x.json').write_text(json.dumps(
        {'plot_type': 'cleaning_cycles',
         'data': {'axes': [{'texts': [{'text': 'Cycles = 50'}],
                            'axhlines': [], 'axvlines': [],
                            'lines': [{'y': list(range(2000))}]}]}}))

    original_excl = jsonbin.SIDECAR_EXCLUDE_BUCKETS
    original_max = jsonbin.MAX_BODY_BYTES

    # Default excludes cleaning by bucket, regardless of available room.
    jsonbin.SIDECAR_EXCLUDE_BUCKETS = {'cleaning'}
    m = Mock(); install(m)
    r = push(out)
    check_true('pushed with cleaning excluded', r['pushed'], f"({r['reason']})")
    check('one sidecar kept', r['sidecars_kept'], 1)
    check('cleaning dropped', r['sidecars_dropped'], 1)
    check_true('flagged omitted', r['sidecars_omitted'])
    check_true('reason counts them', '1 of 2 sidecars' in (r['reason'] or ''),
               f"({r['reason']})")
    # Full breakdown is reported even for buckets that were not stored.
    check_true('bucket breakdown reported',
               'cleaning' in r['sidecar_bytes_by_bucket']
               and 'polcurve' in r['sidecar_bytes_by_bucket'])
    sent = _body(m, 'POST')
    check_true('sidecars present', 'sidecars' in sent)

    # With nothing excluded, both are stored.
    jsonbin.SIDECAR_EXCLUDE_BUCKETS = set()
    m = Mock(); install(m)
    r = push(out)
    check('both kept when nothing excluded', r['sidecars_kept'], 2)
    check('none dropped', r['sidecars_dropped'], 0)
    check_true('not flagged omitted', not r['sidecars_omitted'])
    check_true('no reason on clean push', r['reason'] is None)

    # A budget too small for everything keeps the smallest and still pushes.
    jsonbin.MAX_BODY_BYTES = 4000
    m = Mock(); install(m)
    r = push(out)
    check_true('still pushes under a tight budget', r['pushed'],
               f"({r['reason']})")
    check_true('body within limit', r['body_bytes'] <= 4000,
               f"({r['body_bytes']} B)")
    check_true('something was dropped', r['sidecars_dropped'] >= 1)
    check('index still appended', len(m.written_index['runs']), 1)
    # Data holds one unit per analysis; find the polcurve one rather than
    # assuming ordering.
    pol = [d for d in m.written_index['runs'][0]['Data']
           if d['Analysis'] == 'polcurve']
    check('polcurve unit present', len(pol), 1)
    check_true('index entry unaffected by sidecar trimming',
               pol[0]['key_values']['OCV'] == 0.95)

    # A budget too small even for the base record degrades to no sidecars.
    jsonbin.MAX_BODY_BYTES = 200
    m = Mock(); install(m)
    r = push(out)
    check_true('still pushes when base alone is over', r['pushed'],
               f"({r['reason']})")
    sent = _body(m, 'POST')
    check_true('sidecars gone entirely', 'sidecars' not in sent)
    check_true('omission marked in record', 'sidecars_omitted' in sent)
    check_true('metrics survive', bool(sent.get('metrics')))

    jsonbin.SIDECAR_EXCLUDE_BUCKETS = original_excl
    jsonbin.MAX_BODY_BYTES = original_max
finally:
    shutil.rmtree(tmp)

print("merge by sample")

class MergeMock:
    """Index and detail bins that persist across pushes, like the real store."""

    def __init__(self):
        self.calls = []
        self.index = {'schema': 2, 'runs': []}
        self.bins = {}
        self._n = 0

    def __call__(self, url, method='GET', body=None, extra_headers=None):
        self.calls.append({'url': url, 'method': method, 'body': body,
                           'headers': extra_headers or {}})
        if method == 'POST':
            self._n += 1
            bid = f'BIN{self._n}'
            self.bins[bid] = json.loads(json.dumps(body))
            return {'record': body, 'metadata': {'id': bid}}
        if method == 'GET':
            for bid in self.bins:
                if f'/{bid}/' in url:
                    return {'record': json.loads(json.dumps(self.bins[bid]))}
            return {'record': json.loads(json.dumps(self.index))}
        if method == 'PUT':
            for bid in self.bins:
                if url.endswith(f'/{bid}'):
                    self.bins[bid] = json.loads(json.dumps(body))
                    return {'record': body}
            self.index = json.loads(json.dumps(body))
            return {'record': body}
        raise AssertionError(method)


def make_merge_output(root, plots):
    d = Path(root) / 'output' / '_plot_data'
    d.mkdir(parents=True, exist_ok=True)
    for name, pt, txt in plots:
        d_sc = {'plot_type': pt, 'data': {'axes': [{
            'texts': [{'text': txt}] if txt else [],
            'axhlines': [], 'axvlines': [], 'lines': []}]}}
        (d / f'{name}.json').write_text(json.dumps(d_sc))
    return Path(root) / 'output'


XO = lambda st: (f'crossover_{st}_G_H2X_80.3Cell-100RH_0.4WH2', 'crossover',
                 '|j_xover| = 1.2 mA/cm2')
PC = lambda st: (f'polcurve_{st}_G_PolarizationCurve_80.3Cell-95RH_0.2WH2',
                 'polcurve', 'OCV = 0.95 V')

tmp = tempfile.mkdtemp()
try:
    m = MergeMock(); install(m)
    SAMPLE = '260421_GSMA-Qual-1'

    # First push: a standalone crossover at two steps.
    out1 = make_merge_output(Path(tmp) / 'r1', [XO('a6'), XO('b28b')])
    r1 = jsonbin.push_job_metrics(
        job_id='job-1', sample_name=SAMPLE, script='H2 Crossover',
        output_dir=out1, input_files=['a.csv'], script_short='XO')
    check_true('first push succeeds', r1['pushed'], f"({r1['reason']})")
    check_true('first push is not a merge', not r1['merged'])
    check('index has one entry', len(m.index['runs']), 1)
    first_bin = r1['bin_id']

    # Second push: Full Analysis covering one of those steps plus new ones.
    out2 = make_merge_output(Path(tmp) / 'r2', [PC('b17b'), PC('c6'), XO('a6')])
    r2 = jsonbin.push_job_metrics(
        job_id='job-2', sample_name=SAMPLE, script='Fuel Cell Full Analysis',
        output_dir=out2, input_files=['b.csv'], script_short='FCA')
    check_true('second push succeeds', r2['pushed'], f"({r2['reason']})")
    check_true('second push reports a merge', r2['merged'])
    check('same bin reused', r2['bin_id'], first_bin)
    check('index still has one entry', len(m.index['runs']), 1)
    check('n_jobs tracks contributors', r2['n_jobs'], 2)

    # The merged bin holds both runs' data, with the covered step replaced.
    binrec = m.bins[first_bin]
    check('merged bin has both buckets',
          sorted(binrec['metrics'].keys()), ['crossover', 'polcurve'])
    check('untouched crossover step survives',
          len(binrec['metrics']['crossover']), 2)
    check('polcurve added', len(binrec['metrics']['polcurve']), 2)
    check('provenance records both jobs',
          [j['job_id'] for j in binrec['jobs']], ['job-1', 'job-2'])

    entry = m.index['runs'][0]
    units = sorted((u['Analysis'], u['step']) for u in entry['Data'])
    check('index units match the bin', units,
          [('crossover', 'a6'), ('crossover', 'b28b'),
           ('polcurve', 'b17b'), ('polcurve', 'c6')])
    check('entry job_id is the last writer', entry['job_id'], 'job-2')

    # A different sample must not merge into this one.
    out3 = make_merge_output(Path(tmp) / 'r3', [PC('b17b')])
    r3 = jsonbin.push_job_metrics(
        job_id='job-3', sample_name='260429_GSMA-Qual-3',
        script='Fuel Cell Full Analysis', output_dir=out3,
        input_files=['c.csv'], script_short='FCA')
    check_true('different sample is not merged', not r3['merged'])
    check('different sample gets its own bin', r3['bin_id'] != first_bin, True)
    check('index now has two entries', len(m.index['runs']), 2)

    # The kill switch restores append-only behaviour.
    jsonbin.MERGE_BY_SAMPLE = False
    out4 = make_merge_output(Path(tmp) / 'r4', [XO('a6')])
    r4 = jsonbin.push_job_metrics(
        job_id='job-4', sample_name=SAMPLE, script='H2 Crossover',
        output_dir=out4, input_files=['d.csv'], script_short='XO')
    check_true('kill switch disables merging', not r4['merged'])
    check('kill switch appends instead', len(m.index['runs']), 3)
    jsonbin.MERGE_BY_SAMPLE = True
finally:
    shutil.rmtree(tmp)

print("characterization bins")
from scripts.helpers.record import (  # noqa: E402
    attach_sidecars, decode_sidecars, encode_sidecars,
)


class BlockStore:
    """Bins that persist, DELETE included, with failures on cue: `fail` maps
    a method to how many more calls of it fail (-1: all), `fail_bins` names
    bins whose reads fail, and `put_then_fail` applies a PUT and then raises,
    as a write whose answer was lost."""

    def __init__(self):
        self.bins, self.calls, self.n = {}, [], 0
        self.index = {'schema': 2, 'runs': []}
        self.fail, self.fail_bins, self.put_then_fail = {}, set(), False

    def _bid(self, url):
        tail = url.rstrip('/').split('/')
        return tail[-2] if tail[-1] == 'latest' else tail[-1]

    def __call__(self, url, method='GET', body=None, extra_headers=None):
        self.calls.append((method, url, body, dict(extra_headers or {})))
        left = self.fail.get(method, 0)
        if left:
            self.fail[method] = left - 1 if left > 0 else -1
            raise RuntimeError(f'simulated {method} failure')
        cp = lambda x: json.loads(json.dumps(x))
        if method == 'POST':
            self.n += 1
            bid = f'B{self.n}'
            self.bins[bid] = cp(body)
            return {'record': body, 'metadata': {'id': bid}}
        bid = self._bid(url)
        if bid == 'INDEX456':
            if method == 'GET':
                return {'record': cp(self.index)}
            self.index = cp(body)
            return {'record': body}
        if bid not in self.bins or (method == 'GET' and bid in self.fail_bins):
            raise RuntimeError(f'JSONBin HTTP 404 on {method} {url}')
        if method == 'GET':
            return {'record': cp(self.bins[bid])}
        if method == 'PUT':
            self.bins[bid] = cp(body)
            if self.put_then_fail:
                self.put_then_fail = False
                raise RuntimeError('simulated lost answer')
            return {'record': body}
        if method == 'DELETE':
            del self.bins[bid]
            return {}
        raise AssertionError(method)

    def count(self, method):
        return sum(1 for c in self.calls if c[0] == method)

    def blocks(self):
        return sorted(b for b, r in self.bins.items() if r.get('kind') == jsonbin.BLOCK_KIND)


def msc(step=None, n=40, pt='polcurve', seed=0):
    """A sidecar of some weight, its step declared when given."""
    sc = {'plot_type': pt, 'data': {'axes': [{'texts': [], 'axhlines': [], 'axvlines': [],
                                              'lines': [{'x': [seed + i * 0.37 for i in range(n)],
                                                         'y': [(seed * 7 + i) ** 0.5 for i in range(n)]}]}]}}
    if step:
        sc['metadata'] = {'conditions': {'step': step}}
    return sc


OWN = {'S-FCDurability-fcdur_timeline': msc(pt='fcdur_timeline'),
       'S-FCDurability-polcurve_batch_overlay': msc(pt='polcurve_overlay', seed=3)}
CHARS = {'S-FCDurability-polcurve_a6_bol_X': msc('bol-a6', seed=1),
         'S-FCDurability-eis_a5_bol_X': msc('bol-a5', pt='eis', seed=2),
         'S-FCDurability-polcurve_c5_2h_X': msc('2h-c5', seed=4),
         'S-FCDurability-crossover_c2_2h-2_X': msc('2h-c2-2', pt='crossover', seed=5)}


def rec_with(sidecars, **extra):
    """A record filing each plot, as a pushed one does: a metrics entry for
    every plot, under the step its plot data declares."""
    from scripts.helpers.record import plot_bucket
    metrics = {}
    for n_, sc_ in sidecars.items():
        metrics.setdefault(plot_bucket(sc_['plot_type']), {})[n_] = {
            'conditions': dict((sc_.get('metadata') or {}).get('conditions') or {}), 'values': {}}
    r = {'schema': 2, 'sample_name': '260601_DUR-1', 'script': 'FC Durability', 'job_id': 'j',
         'timestamp': 't', 'metrics': metrics, **extra}
    attach_sidecars(r, dict(sidecars))
    return r


bs = BlockStore(); install(bs)
r0 = rec_with({**OWN, **CHARS})
bid = jsonbin.create_detail_bin(r0, name='260601_DUR-1-FCDurability')
main = bs.bins[bid]
refs = main.get(jsonbin.BLOCKS_KEY) or []
check('create: the record keeps its own plot data; each characterization goes to a bin of its own',
      (sorted(decode_sidecars(main)), [(r['block'], r['part'], r['plots']) for r in refs]),
      (sorted(OWN), [('2h', 1, ['S-FCDurability-crossover_c2_2h-2_X', 'S-FCDurability-polcurve_c5_2h_X']),
                     ('bol', 1, ['S-FCDurability-eis_a5_bol_X', 'S-FCDurability-polcurve_a6_bol_X'])]))
blk = bs.bins[refs[1]['bin']]
check('... a characterization bin: its kind, sample, block and plot data',
      (blk['kind'], blk['sample_name'], blk['block'], blk['part'], sorted(decode_sidecars(blk))),
      (jsonbin.BLOCK_KIND, '260601_DUR-1', 'bol', 1, ['S-FCDurability-eis_a5_bol_X',
                                                       'S-FCDurability-polcurve_a6_bol_X']))
check('... named after the record, private, in the collection',
      [(c[3].get('X-Bin-Name'), c[3].get('X-Bin-Private'), c[3].get('X-Collection-Id'))
       for c in bs.calls if c[0] == 'POST'],
      [('260601_DUR-1-FCDurability-plot-data-2h', 'true', 'COLL123'),
       ('260601_DUR-1-FCDurability-plot-data-bol', 'true', 'COLL123'),
       ('260601_DUR-1-FCDurability', 'true', 'COLL123')])
check('... the record says what its plot data weighs, wherever it is kept',
      sorted(main.get('sidecar_bytes_by_bucket') or {}),
      ['crossover', 'eis', 'fc_durability', 'polcurve'])
check('... and the caller\'s record lists the bins', r0.get(jsonbin.BLOCKS_KEY), refs)

jsonbin._block_cache.clear()
got = jsonbin.fetch_detail_bin(bid)
check('fetch: the record whole again, every plot as written',
      decode_sidecars(got), {**OWN, **CHARS})
n_get = bs.count('GET')
jsonbin.fetch_detail_bin(bid)
check('... a characterization bin is read once: it never changes', bs.count('GET') - n_get, 1)

# Written back unchanged: nothing created, nothing deleted.
calls0 = len(bs.calls)
jsonbin.update_detail_bin(bid, got)
check('update unchanged: the record read for its bins, then written; no bin made or deleted',
      [c[0] for c in bs.calls[calls0:]], ['GET', 'PUT'])
check('... the same bins listed', bs.bins[bid][jsonbin.BLOCKS_KEY], refs)
calls0 = len(bs.calls)
jsonbin.update_detail_bin(bid, got, current_blocks=refs)
check('... given them, not even read', [c[0] for c in bs.calls[calls0:]], ['PUT'])

# One characterization's plot data changed and one gone: a new bin for it,
# the old ones deleted once the record is written.
changed = {**OWN, 'S-FCDurability-polcurve_a6_bol_X': msc('bol-a6', seed=9),
           'S-FCDurability-eis_a5_bol_X': CHARS['S-FCDurability-eis_a5_bol_X']}
old_bins = {r['block']: r['bin'] for r in refs}
calls0 = len(bs.calls)
jsonbin.update_detail_bin(bid, rec_with(changed))
new_refs = bs.bins[bid][jsonbin.BLOCKS_KEY]
check('update changed: the changed characterization in a new bin, written before the record, the '
      'superseded and the dropped deleted after it',
      ([c[0] for c in bs.calls[calls0:]], [r['block'] for r in new_refs],
       old_bins['bol'] in bs.bins, old_bins['2h'] in bs.bins, bs.blocks()),
      (['GET', 'POST', 'PUT', 'DELETE', 'DELETE'], ['bol'], False, False, [new_refs[0]['bin']]))
jsonbin._block_cache.clear()
check('... read back as written', decode_sidecars(jsonbin.fetch_detail_bin(bid)), changed)

# A record with no characterizations is written as it is.
plain = rec_with(OWN)
calls0 = len(bs.calls)
jsonbin.update_detail_bin(bid, plain, current_blocks=new_refs)
check('a record without characterizations: written as it is, its old bins deleted',
      (bs.bins[bid] == {k: v for k, v in plain.items()}, bs.blocks(), [c[0] for c in bs.calls[calls0:]],
       jsonbin.BLOCKS_KEY in plain),
      (True, [], ['PUT', 'DELETE'], False))

# The record's write fails: the bins made for it are deleted, the stored
# record and its bins untouched.
jsonbin.update_detail_bin(bid, rec_with({**OWN, **CHARS}))
before = json.loads(json.dumps(bs.bins))
bs.fail = {'PUT': -1}
try:
    jsonbin.update_detail_bin(bid, rec_with({**OWN, 'S-FCDurability-polcurve_c9_6h_X': msc('6h-c9', seed=6)}))
    raised = False
except RuntimeError:
    raised = True
bs.fail = {}
check('a failed write raises, deletes the bin it made, and leaves the store as it was',
      (raised, bs.bins == before), (True, True))
# Written though its answer was lost: the bin it lists is kept.
bs.put_then_fail = True
try:
    jsonbin.update_detail_bin(bid, rec_with({**OWN, 'S-FCDurability-polcurve_c9_6h_X': msc('6h-c9', seed=6)}))
except RuntimeError:
    pass
listed = [r['bin'] for r in bs.bins[bid].get(jsonbin.BLOCKS_KEY) or []]
check('... a write that went through though its answer was lost keeps the bin its record lists',
      (len(listed), all(b in bs.bins for b in listed)), (1, True))
# ... and when the record cannot be read to tell, the bin is kept: a bin left
# over costs less than a record listing one that is gone.
cur = bs.bins[bid][jsonbin.BLOCKS_KEY]
bs.put_then_fail = True
bs.fail_bins = {bid}
try:
    jsonbin.update_detail_bin(bid, rec_with({**OWN, 'S-FCDurability-polcurve_c9_8h_X': msc('8h-c9', seed=8)}),
                              current_blocks=cur)
except RuntimeError:
    pass
bs.fail_bins = set()
check('... and one whose record cannot then be read to tell keeps the bin it made',
      [r['block'] for r in bs.bins[bid].get(jsonbin.BLOCKS_KEY) or []
       if r['bin'] in bs.bins], ['8h'])
# A characterization's bin fails to be made: none left behind.
n_bins = len(bs.bins)
bs.fail = {'POST': 0}
calls0 = len(bs.calls)


class FailSecondPost:
    def __init__(self, inner):
        self.inner, self.posts = inner, 0

    def __call__(self, url, method='GET', body=None, extra_headers=None):
        if method == 'POST':
            self.posts += 1
            if self.posts == 2:
                raise RuntimeError('simulated POST failure')
        return self.inner(url, method, body, extra_headers)


install(FailSecondPost(bs))
try:
    jsonbin.create_detail_bin(rec_with({**OWN, **CHARS}), name='x')
    raised = False
except RuntimeError:
    raised = True
install(bs)
check('a characterization bin that cannot be made: the create raises, and the one made is deleted',
      (raised, len(bs.bins)), (True, n_bins))
fp = FailSecondPost(bs)
fp.posts = -1                       # the third POST, the record's own, fails
install(fp)
try:
    jsonbin.create_detail_bin(rec_with({**OWN, **CHARS}), name='x')
    raised = False
except RuntimeError:
    raised = True
install(bs)
check('... and when the record itself cannot be made, the bins made for it are deleted',
      (raised, len(bs.bins)), (True, n_bins))

# Reading: a characterization bin that cannot be read fails a read to write
# back; the views get the rest, with what is missing named.
bid2 = jsonbin.create_detail_bin(rec_with({**OWN, **CHARS}), name='y')
refs2 = bs.bins[bid2][jsonbin.BLOCKS_KEY]
jsonbin._block_cache.clear()
bs.fail_bins = {refs2[0]['bin']}
try:
    jsonbin.fetch_detail_bin(bid2)
    strict_raised = False
except RuntimeError as e:
    strict_raised = refs2[0]['bin'] in str(e)
loose = jsonbin.fetch_detail_bin(bid2, strict=False)
bs.fail_bins = set()
check('fetch: an unreadable characterization fails a strict read, naming its bin; a loose one '
      'gets the rest and names what is missing',
      (strict_raised, sorted(decode_sidecars(loose)), [m['block'] for m in loose.get('sidecars_missing', [])]),
      (True, sorted([*OWN, 'S-FCDurability-eis_a5_bol_X', 'S-FCDurability-polcurve_a6_bol_X']), ['2h']))
# A record read loosely and written back never carries the note.
jsonbin.update_detail_bin(bid2, loose)
check('... written back, the note is not, and the bin it could not read is kept as it was, still '
      'listed, the rest as before',
      ('sidecars_missing' in bs.bins[bid2], refs2[0] in bs.bins[bid2][jsonbin.BLOCKS_KEY],
       refs2[0]['bin'] in bs.bins, [r['bin'] for r in bs.bins[bid2][jsonbin.BLOCKS_KEY]]
       == [r['bin'] for r in refs2]),
      (False, True, True, True))
jsonbin._block_cache.clear()
check('... and the record reads whole again once it can be', decode_sidecars(jsonbin.fetch_detail_bin(bid2)),
      {**OWN, **CHARS})
# A record read without its characterizations, written back: none of them
# read, every one kept as it is.
raw = jsonbin.fetch_detail_bin(bid2, hydrate=False)
calls0 = len(bs.calls)
raw['stand'] = 'FCTS 2'
jsonbin.update_detail_bin(bid2, raw, current_blocks=raw.get(jsonbin.BLOCKS_KEY))
check('read without its characterizations and written back: only the record read and written, '
      'every bin kept as it is',
      ([c[0] + (' block' if c[1].rstrip('/').split('/')[-2 if c[1].endswith('latest') else -1]
                in {r['bin'] for r in refs2} else '') for c in bs.calls[calls0:]],
       [r['bin'] for r in bs.bins[bid2][jsonbin.BLOCKS_KEY]] == [r['bin'] for r in refs2],
       bs.bins[bid2].get('stand')),
      (['PUT'], True, 'FCTS 2'))
# Unless the list itself cannot be read: then nothing is written.
bs.fail_bins = {bid2}
try:
    jsonbin.update_detail_bin(bid2, rec_with(OWN))
    raised = False
except RuntimeError:
    raised = True
bs.fail_bins = set()
check('... and a write that cannot read the list it would keep or replace is refused',
      (raised, [r['bin'] for r in bs.bins[bid2][jsonbin.BLOCKS_KEY]] == [r['bin'] for r in refs2]),
      (True, True))

# Deleting a record deletes its characterization bins; one whose list cannot
# be read is not deleted.
bs.fail_bins = {bid2}
try:
    jsonbin.delete_detail_bin(bid2)
    raised = False
except RuntimeError:
    raised = True
bs.fail_bins = set()
check('delete: a record whose list of bins cannot be read is left whole', (raised, bid2 in bs.bins,
      all(r['bin'] in bs.bins for r in refs2)), (True, True, True))
bid3 = jsonbin.create_detail_bin(rec_with({**OWN, **CHARS}), name='z')
blocks3 = [r['bin'] for r in bs.bins[bid3][jsonbin.BLOCKS_KEY]]
jsonbin.delete_detail_bin(bid3)
check('delete: the record and its characterization bins gone',
      (bid3 in bs.bins, [b for b in blocks3 if b in bs.bins]), (False, []))
bid4 = jsonbin.create_detail_bin(rec_with({**OWN, **CHARS}), name='w')
blocks4 = [r['bin'] for r in bs.bins[bid4][jsonbin.BLOCKS_KEY]]


class FailDelete:
    def __init__(self, inner, which):
        self.inner, self.which = inner, which

    def __call__(self, url, method='GET', body=None, extra_headers=None):
        if method == 'DELETE' and url.endswith('/' + self.which):
            raise RuntimeError('simulated DELETE failure')
        return self.inner(url, method, body, extra_headers)


install(FailDelete(bs, blocks4[0]))
jsonbin.delete_detail_bin(bid4)
check('... a characterization bin that cannot be deleted is left, the rest go',
      (bid4 in bs.bins, blocks4[0] in bs.bins, blocks4[1] in bs.bins), (False, True, False))
bid5 = jsonbin.create_detail_bin(rec_with({**OWN, **CHARS}), name='v')
blocks5 = [r['bin'] for r in bs.bins[bid5][jsonbin.BLOCKS_KEY]]
install(FailDelete(bs, bid5))
try:
    jsonbin.delete_detail_bin(bid5)
    raised = False
except RuntimeError:
    raised = True
install(bs)
check('... the record that cannot be deleted raises, its bins kept',
      (raised, bid5 in bs.bins, all(b in bs.bins for b in blocks5)), (True, True, True))

# A characterization too large for one bin is stored in parts; a plot too
# large even alone is left out, and said to be.
orig_max = jsonbin.MAX_BODY_BYTES
jsonbin.MAX_BODY_BYTES = 9000
big = {f'S-FCDurability-polcurve_c{k}_bol_X': msc(f'bol-c{k}', n=150, seed=k) for k in range(1, 7)}
huge = {'S-FCDurability-polcurve_c99_bol_X': msc('bol-c99', n=9000, seed=99)}
bid6 = jsonbin.create_detail_bin(rec_with({**big, **huge}), name='u')
refs6 = bs.bins[bid6][jsonbin.BLOCKS_KEY]
sizes6 = [len(json.dumps(bs.bins[r['bin']])) for r in refs6]
jsonbin._block_cache.clear()
back6 = decode_sidecars(jsonbin.fetch_detail_bin(bid6))
jsonbin.MAX_BODY_BYTES = orig_max
check('parts: a characterization past the limit split until each part fits, none lost but the '
      'plot too large alone, which is said to be left out',
      (len(refs6) > 1, all(sz <= 9000 for sz in sizes6), [r['part'] for r in refs6] == list(range(1, len(refs6) + 1)),
       back6 == big, 'too large' in (bs.bins[bid6].get('sidecars_omitted') or '')),
      (True, True, True, True, True))

# The budget: measurements take none of the record's room.
orig_excl = jsonbin.SIDECAR_EXCLUDE_BUCKETS
jsonbin.SIDECAR_EXCLUDE_BUCKETS = {'cleaning'}
heavy_chars = {f'S-FCDurability-polcurve_c{k}_{k * 10}h_X': msc(f'{k * 10}h-c{k}', n=3000, seed=k)
               for k in range(1, 9)}
cleaning_char = {'S-FCDurability-cleaning_c50_bol_X': msc('bol-c50', pt='cleaning_cycles', seed=50)}
jsonbin.MAX_BODY_BYTES = 20000
fitted, kept, dropped, body = jsonbin.fit_record_to_budget(
    rec_with({}), {**OWN, **heavy_chars, **cleaning_char})
out_, refs_, created_ = jsonbin._split_for_write(fitted, [], 'fit')
jsonbin.MAX_BODY_BYTES = orig_max
check('fit: every measurement kept whatever its weight, an excluded bucket\'s left out, the record\'s '
      'own fitted in the room the list of bins leaves',
      (sorted(kept) == sorted({**OWN, **heavy_chars}), dropped, body <= 20000,
       len(json.dumps(out_)) <= body, sorted(decode_sidecars(fitted)) == sorted(kept)),
      (True, ['S-FCDurability-cleaning_c50_bol_X'], True, True, True))
for bid_ in created_:
    jsonbin._delete_bin(bid_)
jsonbin.MAX_BODY_BYTES = 2500
fitted, kept, dropped, body = jsonbin.fit_record_to_budget(rec_with({}), {**OWN, **heavy_chars})
jsonbin.MAX_BODY_BYTES = orig_max
check('... and when not even the record\'s own fit, the measurements are still all there',
      (sorted(dropped), sorted(decode_sidecars(fitted)) == sorted(heavy_chars),
       'transport limit' in (fitted.get('sidecars_omitted') or '')),
      (sorted(OWN), True, True))
# A measured kind excluded while the record's own plot data has to be fitted:
# nothing looked up that is not there.
big_own = {'S-FCDurability-fcdur_ocv_vs_time': msc(pt='fcdur_ocv_vs_time', n=6000, seed=77)}
jsonbin.SIDECAR_EXCLUDE_BUCKETS = {'cleaning', 'eis'}
jsonbin.MAX_BODY_BYTES = 20000
try:
    fitted, kept, dropped, body = jsonbin.fit_record_to_budget(rec_with({}), {**OWN, **big_own, **CHARS})
    fit_ok = (sorted(dropped), body <= 20000, sorted(n for n in kept if n in CHARS))
except Exception as e:
    fit_ok = f'{type(e).__name__}: {e}'
jsonbin.MAX_BODY_BYTES = orig_max
check("... an excluded measured kind and the record's own fitted by eviction: the excluded left out, "
      'the heavy own plot evicted, the rest kept',
      fit_ok, (['S-FCDurability-eis_a5_bol_X', 'S-FCDurability-fcdur_ocv_vs_time'], True,
               sorted(n for n in CHARS if 'eis' not in n)))
jsonbin.SIDECAR_EXCLUDE_BUCKETS = orig_excl
# A write that files no measurement of its own but carries the stored record's
# bins forward (a Full Analysis pushed to a durability sample, say): the list
# of those bins is counted in the budget as well.
carry_refs = [{'block': f'{k}h', 'part': 1, 'bin': f'CARRY{k}', 'hash': f'{k:016d}',
               'plots': [f'S-FCDurability-polcurve_c{k}_{k}h_X{j}' for j in range(8)]} for k in range(1, 22)]
carry_rec = rec_with({**OWN, **big_own})
for ref in carry_refs:          # filed by the record, their plot data in those bins
    for n_ in ref['plots']:
        carry_rec['metrics'].setdefault('polcurve', {})[n_] = {
            'conditions': {'step': f"{ref['block']}-c1"}, 'values': {}}
jsonbin.MAX_BODY_BYTES = 60000
fitted, kept, dropped, body = jsonbin.fit_record_to_budget(carry_rec, decode_sidecars(carry_rec),
                                                           current_blocks=carry_refs)
out_, refs_, created_ = jsonbin._split_for_write(fitted, carry_refs, 'fit')
sent = len(json.dumps(out_, ensure_ascii=False).encode())
jsonbin.MAX_BODY_BYTES = orig_max
check('... the bins a write carries forward counted in the budget: what is sent within it, and no more '
      'than the fit says',
      (len(refs_), created_, sent <= 60000, sent <= body, 'S-FCDurability-fcdur_ocv_vs_time' in dropped),
      (21, [], True, True, True))

# A bin kept for a plot the record still files can hold one a later analysis
# displaced: read back, only what the record files comes with it, and a write
# of what was read stores the displaced plot no more.
bid7 = jsonbin.create_detail_bin(rec_with({**OWN, **CHARS}), name='t')
raw7 = jsonbin.fetch_detail_bin(bid7, hydrate=False)
gone7 = 'S-FCDurability-polcurve_a6_bol_X'
del raw7['metrics']['polcurve'][gone7]
jsonbin.update_detail_bin(bid7, raw7, current_blocks=raw7.get(jsonbin.BLOCKS_KEY))
kept7 = [r['bin'] for r in bs.bins[bid7][jsonbin.BLOCKS_KEY]]
held7 = any(gone7 in decode_sidecars(bs.bins[b_]) for b_ in kept7)
jsonbin._block_cache.clear()
whole7 = jsonbin.fetch_detail_bin(bid7)
back7 = decode_sidecars(whole7)
jsonbin.update_detail_bin(bid7, whole7)
jsonbin._block_cache.clear()
check('fetch: a displaced plot left in a kept bin is not read back; written back, no bin holds it',
      (held7, sorted(back7),
       [b_ for b_ in kept7 if b_ in bs.bins and gone7 in decode_sidecars(bs.bins[b_])],
       any(gone7 in decode_sidecars(bs.bins[r['bin']]) for r in bs.bins[bid7][jsonbin.BLOCKS_KEY]),
       sorted(decode_sidecars(jsonbin.fetch_detail_bin(bid7)))),
      (True, sorted(n for n in {**OWN, **CHARS} if n != gone7), [], False,
       sorted(n for n in {**OWN, **CHARS} if n != gone7)))

# Through a push: an FC Durability run's measurements in their bins, the
# record's own in it; a re-run of the same plots changes no bin.
tmp = tempfile.mkdtemp()
try:
    bs = BlockStore(); install(bs)
    d = Path(tmp) / 'o' / '_plot_data'
    d.mkdir(parents=True)
    for n_, sc_ in {**OWN, **CHARS}.items():
        (d / f'{n_}.json').write_text(json.dumps(sc_))
    r1 = jsonbin.push_job_metrics(job_id='jd1', sample_name='260601_DUR-1', script='FC Durability',
                                  output_dir=Path(tmp) / 'o', input_files=['a.csv'], script_short='FCDurability')
    e1 = bs.index['runs'][0]
    check('push: stored, the measurements in their characterizations\' bins',
          (r1['pushed'], r1['sidecars_kept'], [r['block'] for r in bs.bins[e1['bin_id']][jsonbin.BLOCKS_KEY]],
           sorted(decode_sidecars(bs.bins[e1['bin_id']]))),
          (True, 6, ['2h', 'bol'], sorted(OWN)))
    check('... the push says how large the index now is, as written', r1['index_bytes'],
          len(json.dumps(bs.index).encode()))
    blocks_before = bs.blocks()
    posts = bs.count('POST')
    r2 = jsonbin.push_job_metrics(job_id='jd2', sample_name='260601_DUR-1', script='FC Durability',
                                  output_dir=Path(tmp) / 'o', input_files=['a.csv'], script_short='FCDurability')
    check('... pushed again unchanged: merged, no bin made or deleted',
          (r2['merged'], bs.count('POST') - posts, bs.count('DELETE'), bs.blocks() == blocks_before),
          (True, 0, 0, True))
    (d / 'S-FCDurability-crossover_c2_2h-2_X.json').unlink()
    jsonbin.push_job_metrics(job_id='jd3', sample_name='260601_DUR-1', script='FC Durability',
                             output_dir=Path(tmp) / 'o', input_files=['a.csv'], script_short='FCDurability')
    whole = jsonbin.fetch_detail_bin(bs.index['runs'][0]['bin_id'])
    check('... re-run without one measurement: its plot and its plot data gone, its bin with them',
          (sorted(decode_sidecars(whole)), sorted(n for p_ in whole['metrics'].values() for n in p_),
           [r['block'] for r in whole[jsonbin.BLOCKS_KEY]], len(bs.blocks())),
          (sorted([*OWN, 'S-FCDurability-eis_a5_bol_X', 'S-FCDurability-polcurve_a6_bol_X',
                   'S-FCDurability-polcurve_c5_2h_X']),
           sorted([*OWN, 'S-FCDurability-eis_a5_bol_X', 'S-FCDurability-polcurve_a6_bol_X',
                   'S-FCDurability-polcurve_c5_2h_X']), ['2h', 'bol'], 2))
    # A characterization bin that cannot be read costs a push nothing: the
    # record's own bin is all it reads. A Full Analysis pushed then leaves the
    # measurements, their bins kept as they are.
    e_bin = bs.index['runs'][0]['bin_id']
    refs_now = bs.bins[e_bin][jsonbin.BLOCKS_KEY]
    bs.fail_bins = {refs_now[0]['bin']}
    jsonbin._block_cache.clear()          # unreadable, not served from the cache
    fa = Path(tmp) / 'fa' / '_plot_data'
    fa.mkdir(parents=True)
    (fa / 'S-FCAnalysis-polcurve_c40_S_X.json').write_text(json.dumps(msc(None, seed=40)))
    n_calls = len(bs.calls)
    r4 = jsonbin.push_job_metrics(job_id='jf4', sample_name='260601_DUR-1', script='Fuel Cell Full Analysis',
                                  output_dir=Path(tmp) / 'fa', input_files=['c40.csv'], script_short='FCAnalysis')
    block_reads = [c[1] for c in bs.calls[n_calls:]
                   if c[0] == 'GET' and any(f"/{r['bin']}/" in c[1] for r in refs_now)]
    rec4 = bs.bins[e_bin]
    MEAS = ['S-FCDurability-eis_a5_bol_X', 'S-FCDurability-polcurve_a6_bol_X', 'S-FCDurability-polcurve_c5_2h_X']
    check('a push while a characterization bin cannot be read: merged into the sample, none of its bins '
          'read, each kept and listed as it was; the body it says it sent no smaller than the one it did',
          (r4['pushed'], r4['merged'], len(bs.index['runs']), block_reads,
           [r['bin'] for r in rec4[jsonbin.BLOCKS_KEY]] == [r['bin'] for r in refs_now],
           sorted(n for p_ in rec4['metrics'].values() for n in p_),
           r4['body_bytes'] >= len(json.dumps(rec4, ensure_ascii=False).encode())),
          (True, True, 1, [], True, sorted([*OWN, *MEAS, 'S-FCAnalysis-polcurve_c40_S_X']), True))
    # A durability re-run then, the bin still unreadable: merged as well, its
    # measurements' bins kept where their plot data is unchanged.
    r5 = jsonbin.push_job_metrics(job_id='jd5', sample_name='260601_DUR-1', script='FC Durability',
                                  output_dir=Path(tmp) / 'o', input_files=['a.csv'], script_short='FCDurability')
    bs.fail_bins = set()
    jsonbin._block_cache.clear()
    whole5 = jsonbin.fetch_detail_bin(e_bin)
    check('... and a durability re-run: merged, the Full Analysis kept, the sample read whole once the '
          'bin can be',
          (r5['pushed'], r5['merged'], len(bs.index['runs']), sorted(decode_sidecars(whole5)),
           sorted((u['Analysis'], u['step']) for u in bs.index['runs'][0]['Data'])),
          (True, True, 1, sorted([*OWN, *MEAS, 'S-FCAnalysis-polcurve_c40_S_X']),
           [('eis', 'bol-a5'), ('fc_durability', ''), ('polcurve', '2h-c5'), ('polcurve', 'bol-a6'),
            ('polcurve', 'c40')]))
    # A durability run that measured c40 itself: the Full Analysis of that file
    # goes, its plot data with it, none of it carried into the record.
    d40 = Path(tmp) / 'o40' / '_plot_data'
    d40.mkdir(parents=True)
    for n_, sc_ in {**OWN, 'S-FCDurability-polcurve_c40_150h_X': msc('150h-c40', seed=41)}.items():
        (d40 / f'{n_}.json').write_text(json.dumps(sc_))
    r6 = jsonbin.push_job_metrics(job_id='jd6', sample_name='260601_DUR-1', script='FC Durability',
                                  output_dir=Path(tmp) / 'o40', input_files=['a.csv'],
                                  script_short='FCDurability')
    main6 = bs.bins[e_bin]
    check('... and one that measured c40 itself: the Full Analysis of that file gone, its plot data '
          'not carried into the record',
          (r6['pushed'], 'S-FCAnalysis-polcurve_c40_S_X' in decode_sidecars(main6),
           sorted(n for p_ in main6['metrics'].values() for n in p_),
           [r['block'] for r in main6[jsonbin.BLOCKS_KEY]]),
          (True, False, sorted([*OWN, 'S-FCDurability-polcurve_c40_150h_X']), ['150h']))
    # Past 80% of the transport limit, a push says how large the index has
    # grown; short of it, nothing.
    import contextlib as _cl
    import io as _io
    _max = jsonbin.MAX_BODY_BYTES
    said = []
    for share in (0.85, 0.75):
        size = jsonbin.index_bytes(bs.index)
        jsonbin.MAX_BODY_BYTES = int(size / share)
        with _cl.redirect_stdout(_io.StringIO()) as out_:
            jsonbin.push_job_metrics(job_id='jf6', sample_name='260601_DUR-1', script='Fuel Cell Full Analysis',
                                     output_dir=Path(tmp) / 'fa', input_files=['c40.csv'],
                                     script_short='FCAnalysis')
        said.append('% of the' in out_.getvalue())
    jsonbin.MAX_BODY_BYTES = _max
    check('... and past 80% of the transport limit a push says how large the index has grown, not before',
          said, [True, False])
finally:
    shutil.rmtree(tmp)
install(Mock())

print("nothing to push")
tmp = tempfile.mkdtemp()
try:
    empty = Path(tmp) / 'output'
    empty.mkdir(parents=True)
    m = Mock(); install(m)
    r = push(empty)
    check_true('no sidecars -> skip', r['pushed'] is False)
    check_true('reason explains', 'no sidecar data' in r['reason'],
               f"({r['reason']})")
    check('no HTTP calls', len(m.calls), 0)
finally:
    shutil.rmtree(tmp)

print("summary pass-through (tier 1)")
tmp = tempfile.mkdtemp()
try:
    out = make_output(tmp)
    m = Mock(); install(m)
    r = push(out, summary=[{'Label': 'cellA', 'OCV': 0.88}])
    check_true('pushed', r['pushed'])
    check_true('summary embedded in detail', 'summary' in _body(m, 'POST'))
    entry = m.written_index['runs'][0]
    check('summary wins over parsed in key_values',
          entry['Data'][0]['key_values']['OCV'], 0.88)
finally:
    shutil.rmtree(tmp)

print("fetch_index tolerates malformed bins")
m = Mock(); install(m)
m.index_runs = []
check('empty index normalised', jsonbin.fetch_index(),
      {'schema': 2, 'runs': []})


def bad_get(url, method='GET', body=None, extra_headers=None):
    return {'record': ['not', 'a', 'dict'], 'metadata': {}}


jsonbin._request = bad_get
check('non-dict record normalised', jsonbin.fetch_index(),
      {'schema': 2, 'runs': []})


def missing_runs(url, method='GET', body=None, extra_headers=None):
    return {'record': {'schema': 2}, 'metadata': {}}


jsonbin._request = missing_runs
check('missing runs normalised', jsonbin.fetch_index(),
      {'schema': 2, 'runs': []})

print("the index, packed once it is large")
# Through the real _request, so what is measured is what is sent; the store
# answers a read with what was last written.
import base64  # noqa: E402
import contextlib  # noqa: E402
import io  # noqa: E402
import runpy  # noqa: E402
from scripts.helpers.record import SIDECAR_ENCODING  # noqa: E402


class Wire:
    """JSONBin's end of the wire for one bin: the bytes each write sent, and the record a read gets back."""

    def __init__(self, record):
        self.record, self.sent = record, []

    def __call__(self, req, timeout=None):
        if req.data is not None:
            self.sent.append(req.data)
            self.record = json.loads(req.data)
        return io.BytesIO(json.dumps({'record': self.record, 'metadata': {}}).encode())


def indexed(i, **kw):
    """An index entry of the shape a push writes. Every name and number is invented."""
    return {'job_id': f'jp{i}', 'sample_name': f'2611{i % 28 + 1:02d}_PK-S{i}', 'script': 'Fuel Cell Full Analysis',
            'timestamp': f'2026-11-{i % 28 + 1:02d}T10:00:00Z', 'bin_id': f'BP{i:03d}',
            'Data': [{'Analysis': 'polcurve', 'step': f'{s}{i}', 'Conditions': {'T_C': 80, 'RH_pct': 100},
                      'key_values': {'OCV': round(0.9 + i / 9973, 6), 'V @ 1 A/cm²': round(0.6 + i / 997, 6)}} for s in 'bc'],
            'by': ['alex.kim@example.com'], **kw}


PACK = {'schema': 2, 'runs': [indexed(i) for i in range(1, 61)], 'people': {'alex.kim@example.com': 'Alex Kim'},
        'not_duplicates': [{'keys': ['BP001', 'BP002'], 'marked': '2026-11-20T00:00:00Z', 'note': ''}]}
_over, _open = jsonbin.INDEX_PACK_OVER, jsonbin._ureq.urlopen
_env = os.environ.pop('JSONBIN_INDEX_PACK_OVER', None)
read_as = []
for setting in (None, '123'):
    if setting:
        os.environ['JSONBIN_INDEX_PACK_OVER'] = setting
    read_as.append(runpy.run_path(jsonbin.__file__)['INDEX_PACK_OVER'])
os.environ.pop('JSONBIN_INDEX_PACK_OVER')
if _env is not None:
    os.environ['JSONBIN_INDEX_PACK_OVER'] = _env
check('up to 400,000 B an index is sent as it is, or to the size JSONBIN_INDEX_PACK_OVER gives', read_as, [400_000, 123])
jsonbin._request = _real_request
wire = jsonbin._ureq.urlopen = Wire({'schema': 2, 'runs': []})
plain = len(json.dumps(PACK).encode())
try:
    jsonbin.INDEX_PACK_OVER = plain
    jsonbin._write_index(PACK)
    check('an index right at that size: sent as it is, and measured so',
          (json.loads(wire.sent[-1]) == PACK, len(wire.sent[-1]), jsonbin.index_bytes(PACK)), (True, plain, plain))
    jsonbin.INDEX_PACK_OVER = plain - 1
    jsonbin._write_index(PACK)
    small = wire.record
    check('one byte over: its entries packed into one, in under a third of the bytes, and measured so',
          (len(small['runs']), len(wire.sent[-1]) < plain / 3, jsonbin.index_bytes(PACK)), (1, True, len(wire.sent[-1])))
    check('... the rest of it as it was', {k: v for k, v in small.items() if k != 'runs'},
          {k: v for k, v in PACK.items() if k != 'runs'})
    check('... and a read gives back every entry as it was, in its order', jsonbin.fetch_index(), PACK)

    # What a portal from before this makes of it. It took an index whose
    # `runs` is not a list for an empty one, and wrote its own run back alone.
    (stand_in,) = small['runs']
    check('a portal from before: finds a list with one entry, which has what it reads of any',
          (isinstance(small['runs'], list),
           {k: stand_in.get(k) for k in ('job_id', 'bin_id', 'script', 'Data', 'timestamp')}),
          (True, {'job_id': '', 'bin_id': '', 'script': '', 'Data': [], 'timestamp': '2026-11-28T10:00:00Z'}))
    check('... and by its name says how many samples it stands for, and what lists them', stand_in['sample_name'],
          '[60 samples, do not remove: only a newer version of this portal can list them]')
    theirs = indexed(90, bin_id='BOLD', sample_name=PACK['runs'][3]['sample_name'])
    wire.record = dict(small, runs=small['runs'] + [theirs])
    check('... which adds its own run after it: a read gives back both', jsonbin.fetch_index(),
          dict(PACK, runs=PACK['runs'] + [theirs]))
    jsonbin._write_index(jsonbin.fetch_index())
    check('... and the next write packs them together', (len(wire.record['runs']), jsonbin.fetch_index()['runs']),
          (1, PACK['runs'] + [theirs]))
    no_bin, no_bin_2 = ({k: v for k, v in indexed(i).items() if k != 'bin_id'} for i in (94, 93))
    jsonbin._write_index(dict(PACK, runs=PACK['runs'] + [no_bin]))
    wire.record['runs'] = [theirs] + wire.record['runs'] + [no_bin_2]
    check('... the packed ones first, wherever they stand, and one with no bin is never taken for another',
          jsonbin.fetch_index()['runs'], PACK['runs'] + [no_bin, theirs, no_bin_2])
    # A push it was finishing as the index was first packed looks for its
    # sample's entry, finds none, and adds one: the same bin, twice. So does a
    # Restore there, of an entry no newer.
    late = dict(PACK['runs'][3], timestamp='2026-11-30T09:00:00Z', job_id='jlate', n_jobs=2)
    wire.record = dict(small, runs=small['runs'] + [late, theirs])
    check('... a sample it analysed again in the bin it had: listed once, as last analysed', jsonbin.fetch_index()['runs'],
          PACK['runs'][:3] + PACK['runs'][4:] + [late, theirs])
    same, before_ = dict(PACK['runs'][3], stand='FCTS 9'), dict(PACK['runs'][4], timestamp='2026-11-01T00:00:00Z')
    wire.record = dict(small, runs=small['runs'] + [same, before_, theirs])
    check('... and one it only put back: listed once, as packed', jsonbin.fetch_index()['runs'], PACK['runs'] + [theirs])
    jsonbin.INDEX_PACK_OVER = 1000
    jsonbin._write_index(dict(small, runs=small['runs'] + [theirs]))
    jsonbin.INDEX_PACK_OVER = plain - 1
    check('an index still holding packed entries, written back whole: packed once, not twice', jsonbin.fetch_index()['runs'],
          PACK['runs'] + [theirs])
    # As written on 22 December 2026: a later version must still read it.
    wire.record = {'schema': 2, 'runs': [{'job_id': '', 'bin_id': '', 'sample_name': '[2 samples]', 'packed': {
        'encoding': 'gzip+base64',
        'data': 'H4sIAAAAAAAC/3WOPQvCMBCG/0q5udW7gB0yWeniIoLiYC0h1QzBpghJhVLy373gJhWOl+P9gKeZwWv36o0atDMgQZRESOq4PxQnghw6'
                'Oyj74GDHVjKCdcYH3qQyirIgKpDOhBLTXblS66BBNjNUg+4nbz1XDWsOPpi06zb8P82k3rofDcczXLJtRlm1vrvbiNgJkLgqKcY2'
                '5ouI4osofhHFP0SxhNjG9gN3cF5oAgEAAA=='}}]}
    check('the stored form itself, as first written: read', jsonbin.fetch_index()['runs'], [
        {'sample_name': '261101_PIN-S1', 'bin_id': 'BPIN1', 'timestamp': '2026-11-01T10:00:00Z',
         'Data': [{'Analysis': 'eis', 'step': 'b5', 'key_values': {'V @ 1 A/cm²': 0.61}}]},
        {'sample_name': '261102_PIN-S2', 'bin_id': 'BPIN2', 'timestamp': '2026-11-02T10:00:00Z', 'Data': []}])

    odd = dict(PACK, runs=PACK['runs'] + [indexed(91, script='Ω·cm² ✓', stand='bad \udce9 name', Data=[
        {'Analysis': 'eis', 'step': 'b5', 'key_values': {'HFR': float('nan'), 'n': 1e-300, 'd': 0.1 + 0.2}}])])
    jsonbin._write_index(odd)
    check('a value that is not a number becomes none; any text, and every digit, comes back as it was',
          jsonbin.fetch_index()['runs'][-1], indexed(91, script='Ω·cm² ✓', stand='bad \udce9 name', Data=[
              {'Analysis': 'eis', 'step': 'b5', 'key_values': {'HFR': None, 'n': 1e-300, 'd': 0.30000000000000004}}]))
    jsonbin.INDEX_PACK_OVER = _over
    large = dict(PACK, runs=[indexed(i) for i in range(1, 2601)])
    jsonbin._write_index(large)
    check('by the settings as they are, an index past the transport limit as plain JSON is well within it',
          (len(json.dumps(large).encode()) > 900_000, len(wire.sent[-1]) < 300_000, jsonbin.fetch_index() == large),
          (True, True, True))
    jsonbin.INDEX_PACK_OVER = 0
    jsonbin._write_index({'schema': 2, 'runs': []})
    check('an index with no entries is never packed', wire.record, {'schema': 2, 'runs': []})

    # Packed entries that cannot be read must stop everything: an index read
    # without them would be written back without them.
    held = stand_in['packed']
    broken = {'cut short': dict(held, data=held['data'][:-40]), 'of another kind': dict(held, encoding='other'),
              'with no data': {'encoding': SIDECAR_ENCODING}, 'emptied': {}, 'no list': 'x',
              'altered': dict(held, data=base64.b64encode(bytes(reversed(base64.b64decode(held['data'])))).decode())}
    said = {}
    for what, packed in broken.items():
        wire.record = dict(small, runs=[dict(stand_in, packed=packed)])
        try:
            said[what] = f"read as {len(jsonbin.fetch_index()['runs'])} entries"
        except RuntimeError as e:
            said[what] = 'the packed entries of the index could not be read' in str(e)
    check('packed entries it cannot read: refused, never taken for none', said, dict.fromkeys(broken, True))
    said = []
    for answer in ({}, {'message': 'Try again'}, {'record': None, 'metadata': {}}):
        jsonbin._ureq.urlopen = lambda req, timeout=None: io.BytesIO(json.dumps(answer).encode())
        try:
            said.append(jsonbin.fetch_index())
        except RuntimeError as e:
            said.append(str(e))
    check('nor an answer with no index in it for an empty one', said, [
        'JSONBin answered without the index: {}', "JSONBin answered without the index: {'message': 'Try again'}",
        "JSONBin answered without the index: {'record': None, 'metadata': {}}"])
finally:
    jsonbin.INDEX_PACK_OVER, jsonbin._ureq.urlopen = _over, _open

# A push onto a packed index, and what the diagnosis tool says of one.
tmp = tempfile.mkdtemp()
bs = BlockStore(); install(bs)
try:
    jsonbin.INDEX_PACK_OVER = 0
    out = make_output(tmp)
    for n_ in range(1, 6):
        push(out, sample_name=f'26110{n_}_PUSH-S{n_}', job_id=f'jq{n_}')
    before = jsonbin.fetch_index()['runs']
    r = push(out, sample_name='261103_PUSH-S3', job_id='jq9')
    after = jsonbin.fetch_index()['runs']
    check('a push onto a packed index: merged into its sample\'s entry, the others as they were, packed again',
          (r['pushed'], r['reason'], r['merged'], r['n_runs'], len(bs.index['runs']), after[2]['n_jobs'], after[2]['job_id'],
           [e for i, e in enumerate(after) if i != 2] == [e for i, e in enumerate(before) if i != 2]),
          (True, None, True, 5, 1, 2, 'jq9', True))
    check('... which says how large the index is as sent', r['index_bytes'], len(json.dumps(bs.index).encode()))
    r = push(out, sample_name='261120_PUSH-S6', job_id='jq10')
    check('... and one of a new sample: added after them', (r['n_runs'], [e['sample_name'] for e in jsonbin.fetch_index()['runs']][-2:]),
          (6, ['261105_PUSH-S5', '261120_PUSH-S6']))
    kept = json.loads(json.dumps(bs.index))
    bs.index['runs'][0]['packed']['data'] = bs.index['runs'][0]['packed']['data'][:-40]
    cut = json.loads(json.dumps(bs.index))
    r = push(out, sample_name='261103_PUSH-S3', job_id='jq11')
    check('... with the packed entries unreadable: not pushed, says why, and the index is left as it is',
          (r['pushed'], 'the packed entries of the index could not be read' in r['reason'], bs.index == cut), (False, True, True))
    bs.index = kept

    def diagnosed():
        with contextlib.redirect_stdout(io.StringIO()) as said_:
            runpy.run_path(str(Path(jsonbin.__file__).with_name('diagnose_jsonbin.py')), run_name='__main__')
        return [ln.strip() for ln in said_.getvalue().splitlines() if 'index body' in ln or 'packed' in ln]

    whole = jsonbin.fetch_index()
    size = len(json.dumps(bs.index).encode())
    check('the diagnosis tool: its size as sent, and what it would be as plain JSON', diagnosed(),
          [f"ok  index body {size:,} B of the 900,000 B transport limit ({size / 900_000:.0%}); every push and admin "
           f"write sends it whole", f"its entries are sent packed: as plain JSON it would be {len(json.dumps(whole).encode()):,} B"])
    jsonbin.INDEX_PACK_OVER = _over
    size = len(json.dumps(whole).encode())
    check('... and of one sent as it is, its size alone', diagnosed(),
          [f"ok  index body {size:,} B of the 900,000 B transport limit ({size / 900_000:.0%}); every push and admin "
           f"write sends it whole"])
finally:
    jsonbin.INDEX_PACK_OVER = _over
    shutil.rmtree(tmp)
install(Mock())

configure(False)
print(f"\n{_passed} passed, {_failed} failed")
sys.exit(1 if _failed else 0)
