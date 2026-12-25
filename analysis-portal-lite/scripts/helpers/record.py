"""
Record assembly for the JSONBin index + detail architecture.
=============================================================

Pure functions. No network, no environment variables, no side effects — so this
module is fully testable offline. Transport lives in `jsonbin.py`.

Produces two artefacts per completed analysis job:

  build_detail_record(...)  → the per-run detail bin body (schema 2)
  build_index_entry(...)    → the lightweight entry appended to the index bin

Content tiers (design doc §3.4, fork F):
  Tier 1 — `summary`  : caller-supplied summary scalars from the results dict
  Tier 3 — `sidecars` : full plot data for every panel
  Tier 2 (Excel data tables) is deliberately omitted as redundant against tier 3.
"""

import base64
import datetime
import gzip
import hashlib
import json
import math
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from scripts.helpers import registry

SCHEMA_VERSION = 2

# ─────────────────────────────────────────────────────────────────────
#  Sidecar encoding
# ─────────────────────────────────────────────────────────────────────
#
# Sidecars are stored compressed. JSONBin's reverse proxy (nginx) rejects
# request bodies over roughly 1 MB with a 413 — a limit well below the
# documented 10 MB bin size, and enforced before the request reaches their
# application. Sidecar arrays are highly repetitive numeric JSON and compress
# around 6.5x raw, ~4.9x after base64 framing, which brings all but pathological
# runs comfortably under the cap.
#
# Everything a human would inspect in the JSONBin dashboard — metrics, summary,
# conditions — stays plain JSON. Only the machine-only sidecar block is opaque.

SIDECAR_ENCODING = 'gzip+base64'


def encode_sidecars(sidecars: Dict[str, Any]) -> Dict[str, Any]:
    """Compress the sidecar block for transport."""
    raw = json.dumps(sidecars, ensure_ascii=False, separators=(',', ':')).encode()
    packed = base64.b64encode(gzip.compress(raw, 9)).decode('ascii')
    return {'encoding': SIDECAR_ENCODING,
            'n_plots': len(sidecars),
            'raw_bytes': len(raw),
            'data': packed}


def decode_sidecars(record: Dict[str, Any]) -> Dict[str, Any]:
    """Recover the sidecar dict from a detail record.

    Handles both the compressed form and the plain form, so a consumer does not
    need to know which was written. Returns {} when a record carries none.
    """
    block = record.get('sidecars')
    if not block:
        return {}
    if not isinstance(block, dict) or 'encoding' not in block:
        return block  # plain, pre-compression form
    if block.get('encoding') != SIDECAR_ENCODING:
        raise ValueError(f"unknown sidecar encoding {block.get('encoding')!r}")
    raw = gzip.decompress(base64.b64decode(block['data']))
    return json.loads(raw.decode('utf-8'))


def attach_sidecars(record: Dict[str, Any], sidecars: Dict[str, Any],
                    compress: bool = True) -> Dict[str, Any]:
    """Attach a chosen sidecar set to an already-built record, in place.

    Kept separate from build_detail_record so the transport can decide which
    sidecars fit the wire budget before committing them — the base record has
    to be measured first to know how much room is left.
    """
    if not sidecars:
        record.pop('sidecars', None)
        record.pop('sidecar_bytes_by_bucket', None)
        return record
    record['sidecars'] = encode_sidecars(sidecars) if compress else sidecars
    record['sidecar_bytes_by_bucket'] = sidecar_bucket_sizes(sidecars)
    return record


def strip_sidecars(record: Dict[str, Any], reason: str) -> Dict[str, Any]:
    """Return a copy without sidecars, marked so the loss is visible.

    Used when even the compressed record exceeds the transport limit. Metrics,
    summary and conditions survive — only plot re-rendering is lost, and the
    marker records why so it is not mistaken for a run that never had any.
    """
    out = {k: v for k, v in record.items() if k != 'sidecars'}
    out['sidecars_omitted'] = reason
    return out


def sidecar_sizes(sidecars: Dict[str, Any]) -> Dict[str, int]:
    """Serialized byte cost of each sidecar, largest first."""
    sizes = {
        name: len(json.dumps(sc, ensure_ascii=False,
                             separators=(',', ':')).encode())
        for name, sc in sidecars.items()
    }
    return dict(sorted(sizes.items(), key=lambda kv: kv[1], reverse=True))


def sidecar_bucket_sizes(sidecars: Dict[str, Any]) -> Dict[str, int]:
    """Serialized byte cost per characterization bucket, largest first.

    Reported on every push so the space consumers are visible from the job
    record rather than inferred.
    """
    per_bucket: Dict[str, int] = {}
    for name, sc in sidecars.items():
        bucket = plot_bucket(sc.get('plot_type', 'unknown'))
        n = len(json.dumps(sc, ensure_ascii=False,
                           separators=(',', ':')).encode())
        per_bucket[bucket] = per_bucket.get(bucket, 0) + n
    return dict(sorted(per_bucket.items(), key=lambda kv: kv[1], reverse=True))


def retention_rank(name: str, sidecar: Dict[str, Any],
                   protected: Any = frozenset()) -> Tuple[bool, bool]:
    """Sort key for keeping sidecars under the transport limit: lower is kept
    first. Protected (the incoming run's) before the rest, and an analysis's
    main plots before its other plots."""
    return (name not in protected,
            not registry.is_main_plot(sidecar.get('plot_type')))


def select_sidecars(sidecars: Dict[str, Any], budget_bytes: int,
                    exclude_buckets: Optional[Set[str]] = None,
                    protected: Any = frozenset()
                    ) -> Tuple[Dict[str, Any], List[str]]:
    """Choose which sidecars to keep within a raw-byte budget.

    Two filters, applied in order:

    1. Exclusion — plots dropped by configuration, by bucket or by plot type
       (an electrode cleaning's all-cycles figure), for plots known to be large
       and not worth storing.
    2. Size-ranked retention — of what remains, the smallest are kept first
       until the budget is exhausted. Keeping several light analyses is more
       useful than one heavy one, and it degrades smoothly instead of the
       all-or-nothing choice of dropping every sidecar.

    Retention order: `protected` sidecars first — during a merge, the incoming
    run's, so a fresh measurement is never squeezed out by older data (fork
    D) — then each analysis's main plots (registry.ANALYSES[...]['main_plots'])
    ahead of the rest, smallest first within each group. Size alone would drop
    an electrolyzer pol-curve run's model fit — its largest plot — before any
    of its per-spectrum EIS fits. With nothing protected and no main plots
    involved, this is the plain smallest-first order it has always been.

    Returns (kept, dropped_names).
    """
    exclude = exclude_buckets or set()
    dropped: List[str] = []
    candidates: Dict[str, Any] = {}

    for name, sc in sidecars.items():
        pt = sc.get('plot_type', 'unknown')
        if plot_bucket(pt) in exclude or pt in exclude:
            dropped.append(name)
        else:
            candidates[name] = sc

    ordered = sorted(sidecar_sizes(candidates).items(),
                     key=lambda kv: retention_rank(kv[0], candidates[kv[0]],
                                                   protected) + (kv[1],))
    kept: Dict[str, Any] = {}
    used = 0
    for name, size in ordered:
        if used + size <= budget_bytes:
            kept[name] = candidates[name]
            used += size
        else:
            dropped.append(name)
    return kept, dropped

# ─────────────────────────────────────────────────────────────────────
#  Comparison exclusion
# ─────────────────────────────────────────────────────────────────────
#
# Comparison output never enters the store. Its numbers are derived from runs
# that are already persisted, so recording them would double-count and would
# attribute one sample's metrics to a synthetic multi-sample "run".
#
# Two barriers already exist upstream — main.py skips comparison jobs, and the
# comparison renderer writes no sidecars — but both are incidental. The first
# depends on the caller staying correct, the second on the renderer never
# gaining sidecar support. The guards here make the exclusion structural.

COMPARISON_SCRIPTS = {'Plot Comparison', 'Compare Polcurves'}


def is_comparison_script(script: Optional[str]) -> bool:
    """True if this script produces comparison output, which is never stored."""
    if not script:
        return False
    if script in COMPARISON_SCRIPTS:
        return True
    s = script.lower()
    return 'comparison' in s or s.startswith('compare ')


def _is_comparison_sidecar(plot_name: str, sidecar: Dict[str, Any]) -> bool:
    """True if a sidecar came from comparison output.

    Defensive: comparison plots carry no sidecars today. This keeps the
    exclusion holding if that ever changes.

    The plot_type test is deliberately narrow. A substring match on 'compare'
    would swallow 'polcurve_hfrcompare' — the EIS-versus-current-interrupt
    analysis — which is a legitimate measurement, not comparison output.
    Losing a real analysis silently is far worse than the defensive check
    missing a case that cannot currently occur, so only an exact type or a
    '_comparison' suffix counts.
    """
    if sidecar.get('comparison') is True:
        return True
    meta = sidecar.get('metadata') or {}
    if isinstance(meta, dict) and meta.get('comparison') is True:
        return True
    pt = str(sidecar.get('plot_type', '')).lower()
    return pt == 'comparison' or pt.endswith('_comparison')


# ─────────────────────────────────────────────────────────────────────
#  Metric text parsing
# ─────────────────────────────────────────────────────────────────────

_NUM_RE = re.compile(r'^([-+]?\d+\.?\d*(?:[eE][-+]?\d+)?)\s*(\S*)')


def parse_metric_kv(text_str: str) -> Dict[str, Any]:
    """Parse 'KEY = VALUE' / 'KEY: VALUE' lines into a dict.

    Values become {'value': float, 'unit': str} when a unit follows the number,
    a bare float when it does not, and the raw string when non-numeric.
    """
    result: Dict[str, Any] = {}
    if not text_str:
        return result
    for line in text_str.split('\n'):
        line = line.strip()
        if not line:
            continue
        m = re.match(r'^(.+?)\s*=\s*(.+)$', line) or re.match(r'^(.+?):\s*(.+)$', line)
        if not m:
            continue
        key = m.group(1).strip()
        raw_val = m.group(2).strip()
        if not key or not raw_val:
            continue
        num_match = _NUM_RE.match(raw_val)
        if num_match:
            try:
                value = float(num_match.group(1))
            except ValueError:
                result[key] = raw_val
                continue
            unit = num_match.group(2).strip()
            result[key] = {'value': value, 'unit': unit} if unit else value
            continue
        result[key] = raw_val
    return result


# ─────────────────────────────────────────────────────────────────────
#  Conditions
# ─────────────────────────────────────────────────────────────────────

def _num(s: Optional[str]) -> Optional[float]:
    """Decode filename numerics. 'o' stands in for a decimal point: 0o2 -> 0.2."""
    if s is None:
        return None
    try:
        # 'o' is the legacy decimal marker; '.' passes through untouched.
        return float(s.replace('o', '.'))
    except (ValueError, TypeError):
        return None


# Step must be a standalone underscore-delimited token (b14, c10, a2).
#
# The permissive form used elsewhere — ([A-Za-z])(\d+) with alpha lookarounds —
# matches 'H2' inside a gas spec when the filename has no real step, silently
# producing step='h2'. Anchoring to token boundaries removes that: every gas
# token starts with a digit, so it can never satisfy this pattern.
# Two filename conventions are in active use and both must parse:
#
#   0o4H2 / 80C / 100kPa            'o' stands in for a decimal point
#   0.4WH2 / 80.3Cell / 0.2WA       literal decimal, W/D wet-dry marker
#
# A number is therefore digits with an optional fractional part introduced by
# either '.' or 'o'.
_NUM = r'(\d+(?:[.o]\d+)?)'

# Step is an underscore-delimited token: its letters, digits, and an optional
# trailing letter. The letters run a to z, and past z the protocol carries on
# za to zz, then zza to zzz: any run of z's, then one letter (STEP_LETTERS;
# FC Durability's station-file reader and the page's parseStepOf and
# stationStepLetter read steps the same way, a .fcd file's taking any two
# letters as well). Their plain string order is run order: z, za, zz, zza.
# The z's and the trailing letter both matter — za1
# and za2, like b17b, b21b and b45b, are real steps, and without them they
# parse as no step at all, which collapses distinct measurements into one
# index unit.
#
# Deliberately not matched: other multi-letter prefixes such as Ramp0 or
# shutdown1. Allowing [A-Za-z]+ there would also match sample-name fragments
# like Gen2 or Rev2A, and allowing one to three letters, MEA7 or cm2. Those
# files carry no key_values, so the units they produce hold nothing the index
# needs to tell apart.
STEP_LETTERS = r'[Zz]*[A-Za-z]'
# A Scribner .fcd step file's letters: a station step's, or any two letters, as
# a .fcd step could have before steps ran past z.
FCD_STEP_LETTERS = r'(?:[A-Za-z]{2}|[Zz]*[A-Za-z])'
# The letters of a step FC Durability has filed, lower-cased: either of those.
FILED_STEP_LETTERS = r'(?:[a-z]{2}|z*[a-z])'
_STEP_RE = re.compile(rf'(?:^|_)({STEP_LETTERS}\d+[A-Za-z]?)(?=_|$)')

# A gas token may be followed by a meaningless 'B<n>' suffix (0.05WN2B3). It
# carries no information but must not block the match, so the boundary check
# admits it alongside end-of-string and ordinary delimiters.
_GAS_END = r'(?=$|[^A-Za-z0-9]|B\d)'

