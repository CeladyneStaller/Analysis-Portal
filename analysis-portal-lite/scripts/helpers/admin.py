"""
Admin operations on the stored index and detail bins.

Every operation is preview-then-apply: called with ``apply=False`` it reports
what *would* change and writes nothing, which is the CLI tools' dry-run split
expressed as something a UI can render. Nothing here decides on the operator's
behalf — which name survives a merge, which stand a legacy run was on, whether
a sample should be destroyed — because none of those are recoverable from the
data.

The primitives are shared with the CLI tools rather than reimplemented:
``dupdetect`` for matching, ``record.merge_*`` for merging, ``record``'s stand
vocabulary for stands. Only the orchestration differs, because a modal cannot
take ``--purge 3``.

Writes take the locks pushes take, in the same order: the lock of every sample
they touch (in name order, so two admin writes cannot deadlock either), held
for the whole operation, then the index lock for one read-modify-write of the
index as it stands at that moment (`_patch_index`). The portal runs these in
worker threads, so without that a push finishing mid-operation, or a second
operation, could lose the other's change or have its own undone.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import inspect
import json
import math
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from scripts.helpers import deaths, dupdetect, jsonbin, registry, viewstore
from scripts.helpers.record import (
    BUILD_KEYS, BUILD_LOADING, BUILD_SIDES, FORBIDDEN_NAME_CHARS, MAX_SETTING_TEXT, PRE_ELX_TYPES, STAND_OPTIONS,
    build_edits, build_index_entry, clean_claims, entry_area, entry_build, is_bare, person_email, record_analysts, record_jobs,
    sample_build, trim_build, union_build_edits,
    DURABILITY_SCRIPT, char_block, decode_sidecars, guesses_stand, input_file_keys,
    merge_detail_record, merge_index_entry, merged_entry_units,
    normalise_electrolyzer, normalise_steps, old_electrolyzer_cells, parse_run_date,
    plot_bucket, stand_family, stand_number, touched_units, unplaced_rows,
)

MAX_PREVIEW_ROWS = 400


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _key(entry: Dict[str, Any]) -> str:
    """The identifier the portal addresses a run by, matching viewstore."""
    return str(entry.get('bin_id') or entry.get('job_id') or '')


def _entries(index: Dict[str, Any]) -> List[Dict[str, Any]]:
    return list(index.get('runs') or [])


def _snapshot(keys: List[str]) -> Dict[str, Any]:
    """The backup every apply takes before it writes anything.

    Taken here rather than left to the operator: an offered backup is only as
    good as the habit of taking it, and with restore in place an untaken one is
    the difference between an inconvenience and a loss.

    Scoped to the samples being touched, so the cost is a handful of detail
    reads rather than the whole store. The index snapshot is included whole
    because it is one small read and it is what puts entries back.

    Raises if it cannot be built. A record that cannot be backed up is one that
    cannot be restored, and the operation should not proceed without it.
    """
    try:
        return build_backup(keys, include_records=True)
    except Exception as e:
        raise RuntimeError(
            f'could not take a backup before writing ({type(e).__name__}: {e}); '
            f'nothing was changed') from e


def _blocks_of(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The characterization bins a record read from its bin lists: what a
    write back to that bin, under the sample's lock, keeps or replaces
    (jsonbin, "Characterization bins")."""
    return [r for r in record.get(jsonbin.BLOCKS_KEY) or [] if isinstance(r, dict)]


# ─────────────────────────────────────────────────────────────────────
#  Locking
# ─────────────────────────────────────────────────────────────────────

@contextlib.contextmanager
def _samples_locked(names: Iterable[str]):
    """Hold the push locks of the named samples, in name order."""
    keys = sorted({str(n or '') or '__unnamed__' for n in names})
    with contextlib.ExitStack() as stack:
        for k in keys:
            stack.enter_context(jsonbin._sample_lock(k))
        yield


def _patch_index(change: Callable[[List[Dict[str, Any]]], List[Dict[str, Any]]],
                 drop_marks_for: Optional[Iterable[str]] = None) -> None:
    """Rewrite the index as it stands now: change(runs) -> runs, under the lock.

    Read here rather than reusing the copy an operation started from, so
    entries written since — another sample's push, another admin change — are
    kept. The entries the operation itself changes cannot have moved on: their
    samples' locks are held.

    `drop_marks_for`: entries deleted or merged, whose "not duplicates" marks
    go in the same write (_drop_marks).
    """
    with jsonbin._index_lock:
        index = jsonbin.fetch_index()
        index['runs'] = change(_entries(index))
        if drop_marks_for is not None:
            _drop_marks(index, drop_marks_for)
        jsonbin._write_index(index)


def _names_for(index: Dict[str, Any], keys: Iterable[Any]) -> Set[str]:
    """Sample names of the entries with these keys."""
    want = {str(k) for k in keys or []}
    return {e.get('sample_name') or '' for e in _entries(index) if _key(e) in want}


def _locked_when_applied(names_of: Callable[[Dict[str, Any], Dict[str, Any]], Set[str]]):
    """Run the decorated operation, when applied, holding its samples' locks.

    `names_of(index, args)` names the samples the call touches, from an index
    read. It is asked again once the locks are held: a name changed in the
    meantime — another rename, a merge — means a lock is missing, and the
    locks are taken again with it. A preview takes no locks.
    """
    def deco(fn):
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        def run(*args, **kwargs):
            bound = sig.bind(*args, **kwargs)
            bound.apply_defaults()
            if not bound.arguments.get('apply'):
                return fn(*args, **kwargs)
            names = set(names_of(jsonbin.fetch_index(), bound.arguments))
            for _ in range(3):
                with _samples_locked(names):
                    now = set(names_of(jsonbin.fetch_index(), bound.arguments))
                    if now <= names:
                        return fn(*args, **kwargs)
                names |= now
            raise RuntimeError('the samples kept changing while this waited for '
                               'them; nothing was changed — try again')
        return run
    return deco


# ─────────────────────────────────────────────────────────────────────
#  Inventory
# ─────────────────────────────────────────────────────────────────────

def list_samples() -> Dict[str, Any]:
    """Every stored sample, for populating the admin panels."""
    index = jsonbin.fetch_index()
    out = []
    for e in _entries(index):
        out.append({
            'key': _key(e),
            'sample_name': e.get('sample_name') or '',
            'run_date': e.get('run_date') or str(e.get('timestamp') or '')[:10],
            'stand': e.get('stand') or '',
            'script': e.get('script') or '',
            'units': len(e.get('Data') or []),
            # For the Cell build pane: which form's table it takes, and what
            # its cell was built from ({values, at, script or admin}), if known.
            'family': _build_family(e),
            'build': e.get('build') or None,
        })
    out.sort(key=lambda r: (r['run_date'], r['sample_name']), reverse=True)
    return {'samples': out, 'total': len(out), 'stands': list(STAND_OPTIONS)}


# ─────────────────────────────────────────────────────────────────────
#  Duplicates
# ─────────────────────────────────────────────────────────────────────

def _is_durability(entry: Dict[str, Any]) -> bool:
    """Whether an entry holds an FC Durability account: merged in, it
    displaces every measurement an earlier account filed, not only the units
    both hold (record.displaced_by)."""
    return (entry.get('script') == DURABILITY_SCRIPT
            or any(char_block(str(u.get('step') or '')) for u in entry.get('Data') or []))


