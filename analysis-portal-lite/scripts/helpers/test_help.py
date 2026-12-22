"""
The help check (December 8, 2026): Help's words (app/help/*.json, RELEASES.md) against the page
(app/templates/index.html) and the scripts the form offers (scripts.SCRIPT_MENU, SCRIPT_PARAMS).

  - every button and link, and every other element the page makes clickable, carries a key written out in full
    (data-help="rc.rd.xlsx"), or data-help="none" where a card would only get in the way: a window's backdrop, a run's
    row, a plot's thumbnail, a job's or a results group's header, a cell that only stops its row's click;
  - every key has words, and no words name a key the page doesn't; a label, what it does in 320 characters at most, its
    tab's group; words or data-off for why a button is off, wherever it can be; no title on a keyed element;
  - every guide step's key or data-step is on the page, every tab and the Admin window have This tab words and a
    guide, every capability's key has words;
  - every script on the menu has its words, and every value its form asks for says what it's for and whether it is
    checked for each sample; no words for a script or a value the form no longer has;
  - RELEASES.md is well formed and its keys have words; nothing in Help names the usage counts;
  - the review stamp: the page or a script on the menu changed since app/help/reviewed.json was stamped? It fails
    until someone has read the words of what changed and stamped it (--reviewed);
  - the release stamp: the page changed since the last note? It fails until a new note is at the top of RELEASES.md
    and --release stamps it.
Then a fixture for each refusal, and small breaks of this check that the fixtures must catch.

It reads the page's source, so an element made clickable only with addEventListener is seen when it is a button or a
link (or made with createElement); the browser check of each patch hovers what the page draws.

Run:  python3 scripts/helpers/test_help.py
      python3 scripts/helpers/test_help.py --reviewed --release
          --reviewed after reading the words of what changed; --release after adding a note at the top of RELEASES.md
"""

import copy
import hashlib
import inspect
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MPLBACKEND", "Agg")

from app import helpwords  # noqa: E402

PAGE = ROOT / "app" / "templates" / "index.html"
REVIEWED = helpwords.HELP_DIR / "reviewed.json"
RELEASED = helpwords.HELP_DIR / "released.json"
PREFIXES = ("top", "an", "rc", "cmp", "tr", "adm", "help", "ui")
KEY_LIT = re.compile(r"""['"]((?:top|an|rc|cmp|tr|adm|help|ui)\.[a-z0-9]+(?:\.[a-z0-9]+)*)['"]""")
PART_LIT = re.compile(r"""['"](?:top|an|rc|cmp|tr|adm|help|ui)\.(?:[a-z0-9]+\.)*['"]""")
# Where data-help="none" may stand, by what the element does when clicked.
NONE_OK = [
    (re.compile(r'onclick="closeCompareModalBg\(event\)"'), "the compare window's backdrop"),
    (re.compile(r'onclick="sdBackdrop\(event\)"'), "the sample details' backdrop"),
    (re.compile(r'onclick="closeLightbox\(event\)"'), "the plot viewer's backdrop"),
    (re.compile(r'onclick="openRunDetail\('), "a run's row in Recall"),
    (re.compile(r'onclick="openHistoricalPlot\('), "a stored plot's thumbnail"),
    (re.compile(r"""onclick="openLightbox\(this\.src"""), "a plot's picture in Admin › Deaths"),
    (re.compile(r'onclick="toggleJob\('), "a job's header"),
    (re.compile(r'onclick="toggleGroup\('), "a results group's header"),
    (re.compile(r'onclick="event\.stopPropagation\(\)"'), "a cell that only keeps its row's click"),
]
# Help's own card buttons: the card describes buttons, not itself.
CARD_OWN = re.compile(r'data-ph="(undo|helpfor|stop)"')
USAGE_WORDS = re.compile(r"\busage\b|\bcounting\b|\bcounted\b|\btelemetry\b|\banalytics\b|PortalUsage", re.I)
SHARED_GROUPS = {"top": "Header", "help": "Help", "ui": "Shared"}

_passed = 0
_failed = 0
_quiet = False
_hit = False


def check(label, got, want):
    global _passed, _failed, _hit
    if got == want:
        if not _quiet:
            _passed += 1
        return
    _hit = True
    if not _quiet:
        _failed += 1
        print(f"  FAIL {label}\n       got:  {got!r}\n       want: {want!r}")