# Gas flows: number, optional wet/dry marker, species. 'Air' is tried before
# the bare 'A' abbreviation so 0.4WAir does not match as air with a stray 'ir'.
# The W/D marker is recognised but not recorded — it would add bytes to every
# gas-bearing unit, and the units it would disambiguate carry no key_values.
_GAS_PATTERNS = (
    ('H2_slpm', re.compile(_NUM + r'[WD]?H2' + _GAS_END)),
    ('N2_slpm', re.compile(_NUM + r'[WD]?N2' + _GAS_END)),
    ('O2_slpm', re.compile(_NUM + r'[WD]?O2' + _GAS_END)),
    ('Air_slpm', re.compile(_NUM + r'[WD]?(?:Air|A)' + _GAS_END)),
)


# Only these are treated as file extensions. os.path.splitext splits on the
# last dot, which in this domain is usually a decimal point: it turns
# '..._0.2WH2-0.2WA' into a stem ending '-0' and an "extension" of '.2WA',
# silently discarding a real gas flow. Matching known suffixes instead leaves
# the decimals alone.
_EXT_RE = re.compile(
    r'\.(png|jpg|jpeg|svg|pdf|json|csv|txt|tsv|fcd|xlsx|xls)$', re.IGNORECASE)


# Sample names carry the experiment date as a YYMMDD prefix. Anchored at the
# start so an embedded second date cannot win — 260511_Gen2-260506 is the 11th
# of May, not the 6th. The trailing boundary stops a longer digit run from
# being read as a date.
_RUN_DATE_RE = re.compile(r'^(\d{2})(\d{2})(\d{2})(?=[_\-]|$)')


def parse_run_date(sample_name: Optional[str]) -> Optional[str]:
    """Experiment date from a sample-name prefix, as an ISO date string.

    Returns None when there is no prefix or it is not a real calendar date, so
    absence is meaningful: the consumer knows the date was not recoverable and
    can fall back to the analysis timestamp itself rather than being handed an
    analysis date dressed up as an experiment date.

    Why this matters: the index timestamp records when a job was *processed*.
    All six live entries are stamped within two days of each other because they
    were analysed in a batch, while the cells were tested across two months.
    Trending against that axis plots queue order.
    """
    if not sample_name:
        return None
    m = _RUN_DATE_RE.match(str(sample_name))
    if not m:
        return None
    yy, mm, dd = (int(g) for g in m.groups())
    try:
        return datetime.date(2000 + yy, mm, dd).isoformat()
    except ValueError:
        return None          # e.g. month 34 — a number, but not a date


# Test stand, derived from the data format rather than plumbed through every
# analysis script. This mirrors the auto-detection in fuelcell_analysis exactly:
# an .fcd anywhere means Scribner, otherwise delimited text means FCTS. It
# reflects the file format, so a run whose stand parameter was overridden by
# hand could disagree — in practice the format and the stand go together.
# Characters Windows forbids in a file or directory name. Sample names become
# folder and file names downstream, so a name carrying one produces files that
# cannot be written or opened on Windows. Defined here rather than beside the
# upload endpoint because rename has to apply the same rule, and two copies of
# what a sample may be called would drift apart.
FORBIDDEN_NAME_CHARS = '<>:"/\\|?*'


def name_error(name: Any) -> Optional[str]:
    """Why this sample name is unusable, or None."""
    if name is None:
        return None
    text = str(name)
    if not text.strip():
        return None                      # empty is allowed; it gets derived
    bad = sorted({c for c in text if c in FORBIDDEN_NAME_CHARS})
    if bad:
        return (f'Sample name cannot contain {" ".join(bad)} — '
                f'these characters are not allowed in Windows file names.')
    if any(ord(c) < 32 for c in text):
        return 'Sample name cannot contain control characters.'
    return None


_SCRIBNER_EXT = {'.fcd'}
_FCTS_EXT = {'.csv', '.txt', '.tsv'}

# The stands in service. The number is an identifier, not a behavioural
# distinction: Scribner 2 parses exactly as Scribner 1 does. Declaring both at
# once means the stand is recorded with the run instead of being reconstructed
# later from a file extension, which only ever recovered the family.
STAND_OPTIONS = ('Scribner 1', 'Scribner 2',
                 'FCTS 1', 'FCTS 2', 'FCTS 3', 'FCTS 4')

# Filter-only values selecting every stand in a family, including runs recorded
# before stands were numbered. This is the inverse of the behaviour dropped
# earlier — there, a bare-family *entry* answered a numbered *filter*, which
# made 'Scribner 1' mean "ran on stand 1, plus some that might have". Here the
# filter is the wildcard and says so in its own name, so nothing is implied
# about which stand a run came from.
STAND_FAMILY_FILTERS = ('All Scribner', 'All FCTS')


def is_family_filter(selected: Any) -> Optional[str]:
    """The family an 'All …' filter selects, or None if it is not one."""
    text = str(selected or '').strip()
    for family in ('Scribner', 'FCTS'):
        if text == f'All {family}':
            return family
    return None

# Legacy values: the numeric codes the analysis scripts take, and the bare
# family names written before stands were numbered.
_STAND_FAMILY_BY_INDEX = {0: 'Scribner', 1: 'FCTS'}


def stand_family(value: Any) -> Optional[str]:
    """'Scribner' or 'FCTS' from any accepted form, else None.

    Accepts a numbered stand ('FCTS 3'), a bare family ('FCTS'), and the
    numeric codes the scripts have always used ('0', 0, '1', 1).
    """
    if value is None or value == '':
        return None
    text = str(value).strip()
    if text in ('0', '1'):
        return _STAND_FAMILY_BY_INDEX[int(text)]
    lowered = text.lower()
    for family in ('Scribner', 'FCTS'):
        if lowered.startswith(family.lower()):
            return family
    return None


def stand_index(value: Any, default: int = 0) -> int:
    """The 0/1 code the analysis scripts parse with.

    The number after the family is deliberately ignored — a stand's identity
    does not change how its files are read, which is the whole point of
    letting the two be declared together.
    """
    family = stand_family(value)
    if family is None:
        return default
    return 0 if family == 'Scribner' else 1


def stand_matches(entry_stand: Any, selected: Any) -> bool:
    """Whether an entry's recorded stand satisfies a filter selection.

    Exact. A bare family is its own value, not a wildcard over the numbered
    stands in it: an entry recorded as 'Scribner' appears under 'Scribner' and
    nowhere else. Earlier this matched any Scribner stand, which was useful
    while every legacy run was unnumbered, but it made a numbered filter answer
    "these ran on that stand, plus some that might have" — and once stands are
    being backfilled deliberately, that is the wrong answer.

    Nothing becomes unfilterable: `index_facets` offers any bare family still
    present in the data as its own option, so those entries stay reachable and
    the option disappears once the last of them is numbered.

    The exception is deliberate and named: 'All Scribner' and 'All FCTS' select
    every stand in a family, numbered or not.
    """
    if not selected:
        return True
    if not entry_stand:
        return False
    family = is_family_filter(selected)
    if family:
        return stand_family(entry_stand) == family
    return str(entry_stand).strip() == str(selected).strip()


def parse_stand(input_files: Optional[List[str]]) -> Optional[str]:
    """'Scribner', 'FCTS', or None when the files say nothing useful."""
    exts = {os.path.splitext(str(f))[1].lower() for f in (input_files or [])}
    exts = {e for e in exts if e}
    if not exts:
        return None
    if exts & _SCRIBNER_EXT:
        return 'Scribner'
    if exts <= _FCTS_EXT:
        return 'FCTS'
    return None


def json_safe(value: Any) -> Any:
    """Coerce a structure into something that is valid JSON.

    Non-finite numbers become None and numpy scalars become their Python
    equivalents. JSON has no NaN or Infinity: emitting them produces a literal
    no browser will parse, and refusing to emit them would throw away an entire
    run over one failed fit. Nulling the offending value keeps the key visible
    and everything around it intact.
    """
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, int):
        return value
    item = getattr(value, 'item', None)
    if callable(item):
        try:
            return json_safe(item())
        except Exception:
            pass
    tolist = getattr(value, 'tolist', None)
    if callable(tolist):
        try:
            return json_safe(tolist())
        except Exception:
            pass
    return str(value)


def _strip_extension(basename: str) -> str:
    return _EXT_RE.sub('', basename)


# Every output a job keeps is renamed {sample name}-{script's short label}-{its own name} by the server
# (app.main._run_job; {short label}-{name} for a job with no sample name), so a stored plot's name starts with its
# sample's. Its conditions are the script's own name's: read past the prefix (output_name), or a sample named with a
# step-shaped token (261210_CT9_Q4_BOL) gives every plot of its runs that step, and a run with no sample name, named
# for its first file, that file's step. The short labels as scripts.SCRIPT_SHORT has them (test_steps checks).
OUTPUT_SHORTS = ('ECSA', 'EIS', 'H2Xover', 'PolCurve', 'PolCurveDown', 'PolCurveHFRcmp', 'OCV', 'Activation',
                 'Cleaning', 'FCDurability', 'ElxPolCurve', 'ElxDurability', 'FCAnalysis', 'Comparison')
_OUTPUT_SHORT = '(?:' + '|'.join(re.escape(s) for s in OUTPUT_SHORTS) + ')'
# A short label between hyphens, or one that starts the name: where a job's prefix can end.
_OUTPUT_CUT_RE = re.compile(rf'(?:^|-)({_OUTPUT_SHORT})(?=-)')
# The electrolyzer scripts' labels: a plot whose prefix names one is an electrolyzer script's.
_ELX_SHORTS = ('ElxPolCurve', 'ElxDurability')


def _output_cuts(name: str) -> List[Tuple[str, int]]:
    """Each short label of OUTPUT_SHORTS between hyphens in a stored plot's name, or starting it, with where the
    name after it starts."""
    return [(m.group(1), m.end() + 1) for m in _OUTPUT_CUT_RE.finditer(name)]


def output_name(name: str) -> str:
    """A stored plot's name as its script wrote it: the job's prefix, {sample}-{short label}-, taken off.

    The prefix ends after the name's one short label between hyphens. Any other name is left whole, read as every
    plot was before December 2026: with two or more, one is in a sample's name (CT9-EIS-Q4_BOL) or a file's
    (..._Hold-OCV-...), and which ends the prefix can't be told; with none, the name has no prefix this list knows.
    Read from the name alone, never with the record's sample name: a sample renamed, or merged with another, keeps
    its plots' names, and their reading must not change with it."""
    name = str(name or '')
    cuts = _output_cuts(name)
    return name[cuts[0][1]:] if len(cuts) == 1 else name


def written_by_electrolyzer(name: str) -> bool:
    """Whether a stored plot's job's prefix names an electrolyzer script (...-ElxPolCurve-...), whatever type it was
    stored under: those of Jul 27 were typed as fuel-cell plots (PRE_ELX_TYPES)."""
    return any(short in _ELX_SHORTS for short, _ in _output_cuts(str(name or '')))


def reading_name(name: str) -> str:
    """The part of a stored plot's name its conditions, and its row's label, are read from: past the job's prefix
    (output_name). An electrolyzer script's plot is read whole, as it always was: its scripts declare their cells,
    and the re-filing of legacy ones (normalise_electrolyzer, _legacy_steps) was written for that reading."""
    name = str(name or '')
    return name if written_by_electrolyzer(name) else output_name(name)


def name_conditions(name: str) -> Dict[str, Any]:
    """A stored plot's conditions as its name gives them (parse_conditions), read from reading_name."""
    return parse_conditions(reading_name(os.path.basename(str(name or ''))))


def parse_conditions(filename: str) -> Dict[str, Any]:
    """Extract experimental conditions encoded in a plot filename.

    A name as a script wrote it, or a file label: a stored plot's name is read with name_conditions, which takes its
    job's prefix off first.

    Key names are normalised for the data contract — unit-suffixed and
    self-documenting, rather than the bare forms used internally by
    compare_polcurves.

    Possible keys: step, T_C, RH_pct, P_value, P_unit,
                   H2_slpm, Air_slpm, N2_slpm, O2_slpm, V_setpoint
    All are optional; sparse results are expected and correct.
    """
    if not filename:
        return {}
    name = _strip_extension(os.path.basename(filename))
    cond: Dict[str, Any] = {}

    m = _STEP_RE.search(name)
    if m:
        cond['step'] = m.group(1).lower()

    # '80C' and '80.3Cell' are the same field in two conventions.
    m = re.search(_NUM + r'C(?:ell)?(?![A-Za-z])', name)
    if m and (v := _num(m.group(1))) is not None:
        cond['T_C'] = v

    m = re.search(_NUM + r'RH', name, re.IGNORECASE)
    if m and (v := _num(m.group(1))) is not None:
        cond['RH_pct'] = v

    m = re.search(_NUM + r'\s*(kPa|barg|psi|bar)', name, re.IGNORECASE)
    if m and (v := _num(m.group(1))) is not None:
        cond['P_value'] = v
        cond['P_unit'] = m.group(2)

    for key, pat in _GAS_PATTERNS:
        m = pat.search(name)
        if m and (v := _num(m.group(1))) is not None:
            cond[key] = v

    # Voltage setpoint: a whole number + V, not adjacent to letters (excludes
    # 'mV', 'kV'). The number must start the token: without the digit and '.'
    # exclusions the search resumes mid-number, so 'V_dc1.250V' — whose real
    # start is blocked by the 'c' — read as 250 V and split one electrolyzer
    # EIS unit into one per spectrum.
    m = re.search(r'(?<![A-Za-z0-9.])' + _NUM + r'V(?![A-Za-z])', name)
    if m and (v := _num(m.group(1))) is not None:
        cond['V_setpoint'] = v

    return cond


