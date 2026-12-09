"""Help's words for the page (December 8, 2026): app/help/*.json and RELEASES.md, read and checked once as the
server starts, and put into the page as #portalHelpData for PortalHelp (index.html).

A file missing or out of shape stops the server's start with what's wrong, rather than serving a page whose help is
broken. scripts/helpers/test_help.py checks the rest: that every button has a key with words, every guide's step a
button, every script on the menu its words, and the notes' keys.
"""
import json
import re
from pathlib import Path

APP = Path(__file__).parent
HELP_DIR = APP / "help"
RELEASES = APP.parent / "RELEASES.md"
SLOT = '<script id="portalHelpData" type="application/json">null</script>'

# The tabs in Help's order, each with its file and its keys' prefix; shared.json holds the header (top.), Help's own
# words (help.), the shared Close and Cancel (ui.) and the small windows (Compare Selected's, the plot viewer, the
# statistical curve's), these under their tab's prefix.
TABS = [("analysis", "analysis", "an."), ("recall", "recall", "rc."), ("compare", "comparisons", "cmp."),
        ("trends", "trends", "tr."), ("admin", "admin", "adm.")]
SHARED = {"top.": "top", "help.": "help", "ui.": "ui", "an.": "analysis", "rc.": "recall", "cmp.": "compare", "tr.": "trends",
          "adm.": "admin"}
WORD_FIELDS = {"label", "does", "group", "off", "who", "where", "find", "icon", "open"}
STEP_FIELDS = {"say", "key", "done", "click"}
DONE_RE = re.compile(r"^(tab:[a-z]+|value:[a-z]+\.[a-z0-9.]+|files|open:[A-Za-z]+|pane:\d|css:.+)$")
KEY_RE = re.compile(r"^(top|an|rc|cmp|tr|adm|help|ui)\.[a-z0-9]+(\.[a-z0-9]+)*$")
NOTE_HEAD = re.compile(r"^(\d{4}-\d{2}-\d{2}) · (.+)$")


class HelpError(ValueError):
    pass


def _read(name):
    p = HELP_DIR / f"{name}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise HelpError(f"app/help/{name}.json is missing")
    except json.JSONDecodeError as e:
        raise HelpError(f"app/help/{name}.json is not JSON: {e}")


def _words(name, body, tab, prefixes, out):
    words = body.get("words")
    if not isinstance(words, dict) or not words:
        raise HelpError(f"app/help/{name}.json has no words")
    for k, w in words.items():
        if not KEY_RE.match(k):
            raise HelpError(f"app/help/{name}.json: {k!r} is not a help key")
        where = next((t for p, t in prefixes.items() if k.startswith(p)), None)
        if where is None:
            raise HelpError(f"app/help/{name}.json: {k} belongs in another file (its prefix)")
        if k in out:
            raise HelpError(f"app/help/{name}.json: {k} has words twice")
        if not isinstance(w, dict) or not w.get("label") or not w.get("does"):
            raise HelpError(f"app/help/{name}.json: {k} needs a label and what it does")
        extra = set(w) - WORD_FIELDS
        if extra:
            raise HelpError(f"app/help/{name}.json: {k} has {sorted(extra)}, which words don't take")
        out[k] = dict(w, tab=where if tab is None else tab)


def notes(text):
    """RELEASES.md's notes, newest first: date, title, show, quiet, admin, text."""
    out = []
    for block in re.split(r"^## ", text, flags=re.M)[1:]:
        head, _, body = block.partition("\n")
        m = NOTE_HEAD.match(head.strip())
        if not m:
            raise HelpError(f"RELEASES.md: {head.strip()!r} is not '## YYYY-MM-DD · Title'")
        n = {"date": m.group(1), "title": m.group(2).strip(), "show": [], "quiet": False, "admin": False, "text": ""}
        if len(n["title"]) > 60:
            raise HelpError(f"RELEASES.md: {n['title']!r} is longer than 60 characters")
        lines = []
        for line in body.strip().split("\n"):
            t = line.strip()
            if t.startswith("show:"):
                n["show"] = [k.strip() for k in t[5:].split(",") if k.strip()]
            elif t == "quiet: yes":
                n["quiet"] = True
            elif t == "admin: yes":
                n["admin"] = n["quiet"] = True
            elif t:
                lines.append(t)
        n["text"] = " ".join(lines)
        if not n["text"]:
            raise HelpError(f"RELEASES.md: {n['title']!r} says nothing")
        out.append(n)
    if [n["date"] for n in out] != sorted((n["date"] for n in out), reverse=True):
        raise HelpError("RELEASES.md: the notes are not newest first")
    return out


def load():
    """Everything Help shows, checked: words, tabs, guides, capabilities, the analysis types and the notes."""
    words, tabs, guides, caps, scripts = {}, {}, {}, [], {}
    _words("shared", _read("shared"), None, SHARED, words)
    for tab, name, prefix in TABS:
        body = _read(name)
        t = body.get("tab") or {}
        if t.get("id") != tab or not t.get("name") or not t.get("intro") or not t.get("groups"):
            raise HelpError(f"app/help/{name}.json: its tab needs id {tab!r}, a name, an intro and groups")
        _words(name, body, tab, {prefix: tab}, words)
        tabs[tab] = {"name": t["name"], "intro": t["intro"], "groups": list(t["groups"]), "guides": list(t.get("guides", []))}
        for gid, g in (body.get("guides") or {}).items():
            if gid in guides:
                raise HelpError(f"app/help/{name}.json: guide {gid} is defined twice")
            if not g.get("title") or not g.get("blurb") or not g.get("steps"):
                raise HelpError(f"app/help/{name}.json: guide {gid} needs a title, a blurb and steps")
            for s in g["steps"]:
                if not s.get("say") or not s.get("key") or set(s) - STEP_FIELDS:
                    raise HelpError(f"app/help/{name}.json: a step of guide {gid} needs what to say and its key, only")
                if s.get("done") and not DONE_RE.match(s["done"]):
                    raise HelpError(f"app/help/{name}.json: guide {gid}: {s['done']!r} is not a rule a step can have")
            guides[gid] = dict(g, tab=tab)
        for gid in tabs[tab]["guides"]:
            if gid not in (body.get("guides") or {}):
                raise HelpError(f"app/help/{name}.json: its tab lists guide {gid}, which it doesn't define")
        items = []
        for c in body.get("caps") or []:
            if not c.get("text"):
                raise HelpError(f"app/help/{name}.json: a capability needs its text")
            items.append({"text": c["text"], "admin": bool(c.get("admin")), "since": c.get("since", ""),
                          "key": c.get("key", "")})
        if items:
            caps.append({"area": t["name"], "items": items})
        for sname, x in (body.get("scripts") or {}).items():
            if not all(x.get(f) for f in ("family", "does", "files", "stores")) or not isinstance(x.get("values"), dict):
                raise HelpError(f"app/help/{name}.json: script {sname!r} needs a family, what it does, its files, what "
                                f"it stores and its values")
            scripts[sname] = x
    try:
        text = RELEASES.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise HelpError("RELEASES.md is missing")
    return {"words": words, "tabs": tabs, "order": [t[0] for t in TABS], "guides": guides, "caps": caps,
            "scripts": scripts, "notes": notes(text)}


def payload(data):
    """The data as the page's script element holds it: JSON, with nothing that could end the element."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def inline(page, text):
    """The page with Help's data in its slot (left as it is when the page has no slot)."""
    return page.replace(SLOT, '<script id="portalHelpData" type="application/json">' + text + "</script>", 1)
