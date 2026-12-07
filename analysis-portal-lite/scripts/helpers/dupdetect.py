"""
Duplicate detection by exact summary matching.
===============================================

Pure functions. No network, no environment. Nothing here writes anything.

The rule, from DUPLICATE_DETECTION_ANALYSIS.md:

    Two records are the same measurement when every (analysis, step) unit
    present in BOTH has every numeric summary field equal exactly, and the
    overlap contains at least MIN_MATCHED_FIELDS such fields.

Three measured properties this rests on:

  * Re-analysis of the same source is bit-identical — the pipeline is
    deterministic, so identical input gives identical floats.
  * Genuinely different cells share zero exact matches, even 0.2 mV apart.
    A polcurve unit carries ten independent doubles; coincidence is not a
    risk worth modelling.
  * Per-file analysis is batch-independent, so a partial run and a full run
    agree exactly on the files they share. This is why the comparison is over
    the OVERLAP rather than the union — requiring identical unit sets would
    reject the partial-versus-full case, which is the main thing being solved.

What this detects is "the same measurement analysed twice", not "the same
physical cell measured twice". The second cannot be established from analysis
output and needs something the operator knows.
"""

import hashlib
import json
import math
from collections import Counter
from typing import Any, Dict, List, Optional, Set, Tuple

from scripts.helpers.record import _annotate_summary_rows, input_file_keys, record_jobs

# Floor on how much evidence counts as a match. Some units carry no numeric
# summary at all — OCV emits none, cleaning few — so two records overlapping
# only on those would match VACUOUSLY: nothing compared, no contradiction
# found, duplicate declared. Three is comfortable against ten fields in a
# polcurve unit and five in an EIS one; one field is already strong.
MIN_MATCHED_FIELDS = 3

# Not measurements.
_SKIP_FIELDS = {'Label', 'label', 'Analysis'}

UnitKey = Tuple[str, str]           # (analysis, step)
Fingerprint = Dict[UnitKey, Dict[str, float]]


# ─────────────────────────────────────────────────────────────────────
#  Fingerprint
# ─────────────────────────────────────────────────────────────────────

def summary_fingerprint(detail: Dict[str, Any]) -> Fingerprint:
    """{(analysis, step): {field: value}} at full precision.

    Values are taken from the detail record's `summary`, not from the index's
    `key_values`: the index rounds to six significant figures, which makes
    collisions strictly more likely. Two values a nanovolt apart collide at
    6 sf and stay distinct as doubles.

    Rows are attributed to units by `_annotate_summary_rows`, which uses the
    row's `Analysis` when the Full Analysis orchestrator stamped one and
    otherwise recovers it from the plot name containing the row's label.

    A field appearing twice within one unit with *different* values is dropped
    rather than resolved. That happens when two rows attribute to the same
    unit — two files sharing a step, say — and a value that is ambiguous inside
    one record cannot mean anything compared across two.
    """
    fields: Fingerprint = {}
    ambiguous: Dict[UnitKey, Set[str]] = {}

    for ann in _annotate_summary_rows(detail):
        key: UnitKey = (str(ann.get('_bucket') or ''), str(ann.get('_step') or ''))
        row = ann.get('row') or {}
        bucket_fields = fields.setdefault(key, {})
        amb = ambiguous.setdefault(key, set())
        for name, value in row.items():
            if name in _SKIP_FIELDS or isinstance(value, bool):
                continue
            if not isinstance(value, (int, float)) or not math.isfinite(value):
                continue
            v = float(value)
            if name in bucket_fields and bucket_fields[name] != v:
                amb.add(name)
            else:
                bucket_fields[name] = v

    for key, names in ambiguous.items():
        for name in names:
            fields.get(key, {}).pop(name, None)

    return {k: v for k, v in fields.items() if v}