def _member(entry: Dict[str, Any], record: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """One entry as the duplicate cards show it."""
    name = entry.get('sample_name') or ''
    out = {
        'key': _key(entry), 'sample_name': name,
        'run_date': entry.get('run_date') or '',
        'stand': entry.get('stand') or '',
        'timestamp': entry.get('timestamp') or '',
        'script': entry.get('script') or '',
        'units': len(entry.get('Data') or []),
        # (analysis, step) per unit: what a merge keeps, which the page adds
        # up for a group's outcome line as merge_index_entry would.
        'unit_keys': [[str(u.get('Analysis', '')), str(u.get('step', ''))]
                      for u in entry.get('Data') or []],
        'n_jobs': int(entry.get('n_jobs') or 1),
        'bin_id': entry.get('bin_id') or '',
        # A name without a valid YYMMDD start gives its sample no run date.
        'date_ok': bool(parse_run_date(name)),
        'durability': _is_durability(entry),
    }
    if record is not None:
        out['files'] = len(input_file_keys(record.get('input_files')))
    return out


def _pair_summary(ka: str, kb: str, cmp: Dict[str, Any]) -> Dict[str, Any]:
    """What a group card needs of one pair's comparison: how much agrees, and
    which units differ, with the settings that changed between them."""
    return {
        'pair': [ka, kb],
        'agreed': cmp['agreed'], 'differed': cmp['differed'],
        'units_differing': sorted({(d['analysis'], d['step']) for d in cmp['differences']}),
        'inputs_changed': [i for i in cmp['inputs'] if i.get('same') is False],
        'explained': cmp['explained'],
    }


def _headline(cls: str, files: Dict[str, Any], cmp: Dict[str, Any]) -> Dict[str, Any]:
    """The line under a near miss's names, as data the page words."""
    changed = [i for i in cmp['inputs'] if i.get('same') is False]
    if cls == 'files':
        if changed:
            first = changed[0]
            if cmp.get('explained'):
                first = next((i for i in changed if i['input'] == cmp['explained']['input']), first)
            return {'kind': 'input', 'label': first['label'], 'unit': first['unit'],
                    'a': first['a'], 'b': first['b'], 'more': len(changed) - 1}
        return {'kind': 'unrecorded'}
    return {'kind': 'files', 'shared': files['shared'], 'of': max(files['a'], files['b'])}


_CLASS_ORDER = {'files': 0, 'names': 1, 'data': 2}
# Ways a pair is found that are evidence on their own. A pair found only by
# names a character or two apart, or by files named alike, is listed only when
# something else agrees too (find_duplicates).
_STRONG_VIA = {'measurements', 'name', 'name extension', 'file contents'}


def find_duplicates() -> Dict[str, Any]:
    """Groups of entries that look like the same sample stored twice, and the
    pairs that came close.

    Groups: identical measurements over the overlapping units, names that
    differ only in punctuation or case, or the same input files with the
    measurements agreeing. Each group carries its members as the cards show
    them and every pair's agreement, since a re-analysis with different inputs
    differs on some fields and that is worth seeing before merging.

    Near misses: pairs compared and not matched, each compared in full
    (dupdetect.compare_detail): the settings apart from the results, the
    input files, and the class it is listed under (dupdetect.near_miss_class).
    A pair found only by the weakest routes -- names a character or two apart,
    files named alike -- is listed only when a value or a file agrees.

    Pairs marked not duplicates are skipped, and listed under `marks`.
    """
    index = jsonbin.fetch_index()
    by_key = {_key(e): e for e in _entries(index)}
    marks = _live_marks(index)
    marked = {frozenset(m['keys']) for m in marks}
    cache: Dict[str, Dict[str, Any]] = {}

    def detail(entry):
        k = _key(entry)
        if k not in cache:
            # The record's own bin: the comparison reads its summary and
            # metrics, never plot data, so an unreadable plot-data bin cannot
            # hide a pair.
            cache[k] = jsonbin.fetch_detail_bin(entry.get('bin_id'), hydrate=False)
        return cache[k]

    considered: Dict[frozenset, Dict[str, Any]] = {}
    rejected, unreadable = [], []
    skipped: Set[frozenset] = set()

    def _consider(a, b, why):
        """Compare one candidate pair once, keeping every route it was found
        by and the outcome either way.

        A rejection used to be dropped on the floor, so a pair that was looked
        at and turned down was indistinguishable from one never considered —
        which is exactly the report someone gets when they can see two obvious
        duplicates and the tool says none. The reason is kept and shown.
        """
        ka, kb = _key(a), _key(b)
        fk = frozenset((ka, kb))
        if ka == kb:
            return None
        if fk in marked:
            skipped.add(fk)
            return None
        if fk in considered:
            info = considered[fk]
            if why not in info['via']:
                info['via'].append(why)
            return info['res']
        info = considered[fk] = {'pair': (ka, kb), 'a': a, 'b': b, 'via': [why], 'res': None}
        try:
            res = dupdetect.compare_records(detail(a), detail(b))
        except Exception as exc:
            # A bin that cannot be read is not evidence of anything, and
            # swallowing it silently hid real failures behind "no duplicates".
            unreadable.append({'pair': (ka, kb),
                               'names': [a.get('sample_name', ''), b.get('sample_name', '')],
                               'error': f'{type(exc).__name__}: {exc}'})
            return None
        info['res'] = res
        if not res.is_duplicate:
            rejected.append({
                'pair': (ka, kb), 'via': why,
                'names': [a.get('sample_name', ''), b.get('sample_name', '')],
                'matched': res.matched_fields, 'reason': res.reason,
                'differing': ({'analysis': res.contradiction[0], 'step': res.contradiction[1],
                               'field': res.contradiction[2], 'a': res.contradiction[3],
                               'b': res.contradiction[4]} if res.contradiction else None),
            })
        return res

    for a, b in dupdetect.index_prefilter(index):
        _consider(a, b, 'measurements')
    # One name extending the other — the same cell recorded twice with a
    # qualifier appended. Neither of the other two prefilters can see it.
    for a, b in dupdetect.name_extension_prefilter(index):
        _consider(a, b, 'name extension')
    # A run of each analysed from the same files, by content or by name.
    for a, b, how in dupdetect.signature_prefilter(index):
        _consider(a, b, how)
    # Names a character or two apart: a re-upload under a name typed again.
    for a, b in dupdetect.name_distance_prefilter(index):
        _consider(a, b, 'name distance')

    name_pairs: Dict[frozenset, Tuple[str, str]] = {}
    for a, b in dupdetect.name_prefilter(index):
        ka, kb = _key(a), _key(b)
        fk = frozenset((ka, kb))
        if fk in marked:
            skipped.add(fk)
            continue
        name_pairs[fk] = (ka, kb)

    dup_pairs = [info['pair'] for info in considered.values()
                 if info['res'] is not None and info['res'].is_duplicate]
    groups = dupdetect.group_matches(dup_pairs + list(name_pairs.values()))
    group_of = {k: i for i, g in enumerate(groups) for k in g}

    def compared(ka, kb):
        try:
            return dupdetect.compare_detail(detail(by_key[ka]), detail(by_key[kb]))
        except Exception:
            return None

    out = []
    for n, g in enumerate(groups, start=1):
        # Oldest first, as they were analysed: the newest, whose values stand
        # by default, last.
        members = sorted((k for k in g if k in by_key),
                         key=lambda k: (str(by_key[k].get('timestamp') or ''), k))
        names = sorted({by_key[k].get('sample_name', '') for k in members})
        links = [considered.get(frozenset((x, y))) for i, x in enumerate(members)
                 for y in members[i + 1:]]
        dup_links = [l for l in links if l and l['res'] is not None and l['res'].is_duplicate]
        in_names = [fk for fk in name_pairs if fk <= set(members)]
        kinds = []
        if dup_links:
            kinds.append('identical measurements')
        if in_names:
            kinds.append('name spelled two ways')
        if any('name extension' in l['via'] for l in dup_links):
            kinds.append('name extended')
        if any(set(l['via']) & {'files', 'file contents'} for l in dup_links):
            kinds.append('same files')
        evidence = ('name' if in_names else
                    'name extension' if any('name extension' in l['via'] for l in dup_links)
                    else 'measurements')
        pairs_info, agreed, differed_list = [], None, []
        for i, x in enumerate(members):
            for y in members[i + 1:]:
                cmp = compared(x, y)
                if cmp is None:
                    continue
                pairs_info.append(_pair_summary(x, y, cmp))
        if pairs_info:
            agreed = sum(p['agreed'] for p in pairs_info)
        for fk in in_names:
            cmp = compared(*name_pairs[fk])
            if cmp:
                differed_list += [{'analysis': d['analysis'], 'step': d['step'],
                                   'field': d['field'], 'a': d['a'], 'b': d['b']}
                                  for d in cmp['differences']]
        rows = []
        for k in members:
            try:
                rec = detail(by_key[k])
            except Exception:
                rec = None
            rows.append(_member(by_key[k], rec))
        newest = max(rows, key=lambda r: (r['timestamp'], r['key']))['key'] if rows else None
        for r in rows:
            r['newest'] = r['key'] == newest
        out.append({
            'group': n,
            'keys': members,
            'names': names,
            'evidence': evidence,
            'evidence_kinds': kinds,
            'fields_agreed': agreed,
            'fields_differed': differed_list[:6],
            'differs': any(p['differed'] for p in pairs_info),
            'pairs': pairs_info,
            'members': rows,
            'marked_pairs': [sorted(fk) for fk in
                             {frozenset(m['keys']) for m in marks} if fk <= set(members)],
        })

    near = []
    for info in considered.values():
        ka, kb = info['pair']
        res = info['res']
        if res is None or res.is_duplicate:
            continue
        if ka in group_of and group_of.get(ka) == group_of.get(kb):
            continue                    # compared within a group's card instead
        try:
            ra, rb = detail(info['a']), detail(info['b'])
        except Exception:
            continue
        cmp = dupdetect.compare_detail(ra, rb)
        files = dupdetect.compare_files(ra, rb)
        via = info['via']
        if not set(via) & _STRONG_VIA:
            # Found only by a name a character or two off, or by files named
            # alike: listed when a result agrees, or (for the names) a file.
            if cmp['agreed'] == 0 and not ('name distance' in via and files['shared']):
                continue
        cls = dupdetect.near_miss_class(files, cmp, via)
        near.append({
            'pair': [ka, kb],
            'names': [info['a'].get('sample_name', ''), info['b'].get('sample_name', '')],
            'via': via, 'class': cls,
            'headline': _headline(cls, files, cmp),
            'agreed': cmp['agreed'], 'differed': cmp['differed'],
            'files': {k: files[k] for k in ('a', 'b', 'shared', 'contained', 'content_same')},
            'explained': cmp['explained'],
            'members': [_member(info['a'], ra), _member(info['b'], rb)],
            'reason': res.reason,
        })
    near.sort(key=lambda r: (_CLASS_ORDER[r['class']],
                             -(r['agreed'] / max(1, r['agreed'] + r['differed'])),
                             -r['agreed'], r['names']))

    return {'groups': out, 'scanned': len(_entries(index)),
            'considered': len(considered) + len(set(name_pairs) - set(considered)),
            'rejected': rejected[:MAX_PREVIEW_ROWS],
            'near_misses': near[:MAX_PREVIEW_ROWS],
            'unreadable': unreadable[:MAX_PREVIEW_ROWS],
            'marks': _describe_marks(marks, by_key),
            'skipped_marked': len(skipped)}


def compare_pair(a: str, b: str,
                 labels: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Two stored entries compared in full, for the near-miss detail: their
    settings, input files and every result that differs."""
    index = jsonbin.fetch_index()
    by_key = {_key(e): e for e in _entries(index)}
    missing = [k for k in (a, b) if k not in by_key]
    if missing:
        raise ValueError(f'no stored sample with key(s) {", ".join(missing)}: scan again')
    if a == b:
        raise ValueError('compare two different samples')
    ra = jsonbin.fetch_detail_bin(by_key[a].get('bin_id'), hydrate=False)
    rb = jsonbin.fetch_detail_bin(by_key[b].get('bin_id'), hydrate=False)
    lab = {str(k): (str(v[0]), str(v[1] if len(v) > 1 else ''))
           for k, v in (labels or {}).items() if isinstance(v, (list, tuple)) and v}
    cmp = dupdetect.compare_detail(ra, rb, lab)
    cmp['differences_total'] = len(cmp['differences'])
    cmp['differences'] = cmp['differences'][:MAX_PREVIEW_ROWS]
    files = dupdetect.compare_files(ra, rb)
    for k in ('a_only', 'b_only', 'both'):
        files[k] = files[k][:MAX_PREVIEW_ROWS]
    return {'a': _member(by_key[a], ra), 'b': _member(by_key[b], rb),
            'comparison': cmp, 'files': files}


# ─────────────────────────────────────────────────────────────────────
#  Pairs marked "not duplicates"
# ─────────────────────────────────────────────────────────────────────
#
# Kept in the index beside the runs, {"not_duplicates": [{"keys": [a, b],
# "marked": time, "note": text}]}, the two entry keys sorted. A scan skips a
# marked pair. A mark goes when either entry is deleted or merged here, so a
# merged sample is compared afresh. One whose entry went some other way (a
# command-line tool) names an entry no longer listed: scans ignore it, and the
# next write of the marks drops it.

MARKS_KEY = 'not_duplicates'
MAX_NOTE = 200


def _marks(index: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The marks the index holds, well formed."""
    out = []
    for m in index.get(MARKS_KEY) or []:
        if (isinstance(m, dict) and isinstance(m.get('keys'), list)
                and len(m['keys']) == 2 and m['keys'][0] != m['keys'][1]):
            out.append({'keys': sorted(str(k) for k in m['keys']),
                        'marked': str(m.get('marked') or ''),
                        'note': str(m.get('note') or '')})
    return out


def _live_marks(index: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Marks both of whose entries are still listed."""
    live = {_key(e) for e in _entries(index)}
    return [m for m in _marks(index) if set(m['keys']) <= live]


def _drop_marks(index: Dict[str, Any], keys: Iterable[str]) -> None:
    """Remove the marks naming any of `keys`, and any naming an entry no
    longer listed. An index with none keeps no empty list."""
    gone = {str(k) for k in keys}
    kept = [m for m in _live_marks(index) if not set(m['keys']) & gone]
    if kept:
        index[MARKS_KEY] = kept
    else:
        index.pop(MARKS_KEY, None)


def _describe_marks(marks: List[Dict[str, Any]],
                    by_key: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = [dict(m, names=[by_key[k].get('sample_name', '') if k in by_key else ''
                          for k in m['keys']]) for m in marks]
    out.sort(key=lambda m: m['marked'], reverse=True)
    return out


def _clean_mark_note(note: Any) -> str:
    text = ''.join(c if ord(c) >= 32 else ' ' for c in str(note or ''))
    return ' '.join(text.split())[:MAX_NOTE]


def mark_not_duplicates(pairs: List[List[str]], note: str = '') -> Dict[str, Any]:
    """Mark pairs of entries as different samples, so scans skip them.

    For a group, every pair in it. A pair already marked keeps its mark.
    Writes only the marks, under the index lock, to the index as it stands.
    """
    want = []
    for p in pairs or []:
        if not isinstance(p, (list, tuple)) or len(p) != 2:
            raise ValueError('a pair is two entries')
        a, b = str(p[0]), str(p[1])
        if not a or not b or a == b:
            raise ValueError('a pair is two different entries')
        want.append(tuple(sorted((a, b))))
    if not want:
        raise ValueError('choose the pair to mark')
    clean = _clean_mark_note(note)
    with jsonbin._index_lock:
        index = jsonbin.fetch_index()
        live = {_key(e) for e in _entries(index)}
        missing = sorted({k for p in want for k in p if k not in live})
        if missing:
            raise ValueError(f'no stored sample with key(s) {", ".join(missing)}: scan again')
        marks = _live_marks(index)
        have = {tuple(m['keys']) for m in marks}
        added = 0
        for p in want:
            if p in have:
                continue
            have.add(p)
            marks.append({'keys': list(p), 'marked': _now(), 'note': clean})
            added += 1
        index[MARKS_KEY] = marks
        jsonbin._write_index(index)
        by_key = {_key(e): e for e in _entries(index)}
    return {'marked': added, 'marks': _describe_marks(marks, by_key)}


def unmark_not_duplicates(keys: List[str]) -> Dict[str, Any]:
    """Take a pair's mark away: the next scan compares it again."""
    if not isinstance(keys, (list, tuple)) or len(keys) != 2:
        raise ValueError('a pair is two entries')
    p = sorted(str(k) for k in keys)
    with jsonbin._index_lock:
        index = jsonbin.fetch_index()
        marks = _marks(index)
        removed = any(m['keys'] == p for m in marks)
        # A mark naming an entry no longer listed goes in the same write.
        kept = [m for m in _live_marks(index) if m['keys'] != p]
        if len(kept) != len(marks):
            if kept:
                index[MARKS_KEY] = kept
            else:
                index.pop(MARKS_KEY, None)
            jsonbin._write_index(index)
        by_key = {_key(e): e for e in _entries(index)}
    return {'removed': removed, 'marks': _describe_marks(kept, by_key)}


# ─────────────────────────────────────────────────────────────────────
#  Merging duplicates
# ─────────────────────────────────────────────────────────────────────

_MERGE_ABOUT = (
    'Taken before merging duplicates: the index, and every entry and record '
    'the merges replaced, as they were. Restore lists again an entry a merge '
    'unlisted (its bin was left in place); it does not undo a merge, which '
    'rewrites the kept bin. To undo one, write these records and entries back.')


def _new_name_problem(name: str, others: List[Dict[str, Any]]) -> Optional[str]:
    """Why a name typed for a merged sample cannot be used, or None: the
    checks a rename makes."""
    bad = sorted({c for c in name if c in FORBIDDEN_NAME_CHARS})
    if bad:
        return (f'{name!r} contains {" ".join(bad)}, which Windows does not allow '
                f'in a file name')
    if any(ord(c) < 32 for c in name):
        return 'a sample name cannot contain control characters'
    if any(e.get('sample_name') == name for e in others):
        # Sample-keyed merging identifies a sample by name: two entries under
        # one name are merged into a single bin on the next push.
        return (f'{name!r} is already used by another stored sample. Two entries '
                f'under one name are merged into a single bin on the next push, '
                f'so this would make two different cells share an identity.')
    return None


def _group_spec(groups: Any) -> List[Dict[str, Any]]:
    """The groups asked for, checked for shape: each [{keys, keep_name,
    new_name, prefer}], two entries at least, an entry in one group only."""
    if not isinstance(groups, list) or not groups:
        raise ValueError('choose a group to merge')
    out = []
    for n, g in enumerate(groups, start=1):
        if not isinstance(g, dict):
            raise ValueError(f'group {n} is not a group')
        keys = list(dict.fromkeys(str(k) for k in (g.get('keys') or []) if k))
        if len(keys) < 2:
            raise ValueError(f'group {n}: a merge needs at least two entries')
        name = str(g.get('keep_name') or '').strip()
        if not name:
            raise ValueError(f'group {n}: choose the name it keeps')
        prefer = str(g.get('prefer') or '') or None
        if prefer and prefer not in keys:
            raise ValueError(f'group {n}: the entry whose values stand is not in the group')
        out.append({'n': n, 'keys': keys, 'keep_name': name,
                    'new_name': bool(g.get('new_name')), 'prefer': prefer})
    return out


def _spec_names(groups: Any) -> Set[str]:
    """The names a merge of these groups keeps, for its locks."""
    out = set()
    for g in groups if isinstance(groups, list) else []:
        if isinstance(g, dict):
            out.add(str(g.get('keep_name') or '').strip())
    return out


def _spec_keys(groups: Any) -> List[str]:
    out = []
    for g in groups if isinstance(groups, list) else []:
        if isinstance(g, dict):
            out += [str(k) for k in g.get('keys') or []]
    return out


def _check_groups(spec: List[Dict[str, Any]], index: Dict[str, Any]) -> None:
    """Every entry still listed, every name one the group may keep, and no two
    groups ending under one name."""
    entries = _entries(index)
    by_key = {_key(e): e for e in entries}
    seen: Dict[str, int] = {}
    for g in spec:
        missing = [k for k in g['keys'] if k not in by_key]
        if missing:
            raise ValueError(f"group {g['n']}: no stored sample with key(s) "
                             f"{', '.join(missing)}: scan again")
        for k in g['keys']:
            if k in seen:
                raise ValueError(f"{by_key[k].get('sample_name', k)!r} is in two of the groups: "
                                 f"an entry merges into one sample only")
            seen[k] = g['n']
        if g['prefer'] and any(_is_durability(by_key[k]) for k in g['keys']):
            raise ValueError(
                f"group {g['n']}: an FC Durability run replaces every measurement an earlier "
                f"run filed, not only the units both hold, so the newest run's measurements "
                f"stand whole; values from another run cannot be chosen for it")
        names = {by_key[k].get('sample_name', '') for k in g['keys']}
        if g['keep_name'] in names:
            g['new_name'] = False
        elif not g['new_name']:
            raise ValueError(
                f"group {g['n']}: {g['keep_name']!r} is not one of this group's names "
                f"({', '.join(sorted(names))}). A new name has to be asked for as one.")
        else:
            others = [e for e in entries if _key(e) not in set(g['keys'])]
            problem = _new_name_problem(g['keep_name'], others)
            if problem:
                raise ValueError(f"group {g['n']}: {problem}")
    counts = Counter(g['keep_name'] for g in spec)
    twice = sorted(n for n, c in counts.items() if c > 1)
    if twice:
        raise ValueError(f'{twice[0]!r} is the name of more than one group. Each group is '
                         f'its own sample, and two under one name would be merged into '
                         f'one on the next push.')


def _plan_group(g: Dict[str, Any], by_key: Dict[str, Dict[str, Any]],
                records: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """One group merged in memory: what would be written, and what it says.

    Members merge oldest first, so the newest's units stand where two hold
    one (merge_detail_record replaces what the incoming record covers) --
    unless `prefer` names a member, which then merges last. The kept bin is
    the one whose record merges last. The run date follows the kept name, as
    a rename's does.
    """
    members = [by_key[k] for k in g['keys']]
    # Oldest first; two analysed in the same second, by key, as the page
    # orders them.
    ordered = sorted(members, key=lambda e: (str(e.get('timestamp') or ''), _key(e)))
    order = ordered
    if g.get('prefer'):
        order = [m for m in ordered if _key(m) != g['prefer']] + [by_key[g['prefer']]]
    # The bin kept is the one whose record merges last: all it holds stands,
    # so rewriting it loses nothing of its own, and whatever the merge
    # displaces stays in the bins left in place.
    survivor = order[-1].get('bin_id')

    merged_detail, merged_entry = None, None
    superseded_data: List[str] = []
    for m in order:
        record = records[_key(m)]
        if m.get('bin_id') != survivor:
            superseded_data += [r['bin'] for r in _blocks_of(record) if r.get('bin')]
        merged_detail = merge_detail_record(merged_detail, record)
        merged_entry = merge_index_entry(merged_entry, m)
    keep = g['keep_name']
    merged_detail['sample_name'] = keep
    merged_entry['sample_name'] = keep
    merged_entry['bin_id'] = survivor
    # Who analysed it, by their latest run in the merged record, not by the order the members merged in (`prefer`
    # merges an older member last); anyone the entries named that its runs don't goes first.
    analysts = record_analysts(merged_detail)
    named = [w for w in merged_entry.get('by') or [] if w not in analysts] + analysts
    if named:
        merged_entry['by'] = named
    else:
        merged_entry.pop('by', None)
    run_date = parse_run_date(keep)
    if run_date:
        merged_entry['run_date'] = run_date
    else:
        merged_entry.pop('run_date', None)
    # The units the merged record files, as a push gives them: the members' entries lack those the merge re-filed
    # (record.normalise_steps).
    merged_entry_units(merged_entry, merged_detail, survivor)
    # The cell build, from the merged record's runs: the members' entries each describe their own.
    build = entry_build(merged_detail)
    if build:
        merged_entry['build'] = build
    else:
        merged_entry.pop('build', None)
    area = entry_area(merged_detail)
    if area is not None:
        merged_entry['area'] = area
    else:
        merged_entry.pop('area', None)
    # One sample's dismissals of false OCV deaths, from every record merged,
    # judged against the newest analysis's table, and the entry's deaths read
    # off the merged record.
    deaths.judge_merged(merged_detail, merged_entry, survivor)

    values_from = _key(order[-1])
    replaced: Set[Tuple[str, str]] = set()
    agreeing: Set[Tuple[str, str]] = set()
    changed: List[Dict[str, Any]] = []
    for m in members:
        if _key(m) == values_from:
            continue
        cmp = dupdetect.compare_detail(records[_key(m)], records[values_from])
        diff_units = {(d['analysis'], d['step']) for d in cmp['differences']}
        replaced |= diff_units
        for i in cmp['inputs']:
            if i.get('same') is False and i not in changed:
                changed.append(i)
        units_a = {(str(u.get('Analysis', '')), str(u.get('step', '')))
                   for u in m.get('Data') or []}
        units_b = {(str(u.get('Analysis', '')), str(u.get('step', '')))
                   for u in by_key[values_from].get('Data') or []}
        agreeing |= (units_a & units_b) - diff_units
    agreeing -= replaced

    had_date = any(m.get('run_date') for m in members)
    # What the members' records file, under the current rules, against what
    # the merged record files: an electrolyzer unit stored under earlier rules
    # is re-filed by the merge, not dropped (normalise_electrolyzer), and so is
    # a fuel-cell plot filed under a step its sample's name gave
    # (normalise_steps).
    before = set()
    for m in members:
        before |= touched_units(normalise_steps(normalise_electrolyzer(records[_key(m)])))
    after = touched_units(merged_detail)
    return {
        'n': g['n'], 'keys': list(g['keys']),
        'names': sorted({m.get('sample_name', '') for m in members}),
        'keep_name': keep, 'new_name': bool(g.get('new_name')),
        'prefer': g.get('prefer'), 'values_from': values_from,
        'survivor_bin': survivor,
        'superseded_bins': [m.get('bin_id') for m in ordered if m.get('bin_id') != survivor],
        # Their plot-data bins (FC Durability's measurements), left in place
        # with them.
        'superseded_plot_data_bins': superseded_data,
        'units_after': len(merged_entry.get('Data') or []),
        # Units a member held that the merged sample does not: displaced by
        # the record merged after it -- an FC Durability account's
        # measurements, all of them. They stay in the bins left in place.
        'units_dropped': sorted([list(u) for u in before - after]),
        'jobs_after': len(merged_detail.get('jobs') or []),
        'stand_after': merged_entry.get('stand') or '',
        'run_date_after': merged_entry.get('run_date') or '',
        'run_date_lost': had_date and not run_date,
        'entries_removed': len(members) - 1,
        'values': {'from': values_from,
                   'units_replaced': sorted([list(u) for u in replaced]),
                   'units_agreeing': len(agreeing),
                   'inputs_changed': changed},
        '_detail': merged_detail, '_entry': merged_entry,
    }


def _public(plan: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in plan.items() if not k.startswith('_')}


def _write_plan(plan: Dict[str, Any]) -> None:
    """Write one planned merge: the kept bin, then the index once, with the
    marks that named any member dropped."""
    jsonbin.update_detail_bin(plan['survivor_bin'], plan['_detail'])
    drop = set(plan['keys'])
    merged_entry = plan['_entry']
    try:
        _patch_index(lambda runs: [e for e in runs if _key(e) not in drop] + [merged_entry],
                     drop_marks_for=drop)
    except Exception as exc:
        raise RuntimeError(
            f"the merged record was written to bin {plan['survivor_bin']}, but the index "
            f"could not be ({type(exc).__name__}: {exc}); its entries are listed as "
            f"before") from exc
    # Superseded bins are left in place rather than deleted: an orphan bin is
    # an accepted state, and destroying data during a merge would make a
    # reversible operation irreversible.


def _token_view(record: Dict[str, Any]) -> Dict[str, Any]:
    """A record as the merge token sees it: its plot data decoded. A read that
    gathers plot data from characterization bins encodes it afresh, and the
    compressed form carries the time it was made, so the encoded form of an
    unchanged record differs from one second to the next."""
    view = {k: v for k, v in record.items() if k != 'sidecars'}
    view['sidecars'] = decode_sidecars(record) if record.get('sidecars') else {}
    return view


def _merge_token(spec: List[Dict[str, Any]], by_key: Dict[str, Dict[str, Any]],
                 records: Dict[str, Dict[str, Any]]) -> str:
    """A fingerprint of exactly what the merges would replace and how: the
    groups asked for, and each member's entry and record as read. Apply goes
    ahead only if it reads the same again."""
    items = [[[g['keys'], g['keep_name'], g['new_name'], g['prefer']] for g in spec],
             sorted([k, by_key[k], _token_view(records[k])] for g in spec for k in g['keys'])]
    return hashlib.sha256(json.dumps(items, sort_keys=True, ensure_ascii=False)
                          .encode()).hexdigest()


@_locked_when_applied(lambda index, a: _names_for(index, _spec_keys(a['groups']))
                      | _spec_names(a['groups']))
def merge_groups(groups: List[Dict[str, Any]], prepare: bool = False,
                 apply: bool = False, token: str = '') -> Dict[str, Any]:
    """Merge several groups, each into one sample under its own name.

    Three calls, as the electrolyzer rebuild's:

      preview        each group merged in memory: the name it keeps, whose
                     values stand, the bin that keeps them and the bins left
                     in place, what the sample holds after. Writes nothing.
      prepare=True   the same, plus a backup of the index and of every member's
                     entry and record, and a `token` for exactly that state.
                     Still writes nothing.
      apply=True     with that prepare's groups and token: holds every
                     member's lock and every kept name's, reads them again,
                     and goes ahead only if they are still what the backup
                     holds. Then merges the groups one after another; if one
                     fails, the ones before it stay merged and the rest are
                     not touched, and the result says which.

    A group keeps one of its members' names, or a new one asked for as such
    (`new_name`), checked as a rename checks it; no two groups may keep one
    name, and an entry is in one group only. `prefer` names the member whose
    values stand where two hold a unit, and whose bin is kept; by default the
    newest's. Not for an FC Durability account, whose newest run stands whole.
    """
    spec = _group_spec(groups)
    index = jsonbin.fetch_index()
    _check_groups(spec, index)
    by_key = {_key(e): e for e in _entries(index)}
    keys = [k for g in spec for k in g['keys']]

    if apply and not token:
        raise ValueError('review the merges first: their backup has to be taken '
                         'before anything is written')
    records: Dict[str, Dict[str, Any]] = {}
    for k in keys:
        try:
            records[k] = jsonbin.fetch_detail_bin(by_key[k].get('bin_id'))
        except Exception as exc:
            raise RuntimeError(
                f"could not read {by_key[k].get('sample_name', k)!r} "
                f"({type(exc).__name__}: {exc}); nothing was changed") from exc
    now_token = _merge_token(spec, by_key, records)

    if apply:
        if now_token != token:
            raise ValueError('The store changed after the backup was taken, so nothing '
                             'was written. Scan again.')
        merged, failed = [], None
        for g in spec:
            try:
                plan = _plan_group(g, by_key, records)
                _write_plan(plan)
            except Exception as exc:
                failed = {'n': g['n'], 'keep_name': g['keep_name'],
                          'error': f'{type(exc).__name__}: {exc}'[:400]}
                break
            merged.append({'n': g['n'], 'keep_name': g['keep_name'],
                           'survivor_bin': plan['survivor_bin']})
        done = {m['n'] for m in merged}
        return {'applied': bool(merged), 'merged': merged, 'failed': failed,
                'untouched': [g['n'] for g in spec
                              if g['n'] not in done and (not failed or g['n'] != failed['n'])]}

    plans = [_plan_group(g, by_key, records) for g in spec]
    out = {'groups': [_public(p) for p in plans],
           'entries_before': len(keys), 'entries_after': len(spec), 'applied': False}
    if prepare:
        out['token'] = now_token
        out['backup'] = {
            'kind': 'analysis-portal-backup', 'version': 1, 'written': _now(),
            'about': _MERGE_ABOUT, 'index': index,
            'removed': [by_key[k] for k in keys],
            'purged': [{'bin_id': by_key[k].get('bin_id'), 'record': records[k]}
                       for k in keys],
        }
    return out


@_locked_when_applied(lambda index, a: _names_for(index, a['keys'])
                      | {str(a['keep_name'] or '')})
def merge_duplicate_group(keys: List[str], keep_name: str,
                          apply: bool = False) -> Dict[str, Any]:
    """Merge one group into a single entry under ``keep_name``.

    One group per call, under one of its own names. The page merges through
    merge_groups, which reviews several at once and can give a new name; this
    stays for the scripts that call it.
    """
    index = jsonbin.fetch_index()
    by_key = {_key(e): e for e in _entries(index)}
    members = [by_key[k] for k in keys if k in by_key]
    if len(members) < 2:
        raise ValueError('a merge needs at least two entries that still exist')

    names = {m.get('sample_name', '') for m in members}
    if keep_name not in names:
        raise ValueError(
            f'{keep_name!r} is not one of this group\'s names ({", ".join(sorted(names))}). '
            'Renaming to something new is almost always a mistyped command; '
            'rename deliberately afterwards instead.')

    g = {'n': 1, 'keys': [_key(m) for m in members], 'keep_name': keep_name,
         'new_name': False, 'prefer': None}
    records = {_key(m): jsonbin.fetch_detail_bin(m.get('bin_id')) for m in members}
    plan = _plan_group(g, by_key, records)
    preview = {
        'keep_name': keep_name,
        'survivor_bin': plan['survivor_bin'],
        'superseded_bins': plan['superseded_bins'],
        'superseded_plot_data_bins': plan['superseded_plot_data_bins'],
        'units_after': plan['units_after'],
        'entries_removed': plan['entries_removed'],
        'applied': False,
    }
    if not apply:
        return preview

    preview['backup'] = _snapshot([_key(m) for m in members])
    _write_plan(plan)
    preview['applied'] = True
    return preview


# ─────────────────────────────────────────────────────────────────────
#  Rename
# ─────────────────────────────────────────────────────────────────────

@_locked_when_applied(lambda index, a: _names_for(index, [a['key']])
                      | {str(a['new_name'] or '').strip()})
def rename_sample(key: str, new_name: str, apply: bool = False) -> Dict[str, Any]:
    """Rename one stored sample.

    Writes the detail record as well as the index entry. ``build_index_entry``
    reads ``sample_name`` from the detail record, so the next push for this
    sample rebuilds its entry from the record — an index-only rename would
    silently revert.
    """
    new_name = str(new_name or '').strip()
    if not new_name:
        raise ValueError('a new name is required')

    bad = sorted({c for c in new_name if c in FORBIDDEN_NAME_CHARS})
    if bad:
        raise ValueError(
            f'{new_name!r} contains {" ".join(bad)}, which Windows does not '
            f'allow in a file name')
    if any(ord(c) < 32 for c in new_name):
        raise ValueError('a sample name cannot contain control characters')

    index = jsonbin.fetch_index()
    entries = _entries(index)
    target = next((e for e in entries if _key(e) == key), None)
    if target is None:
        raise ValueError(f'no stored sample with key {key!r}')
    old_name = target.get('sample_name') or ''
    if new_name == old_name:
        raise ValueError('that is already the name')

    # Sample-keyed merging identifies a sample by name, so two entries sharing
    # one are merged into a single bin on the next push. Renaming onto an
    # existing name would create exactly the corruption the duplicate tool
    # exists to clean up.
    clash = [e for e in entries
             if e.get('sample_name') == new_name and _key(e) != key]
    if clash:
        raise ValueError(
            f'{new_name!r} is already used by another stored sample. Two entries '
            f'under one name are merged into a single bin on the next push, so '
            f'this would make two different cells share an identity.')

    old_date = target.get('run_date')
    new_date = parse_run_date(new_name)
    preview = {
        'key': key, 'from': old_name, 'to': new_name,
        'run_date_from': old_date, 'run_date_to': new_date,
        'run_date_lost': bool(old_date) and not new_date,
        'applied': False,
    }
    if not apply:
        return preview

    preview['backup'] = _snapshot([key])
    bin_id = target.get('bin_id')
    detail = jsonbin.fetch_detail_bin(bin_id, hydrate=False)
    detail['sample_name'] = new_name
    jsonbin.update_detail_bin(bin_id, detail, current_blocks=_blocks_of(detail))

    # Rebuild from the record so run_date follows the new name rather than
    # being patched in two places that could disagree.
    rebuilt = build_index_entry(detail, bin_id)
    merged = merge_index_entry(target, rebuilt)
    merged['sample_name'] = new_name
    if new_date:
        merged['run_date'] = new_date
    else:
        merged.pop('run_date', None)
    _patch_index(lambda runs: [e for e in runs if _key(e) != key] + [merged])
    preview['applied'] = True
    return preview


# ─────────────────────────────────────────────────────────────────────
#  Test stand
# ─────────────────────────────────────────────────────────────────────

@_locked_when_applied(lambda index, a: _names_for(index, a['keys']))
def set_stand(keys: List[str], stand: str, apply: bool = False,
              allow_family_change: bool = False) -> Dict[str, Any]:
    """Set the recorded test stand on the given samples.

    Writes the detail record too, for the same reason rename does.
    """
    if stand not in STAND_OPTIONS:
        raise ValueError(f'{stand!r} is not a known stand '
                         f'({", ".join(STAND_OPTIONS)})')
    index = jsonbin.fetch_index()
    by_key = {_key(e): e for e in _entries(index)}
    unknown = [k for k in keys if k not in by_key]
    if unknown:
        raise ValueError(f'no stored sample with key(s): {", ".join(unknown)}')

    changes, crossing = [], []
    for k in keys:
        e = by_key[k]
        cur = e.get('stand') or None
        if cur == stand:
            continue
        row = {'key': k, 'sample_name': e.get('sample_name', ''),
               'from': cur, 'to': stand}
        changes.append(row)
        if cur and stand_family(cur) != stand_family(stand):
            crossing.append(row)

    preview = {'changes': changes[:MAX_PREVIEW_ROWS], 'total': len(changes),
               'crossing_family': crossing[:MAX_PREVIEW_ROWS],
               'crossing_total': len(crossing), 'applied': False}
    if not apply:
        return preview
    if crossing and not allow_family_change:
        raise ValueError(
            f'{len(crossing)} of these would change family (Scribner ↔ FCTS). '
            f'The family is derived from the data format, so crossing it '
            f'usually means the wrong entries are selected.')

    preview['backup'] = _snapshot([r['key'] for r in changes])
    for row in changes:
        e = by_key[row['key']]
        bin_id = e.get('bin_id')
        rec = jsonbin.fetch_detail_bin(bin_id, hydrate=False)
        rec['stand'] = stand
        jsonbin.update_detail_bin(bin_id, rec, current_blocks=_blocks_of(rec))
    changed = {r['key'] for r in changes}
    _patch_index(lambda runs: [dict(e, stand=stand) if _key(e) in changed else e
                               for e in runs])
    preview['applied'] = True
    return preview


# ─────────────────────────────────────────────────────────────────────
#  Cell build (December 2026)
# ─────────────────────────────────────────────────────────────────────
#
# What stored samples' cells were built from, added or edited here. An edit is
# kept in the sample's record (`build_edits`: the fields it changed, and when)
# beside its runs, whose own settings stay as they recorded them. It counts from
# the time it was made (record.sample_build): a later run that records a build
# replaces what it records of it, and a merge or an index rebuild keeps it. A
# fuel cell's cathode loading is not the build's to edit: its analyses were run
# with it (ECSA's m²/g), so it changes only with a run.

def _build_family(entry: Dict[str, Any]) -> str:
    """'elx' or 'fc': whose build a sample has, by the script that last stored
    it, or by its analyses where none is named."""
    script = entry.get('script')
    if script:
        return 'elx' if script in ELECTROLYZER_SCRIPTS else 'fc'
    units = entry.get('Data') or []
    return 'elx' if units and all(_elx_unit(u.get('Analysis')) for u in units) else 'fc'


def _build_form(forms: Dict[str, List[Dict[str, Any]]], family: str) -> Dict[str, Dict[str, Any]]:
    """The cell-build fields of a family's forms, by key (scripts.SCRIPT_PARAMS):
    each family's forms ask for the same, but for the fuel-cell cathode
    loading's default and bounds, which isn't edited here."""
    for script, fields in (forms or {}).items():
        build = {f['key']: f for f in fields or [] if f.get('group') == 'build'}
        if build and (script in ELECTROLYZER_SCRIPTS) == (family == 'elx'):
            return build
    raise ValueError('no form asks for a cell build')


def _build_changes(changes: Any, form: Dict[str, Dict[str, Any]], family: str) -> Dict[str, Any]:
    """What an edit sets, checked against the form: {key: the value as a run
    would store it (record.stored_params), or None to empty it}."""
    if not isinstance(changes, dict):
        raise ValueError('an edit is a set of cell-build fields')
    out: Dict[str, Any] = {}
    for key, value in changes.items():
        f = form.get(key)
        if f is None:
            raise ValueError(f'{key!r} is not part of a cell build')
        if key == BUILD_LOADING and family == 'fc':
            raise ValueError("A fuel cell's cathode loading is what its analyses were run with, so it isn't edited "
                             "here: run the sample again with Change to alter it.")
        label = str(f.get('label') or key)
        text = '' if value is None else str(value).strip()
        if f.get('type') == 'select':
            options = [str(o.get('value')) for o in f.get('options') or []]
            if text not in options:
                raise ValueError(f'{label}: choose {" or ".join(options)}.')
            out[key] = text
        elif not text:
            out[key] = None
        elif f.get('type') == 'number':
            try:
                num = float(text)
            except ValueError:
                num = math.nan
            if not math.isfinite(num):
                raise ValueError(f'{label}: {text!r} is not a number.')
            if f.get('min') is not None and num < f['min']:
                raise ValueError(f'{label}: {text} is below {f["min"]}.')
            if f.get('max') is not None and num > f['max']:
                raise ValueError(f'{label}: {text} is above {f["max"]}.')
            out[key] = num
        else:
            if len(text) > MAX_SETTING_TEXT:
                raise ValueError(f'{label}: {MAX_SETTING_TEXT} characters at most.')
            if any(ord(c) < 32 for c in text):
                raise ValueError(f'{label}: no line breaks or control characters.')
            out[key] = text
    return out


def _own_build(values: Dict[str, Any], family: str) -> Dict[str, Any]:
    """A build as Admin edits it: less a fuel cell's cathode loading."""
    return {k: v for k, v in values.items() if not (family == 'fc' and k == BUILD_LOADING)}


def _edited(before: Dict[str, Any], changes: Dict[str, Any],
            family: str) -> Tuple[Dict[str, Any], List[Tuple[str, str]], List[str]]:
    """(the build after the changes, why this sample can't take them, the sides
    whose layer was given but isn't kept, having nothing else).

    Each reason is (what, side): a side given something but no layer ('layer'),
    or a tape on a layer that takes none ('tape').
    """
    after = dict(before)
    for key, value in changes.items():
        if value is None:
            after.pop(key, None)
        else:
            after[key] = value
    wrong = []
    for side, keys in BUILD_SIDES.items():
        own = [k for k in keys if k != f'{side}_layer']
        if side == 'cathode' and family == 'elx':
            own.append(BUILD_LOADING)
        layer = after.get(f'{side}_layer')
        if not layer and any(changes.get(k) is not None for k in own):
            wrong.append(('layer', side))
        elif is_bare(layer) and any(changes.get(f'{side}_{k}') is not None for k in ('tape', 'tape_lot')):
            wrong.append(('tape', side))
    after = trim_build(after)
    lone = [side for side in BUILD_SIDES
            if changes.get(f'{side}_layer') is not None and f'{side}_layer' not in after]
    return after, wrong, lone


def _refuse_edits(wrong: Dict[Tuple[str, str], List[str]], form: Dict[str, Dict[str, Any]]) -> None:
    """Refuse an edit some of the samples can't take, naming them."""
    for (what, side), names in wrong.items():
        who = ', '.join(names[:3]) + (f' and {len(names) - 3} more' if len(names) > 3 else '')
        options = [str(o.get('value')) for o in form[f'{side}_layer'].get('options') or []]
        if what == 'layer':
            raise ValueError(f"Choose the {side}'s layer, {' or '.join(options)}: none is stored for {who}.")
        bare = next(o for o in options if is_bare(o))
        raise ValueError(f"No catalyst tape goes with a {bare}, which the {side} of {who} is on: clear the tape, "
                         f"or choose the {side}'s layer too.")


def _build_rows(before: Dict[str, Any], after: Dict[str, Any]) -> List[Dict[str, Any]]:
    """What differs, in the table's order: [{key, from, to}], None for nothing."""
    return [{'key': k, 'from': before.get(k), 'to': after.get(k)}
            for k in BUILD_KEYS if before.get(k) != after.get(k)]


def _edit_time(record: Dict[str, Any]) -> str:
    """When an edit is dated: now, or a second past the latest time the record
    holds, so that it comes after everything it was made on."""
    now = deaths.now()
    last = max([str(j.get('timestamp') or '') for j in record_jobs(record)] + [e['at'] for e in build_edits(record)]
               + [''])
    if now > last:
        return now
    try:
        at = datetime.fromisoformat(last.replace('Z', '+00:00'))
    except ValueError:
        return last
    at = at.replace(tzinfo=at.tzinfo or timezone.utc).astimezone(timezone.utc) + timedelta(seconds=1)
    return at.isoformat(timespec='seconds').replace('+00:00', 'Z')


def _edit_token(todo: List[Dict[str, Any]]) -> str:
    """A fingerprint of what an edit would change: {field, from, to}, by sample."""
    items = sorted([p_['key'], p_['changes']] for p_ in todo)
    return hashlib.sha256(json.dumps(items, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@_locked_when_applied(lambda index, a: _names_for(index, a['keys']))
def set_build(keys: List[str], changes: Dict[str, Any], forms: Dict[str, List[Dict[str, Any]]],
              apply: bool = False, token: str = '') -> Dict[str, Any]:
    """Add to or edit what the given samples' cells were built from.

    `changes`: {field: value}, only the fields to change, '' to empty one; each
    sample keeps the rest of its own. One family at a time: a fuel cell's anode
    is on a GDL or GDE, an electrolyzer's on a PTL or PTE. `forms`: the
    Analysis forms (scripts.SCRIPT_PARAMS), whose cell-build fields these are.
    `token`: the preview's, to write only what it showed.

    Refused, with nothing written, when any of the samples can't take it: a
    side given something with no layer stored or chosen, a tape on a bare
    layer, a value its form wouldn't take, a fuel cell's cathode loading; and
    when what would change is no longer what the `token` stands for.

    Returns {samples: [{key, sample_name, changes: [{key, from, to}]}] for
    those that change, total, same: how many have it all already, lone: [{side,
    names, n}] of those whose layer isn't kept as nothing else is stored on its
    side, builds: {key: the build stored now}, token, applied}.
    The preview reads the index alone, whose entries carry each build: the
    views' copy, which every push and admin change drops, as the page asks at
    each change typed. Applied: also the backup taken first, any record that
    couldn't be written (`failed`), how many were (`saved`), and `index_error`
    when the records were written but the index couldn't be; saving again
    finishes it.
    """
    wanted = list(dict.fromkeys(str(k) for k in keys or [] if k))
    if not wanted:
        raise ValueError('Tick the samples to change.')
    index = jsonbin.fetch_index() if apply else viewstore.fetch_index()
    by_key = {_key(e): e for e in _entries(index)}
    unknown = [k for k in wanted if k not in by_key]
    if unknown:
        raise ValueError(f'no stored sample with key(s): {", ".join(unknown)}')
    entries = [by_key[k] for k in wanted]
    families = {_build_family(e) for e in entries}
    if len(families) > 1:
        raise ValueError('Fuel-cell and electrolyzer samples are built differently: change one kind at a time.')
    family = families.pop()
    form = _build_form(forms, family)
    given = _build_changes(changes, form, family)

    def plan(entry: Dict[str, Any], values: Dict[str, Any], wrong: Dict[Tuple[str, str], List[str]]) -> Dict[str, Any]:
        before = _own_build(values, family)
        after, why, lone = _edited(before, given, family)
        for w in why:
            wrong.setdefault(w, []).append(str(entry.get('sample_name') or ''))
        return {'key': _key(entry), 'sample_name': str(entry.get('sample_name') or ''),
                'changes': _build_rows(before, after), 'lone': lone}

    wrong: Dict[Tuple[str, str], List[str]] = {}
    plans = [plan(e, (e.get('build') or {}).get('values') or {}, wrong) for e in entries]
    _refuse_edits(wrong, form)
    todo = [p_ for p_ in plans if p_['changes']]
    lone = {side: [p_['sample_name'] for p_ in plans if side in p_['lone']] for side in BUILD_SIDES}
    out = {'samples': [{k: p_[k] for k in ('key', 'sample_name', 'changes')} for p_ in todo][:MAX_PREVIEW_ROWS],
           'total': len(todo), 'same': sum(1 for p_ in plans if not p_['changes'] and not p_['lone']),
           'lone': [{'side': side, 'names': names[:3], 'n': len(names)} for side, names in lone.items() if names],
           'builds': {_key(e): e.get('build') or None for e in entries}, 'token': _edit_token(todo),
           'applied': False}
    if not apply:
        return out
    if not given:
        raise ValueError('Nothing was changed.')
    if token and token != out['token']:
        # The next preview must not be the views' copy this one was made from.
        viewstore.forget_index()
        raise ValueError('The stored builds have changed since this was worked out, so nothing was saved. '
                         'Look at what would change now, then save again.')
    if not todo:
        return out

    # Decided on the records, as read under the locks, before any is written:
    # an entry can lag its record where an index write failed.
    records: Dict[str, Dict[str, Any]] = {}
    builds: Dict[str, Optional[Dict[str, Any]]] = {}
    write: List[str] = []
    wrong = {}
    for p_ in todo:
        entry = by_key[p_['key']]
        if not entry.get('bin_id'):
            raise ValueError(f'{p_["sample_name"]} has no stored record to change.')
        rec = jsonbin.fetch_detail_bin(entry['bin_id'], hydrate=False)
        now = plan(entry, sample_build(rec)[0], wrong)
        if now['changes']:
            # All that differs after it, so a tape that went with its layer too.
            rec['build_edits'] = union_build_edits(rec.get('build_edits'), [
                {'at': _edit_time(rec), 'set': {c['key']: c['to'] for c in now['changes']}}])
            write.append(p_['key'])
        records[p_['key']] = rec
        builds[p_['key']] = entry_build(rec)
    _refuse_edits(wrong, form)

    def with_builds(runs: List[Dict[str, Any]], of: Dict[str, Optional[Dict[str, Any]]]) -> List[Dict[str, Any]]:
        done = []
        for e in runs:
            if _key(e) in of:
                e = {k: v for k, v in e.items() if k != 'build'}
                if of[_key(e)]:
                    e['build'] = of[_key(e)]
            done.append(e)
        return done

    size = jsonbin.index_bytes(dict(index, runs=with_builds(_entries(index), builds)))
    if size > jsonbin.MAX_BODY_BYTES - INDEX_HEADROOM and size > jsonbin.index_bytes(index):
        raise ValueError(_index_too_large({'after': size, 'limit': jsonbin.MAX_BODY_BYTES}))

    out['backup'] = _snapshot([p_['key'] for p_ in todo])
    unread = out['backup'].get('unreadable') or []
    if unread:
        raise RuntimeError(f'{unread[0].get("sample_name", "")} could not be read for the backup '
                           f'({unread[0].get("error", "")}); nothing was changed')
    failed = []
    for k in write:
        try:
            jsonbin.update_detail_bin(by_key[k]['bin_id'], records[k], current_blocks=_blocks_of(records[k]))
        except Exception as exc:
            failed.append({'key': k, 'sample_name': by_key[k].get('sample_name', ''),
                           'error': f'{type(exc).__name__}: {exc}'[:240]})
            del builds[k]
    out['failed'] = failed
    if builds:
        try:
            _patch_index(lambda runs: with_builds(runs, builds))
        except Exception as exc:
            # The records hold the edit and the entries don't: nothing is lost,
            # and the same edit applied again finds the records done.
            out['index_error'] = f'{type(exc).__name__}: {exc}'[:240]
    out['applied'] = bool(builds)
    out['saved'] = len(builds)
    return out


# ─────────────────────────────────────────────────────────────────────
#  Claims ("This was mine", owners.py): only the admin takes one back
# ─────────────────────────────────────────────────────────────────────

def list_claims() -> Dict[str, Any]:
    """Every claim on a stored sample, newest first: {claims: [{key, sample_name, e, name, at}], people}."""
    index = jsonbin.fetch_index()
    people = index.get('people') if isinstance(index.get('people'), dict) else {}
    rows = []
    for e in _entries(index):
        for c in clean_claims(e.get('claims')):
            rows.append({'key': _key(e), 'sample_name': e.get('sample_name', ''), 'e': c['e'],
                         'name': str(people.get(c['e']) or ''), 'at': c['at']})
    rows.sort(key=lambda r: (r['sample_name'].lower(), r['e']))
    rows.sort(key=lambda r: r['at'], reverse=True)
    return {'claims': rows, 'total': len(rows)}


def _claim_items(items: Any) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            raise ValueError('Each claim is named by its sample and person.')
        k, who = str(it.get('key') or '').strip(), person_email(it.get('e'))
        if not k or not who:
            raise ValueError('Each claim is named by its sample and person.')
        if (k, who) not in out:
            out.append((k, who))
    if not out:
        raise ValueError('No claims were chosen.')
    return out


@_locked_when_applied(lambda index, a: _names_for(index, [k for k, _ in _claim_items(a['items'])]))
def remove_claims(items: List[Dict[str, Any]], apply: bool = False) -> Dict[str, Any]:
    """Take claims back: items [{key, e}], each a sample and the person whose claim goes.

    Written to each record, then to the index once, after the backup every apply takes. The samples themselves
    don't change.
    """
    pairs = _claim_items(items)
    index = jsonbin.fetch_index()
    by_key = {_key(e): e for e in _entries(index)}
    people = index.get('people') if isinstance(index.get('people'), dict) else {}
    rows, gone = [], {}
    for k, who in pairs:
        e = by_key.get(k)
        if e is None:
            raise ValueError(f'no stored sample with key {k}')
        if who not in {c['e'] for c in clean_claims(e.get('claims'))}:
            raise ValueError(f'{e.get("sample_name") or k} has no claim by {people.get(who) or who}')
        rows.append({'key': k, 'sample_name': e.get('sample_name', ''), 'e': who,
                     'name': str(people.get(who) or '')})
        gone.setdefault(k, set()).add(who)
    preview = {'removals': rows[:MAX_PREVIEW_ROWS], 'total': len(rows), 'applied': False}
    if not apply:
        return preview

    def kept(claims: Any, k: str) -> List[Dict[str, str]]:
        return [c for c in clean_claims(claims) if c['e'] not in gone[k]]

    preview['backup'] = _snapshot(sorted(gone))
    for k in sorted(gone):
        e = by_key[k]
        if not e.get('bin_id'):
            continue
        rec = jsonbin.fetch_detail_bin(e['bin_id'], hydrate=False)
        left = kept(rec.get('claims'), k)
        if left:
            rec['claims'] = left
        else:
            rec.pop('claims', None)
        jsonbin.update_detail_bin(e['bin_id'], rec, current_blocks=_blocks_of(rec))

    def change(runs):
        out = []
        for e in runs:
            k = _key(e)
            if k in gone:
                e = dict(e)
                left = kept(e.get('claims'), k)
                if left:
                    e['claims'] = left
                else:
                    e.pop('claims', None)
            out.append(e)
        return out
    _patch_index(change)
    preview['applied'] = True
    return preview


def find_stand_drift(keys: Optional[List[str]] = None) -> Dict[str, Any]:
    """Index entries whose stand is vaguer than the detail record's.

    The detail record keeps what was declared; before `better_stand` the index
    could be overwritten with the bare family derived from a file extension.
    Anything this reports was demoted rather than chosen, and the number is
    still there to put back.

    `keys` limits the check to those entries.
    """
    index = jsonbin.fetch_index()
    wanted = None if keys is None else set(keys)
    out = []
    for e in _entries(index):
        if wanted is not None and _key(e) not in wanted:
            continue
        idx_stand = str(e.get('stand') or '')
        try:
            rec = jsonbin.fetch_detail_bin(e.get('bin_id'), hydrate=False)
        except Exception:
            continue
        rec_stand = str(rec.get('stand') or '')
        if not rec_stand or rec_stand == idx_stand:
            continue
        # Only the demotion case: same family, the record names a number and
        # the index does not. A genuine disagreement is not this tool's call.
        if (stand_family(rec_stand) == stand_family(idx_stand)
                and stand_number(rec_stand) is not None
                and stand_number(idx_stand) is None):
            out.append({'key': _key(e), 'sample_name': e.get('sample_name', ''),
                        'index': idx_stand or None, 'record': rec_stand})
    return {'drifted': out, 'scanned': len(_entries(index))}


def repair_stands(apply: bool = False) -> Dict[str, Any]:
    """Put the numbered stand back on entries that were demoted."""
    found = find_stand_drift()
    preview = {'repairs': found['drifted'], 'scanned': found['scanned'],
               'applied': False}
    if not apply or not found['drifted']:
        return preview

    # Checked again once the samples are locked: a push or a stand change
    # since the scan above may have settled some of them already.
    with _samples_locked(r['sample_name'] for r in found['drifted']):
        again = find_stand_drift([r['key'] for r in found['drifted']])
        names = {r['sample_name'] for r in found['drifted']}
        repairs = [r for r in again['drifted'] if r['sample_name'] in names]
        preview['repairs'] = repairs
        if not repairs:
            return preview
        preview['backup'] = _snapshot([r['key'] for r in repairs])
        fix = {r['key']: r['record'] for r in repairs}
        _patch_index(lambda runs: [dict(e, stand=fix[_key(e)]) if _key(e) in fix
                                   else e for e in runs])
    preview['applied'] = True
    return preview


# ─────────────────────────────────────────────────────────────────────
#  Backup, delete, restore
# ─────────────────────────────────────────────────────────────────────

def build_backup(keys: Optional[List[str]] = None,
                 include_records: bool = True) -> Dict[str, Any]:
    """A restorable snapshot of the named samples.

    Carries the full detail records, not just index entries: an entry alone
    cannot bring a sample back, because its measurements live in the bin.

    A record that cannot be read is listed under `unreadable` rather than
    silently left out, so the file says what it does not hold.
    """
    index = jsonbin.fetch_index()
    entries = _entries(index)
    wanted = None if keys is None else set(keys)
    chosen = [e for e in entries if wanted is None or _key(e) in wanted]
    payload = {
        'kind': 'analysis-portal-backup',
        'version': 1,
        'written': _now(),
        'index': index,
        'removed': chosen,
        'purged': [],
    }
    if include_records:
        for e in chosen:
            try:
                # Whole, as far as it can be read: a characterization bin that
                # cannot be is named in the record ('sidecars_missing'), so
                # the backup holds everything else rather than nothing.
                payload['purged'].append(
                    {'bin_id': e.get('bin_id'),
                     'record': jsonbin.fetch_detail_bin(e.get('bin_id'), strict=False)})
            except Exception as exc:
                payload.setdefault('unreadable', []).append(
                    {'bin_id': e.get('bin_id'),
                     'sample_name': e.get('sample_name', ''),
                     'error': f'{type(exc).__name__}: {exc}'[:200]})
    return payload


@_locked_when_applied(lambda index, a: _names_for(index, a['keys']))
def delete_samples(keys: List[str], purge: bool = False,
                   apply: bool = False) -> Dict[str, Any]:
    """Remove samples from the index, and optionally destroy their data.

    Unlisting is reversible from a backup; purging is not, because JSONBin has
    no undelete. They are separate arguments so that destroying data is never
    a side effect of hiding it.
    """
    index = jsonbin.fetch_index()
    by_key = {_key(e): e for e in _entries(index)}
    unknown = [k for k in keys if k not in by_key]
    if unknown:
        # A key that matches nothing is far likelier to be a stale list than a
        # sample that has already gone, and acting on the rest would remove
        # things nobody checked.
        raise ValueError(f'no stored sample with key(s): {", ".join(unknown)}')

    chosen = [by_key[k] for k in keys]
    preview = {
        'samples': [{'key': _key(e), 'sample_name': e.get('sample_name', ''),
                     'run_date': e.get('run_date') or '',
                     'stand': e.get('stand') or '',
                     'bin_id': e.get('bin_id')} for e in chosen],
        'bins': [e.get('bin_id') for e in chosen if e.get('bin_id')],
        'purge': bool(purge), 'applied': False,
    }
    if not apply:
        return preview

    # Taken before anything is removed, purge or not: an unlist is reversible
    # only if something recorded what was there.
    preview['backup'] = _snapshot(keys)
    if purge:
        # A purge cannot be undone: it goes ahead only when the backup holds
        # every record it destroys, with all its plot data. An unlist needs
        # neither, since the bins stay.
        # An entry with no bin has nothing to destroy, and is passed over below.
        short = [u.get('bin_id') for u in preview['backup'].get('unreadable') or [] if u.get('bin_id')] + [
            p_.get('bin_id') for p_ in preview['backup'].get('purged') or []
            if (p_.get('record') or {}).get('sidecars_missing')]
        if short:
            raise RuntimeError(f'the backup could not read all of bin(s) {", ".join(map(str, short))} '
                               f'(or their plot data), which a purge would destroy; nothing was changed. '
                               f'Try again, or remove them without purging.')

    drop = set(keys)
    _patch_index(lambda runs: [e for e in runs if _key(e) not in drop],
                 drop_marks_for=drop)

    deleted, failed = 0, []
    if purge:
        for e in chosen:
            bid = e.get('bin_id')
            if not bid:
                continue
            try:
                jsonbin.delete_detail_bin(bid)
                deleted += 1
            except Exception as exc:
                failed.append({'bin_id': bid, 'error': str(exc)[:120]})
    preview['deleted_bins'] = deleted
    preview['failed'] = failed
    preview['applied'] = True
    return preview


def _bin_exists(bin_id: Any) -> bool:
    """Whether a detail bin is still stored."""
    if not bin_id:
        return False
    try:
        jsonbin.fetch_detail_bin(str(bin_id), hydrate=False)
        return True
    except Exception:
        return False


def inspect_backup(payload: Dict[str, Any]) -> Dict[str, Any]:
    """What a backup file contains, and what restoring each sample would do.

    Rejects anything that is not a backup this portal wrote. Restore is the one
    path that takes a document from a person rather than from an analysis, so
    a malformed record would be written into the store and read back by every
    other view.
    """
    if not isinstance(payload, dict):
        raise ValueError('that file is not a backup')
    if payload.get('kind') not in (None, 'analysis-portal-backup'):
        raise ValueError('that file is not an analysis portal backup')
    removed = payload.get('removed')
    if not isinstance(removed, list) or not removed:
        raise ValueError('that backup lists no samples to restore')

    records = {str(p.get('bin_id')): p.get('record')
               for p in (payload.get('purged') or [])
               if isinstance(p, dict)}

    index = jsonbin.fetch_index()
    live_keys = {_key(e) for e in _entries(index)}
    live_names = {e.get('sample_name') for e in _entries(index)}
    live_bins = {e.get('bin_id') for e in _entries(index)}

    items = []
    for e in removed:
        if not isinstance(e, dict) or not e.get('sample_name'):
            continue
        k, name, bin_id = _key(e), e.get('sample_name'), e.get('bin_id')
        rec = records.get(str(bin_id))
        if k in live_keys or bin_id in live_bins:
            state, action = 'present', 'nothing to do'
        elif _bin_exists(bin_id):
            # The bin outliving its index entry is what an unlist leaves
            # behind. Asked rather than inferred from the backup's contents:
            # a backup always carries the records, and the bin may have been
            # destroyed by something else since it was written.
            state, action = 'unlisted', 'index it; its bin was never destroyed'
        elif rec:
            state, action = 'purged', 'rebuild the bin, then index it'
        else:
            state, action = 'lost', 'nothing to restore from — no saved record'
        # A name that exists again is the rename collision by another route.
        blocked = (state != 'present' and name in live_names)
        items.append({
            'key': k, 'sample_name': name,
            'run_date': e.get('run_date') or '',
            'stand': e.get('stand') or '',
            'bin_id': bin_id, 'state': state, 'action': action,
            'has_record': bool(rec),
            'blocked': blocked,
            'blocked_reason': (
                'a different sample is stored under that name now; restoring '
                'would make two cells share an identity' if blocked else None),
        })
    return {'written': payload.get('written'), 'items': items,
            'index_snapshot_entries': len(_entries(payload.get('index') or {}))}


@_locked_when_applied(lambda index, a: {str(n or '') for n in a['names'] or []})
def restore_backup(payload: Dict[str, Any], names: List[str],
                   apply: bool = False) -> Dict[str, Any]:
    """Put the named samples back, merging into the current index.

    Never applies the file's index snapshot as a whole: it is the index as it
    stood when the backup was written, and writing it back would revert every
    analysis pushed since, including other people's.
    """
    info = inspect_backup(payload)
    want = set(names or [])
    chosen = [i for i in info['items'] if i['sample_name'] in want]
    if not chosen:
        raise ValueError('none of those samples are in this backup')
    blocked = [i for i in chosen if i['blocked']]
    if blocked:
        raise ValueError(
            'cannot restore ' +
            ', '.join(i['sample_name'] for i in blocked[:4]) +
            ': a different sample is stored under that name now')

    lost = [i for i in chosen if i['state'] == 'lost']
    if lost:
        raise ValueError(
            'cannot restore ' + ', '.join(i['sample_name'] for i in lost[:4]) +
            ': the bin is gone and this backup holds no saved record for it')
    todo = [i for i in chosen if i['state'] not in ('present', 'lost')]
    preview = {'restoring': todo, 'skipped': [i for i in chosen
                                              if i['state'] == 'present'],
               'applied': False}
    if not apply:
        return preview

    # Restore adds rather than removes, but it still rewrites the index, and a
    # snapshot of what was there costs one read.
    preview['backup'] = _snapshot([])

    records = {str(p.get('bin_id')): p.get('record')
               for p in (payload.get('purged') or []) if isinstance(p, dict)}
    entries = {str(_key(e)): e for e in (payload.get('removed') or [])}

    written, restored = [], []
    for item in todo:
        entry = dict(entries.get(item['key']) or {})
        if item['state'] == 'purged':
            rec = records.get(str(item['bin_id']))
            if not rec:
                continue
            # JSONBin will not resurrect a deleted bin, so the record is
            # written as a new one and the entry repointed. The old bin_id in
            # the backup is a label, not an address.
            new_bin = jsonbin.create_detail_bin(
                rec, name=f"{item['sample_name']}-restored")
            entry = build_index_entry(rec, new_bin)
            item['new_bin_id'] = new_bin
        restored.append(entry)
        written.append(item)

    def change(runs):
        for entry in restored:
            runs = [e for e in runs if _key(e) != _key(entry)] + [entry]
        return runs
    _patch_index(change)
    preview['applied'] = True
    preview['restoring'] = written
    return preview


# ─────────────────────────────────────────────────────────────────────
#  Electrolyzer entries
# ─────────────────────────────────────────────────────────────────────
#
# Electrolyzer runs pushed under earlier rules are stored in shapes the views
# cannot read: between Aug 4 and the registry, one bucket per plot type with no
# cell and no values; before that, the right buckets but fit-derived values in
# the index, the EIS unit split five ways by a misread setpoint, and a stand
# guessed from .csv files. Everything needed to file them properly is in what
# each run stored — every plot keeps its type and the cell its script declared
# — so they are rebuilt from the records, not re-analysed: the record by
# record.normalise_electrolyzer, exactly as a push merging into it would, and
# the entry's electrolyzer units from the record.

ELECTROLYZER_SCRIPTS = tuple(registry.FAMILIES['elx']['scripts'])

# Runs from before the pol-curve script named its plot types elx_* (Jul 27,
# until 16:15; record.PRE_ELX_TYPES) are filed as fuel-cell pol curves and EIS,
# and nothing in them says which cell they were on or holds a summary to take
# values from. They are reported and left as stored; re-running is the fix.

_CELL_IN_UPLOAD = re.compile(r'(?:^|[\\/])1_([A-Za-z0-9]+)_[^\\/]*$')

_BACKUP_ABOUT = (
    'Taken before an electrolyzer rebuild: the index, and every entry and '
    'record the rebuild replaced, as they were. Restore puts back samples that '
    'are missing; it does not undo a rebuild, which rewrites samples in place. '
    'To undo one, write these records and entries back.')


def _elx_unit(analysis: Any) -> bool:
    """An index unit of an electrolyzer analysis, under any name it has been
    stored with — 'elx_model_fit' is the pol curve's."""
    return registry.family(plot_bucket(str(analysis or ''))) == 'elx'


def _stepped(analysis: Any) -> bool:
    """An electrolyzer analysis whose units are cells."""
    a = registry.ANALYSES.get(str(analysis or '')) or {}
    return a.get('family') == 'elx' and not a.get('stepless')


def _may_be_electrolyzer(entry: Dict[str, Any]) -> bool:
    """Whether an entry may hold electrolyzer runs, from the index alone, so a
    scan reads only those records."""
    return (entry.get('script') in ELECTROLYZER_SCRIPTS
            or any(_elx_unit(u.get('Analysis')) for u in entry.get('Data') or []))


def _canon(units: List[Dict[str, Any]]) -> List[str]:
    """Units as an order-free, comparable list."""
    return sorted(json.dumps(u, sort_keys=True) for u in units)


def _unit_view(u: Dict[str, Any]) -> Dict[str, Any]:
    return {'analysis': u.get('Analysis', ''), 'step': u.get('step', ''),
            'values': dict(u.get('key_values') or {})}


def _plan_one(entry: Dict[str, Any], record: Dict[str, Any]) -> Dict[str, Any]:
    """What rebuilding one entry does, from its entry and record. Writes nothing.

    The record is normalised as a push would. The entry's electrolyzer units
    are rebuilt from the normalised record; of the rest it keeps every unit
    whose plots are still in the record, exactly as stored — even where the
    current rules would build it differently, which is not this operation's
    business — and drops the others, as a push merging into it would: the
    catalyst-layer plots the old rules put in the fuel-cell 'CLR' bucket are
    re-filed under EIS, and an older merge could leave a unit behind. Its
    stand goes if it was only ever guessed (record.guesses_stand).

    A record re-filed past the transport limit is left as it is, entry and
    all, and reported: fitting it would mean dropping plot data, which this
    operation never does.
    """
    bin_id = entry.get('bin_id')
    fixed = normalise_electrolyzer(record)
    built = build_index_entry(fixed, bin_id)
    now = touched_units(fixed)

    def gone(u):
        return (u.get('Analysis', ''), u.get('step', '')) not in now

    old_data = list(entry.get('Data') or [])
    kept = [u for u in old_data if not _elx_unit(u.get('Analysis')) and not gone(u)]
    data = kept + [u for u in built['Data'] if _elx_unit(u['Analysis'])]
    new_entry = dict(entry)
    # Unchanged but for their order is unchanged: an entry already rebuilt, or
    # written by a push under the current rules, is not rewritten to reorder it.
    new_entry['Data'] = old_data if _canon(data) == _canon(old_data) else data
    if not fixed.get('stand') and not guesses_stand(fixed):
        new_entry.pop('stand', None)

    record_changed = fixed is not record
    body_bytes = (len(json.dumps(fixed, ensure_ascii=False).encode())
                  if record_changed else None)

    # What the operator should see before applying.
    before = [u for u in old_data if _elx_unit(u.get('Analysis')) or gone(u)]
    after = [u for u in new_entry['Data'] if _elx_unit(u.get('Analysis'))]

    def names(units):
        return {(plot_bucket(u.get('Analysis', '')), n)
                for u in units for n in (u.get('key_values') or {})}
    gained = sorted(names(after) - names(before))
    lost = sorted(names(before) - names(after))

    sidecars = decode_sidecars(fixed)
    cells = old_electrolyzer_cells(record)
    no_cell = [] if len(cells) == 1 else sorted(
        n for b, plots in (fixed.get('metrics') or {}).items() if _stepped(b)
        for n, e in plots.items()
        if not (e.get('conditions') or {}).get('step') and n not in sidecars)

    # Old rows the rules could give no cell, that no unit takes values from.
    summary = fixed.get('summary')
    rows = summary if isinstance(summary, list) else ([summary] if summary else [])
    unused = sum(1 for i in unplaced_rows(fixed)
                 if _stepped(rows[i].get('Analysis')) and 'step' not in rows[i])

    pre_elx = sorted(n for n, sc in sidecars.items()
                     if isinstance(sc, dict) and sc.get('plot_type') in PRE_ELX_TYPES)

    # Under the old rules every cell's plots had the same names, so a second
    # cell pushed under the sample replaced the first's. Nothing stored says
    # which cells were run, but the uploads say which were in the folder: in
    # a record pushed more than once under those rules, a cell they name that
    # has no plots may be one that was overwritten. Only a hint — a folder can
    # hold cells nobody analysed under this sample.
    stored_cells = {u.get('step', '') for u in after if _stepped(u.get('Analysis'))}
    upload_cells = sorted({m.group(1).lower() for f in record.get('input_files') or []
                           for m in [_CELL_IN_UPLOAD.search(str(f))] if m})
    runs = max(len(record.get('jobs') or []), int(entry.get('n_jobs') or 1))
    maybe_lost = (sorted(set(upload_cells) - stored_cells)
                  if runs > 1 and cells and stored_cells - {''} else [])

    too_large = bool(body_bytes and body_bytes > jsonbin.MAX_BODY_BYTES)
    status = ('too_large' if too_large
              else 'rebuild' if record_changed or new_entry != entry
              else 'old' if pre_elx else 'current')
    report = {
        'key': _key(entry), 'sample_name': entry.get('sample_name', ''),
        'bin_id': bin_id,
        'units_before': [_unit_view(u) for u in before],
        'units_after': [_unit_view(u) for u in after],
        'gained': [{'analysis': a, 'name': n} for a, n in gained],
        'removed': [{'analysis': a, 'name': n,
                     'detail_only': not ((registry.metric(a, n) or {}).get('index', True))}
                    for a, n in lost],
        'stand_cleared': (entry.get('stand')
                          if entry.get('stand') and 'stand' not in new_entry else None),
        'rows_collapsed': (len(record['summary']) if isinstance(record.get('summary'), list)
                           else int(bool(record.get('summary')))) - len(rows),
        'rows_unattributed': unused,
        'plots_without_cell': no_cell[:MAX_PREVIEW_ROWS],
        'old_cells': sorted(cells),
        'upload_cells': upload_cells,
        'cells_missing': maybe_lost,
        'pre_elx_plots': len(pre_elx),
        'record_changed': record_changed, 'entry_changed': new_entry != entry,
        'body_bytes': body_bytes,
    }
    return {'status': status, 'entry': entry, 'record': record, 'fixed': fixed,
            'new_entry': new_entry, 'report': report}


def _record_hash(record: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False)
                          .encode()).hexdigest()


def _plan_all(index: Dict[str, Any],
              entries: List[Dict[str, Any]],
              plan: Optional[Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]]] = None,
              hydrate: bool = True, keep_records: bool = True) -> List[Dict[str, Any]]:
    """`plan` (_plan_one, the electrolyzer rebuild's) for each of `entries`,
    reading its record, with its characterizations' plot data (`hydrate`) or
    without, as the fuel-cell rebuild reads one. One that cannot be read or
    rebuilt — or whose bin another index entry also points at, which the index
    patch could not tell apart — is reported rather than stopping the rest.

    Each plan says whether it rewrites its record (`rewrite`) and carries a
    fingerprint of the record as read (`record_hash`, for the token). Its
    records are kept only where needed: a plan that writes nothing keeps
    none, and with `keep_records` False (the fuel-cell rebuild, whose backup
    reads the records it rewrites again) neither does one that only rebuilds
    the entry — on the first run, nearly every sample with a break-in."""
    plan = plan or _plan_one
    shared = {k for k, n in Counter(_key(e) for e in _entries(index)).items() if n > 1}
    plans = []
    for e in entries:
        head = {'key': _key(e), 'sample_name': e.get('sample_name', ''),
                'bin_id': e.get('bin_id')}
        try:
            if not e.get('bin_id'):
                raise ValueError('the entry names no detail bin')
            if _key(e) in shared:
                raise ValueError('another index entry points at the same bin; '
                                 'merge them under Duplicates first')
            rec = (jsonbin.fetch_detail_bin(e['bin_id']) if hydrate
                   else jsonbin.fetch_detail_bin(e['bin_id'], hydrate=False))
        except Exception as exc:
            plans.append({'status': 'unreadable', 'entry': e, 'report': dict(
                head, error=f'{exc}' if isinstance(exc, ValueError) else
                f'could not read the record ({type(exc).__name__}: {exc})'[:240])})
            continue
        try:
            p = plan(e, rec)
        except Exception as exc:
            plans.append({'status': 'unreadable', 'entry': e, 'report': dict(
                head, error=f'could not rebuild it ({type(exc).__name__}: {exc})'[:240])})
            continue
        p = dict(p, rewrite=p['status'] == 'rebuild' and p['fixed'] is not p['record'],
                 record_hash=_record_hash(rec))
        if p['status'] != 'rebuild' or not (p['rewrite'] or keep_records):
            p.update(record=None, fixed=None)
        plans.append(p)
    return plans


def _plan_token(todo: List[Dict[str, Any]]) -> str:
    """A fingerprint of exactly what a rebuild would replace: each entry and
    record as read. Apply goes ahead only if it reads the same again."""
    items = sorted([_key(p['entry']), p['entry'], p['record_hash']] for p in todo)
    return hashlib.sha256(json.dumps(items, sort_keys=True, ensure_ascii=False)
                          .encode()).hexdigest()


def _index_size(index: Dict[str, Any], plans: List[Dict[str, Any]]) -> Dict[str, int]:
    """The index's body now and once these plans' entries are rebuilt, beside
    the most the store takes in one write: every push and admin change sends
    the whole index, and a rebuild only adds to it."""
    replace = {_key(p['entry']): p['new_entry'] for p in plans if p['status'] == 'rebuild'}
    after = dict(index, runs=[replace.get(_key(e), e) for e in _entries(index)])
    return {'now': jsonbin.index_bytes(index), 'after': jsonbin.index_bytes(after),
            'limit': jsonbin.MAX_BODY_BYTES,
            'room': jsonbin.MAX_BODY_BYTES - INDEX_HEADROOM,
            'warn': int(jsonbin.INDEX_WARN_SHARE * jsonbin.MAX_BODY_BYTES)}


# What the rebuild leaves of the limit for a push that lands while it writes
# (each sends the whole index, one entry larger): a rebuild that filled the
# index to the brim could see its own index write refused after its records.
INDEX_HEADROOM = 8_000


def _index_too_large(size: Dict[str, int]) -> str:
    return (f'The index would grow to {size["after"]:,} B, within {INDEX_HEADROOM:,} B of the '
            f'{size["limit"]:,} B the store takes in one write, which a push needs room in, so '
            f'nothing was written.')


def _rebuild_report(plans: List[Dict[str, Any]], kind: str = 'elx') -> Dict[str, Any]:
    by = lambda s: [p['report'] for p in plans if p['status'] == s]   # noqa: E731
    todo = by('rebuild')
    out = {
        'entries': todo[:MAX_PREVIEW_ROWS],
        'total': len(todo),
        'current': len(by('current')),
        'left_as_stored': [{'key': r['key'], 'sample_name': r['sample_name'],
                            'plots': r['pre_elx_plots']} for r in by('old')][:MAX_PREVIEW_ROWS],
        'too_large': [{'key': r['key'], 'sample_name': r['sample_name'],
                       'body_bytes': r['body_bytes']} for r in by('too_large')][:MAX_PREVIEW_ROWS],
        'unreadable': by('unreadable')[:MAX_PREVIEW_ROWS],
        'scanned': len(plans),
        'applied': False,
    }
    if kind == 'fc':
        out['left_for_electrolyzer'] = [
            {'key': r['key'], 'sample_name': r['sample_name'], 'electrolyzer': r['electrolyzer']}
            for r in by('electrolyzer')][:MAX_PREVIEW_ROWS]
    return out


def rebuild_electrolyzer(apply: bool = False, prepare: bool = False,
                         keys: Optional[List[str]] = None,
                         token: str = '') -> Dict[str, Any]:
    """Rebuild every electrolyzer entry stored under earlier rules.

    Three calls, which read everything they report and differ in what comes
    back:

      preview          each entry that would change: its electrolyzer units
                       before and after, the values that reach the index and
                       the ones that leave it, the stand that was only
                       guessed, and what could not be given a cell. Writes
                       nothing.
      prepare=True     the same, plus a backup of every entry and record the
                       rebuild would replace and the index, the `keys` of
                       those entries, and a `token` for exactly that state.
                       Still writes nothing.
      apply=True       with that prepare's keys and token: holds those
                       samples' locks, reads them again, and writes only if
                       they are still exactly what the backup holds —
                       otherwise nothing, and the caller scans again.

    So the backup is in the operator's hands before anything is written,
    and what is written is precisely what it holds the originals of. Apply
    writes each changed record, then the index once; a record that fails to
    write leaves its entry as it was. Running it again changes nothing that is
    current, so a run cut short is finished by running it again.
    """
    return _rebuild('elx', apply, prepare, keys, token)


def _rebuild(kind: str, apply: bool, prepare: bool, keys: Optional[List[str]],
             token: str) -> Dict[str, Any]:
    """A rebuild's preview, prepare or apply (rebuild_electrolyzer,
    rebuild_fuel_cell): which entries it scans, how it plans one and reads its
    record, and what its backup says, by `kind`."""
    if apply:
        return _rebuild_apply(list(keys or []), str(token or ''), kind)
    how = _REBUILDS[kind]
    index = jsonbin.fetch_index()
    plans = _plan_all(index, [e for e in _entries(index) if how['may'](e)], how['plan'],
                      how['hydrate'], keep_records=how['hydrate'])
    out = _rebuild_report(plans, kind)
    if how['sized']:
        out['index_bytes'] = size = _index_size(index, plans)
        if prepare and size['after'] > size['room']:
            raise ValueError(_index_too_large(size))
    if prepare:
        todo = [p for p in plans if p['status'] == 'rebuild']
        out['keys'] = [_key(p['entry']) for p in todo]
        out['token'] = _plan_token(todo)
        if how['hydrate']:
            purged = [{'bin_id': p['entry'].get('bin_id'), 'record': p['record']} for p in todo]
        else:
            # Read without its characterizations' plot data, a record the
            # rebuild rewrites is saved with it, so a restore of it is whole —
            # or not at all: one it leaves as it is is not needed to undo it.
            purged = []
            for p in (p for p in todo if p['rewrite']):
                try:
                    whole = jsonbin.fetch_detail_bin(p['entry']['bin_id'])
                except Exception as exc:
                    raise ValueError(
                        f'{p["entry"].get("sample_name", "")}: its plot data could not all be '
                        f'read for the backup ({type(exc).__name__}: {exc}'[:300]
                        + '), so nothing was written. Try again.') from exc
                purged.append({'bin_id': p['entry'].get('bin_id'), 'record': whole})
        out['backup'] = {
            'kind': 'analysis-portal-backup', 'version': 1, 'written': _now(),
            'about': how['about'], 'index': index,
            'removed': [p['entry'] for p in todo],
            'purged': purged,
        }
    return out


def _rebuild_apply(keys: List[str], token: str, kind: str = 'elx') -> Dict[str, Any]:
    if not keys or not token:
        raise ValueError('prepare the rebuild first: its backup has to be taken '
                         'before anything is written')
    how = _REBUILDS[kind]
    plan, hydrate = how['plan'], how['hydrate']
    with _samples_locked(_names_for(jsonbin.fetch_index(), keys)):
        # Read again under the locks. A sample changed since the backup — a
        # push, a rename, another admin change — changes the token, and then
        # nothing is written: the backup no longer holds what would be
        # replaced. Only the prepared entries are read and written.
        index = jsonbin.fetch_index()
        want = set(keys)
        plans = _plan_all(index, [e for e in _entries(index) if _key(e) in want], plan, hydrate,
                          keep_records=hydrate)
        unread = [p['report'] for p in plans if p['status'] == 'unreadable']
        if unread:
            raise ValueError(f'{unread[0]["sample_name"]}: {unread[0]["error"]} — so nothing '
                             f'was written. Scan again.')
        todo = [p for p in plans if p['status'] == 'rebuild']
        if (sorted(_key(p['entry']) for p in todo) != sorted(want)
                or _plan_token(todo) != token):
            raise ValueError('The store changed after the backup was taken, so '
                             'nothing was written. Scan again.')
        out = _rebuild_report(plans, kind)
        if how['sized']:
            # Checked before any record is written: a record re-filed under an
            # index that cannot be written would describe plots its entry
            # files under other steps until the index could be.
            out['index_bytes'] = size = _index_size(index, plans)
            if size['after'] > size['room']:
                raise ValueError(_index_too_large(size))
        done, failed = [], []
        for p in todo:
            if p['rewrite']:
                try:
                    if hydrate:
                        jsonbin.update_detail_bin(p['entry']['bin_id'], p['fixed'])
                    else:
                        # Read without its characterizations' plot data: their
                        # bins, as just read under the lock, are kept as listed.
                        jsonbin.update_detail_bin(p['entry']['bin_id'], p['fixed'],
                                                  current_blocks=_blocks_of(p['record']))
                except Exception as exc:
                    failed.append({'key': _key(p['entry']),
                                   'sample_name': p['entry'].get('sample_name', ''),
                                   'error': f'{type(exc).__name__}: {exc}'[:240]})
                    continue
            done.append(p)
        out['failed'] = failed
        out['rebuilt'] = len(done)
        replace = {_key(p['entry']): p['new_entry'] for p in done}
        if replace:
            try:
                _patch_index(lambda runs: [replace.get(_key(e), e) for e in runs])
            except Exception as exc:
                # The records are rewritten and the entries are not. Nothing
                # is lost — a rewritten record is the old one re-filed — and
                # the next run rebuilds the entries from it.
                rewritten = sum(1 for p in done if p['rewrite'])
                out['error'] = (f'{rewritten} record(s) were rewritten but the '
                                f'index could not be ({type(exc).__name__}: {exc}). '
                                f'Scan and rebuild again to finish.' if rewritten else
                                f'The index could not be written ({type(exc).__name__}: '
                                f'{exc}), so nothing was rebuilt. Scan and rebuild again.')
                return out
        out['applied'] = bool(done)
    return out


# ─────────────────────────────────────────────────────────────────────
#  Fuel-cell rebuild (December 2026)
# ─────────────────────────────────────────────────────────────────────
#
# A fuel-cell sample's index entry is built from its record by the rules in
# force when it was last pushed. Values the rules have learned to read since
# stay out of the index until the sample is analysed again: a break-in's
# j_max, V @ j_max and Duration, registered December 17, 2026. So does a
# record stored before December 9 under a name with a step-shaped token
# (261210_CT9_Q4_BOL), which still files its plots under that step
# (record.normalise_steps). This rebuilds each fuel-cell entry as a push
# would, without analysing anything: the record brought to the current rules
# (rewritten only where that changes it) and the entry's fuel-cell units
# built from it. The rest of the entry stays: who ran it and when, its stand,
# claims and deaths, and its electrolyzer units, which are the electrolyzer
# rebuild's.

_FC_BACKUP_ABOUT = (
    'Taken before a fuel-cell rebuild: the index, every entry the rebuild '
    'replaced, and every record it rewrote, with its plot data, as they were. '
    'A record it left as it was is not in it: for a copy of the whole store, '
    'use Backup. Restore puts back samples that are missing; it does not undo '
    'a rebuild, which rewrites samples in place. To undo one, write these '
    'records and entries back.')


def _may_be_fuel_cell(entry: Dict[str, Any]) -> bool:
    """Whether an entry may hold fuel-cell runs, from the index alone: any
    script not an electrolyzer one, or any fuel-cell unit."""
    return (entry.get('script') not in ELECTROLYZER_SCRIPTS
            or any(not _elx_unit(u.get('Analysis')) for u in entry.get('Data') or []))


def _holds_electrolyzer(entry: Dict[str, Any], record: Dict[str, Any]) -> bool:
    """Whether a sample holds electrolyzer runs: by a script that stored it, a
    bucket or unit of theirs, or a plot type they had before they had buckets
    of their own (filed, then, in fuel-cell ones)."""
    scripts = {entry.get('script'), record.get('script')} | {
        j.get('script') for j in record.get('jobs') or [] if isinstance(j, dict)}
    return bool(scripts & set(ELECTROLYZER_SCRIPTS)
                or any(registry.family(plot_bucket(b)) == 'elx'
                       for b in record.get('metrics') or {})
                or any(_elx_unit(u.get('Analysis')) for u in entry.get('Data') or [])
                or any(isinstance(sc, dict) and sc.get('plot_type') in PRE_ELX_TYPES
                       for sc in decode_sidecars(record).values()))


def _plan_fc_one(entry: Dict[str, Any], record: Dict[str, Any]) -> Dict[str, Any]:
    """What rebuilding one fuel-cell entry does, from its entry and its record
    as read without its characterizations' plot data. Writes nothing.

    The record's fuel-cell plots are read as a push reads a stored one
    (normalise_steps). The entry's units are then as a push leaves them
    (record.merged_entry_units): the entry's own where the record builds none
    of that (Analysis, step), then those built from the record, and none whose
    plots it no longer files. Everything else the entry holds is kept.

    A sample holding electrolyzer runs is left as it is, and listed, until
    the electrolyzer rebuild finds nothing to change in it: the old rules
    filed electrolyzer plots in fuel-cell buckets ('CLR', and before their own
    existed, 'polcurve' and 'eis'), which only that rebuild tells apart. A
    record re-filed past the transport limit is left as it is, entry and all,
    and reported.
    """
    bin_id = entry.get('bin_id')
    elx = _plan_one(entry, record)['status'] if _holds_electrolyzer(entry, record) else 'current'
    if elx != 'current':
        return {'status': 'electrolyzer', 'entry': entry, 'record': record, 'fixed': record,
                'new_entry': entry, 'report': {'key': _key(entry),
                                               'sample_name': entry.get('sample_name', ''),
                                               'bin_id': bin_id, 'electrolyzer': elx}}
    fixed = normalise_steps(record)
    built = build_index_entry(fixed, bin_id).get('Data') or []
    have = {(u.get('Analysis', ''), u.get('step', '')) for u in built}
    filed = touched_units(fixed)
    old_data = list(entry.get('Data') or [])
    # In a push's order (record.merged_entry_units): the units it does not
    # build, then those it builds, each kept only while the record files its
    # plots. The electrolyzer units it builds are the stored ones — else the
    # sample was left above — and are kept wherever they are filed, as the
    # electrolyzer rebuild keeps them.
    data = [u for u in [u for u in old_data
                        if (u.get('Analysis', ''), u.get('step', '')) not in have] + built
            if _elx_unit(u.get('Analysis'))
            or (u.get('Analysis', ''), u.get('step', '')) in filed]
    new_entry = dict(entry)
    # Unchanged but for their order is unchanged: an entry pushed under the
    # current rules is not rewritten to reorder it, nor given an empty list.
    if _canon(data) != _canon(old_data):
        new_entry['Data'] = data

    record_changed = fixed is not record
    body_bytes = (len(json.dumps(fixed, ensure_ascii=False).encode())
                  if record_changed else None)

    # What the operator should see: the fuel-cell units that change, the
    # values that reach the index and the ones that leave it, and how many
    # plots are filed under another step or conditions.
    fc = lambda units: [u for u in units if not _elx_unit(u.get('Analysis'))]   # noqa: E731
    was, now = fc(old_data), fc(new_entry.get('Data') or [])
    was_c, now_c = set(_canon(was)), set(_canon(now))
    before = [u for u in was if json.dumps(u, sort_keys=True) not in now_c]
    after = [u for u in now if json.dumps(u, sort_keys=True) not in was_c]

    def names(units):
        return {(plot_bucket(u.get('Analysis', '')), n)
                for u in units for n in (u.get('key_values') or {})}

    def order(an):
        # As the registry lists an analysis's values: j_max, V @ j_max, Duration.
        listed = [m['name'] for m in registry.METRICS.get(an[0]) or []]
        return (an[0], listed.index(an[1]) if an[1] in listed else len(listed), an[1])
    gained = sorted(names(now) - names(was), key=order)
    lost = sorted(names(was) - names(now), key=order)
    refiled = 0 if not record_changed else sum(
        1 for b, plots in (fixed.get('metrics') or {}).items() if isinstance(plots, dict)
        for n, m in plots.items()
        if isinstance(m, dict) and m.get('conditions') != (
            ((record.get('metrics') or {}).get(b) or {}).get(n) or {}).get('conditions'))

    too_large = bool(body_bytes and body_bytes > jsonbin.MAX_BODY_BYTES)
    status = ('too_large' if too_large
              else 'rebuild' if record_changed or new_entry != entry
              else 'current')
    report = {
        'key': _key(entry), 'sample_name': entry.get('sample_name', ''),
        'bin_id': bin_id,
        'units_before': [_unit_view(u) for u in before],
        'units_after': [_unit_view(u) for u in after],
        'gained': [{'analysis': a, 'name': n} for a, n in gained],
        'removed': [{'analysis': a, 'name': n,
                     'detail_only': not ((registry.metric(a, n) or {}).get('index', True))}
                    for a, n in lost],
        'plots_refiled': refiled,
        'record_changed': record_changed, 'entry_changed': new_entry != entry,
        'body_bytes': body_bytes,
    }
    return {'status': status, 'entry': entry, 'record': record, 'fixed': fixed,
            'new_entry': new_entry, 'report': report}


# Each rebuild: the entries it scans, how it plans one, whether it reads a
# record's characterizations' plot data, what its backup says, and whether it
# measures the index it would write first (the fuel-cell rebuild touches most
# of the store; the electrolyzer rebuild is as it was).
_REBUILDS = {
    'elx': {'may': _may_be_electrolyzer, 'plan': _plan_one, 'hydrate': True,
            'about': _BACKUP_ABOUT, 'sized': False},
    'fc': {'may': _may_be_fuel_cell, 'plan': _plan_fc_one, 'hydrate': False,
           'about': _FC_BACKUP_ABOUT, 'sized': True},
}


def rebuild_fuel_cell(apply: bool = False, prepare: bool = False,
                      keys: Optional[List[str]] = None,
                      token: str = '') -> Dict[str, Any]:
    """Rebuild every fuel-cell entry from its record, as a push would.

    The same three calls as rebuild_electrolyzer: a preview of each entry that
    would change (its fuel-cell units before and after, the values gained and
    lost, the plots filed again), writing nothing; prepare, adding the backup,
    the keys and a token for exactly that state; apply, with them, under the
    samples' locks, writing only if they are still as the backup holds them.
    Apply writes each record the rules re-read, then the index once. Running
    it again changes nothing that is current.
    """
    return _rebuild('fc', apply, prepare, keys, token)


# ─────────────────────────────────────────────────────────────────────
#  OCV deaths: dismissing a false one
# ─────────────────────────────────────────────────────────────────────
#
# A death the cell did not cause -- a gas supply that ran out, a station
# fault -- is dismissed with a reason and a note, and the next death the
# rule found counts, or the sample is alive (deaths.py). The dismissal is the
# sample's: kept in its record through every rerun, which applies it again
# to the death starting in the same step within deaths.MATCH_MIN of it. One a
# rerun cannot match is not applied and waits here, to be moved to another
# death, kept on file or removed. Every change is previewed, and applied with
# a backup, writing the record and the index entry together.

def _fc_entry(key: str):
    """The index entry of a stored FC Durability test, and its record."""
    index = jsonbin.fetch_index()
    entry = next((e for e in _entries(index) if _key(e) == key), None)
    if entry is None:
        raise ValueError(f'no stored sample with key {key!r}')
    if not entry.get('bin_id'):
        raise ValueError('that entry has no detail record')
    record = jsonbin.fetch_detail_bin(entry['bin_id'], hydrate=False)
    if not isinstance(record.get('fc_deaths'), dict):
        raise ValueError(
            'this test was analysed before deaths could be dismissed: analyse it '
            'again, and its deaths are listed here')
    return entry, record


def _fc_kv(entry: Dict[str, Any]) -> Dict[str, Any]:
    return next((u.get('key_values') or {} for u in entry.get('Data') or []
                 if u.get('Analysis') == 'fc_durability'), {})


def list_deaths() -> Dict[str, Any]:
    """FC Durability tests with an OCV death, or a dismissal; and the dead
    ones analysed before deaths could be dismissed, which need analysing
    again first."""
    index = jsonbin.fetch_index()
    tests, older = [], []
    for e in _entries(index):
        fc = e.get('script') == 'FC Durability' or any(
            u.get('Analysis') == 'fc_durability' for u in e.get('Data') or [])
        if not fc:
            continue
        kv = _fc_kv(e)
        row = {'key': _key(e), 'sample_name': e.get('sample_name') or '',
               'run_date': e.get('run_date') or str(e.get('timestamp') or '')[:10],
               'hours_tested': kv.get('Hours tested'),
               'hours_to_death': kv.get('Hours to death')}
        summ = e.get('ocv_deaths')
        if isinstance(summ, dict):
            # A test with no OCV death and none dismissed (alive, or dead on
            # crossover only) has none to list.
            if summ.get('found') or summ.get('dismissals'):
                tests.append(dict(row, **summ))
        elif kv.get('Hours to death') is not None:
            older.append(row)
    tests.sort(key=lambda r: r['run_date'], reverse=True)
    tests.sort(key=lambda r: -(r.get('review') or 0))      # stable: those to review first
    return {'tests': tests, 'older': older, 'reasons': [list(r) for r in deaths.REASONS],
            'match_min': deaths.MATCH_MIN}


def death_detail(key: str) -> Dict[str, Any]:
    """A test's deaths, its dismissals and their history, and the stored OCV
    plot to show."""
    entry, record = _fc_entry(key)
    plot = next((name for name, sc in decode_sidecars(record).items()
                 if isinstance(sc, dict) and sc.get('plot_type') == deaths.OCV_PLOT), None)
    return {'key': key, 'sample_name': entry.get('sample_name') or '',
            'view': deaths.view(record), 'ocv_plot': plot,
            'reasons': [list(r) for r in deaths.REASONS]}


def _change(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    """What a change does to a test: the time of death, the verdict, hours
    and RH cycles to death, the decay rate and its window."""
    def side(res):
        v = res['verdict']
        rate = res.get('rate') or {}
        return {'death_h': deaths.death_h(res), 'verdict': deaths.verdict_text(v),
                'dead': v['dead'], 'hours_to_death': v['hours'] if v['dead'] else None,
                'cycles_to_death': v['cycles'] if v['dead'] else None,
                'cause': deaths.cause_text(v),
                'rate': rate.get('uV_h'), 'window': rate.get('window'),
                'later': res['later_n'], 'dismissed': len(res['dismissed'])}
    return {'before': side(before), 'after': side(after)}


def _write_fc(entry: Dict[str, Any], record: Dict[str, Any]) -> None:
    """Write a rewritten FC Durability record and its index entry. The entry
    keeps its timestamp and job count: no analysis was stored (the views'
    caches are dropped on an applied admin change)."""
    bin_id = entry['bin_id']
    jsonbin.update_detail_bin(bin_id, record, current_blocks=_blocks_of(record))
    rebuilt = build_index_entry(record, bin_id)
    key = _key(entry)

    def change(runs):
        out = []
        for e in runs:
            if _key(e) == key:
                e = dict(e, Data=rebuilt.get('Data') or [])
                if rebuilt.get('ocv_deaths'):
                    e['ocv_deaths'] = rebuilt['ocv_deaths']
                else:
                    e.pop('ocv_deaths', None)
            out.append(e)
        return out
    _patch_index(change)


def _event_at(table: Dict[str, Any], event: Any, start_h: Any) -> int:
    """The death the panel asked about, checked against the stored table: a
    test analysed again since the panel read it is refused."""
    events = table.get('events') or []
    try:
        i = int(event)
    except (TypeError, ValueError):
        raise ValueError('no death given')
    if not 0 <= i < len(events):
        raise ValueError('that death is not in the stored analysis')
    want = deaths._num(start_h)
    if want is None or abs(float(events[i]['start_h']) - want) > 1e-6:
        raise ValueError('the stored analysis has changed since this was read: '
                         'open the test again')
    return i


def _clean_note(note: str) -> str:
    note = re.sub(r'[\x00-\x09\x0b-\x1f\x7f]', ' ', str(note or '')).strip()
    if not note:
        raise ValueError('a note is required: say what happened, for whoever reads it next')
    if len(note) > deaths.NOTE_MAX:
        raise ValueError(f'the note is over {deaths.NOTE_MAX} characters')
    return note


def _kind(res: Dict[str, Any], i: int) -> str:
    return 'death' if i == res['death'] else 'later death'


def _within_table(table: Dict[str, Any], after: Dict[str, Any]) -> None:
    """A table that keeps the first deaths of more (past them, only those a
    dismissal took): the death that would count, and the later deaths its
    plot draws, must be among the first, where no death it does not keep
    comes between. (A death past them has none of the first after it.)"""
    first = deaths.kept_first(table)
    drawn = sum(1 for i in after['later'] if i < first)
    if after['beyond'] and (after['death'] is None
                            or drawn < min(deaths.LATER_LISTED, after['later_n'])):
        raise ValueError(f"the death that would count, or the later deaths drawn after it, are "
                         f"past the first {deaths.kept_first(table)} deaths this test's record "
                         f"keeps: restore one first")


@_locked_when_applied(lambda index, a: _names_for(index, [a['key']]))
def dismiss_death(key: str, event: Any, start_h: Any, reason: str, note: str,
                  apply: bool = False) -> Dict[str, Any]:
    """Dismiss a death or later death: the next death counts, or the sample
    is alive. Nothing is deleted; it can be restored. The preview needs no
    reason or note (what changes does not depend on them); applying does."""
    if apply or reason:
        if reason not in deaths.REASON_TEXT:
            raise ValueError('choose why it is not the cell\'s')
    if apply:
        note = _clean_note(note)
    entry, record = _fc_entry(key)
    table, given = record['fc_deaths'], list(record.get('ocv_dismissals') or [])
    i = _event_at(table, event, start_h)
    before = deaths.resolve(table, given)
    if i in before['by_event']:
        raise ValueError('that death is already dismissed')
    ev = table['events'][i]
    d = deaths.new_dismissal(ev, _kind(before, i), reason or 'other', note if apply else '')
    after = deaths.resolve(table, given + [d])
    if i not in after['by_event']:
        raise ValueError('that death cannot be named by where it starts, so it cannot '
                         'be dismissed')
    _within_table(table, after)
    preview = {'key': key, 'sample_name': entry.get('sample_name') or '',
               'event': deaths.event_view(ev, _kind(before, i), i),
               **_change(before, after), 'applied': False}
    if not apply:
        return preview
    preview['backup'] = _snapshot([key])
    record['ocv_dismissals'] = given + [d]
    deaths.apply_to_record(record)
    deaths.history_add(record, 'dismissed',
                       f"Admin dismissed the {d['kind']} at {ev['start_h']:.2f} h"
                       + (f" in {ev.get('hold_label')}" if ev.get('hold_label') else '')
                       + f': {deaths.reason_text(d)}', id=d['id'])
    _write_fc(entry, record)
    preview['applied'] = True
    preview['id'] = d['id']
    return preview


def _dismissal(record: Dict[str, Any], did: str) -> Dict[str, Any]:
    d = next((x for x in record.get('ocv_dismissals') or [] if x.get('id') == did), None)
    if d is None:
        raise ValueError('no such dismissal on this test')
    return d


@_locked_when_applied(lambda index, a: _names_for(index, [a['key']]))
def restore_death(key: str, did: str, apply: bool = False) -> Dict[str, Any]:
    """Take a dismissal back: the death counts again."""
    entry, record = _fc_entry(key)
    table, given = record['fc_deaths'], list(record.get('ocv_dismissals') or [])
    d = _dismissal(record, did)
    rest = [x for x in given if x is not d]
    before, after = deaths.resolve(table, given), deaths.resolve(table, rest)
    if any(x is d for x in before['unmatched']):
        raise ValueError('that dismissal is not applied to a death: settle it instead')
    preview = {'key': key, 'sample_name': entry.get('sample_name') or '', 'id': did,
               **_change(before, after), 'applied': False}
    if not apply:
        return preview
    preview['backup'] = _snapshot([key])
    record['ocv_dismissals'] = rest
    deaths.apply_to_record(record)
    start = deaths._num(d.get('start_h'))
    deaths.history_add(record, 'restored',
                       f"Admin restored the {d.get('kind') or 'death'} at "
                       + (f'{start:.2f} h' if start is not None else 'its time')
                       + (f" in {d.get('hold_label')}" if d.get('hold_label') else ''), id=did)
    _write_fc(entry, record)
    preview['applied'] = True
    return preview


SETTLE_ACTIONS = ('move', 'keep', 'remove')


@_locked_when_applied(lambda index, a: _names_for(index, [a['key']]))
def settle_dismissal(key: str, did: str, action: str, event: Any = None,
                     start_h: Any = None, apply: bool = False) -> Dict[str, Any]:
    """A dismissal a rerun found no death for: `move` it to a death of the
    stored analysis (its reason and note carried over), `keep` it on file
    (unapplied, it waits no more, and applies again if a later analysis
    finds its death), or `remove` it."""
    if action not in SETTLE_ACTIONS:
        raise ValueError(f'unknown action {action!r}')
    entry, record = _fc_entry(key)
    table, given = record['fc_deaths'], list(record.get('ocv_dismissals') or [])
    d = _dismissal(record, did)
    before = deaths.resolve(table, given)
    if not any(x is d for x in before['unmatched']):
        raise ValueError('that dismissal is applied to a death: restore it instead')
    old = deaths._num(d.get('start_h'))
    old_text = f'{old:.2f} h' if old is not None else 'its time'
    if action == 'move':
        i = _event_at(table, event, start_h)
        if i in before['by_event']:
            raise ValueError('that death is already dismissed')
        ev = table['events'][i]
        moved = dict(d, start_h=ev.get('start_h'), folder=ev.get('folder') or '',
                     step=ev.get('step') or '', offset_h=ev.get('offset_h'),
                     hold_label=ev.get('hold_label') or '', kind=_kind(before, i),
                     trigger=ev.get('trigger') or '', moved_at=deaths.now())
        moved.pop('kept', None)
        rest = [moved if x is d else x for x in given]
        text = (f'Admin moved the dismissal of {old_text} to the {moved["kind"]} at '
                f"{ev['start_h']:.2f} h" + (f" in {ev.get('hold_label')}" if ev.get('hold_label') else '')
                + f': {deaths.reason_text(d)}')
    elif action == 'keep':
        rest = [dict(x, kept=True) if x is d else x for x in given]
        text = f'Admin kept the dismissal of {old_text} on file, unapplied'
    else:
        rest = [x for x in given if x is not d]
        text = f'Admin removed the dismissal of {old_text}'
    after = deaths.resolve(table, rest)
    if action == 'move':
        _within_table(table, after)
    preview = {'key': key, 'sample_name': entry.get('sample_name') or '', 'id': did,
               'action': action, **_change(before, after), 'applied': False}
    if not apply:
        return preview
    preview['backup'] = _snapshot([key])
    record['ocv_dismissals'] = rest
    deaths.apply_to_record(record)
    deaths.history_add(record, action if action != 'keep' else 'kept', text, id=did)
    _write_fc(entry, record)
    preview['applied'] = True
    return preview
