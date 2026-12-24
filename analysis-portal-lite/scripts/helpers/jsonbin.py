"""
JSONBin transport — index bin + per-run detail bins.
=====================================================

Record assembly lives in `record.py` and is pure. This module is transport only:
creating detail bins, appending to the index, retry and error handling.

Environment variables
---------------------
  JSONBIN_API_KEY         Master Key from the jsonbin.io account
  JSONBIN_COLLECTION_ID   Collection that groups the detail bins
  JSONBIN_INDEX_BIN_ID    Bin holding {"schema": 2, "runs": [...]}, its runs
                          packed once it is large (see "The index, packed")

If any is missing, push_job_metrics() returns a skip result and does nothing,
so environments without JSONBin configured behave normally.

  JSONBIN_METRICS_BIN_ID  Legacy single-bin store. No longer read. The old bin
                          is left untouched as the schema-1 archive.

Architecture notes
------------------
Detail bins are created with POST, which is atomic — no coordination needed.
Merging into a sample's bin is read-modify-write, serialized per sample by
_sample_lock; every index write is a read-modify-write done inside
_index_lock. Admin writes (admin.py) take the same locks in the same order —
the samples they touch, then the index. That covers a single Railway
instance, which is the current deployment; horizontal scaling would need
optimistic locking on JSONBin's version counter.

Two JSONBin quirks are load-bearing here:
  * X-Bin-Private on a PUT creates a new bin instead of updating the target,
    so update requests carry only Content-Type and the key.
  * Cloudflare rejects the default Python-urllib User-Agent with error 1010,
    so every request sends browser-like headers.
"""

import base64
import gzip
import hashlib
import json
import os
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

try:
    import urllib.request as _ureq
    import urllib.error as _uerr
except ImportError:  # pragma: no cover
    _ureq = None
    _uerr = None

from scripts.helpers.record import (
    SIDECAR_ENCODING,
    attach_sidecars,
    build_detail_record,
    build_index_entry,
    decode_sidecars,
    detail_bin_name,
    displaced_by,
    encode_sidecars,
    guesses_stand,
    is_comparison_script,
    json_safe,
    keep_filed_units,
    load_sidecars,
    merge_detail_record,
    merge_index_entry,
    retention_rank,
    select_sidecars,
    sidecar_bucket_sizes,
    sidecar_sizes,
    split_sidecars,
    stored_key,
    stored_plot_keys,
    strip_sidecars,
    touched_units,
)

_JSONBIN_BASE = "https://api.jsonbin.io/v3/b"

# JSONBin fronts its API with nginx, which rejects bodies over its
# client_max_body_size with a 413 before the request reaches their application.
# That proxy cap is far below the documented 10 MB bin size — nginx defaults to
# 1 MB — so the effective transport limit is the proxy's, not the plan's.
# Sidecars are compressed to stay under it; this is the backstop for runs that
# still exceed it, and the threshold leaves headroom for headers and framing.
MAX_BODY_BYTES = int(os.environ.get('JSONBIN_MAX_BODY_BYTES', 900_000))

# Plots whose sidecars are not stored, by bucket or by plot type. An electrode
# cleaning's all-cycles figure carries every point of every cycle — a 50-cycle
# file's, ~580 KB raw — and a qualification run can contain a dozen of them,
# which on its own exceeds the transport limit; its diagnostics figure, drawn
# from at most 600 points a curve, is stored (December 2026). Values and summary
# are unaffected; only redrawing an excluded plot is given up.
# Override with a comma-separated list of buckets or plot types ('cleaning' for
# every cleaning plot), or set it empty to store everything.
_exclude_raw = os.environ.get('JSONBIN_SIDECAR_EXCLUDE', 'cleaning_cycles')
SIDECAR_EXCLUDE_BUCKETS = {b.strip() for b in _exclude_raw.split(',') if b.strip()}

_TIMEOUT_S = 20
_MAX_RETRIES = 3
_RETRY_BACKOFF_S = 1.5  # exponential: 1.5, 3.0, 6.0

# Merge a run into the sample's existing bin rather than creating a new one.
# An env kill-switch rather than a constant: this changes the write path and
# has a data-displacement mode, so reverting to append-only should not need a
# code change.
MERGE_BY_SAMPLE = os.environ.get(
    'JSONBIN_MERGE_BY_SAMPLE', 'true').strip().lower() not in ('0', 'false', 'no')

# Serializes the index read-modify-write across concurrent job completions.
_index_lock = threading.Lock()

# One lock per sample. Merging is read-modify-write on a detail bin, so two
# jobs finishing for the same sample would otherwise lose one another's work.
# Locks are acquired sample-first then index, always in that order, so the two
# cannot deadlock.
_sample_locks: Dict[str, threading.Lock] = {}
_sample_locks_guard = threading.Lock()


def _sample_lock(sample_name: str) -> threading.Lock:
    key = sample_name or '__unnamed__'
    with _sample_locks_guard:
        lock = _sample_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _sample_locks[key] = lock
        return lock


# ─────────────────────────────────────────────────────────────────────
#  Configuration
# ─────────────────────────────────────────────────────────────────────

def _api_key() -> Optional[str]:
    return os.environ.get('JSONBIN_API_KEY') or None


def _collection_id() -> Optional[str]:
    return os.environ.get('JSONBIN_COLLECTION_ID') or None


def _index_bin_id() -> Optional[str]:
    return os.environ.get('JSONBIN_INDEX_BIN_ID') or None


def is_configured() -> bool:
    """True when every environment variable needed to push is present."""
    return bool(_api_key() and _collection_id() and _index_bin_id())


def _missing_config() -> List[str]:
    missing = []
    if not _api_key():
        missing.append('JSONBIN_API_KEY')
    if not _collection_id():
        missing.append('JSONBIN_COLLECTION_ID')
    if not _index_bin_id():
        missing.append('JSONBIN_INDEX_BIN_ID')
    return missing


# ─────────────────────────────────────────────────────────────────────
#  HTTP
# ─────────────────────────────────────────────────────────────────────

def _base_headers() -> Dict[str, str]:
    return {
        'Content-Type': 'application/json',
        'X-Master-Key': _api_key() or '',
        # Cloudflare blocks the default Python-urllib UA with error 1010.
        'User-Agent': ('Mozilla/5.0 (compatible; AnalysisPortal/1.0; '
                       '+https://anthropic.com/claude)'),
        'Accept': 'application/json',
        'Accept-Language': 'en-US,en;q=0.9',
    }