def values_fingerprint(detail: Dict[str, Any]) -> Fingerprint:
    """{(analysis, step): {field: value}} from per-plot `values`.

    Records written before the tier-1 summary existed — every Full Analysis run
    up to the orchestrator fix — carry `summary: []`. Their metrics are still
    present as `values` parsed from the plot annotations, so they are not
    unmatchable, just less precise: annotation text is rounded for display, so
    an OCV reads 0.9 rather than 0.9001322.

    Lower precision means weaker evidence, which is why this is a fallback and
    not the primary source. The MIN_MATCHED_FIELDS floor still applies, so a
    match needs several display-rounded fields to agree.
    """
    out: Fingerprint = {}
    for bucket, plots in (detail.get('metrics') or {}).items():
        for _name, entry in plots.items():
            step = str((entry.get('conditions') or {}).get('step') or '')
            key: UnitKey = (bucket, step)
            fields = out.setdefault(key, {})
            for name, value in (entry.get('values') or {}).items():
                if isinstance(value, dict):
                    value = value.get('value')
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    continue
                if not math.isfinite(value):
                    continue
                v = float(value)
                if name in fields and fields[name] != v:
                    fields[name] = math.nan      # ambiguous; dropped below
                else:
                    fields.setdefault(name, v)
    cleaned = {k: {n: v for n, v in f.items() if math.isfinite(v)}
               for k, f in out.items()}
    return {k: v for k, v in cleaned.items() if v}


def best_fingerprints(a: Dict[str, Any], b: Dict[str, Any]
                      ) -> Tuple[Fingerprint, Fingerprint, str]:
    """The most precise fingerprint pair the two records can both support.

    Summary values are full-precision doubles; annotation values are rounded
    for display. Comparing one against the other would be meaningless — the
    field names differ too ('OCV' versus 'OCV', but 'V_at_1Acm2' versus
    'V @ 1 A/cm²') — so both sides must come from the same source.
    """
    fa, fb = summary_fingerprint(a), summary_fingerprint(b)
    if fa and fb:
        return fa, fb, 'summary'
    return values_fingerprint(a), values_fingerprint(b), 'plot values'


def fingerprint_digest(fp: Fingerprint) -> str:
    """Stable hash of a whole fingerprint. Equal digests mean equal content."""
    payload = sorted(
        (a, s, sorted(f.items())) for (a, s), f in fp.items())
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


# ─────────────────────────────────────────────────────────────────────
#  Comparison
# ─────────────────────────────────────────────────────────────────────

class MatchResult:
    """Why two records did or did not match.

    Deliberately reports rather than just deciding: a report that cannot show
    which fields agreed, or which one field disagreed, is not reviewable — and
    reviewability is the whole basis for trusting this before it merges
    anything.
    """

    __slots__ = ('is_duplicate', 'matched_fields', 'overlap_units',
                 'contradiction', 'reason', 'source')

    def __init__(self, is_duplicate: bool, matched_fields: int,
                 overlap_units: List[UnitKey],
                 contradiction: Optional[Tuple[str, str, str, float, float]],
                 reason: str):
        self.is_duplicate = is_duplicate
        self.matched_fields = matched_fields
        self.overlap_units = overlap_units
        self.contradiction = contradiction   # analysis, step, field, a, b
        self.reason = reason
        # Which fingerprint the comparison used. 'plot values' is the rounded
        # fallback for records predating the tier-1 summary — weaker evidence,
        # and worth showing in a report so the reader can weight it.
        self.source = 'summary'

    def __repr__(self):
        return (f'MatchResult(duplicate={self.is_duplicate}, '
                f'matched={self.matched_fields}, reason={self.reason!r})')

    def describe(self) -> str:
        if self.is_duplicate:
            units = ', '.join(f'{a}/{s or "—"}' for a, s in self.overlap_units)
            via = '' if self.source == 'summary' else f' via {self.source}'
            return (f'duplicate — {self.matched_fields} field(s) matched '
                    f'exactly across {units}{via}')
        if self.contradiction:
            a, s, f, va, vb = self.contradiction
            return (f'not a duplicate — {a}/{s or "—"} {f} differs '
                    f'({va!r} vs {vb!r})')
        return f'not a duplicate — {self.reason}'