# ── the page's clickable elements ─────────────────────────────────────────────────────────────────────────────────
def tag_end(src, i):
    """Where the opening tag that starts at i ends: past any ${…} inside it, and any > inside an attribute's value."""
    depth, j, quoted = 0, i, False
    while j < len(src):
        if src.startswith("${", j):
            depth += 1
            j += 2
            continue
        c = src[j]
        if depth:
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
        elif c == '"':
            quoted = not quoted
        elif c == ">" and not quoted:
            return j
        j += 1
    return j


def line_of(src, i):
    return src.count("\n", 0, i) + 1


def sites(page):
    """Every button, link and element with an onclick: (position, tag, head); "string" for an onclick written in a
    string the page puts in a tag later (a job's header), with its line."""
    out, spans = [], []
    for m in re.finditer(r"<(button|a)(?=[\s>])", page):
        e = tag_end(page, m.start())
        out.append((m.start(), m.group(1), page[m.start():e + 1]))
        spans.append((m.start(), e))
    for m in re.finditer(r"onclick=", page):
        i = m.start()
        if any(a <= i <= b for a, b in spans):
            continue
        j, found = i, None
        for _ in range(8):
            j = page.rfind("<", 0, j)
            if j < 0 or i - j > 4000:
                break
            t = re.match(r"<([a-z]+)\s", page[j:j + 20])
            if t and tag_end(page, j) >= i:
                found = (j, t.group(1))
                break
        if found:
            e = tag_end(page, found[0])
            out.append((found[0], found[1], page[found[0]:e + 1]))
            spans.append((found[0], e))
        else:
            a, b = page.rfind("\n", 0, i) + 1, page.find("\n", i)
            out.append((i, "string", page[a:b]))
    return out


def key_of(head):
    m = re.search(r'data-help="((?:[^"$]|\$\{[^}]*\})*)"', head)
    if not m:
        m = re.search(r"""data-help="('\s*\+[^+]+\+\s*')""", head)
    return m.group(1) if m else None


def dynamic(k):
    return "${" in k or k.startswith("'")


def help_block(page):
    m = re.search(r"<script>\n(/\* ═══ Help \(December 8, 2026\)[\s\S]*?PortalHelp\.start\(\);)\n</script>", page)
    return (m.start(1), m.end(1)) if m else (0, 0)


def disabled_ids(page):
    """Ids of buttons the page's script turns off."""
    ids = set(re.findall(r"getElementById\('([A-Za-z][\w-]*)'\)\.disabled\s*=", page))
    for m in re.finditer(r"(?:const|let)\s+(\w+)\s*=\s*document\.getElementById\('([A-Za-z][\w-]*)'\);", page):
        if re.search(r"\b" + re.escape(m.group(1)) + r"\.disabled\s*=", page[m.end():m.end() + 2500]):
            ids.add(m.group(2))
    return ids


def off_ids(page):
    """Ids whose reason for being off the page's script sets (data-off)."""
    ids = set(re.findall(r"getElementById\('([A-Za-z][\w-]*)'\)\.dataset\.off\s*=", page))
    for m in re.finditer(r"(?:const|let)\s+(\w+)\s*=\s*document\.getElementById\('([A-Za-z][\w-]*)'\);", page):
        if re.search(r"\b" + re.escape(m.group(1)) + r"\.dataset\.off\s*=", page[m.end():m.end() + 2500]):
            ids.add(m.group(2))
    return ids


def table_keys(page):
    """The chart types and their help keys, and the chart options and theirs, as the page writes them."""
    types = re.search(r"\nconst CMP_TYPES = \{([\s\S]*?)\n\};", page)
    helps = re.search(r"\nconst CMP_TYPE_HELP = \{([^}]*)\};", page)
    optmap = re.search(r"\{([^{}]*'cmp\.irfree'[^{}]*)\}", page)
    body = types.group(1) if types else ""
    return {"types": set(re.findall(r"^  (\w+):\s*\{", body, re.M)),
            "type_help": set(re.findall(r"(\w+): '", helps.group(1))) if helps else set(),
            "opts": set(re.findall(r"\['(\w+)',", " ".join(re.findall(r"opts:\s*(\[\[.*?\]\])", body)))),
            "opt_help": set(re.findall(r"(\w+): '", optmap.group(1))) if optmap else set()}


