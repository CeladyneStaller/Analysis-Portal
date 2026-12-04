#!/usr/bin/env python3
"""
Inspect and correct the test stand recorded against stored runs.

    python3 scripts/helpers/set_stands.py                     # counts per stand
    python3 scripts/helpers/set_stands.py --list              # every sample, by stand
    python3 scripts/helpers/set_stands.py --from FCTS         # samples on one stand
    python3 scripts/helpers/set_stands.py --from Scribner --to "Scribner 1" --apply
    python3 scripts/helpers/set_stands.py --sample A --sample B --to "FCTS 2" --apply
    python3 scripts/helpers/set_stands.py --samples-file fcts2.txt --to "FCTS 2" --apply
    python3 scripts/helpers/set_stands.py --restore index-backup-....json --apply

Runs analysed before stands were numbered carry a bare family — 'Scribner' or
'FCTS' — derived from the file extensions, because that is all an extension can
tell you. Which numbered stand a run actually came from is not in the data; only
the operator knows. This tool applies that knowledge, it does not infer it.

Both the index entry and the detail bin are updated. Correcting the index alone
would not last: the next push for that sample rebuilds its index entry from the
detail record, and a record with no declared stand falls back to deriving the
bare family again, silently undoing the correction.

Read-only by default. --apply backs the index up first, to a file and to stdout.

On Railway:  railway ssh "python3 /app/scripts/helpers/set_stands.py"
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.helpers import jsonbin                              # noqa: E402
from scripts.helpers.record import STAND_OPTIONS, stand_family   # noqa: E402

OK, BAD, INFO = "  ok  ", " FAIL ", "      "

APPLY = '--apply' in sys.argv


def _args(flag):
    """Every value given for a repeatable flag."""
    return [sys.argv[i + 1] for i, a in enumerate(sys.argv)
            if a == flag and i + 1 < len(sys.argv)]


def _arg(flag):
    vals = _args(flag)
    return vals[0] if vals else None


FROM = _arg('--from')
TO = _arg('--to')
# Repeatable, and matching delete_samples.py. Moving a known list of samples to
# a stand is the common case: the stand number is not in the data, so it is
# named sample by sample from whatever record says which rig each ran on.
SAMPLES = _args('--sample')
SAMPLES_FILE = _arg('--samples-file')
RESTORE = _arg('--restore') if '--restore' in sys.argv else None


def _check_stray_args(known_flags, bare_flags, repeatable=frozenset()):
    """Refuse anything the parser did not consume.

    An unquoted argument is silently dropped otherwise: `--sample A B` parses
    as one sample and changes only A, reporting success. On a tool that mutates
    stored data, quietly acting on part of what was typed is worse than any
    error message. Sample names here routinely contain spaces and parentheses —
    '260817_..._Kolon M12-S8301', 'FCS6(67650)' — so the shell splitting an
    argument is a matter of course rather than an edge case.
    """
    consumed = {0}
    for i, a in enumerate(sys.argv):
        if i == 0:
            continue
        if a in bare_flags:
            consumed.add(i)
        elif a in known_flags:
            consumed.add(i)
            if i + 1 < len(sys.argv):
                consumed.add(i + 1)
    stray = [(i, sys.argv[i]) for i in range(1, len(sys.argv))
             if i not in consumed]
    if not stray:
        return

    print(f" FAIL unrecognised argument(s): "
          f"{', '.join(repr(v) for _i, v in stray)}")
    first = stray[0][0]
    prev = sys.argv[first - 1]
    flag = next((sys.argv[i] for i in range(first - 1, 0, -1)
                 if sys.argv[i].startswith('--')), None)
    if prev.startswith('--'):
        print("      Check the flag spelling; nothing was changed.")
    elif flag in repeatable:
        # A repeatable flag takes one value at a time, so several names are
        # given by repeating it. Quoting them together would instead make a
        # single name with a space in it.
        vals = [prev] + [v for _i, v in stray]
        print(f"      {flag} takes one value at a time. Repeat it:")
        print("      " + ' '.join(f'{flag} "{v}"' for v in vals))
        print("      Or list the names in a file and use --samples-file.")
    else:
        print("      These look like the tail of a value the shell split on a "
              "space.")
        print(f"      Quote it:  {flag or '--<flag>'} "
              f"\"{prev} {' '.join(v for _i, v in stray)}\"")
    sys.exit(1)

_check_stray_args({'--from', '--to', '--sample', '--samples-file', '--restore'},
                  {'--apply', '--list', '--allow-family-change'},
                  repeatable={'--sample'})

if SAMPLES_FILE:
    try:
        text = Path(SAMPLES_FILE).read_text()
    except Exception as e:
        print(f" FAIL cannot read {SAMPLES_FILE}: {e}")
        if ' ' not in SAMPLES_FILE:
            print('      If the name contains a space, quote it: '
                  '--samples-file "my list.txt"')
        sys.exit(1)
    # One name per line; blanks and # comments ignored so a list can be
    # annotated with which rig it came from.
    SAMPLES += [ln.strip() for ln in text.splitlines()
                if ln.strip() and not ln.strip().startswith('#')]

# 'none' selects entries carrying no stand at all, which cannot be written as
# an empty command-line argument without ambiguity.
UNSET = ('none', 'None', '')


def head(t):
    print(f"\n{t}\n" + "-" * len(t))


def die(msg, hint=''):
    print(f"{BAD}{msg}")
    if hint:
        print(f"{INFO}{hint}")
    sys.exit(1)


def current(entry):
    return entry.get('stand') or None


# ── restore ───────────────────────────────────────────────────────
if RESTORE:
    head("Restore")
    try:
        backup = json.loads(Path(RESTORE).read_text())
    except Exception as e:
        die(f"cannot read {RESTORE}: {e}")
    if not isinstance(backup.get('runs'), list):
        die(f"{RESTORE} is not an index backup (no 'runs' list)")
    print(f"{INFO}{RESTORE} holds {len(backup['runs'])} entr(ies)")
    if not APPLY:
        print(f"{INFO}Dry run — add --apply to write it back.")
        sys.exit(0)
    try:
        jsonbin._write_index(backup)
    except Exception as e:
        die(f"restore failed: {e}")
    print(f"{OK}index restored")
    print(f"{INFO}Detail bins are not reverted — re-run the correction if needed.")
    sys.exit(0)


# ── 1. read and report ────────────────────────────────────────────
head("1. Stands currently recorded")

if not jsonbin.is_configured():
    die("JSONBin is not configured",
        "Run this in the same environment as the app, e.g. railway ssh.")
try:
    index = jsonbin.fetch_index()
except Exception as e:
    die(f"cannot read the index: {e}")

runs = index.get('runs', [])
counts = {}
for r in runs:
    counts[current(r) or '(none)'] = counts.get(current(r) or '(none)', 0) + 1

print(f"{OK}{len(runs)} entr(ies)")
for stand, n in sorted(counts.items()):
    numbered = stand in STAND_OPTIONS
    note = ('' if numbered else
            '  ← bare family; no stand number recorded'
            if stand != '(none)' else '  ← no stand recorded at all')
    print(f"{INFO}  {stand:14} {n:>3}{note}")

legacy = sum(n for s, n in counts.items()
             if s != '(none)' and s not in STAND_OPTIONS)
if not legacy and '(none)' not in counts:
    print(f"\n{INFO}Every entry already names a numbered stand. Nothing to correct.")


# ── 2. select ─────────────────────────────────────────────────────
head("2. Selection")

LIST = '--list' in sys.argv

# --from without --to is a question rather than a change: which samples carry
# this stand? Answering it here is what makes the correction workflow usable —
# see the group, decide, then re-run with --to.
if LIST or (not TO and (FROM or SAMPLES)):
    head("Samples by stand")
    groups = {}
    for r in runs:
        if SAMPLES and r.get('sample_name') not in SAMPLES:
            continue
        key = current(r) or '(none)'
        if FROM is not None:
            if FROM in UNSET:
                if current(r) is not None:
                    continue
            elif current(r) != FROM:
                continue
        groups.setdefault(key, []).append(r)

    if not groups:
        print(f"{INFO}No entries match.")
        sys.exit(0)
    for stand in sorted(groups):
        names = sorted({r.get('sample_name', '?') for r in groups[stand]})
        print(f"\n{INFO}{stand}  ({len(names)} sample(s))")
        for n in names:
            print(f"    {n}")
    total = sum(len({r.get('sample_name') for r in v}) for v in groups.values())
    print(f"\n{INFO}{total} sample(s) listed. Add --to \"<stand>\" to change them.")
    sys.exit(0)

if not TO and not (FROM or SAMPLES):
    print(f"{INFO}Report only. To correct entries:")
    print(f'{INFO}  --from Scribner --to "Scribner 1" --apply')
    print(f'{INFO}  --sample A --sample B --to "FCTS 2" --apply')
    print(f'{INFO}  --samples-file names.txt --to "FCTS 2" --apply')
    print(f'{INFO}  --from none --to "FCTS 1" --apply      (entries with no stand)')
    print(f"{INFO}")
    print(f"{INFO}To see which samples carry a stand before changing anything:")
    print(f"{INFO}  --list                 every sample, grouped by stand")
    print(f"{INFO}  --from FCTS            just the samples tagged FCTS")
    print(f"{INFO}")
    print(f"{INFO}Which numbered stand a legacy run came from is not in the data.")
    print(f"{INFO}This applies your knowledge; it does not infer anything.")
    sys.exit(0)

if not TO:
    die("--to is required", f'one of: {", ".join(STAND_OPTIONS)}')

# A name that matches nothing is far likelier to be a typo than a sample that
# is not there, and quietly changing the rest of the list would move samples
# the operator never checked.
if SAMPLES:
    known = {r.get('sample_name') for r in runs}
    unknown = [n for n in SAMPLES if n not in known]
    if unknown:
        die(f"no sample named: {', '.join(repr(n) for n in unknown)}",
            "Run with --list to see the names exactly as stored. "
            "Nothing was changed.")
if TO not in STAND_OPTIONS:
    die(f"--to {TO!r} is not a known stand",
        f'expected one of: {", ".join(STAND_OPTIONS)}')

selected = []
for r in runs:
    if SAMPLES and r.get('sample_name') not in SAMPLES:
        continue
    if FROM is not None:
        if FROM in UNSET:
            if current(r) is not None:
                continue
        elif current(r) != FROM:
            continue
    if current(r) == TO:
        continue                       # already correct; nothing to do
    selected.append(r)

if not selected:
    print(f"{INFO}No entries match. Nothing to do.")
    sys.exit(0)

# A family change is almost always a mistake — Scribner files do not become
# FCTS files — so it is called out rather than performed quietly.
crossing = [r for r in selected
            if current(r) and stand_family(current(r)) != stand_family(TO)]

print(f"{OK}{len(selected)} entr(ies) would become {TO!r}:")
for r in selected[:25]:
    print(f"{INFO}  {str(current(r) or '(none)'):12} → {TO:12} "
          f"{r.get('sample_name', '?')}")
if len(selected) > 25:
    print(f"{INFO}  … and {len(selected) - 25} more")

if crossing:
    print(f"\n{BAD}{len(crossing)} of these would change FAMILY "
          f"(Scribner ↔ FCTS):")
    for r in crossing[:10]:
        print(f"{INFO}  {current(r)} → {TO}   {r.get('sample_name', '?')}")
    if len(crossing) > 10:
        print(f"{INFO}  … and {len(crossing) - 10} more")
    print(f"{INFO}The family is derived from the data format — Scribner writes")
    print(f"{INFO}.fcd, FCTS writes delimited text — so crossing it usually")
    print(f"{INFO}means the wrong entries were selected. It is allowed, because")
    print(f"{INFO}auto-detection can be wrong, but it has to be said out loud:")
    print(f"{INFO}  --allow-family-change")


# ── 3. apply ──────────────────────────────────────────────────────
head("3. Apply" + ("" if APPLY else " (dry run)"))

if not APPLY:
    print(f"{INFO}Nothing was written. Re-run with --apply to make the change.")
    sys.exit(0)

# Warning and then proceeding in the same run is the worst of both: the notice
# scrolls past and the change happens anyway. A family change is rare enough
# to be worth a second flag.
if crossing and '--allow-family-change' not in sys.argv:
    die(f"{len(crossing)} entr(ies) would change family (Scribner ↔ FCTS)",
        "Add --allow-family-change if that is intended, or narrow the "
        "selection. Nothing was changed.")

stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
backup_path = Path(f'index-backup-{stamp}.json')
try:
    backup_path.write_text(json.dumps(index, ensure_ascii=False, indent=2))
    print(f"{OK}index backed up to {backup_path.resolve()}")
except Exception as e:
    print(f"{BAD}could not write a backup file: {e}")
print(f"{INFO}Backup also printed below, so it survives an ephemeral filesystem.")
print("----- BEGIN INDEX BACKUP -----")
print(json.dumps(index, ensure_ascii=False))
print("----- END INDEX BACKUP -----")

# Detail bins first. If the index write then fails, the bins carry the new
# stand and the index still shows the old one — which the next push would
# reconcile anyway, and which re-running this fixes. The reverse order would
# leave a corrected index that the next push silently reverts.
updated_bins, failed = 0, []
for r in selected:
    bid = r.get('bin_id')
    if not bid:
        failed.append((r.get('sample_name'), 'no bin_id'))
        continue
    try:
        # The record's own bin: its characterizations' bins are kept as they are.
        rec = jsonbin.fetch_detail_bin(bid, hydrate=False)
        rec['stand'] = TO
        jsonbin.update_detail_bin(bid, rec, current_blocks=rec.get(jsonbin.BLOCKS_KEY) or [])
        updated_bins += 1
    except Exception as e:
        failed.append((r.get('sample_name'), str(e)[:70]))

print(f"{OK}{updated_bins} detail bin(s) updated")
for name, why in failed:
    print(f"{BAD}  {name}: {why}")
if failed:
    die("some detail bins could not be updated — index left unchanged",
        "Fix the cause and re-run; nothing has been lost.")

by_bin = {r.get('bin_id') for r in selected}
for entry in index['runs']:
    if entry.get('bin_id') in by_bin:
        entry['stand'] = TO
try:
    jsonbin._write_index(index)
    print(f"{OK}index updated — {len(selected)} entr(ies) now {TO!r}")
except Exception as e:
    die(f"index write failed: {e}",
        f"Detail bins already carry {TO!r}; re-run to finish, or restore with "
        f"--restore {backup_path} --apply")

head("Done")
print(f"{len(selected)} entr(ies) now record {TO!r}.")
print("The View tab's stand filter will show them under that stand. Filtering")
print("is exact, so entries still carrying a bare family appear only under that")
print("family's own option, which disappears once the last one is numbered.")