def compare_records(a: Dict[str, Any], b: Dict[str, Any],
                    min_fields: int = MIN_MATCHED_FIELDS) -> MatchResult:
    """Compare two detail records under the exact-overlap rule."""
    fa, fb, source = best_fingerprints(a, b)
    res = compare_fingerprints(fa, fb, min_fields=min_fields)
    res.source = source
    return res


def compare_fingerprints(fa: Fingerprint, fb: Fingerprint,
                         min_fields: int = MIN_MATCHED_FIELDS) -> MatchResult:
    overlap = sorted(set(fa) & set(fb))
    if not overlap:
        return MatchResult(False, 0, [], None, 'no shared analysis units')

    matched = 0
    compared: List[UnitKey] = []
    for key in overlap:
        shared = sorted(set(fa[key]) & set(fb[key]))
        if not shared:
            continue
        for name in shared:
            va, vb = fa[key][name], fb[key][name]
            if va != vb:
                # One disagreement is decisive. Different measurements of
                # different cells never agree exactly, so a single differing
                # field means these are not the same source data.
                return MatchResult(False, matched, compared,
                                   (key[0], key[1], name, va, vb),
                                   'field values differ')
        matched += len(shared)
        compared.append(key)

    if matched < min_fields:
        return MatchResult(
            False, matched, compared, None,
            f'only {matched} field(s) in the overlap, below the floor of '
            f'{min_fields} — too little evidence to call it a duplicate')

    return MatchResult(True, matched, compared, None, 'exact match on overlap')


# ─────────────────────────────────────────────────────────────────────
#  Index prefilter
# ─────────────────────────────────────────────────────────────────────

def normalised_name(name: Any) -> str:
    """Sample name reduced to alphanumerics, lowercased.

    '260819_60h-6EG_CT2o1-FCS6' and '260819_60h-6EG_CT2o1_FCS6' differ by a
    single punctuation character and are the same cell typed two ways. Data
    matching cannot see that — it compares measurements, and a re-analysis that
    included a different ECSA file produces genuinely different numbers — but
    the names say it plainly.

    Checked against the live index: nine replicate-style names
    (BM1-Qual1, GSMA-Qual-1, GSMA-Qual2_, …) all stay distinct under this,
    so it separates spelling variants from real replicates.
    """
    if not name:
        return ''          # str(None) would normalise to 'none' and collide
    return ''.join(c for c in str(name).lower() if c.isalnum())


def name_extension_prefilter(index: Dict[str, Any],
                             require_same_date: bool = True
                             ) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """Entry pairs where one normalised name extends the other.

    `260807_Volvo-B2-(VB2-3)` against `260807_Volvo-B2-(VB2-3)_Half-CCM` is the
    shape: the same cell recorded twice, once with a qualifier appended. The
    equality prefilter cannot see it — the names genuinely differ, they are not
    two spellings of one string — and the measurement prefilter only sees it if
    the two runs agree on a stored value exactly, which a re-analysis need not.

    Weaker evidence than either, deliberately: a real `-Half-CCM` build is a
    different cell from its full-CCM sibling and shares the prefix legitimately.
    So this proposes candidates and never decides; the confirm step and the
    operator do that.
    """
    runs = index.get('runs') or []
    named = [(normalised_name(e.get('sample_name')), e) for e in runs]
    named = [(n, e) for n, e in named if n and len(n) >= 8]

    pairs = []
    for i in range(len(named)):
        ni, ei = named[i]
        for j in range(i + 1, len(named)):
            nj, ej = named[j]
            if ni == nj:
                continue                      # the equality prefilter's case
            if require_same_date and ei.get('run_date') != ej.get('run_date'):
                continue
            short, long_ = (ni, nj) if len(ni) < len(nj) else (nj, ni)
            if not long_.startswith(short):
                continue
            # A one- or two-character tail is a typo, which the equality
            # prefilter already normalises away; a real qualifier is longer.
            if len(long_) - len(short) < 3:
                continue
            pairs.append((ei, ej))
    return pairs