_SCAN = {}


def scan(page):
    """What the check reads off a page, once for each page."""
    got = _SCAN.get(page)
    if got is None:
        got = _SCAN[page] = {
            "sites": sites(page), "help": help_block(page), "dis": disabled_ids(page), "offs": off_ids(page),
            "literals": set(KEY_LIT.findall(page)),
            "steps": set(re.findall(r'data-step="([a-z]+\.[a-z0-9.]+)"', page)),
            "parts": [(m.start(), m.group(0)) for m in PART_LIT.finditer(page)],
            "made_buttons": [m.start() for m in re.finditer(r"createElement\('button'\)", page)
                             if not re.search(r"\.dataset\.help\s*=", page[m.end():m.end() + 600])],
            "made_links": [m.start() for m in re.finditer(r"createElement\('a'\)", page)
                           if not re.search(r"\.click\(\)|\.dataset\.help\s*=", page[m.end():m.end() + 800])],
            "set_keys": [x for m in re.finditer(r"\.dataset\.help\s*=\s*([^;]+);", page) for x in KEY_LIT.findall(m.group(1))],
            "tables": table_keys(page),
        }
    return got


# ── the check ─────────────────────────────────────────────────────────────────────────────────────────────────────
def problems(P):
    """Everything wrong, as (kind, what): P holds page, data, menu, params, hashes, reviewed and released."""
    page, data, menu, params = P["page"], P["data"], P["menu"], P["params"]
    words, tabs, guides = data["words"], data["tabs"], data["guides"]
    S = scan(page)
    out = []
    hb, dis, offs, steps = S["help"], S["dis"], S["offs"], S["steps"]
    named = set(S["literals"]) - steps
    help_keys = set(S["set_keys"])
    for pos, tag, head in S["sites"]:
        line = line_of(page, pos)
        if hb[0] <= pos < hb[1] and CARD_OWN.search(head):
            continue
        k = key_of(head)
        if k is None:
            out.append(("key-missing", f"index.html:{line}: {'an onclick written in a string' if tag == 'string' else '<' + tag + '>'} "
                                       f"has no data-help"))
            continue
        if not k:
            out.append(("key-missing", f"index.html:{line}: <{tag}> has an empty data-help"))
            continue
        if k == "none":
            if not any(rx.search(head) for rx, _ in NONE_OK):
                out.append(("none-misused", f"index.html:{line}: data-help=\"none\" on something that isn't a backdrop, "
                                            f"row, thumbnail or header"))
            continue
        ks = [x for x in KEY_LIT.findall(k)] if dynamic(k) else [k]
        named.update(ks)
        help_keys.update(ks)
        if re.search(r"\stitle=", head):
            out.append(("title", f"index.html:{line}: {k} has a title; the card is its tooltip (aria-label or data-note)"))
        idm = re.search(r'\sid="([\w-]+)"', head)
        can_off = re.search(r"(?<![-\w])disabled(?![-\w])", re.sub(r'data-off="[^"]*"', "", head)) or (idm and idm.group(1) in dis)
        if can_off and "data-off" not in head and not (idm and idm.group(1) in offs):
            for x in ks:
                if x in words and not words[x].get("off"):
                    out.append(("off", f"index.html:{line}: {x} can be off but says nowhere why"))
    for pos in S["made_buttons"]:
        out.append(("key-missing", f"index.html:{line_of(page, pos)}: a button made in script gets no key"))
    for pos in S["made_links"]:
        out.append(("key-missing", f"index.html:{line_of(page, pos)}: a link made in script gets no key"))
    for pos, lit in S["parts"]:
        out.append(("built-key", f"index.html:{line_of(page, pos)}: {lit} builds a key from parts"))
    named |= help_keys
    for x in sorted(help_keys | (S["literals"] - steps)):
        if x not in words:
            out.append(("no-words", f"index.html:{line_of(page, page.find(x))}: {x} has no words"))
    tb = S["tables"]
    for t in sorted(tb["types"] - tb["type_help"]):
        out.append(("table", f"index.html: chart type {t} has no key in CMP_TYPE_HELP"))
    for t in sorted(tb["opts"] - tb["opt_help"]):
        out.append(("table", f"index.html: chart option {t} has no key beside cmp.irfree's"))
    # words
    for k, w in words.items():
        if k not in named:
            out.append(("orphan", f"{k} has words, but nothing on the page names it"))
        if len(w.get("does", "")) > 320:
            out.append(("does-long", f"{k}: what it does is over 320 characters"))
        if not w.get("label"):
            out.append(("label", f"{k} has no label"))
        t = w.get("tab")
        if t in SHARED_GROUPS:
            if w.get("group") != SHARED_GROUPS[t]:
                out.append(("group", f"{k}: its group should be {SHARED_GROUPS[t]}"))
        elif w.get("group") not in [g for g in tabs[t]["groups"] if ":" not in g]:
            out.append(("group", f"{k}: group {w.get('group')!r} isn't one of {tabs[t]['name']}'s"))
        if w.get("open") and w["open"] not in steps and w["open"] not in named:
            out.append(("open", f"{k}: opens {w['open']}, which isn't on the page"))
        for f in ("label", "does", "off", "who", "where", "find"):
            if USAGE_WORDS.search(w.get(f) or ""):
                out.append(("usage", f"{k}: its words name the usage counts"))
    for tid, t in tabs.items():
        for g in t["groups"]:
            if ":" in g:
                src, name = g.split(":", 1)
                if src not in tabs or not any(w.get("tab") == src and w.get("group") == name for w in words.values()):
                    out.append(("group", f"{t['name']}: borrows {g}, which has no buttons"))
        if not t["guides"]:
            out.append(("guide-tab", f"{t['name']} has no guide"))
        for f in ("name", "intro"):
            if USAGE_WORDS.search(t.get(f, "")):
                out.append(("usage", f"{t['name']}: its words name the usage counts"))
    for gid, g in guides.items():
        for s in g["steps"]:
            for x in [s["key"]] + s.get("click", []):
                if x not in steps and x not in named:
                    out.append(("guide-key", f"guide {gid}: {x} isn't on the page"))
                elif x not in steps and x not in words:
                    out.append(("guide-key", f"guide {gid}: {x} has no words"))
            if USAGE_WORDS.search(s["say"]):
                out.append(("usage", f"guide {gid}: names the usage counts"))
        if USAGE_WORDS.search(g["title"] + " " + g["blurb"] + " " + g.get("end", "")):
            out.append(("usage", f"guide {gid}: names the usage counts"))
    for a in data["caps"]:
        for c in a["items"]:
            if c.get("key") and c["key"] not in words:
                out.append(("cap-key", f"capability {c['text'][:40]!r}: {c['key']} has no words"))
            if USAGE_WORDS.search(c["text"]):
                out.append(("usage", f"capability {c['text'][:40]!r} names the usage counts"))
    # the analysis types
    for s in menu:
        if s not in data["scripts"]:
            out.append(("type-missing", f"{s} is on the menu but has no words in analysis.json"))
            continue
        x = data["scripts"][s]
        vals = x["values"]
        said = " ".join([x.get("does", ""), x.get("files", ""), x.get("stores", "")]
                        + [v.get("why", "") + " " + v.get("blank", "") for v in vals.values()])
        if USAGE_WORDS.search(said):
            out.append(("usage", f"{s}: its words name the usage counts"))
        for p in params.get(s, []):
            v = vals.get(p["key"])
            if not v or not v.get("why"):
                out.append(("value-missing", f"{s}: {p['key']} ({p['label']}) doesn't say what it's for"))
            elif not isinstance(v.get("sample"), bool):
                out.append(("value-mark", f"{s}: {p['key']} isn't marked for each sample or a setting"))
        for k in vals:
            if k not in [p["key"] for p in params.get(s, [])]:
                out.append(("value-extra", f"{s}: words for {k}, which its form doesn't ask for"))
    for s in data["scripts"]:
        if s not in menu:
            out.append(("type-extra", f"words for {s}, which the menu doesn't offer"))
    # the notes
    for n in data["notes"]:
        for k in n["show"]:
            if k not in words:
                out.append(("note-key", f"RELEASES.md {n['date']} · {n['title']}: shows {k}, which has no words"))
        if USAGE_WORDS.search(n["title"] + " " + n["text"]):
            out.append(("usage", f"RELEASES.md {n['date']} · {n['title']}: names the usage counts"))
    # the stamps
    rv = P["reviewed"] or {}
    for f, h in P["hashes"].items():
        if (rv.get("files") or {}).get(f) != h:
            out.append(("reviewed", f"{f} changed since the words were reviewed: read the words of what changed, then "
                                    f"python3 scripts/helpers/test_help.py --reviewed"))
    rl = P["released"] or {}
    top = data["notes"][0] if data["notes"] else None
    if rl.get("page") != P["hashes"].get("app/templates/index.html"):
        out.append(("released", "the page changed since the last note: add one at the top of RELEASES.md, then "
                                "python3 scripts/helpers/test_help.py --release"))
    elif not top or rl.get("note") != top["date"] + " · " + top["title"]:
        out.append(("released", "RELEASES.md's top note isn't the one stamped: python3 scripts/helpers/test_help.py --release"))
    return out