def plot_conditions(plot_name: str,
                    sidecar: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Conditions for one stored plot: its filename (past its job's prefix, name_conditions), then what its script
    declared.

    A script that knows its own conditions declares them in the sidecar's
    metadata. That is the only source when the output filename encodes none,
    and it wins over the filename guess wherever both exist, because the
    script is the authority on what it just measured. The electrolyzer scripts
    declare the cell id as the step, plus temperature and pressure or hold
    current. A declared step is normalised (see `normalise_step`).

    The detail record files a new plot by this; stored plots are keyed by
    `stored_plot_keys`, which reads the same declarations.
    """
    # An electrolyzer plot's name is read whole, as it always was (reading_name): by its type here, by its
    # job's prefix there.
    elx = registry.family(plot_bucket((sidecar or {}).get('plot_type', ''))) == 'elx'
    cond = parse_conditions(plot_name) if elx else name_conditions(plot_name)
    declared = ((sidecar or {}).get('metadata') or {}).get('conditions')
    if isinstance(declared, dict) and declared:
        cond = {**cond, **declared}
        step = normalise_step(cond.get('step'))
        if step:
            cond['step'] = step
        else:
            cond.pop('step', None)
    return cond


_STEP_UNSAFE = re.compile(r'[^a-z0-9_-]+')

# FC Durability files every measurement of its characterizations (pol curve,
# crossover, EIS, ECSA, break-in) under a step that says when it was taken and
# which step of the protocol it was: 'bol-a4' before the first hold,
# '150h-c40' after 150 hold hours ('20_84h-c22' after 20.84 h), and '-2', '-3'
# after a name that would otherwise repeat (fc_durability_analysis.
# measurement_steps). The part before the first '-' is its characterization:
# the store keeps each characterization's plot data in a bin of its own
# (split_sidecars), and a durability re-run replaces every one of them
# (displaced_by). The protocol step's letters are those of a step file FC
# Durability reads (FILED_STEP_LETTERS): no other run of letters, so a step that
# only looks like one -- an electrolyzer cell typed bol-mea1 -- is never taken
# for a measurement and displaced with the durability account.
CHAR_STEP_RE = re.compile(rf'^(bol|\d+(?:_\d+)?h)-({FILED_STEP_LETTERS}\d+[a-z]?)(?:-(\d+))?$')


def char_block(step: Any) -> str:
    """The characterization a durability measurement's step names ('bol',
    '150h'), or '' for any other step."""
    m = CHAR_STEP_RE.match(str(step or ''))
    return m.group(1) if m else ''


def char_token(step: Any) -> str:
    """The protocol step inside a durability measurement's step ('c40' of
    '150h-c40'), or ''."""
    m = CHAR_STEP_RE.match(str(step or ''))
    return m.group(2) if m else ''


# Letters as CHAR_STEP_RE reads them (c3, ab3, za3, zza1).
_BARE_STEP_RE = re.compile(rf'^({FILED_STEP_LETTERS})0*(\d+)([a-z]?)$')


def bare_step(step: Any) -> str:
    """A plain step as a durability measurement's names it, the number without
    leading zeros ('c3' for 'c03'); '' for one that is not a protocol step."""
    m = _BARE_STEP_RE.match(str(step or '').lower())
    return f'{m.group(1)}{int(m.group(2))}{m.group(3)}' if m else ''


def normalise_step(value: Any) -> str:
    """A declared step as the record keeps it: lower case, and only letters,
    digits, '_' and '-', any other run of characters becoming one '-'.

    Steps parsed from filenames already have that shape. A declared one can
    come from free text — the electrolyzer cell id is typed on the form — and
    it ends up in the index, in filenames and in the views' markup (Trends
    puts steps inside inline handlers), so it is reduced to a form that is
    inert in all three. The electrolyzer script applies the same function to
    the cell id it stamps and puts in filenames, so the two always agree.
    """
    return _STEP_UNSAFE.sub('-', str(value or '').strip().lower()).strip('-')


# ─────────────────────────────────────────────────────────────────────
#  Buckets
# ─────────────────────────────────────────────────────────────────────

def plot_bucket(plot_type: str) -> str:
    """Map a sidecar plot_type to its characterization bucket."""
    pt = (plot_type or 'other').lower()
    # Every FC Durability plot goes to one bucket. Without this each plot type
    # would be a bucket of its own, the summary row (Analysis 'fc_durability')
    # would belong to none of them, and it would duplicate on every re-push.
    # Checked first so no later rule (the crossover test takes any type
    # containing 'h2x') can claim one.
    if pt.startswith('fcdur'):
        return 'fc_durability'
    if pt.startswith('activation'):
        return 'activation'
    if pt.startswith('cleaning'):
        return 'cleaning'
    if pt.startswith('crossover') or 'h2x' in pt:
        return 'crossover'
    # Electrolyzer plots carry their own buckets. Both benches produce a
    # polarization sweep and an impedance spectrum, and without this an
    # electrolyzer run would share the (polcurve, step) merge unit with a fuel
    # cell run on the same sample — each silently replacing the other — while
    # every elx_* plot type would otherwise become a bucket of its own.
    # Checked ahead of the generic prefixes because 'elx_eis_fit' would
    # otherwise never reach here. The catalyst-layer (CLR) analysis is fitted
    # from the impedance spectra, so elx_clr_* joins the EIS bucket rather than
    # the fuel-cell 'CLR' one.
    if pt.startswith('elx'):
        if 'eis' in pt or 'nyquist' in pt or 'clr' in pt:
            return 'elx_eis'
        return 'elx_polcurve'
    if pt.startswith('eis') or pt.startswith('nyquist'):
        return 'eis'
    if pt.startswith('ecsa'):
        return 'ecsa'
    if pt.startswith('ocv'):
        return 'ocv'
    if pt.startswith('polcurve') or pt in ('losses_vs_cycle', 'j_vs_cycle',
                                            'model_fit', 'ir_correction'):
        return 'polcurve'
    if pt.startswith('durability'):
        return 'durability'
    if pt.startswith('clr') or pt.startswith('coth'):
        return 'CLR'
    return ''.join(c if c.isalnum() or c in '-_' else '_' for c in pt) or 'other'


# ─────────────────────────────────────────────────────────────────────
#  key_values whitelist
# ─────────────────────────────────────────────────────────────────────

# analysis -> [(canonical name, candidate source keys, checked in order)].
# Summary scalars (tier 1) are consulted before parsed plot annotations, so a
# value taken from the results dict always wins over one scraped from display
# text. This is what makes 'Average ECSA' correct without depending on the
# malformed H_UPD readout box.
#
# Derived from the registry, which is also what the views read, so what the
# index promotes and how it is labelled cannot drift apart. Edit entries there.
KEY_VALUES: Dict[str, List[Tuple[str, List[str]]]] = registry.key_value_sources()

# Units are implied per canonical key; the {value, unit} form lives in the
# detail bin. Documented so consumers are not guessing — and derived from the
# same registry entries.
KEY_VALUE_UNITS: Dict[str, str] = registry.key_value_units()


def _scalar(v: Any) -> Optional[float]:
    """Reduce a metric value to a bare number, or None if it isn't usable.

    Non-finite values are rejected rather than promoted. A NaN is not a
    measurement, and carrying one into the index would break every consumer:
    JSON has no representation for it, so it renders as an invalid literal
    that a browser refuses to parse.
    """
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        n = float(v)
    elif isinstance(v, dict) and isinstance(v.get('value'), (int, float)):
        n = float(v['value'])
    else:
        return None
    return n if math.isfinite(n) else None


def _row_step(row: Dict[str, Any]) -> str:
    """The step a summary row declares for itself, normalised, or ''."""
    return normalise_step(row.get('step'))


def label_in_name(label: str, name: str) -> bool:
    """Whether a summary row's label is in a plot's name as the scripts put it
    there ('polcurve_<label>'): starting a part of the name, at its start or
    after a character that is no letter or digit. Found anywhere, one step's
    label is inside a later step's plot name of the same file name otherwise
    (a1's in za1's, za1's in zza1's), and its row would lend that plot its
    values. Looked for past the job's prefix (reading_name): a job with no
    sample name is named for its first file, whose label would otherwise be in
    every plot's name."""
    if not label:
        return False
    name = reading_name(name)
    i = name.find(label)
    while i >= 0:
        if i == 0 or not (name[i - 1].isascii() and name[i - 1].isalnum()):
            return True
        i = name.find(label, i + 1)
    return False


def _rows_for_unit(summary: Optional[Any], bucket: str,
                   plot_names: List[str],
                   step: Optional[str] = None,
                   sole: Optional[str] = None) -> List[Dict[str, Any]]:
    """Summary rows belonging to one analysis unit.

    A batch run produces one summary row per input file, and an index entry has
    one unit per (analysis, step, conditions). Without this matching, flattening
    every row together makes the first file's values stand in for all of them —
    so a five-polcurve Full Analysis would report the same OCV and j@V under
    every step. Rows are matched by label appearing in one of the unit's plot
    names, which is how the analysis scripts construct those names, where it
    starts a part of the name (label_in_name).

    The electrolyzer analyses whose units are cells (elx_polcurve, elx_eis)
    match on the step their rows declare instead ('step': 'a1', blank for a
    run that named no cell), which is exact where a label is a guess: a row
    belongs to its cell's unit and to no other, so two cells under one sample
    each get their own values. A row with no step at all was written under
    the old rules; it is matched as before only when the unit is its record's
    one cell (`sole`), since otherwise its cell cannot be told and the
    single-candidate rule would hand it to whichever cell asked first.
    """
    rows = summary if isinstance(summary, list) else ([summary] if summary else [])
    rows = [r for r in rows if isinstance(r, dict)
            and (not r.get('Analysis') or r.get('Analysis') == bucket)]
    if step is not None and _stepped_elx(bucket):
        own = [r for r in rows if 'step' in r and _row_step(r) == str(step)]
        if own or sole is None or str(step) != sole:
            return own
        rows = [r for r in rows if 'step' not in r]
    else:
        rows = [r for r in rows if not _row_step(r)]

    matched: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        row_bucket = row.get('Analysis')
        if row_bucket and row_bucket != bucket:
            continue
        label = str(row.get('Label') or row.get('label') or '')
        if label and any(label_in_name(label, pn) for pn in plot_names):
            matched.append(row)
    if matched:
        return matched

    # No label matched. A single candidate row for this bucket is unambiguous —
    # a one-file run whose label simply does not appear in the plot name — so
    # use it. With several candidates there is no way to tell which belongs
    # here, and guessing would reintroduce the misattribution this exists to
    # prevent, so report nothing.
    candidates = [r for r in rows if isinstance(r, dict)
                  and (not r.get('Analysis') or r.get('Analysis') == bucket)]
    return candidates if len(candidates) == 1 else []


def _summary_lookup(summary: Optional[Any]) -> Dict[str, Any]:
    """Flatten summary rows into one key -> value map.

    Accepts a list of row dicts (the shape run_batch already builds) or a single
    dict. Earlier rows win, so this is only unambiguous once rows have been
    narrowed to a single analysis unit by _rows_for_unit.
    """
    flat: Dict[str, Any] = {}
    if not summary:
        return flat
    rows = summary if isinstance(summary, list) else [summary]
    for row in rows:
        if not isinstance(row, dict):
            continue
        for k, v in row.items():
            if k not in flat:
                flat[k] = v
    return flat


def _round_sig(v: float, sig: int = 6) -> float:
    """Round to significant figures, not decimal places.

    Index entries are size-sensitive: an unrounded 0.8992422222222223 costs 18
    characters against 0.899242 for eight. Rounding by decimal places would
    destroy small magnitudes — j0 at 1.2e-06 would collapse to 1e-06 — so this
    works in significant figures instead.
    """
    if v == 0 or not math.isfinite(v):
        return v
    return round(v, -int(math.floor(math.log10(abs(v)))) + (sig - 1))


def build_key_values(bucket: str, values: Dict[str, Any],
                     summary_flat: Dict[str, Any]) -> Dict[str, float]:
    """Promote whitelisted metrics for one analysis unit into the index.

    Summary scalars (tier 1) take precedence over metrics parsed from plot
    annotations — every candidate name is tried against the summary before any
    is tried against the parsed values. Checking source-by-source rather than
    name-by-name matters: the parsed values often carry the display-form name
    ('V @ 1 A/cm²') while the summary carries the results-dict name
    ('V_at_1Acm2'), so a name-ordered search would silently prefer the
    lower-precision annotation.
    """
    out: Dict[str, float] = {}
    for canonical, candidates in KEY_VALUES.get(bucket, []):
        chosen: Optional[float] = None
        for source in (summary_flat, values):
            for src in candidates:
                if src in source:
                    n = _scalar(source[src])
                    if n is not None:
                        chosen = n
                        break
            if chosen is not None:
                break
        if chosen is not None:
            out[canonical] = _round_sig(chosen)
    return out