def name_prefilter(index: Dict[str, Any], require_same_date: bool = True
                   ) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """Entry pairs whose sample names differ only in punctuation or case.

    A far stronger signal than measurement matching for the case it covers, and
    it needs no detail bins at all.

    `require_same_date` additionally demands the same `run_date`, which is
    parsed from the name's own YYMMDD prefix. Two entries agreeing on both the
    normalised name and the date are the same cell to any useful certainty.
    """
    runs = index.get('runs') or []
    buckets: Dict[Any, List[Dict[str, Any]]] = {}
    for e in runs:
        name = normalised_name(e.get('sample_name'))
        if not name:
            continue
        key = (name, e.get('run_date')) if require_same_date else name
        buckets.setdefault(key, []).append(e)

    pairs = []
    for group in buckets.values():
        if len(group) < 2:
            continue
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                # Identical spellings are the sample-keyed case, handled by
                # merging on push; only variants need a decision here.
                if group[i].get('sample_name') != group[j].get('sample_name'):
                    pairs.append((group[i], group[j]))
    return pairs


def field_agreement(a: Dict[str, Any], b: Dict[str, Any]
                    ) -> Tuple[int, List[Tuple[str, str, str, float, float]]]:
    """(fields agreeing, fields differing) across the overlap.

    For a pair matched on name rather than data, this is the diagnostic: it
    shows what the two analyses agreed on and exactly where they parted, which
    is what tells you whether the second run changed inputs or parameters.
    """
    fa, fb, _src = best_fingerprints(a, b)
    agreed = 0
    differed: List[Tuple[str, str, str, float, float]] = []
    for key in sorted(set(fa) & set(fb)):
        for name in sorted(set(fa[key]) & set(fb[key])):
            va, vb = fa[key][name], fb[key][name]
            if va == vb:
                agreed += 1
            else:
                differed.append((key[0], key[1], name, va, vb))
    return agreed, differed


def _unit_hashes(entry: Dict[str, Any]) -> Set[str]:
    """One hash per (Analysis, step, field, value) in the index entry.

    Per field, deliberately, not per unit. Hashing the whole `key_values` dict
    means a record carrying fewer keys can never match one carrying more — and
    that happens routinely, because the whitelist has grown: entries written
    before `j @ V` was added hold two polcurve keys where newer ones hold seven.
    Requiring the dicts to be equal made those invisible to the prefilter even
    though the keys they share agree exactly, so the confirm step never got to
    see them.

    Recall is what matters here. A candidate that survives is confirmed at full
    precision afterwards, so an extra candidate costs one cached fetch, while a
    missed one is a duplicate that is never found.
    """
    out: Set[str] = set()
    for unit in entry.get('Data') or []:
        analysis = str(unit.get('Analysis', ''))
        step = str(unit.get('step', ''))
        for name, value in (unit.get('key_values') or {}).items():
            payload = [analysis, step, str(name), value]
            out.add(hashlib.sha256(
                json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16])
    return out


def index_prefilter(index: Dict[str, Any],
                    skip_same_sample: bool = True
                    ) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """Candidate pairs sharing at least one index unit.

    Entries already sharing a sample name are skipped by default: sample-keyed
    merging handles those, and including them would flood the report with pairs
    that need no decision.
    """
    runs = index.get('runs') or []
    hashes = [(_unit_hashes(e), e) for e in runs]

    pairs: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    for i in range(len(hashes)):
        hi, ei = hashes[i]
        if not hi:
            continue
        for j in range(i + 1, len(hashes)):
            hj, ej = hashes[j]
            if not hj or not (hi & hj):
                continue
            if skip_same_sample and ei.get('sample_name') == ej.get('sample_name'):
                continue
            pairs.append((ei, ej))
    return pairs


def group_matches(pairs: List[Tuple[str, str]]) -> List[List[str]]:
    """Collapse matching pairs into groups by transitive closure.

    Three records matching each other should be merged in one pass rather than
    pairwise, which would rewrite the same bin repeatedly.
    """
    parent: Dict[str, str] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in pairs:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    groups: Dict[str, List[str]] = {}
    for node in parent:
        groups.setdefault(find(node), []).append(node)
    return [sorted(v) for v in groups.values() if len(v) > 1]