# ── what the check reads ──────────────────────────────────────────────────────────────────────────────────────────
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def menu_and_params():
    import scripts as S
    files = {"scripts/__init__.py": ROOT / "scripts" / "__init__.py"}
    for name in S.SCRIPT_MENU:
        f = Path(inspect.getsourcefile(S.SCRIPT_REGISTRY[name])).resolve()
        files[f.relative_to(ROOT).as_posix()] = f
    return list(S.SCRIPT_MENU), {k: list(v) for k, v in S.SCRIPT_PARAMS.items()}, files


def read_json(p):
    try:
        return json.loads(p.read_text())
    except FileNotFoundError:
        return None


def inputs():
    menu, params, files = menu_and_params()
    files["app/templates/index.html"] = PAGE
    return {"page": PAGE.read_text(), "data": helpwords.load(), "menu": menu, "params": params,
            "hashes": {k: sha(v) for k, v in sorted(files.items())}, "reviewed": read_json(REVIEWED),
            "released": read_json(RELEASED)}


def stamp(flags):
    P = inputs()
    if "--reviewed" in flags:
        REVIEWED.write_text(json.dumps({"stamped": date.today().isoformat(), "files": P["hashes"]}, indent=1) + "\n")
        print("Stamped app/help/reviewed.json: the words were read against", ", ".join(P["hashes"]))
    if "--release" not in flags:
        return 0
    top = P["data"]["notes"][0]
    note = top["date"] + " · " + top["title"]
    rl = P["released"] or {}
    if rl.get("page") and rl.get("page") != P["hashes"]["app/templates/index.html"] and rl.get("note") == note:
        print(f"The page changed, but RELEASES.md's top note is still {note!r}: add a note for this patch first.")
        return 1
    RELEASED.write_text(json.dumps({"note": note, "page": P["hashes"]["app/templates/index.html"]}, indent=1,
                                   ensure_ascii=False) + "\n")
    print(f"Stamped app/help/released.json with {note!r}")
    return 0