# ─────────────────────────────────────────────────────────────────────
#  Sidecar loading and metric extraction
# ─────────────────────────────────────────────────────────────────────

def load_sidecars(output_dir: Path) -> Dict[str, Dict[str, Any]]:
    """Load every sidecar JSON under output_dir, keyed by plot name.

    Sidecars originating from comparison output are skipped — see the
    comparison-exclusion note at the top of this module.
    """
    out: Dict[str, Dict[str, Any]] = {}
    output_dir = Path(output_dir)
    if not output_dir.exists():
        return out
    for path in sorted(output_dir.rglob('*.json')):
        if '_plot_data' not in path.parts:
            continue
        try:
            with open(path, 'r') as f:
                sidecar = json.load(f)
        except Exception:
            continue
        if not isinstance(sidecar, dict):
            continue
        if _is_comparison_sidecar(path.stem, sidecar):
            continue
        out[path.stem] = sidecar
    return out


def extract_values(sidecar: Dict[str, Any]) -> Dict[str, Any]:
    """Pull metrics from a sidecar's text annotations and labelled ref lines."""
    values: Dict[str, Any] = {}
    for ax in sidecar.get('data', {}).get('axes', []):
        if ax.get('is_twin'):
            continue
        for txt in ax.get('texts', []):
            values.update(parse_metric_kv(txt.get('text', '')))
        for ref in ax.get('axhlines', []) + ax.get('axvlines', []):
            label = (ref.get('label') or '').strip()
            if label and '=' in label:
                values.update(parse_metric_kv(label))
    return values


# ─────────────────────────────────────────────────────────────────────
#  Detail record
# ─────────────────────────────────────────────────────────────────────

def build_detail_record(*, job_id: str, sample_name: Optional[str], script: str,
                        timestamp: str, input_files: Optional[List[str]],
                        output_dir: Path,
                        summary: Optional[Any] = None,
                        stand: Optional[str] = None,
                        include_sidecars: bool = True,
                        compress_sidecars: bool = True,
                        fc_deaths: Optional[Dict[str, Any]] = None,
                        params: Optional[Dict[str, Any]] = None,
                        file_digests: Optional[Dict[str, Any]] = None,
                        by: Optional[str] = None,
                        by_name: Optional[str] = None,
                        sent: Optional[str] = None) -> Dict[str, Any]:
    """Assemble the schema-2 detail bin body for one completed job.

    `fc_deaths`: an FC Durability analysis's death table, which an admin's
    dismissal of a false death is applied to (deaths.py).

    `params`: the settings the run was analysed with, as `stored_params` keeps
    them; `file_digests`: {input file: content digest}, kept only as their
    signature (`content_sig`): one digest per file per run would grow a
    re-pushed FC Durability record by tens of kB a push. Both describe this
    one run, so a merge moves them into its entry in `jobs` (`job_entry`).

    `by`, `by_name`: who analysed the run, as the sign-in has them (the email,
    kept in lower case, and the name). Kept the same way, from December 2026;
    a run analysed without a sign-in (SIGNIN=off) carries neither.

    `sent`: when the run was sent to be analysed, as `timestamp` is written.
    Kept the same way where it is earlier: its settings were chosen then
    (sample_build).

    metrics is nested bucket -> plot -> {conditions, values}. Each plot carries
    its own conditions, so no blending occurs across differing setpoints.

    Top-level `conditions` is a convenience for the single-condition case: it is
    populated only when every plot resolves to an identical condition set, and is
    None otherwise. Consumers must fall through to the per-plot blocks when it is
    None rather than assume a run-wide condition.

    Raises
    ------
    ValueError
        If `script` is a comparison script. Callers are expected to filter these
        out first; reaching here means a caller-side bug, so this fails loudly
        rather than silently writing derived data into the store.
    """
    if is_comparison_script(script):
        raise ValueError(
            f"refusing to build a record for comparison script {script!r} — "
            "comparison output is derived from runs already persisted"
        )

    sidecars = load_sidecars(output_dir)

    metrics: Dict[str, Dict[str, Any]] = {}
    condition_sets: List[str] = []

    for plot_name, sidecar in sidecars.items():
        bucket = plot_bucket(sidecar.get('plot_type', 'unknown'))
        conditions = plot_conditions(plot_name, sidecar)
        values = extract_values(sidecar)
        metrics.setdefault(bucket, {})[plot_name] = {
            'conditions': conditions,
            'values': values,
        }
        # Only plots that actually encode conditions participate in the
        # uniformity test. Aggregate views — batch overlays, stitched
        # timelines — carry no conditions in their filename, and absence of
        # information is not a differing condition.
        if conditions:
            condition_sets.append(json.dumps(conditions, sort_keys=True))

    uniform = (len(set(condition_sets)) == 1) if condition_sets else False
    top_conditions = json.loads(condition_sets[0]) if uniform else None

    record: Dict[str, Any] = {
        'schema': SCHEMA_VERSION,
        'job_id': job_id,
        'sample_name': sample_name or '',
        'script': script,
        'timestamp': timestamp,
        'input_files': list(input_files or []),
        'metrics': metrics,
        'conditions': top_conditions,
    }
    if summary:
        record['summary'] = summary
    if isinstance(params, dict) and params:
        record['params'] = json_safe(params)
    csig = content_signature(file_digests) if isinstance(file_digests, dict) else ''
    if csig:
        record['content_sig'] = csig
    who = person_email(by)
    if who:
        record['by'] = who
        name = person_name(by_name)
        if name:
            record['by_name'] = name
    if sent and str(sent) < timestamp:
        record['sent'] = str(sent)
    if isinstance(fc_deaths, dict):
        record['fc_deaths'] = json_safe(fc_deaths)
    # A declared stand carries the number; the derived one only ever recovers
    # the family from a file extension, so it is the fallback.
    declared = stand_family(stand) and str(stand).strip()
    if declared:
        record['stand'] = declared
    if include_sidecars and sidecars:
        record['sidecars'] = (encode_sidecars(sidecars) if compress_sidecars
                              else sidecars)
        # Per-bucket accounting travels with the record so the space consumers
        # are visible without having to decompress and re-measure.
        record['sidecar_bytes_by_bucket'] = sidecar_bucket_sizes(sidecars)
    return record


# ─────────────────────────────────────────────────────────────────────
#  Index entry
# ─────────────────────────────────────────────────────────────────────

def _analysis_units(metrics: Dict[str, Dict[str, Any]],
                    summary: Optional[Any] = None,
                    used: Optional[Set[int]] = None) -> List[Dict[str, Any]]:
    """Collapse plots into distinct (Analysis, step, Conditions) units.

    Several plots from one characterization at one setpoint — say a polcurve and
    its Tafel panel — become a single unit with their values merged.

    `used`, when given, collects the id() of every summary row a unit takes
    its values from (see unplaced_rows).
    """
    grouped: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    order: List[Tuple[str, str, str]] = []

    for bucket, plots in metrics.items():
        # A plot of the whole batch at once (registry batch_plot, December
        # 2026: the activation's stitched timeline) is a unit of its own,
        # promoting nothing (below), whatever a file's plot beside it lacks.
        batch = (registry.ANALYSES.get(bucket) or {}).get('batch_plot')
        for plot_name, entry in plots.items():
            conditions = dict(entry.get('conditions') or {})
            step = conditions.pop('step', '')
            is_batch = bool(batch) and re.search(r'(?:^|-)' + re.escape(batch) + r'$', str(plot_name)) is not None
            key = ((bucket, '', '#batch') if is_batch
                   else (bucket, step, json.dumps(conditions, sort_keys=True)))
            if key not in grouped:
                grouped[key] = {'Analysis': bucket, 'step': '' if is_batch else step,
                                'Conditions': {} if is_batch else conditions, '_values': {},
                                '_plots': [], '_batch': is_batch}
                order.append(key)
            grouped[key]['_values'].update(entry.get('values') or {})
            grouped[key]['_plots'].append(plot_name)

    # The record's one electrolyzer cell, if it has exactly one: the only unit
    # an old row that names no cell can safely be given to.
    cells = {g['step'] for g in grouped.values() if _stepped_elx(g['Analysis'])}
    sole = next(iter(cells)) if len(cells) == 1 else None

    built: List[Dict[str, Any]] = []
    for key in order:
        g = grouped[key]
        unit: Dict[str, Any] = {
            'Analysis': g['Analysis'],
            'step': g['step'],
            'Conditions': g['Conditions'],
        }
        # Narrow the summary to this unit before flattening, so each step
        # reports its own file's values rather than the first file's.
        rows = _rows_for_unit(summary, g['Analysis'], g['_plots'], g['step'],
                              sole)
        if used is not None:
            used.update(id(r) for r in rows)
        # A plot of the whole batch promotes nothing: the activation's stitched
        # timeline reads the largest j_max of all its files, which is no
        # step's. Without values it is index noise, dropped below.
        kv = {} if g['_batch'] else build_key_values(g['Analysis'], g['_values'],
                                                       _summary_lookup(rows))
        if kv:
            unit['key_values'] = kv
        built.append(unit)

    # Aggregate plots — batch overlays, comparison views — have no step, no
    # conditions and no promoted values, so they add an empty unit that is pure
    # index noise. Drop those, but only when the bucket already has a real unit:
    # a characterization whose filenames simply encode nothing (a bare cleaning
    # run, say) must still be represented.
    informative = {u['Analysis'] for u in built
                   if u['step'] or u['Conditions'] or u.get('key_values')}
    built = [u for u in built
             if u['step'] or u['Conditions'] or u.get('key_values')
             or u['Analysis'] not in informative]

    return _trim_conditions(built)


def unplaced_rows(record: Dict[str, Any]) -> List[int]:
    """Positions of the summary rows no index unit takes values from.

    For reporting what the index cannot show — an electrolyzer row written
    under the old rules, in a record whose old runs were on several cells.
    """
    summary = record.get('summary')
    rows = summary if isinstance(summary, list) else ([summary] if summary else [])
    used: Set[int] = set()
    _analysis_units(record.get('metrics', {}), rows, used)
    return [i for i, r in enumerate(rows) if isinstance(r, dict) and id(r) not in used]