# ─────────────────────────────────────────────────────────────────────
#  Wider search: names a few characters apart, the same input files
# ─────────────────────────────────────────────────────────────────────

# Edits apart two normalised names may be for name_distance_prefilter.
NAME_EDITS = 2
# A file signature more entries than this carry names files the same way for
# every sample (pol.csv, eis.csv): it says nothing about which sample it is.
SIG_SHARED_MAX = 4


def _within_edits(s: str, t: str, k: int) -> bool:
    """Whether s becomes t in at most k single-character edits.

    The edit-distance table, only its cells within k of the diagonal: no
    path through any other ends within k, so they are left at k + 1.
    """
    if abs(len(s) - len(t)) > k:
        return False
    n, m, cap = len(s), len(t), k + 1
    prev = [j if j <= k else cap for j in range(m + 1)]
    for i in range(1, n + 1):
        lo, hi = max(1, i - k), min(m, i + k)
        cur = [cap] * (m + 1)
        if i <= k:
            cur[0] = i
        best = cur[lo - 1]
        for j in range(lo, hi + 1):
            v = prev[j - 1] + (s[i - 1] != t[j - 1])
            if prev[j] + 1 < v:
                v = prev[j] + 1
            if cur[j - 1] + 1 < v:
                v = cur[j - 1] + 1
            cur[j] = v if v < cap else cap
            if cur[j] < best:
                best = cur[j]
        if best > k:
            return False
        prev = cur
    return prev[m] <= k


def name_distance_prefilter(index: Dict[str, Any], max_edits: int = NAME_EDITS
                            ) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """Entry pairs whose normalised names are a character or two apart.

    A re-upload under a name typed a little differently ('...-Baseline' and
    '...-Basline'), which neither name prefilter sees: the names are not one
    string spelled two ways, and a qualifier the extension prefilter takes is
    three characters or more, beyond these edits.

    Names are compared within a date, so a scan grows with the samples of a
    day, not the square of the store. A name whose date is typed wrong
    (2611120_...) has no valid date: it is compared with every name, dated
    or not, whose rest after the leading digits is the same. A name with no
    date at all, with the others of its stem (its first four characters).

    The weakest evidence there is: replicates (...-C1, ...-C2) are a character
    apart too. It proposes candidates only, and the scan reports one only when
    the two share a value or an input file (admin.find_duplicates).
    """
    runs = index.get('runs') or []
    named = [(normalised_name(e.get('sample_name')), i, e) for i, e in enumerate(runs)]
    named = [(n, i, e) for n, i, e in named if n and len(n) >= 8]
    found: Set[Tuple[int, int]] = set()

    def consider(x, y):
        (nx, ix, _ex), (ny, iy, _ey) = x, y
        if ix == iy or nx == ny or abs(len(nx) - len(ny)) > max_edits:
            return
        if _within_edits(nx, ny, max_edits):
            found.add((min(ix, iy), max(ix, iy)))

    def pairs_in(group):
        for x in range(len(group)):
            for y in range(x + 1, len(group)):
                consider(group[x], group[y])

    tail = lambda n: n.lstrip('0123456789')                  # noqa: E731
    by_date: Dict[Any, List[Tuple[str, int, Dict[str, Any]]]] = {}
    by_tail: Dict[str, List[Tuple[str, int, Dict[str, Any]]]] = {}
    by_stem: Dict[str, List[Tuple[str, int, Dict[str, Any]]]] = {}
    for item in named:
        n, _i, e = item
        if e.get('run_date'):
            by_date.setdefault(e['run_date'], []).append(item)
        elif n[0].isdigit():
            by_tail.setdefault(tail(n), [])
        else:
            by_stem.setdefault(n[:4], []).append(item)
    for item in named:
        t = tail(item[0])
        if t in by_tail and (item[2].get('run_date') or item[0][0].isdigit()):
            by_tail[t].append(item)
    for group in list(by_date.values()) + list(by_stem.values()):
        pairs_in(group)
    # The same rest of the name: a mistyped date against the others, never two
    # good dates against each other.
    for group in by_tail.values():
        for x in group:
            if not x[2].get('run_date'):
                for y in group:
                    if y[1] != x[1] and (y[2].get('run_date') or y[1] > x[1]):
                        consider(x, y)
    return [(runs[i], runs[j]) for i, j in sorted(found)]