# ── the fixtures: each refusal, made once ─────────────────────────────────────────────────────────────────────────
def kinds(P):
    return sorted({k for k, _ in problems(P)})


def with_page(P, old, new, n=1):
    assert P["page"].count(old) == n, (old, P["page"].count(old))
    Q = dict(P)
    Q["page"] = P["page"].replace(old, new)
    return Q


def with_data(P, fn):
    Q = dict(P)
    Q["data"] = copy.deepcopy(P["data"])
    fn(Q["data"])
    return Q


def fixtures(P):
    def refused(label, Q, kind):
        check("refused: " + label, kind in kinds(Q), True)
    check("the real page and words: no problem", problems(P), [])
    refused("a button with no key", with_page(P, 'data-help="rc.refresh" ', ''), "key-missing")
    refused("a link with no key", with_page(P, 'data-help="an.job.dlall" ', ''), "key-missing")
    refused("a link with no onclick and no key", with_page(P, '<a class="lb-dl" id="lb-dl" data-help="an.lb.dl" download>',
                                                         '<a class="lb-dl" id="lb-dl" download>'), "key-missing")
    refused("a clickable span with no key", with_page(P, 'data-help="rc.ana" ', ''), "key-missing")
    refused("a job header's onclick in a string with no key",
            with_page(P, '`data-help="none" onclick="toggleJob(', '`onclick="toggleJob('), "key-missing")
    refused("a button made in script with no key", with_page(P, "  btn.dataset.help = 'an.past';\n", ''), "key-missing")
    refused("none on a real button", with_page(P, 'data-help="rc.refresh"', 'data-help="none"'), "none-misused")
    refused("an empty key", with_page(P, 'data-help="rc.refresh"', 'data-help=""'), "key-missing")
    refused("a guide's field used as a button's key, with no words", with_page(P, 'data-help="rc.refresh"', 'data-help="rc.search"'),
            "no-words")
    refused("a > inside an attribute doesn't hide a title",
            with_page(P, 'data-help="rc.refresh" onclick="loadViewRuns(true)"',
                      'data-help="rc.refresh" onclick="if (1 > 0) loadViewRuns(true)" title="Refetch"'), "title")
    refused("a chart type with no key", with_page(P, "\n  elx_dur: 'cmp.type.edur' };", "\n  };"), "table")
    refused("a chart option with no key", with_page(P, "power: 'cmp.power', ", ""), "table")
    refused("a script's words that name the usage counts",
            with_data(P, lambda d: d["scripts"]["FC Durability"].__setitem__("stores", "The usage page.")), "usage")
    refused("a guide's last words that name the usage counts",
            with_data(P, lambda d: d["guides"]["run"].__setitem__("end", "Counted on the usage page.")), "usage")
    refused("a key with no words", with_data(P, lambda d: d["words"].pop("rc.refresh")), "no-words")
    refused("a key made in script with no words", with_data(P, lambda d: d["words"].pop("an.identify.folders")), "no-words")
    refused("words nothing names", with_data(P, lambda d: d["words"].__setitem__(
        "rc.gone", {"label": "Gone", "does": "Nothing.", "group": "Finding runs", "tab": "recall"})), "orphan")
    refused("a key built from parts", with_page(P, "'adm.apply.dup', 'adm.apply.rename'", "'adm.apply.' + 'dup', 'adm.apply.rename'"),
            "built-key")
    refused("a title on a keyed button", with_page(P, 'data-help="rc.refresh" ', 'data-help="rc.refresh" title="Refetch" '),
            "title")
    refused("a button that can be off with no reason", with_data(P, lambda d: d["words"]["cmp.export"].pop("off")), "off")
    refused("what it does over 320 characters",
            with_data(P, lambda d: d["words"]["rc.refresh"].__setitem__("does", "x" * 321)), "does-long")
    refused("no label", with_data(P, lambda d: d["words"]["rc.refresh"].__setitem__("label", "")), "label")
    refused("a group the tab doesn't have",
            with_data(P, lambda d: d["words"]["rc.refresh"].__setitem__("group", "Elsewhere")), "group")
    refused("a header key out of the header group",
            with_data(P, lambda d: d["words"]["top.help"].__setitem__("group", "Finding runs")), "group")
    refused("a borrowed group with no buttons",
            with_data(P, lambda d: d["tabs"]["recall"]["groups"].append("analysis:Nowhere")), "group")
    refused("words that name the usage counts",
            with_data(P, lambda d: d["words"]["rc.refresh"].__setitem__("does", "Also feeds the usage page.")), "usage")
    refused("a note that names the counting",
            with_data(P, lambda d: d["notes"][0].__setitem__("text", "Help opened is counted now.")), "usage")
    refused("a tab with no guide", with_data(P, lambda d: d["tabs"]["trends"].__setitem__("guides", [])), "guide-tab")
    refused("a guide step whose button is gone",
            with_data(P, lambda d: d["guides"]["find"]["steps"][3].__setitem__("key", "rc.rd.gone")), "guide-key")
    def ghost(d):
        d["words"]["rc.ghost"] = {"label": "Ghost", "does": "Nothing.", "group": "Finding runs", "tab": "recall"}
        d["guides"]["find"]["steps"][3]["key"] = "rc.ghost"
    refused("a guide step whose button has words but isn't on the page", with_data(P, ghost), "guide-key")
    refused("a guide step's click key with no words",
            with_data(P, lambda d: d["guides"]["run"]["steps"][5]["click"].append("an.nothing")), "guide-key")
    refused("a capability whose key has no words",
            with_data(P, lambda d: d["caps"][0]["items"][0].__setitem__("key", "an.nothing")), "cap-key")
    refused("an Open that isn't on the page",
            with_data(P, lambda d: d["words"]["rc.rd.xlsx"].__setitem__("open", "rc.nowhere")), "open")
    Q = dict(P, menu=P["menu"] + ["H2 Crossover"])
    refused("a script on the menu with no words", Q, "type-missing")
    Q = dict(P, menu=[m for m in P["menu"] if m != "Electrolyzer Durability"])
    refused("words for a script the menu doesn't offer", Q, "type-extra")
    Q = dict(P, params=dict(P["params"], **{"FC Durability": P["params"]["FC Durability"] + [
        {"key": "new_knob", "label": "New Knob", "type": "number", "default": 1}]}))
    refused("a new value on a script's form", Q, "value-missing")
    refused("a value not marked for each sample or a setting",
            with_data(P, lambda d: d["scripts"]["FC Durability"]["values"]["geo_area"].pop("sample")), "value-mark")
    Q = dict(P, params=dict(P["params"], **{"FC Durability": [p for p in P["params"]["FC Durability"]
                                                               if p["key"] != "rate_window_h"]}))
    refused("words for a value the form dropped", Q, "value-extra")
    refused("a note showing a key with no words",
            with_data(P, lambda d: d["notes"][0]["show"].append("rc.nothing")), "note-key")
    Q = dict(P, hashes=dict(P["hashes"], **{"app/templates/index.html": "0" * 64}))
    refused("the page changed since the review", Q, "reviewed")
    Q = dict(P, hashes=dict(P["hashes"], **{"scripts/__init__.py": "0" * 64}))
    refused("the script registry changed since the review", Q, "reviewed")
    refused("the page changed since the last note", dict(P, released=dict(P["released"] or {}, page="0" * 64)), "released")
    refused("a new note not stamped", with_data(P, lambda d: d["notes"].insert(0, dict(d["notes"][0], title="Another"))),
            "released")
    # RELEASES.md read by the server's reader
    for label, text in (("a note with no date", "## Help\nWords.\n"),
                        ("a title over 60 characters", "## 2026-12-08 · " + "x" * 61 + "\nWords.\n"),
                        ("notes out of order", "## 2026-12-01 · Old\nA.\n\n## 2026-12-08 · New\nB.\n"),
                        ("a note that says nothing", "## 2026-12-08 · Empty\nshow: top.help\n")):
        try:
            helpwords.notes(text)
            check("RELEASES.md refused: " + label, "accepted", "refused")
        except helpwords.HelpError:
            check("RELEASES.md refused: " + label, "refused", "refused")
    n = helpwords.notes("## 2026-12-08 · A\nshow: a.b, c.d\nadmin: yes\nOne line\nand two.\n")[0]
    check("RELEASES.md read: keys, admin as quiet, the text joined",
          (n["show"], n["admin"], n["quiet"], n["text"]), (["a.b", "c.d"], True, True, "One line and two."))