def _request(url: str, method: str = 'GET',
             body: Optional[Dict[str, Any]] = None,
             extra_headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """One HTTP call with retry and exponential backoff.

    Retries on 5xx, 429 and network errors. Does not retry other 4xx responses,
    which indicate a request that will not succeed on repetition.
    """
    if _ureq is None:  # pragma: no cover
        raise RuntimeError("urllib not available")
    if not _api_key():
        raise RuntimeError("JSONBIN_API_KEY env var is not set")

    headers = _base_headers()
    if extra_headers:
        headers.update(extra_headers)
    # Sanitise first, then assert with allow_nan=False. json.dumps would
    # otherwise emit bare NaN/Infinity literals, which are not valid JSON and
    # would store something no browser can parse back. Sanitising rather than
    # raising means one failed fit nulls a single field instead of costing the
    # whole run; the strict flag is a backstop that should now never fire.
    data = (json.dumps(json_safe(body), allow_nan=False).encode('utf-8')
            if body is not None else None)

    last_err: Optional[Exception] = None
    for attempt in range(_MAX_RETRIES):
        try:
            req = _ureq.Request(url, data=data, headers=headers, method=method)
            with _ureq.urlopen(req, timeout=_TIMEOUT_S) as resp:
                raw = resp.read().decode('utf-8')
            return json.loads(raw) if raw else {}
        except _uerr.HTTPError as e:
            detail = ''
            try:
                detail = e.read().decode('utf-8', errors='replace')[:300]
            except Exception:
                pass
            if 400 <= e.code < 500 and e.code != 429:
                raise RuntimeError(
                    f"JSONBin HTTP {e.code} on {method} {url}: {detail}") from e
            last_err = e
        except Exception as e:
            last_err = e
        if attempt < _MAX_RETRIES - 1:
            time.sleep(_RETRY_BACKOFF_S * (2 ** attempt))
    raise RuntimeError(
        f"JSONBin call failed after {_MAX_RETRIES} attempts: {last_err}")


# ─────────────────────────────────────────────────────────────────────
#  Detail bins
# ─────────────────────────────────────────────────────────────────────

def _create_bin(body: Dict[str, Any], name: str = '') -> str:
    """POST one private bin into the collection; its new ID."""
    headers = {'X-Collection-Id': _collection_id() or '',
               'X-Bin-Private': 'true'}
    if name:
        headers['X-Bin-Name'] = name[:128]

    payload = _request(_JSONBIN_BASE, method='POST', body=body,
                       extra_headers=headers)

    bin_id = (payload or {}).get('metadata', {}).get('id')
    if not bin_id:
        raise RuntimeError(
            f"JSONBin create returned no bin id: {str(payload)[:200]}")
    return bin_id


def _read_bin(bin_id: str) -> Dict[str, Any]:
    payload = _request(f"{_JSONBIN_BASE}/{bin_id}/latest", method='GET')
    record = payload.get('record') if isinstance(payload, dict) else None
    if not isinstance(record, dict):
        raise RuntimeError(f'detail bin {bin_id} returned no usable record')
    return record


def _delete_bin(bin_id: str) -> None:
    _request(f"{_JSONBIN_BASE}/{bin_id}", method='DELETE')


# ── Characterization bins ──
#
# A durability run files every measurement under its characterization ('bol',
# '150h': record.char_block), and each characterization's plot data is stored in
# a bin of its own -- in parts, when one is past the transport limit -- listed in
# the record under BLOCKS_KEY. A long test's characterizations therefore never
# compete for one record's transport budget, and none is squeezed out of it.
#
# Callers never see the split. A record is read with its characterizations'
# plot data back in it (fetch_detail_bin), and written whole (create_detail_bin,
# update_detail_bin), which splits it again: a part whose plot data has not
# changed keeps its bin, one that has gets a new bin, and the bins the record no
# longer lists are deleted once it is written. A characterization bin is never
# changed after it is written, so it is cached by its ID.
#
# A write needs none of them read. A record read without them
# (fetch_detail_bin(hydrate=False)), or with one that could not be read, keeps
# each such bin as it is: a bin whose plots the record still files but whose
# plot data it does not carry is listed again unchanged (_split_for_write). So
# a push, and an admin edit of one record, read the record's own bin only, and
# a characterization bin that cannot be read never costs the record anything;
# a merge of several records reads them whole, so the record written gets bins
# of its own.
#
# Nor does drawing a plot need all of them: a chart reads the record's own bin
# and, of these, those that hold a plot it draws (bins_holding, bin_plots). A
# test's OCV is in none.

BLOCKS_KEY = 'sidecar_blocks'
BLOCK_KIND = 'sidecar_block'
_BLOCK_HEADROOM = 4_000          # bytes of a part's body that are not its plot data
_block_cache: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
_BLOCK_CACHE_SIZE = 448          # some 32 long tests' (viewstore.DETAIL_CACHE_SIZE): 60 MB at 130 KB each
_block_cache_lock = threading.Lock()


def _block_hash(sidecars: Dict[str, Any]) -> str:
    """What a part holds, as a fingerprint: equal for equal plot data."""
    raw = json.dumps(json_safe(sidecars), sort_keys=True, ensure_ascii=False,
                     separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _block_parts(sidecars: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """A characterization's plot data in parts that each fit the transport
    limit, halved until they do; and the names of plots too large to store
    even alone (their values and rows are kept, as for any evicted plot)."""
    def fits(names: List[str]) -> bool:
        packed = encode_sidecars({n: sidecars[n] for n in names})
        return len(json.dumps(packed)) + _BLOCK_HEADROOM <= MAX_BODY_BYTES

    parts: List[Dict[str, Any]] = []
    dropped: List[str] = []
    todo = [sorted(sidecars)]
    while todo:
        names = todo.pop(0)
        if fits(names):
            parts.append({n: sidecars[n] for n in names})
        elif len(names) == 1:
            dropped.append(names[0])
        else:
            half = len(names) // 2
            todo[:0] = [names[:half], names[half:]]
    return parts, dropped


def _fetch_block(bin_id: str) -> Dict[str, Any]:
    with _block_cache_lock:
        if bin_id in _block_cache:
            _block_cache.move_to_end(bin_id)
            return _block_cache[bin_id]
    block = _read_bin(bin_id)
    with _block_cache_lock:
        _block_cache[bin_id] = block
        while len(_block_cache) > _BLOCK_CACHE_SIZE:
            _block_cache.popitem(last=False)
    return block


def _stored_blocks(bin_id: str) -> Optional[List[Dict[str, Any]]]:
    """The characterization bins a stored record lists; None if it cannot be read."""
    try:
        refs = _read_bin(bin_id).get(BLOCKS_KEY)
    except Exception as e:
        print(f"[jsonbin] bin {bin_id} not read for its plot data bins: {e}", flush=True)
        return None
    return [r for r in refs or [] if isinstance(r, dict) and r.get('bin')]


def _discard(created: List[str], listed_by: Optional[str] = None) -> None:
    """Delete the characterization bins made for a write that failed.

    `listed_by`: the record's bin, when the write was to one that exists. Any
    it lists after all -- a write that went through though its answer was
    lost -- are kept, and if it cannot be read none are deleted: a bin left
    over costs less than a record listing one that is gone.
    """
    if listed_by:
        listed = _stored_blocks(listed_by)
        if listed is None:
            return
        created = [b for b in created if b not in {r['bin'] for r in listed}]
    for bid in created:
        try:
            _delete_bin(bid)
        except Exception as e:
            print(f"[jsonbin] plot data bin {bid} of a failed write not deleted: {e}", flush=True)


def _filed(record: Dict[str, Any]) -> Set[str]:
    """The plots a record files (its metrics name each one stored)."""
    return {n for plots in (record.get('metrics') or {}).values()
            if isinstance(plots, dict) for n in plots}


def _carried(record: Dict[str, Any], sidecars: Dict[str, Any],
             current: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The bins of `current` (those the stored record lists) kept as they are:
    each holding plot data the record still needs, a plot it files whose plot
    data it does not carry -- read without its bins, or with one that could
    not be read, or a kind a durability re-run spared. Listed before any bin
    made for the record, so a plot the record carries anew is read from that
    one (fetch_detail_bin reads the list in order)."""
    filed = _filed(record)
    return [r for r in current
            if any(isinstance(n, str) and n in filed and n not in sidecars
                   for n in r.get('plots') or [])]


def _split_for_write(record: Dict[str, Any], current: List[Dict[str, Any]],
                     name: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[str]]:
    """The record to write, the characterization bins it lists (created as
    needed, or kept: _carried) and those created here.

    The record keeps its own plot data; each characterization's goes to its
    bins. A part whose plot data equals one in `current` (the bins the stored
    record lists) keeps that bin. A record with no characterizations is written
    as it is.
    """
    out = {k: v for k, v in record.items() if k not in (BLOCKS_KEY, 'sidecars_missing')}
    sidecars = decode_sidecars(record)
    own, blocks = split_sidecars(sidecars)
    carried = _carried(record, sidecars, current)
    if not blocks:
        if carried:
            out[BLOCKS_KEY] = carried
        return out, carried, []
    reuse = {(r.get('block'), r.get('hash')): r['bin'] for r in current}
    refs: List[Dict[str, Any]] = list(carried)
    created: List[str] = []
    too_large: List[str] = []
    sample = str(record.get('sample_name') or '')
    try:
        for block in sorted(blocks):
            parts, dropped = _block_parts(blocks[block])
            too_large += dropped
            for i, part in enumerate(parts, 1):
                digest = _block_hash(part)
                bid = reuse.get((block, digest))
                if bid is None:
                    bid = _create_bin({'schema': 2, 'kind': BLOCK_KIND, 'sample_name': sample,
                                       'block': block, 'part': i, 'hash': digest,
                                       'sidecars': encode_sidecars(part)},
                                      name=f'{name}-plot-data-{block}' + (f'-{i}' if len(parts) > 1 else ''))
                    created.append(bid)
                refs.append({'block': block, 'part': i, 'bin': bid, 'hash': digest,
                             'plots': sorted(part)})
    except Exception:
        _discard(created)
        raise
    attach_sidecars(out, own)
    # What the record's plot data weighs, wherever it is kept.
    out['sidecar_bytes_by_bucket'] = sidecar_bucket_sizes(
        {n: sc for n, sc in sidecars.items() if n not in too_large})
    if refs:
        out[BLOCKS_KEY] = refs
    if too_large:
        out['sidecars_omitted'] = (f'{len(too_large)} plot(s) too large to store even in a '
                                   f'characterization bin of their own')
    return out, refs, created


def create_detail_bin(record: Dict[str, Any], *, name: str = '') -> str:
    """Create a private bin inside the collection. Returns the new bin ID.

    POST is atomic, so concurrent job completions cannot collide here. A
    record's characterizations get bins of their own first (see above).
    """
    out, refs, created = _split_for_write(record, [], name or detail_bin_name(record))
    try:
        bin_id = _create_bin(out, name)
    except Exception:
        _discard(created)
        raise
    if refs:
        record[BLOCKS_KEY] = refs
    return bin_id


def fetch_detail_bin(bin_id: str, strict: bool = True, hydrate: bool = True) -> Dict[str, Any]:
    """Read one detail bin's record, its characterizations' plot data back in it.

    `strict`: a characterization bin that cannot be read fails the read. With
    strict=False, what could not be read is named in 'sidecars_missing', and
    its plots are only not drawn, as for any plot stored without its data;
    written back, the record keeps that bin as it is (_carried).
    `hydrate=False`: the record's own bin only, its characterizations listed but
    not read -- all a write of it needs, and all most readers do.
    """
    record = _read_bin(bin_id)
    return with_blocks(record, bin_id, strict) if hydrate else record


def with_blocks(record: Dict[str, Any], bin_id: str, strict: bool = True) -> Dict[str, Any]:
    """A record read without its characterizations' plot data, with it back in
    it: the rest of fetch_detail_bin."""
    refs = [r for r in record.get(BLOCKS_KEY) or [] if isinstance(r, dict) and r.get('bin')]
    if not refs:
        return record
    record = dict(record)            # what was read is left as it was read
    sidecars = decode_sidecars(record)
    # A bin kept for a plot the record still files can hold others a later
    # analysis displaced: only what the record files is read back from it, so
    # a write of what was read never stores them again.
    filed = _filed(record)
    missing = []
    for ref in refs:
        try:
            sidecars.update({n: sc for n, sc in decode_sidecars(_fetch_block(ref['bin'])).items()
                             if n in filed})
        except Exception as e:
            if strict:
                raise RuntimeError(f"detail bin {bin_id}: its {ref.get('block')} plot data "
                                   f"(bin {ref['bin']}) could not be read: {e}") from e
            missing.append({'block': ref.get('block'), 'bin': ref['bin'],
                            'error': f'{type(e).__name__}: {e}'[:200]})
    attach_sidecars(record, sidecars)
    if missing:
        record['sidecars_missing'] = missing
    return record


def _holders(record: Dict[str, Any]) -> Dict[str, str]:
    """{plot: the characterization bin its plot data is read from}. A plot two
    bins list was displaced in the first (_carried) and is read from the last."""
    return {n: r['bin'] for r in record.get(BLOCKS_KEY) or [] if isinstance(r, dict) and r.get('bin')
            for n in r.get('plots') or [] if isinstance(n, str)}


def bins_holding(record: Dict[str, Any], plots: Iterable[str]) -> List[str]:
    """The characterization bins that hold these plots of a record read
    without them (fetch_detail_bin(hydrate=False)), each once."""
    held = _holders(record)
    return list(dict.fromkeys(held[n] for n in plots if n in held))


def bin_plots(record: Dict[str, Any], bin_id: str) -> Dict[str, Any]:
    """The plot data a record reads from one of its characterization bins, as
    fetch_detail_bin would give it. Raises if the bin cannot be read."""
    held, filed = _holders(record), _filed(record)
    return {n: sc for n, sc in decode_sidecars(_fetch_block(bin_id)).items()
            if n in filed and held.get(n) == bin_id}


def update_detail_bin(bin_id: str, record: Dict[str, Any],
                      current_blocks: Optional[List[Dict[str, Any]]] = None) -> None:
    """Overwrite an existing detail bin.

    As with the index, X-Bin-Private is omitted: on a PUT it makes JSONBin
    create a new bin instead of updating the target. The record's
    characterizations go to bins of their own; the ones it listed before and no
    longer does are deleted once it is written. `current_blocks`: those it
    listed, when the caller has just read them from this bin under the
    sample's lock; otherwise they are read here, and if they cannot be, nothing
    is written: the bins kept as they are come from that list.
    """
    current = current_blocks if current_blocks is not None else _stored_blocks(bin_id)
    if current is None:
        raise RuntimeError(f'detail bin {bin_id}: its plot data bins could not be read, '
                           f'so it was not written')
    current = [r for r in current if isinstance(r, dict) and r.get('bin')]
    out, refs, created = _split_for_write(record, current, detail_bin_name(record))
    try:
        _request(f"{_JSONBIN_BASE}/{bin_id}", method='PUT', body=out)
    except Exception:
        _discard(created, listed_by=bin_id)
        raise
    if refs:
        record[BLOCKS_KEY] = refs
    else:
        record.pop(BLOCKS_KEY, None)
    kept = {r['bin'] for r in refs}
    for ref in current:
        if ref['bin'] not in kept:
            try:
                _delete_bin(ref['bin'])
            except Exception as e:
                print(f"[jsonbin] superseded plot data bin {ref['bin']} not deleted: {e}",
                      flush=True)


def delete_detail_bin(bin_id: str) -> None:
    """Destroy a detail bin, and the characterization bins its record lists.

    Raises, deleting nothing, if the record cannot be read for its list, and
    if the record's own bin could not be deleted; a characterization bin that
    could not be is reported and left (it holds plot data only).
    """
    blocks = _stored_blocks(bin_id)
    if blocks is None:
        raise RuntimeError(f'detail bin {bin_id}: its plot data bins could not be read, '
                           f'so it was not deleted')
    _delete_bin(bin_id)
    for ref in blocks:
        try:
            _delete_bin(ref['bin'])
        except Exception as e:
            print(f"[jsonbin] plot data bin {ref['bin']} of deleted bin {bin_id} not deleted: {e}",
                  flush=True)


# ─────────────────────────────────────────────────────────────────────
#  Index bin
# ─────────────────────────────────────────────────────────────────────

# ── The index, packed ──
#
# Every push and admin write sends the index whole, under the same transport
# limit as a record, and it holds every unit of every sample, about 200 B each:
# in December 2026 it reached that limit. So past INDEX_PACK_OVER its entries
# are sent compressed, as a record's plot data is, at about a sixth of their
# size. fetch_index gives them back as they were, so what reads or writes the
# index need not know, and a backup holds it as plain JSON as before.
#
# `runs` stays a list, the packed entries one entry in it. A portal from before
# this -- a rollback, a container finishing a job while its successor starts, a
# CLI tool from an older checkout -- takes an index whose `runs` is not a list
# for an empty one, and would write it back holding its own run alone. This one
# it writes back with its run added beside the packed entries, and fetch_index
# reads both. It lists them as one sample, by the name that entry carries, and
# its admin can remove that one like any other: hence the name.
INDEX_PACK_OVER = int(os.environ.get('JSONBIN_INDEX_PACK_OVER', 400_000))
PACKED_KEY = 'packed'


def _body_bytes(body: Dict[str, Any]) -> int:
    """A request body's size in bytes, as _request serializes it."""
    return len(json.dumps(json_safe(body), allow_nan=False).encode('utf-8'))


def _index_body(index: Dict[str, Any]) -> Dict[str, Any]:
    """What an index write sends: the index as it is or, past
    INDEX_PACK_OVER, with its entries packed."""
    runs = _unpacked(index.get('runs') or [])
    if not runs or _body_bytes(index) <= INDEX_PACK_OVER:
        return index
    raw = json.dumps(json_safe(runs), allow_nan=False, separators=(',', ':')).encode('utf-8')
    return dict(index, runs=[{
        'job_id': '', 'bin_id': '', 'script': '', 'Data': [],
        'sample_name': f'[{len(runs)} samples, do not remove: only a newer version of this portal can list them]',
        'timestamp': max(str(r.get('timestamp') or '') for r in runs),
        PACKED_KEY: {'encoding': SIDECAR_ENCODING,
                     'data': base64.b64encode(gzip.compress(raw, 9)).decode('ascii')}}])


def _unpacked(runs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The entries of a stored index: any packed ones, then those beside them.

    Raises when the packed ones cannot be read: an index read without them
    would be written back without them.
    """
    held: List[Dict[str, Any]] = []
    beside: List[Dict[str, Any]] = []
    for entry in runs:
        packed = entry.get(PACKED_KEY) if isinstance(entry, dict) else None
        if packed is None:
            beside.append(entry)
            continue
        try:
            if packed['encoding'] != SIDECAR_ENCODING:
                raise ValueError(f'unknown encoding {packed["encoding"]!r}')
            held += json.loads(gzip.decompress(base64.b64decode(packed['data'])))
        except Exception as e:
            raise RuntimeError(f'the packed entries of the index could not be read '
                               f'({type(e).__name__}: {e})') from e
    if not held:
        return beside
    # An older portal can list a packed sample again beside them: a push it was
    # finishing as the index was first packed, or a Restore there. Of two
    # entries for one bin, the one analysed later stands.
    when = lambda e: str(e.get('timestamp') or '')              # noqa: E731
    packed_at = {e['bin_id']: when(e) for e in held if e.get('bin_id')}
    beside = [e for e in beside
              if e.get('bin_id') not in packed_at or when(e) > packed_at[e['bin_id']]]
    again = {e['bin_id'] for e in beside if e.get('bin_id')}
    return [e for e in held if e.get('bin_id') not in again] + beside


def fetch_index() -> Dict[str, Any]:
    """Read the current index, its entries unpacked. Returns a well-formed
    record even if empty."""
    payload = _request(f"{_JSONBIN_BASE}/{_index_bin_id()}/latest", method='GET')
    record = payload.get('record') if isinstance(payload, dict) else None
    if record is None:
        # Not an empty index: taken for one, the next push would replace the
        # stored index with its own entry alone.
        raise RuntimeError(f'JSONBin answered without the index: {str(payload)[:120]}')
    if not isinstance(record, dict):
        record = {}
    if not isinstance(record.get('runs'), list):
        record = {'schema': 2, 'runs': []}
    record.setdefault('schema', 2)
    record['runs'] = _unpacked(record['runs'])
    return record


def _write_index(record: Dict[str, Any]) -> None:
    """Overwrite the index bin, its entries packed once they are large.

    X-Bin-Private is deliberately omitted: on a PUT it causes JSONBin to create
    a new bin rather than update the target.
    """
    _request(f"{_JSONBIN_BASE}/{_index_bin_id()}", method='PUT', body=_index_body(record))


# The share of the transport limit past which a push says how large the
# index has grown.
INDEX_WARN_SHARE = 0.8


def index_bytes(index: Dict[str, Any]) -> int:
    """The body an index write sends, in bytes: packed when it would be."""
    return _body_bytes(_index_body(index))


def append_index_entry(entry: Dict[str, Any]) -> int:
    """Append one entry to the index. Returns the new run count.

    Caller must hold _index_lock.
    """
    index = fetch_index()
    index['runs'].append(entry)
    _write_index(index)
    return len(index['runs'])


def find_sample_entry(index: Dict[str, Any],
                      sample_name: str) -> Tuple[Optional[int], Optional[Dict[str, Any]]]:
    """Most recent index entry for a sample, with its position.

    Returns (None, None) when the sample has no entry yet.

    A sample may still have several entries — anything written before merging
    was switched on, including the degraded push and its retry. The most recent
    is the one merged into; the others are left alone rather than guessed at,
    because consolidating them properly means fetching and merging their detail
    bins, which is phase 5's job.
    """
    matches = [(i, e) for i, e in enumerate(index.get('runs', []))
               if e.get('sample_name') == sample_name]
    if not matches:
        return None, None
    matches.sort(key=lambda t: str(t[1].get('run_date')
                                   or t[1].get('timestamp', '')))
    return matches[-1]


def _position(index: Dict[str, Any], entry: Dict[str, Any]) -> Optional[int]:
    """Where an entry read earlier stands in `index` now; None if it is gone.

    Matched whole first — under its sample's lock nothing in this process can
    have changed it — then by the sample and bin, should something outside the
    process (a CLI tool) have.
    """
    runs = index.get('runs', [])
    for i, e in enumerate(runs):
        if e == entry:
            return i
    bin_id = entry.get('bin_id')
    if bin_id:
        for i, e in enumerate(runs):
            if (e.get('bin_id') == bin_id
                    and e.get('sample_name') == entry.get('sample_name')):
                return i
    return None


def note_person(index: Dict[str, Any], email: Any, name: Any) -> None:
    """Name a person in the index's `people` ({email: name}), which the page
    names who analysed or claimed a sample by. A name already kept stays
    when none is given."""
    from scripts.helpers.record import person_email, person_name
    who = person_email(email)
    if not who:
        return
    people = index.get('people')
    if not isinstance(people, dict):
        people = index['people'] = {}
    name = person_name(name)
    if name or who not in people:
        people[who] = name or people.get(who) or ''


def write_index_entry(index: Dict[str, Any], entry: Dict[str, Any],
                      position: Optional[int]) -> int:
    """Replace the entry at `position`, or append when it is None.

    Caller must hold _index_lock and must have read `index` inside that lock.
    """
    runs = index.setdefault('runs', [])
    if position is None:
        runs.append(entry)
    else:
        runs[position] = entry
    _write_index(index)
    return len(runs)


# ─────────────────────────────────────────────────────────────────────
#  Public entry point
# ─────────────────────────────────────────────────────────────────────

_REFILL_TRIES = 8


def fit_record_to_budget(record: Dict[str, Any], sidecars: Dict[str, Any],
                        protected: Any = frozenset(),
                        current_blocks: Optional[List[Dict[str, Any]]] = None
                        ) -> Tuple[Dict[str, Any], Dict[str, Any], List[str], int]:
    """Attach as many sidecars as the transport limit allows.

    JSONBin's nginx front end rejects oversized bodies with a 413 before the
    request reaches their application, so the limit has to be enforced here.
    Excluded buckets go first, then the smallest of what remains are kept until
    the budget runs out — many light analyses beat one heavy one, and it
    degrades smoothly rather than all-or-nothing.

    `protected` names sidecars that must be sacrificed last. During a merge
    that is the incoming run's set, so a fresh measurement never silently
    fails to store its plots while older data survives (fork D). Within each
    of the two groups an analysis's main plots (registry.is_main_plot) go
    after its other plots, so an electrolyzer run sheds per-spectrum EIS fits
    before its model fit, the largest plot it has. Selection and eviction
    follow the same order (record.retention_rank).

    Evicting in that order can overshoot: when a large plot finally has to go,
    smaller ones ahead of it in the queue are already gone. So the dropped
    plots are offered back afterwards, in the same order, each kept if it
    still fits.

    A durability run's measurements (record.char_block) are stored in
    characterization bins of their own (see "Characterization bins" above), so
    they take none of the record's budget: all of them are kept, bar an
    excluded bucket's. Only the record's own plot data is fitted, in the room
    the list of those bins leaves it; body_bytes counts that list, with the
    bins of `current_blocks` (those the stored record lists) the write will
    carry forward (_carried).

    Returns (record, kept, dropped, body_bytes).
    """
    sidecars, blocks = split_sidecars(sidecars)
    in_blocks = {n: sc for plots in blocks.values() for n, sc in plots.items()
                 if not sidecar_excluded(sc)}
    excluded_blocks = [n for plots in blocks.values() for n in plots if n not in in_blocks]
    reserve = _blocks_reserve(in_blocks, len(blocks))
    carried = _carried(record, {**sidecars, **in_blocks}, [
        r for r in current_blocks or [] if isinstance(r, dict) and r.get('bin')])
    if carried:
        reserve += len(json.dumps(carried, ensure_ascii=False).encode()) + 2 * len(carried) + 32

    attach_sidecars(record, {})
    record.pop(BLOCKS_KEY, None)            # listed again when written
    base_bytes = len(json.dumps(record, ensure_ascii=False).encode()) + reserve

    excluded = {n for n, sc in sidecars.items() if sidecar_excluded(sc)}
    kept, dropped = select_sidecars(
        sidecars,
        # The 4x compression estimate is optimistic — the real mixed-content
        # ratio is nearer 2x — so the loop below corrects any overshoot.
        budget_bytes=max(0, MAX_BODY_BYTES - base_bytes) * 4,
        exclude_buckets=SIDECAR_EXCLUDE_BUCKETS,
        protected=protected)

    def measure() -> int:
        attach_sidecars(record, kept)
        return len(json.dumps(record, ensure_ascii=False).encode()) + reserve

    body_bytes = measure()
    evicted = False
    while body_bytes > MAX_BODY_BYTES and kept:
        ranked = list(sidecar_sizes(kept))          # largest first
        rank = {n: i for i, n in enumerate(ranked)}
        victim = max(ranked, key=lambda n: retention_rank(
            n, kept[n], protected) + (-rank[n],))
        kept.pop(victim)
        dropped.append(victim)
        evicted = True
        body_bytes = measure()

    if evicted and body_bytes <= MAX_BODY_BYTES:
        raw = sidecar_sizes({n: sidecars[n] for n in dropped if n not in excluded})
        offered = sorted(raw, key=lambda n: retention_rank(n, sidecars[n], protected)
                         + (raw[n],))
        tries = 0
        for name in offered:
            # Each try re-encodes the whole set, and every other push waits
            # behind this one, so it is bounded: a plot whose raw size is over
            # eight times the room left will not fit compressed, and only a
            # handful of tries are made.
            if raw[name] > (MAX_BODY_BYTES - body_bytes) * 8:
                continue
            if tries >= _REFILL_TRIES:
                break
            tries += 1
            kept[name] = sidecars[name]
            size = measure()
            if size <= MAX_BODY_BYTES:
                dropped.remove(name)
                body_bytes = size
            else:
                kept.pop(name)
        body_bytes = measure()

    own = kept
    if body_bytes > MAX_BODY_BYTES:
        record = strip_sidecars(
            record, f'record was {body_bytes:,} B, over the '
                    f'{MAX_BODY_BYTES:,} B transport limit')
        body_bytes = len(json.dumps(record, ensure_ascii=False).encode()) + reserve
        own = {}

    if in_blocks:
        # The record carries them; writing it moves them to their bins.
        attach_sidecars(record, {**own, **in_blocks})
        kept = {**kept, **in_blocks}
    return record, kept, dropped + excluded_blocks, body_bytes


def _blocks_reserve(in_blocks: Dict[str, Any], n_blocks: int) -> int:
    """Room the list of characterization bins takes in a record: each plot's
    name once, and each bin's own fields (an ID, a fingerprint), with room for
    characterizations stored in parts."""
    if not in_blocks:
        return 0
    names = sum(len(json.dumps(n, ensure_ascii=False).encode()) + 2 for n in in_blocks)
    return names + 260 * (n_blocks + 4) + 64


def _plot_bucket_of(sidecar: Dict[str, Any]) -> str:
    from scripts.helpers.record import plot_bucket
    return plot_bucket(sidecar.get('plot_type', 'unknown'))


def sidecar_excluded(sidecar: Dict[str, Any]) -> bool:
    """Whether a plot's sidecar is left out of the store: its bucket or its plot
    type is in SIDECAR_EXCLUDE_BUCKETS."""
    return (_plot_bucket_of(sidecar) in SIDECAR_EXCLUDE_BUCKETS
            or str(sidecar.get('plot_type', '')) in SIDECAR_EXCLUDE_BUCKETS)


def _plot_step_of(plot_name: str) -> str:
    """A stored plot's step, read from the name its script wrote (record.name_conditions: past the job's prefix)."""
    from scripts.helpers.record import name_conditions
    return str(name_conditions(plot_name).get('step') or '')


def _prior_key(name: str, sidecar: Dict[str, Any],
               keys: Dict[str, Tuple[str, str]]) -> Tuple[str, str]:
    """The (analysis, step) a stored sidecar is displaced by.

    Electrolyzer plots and durability measurements go by
    record.stored_plot_keys — declared step, current bucket — exactly as
    merge_detail_record keys them (record.stored_key), or a re-run would keep
    sidecars whose metrics the merge had already displaced. Other fuel-cell
    plots by the step of the name their script wrote (_plot_step_of), as the
    merge reads it: a record stored before December 2026 with every plot under
    a step its sample's name gave is re-filed by that merge
    (record.normalise_steps), and its plot data is kept alike.
    """
    return stored_key(name, (_plot_bucket_of(sidecar), _plot_step_of(name)), keys)


def push_job_metrics(*,
                     job_id: str,
                     sample_name: Optional[str],
                     script: str,
                     output_dir: Path,
                     input_files: Optional[List[str]] = None,
                     summary: Optional[Any] = None,
                     stand: Optional[str] = None,
                     script_short: str = '',
                     extra: Optional[Dict[str, Any]] = None,
                     fc_deaths: Optional[Dict[str, Any]] = None,
                     params: Optional[Dict[str, Any]] = None,
                     file_digests: Optional[Dict[str, Any]] = None,
                     by: Optional[str] = None,
                     by_name: Optional[str] = None,
                     sent: Optional[str] = None) -> Dict[str, Any]:
    """Persist one completed analysis as a detail bin plus an index entry.

    `fc_deaths`: an FC Durability analysis's death table. The sample's
    dismissals of false OCV deaths, which the analysis was judged with, are
    applied here instead when they changed meanwhile (deaths.py).

    `params`: the settings the run was analysed with (record.stored_params);
    `file_digests`: {input file: content digest}, kept as their signature.
    Kept with the run in the record's `jobs`, for the admin's duplicate scan.

    `by`, `by_name`: who analysed it, from the sign-in. Kept with the run, and
    the name in the index's `people` ({email: name}), which the page names
    people by. `sent`: when it was sent to be analysed (UTC), kept with it.

    Returns
    -------
    dict with keys:
        pushed     bool
        reason     str | None   why it did not push, or what went wrong
        bin_id     str | None   the detail bin, set even if the index append failed
        n_runs     int | None   index length after append

    Never raises. Failures are reported through the return value so a metrics
    problem can never fail an analysis that otherwise succeeded.
    """
    out: Dict[str, Any] = {'pushed': False, 'reason': None,
                           'bin_id': None, 'n_runs': None,
                           'body_bytes': None, 'sidecars_omitted': False,
                           'sidecars_kept': 0, 'sidecars_dropped': 0,
                           'sidecar_bytes_by_bucket': {},
                           'merged': False, 'sidecars_displaced': 0,
                           'n_jobs': None, 'index_bytes': None}

    # Comparison output is derived from runs already stored. Excluded here as
    # well as in record.py so the rule holds regardless of caller.
    if is_comparison_script(script):
        out['reason'] = f'skipped: {script} produces comparison output'
        return out

    if not is_configured():
        out['reason'] = ('JSONBin not configured (missing '
                         + ', '.join(_missing_config()) + ')')
        return out

    timestamp = (datetime.now(timezone.utc)
                 .isoformat(timespec='seconds').replace('+00:00', 'Z'))

    # Base record first, sidecars attached afterwards. Sidecar selection needs
    # to know how much of the wire budget the rest of the record consumes.
    try:
        record = build_detail_record(
            job_id=job_id, sample_name=sample_name, script=script,
            timestamp=timestamp, input_files=input_files,
            output_dir=Path(output_dir), summary=summary, stand=stand,
            include_sidecars=False, fc_deaths=fc_deaths,
            params=params, file_digests=file_digests, by=by, by_name=by_name, sent=sent)
        all_sidecars = load_sidecars(Path(output_dir))
    except Exception as e:
        out['reason'] = f'record assembly failed: {e}'
        return out

    # Report the full breakdown regardless of what is ultimately stored, so the
    # space consumers are visible from the job record without guesswork.
    out['sidecar_bytes_by_bucket'] = sidecar_bucket_sizes(all_sidecars)

    if extra:
        record['extra'] = extra

    if not record.get('metrics'):
        out['reason'] = 'skipped: no sidecar data found in output'
        return out

    # ── locate the sample's existing bin, if merging is on ──
    #
    # The sample lock spans the whole fetch-merge-write sequence for this
    # sample's detail bin and its index entry; admin writes take it too. The
    # index itself is read under the index lock here and read again under it
    # for the write, so whatever was written to other entries in between is
    # kept.
    existing_entry: Optional[Dict[str, Any]] = None
    existing_record: Optional[Dict[str, Any]] = None
    entry_pos: Optional[int] = None
    bin_id: Optional[str] = None
    index: Optional[Dict[str, Any]] = None

    sample_lk = _sample_lock(sample_name or '')
    with sample_lk:
        if MERGE_BY_SAMPLE:
            try:
                with _index_lock:
                    index = fetch_index()
                entry_pos, existing_entry = find_sample_entry(
                    index, sample_name or '')
                if existing_entry and existing_entry.get('bin_id'):
                    bin_id = existing_entry['bin_id']
                    # Its own bin only: the bins of its characterizations
                    # that stay are kept as they are, and a durability run
                    # displaces the rest (see "Characterization bins").
                    existing_record = fetch_detail_bin(bin_id, hydrate=False)
            except Exception as e:
                # A lookup failure must not lose the run. Fall back to creating
                # a new bin, which is the pre-merge behaviour.
                out['reason'] = f'sample lookup failed, creating a new bin: {e}'
                existing_entry = existing_record = index = None
                entry_pos = bin_id = None

        # ── merge, then fit the *merged* result to the wire budget ──
        #
        # The limit applies to the merged whole, not the increment, so a run
        # that would have fit on its own can still overflow once combined.
        # Fork D: the incoming run's sidecars are protected and previously
        # stored ones are dropped first — a fresh measurement must never
        # silently fail to store its plots.
        incoming_names = set(all_sidecars)
        merged_sidecars = dict(all_sidecars)
        if existing_record:
            prior = decode_sidecars(existing_record)
            keys = stored_plot_keys(existing_record, prior)
            # What the merge displaces (record.displaced_by): what this run
            # covers and, for an FC Durability run, the measurements an
            # earlier one filed.
            gone = displaced_by(record)
            for name, sc in prior.items():
                if not gone(_prior_key(name, sc, keys)):
                    merged_sidecars.setdefault(name, sc)

        base = merge_detail_record(existing_record, record) if existing_record \
            else record
        # The sample's dismissals of false OCV deaths are the stored ones. A
        # job judged with others -- changed while it ran, or not read -- is
        # brought to them here, sidecars included; then the analysis goes in
        # the death history.
        if isinstance(fc_deaths, dict) and isinstance(base.get('fc_deaths'), dict):
            from scripts.helpers import deaths
            if not existing_record and not base.get('ocv_dismissals'):
                # A new bin -- a new sample, or one whose lookup failed: the
                # dismissals the job was judged with, which its worker read
                # from the store, are the sample's.
                carried = deaths.clean_dismissals(fc_deaths.get('dismissals'))
                if carried:
                    base['ocv_dismissals'] = json.loads(json.dumps(carried))
            # One kept on file that this analysis finds its death for applies
            # again, and waits again if a later analysis loses it.
            unkept = deaths.applied_again(base)
            stored = base.get('ocv_dismissals') or []
            if deaths.canon(fc_deaths.get('dismissals') or []) != deaths.canon(stored):
                deaths.apply_to_record(base, sidecars=merged_sidecars)
                out['dismissals_reapplied'] = True
            # The table keeps what the analysis found; the dismissals are kept
            # beside it, as the sample's.
            base['fc_deaths'] = {k: v for k, v in base['fc_deaths'].items() if k != 'dismissals'}
            if base['fc_deaths'].get('events') or stored:
                # Dated when stored, after any admin change it waited behind;
                # naming any kept on file it applied again.
                deaths.history_add(base, 'analysed', deaths.analysis_text(base), job_id=job_id,
                                   unkept=unkept or None)
        base, kept, dropped, body_bytes = fit_record_to_budget(
            base, merged_sidecars, protected=incoming_names,
            current_blocks=list((existing_record or {}).get(BLOCKS_KEY) or []))

        record = base
        out['body_bytes'] = body_bytes
        out['sidecars_kept'] = len(kept)
        out['sidecars_dropped'] = len(dropped)
        out['sidecars_omitted'] = bool(dropped)
        out['merged'] = bool(existing_record)
        # Visible per fork D: how many already-stored sidecars this merge cost.
        displaced = [n for n in dropped if n not in incoming_names]
        out['sidecars_displaced'] = len(displaced)

        # ── write the detail bin ──
        was_update = bool(bin_id)
        try:
            if bin_id:
                # The characterization bins the stored record lists, as just
                # read under this sample's lock.
                update_detail_bin(bin_id, record, current_blocks=list(
                    (existing_record or {}).get(BLOCKS_KEY) or []))
            else:
                bin_id = create_detail_bin(
                    record, name=detail_bin_name(record, script_short))
        except Exception as e:
            out['reason'] = (f'detail bin {"update" if was_update else "creation"} '
                             f'failed: {e}')
            return out
        out['bin_id'] = bin_id

        # A bin written but not referenced by the index fails two different
        # ways depending on how it got there, and the distinction matters when
        # cleaning up: a freshly created bin is unreachable, whereas an updated
        # one is still indexed and merely newer than the index describes.
        def _stranded(stage: str, err: Exception) -> str:
            if was_update:
                return (f'{stage}: {err} — detail bin {bin_id} was updated but '
                        f'the index still describes its previous state')
            return (f'{stage}: {err} — orphan detail bin {bin_id} retained')

        # ── write the index entry ──
        try:
            entry = build_index_entry(record, bin_id)
            if existing_entry:
                entry = merge_index_entry(existing_entry, entry)
                if existing_record:
                    # The entry describes the bin it points at, which was just
                    # written whole from the merged record. A unit the stored
                    # entry carried over whose plots the record no longer
                    # files anywhere describes nothing: an electrolyzer unit
                    # under rules since replaced (per plot type, without its
                    # cell), whose plots the merge re-filed; a durability
                    # measurement a re-run displaced. Units whose plots are
                    # still there stay, as they always have.
                    keep_filed_units(entry, record)
                    # Likewise an electrolyzer entry's stand: a declared one
                    # is in the record, so one that is not was guessed from
                    # file extensions, and better_stand would keep it.
                    if not record.get('stand') and not guesses_stand(record):
                        entry.pop('stand', None)
            out['n_jobs'] = entry.get('n_jobs', 1)
        except Exception as e:
            out['reason'] = _stranded('index entry assembly failed', e)
            return out

        try:
            with _index_lock:
                # Read again rather than write back the copy read above: the
                # lock was released in between, and an admin change to another
                # sample written meanwhile would be undone. This sample's own
                # entry cannot have changed — its lock is held, and admin
                # writes take it too — but its position can have.
                current = fetch_index()
                # The entry merged into is replaced where it stands now. With
                # none — a new sample, merging off, a failed lookup — the
                # entry is appended: with merging off that is the intended
                # behaviour, and otherwise a duplicate entry is a far better
                # outcome than overwriting one whose contents were never read.
                entry_pos = (_position(current, existing_entry)
                             if existing_entry is not None else None)
                note_person(current, by, by_name)
                out['n_runs'] = write_index_entry(current, entry, entry_pos)
                out['index_bytes'] = index_bytes(current)
        except Exception as e:
            out['reason'] = _stranded('index write failed', e)
            return out
        if out['index_bytes'] > INDEX_WARN_SHARE * MAX_BODY_BYTES:
            # Every push and admin write sends the whole index, under the same
            # transport limit as a record: past it, none can be written.
            print(f"[jsonbin] the index is {out['index_bytes']:,} B, "
                  f"{out['index_bytes'] / MAX_BODY_BYTES:.0%} of the {MAX_BODY_BYTES:,} B "
                  f"transport limit", flush=True)

    out['pushed'] = True
    if out['sidecars_dropped']:
        note = (f"pushed with {out['sidecars_kept']} of "
                f"{out['sidecars_kept'] + out['sidecars_dropped']} sidecars — "
                f"the rest were excluded by bucket or did not fit the "
                f"transport limit; metrics and summary are intact")
        if out['sidecars_displaced']:
            note += (f". {out['sidecars_displaced']} previously stored "
                     f"sidecar(s) were displaced by this merge")
        out['reason'] = note
    return out