def signature_prefilter(index: Dict[str, Any], max_shared: int = SIG_SHARED_MAX
                        ) -> List[Tuple[Dict[str, Any], Dict[str, Any], str]]:
    """Entry pairs a run of each was analysed from the same input files.

    (a, b, how): how is 'file contents' when the files' contents match
    (`content_sigs`, stored for runs pushed since the digests were) and
    'files' when only their names do (`file_sigs`). Any date: a date typed
    wrong is one of the things this finds. A signature more than `max_shared`
    entries carry is passed over (SIG_SHARED_MAX). Entries sharing a sample
    name are left to sample-keyed merging, as in index_prefilter.
    """
    runs = index.get('runs') or []
    found: Dict[Tuple[int, int], str] = {}
    for field, how in (('content_sigs', 'file contents'), ('file_sigs', 'files')):
        holders: Dict[str, List[int]] = {}
        for i, e in enumerate(runs):
            for sig in set(e.get(field) or []):
                if sig:
                    holders.setdefault(str(sig), []).append(i)
        for idx in holders.values():
            if len(idx) < 2 or len(idx) > max_shared:
                continue
            for x in range(len(idx)):
                for y in range(x + 1, len(idx)):
                    i, j = idx[x], idx[y]
                    if runs[i].get('sample_name') == runs[j].get('sample_name'):
                        continue
                    found.setdefault((i, j), how)
    return [(runs[i], runs[j], how) for (i, j), how in sorted(found.items())]


# ─────────────────────────────────────────────────────────────────────
#  Comparing two records in full
# ─────────────────────────────────────────────────────────────────────
#
# What a near miss needs that the exact-overlap rule does not report: every
# field, not the first that differs; the settings the two runs were analysed
# with, apart from their results, since a setting's echo differing is the
# cause and the results it scales are the effect; and whether the results
# that differ do so by exactly the ratio of a setting that changed.

# Settings the analyses write into their summary rows, by the field they write.
INPUT_ECHOES = {
    'loading_mg_cm2': 'loading',
    'geo_area': 'geo_area',
    'membrane_thickness_um': 'membrane_thickness',
}
# The settings every comparison shows, with how they read and their unit.
INPUTS = {
    'loading': ('Cathode Pt loading', 'mg/cm²'),
    'geo_area': ('Geometric area', 'cm²'),
    'membrane_thickness': ('Membrane thickness', 'µm'),
}
# Two ratios this close are one ratio: results computed through a setting are
# rounded at the last place or two.
RATIO_TOL = 1e-6


def _split_inputs(fp: Fingerprint) -> Tuple[Fingerprint, Dict[str, Dict[UnitKey, float]]]:
    """A fingerprint's results, and the settings its rows echo by unit."""
    results: Fingerprint = {}
    inputs: Dict[str, Dict[UnitKey, float]] = {}
    for key, fields in fp.items():
        for name, value in fields.items():
            if name in INPUT_ECHOES:
                inputs.setdefault(INPUT_ECHOES[name], {})[key] = value
            else:
                results.setdefault(key, {})[name] = value
    return {k: v for k, v in results.items() if v}, inputs


def _one(values: List[Any]) -> Any:
    """The value a side holds: one value, None for none, a sorted list for
    several (two runs of one sample analysed with different settings)."""
    distinct = []
    for v in values:
        if v not in distinct:
            distinct.append(v)
    if not distinct:
        return None
    if len(distinct) == 1:
        return distinct[0]
    try:
        return sorted(distinct)
    except TypeError:
        return distinct