# ── small breaks of this check that the fixtures must catch ───────────────────────────────────────────────────────
MUTANTS = [
    ("sites skip buttons and links", 'r"<(button|a)(?=[\\s>])"', 'r"<(nothing)(?=[\\s>])"'),
    ("sites skip other clickable elements", 'for m in re.finditer(r"onclick=", page):', 'for m in []:'),
    ("onclick in strings not read", 'out.append((i, "string", page[a:b]))', 'pass'),
    ("a site's key misread", 'return m.group(1) if m else None', 'return m.group(1) if m else "rc.refresh"'),
    ("a > in an attribute ends the tag", 'elif c == ">" and not quoted:', 'elif c == ">":'),
    ("empty keys allowed", 'if not k:\n            out.append(("key-missing"', 'if False:\n            out.append(("key-missing"'),
    ("a field's key used on a button needs no words", 'for x in sorted(help_keys | (S["literals"] - steps)):',
     'for x in sorted(S["literals"] - steps):'),
    ("chart types unchecked", 'for t in sorted(tb["types"] - tb["type_help"]):', 'for t in []:'),
    ("chart options unchecked", 'for t in sorted(tb["opts"] - tb["opt_help"]):', 'for t in []:'),
    ("scripts' words not read for the counts", 'if USAGE_WORDS.search(said):', 'if False:'),
    ("a guide's end not read for the counts", 'g["blurb"] + " " + g.get("end", "")', 'g["blurb"]'),
    ("none allowed anywhere", 'if not any(rx.search(head) for rx, _ in NONE_OK):', 'if False:'),
    ("named keys need no words", 'for x in sorted(help_keys | (S["literals"] - steps)):', 'for x in []:'),
    ("titles allowed", 'if re.search(r"\\stitle=", head):', 'if False:'),
    ("off never asked for", 'if x in words and not words[x].get("off"):', 'if False:'),
    ("orphans allowed", 'if k not in named:\n            out.append(("orphan"', 'if False:\n            out.append(("orphan"'),
    ("built keys allowed", 'for pos, lit in S["parts"]:', 'for pos, lit in []:'),
    ("script-made buttons unchecked", 'for pos in S["made_buttons"]:', 'for pos in []:'),
    ("long words allowed", 'if len(w.get("does", "")) > 320:', 'if len(w.get("does", "")) > 3200:'),
    ("groups unchecked", 'elif w.get("group") not in [g for g in tabs[t]["groups"] if ":" not in g]:', 'elif False:'),
    ("usage words allowed", 'USAGE_WORDS.search(w.get(f) or "")', 'False'),
    ("tabs without guides allowed", 'if not t["guides"]:', 'if False:'),
    ("guide keys unchecked", 'if x not in steps and x not in named:', 'if False:'),
    ("capability keys unchecked", 'if c.get("key") and c["key"] not in words:', 'if False:'),
    ("menu unchecked", 'if s not in data["scripts"]:\n            out.append(("type-missing"', 'if False:\n            out.append(("type-missing"'),
    ("values unchecked", 'if not v or not v.get("why"):', 'if False:'),
    ("marks unchecked", 'elif not isinstance(v.get("sample"), bool):', 'elif False:'),
    ("extra values allowed", 'if k not in [p["key"] for p in params.get(s, [])]:', 'if False:'),
    ("extra scripts allowed", 'if s not in menu:\n            out.append(("type-extra"', 'if False:\n            out.append(("type-extra"'),
    ("note keys unchecked", 'if k not in words:\n                out.append(("note-key"', 'if False:\n                out.append(("note-key"'),
    ("review stamp ignored", 'if (rv.get("files") or {}).get(f) != h:', 'if False:'),
    ("release stamp ignored", 'if rl.get("page") != P["hashes"].get("app/templates/index.html"):', 'if False:'),
    ("new notes need no stamp", 'elif not top or rl.get("note") != top["date"] + " · " + top["title"]:', 'elif False:'),
]