def _trim_conditions(units: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Drop Conditions from units that promote no key_values.

    Those units exist to say "this run included an OCV analysis at step b18";
    the conditions behind them are already in the detail bin, per plot, which is
    what run detail reads. Carrying them in the index costs ~110 B each on the
    populated naming convention for something nothing queries.

    Safe only because steps now parse. Conditions previously did part of the
    work of telling units apart — b17b and b20b both failed to yield a step and
    were separated solely by their RH values differing. With steps parsing,
    (Analysis, step) is sufficient identity, so the conditions are redundant
    rather than load-bearing.

    Units that lose their Conditions are then re-merged on (Analysis, step),
    since two units differing only by a field that is no longer emitted would
    otherwise appear as indistinguishable duplicates.
    """
    out: List[Dict[str, Any]] = []
    seen: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for u in units:
        if u.get('key_values'):
            out.append(u)
            continue
        key = (u['Analysis'], u['step'])
        if key in seen:
            continue                      # already represented
        slim = {'Analysis': u['Analysis'], 'step': u['step']}
        seen[key] = slim
        out.append(slim)
    return out


# ─────────────────────────────────────────────────────────────────────
#  What a run was analysed from and with
# ─────────────────────────────────────────────────────────────────────
#
# Kept per run in a record's `jobs`, so the admin's duplicate scan can tell a
# re-upload of the same files from a different measurement, and say which
# setting changed between two analyses of the same data. Runs stored before
# this carry none of it; their files are still in `input_files`.

# Signature length in hex characters: 40 bits, so two different sets of files
# share one by chance about once in a trillion pairs.
SIG_HEX = 10
# Content digest of one input file, in hex characters.
DIGEST_HEX = 16
# Signatures an index entry keeps, newest last: one per run, so a sample
# re-run many times does not grow its entry without bound.
MAX_ENTRY_SIGS = 12
# Settings a form declares that are not settings of the analysis. The stand is
# stored on its own (`stand`).
NOT_SETTINGS = {'sample_name', 'image_format', 'stand'}


def input_file_keys(input_files: Optional[List[Any]]) -> List[str]:
    """Each input file as compared across uploads, sorted and deduplicated.

    The path with its separators made '/' and lowercased, less the folders
    every file shares: a zip whose top folder is named after the sample, and
    the same files picked one by one, give the same keys. Folders below that
    are kept, so BOL/pol.csv and EOL/pol.csv stay two files.
    """
    paths = []
    for f in input_files or []:
        text = str(f or '').replace('\\', '/').strip().lower()
        if ' / ' in text:
            # 'sample / file', as comparison jobs list theirs.
            text = text.split(' / ')[-1]
        parts = [x for x in text.split('/') if x not in ('', '.')]
        if parts:
            paths.append(parts)
    if not paths:
        return []
    shared = 0
    shortest = min(len(x) for x in paths)
    while (shared < shortest - 1
           and len({x[shared] for x in paths}) == 1):
        shared += 1
    return sorted({'/'.join(x[shared:]) for x in paths})


def files_signature(input_files: Optional[List[Any]]) -> str:
    """A signature of a set of input files by their names ('' for none)."""
    keys = input_file_keys(input_files)
    if not keys:
        return ''
    return hashlib.sha256('\n'.join(keys).encode('utf-8')).hexdigest()[:SIG_HEX]


def content_signature(digests: Optional[Dict[str, Any]]) -> str:
    """A signature of a set of input files by their contents ('' for none)."""
    vals = sorted({str(v) for v in (digests or {}).values() if v})
    if not vals:
        return ''
    return hashlib.sha256('\n'.join(vals).encode('utf-8')).hexdigest()[:SIG_HEX]


def file_digest(content: bytes) -> str:
    """The content digest an input file is stored with."""
    return hashlib.sha256(content).hexdigest()[:DIGEST_HEX]


# The longest text a setting is stored with.
MAX_SETTING_TEXT = 80


def stored_params(params: Optional[Dict[str, Any]],
                  declared: Optional[Dict[str, str]]) -> Dict[str, Any]:
    """The settings a run was analysed with, as stored.

    `declared` is {key: type} from the script's form: only those keys are kept,
    less the ones that are not settings of the analysis (NOT_SETTINGS). A
    number field is stored as a number, or not at all when it does not read as
    one; anything else as a short text or a true/false.
    """
    out: Dict[str, Any] = {}
    for key in sorted(declared or {}):
        if key in NOT_SETTINGS or key not in (params or {}):
            continue
        value, kind = params[key], (declared or {}).get(key)
        if isinstance(value, bool):
            out[key] = value
            continue
        if kind == 'number':
            try:
                num = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(num):
                out[key] = num
            continue
        if isinstance(value, (int, float)):
            if math.isfinite(float(value)):
                out[key] = value
            continue
        text = str(value if value is not None else '').strip()
        if text:
            out[key] = text[:MAX_SETTING_TEXT]
    return out


# ─── A sample's cell build (December 2026) ───────────────────────────
# The menu's forms record what the cell was built from (scripts._build_fields):
# the base membrane, then each side's layer, type, lot, catalyst tape and its
# lot, and loading. A sample's build is what its runs recorded and Admin's edits
# changed, taken in the order they were made, a run when it was sent: an edit made
# while a run is analysed is the later word, though the run is stored after it.
# - a run gives whole each part it recorded (the membrane, the anode, the
#   cathode), so a part changed on the form replaces that part, and a field
#   emptied there goes with it;
# - a run that recorded both layers recorded the whole build (the page sends both
#   for a build Change opened, and for a new one with both sides entered), so
#   what it left empty is emptied too;
# - an Admin edit (`build_edits`) changes the fields it names and no other. What
#   a duplicate merged in recorded, or a run stored while the edit was being
#   written, still gives the rest.
# The cathode's catalyst loading is an analysis setting on the fuel-cell forms,
# which every fuel-cell run sends with or without a build, so alone it is not a
# build. A build has the one sent with the latest run that recorded any of it: a
# run that kept the build as stored sends the stored one back, as its page last
# read it, and gives it only to a build that has none. On the electrolyzer forms
# it has no default, and is the cathode's like the rest.
BUILD_MEMBRANE = ('membrane', 'membrane_lot')
BUILD_SIDES = {
    'anode': ('anode_layer', 'anode_type', 'anode_lot', 'anode_tape', 'anode_tape_lot', 'anode_loading'),
    'cathode': ('cathode_layer', 'cathode_type', 'cathode_lot', 'cathode_tape', 'cathode_tape_lot'),
}
BUILD_LOADING = 'loading'
BUILD_KEYS = BUILD_MEMBRANE + BUILD_SIDES['anode'] + BUILD_SIDES['cathode'] + (BUILD_LOADING,)
# Layers that carry the catalyst themselves, a GDE or an electrolyzer's PTE:
# no tape goes with them.
BARE_LAYERS = {'GDE', 'PTE'}
# What makes a build. A layer is always chosen on the form and the cathode's
# loading has a default on a fuel-cell form, so neither alone says anything was
# entered.
BUILD_ENTERED = tuple(k for k in BUILD_KEYS if not k.endswith('_layer') and k != BUILD_LOADING)
# The scripts whose form's cathode loading has no default (scripts.SCRIPT_PARAMS;
# test_sample_build checks): a loading their run recorded was entered.
BUILD_LOADING_ENTERED = ('Electrolyzer Pol Curve', 'Electrolyzer Durability')
# The parts a run gives whole.
BUILD_PARTS = (BUILD_MEMBRANE, BUILD_SIDES['anode'], BUILD_SIDES['cathode'] + (BUILD_LOADING,))


def _given(value: Any) -> bool:
    return value is not None and str(value).strip() != ''


def is_bare(layer: Any) -> bool:
    """Whether a layer carries its catalyst itself, so takes no tape."""
    return str(layer or '').strip().upper() in BARE_LAYERS


def trim_build(values: Dict[str, Any]) -> Dict[str, Any]:
    """A build's values less what doesn't belong: the tape and its lot of a
    side on a bare layer (GDE, PTE), and the layer of a side with nothing else.

    A cathode's loading counts as something else where it is given: one that is
    an analysis setting (a fuel cell's) is left out of `values`.
    """
    out = {k: v for k, v in values.items() if _given(v)}
    for side, keys in BUILD_SIDES.items():
        if is_bare(out.get(f'{side}_layer')):
            out.pop(f'{side}_tape', None)
            out.pop(f'{side}_tape_lot', None)
        own = [k for k in keys if k != f'{side}_layer'] + ([BUILD_LOADING] if side == 'cathode' else [])
        if not any(k in out for k in own):
            out.pop(f'{side}_layer', None)
    return out


def build_edits(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The cell-build edits Admin made (admin.set_build), oldest first:
    [{at, set}], `set` the fields it changed, each {field: the value given, or
    None where it was emptied}."""
    edits = record.get('build_edits')
    out = []
    for e in edits if isinstance(edits, list) else []:
        given = e.get('set') if isinstance(e, dict) else None
        given = {k: v for k, v in given.items() if k in BUILD_KEYS} if isinstance(given, dict) else {}
        if given:
            out.append({'at': str(e.get('at') or ''), 'set': given})
    return sorted(out, key=lambda e: e['at'])


def union_build_edits(a: Any, b: Any) -> List[Dict[str, Any]]:
    """Both sides' edits, each once, oldest first."""
    out: List[Dict[str, Any]] = []
    for e in build_edits({'build_edits': a}) + build_edits({'build_edits': b}):
        if e not in out:
            out.append(e)
    return build_edits({'build_edits': out})


def _loading_in_results(record: Dict[str, Any]) -> Optional[float]:
    """The cathode loading a fuel cell's stored results were worked out with, as
    their summary rows say (ECSA's and electrode cleaning's, FC Durability's):
    None when none says, or they differ. A sample stored before its runs kept
    their settings (December 8) has it nowhere else."""
    summary = record.get('summary')
    found = set()
    for row in summary if isinstance(summary, list) else [summary]:
        if not isinstance(row, dict):
            continue
        for said in (row.get('loading_mg_cm2'),
                     row.get('loading') if row.get('Analysis') == 'fc_durability' else None):
            try:
                x = float(said)
            except (TypeError, ValueError):
                continue
            if math.isfinite(x):
                found.add(float(f'{x:.6g}'))
    return found.pop() if len(found) == 1 else None


def sample_build(record: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """A sample's cell build, from its runs' settings (`params`) and its Admin
    edits.

    ({key: value as stored}, what it came from: {'at', 'script'} of the latest
    run, or {'at', 'admin': True} for an Admin edit), or ({}, {}) when none
    recorded one. The values are trimmed (trim_build): a side on a bare layer
    has no tape, and a side with nothing but its layer has no layer either.
    """
    # In the order they were made; an edit in the second of a run comes after it.
    steps = [(str(job.get('sent') or job.get('timestamp') or ''), 0, job) for job in record_jobs(record)]
    steps += [(e['at'], 1, e['set']) for e in build_edits(record)]
    steps.sort(key=lambda s: s[:2])

    build: Dict[str, Any] = {}          # its loading, the cathode's own (an electrolyzer's)
    loading: Any = None                 # what a fuel cell's analyses were run with
    came: Dict[str, Any] = {}
    # Whose build it is: the run's that recorded it, or with Admin's edits alone
    # the script's that last stored the sample.
    elx = str(record.get('script') or '') in BUILD_LOADING_ENTERED
    for at, is_edit, step in steps:
        if is_edit:
            build = trim_build(dict(build, **step))
            came = {'at': at, 'admin': True}
            continue
        params = step.get('params') if isinstance(step.get('params'), dict) else {}
        script = str(step.get('script') or '')
        stored_at = str(step.get('timestamp') or '')
        entered = script in BUILD_LOADING_ENTERED
        kept = bool(build)              # nothing of the build recorded: it is as it was
        if all(_given(params.get(f'{side}_layer')) for side in BUILD_SIDES):
            build, loading = {}, None
        for part in BUILD_PARTS:
            its = {k: params[k] for k in part if (k != BUILD_LOADING or entered) and _given(params.get(k))}
            if any(k in its for k in BUILD_ENTERED + (BUILD_LOADING,)):
                build = {k: v for k, v in build.items() if k not in part}
                build.update(its)
                came = {'at': stored_at, 'script': script} if script else {'at': stored_at}
                elx, kept = entered, False
        if not entered and _given(params.get(BUILD_LOADING)) and not (kept and _given(loading)):
            loading = params[BUILD_LOADING]
        build = trim_build(build)
    if not build:
        return {}, {}
    if BUILD_LOADING not in build and not elx:
        if not _given(loading):
            loading = _loading_in_results(record)
        if _given(loading):
            build[BUILD_LOADING] = loading
    return {k: build[k] for k in BUILD_KEYS if k in build}, came


def entry_build(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The build an index entry carries: {'values', 'at', 'script' or
    'admin'}, or None."""
    values, came = sample_build(record)
    return dict(came, values=values) if values else None


def entry_area(record: Dict[str, Any]) -> Optional[float]:
    """The geometric area (cm²) an index entry carries: what the sample's latest
    run that kept its settings was analysed with, else the one its stored
    results repeat, when they agree on one; None when neither tells. The R&D
    suite's objectives can count only cells of a size (December 24)."""
    def of(value: Any) -> Optional[float]:
        try:
            x = float(value) if not isinstance(value, bool) else 0.0
        except (TypeError, ValueError):
            return None
        return float(f'{x:.6g}') if 0 < x < 1e6 else None
    for job in reversed(record_jobs(record)):
        x = of((job.get('params') or {}).get('geo_area'))
        if x is not None:
            return x
    rows = record.get('summary')
    seen = {of(r.get('geo_area')) for r in (rows if isinstance(rows, list) else [rows])
            if isinstance(r, dict) and 'geo_area' in r} - {None}
    return seen.pop() if len(seen) == 1 else None


def job_entry(record: Dict[str, Any]) -> Dict[str, Any]:
    """One run's entry in a record's `jobs`, from that run's own record.

    Its id, time and analyses, as always; for runs stored from now on, the
    settings it was analysed with (`params`), and signatures of its input
    files by name (`files_sig`) and by content (`content_sig`). A record
    stored before carries none of those, and its files' names are all its
    entry can be signed with. From December 2026 also the script the run was
    analysed with (`script`), who analysed it (`by`, `by_name`) and when it was
    sent to be (`sent`), its time being when it was stored.
    """
    job: Dict[str, Any] = {
        'job_id': record.get('job_id', ''),
        'timestamp': record.get('timestamp', ''),
        'buckets': sorted((record.get('metrics') or {}).keys()),
    }
    if record.get('script'):
        job['script'] = str(record['script'])
    who = person_email(record.get('by'))
    if who:
        job['by'] = who
        name = person_name(record.get('by_name'))
        if name:
            job['by_name'] = name
    if record.get('sent'):
        job['sent'] = str(record['sent'])
    params = record.get('params')
    if isinstance(params, dict) and params:
        job['params'] = json.loads(json.dumps(json_safe(params)))
    sig = files_signature(record.get('input_files'))
    if sig:
        job['files_sig'] = sig
    if record.get('content_sig'):
        job['content_sig'] = str(record['content_sig'])
    return job


def record_jobs(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The runs a record holds: its `jobs`, or the record itself as one run
    when it was written whole by one (a sample's first push)."""
    jobs = record.get('jobs')
    if isinstance(jobs, list) and jobs:
        return [j for j in jobs if isinstance(j, dict)]
    return [job_entry(record)]


def entry_signatures(record: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """(file signatures, content signatures) for a record's index entry: one
    per run, oldest first. A record none of whose runs is signed (stored
    before signatures) is signed by all its files' names together."""
    jobs = record_jobs(record)
    fsigs = [j['files_sig'] for j in jobs if j.get('files_sig')]
    csigs = [j['content_sig'] for j in jobs if j.get('content_sig')]
    if not fsigs:
        whole = files_signature(record.get('input_files'))
        fsigs = [whole] if whole else []
    return _dedupe_tail(fsigs), _dedupe_tail(csigs)


def _dedupe_tail(items: List[str]) -> List[str]:
    """Distinct, in order, the last MAX_ENTRY_SIGS kept."""
    seen, out = set(), []
    for x in items:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out[-MAX_ENTRY_SIGS:]


def build_index_entry(detail_record: Dict[str, Any], bin_id: str) -> Dict[str, Any]:
    """Build the lightweight index entry pointing at a detail bin.

    One entry per job. `Data` holds one element per analysis unit, so a Full
    Analysis run spanning several characterizations and setpoints is represented
    without collapsing them to a single arbitrary value.
    """
    entry: Dict[str, Any] = {
        'job_id': detail_record.get('job_id', ''),
        'sample_name': detail_record.get('sample_name', ''),
        'script': detail_record.get('script', ''),
        'timestamp': detail_record.get('timestamp', ''),
        'bin_id': bin_id,
        'Data': _analysis_units(detail_record.get('metrics', {}),
                                detail_record.get('summary')),
    }
    # Emitted only when recoverable. Consumers fall back to `timestamp` and can
    # tell the two apart, rather than an analysis date silently standing in for
    # an experiment date.
    run_date = parse_run_date(detail_record.get('sample_name'))
    if run_date:
        entry['run_date'] = run_date
    stand = detail_record.get('stand')
    if (not stand and detail_record.get('script') not in STAND_DECLARED_ONLY
            and guesses_stand(detail_record)):
        stand = parse_stand(detail_record.get('input_files'))
    if stand:
        entry['stand'] = stand
    # Signatures of the files each run was analysed from, which the admin's
    # duplicate scan finds re-uploads by (dupdetect.signature_prefilter).
    fsigs, csigs = entry_signatures(detail_record)
    if fsigs:
        entry['file_sigs'] = fsigs
    if csigs:
        entry['content_sigs'] = csigs
    # Who analysed it and who claimed it, for "Yours" and for Analysed by in
    # Recall, Comparisons and Trends.
    analysts = record_analysts(detail_record)
    if analysts:
        entry['by'] = analysts
    claims = clean_claims(detail_record.get('claims'))
    if claims:
        entry['claims'] = claims
    # An FC Durability test's deaths, as the admin list and Recall show them:
    # the time of death, how many were found and dismissed, and how many
    # dismissals wait for an admin.
    from scripts.helpers import deaths
    summary = deaths.index_summary(detail_record)
    if summary:
        entry['ocv_deaths'] = summary
    # What the cell was built from, by the latest runs that recorded it: the
    # Analysis form keeps a stored sample's build as stored and suggests what
    # other samples were built from.
    build = entry_build(detail_record)
    if build:
        entry['build'] = build
    area = entry_area(detail_record)
    if area is not None:
        entry['area'] = area
    return entry


# Scripts whose files are written the same way on every stand, so a family
# derived from them would be a guess: FC Durability reads station CSVs from the
# Scribner and the FCTS alike, and every one would be called FCTS (V32). Their
# stand is recorded only as declared, or not at all.
STAND_DECLARED_ONLY = {'FC Durability'}


def guesses_stand(detail_record: Dict[str, Any]) -> bool:
    """Whether a record without a declared stand may have one derived.

    The stand is derived from file extensions on the fuel-cell convention —
    delimited text means FCTS — which says nothing about an electrolyzer
    bench: every electrolyzer run read as FCTS. A record whose analyses are
    all electrolyzer ones gets no derived stand; a declared one (in the
    record, where the form and the admin stand tool put it) is still kept.
    """
    buckets = set((detail_record.get('metrics') or {}).keys())
    return not (buckets and all(registry.family(b) == 'elx' for b in buckets))


def detail_bin_name(detail_record: Dict[str, Any], script_short: str = '') -> str:
    """Human-legible bin name for the JSONBin dashboard. Capped at 128 chars."""
    parts = [detail_record.get('sample_name') or 'run',
             script_short or detail_record.get('script', ''),
             detail_record.get('timestamp', '')]
    name = '-'.join(p for p in parts if p)
    return name[:128]


# ═══════════════════════════════════════════════════════════════════
#  Merging — sample-keyed overwrite
# ═══════════════════════════════════════════════════════════════════
#
# Pure functions. Nothing here talks to JSONBin; transport is phase 3.
#
# The rule, from OVERWRITE_SCOPE.md §1: replace at (analysis, step)
# granularity, preserve anything untouched. Both cases follow from it —
# crossover-then-Full-Analysis and Full-Analysis-then-crossover — because in
# each the incoming record declares which (analysis, step) pairs it covers, and
# only those are displaced.
#
# Steps are the identity. This is safe only because steps now parse reliably
# for both naming conventions; before that fix, b21b through b24b all yielded
# no step and would have merged into one another.


def _plot_step(entry: Dict[str, Any]) -> str:
    return str((entry.get('conditions') or {}).get('step') or '')


def _filed_step(name: str, entry: Dict[str, Any], bucket: str) -> str:
    """The step a stored plot stands for under the current rules, as a merge
    keys its plot data (merge_detail_record: a stored sidecar by its name). A
    declared step as declared -- a durability measurement's, an electrolyzer
    cell -- and any other fuel-cell plot's read off its name again. One stored
    before steps ran past z was filed for za1 with no step, or with another
    token's (h2x), and its rows would outlive a run of za1 again, their values
    standing in the index for the new run's."""
    step = _plot_step(entry)
    if char_block(step) or registry.family(plot_bucket(bucket)) == 'elx':
        return step
    return str(name_conditions(name).get('step') or '')


def sidecar_step(plot_name: str, sidecar: Optional[Dict[str, Any]]) -> str:
    """The step a sidecar's plot belongs to — see `plot_conditions`."""
    return str(plot_conditions(plot_name, sidecar).get('step') or '')


def split_sidecars(sidecars: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    """(the record's own sidecars, {characterization: its sidecars}).

    A durability measurement's plot data goes with its characterization (the
    block its declared step names, char_block); everything else stays in the
    record. The transport stores each block in bins of its own (jsonbin,
    "Characterization bins"), so a long test's characterizations are never
    squeezed out of one record's transport budget.
    """
    own: Dict[str, Any] = {}
    blocks: Dict[str, Dict[str, Any]] = {}
    for name, sc in (sidecars or {}).items():
        block = char_block(sidecar_step(name, sc if isinstance(sc, dict) else None))
        if block:
            blocks.setdefault(block, {})[name] = sc
        else:
            own[name] = sc
    return own, blocks


# ── Stored electrolyzer records ──
#
# Records written between commit 69fda5c (Aug 4) and this module's registry
# filed electrolyzer plots one bucket per plot type ('elx_nyquist',
# 'elx_model_fit', the fuel-cell 'CLR' for the catalyst-layer plots), without
# the cell id their scripts declared, and with summary rows that name no step.
# A re-run filed under the current rules covers (elx_polcurve, a1) and
# (elx_eis, a1); keyed as stored, none of the old plots or rows fall under
# those, so they would outlive the run that replaced them. Stored plots are
# therefore keyed by what their sidecars say, and the merge brings a record's
# electrolyzer part up to the current rules before merging into it.


def _stepped_elx(analysis: str) -> bool:
    """An electrolyzer analysis whose units are told apart by a step (the cell)."""
    a = registry.ANALYSES.get(analysis or '') or {}
    return a.get('family') == 'elx' and not a.get('stepless')


# What the electrolyzer pol-curve script typed its plots before it named them
# elx_* (Jul 27, until 16:15), apart from the names it shares with fuel-cell
# plots ('polcurve', 'nyquist'). Its runs from then are filed as fuel-cell pol
# curves and EIS, with no cell declared and no summary; no fuel-cell script
# writes these types, which is how such a record is recognised.
PRE_ELX_TYPES = frozenset({'j_vs_cycle', 'losses_vs_cycle', 'model_fit',
                           'ir_correction', 'eis_for_ir'})

# Its catalyst-layer plot types until they became elx_clr_*. Nothing else has
# ever written a CLR type.
_OLD_ELX_CLR_TYPES = frozenset({'CLR_analysis', 'CLR_model_fit'})


def _clr_is_elx(sidecars: Dict[str, Any]) -> bool:
    """Whether a record's undeclared CLR_* plots go with the electrolyzer ones.

    They are always the electrolyzer script's, but in a record from before
    its plot types were renamed (PRE_ELX_TYPES) its other plots are filed as
    fuel-cell ones too, with nothing to re-file them by, and the catalyst-layer
    plots stay with them.
    """
    return not any(isinstance(sc, dict) and sc.get('plot_type') in PRE_ELX_TYPES
                   for sc in sidecars.values())


def _plot_analysis(sidecar: Dict[str, Any], clr_is_elx: bool = False) -> str:
    """The bucket a stored plot belongs to under the current rules.

    plot_bucket on its type, with one correction: the electrolyzer script typed
    its catalyst-layer plots 'CLR_*' until they became 'elx_clr_*', which puts
    the stored ones in the fuel-cell 'CLR' bucket. Only the electrolyzer
    scripts declare conditions in their sidecars, so a declaring CLR plot is
    one of theirs; so is an undeclared one of those types — a run that named
    no cell declared nothing — wherever the record's other electrolyzer plots
    are filed as such (`clr_is_elx`, from _clr_is_elx).
    """
    b = plot_bucket(sidecar.get('plot_type', 'unknown'))
    if b == 'CLR' and ((sidecar.get('metadata') or {}).get('conditions')
                       or (clr_is_elx
                           and sidecar.get('plot_type') in _OLD_ELX_CLR_TYPES)):
        return 'elx_eis'
    return b


def _legacy_steps(record: Dict[str, Any], sidecars: Dict[str, Any]) -> Set[str]:
    """The cells that a record's runs written before the current rules were on.

    The script's own declarations tell the vintages apart. Until this change
    the electrolyzer pol-curve script declared the cell and nothing else
    ({'step': 'a1'}), and nothing at all for a run that named no cell (or,
    before Jul 27, for any run). Current runs declare their conditions as
    well, so they are never evidence: a run that names no cell can share a
    record with older ones. An old run that named no cell counts as ''.

    Taken across the whole record, not per analysis: every old run wrote rows
    for both analyses, and its plots of one may since have been overwritten
    by another cell's, so an old cell seen in either analysis makes every old
    row ambiguous.
    """
    out: Set[str] = set()
    clr = _clr_is_elx(sidecars)
    for plots in (record.get('metrics') or {}).values():
        for name in plots:
            sc = sidecars.get(name)
            if not isinstance(sc, dict) or not _stepped_elx(_plot_analysis(sc, clr)):
                continue
            declared = (sc.get('metadata') or {}).get('conditions') or {}
            if not declared:
                out.add('')
            elif set(declared) == {'step'}:
                out.add(normalise_step(declared['step']))
    return out


def _legacy_step(legacy: Set[str]) -> Optional[str]:
    """The one cell a record's old runs were on — '' for an old run with no
    cell — or None when there is not exactly one, and nothing may be inferred."""
    return next(iter(legacy)) if len(legacy) == 1 else None


def old_electrolyzer_cells(record: Dict[str, Any]) -> Set[str]:
    """The cells a record's runs from before the current rules were on.

    '' stands for an old run that named no cell. Anything stored under the old
    rules without a cell is given the one cell when there is exactly one, and
    nothing otherwise (see _legacy_steps); this is for reporting which.
    """
    return _legacy_steps(record, decode_sidecars(record))


def stored_plot_keys(record: Dict[str, Any],
                     sidecars: Optional[Dict[str, Any]] = None
                     ) -> Dict[str, Tuple[str, str]]:
    """plot name -> (analysis, step) for every plot a stored record holds.

    A plot's own sidecar is the authority: its type gives the bucket and its
    declared conditions the step, as for a new plot. A plot stored without
    one keeps the conditions it was filed with, its bucket name mapped through
    plot_bucket — 'elx_model_fit' becomes 'elx_polcurve'. When that bucket
    name was a per-plot-type one, the plot was filed under the old rules, and
    if it has no step it takes the old runs' one cell (see _legacy_steps).
    Nothing else is ever given a step it was not stored or declared with.

    The merge and the sidecar carry-over at push both key stored plots here,
    so a plot's metrics and its sidecar always share a fate.
    """
    if sidecars is None:
        sidecars = decode_sidecars(record)
    legacy = _legacy_steps(record, sidecars)
    clr = _clr_is_elx(sidecars)
    keys: Dict[str, Tuple[str, str]] = {}
    for bucket, plots in (record.get('metrics') or {}).items():
        for name, entry in plots.items():
            sc = sidecars.get(name)
            if isinstance(sc, dict):
                keys[name] = (_plot_analysis(sc, clr), sidecar_step(name, sc))
                continue
            b, s = plot_bucket(bucket), _plot_step(entry)
            if not s and b != bucket and _stepped_elx(b):
                s = _legacy_step(legacy) or ''
            keys[name] = (b, s)
    for name, sc in sidecars.items():
        if name not in keys and isinstance(sc, dict):
            keys[name] = (_plot_analysis(sc, clr), sidecar_step(name, sc))
    return keys


def normalise_electrolyzer(record: Dict[str, Any]) -> Dict[str, Any]:
    """A stored record with its electrolyzer part brought to the current rules.

    Every electrolyzer plot is re-filed under the bucket and conditions
    `stored_plot_keys` gives it, its conditions re-read from its sidecar (or,
    without one, re-parsed from its name).

    Summary rows written under the old rules carry no 'step' key at all —
    current ones always do, blank when the run names no cell. An old row takes
    the old runs' one cell, '' when that was no cell (see _legacy_steps); in an
    ambiguous record it stays as it is. Of old rows that then name the same
    (analysis, step) — earlier runs of a cell, which were never displaced —
    only the last is kept, and none where a current row has that key.

    Fuel-cell plots and rows, and every row or plot filed under the current
    rules, are left exactly as stored. Returns the record itself when nothing
    needed changing, otherwise a new one.
    """
    metrics = record.get('metrics') or {}
    summary = record.get('summary')
    # One row may be stored as a bare dict (see _rows_for_unit).
    rows = summary if isinstance(summary, list) else ([summary] if summary else [])
    if not any(registry.family(plot_bucket(b)) == 'elx' or b == 'CLR'
               for b in metrics) and not any(
            isinstance(r, dict) and _stepped_elx(r.get('Analysis')) for r in rows):
        return record

    sidecars = decode_sidecars(record)
    keys = stored_plot_keys(record, sidecars)
    changed = False

    new_metrics: Dict[str, Dict[str, Any]] = {}
    for bucket, plots in metrics.items():
        for name, entry in plots.items():
            b, s = keys.get(name, (bucket, _plot_step(entry)))
            if registry.family(b) != 'elx':
                new_metrics.setdefault(bucket, {})[name] = entry
                continue
            sc = sidecars.get(name)
            if isinstance(sc, dict):
                cond = plot_conditions(name, sc)
            else:
                # Filed from the name alone, by rules since corrected: the
                # voltage setpoint is the one that changed.
                cond = dict(entry.get('conditions') or {})
                cond.pop('V_setpoint', None)
                v = parse_conditions(name).get('V_setpoint')
                if v is not None:
                    cond['V_setpoint'] = v
            if s:
                cond['step'] = s
            else:
                cond.pop('step', None)
            fixed = {**entry, 'conditions': cond}
            changed = changed or b != bucket or fixed != entry
            new_metrics.setdefault(b, {})[name] = fixed

    legacy = _legacy_steps(record, sidecars)
    stamped: List[Tuple[Any, bool]] = []          # (row, written under the old rules)
    for row in rows:
        old = (isinstance(row, dict) and _stepped_elx(row.get('Analysis'))
               and 'step' not in row)
        if old:
            s = _legacy_step(legacy)
            if s is not None:
                row = {**row, 'step': s}
                changed = True
        stamped.append((row, old))
    seen: Set[Tuple[str, str]] = set()
    latest_first: List[Any] = []
    for row, old in reversed(stamped):
        if (isinstance(row, dict) and _stepped_elx(row.get('Analysis'))
                and 'step' in row):
            k = (row['Analysis'], _row_step(row))
            if old and k in seen:
                changed = True
                continue
            seen.add(k)
        latest_first.append(row)

    if not changed:
        return record
    out = json.loads(json.dumps(record))
    out['metrics'] = json.loads(json.dumps(new_metrics))
    if latest_first:
        out['summary'] = json.loads(json.dumps(list(reversed(latest_first))))
    else:
        out.pop('summary', None)
    return out


def touched_units(record: Dict[str, Any]) -> Set[Tuple[str, str]]:
    """The (analysis, step) pairs a record covers.

    This is what an incoming record displaces when merged into an existing one.
    """
    out: Set[Tuple[str, str]] = set()
    for bucket, plots in (record.get('metrics') or {}).items():
        for entry in plots.values():
            out.add((bucket, _plot_step(entry)))
    return out


DURABILITY_SCRIPT = 'FC Durability'
# The durability row's field naming the kinds (buckets) whose Full Analysis
# batch failed in its run: their earlier measurements are not displaced.
FA_FAILED_KEY = 'Full Analysis failed'


def _fa_failed(record: Dict[str, Any]) -> Set[str]:
    rows = record.get('summary') or []
    rows = rows if isinstance(rows, list) else [rows]
    return {b.strip() for r in rows if isinstance(r, dict) and r.get('Analysis') == 'fc_durability'
            for b in str(r.get(FA_FAILED_KEY) or '').split(',') if b.strip()}


def displaced_by(incoming: Dict[str, Any]) -> Callable[[Tuple[str, str]], bool]:
    """Whether merging `incoming` displaces a stored (analysis, step).

    What it covers (touched_units), as always. A durability account -- an FC
    Durability run, or a stored record holding a measurement of one (merged
    with another) -- also displaces every measurement an earlier one filed:
    their steps carry hold hours, which shift when a folder is skipped or the
    order changes, and the newer account is the test's whole account. Bar a
    kind whose Full Analysis batch failed in that run (FA_FAILED_KEY), whose
    earlier measurements stay. And it displaces a Full Analysis of the same
    files, filed under the bare step ('c22' where it files '150h-c22'), so a
    measurement is never stored twice.
    """
    touched = touched_units(incoming)
    bare = {(b, char_token(s)) for b, s in touched if char_block(s)}
    rerun = incoming.get('script') == DURABILITY_SCRIPT or bool(bare)
    spared = _fa_failed(incoming)

    def gone(key: Tuple[str, str]) -> bool:
        if key in touched or (rerun and bool(char_block(key[1])) and key[0] not in spared):
            return True
        # A Full Analysis names a step as its file does: 'c03' is 'c3' here.
        return bool(bare) and not char_block(key[1]) and (key[0], bare_step(key[1])) in bare
    return gone


def keep_filed_units(entry: Dict[str, Any], record: Dict[str, Any]) -> Dict[str, Any]:
    """An index entry kept to the units its record files, in place.

    A merge can displace more of a record than merging two entries does
    (displaced_by against merge_index_entry's exact matches): the entry
    describes the record, so a unit whose plots the record no longer files is
    dropped.
    """
    filed = touched_units(record)
    entry['Data'] = [u for u in entry.get('Data') or []
                     if (u.get('Analysis', ''), u.get('step', '')) in filed]
    return entry


def merged_entry_units(entry: Dict[str, Any], record: Dict[str, Any], bin_id: str) -> Dict[str, Any]:
    """A merged sample's index entry given the units its merged record files, in place, as a push gives them: built
    from the record (build_index_entry), the entry's own where the record builds none of that (Analysis, step), then
    kept to what the record files (keep_filed_units).

    An entry merged from its members' entries alone lacks the units the merge re-filed: a record stored before
    December 2026 with every plot under a step its sample's name gave, or a no-name run's under its first file's
    (normalise_steps).
    """
    built = build_index_entry(record, bin_id).get('Data') or []
    have = {(u.get('Analysis', ''), u.get('step', '')) for u in built}
    entry['Data'] = [u for u in entry.get('Data') or []
                     if (u.get('Analysis', ''), u.get('step', '')) not in have] + built
    return keep_filed_units(entry, record)


def stored_key(name: str, stored: Tuple[str, str],
               keys: Dict[str, Tuple[str, str]]) -> Tuple[str, str]:
    """The (analysis, step) a stored plot is displaced by: electrolyzer plots
    and durability measurements by their sidecars' declarations
    (stored_plot_keys), every other fuel-cell plot as it always was."""
    key = keys.get(name)
    if key is not None and (registry.family(key[0]) == 'elx' or char_block(key[1])):
        return key
    return stored


def _annotate_summary_rows(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Tag each summary row with the (Analysis, step) it belongs to.

    Rows carry a Label but not always an Analysis — the Full Analysis
    orchestrator stamps one, the standalone scripts do not. The bucket is
    recovered the same way `_rows_for_unit` does it: by finding the plot whose
    name contains the row's label (label_in_name).

    A row found by its label takes the step its plot stands for now
    (_filed_step), and `_stored` the one that plot was stored with; for any
    other row the two are one. A row that declares its step is taken at its
    word. The electrolyzer rows have no label to search with, so without this
    every one of them landed in the step-less unit, which no re-run ever
    touches: a cell's old rows were never displaced and piled up beside the
    new ones.
    """
    metrics = record.get('metrics') or {}
    rows = record.get('summary') or []
    out: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        label = str(row.get('Label') or row.get('label') or '')
        bucket = row.get('Analysis') or ''
        declared = _row_step(row)
        if declared and bucket:
            out.append({'_bucket': bucket, '_step': declared, '_stored': declared, 'row': row})
            continue
        step = stored = ''
        found = False
        # A row that names its analysis takes its step from that analysis's
        # own plots when the label is found there. Searching every bucket
        # first let another analysis's plot that happens to contain the
        # label (a sample named ..._fcdur_... holds 'fcdur' in every plot
        # name) lend its step, and the row then outlived every re-push.
        own = (metrics.get(bucket) or {}) if bucket else {}
        hit = next(((name, e) for name, e in own.items() if label_in_name(label, name)), None)
        if hit is not None:
            found, stored = True, _plot_step(hit[1])
            step = _filed_step(hit[0], hit[1], bucket)
        else:
            for b, plots in metrics.items():
                for plot_name, entry in plots.items():
                    if label_in_name(label, plot_name):
                        bucket = bucket or b
                        found, stored = True, _plot_step(entry)
                        step = _filed_step(plot_name, entry, b)
                        break
                if step:
                    break
        if not bucket and len(metrics) == 1:
            bucket = next(iter(metrics))       # unambiguous single-bucket run
        if not step:
            step = declared
        if not step and label:
            step = str(parse_conditions(label).get('step') or '')
        out.append({'_bucket': bucket, '_step': step, '_stored': stored if found else step, 'row': row})
    return out


# The conditions a plot's name gives (parse_conditions' keys).
_NAME_KEYS = ('step', 'T_C', 'RH_pct', 'P_value', 'P_unit', 'H2_slpm', 'Air_slpm', 'N2_slpm', 'O2_slpm',
              'V_setpoint')


def normalise_steps(record: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """A stored record with its fuel-cell plots' conditions read past their job's prefix (name_conditions).

    Before December 2026 a plot was filed under what its whole stored name read, the job's prefix included: a
    sample named with a step-shaped token (261210_CT9_Q4_BOL) had every plot under that step (q4), a run with no
    sample name every plot under its first file's step, and a sample's name could give a temperature, RH or flow.
    A condition stored as the whole name reads it, where the plot's own name reads otherwise, takes its own name's
    reading; one the own name gives that neither the whole name nor the record does is added. Every plot of a file
    alike, its plot data in hand or not (left out for size, or a characterization's, in its own bin): no fuel-cell
    script declares a condition but FC Durability's measurements their step, which names its block and is no
    name's reading. Kept exactly as stored: what a sidecar in hand declares; a condition stored under other rules;
    electrolyzer plots (by bucket here, by name in name_conditions); a name read whole (output_name). The merge keys
    rows and plot data by the same reading (_filed_step, its sidecars), so the three share a fate again, and the
    index entry built from the record describes them. A record built since reads every plot so already, and is
    left as it is.

    Returns the record itself when nothing needed changing, otherwise a new one.
    """
    if not isinstance(record, dict) or not record.get('metrics'):
        return record
    sidecars: Optional[Dict[str, Any]] = None
    new_metrics: Optional[Dict[str, Dict[str, Any]]] = None
    for bucket, plots in (record.get('metrics') or {}).items():
        if not isinstance(plots, dict) or registry.family(plot_bucket(bucket)) == 'elx':
            continue
        for name, entry in plots.items():
            if not isinstance(entry, dict):
                continue
            whole, own = parse_conditions(name), name_conditions(name)
            if whole == own:
                continue
            if sidecars is None:
                sidecars = decode_sidecars(record)
            sc = sidecars.get(name)
            declared = ((sc.get('metadata') or {}).get('conditions') or {}) if isinstance(sc, dict) else {}
            stored = dict(entry.get('conditions') or {})
            cond = dict(stored)
            for k in _NAME_KEYS:
                if k in declared or own.get(k) == whole.get(k):
                    continue
                if k in whole and stored.get(k) != whole[k]:
                    continue
                if k not in whole and k in stored:
                    continue
                if k in own:
                    cond[k] = own[k]
                else:
                    cond.pop(k, None)
            if cond == stored:
                continue
            if new_metrics is None:
                new_metrics = {b: dict(ps) if isinstance(ps, dict) else ps
                               for b, ps in (record.get('metrics') or {}).items()}
            new_metrics[bucket][name] = {**entry, 'conditions': cond}
    return record if new_metrics is None else {**record, 'metrics': new_metrics}


def merge_detail_record(existing: Optional[Dict[str, Any]],
                        incoming: Dict[str, Any]) -> Dict[str, Any]:
    """Merge a new run into a sample's accumulated detail record.

    Everything the incoming record covers is replaced; everything else is kept.
    Applied identically to metrics, summary and sidecars so the three cannot
    drift apart.

    `input_files` accumulates as a deduplicated union — worth watching, since a
    sample analysed repeatedly will grow it, and it competes with sidecars for
    the transport budget.

    Both records' electrolyzer parts are first brought to the current rules
    (`normalise_electrolyzer`), so a cell re-run under them displaces what its
    earlier runs stored under the old ones. A freshly built record is already
    current; the incoming side matters to the callers that merge one stored
    record into another (duplicate merging, migrate_samples).
    """
    incoming = normalise_steps(normalise_electrolyzer(incoming))
    if not existing:
        merged = json.loads(json.dumps(incoming))
        # A stored record merged into nothing (the first of a duplicate group)
        # keeps every run it holds.
        merged['jobs'] = json.loads(json.dumps(record_jobs(incoming)))
        _runs_moved_to_jobs(merged)
        return merged

    existing = normalise_steps(normalise_electrolyzer(existing))
    gone = displaced_by(incoming)
    merged = json.loads(json.dumps(existing))
    old_sc = decode_sidecars(existing)
    keys = stored_plot_keys(existing, old_sc)

    def displaced(name: str, stored: Tuple[str, str]) -> bool:
        # Electrolyzer plots and durability measurements by their key;
        # fuel-cell ones exactly as before.
        return gone(stored_key(name, stored, keys))

    # ── metrics ──
    old_metrics = merged.get('metrics') or {}
    kept: Dict[str, Dict[str, Any]] = {}
    for bucket, plots in old_metrics.items():
        survivors = {name: e for name, e in plots.items()
                     if not displaced(name, (bucket, _plot_step(e)))}
        if survivors:
            kept[bucket] = survivors
    for bucket, plots in (incoming.get('metrics') or {}).items():
        kept.setdefault(bucket, {}).update(json.loads(json.dumps(plots)))
    merged['metrics'] = kept

    # ── summary ──
    # A row goes when what its plot stands for now is displaced, or what it
    # was stored with: a record stored before steps ran past z, merged with
    # another of its time (find_duplicates, migrate_samples), is displaced by
    # the steps both were filed with.
    surviving_rows = [a['row'] for a in _annotate_summary_rows(existing)
                      if not (gone((a['_bucket'], a['_step']))
                              or gone((a['_bucket'], a['_stored'])))]
    merged['summary'] = surviving_rows + list(incoming.get('summary') or [])
    if not merged['summary']:
        merged.pop('summary', None)

    # ── sidecars ──
    new_sc = decode_sidecars(incoming)
    sc_kept: Dict[str, Any] = {}
    for name, sc in old_sc.items():
        stored = (plot_bucket(sc.get('plot_type', 'unknown')),
                  str(name_conditions(name).get('step') or ''))
        if not displaced(name, stored):
            sc_kept[name] = sc
    sc_kept.update(new_sc)
    attach_sidecars(merged, sc_kept)
    # A size-driven omission on a previous write says nothing about the merged
    # result; transport re-evaluates it.
    merged.pop('sidecars_omitted', None)

    # ── top-level conditions, recomputed over the merged set ──
    sets = []
    for plots in merged['metrics'].values():
        for e in plots.values():
            c = e.get('conditions') or {}
            if c:
                sets.append(json.dumps(c, sort_keys=True))
    merged['conditions'] = (json.loads(sets[0])
                            if sets and len(set(sets)) == 1 else None)

    # ── an FC Durability analysis's death table, replaced by the rerun's ──
    # The dismissals and the death history are the sample's: a rerun's record
    # has neither, so the stored ones stand as they are; a merge of two stored
    # records keeps both's -- each dismissal as the record it last changed on
    # has it, by the two histories (merged after).
    if isinstance(incoming.get('fc_deaths'), dict):
        merged['fc_deaths'] = json.loads(json.dumps(incoming['fc_deaths']))
    from scripts.helpers import deaths
    hist_a, hist_b = merged.get('ocv_death_history'), incoming.get('ocv_death_history')
    if incoming.get('ocv_dismissals') or hist_b:
        joined = deaths.merge_dismissals(merged.get('ocv_dismissals'),
                                         incoming.get('ocv_dismissals'), hist_a, hist_b)
        if joined or merged.get('ocv_dismissals'):
            merged['ocv_dismissals'] = json.loads(json.dumps(joined))
    if hist_a or hist_b:
        merged['ocv_death_history'] = json.loads(json.dumps(deaths.merge_history(hist_a, hist_b)))

    # ── provenance ──
    merged['schema'] = SCHEMA_VERSION
    merged['job_id'] = incoming.get('job_id', '')     # last writer
    merged['timestamp'] = incoming.get('timestamp', '')
    merged['script'] = incoming.get('script', merged.get('script', ''))
    merged['sample_name'] = (incoming.get('sample_name')
                             or merged.get('sample_name', ''))
    # A stand declared on this push replaces the stored one, by the rule the
    # index entry uses (V5). The forms default to "Keep stored stand", which
    # declares nothing, so only a stand someone chose relabels the sample; an
    # undeclared push keeps what is stored.
    stand = better_stand(merged.get('stand'), incoming.get('stand'))
    if stand:
        merged['stand'] = stand
    else:
        merged.pop('stand', None)
    files = list(merged.get('input_files') or [])
    for f in (incoming.get('input_files') or []):
        if f not in files:
            files.append(f)
    merged['input_files'] = files
    # An existing record always represents at least one job, but records
    # written before this field existed — which is all of them — carry no
    # `jobs` list. Seed it from the record's own identity so merging does not
    # erase the provenance of whatever was already there.
    jobs = json.loads(json.dumps(record_jobs(existing)))
    # A stored record merged in (duplicate merging) brings every run it
    # holds; a run being pushed is one. A run already listed is not listed
    # twice.
    have = {(j.get('job_id', ''), j.get('timestamp', '')) for j in jobs}
    for job in record_jobs(incoming):
        ident = (job.get('job_id', ''), job.get('timestamp', ''))
        if ident not in have:
            have.add(ident)
            jobs.append(json.loads(json.dumps(job)))
    merged['jobs'] = jobs
    _runs_moved_to_jobs(merged)
    # Admin's edits of its cell build: the sample's, from both records.
    edits = union_build_edits(existing.get('build_edits'), incoming.get('build_edits'))
    if edits:
        merged['build_edits'] = json.loads(json.dumps(edits))
    else:
        merged.pop('build_edits', None)
    # Who claimed it: the sample's, from both records (a duplicate merge).
    claims = union_claims(existing.get('claims'), incoming.get('claims'))
    if claims:
        merged['claims'] = claims
    else:
        merged.pop('claims', None)
    return merged


def _runs_moved_to_jobs(merged: Dict[str, Any]) -> None:
    """A record holding its runs in `jobs` keeps no one run's settings,
    content signature, analyst or sending at its top level: they would
    describe whichever run it was first written by."""
    merged.pop('params', None)
    merged.pop('content_sig', None)
    merged.pop('by', None)
    merged.pop('by_name', None)
    merged.pop('sent', None)


# ─────────────────────────────────────────────────────────────────────
#  Who analysed a sample, and who claimed it (December 2026)
# ─────────────────────────────────────────────────────────────────────
#
# The sign-in names the person behind every request. A run pushed with one
# keeps their email (`by`) and name (`by_name`) in its entry in the record's
# `jobs`; the index entry lists the emails (`by`), each once, ordered by
# their latest run. A sample stored before that names no one, and can be
# claimed: `claims`, [{e, at}] in the record and in its index entry, each the
# email of who claimed it and the date. Only the admin removes a claim.

MAX_EMAIL = 320
MAX_PERSON_NAME = 80


def person_email(value: Any) -> str:
    """An email as kept: trimmed, in lower case; '' for anything else."""
    if not isinstance(value, str):
        return ''
    text = value.strip().lower()
    if not text or len(text) > MAX_EMAIL or '@' not in text or any(c.isspace() for c in text):
        return ''
    return text


def person_name(value: Any) -> str:
    """A person's name as kept: one line, trimmed, at most MAX_PERSON_NAME
    characters; '' for anything else."""
    if not isinstance(value, str):
        return ''
    text = ' '.join(value.split())
    return text[:MAX_PERSON_NAME]


def record_analysts(record: Dict[str, Any]) -> List[str]:
    """The emails of who analysed a record's runs, each once, ordered by
    their latest run (the last is whoever analysed it last of those named)."""
    out: List[str] = []
    jobs = sorted(record_jobs(record), key=lambda j: str(j.get('timestamp') or ''))
    for job in jobs:
        who = person_email(job.get('by'))
        if who:
            if who in out:
                out.remove(who)
            out.append(who)
    return out


def clean_claims(claims: Any) -> List[Dict[str, str]]:
    """Claims as kept: [{e, at}], one per email, the first kept."""
    out: List[Dict[str, str]] = []
    seen: Set[str] = set()
    for c in claims if isinstance(claims, list) else []:
        if not isinstance(c, dict):
            continue
        who = person_email(c.get('e'))
        if not who or who in seen:
            continue
        seen.add(who)
        at = c.get('at')
        out.append({'e': who, 'at': str(at)[:10] if isinstance(at, str) else ''})
    return out


def union_claims(a: Any, b: Any) -> List[Dict[str, str]]:
    """Both sides' claims, each email once (the earlier side's kept)."""
    return clean_claims(list(a if isinstance(a, list) else []) + list(b if isinstance(b, list) else []))


def is_claimable(entry: Dict[str, Any]) -> bool:
    """Whether a sample may be claimed: nobody is recorded on it and nobody
    has claimed it."""
    return not [e for e in entry.get('by') or [] if person_email(e)] and not clean_claims(entry.get('claims'))


def stand_number(value: Any) -> Optional[int]:
    """The number after the family, or None for a bare family.

    Distinct from `stand_index`, which is the 0/1 code the analysis scripts
    parse with and is the same for every stand in a family. Confusing the two
    is easy: `stand_index('Scribner 1')` is 0 because Scribner files are read
    one way, not because the stand has no number.
    """
    family = stand_family(value)
    if family is None:
        return None
    tail = str(value).strip()[len(family):].strip()
    return int(tail) if tail.isdigit() else None


def better_stand(existing: Any, incoming: Any) -> Optional[str]:
    """The stand to keep when two entries for one sample disagree.

    A declared stand carries a number; a derived one only ever recovers the
    family from a file extension, so it is always the bare "Scribner" or
    "FCTS". Taking the incoming value unconditionally therefore let a push
    left on Auto-detect quietly demote a run that had been recorded on
    Scribner 1 — the number was gone and nothing said so. The detail record
    kept it, but the index is what every view and filter reads.

    So within one family the more specific value wins regardless of which side
    it came from. Across families the incoming value wins: that is a genuine
    correction, and refusing it would make a wrong stand unfixable by re-push.
    """
    a = str(existing or '').strip()
    b = str(incoming or '').strip()
    if not b:
        return a or None
    if not a:
        return b
    if stand_family(a) and stand_family(a) == stand_family(b):
        # Same family: keep whichever names a numbered stand.
        na, nb = stand_number(a), stand_number(b)
        if nb is not None and na is None:
            return b
        if na is not None and nb is None:
            return a
    return b


def merge_index_entry(existing: Optional[Dict[str, Any]],
                      incoming: Dict[str, Any]) -> Dict[str, Any]:
    """Merge a new run's index entry into a sample's accumulated entry.

    Units are replaced on (Analysis, step) — the same rule the detail record
    uses, so the index cannot disagree with the bin it points at.

    `job_id` becomes the last writer rather than the only one, with `n_jobs`
    alongside (fork B). `script` likewise reflects the last writer: for a
    sample-keyed entry it is no longer a property of the sample, and a run that
    began as a Full Analysis may later be topped up by a standalone crossover.
    """
    if not existing:
        out = json.loads(json.dumps(incoming))
        out['n_jobs'] = 1
        return out

    merged = json.loads(json.dumps(existing))
    incoming_units = {(u.get('Analysis', ''), u.get('step', ''))
                      for u in (incoming.get('Data') or [])}
    survivors = [u for u in (merged.get('Data') or [])
                 if (u.get('Analysis', ''), u.get('step', '')) not in incoming_units]
    merged['Data'] = survivors + list(incoming.get('Data') or [])

    merged['job_id'] = incoming.get('job_id', '')
    merged['n_jobs'] = int(merged.get('n_jobs') or 1) + 1
    merged['timestamp'] = incoming.get('timestamp', '')
    merged['script'] = incoming.get('script', merged.get('script', ''))
    merged['sample_name'] = (incoming.get('sample_name')
                             or merged.get('sample_name', ''))
    merged['bin_id'] = incoming.get('bin_id') or merged.get('bin_id', '')
    # A signature per run, from both: the scan finds a re-upload of any run
    # the sample holds (dupdetect.signature_prefilter).
    for key in ('file_sigs', 'content_sigs'):
        sigs = _dedupe_tail(list(existing.get(key) or []) + list(incoming.get(key) or []))
        if sigs:
            merged[key] = sigs
        else:
            merged.pop(key, None)
    run_date = incoming.get('run_date') or merged.get('run_date')
    if run_date:
        merged['run_date'] = run_date
    else:
        merged.pop('run_date', None)
    # Who analysed it, each once, the incoming entry's order last (it is built
    # from the whole merged record); who claimed it, from both.
    analysts: List[str] = []
    for who in list(existing.get('by') or []) + list(incoming.get('by') or []):
        who = person_email(who)
        if who:
            if who in analysts:
                analysts.remove(who)
            analysts.append(who)
    if analysts:
        merged['by'] = analysts
    else:
        merged.pop('by', None)
    claims = union_claims(existing.get('claims'), incoming.get('claims'))
    if claims:
        merged['claims'] = claims
    else:
        merged.pop('claims', None)
    stand = better_stand(merged.get('stand'), incoming.get('stand'))
    if stand:
        merged['stand'] = stand
    else:
        merged.pop('stand', None)
    # Built from the whole record, so it describes the sample as it now is.
    if incoming.get('ocv_deaths'):
        merged['ocv_deaths'] = json.loads(json.dumps(incoming['ocv_deaths']))
    else:
        merged.pop('ocv_deaths', None)
    # Likewise its build (sample_build) and its area.
    for key in ('build', 'area'):
        if incoming.get(key):
            merged[key] = json.loads(json.dumps(incoming[key]))
        else:
            merged.pop(key, None)
    return merged