def _params_by_key(record: Dict[str, Any]) -> Dict[str, List[Any]]:
    """{setting: [value]}: the value of each setting in the latest run that
    kept it. An earlier run's may describe results a later run replaced."""
    out: Dict[str, List[Any]] = {}
    jobs = sorted(record_jobs(record), key=lambda j: str(j.get('timestamp') or ''))
    for job in jobs:
        for k, v in (job.get('params') or {}).items():
            out[str(k)] = [v]
    return out


def _ratio_matches(r: float, q: float) -> bool:
    return bool(q) and (abs(r / q - 1) <= RATIO_TOL or abs(r * q - 1) <= RATIO_TOL)


def compare_detail(a: Dict[str, Any], b: Dict[str, Any],
                   labels: Optional[Dict[str, Tuple[str, str]]] = None) -> Dict[str, Any]:
    """Two records compared in full, for a near miss and a group card.

    analyses    per analysis: units both hold, fields compared, how many
                agree and how many differ, and the steps that differ
    differences every result that differs: analysis, step, field, a, b, b/a
    inputs      the settings, a and b: the three every analysis echoes
                (INPUTS) whenever either side knows them, and any other kept
                setting the two hold different values of. Taken from the
                settings stored with the runs where both sides have them,
                otherwise from the echoes in the summary rows
    explained   the setting whose ratio accounts for the most differing
                results, with how many and by what ratio(s); None if none
    common_ratio  the ratio every differing result shares, if they do

    `labels`: {setting: (label, unit)} for settings outside INPUTS, from the
    scripts' forms. Inputs are never counted as results.
    """
    fa, fb, source = best_fingerprints(a, b)
    ra, ia = _split_inputs(fa)
    rb, ib = _split_inputs(fb)

    per: Dict[str, Dict[str, Any]] = {}
    differences: List[Dict[str, Any]] = []
    agreed = 0
    for key in sorted(set(ra) & set(rb)):
        shared = sorted(set(ra[key]) & set(rb[key]))
        if not shared:
            continue
        st = per.setdefault(key[0], {'analysis': key[0], 'units': 0, 'fields': 0,
                                     'agreed': 0, 'differed': 0, 'steps_differing': []})
        st['units'] += 1
        unit_differs = False
        for name in shared:
            va, vb = ra[key][name], rb[key][name]
            st['fields'] += 1
            if va == vb:
                st['agreed'] += 1
                agreed += 1
                continue
            st['differed'] += 1
            unit_differs = True
            differences.append({'analysis': key[0], 'step': key[1], 'field': name,
                                'a': va, 'b': vb,
                                'ratio': (vb / va) if va else None})
        if unit_differs:
            st['steps_differing'].append(key[1])

    pa, pb = _params_by_key(a), _params_by_key(b)
    inputs: List[Dict[str, Any]] = []
    def side(echoes: Dict[str, Dict[UnitKey, float]], params: Dict[str, List[Any]],
             key: str) -> Tuple[Any, str]:
        # A side's echoes in its rows first: they are the settings its stored
        # results were analysed with. The setting kept with its latest run
        # where its rows do not echo it.
        if echoes.get(key):
            return _one([echoes[key][u] for u in sorted(echoes[key])]), 'summary rows'
        if key in params:
            return _one(params[key]), 'settings'
        return None, ''

    for key, (label, unit) in INPUTS.items():
        (va, sa), (vb, sb) = side(ia, pa, key), side(ib, pb, key)
        src = 'summary rows' if sa == sb == 'summary rows' else 'settings'
        if va is None and vb is None:
            continue
        units = sorted({u for u in list(ia.get(key, {})) + list(ib.get(key, {}))})
        inputs.append({'input': key, 'label': label, 'unit': unit, 'a': va, 'b': vb,
                       'same': (va == vb) if (va is not None and vb is not None) else None,
                       'from': src, 'analyses': sorted({u[0] for u in units}),
                       'units': [list(u) for u in units]})
    for key in sorted(set(pa) & set(pb)):
        if key in INPUTS:
            continue
        va, vb = _one(pa[key]), _one(pb[key])
        if va == vb:
            continue
        label, unit = (labels or {}).get(key, (key.replace('_', ' '), ''))
        inputs.append({'input': key, 'label': label, 'unit': unit, 'a': va, 'b': vb,
                       'same': False, 'from': 'settings', 'analyses': [], 'units': []})

    explained = None
    for inp in inputs:
        va, vb = inp['a'], inp['b']
        if (inp['same'] is not False or isinstance(va, (bool, list)) or isinstance(vb, (bool, list))
                or not isinstance(va, (int, float)) or not isinstance(vb, (int, float))
                or not va or not vb):
            continue
        q = vb / va
        hits = [d for d in differences if d['ratio'] and _ratio_matches(d['ratio'], q)]
        if hits and (explained is None or len(hits) > explained['count']):
            ratios = []
            for d in hits:
                if not any(abs(d['ratio'] / r - 1) <= RATIO_TOL for r in ratios):
                    ratios.append(d['ratio'])
            explained = {'input': inp['input'], 'label': inp['label'],
                         'count': len(hits), 'ratios': sorted(ratios)}

    common = None
    rs = [d['ratio'] for d in differences]
    if len(rs) >= 2 and all(rs) and all(abs(r / rs[0] - 1) <= RATIO_TOL for r in rs):
        common = rs[0]

    return {'source': source, 'analyses': list(per.values()), 'agreed': agreed,
            'differed': len(differences), 'differences': differences,
            'inputs': inputs, 'explained': explained, 'common_ratio': common}