def mutants(P):
    global _quiet, _hit
    src = Path(__file__).read_text()
    start, end = src.index("# ── the page's clickable elements"), src.index("# ── what the check reads")
    body = src[start:end]
    for label, a, b in MUTANTS:
        n = body.count(a)
        if n != 1:
            check(f"mutant anchor found once: {label}", n, 1)
            continue
        ns = dict(globals())
        exec(body.replace(a, b), ns)
        # a break of the scanner reads the pages afresh; the others share what was read
        ns["_SCAN"] = {} if body.index(a) < body.index("def problems(P):") else _SCAN
        saved = globals()["problems"]
        globals()["problems"] = ns["problems"]
        _quiet, _hit = True, False
        try:
            fixtures(P)
        except Exception:
            _hit = True
        _quiet = False
        globals()["problems"] = saved
        check(f"mutant caught: {label}", _hit, True)


if __name__ == "__main__":
    flags = set(sys.argv[1:])
    if flags:
        if flags - {"--reviewed", "--release"}:
            sys.exit("usage: test_help.py [--reviewed] [--release]")
        sys.exit(stamp(flags))
    P = inputs()
    for kind, what in problems(P):
        print(f"  {kind}: {what}")
    fixtures(P)
    mutants(P)
    w = P["data"]["words"]
    print(f"{len(w)} words, {len(P['data']['guides'])} guides, "
          f"{sum(len(a['items']) for a in P['data']['caps'])} capabilities, {len(P['data']['notes'])} notes")
    print(f"{_passed} passed, {_failed} failed")
    sys.exit(1 if _failed else 0)