def _same_files(ka: Set[str], kb: Set[str]) -> Tuple[Set[str], Set[str], Set[str]]:
    """(in both, only in a, only in b) of two sets of file keys.

    By path first; then, of the files left, those whose name is in each set
    once, whatever their folders: the same files uploaded in another folder
    layout (a zip one time, a folder with a subfolder the next) are still
    the same files. A name two files carry on one side is left to its path,
    so BOL/pol.csv and EOL/pol.csv never stand in for each other.
    """
    both = ka & kb
    ra, rb = ka - both, kb - both
    base = lambda k: k.rsplit('/', 1)[-1]                   # noqa: E731
    ca, cb = Counter(base(k) for k in ra), Counter(base(k) for k in rb)
    names = {n for n in ca if ca[n] == 1 and cb.get(n) == 1}
    ma = {k for k in ra if base(k) in names}
    mb = {k for k in rb if base(k) in names}
    return both | ma, ra - ma, rb - mb


def compare_files(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """The two records' input files: how many each holds, how many both do
    by name (_same_files), whether every file of the smaller set is in the
    other, and whether a run of each was analysed from files of exactly the
    same contents (their `content_sig`, kept for runs stored since)."""
    ka = set(input_file_keys(a.get('input_files')))
    kb = set(input_file_keys(b.get('input_files')))
    both, a_only, b_only = _same_files(ka, kb)
    ca = {str(j['content_sig']) for j in record_jobs(a) if j.get('content_sig')}
    cb = {str(j['content_sig']) for j in record_jobs(b) if j.get('content_sig')}
    return {
        'a': len(ka), 'b': len(kb), 'shared': len(both),
        # Every file of the smaller set is in the other.
        'contained': bool(ka and kb) and (not a_only or not b_only),
        'content_same': bool(ca & cb),
        'a_only': sorted(a_only), 'b_only': sorted(b_only), 'both': sorted(both),
    }


def near_miss_class(files: Dict[str, Any], comparison: Dict[str, Any],
                    via: List[str]) -> str:
    """Where a pair that is not an exact duplicate is listed.

    'files'  the same input files: a run of each from files of the same
             contents, or every file of the smaller set in the other by name
             with at least one result agreeing exactly (different cells never
             do; files named alike for every sample would otherwise pass)
    'names'  found by its names (spelling, extension, a character or two)
    'data'   found by a value or files they share, and nothing more alike
    """
    if files.get('content_same') or (files.get('contained') and comparison.get('agreed', 0) >= 1):
        return 'files'
    if set(via) & {'name', 'name extension', 'name distance'}:
        return 'names'
    return 'data'
