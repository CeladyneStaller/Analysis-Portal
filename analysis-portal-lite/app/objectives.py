"""
What a sample counts toward in the R&D suite (December 24, 2026).

An objective in the suite's Execution app can follow this portal: every sample its people analyse in its quarter gives
its values to the KPIs that follow it. The R&D broker works out which samples count and what each KPI reads, from the
index this portal keeps in JSONBin. This module tells the broker when that index has changed, and keeps what it answers
about a sample just analysed, which the page shows in one line under the finished analysis:

  POST {USAGE_URL}/portal/samples  {names, why, by}, with SIGNIN_TOKEN, the secret the sign-in shares with the broker
    stored     an analysis was stored under this sample; by: who analysed it
    claimed    "This was mine"
    corrected  an admin's change: a name, a build, a stand, a claim taken back, a merge, a rebuild, a restore, a death
    removed    a sample deleted
  answers {ok, follow: how many objectives follow the portal, says: {name: [{state, objective: {id, statement}, lead,
    tail, say, ask}]}}. With none following, the page shows nothing.

Nothing waits for it: the broker is asked from a thread of its own, one question at a time, once the store is written.
One it couldn't answer is asked again after 20 seconds and after 2 minutes; past that it finds the change by itself, at
the next save in the suite or at 2 in the morning, and only the line under the analysis is missing.

Nothing is sent with SIGNIN=off (a test portal, whose samples are not the suite's), nor without SIGNIN_TOKEN or
USAGE_URL. A broker from before December 24 answers 404 and is left alone for an hour.

Setting: EXECUTION_URL, the suite's Execution page, which the line's objective opens. Unset, the live one.
"""

import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from app import signin

EXECUTION_URL = "https://celadynestaller.github.io/rd-gantt-v2/execution_app.html"
NAMES_MAX, NAME_MAX = 50, 200          # as the broker takes them
AGAIN_S = (20, 120)                    # when a question it couldn't answer is asked again
AWAY_S = 3600                          # how long a broker that doesn't know the question is left alone
TIMEOUT_S = 30                         # it may be working out another sample first
SAYS_MAX = 12                          # objectives told about, for one sample
STATES = ("in", "blank", "left", "no", "when", "other", "none")
_one = ThreadPoolExecutor(max_workers=1, thread_name_prefix="objectives")
_away = {"until": 0.0}
_known = {"follow": None}                # how many objectives followed the portal, when the broker last said


def execution_url():
    """The suite's Execution page: EXECUTION_URL when it is a web address, else the live one."""
    url = (os.environ.get("EXECUTION_URL") or "").strip()
    return url if re.fullmatch(r"https?://[^\s\"'<>?#]+", url) else EXECUTION_URL


def on():
    cfg = signin.Settings()
    return not cfg.off and bool(cfg.token) and bool(cfg.url) and time.monotonic() >= _away["until"]


def expected():
    """Whether a line is likely to come: something followed the portal when the broker last answered."""
    return bool(_known["follow"])


def tell(names, why, by="", then=None):
    """Tell the broker these samples changed, in the background. `then` is called once, with what it says of them (`told`)
    or None when the first try got no answer. Returns whether anything is on its way: with False, `then` is never called."""
    if not on():
        return False
    names = [n for n in dict.fromkeys(str(n or "").strip() for n in names) if n and len(n) <= NAME_MAX][:NAMES_MAX]
    try:
        _one.submit(_ask, names, why, str(by or ""), then, 0)
    except RuntimeError:                                       # the server is stopping: the broker finds it by itself
        return False
    return True


def _ask(names, why, by, then, tries):
    out = None
    try:
        status, data = signin.broker_post(signin.Settings(), "/portal/samples", {"names": names, "why": why, "by": by}, timeout=TIMEOUT_S)
        if status == 200 and data and data.get("ok") is True:
            _known["follow"] = data.get("follow")
            out = told(data)
        elif status in (404, 405):
            _away["until"] = time.monotonic() + AWAY_S
            print("[objectives] this broker doesn't take samples yet (POST /portal/samples): deploy its December 24 patch", flush=True)
        elif status in (401, 403):
            print("[objectives] the broker refused the portal: is SIGNIN_TOKEN the same on both?", flush=True)
        elif status == 0 or status >= 500:
            print(f"[objectives] {why}: no answer from the broker ({status or 'unreachable'}: {(data or {}).get('reason') or '-'})", flush=True)
            if (data or {}).get("reason") != "off" and tries < len(AGAIN_S):
                t = threading.Timer(AGAIN_S[tries], lambda: _again(names, why, by, tries + 1))
                t.daemon = True
                t.start()
        else:
            print(f"[objectives] {why}: the broker answered {status}", flush=True)
    except Exception as e:  # noqa: BLE001 — a line under an analysis is never worth more than the analysis
        print(f"[objectives] {why}: {type(e).__name__}: {e}", flush=True)
    finally:
        if then:
            then(out)


def _again(names, why, by, tries):
    try:
        _one.submit(_ask, names, why, by, None, tries)
    except RuntimeError:
        pass


def told(data):
    """What the page needs of the broker's answer: {name: [{state, id, objective, lead, tail, say, ask}]}, {} while nothing
    follows the portal. Only plain text goes on, each part cut to a line's length."""
    if not data.get("follow") or not isinstance(data.get("says"), dict):
        return {}
    text = lambda v, n=400: str(v)[:n] if isinstance(v, str) else ""      # noqa: E731
    out = {}
    for name, l in data["says"].items():
        rows = []
        for x in l if isinstance(l, list) else []:
            if not isinstance(x, dict) or x.get("state") not in STATES:
                continue
            o = x.get("objective") if isinstance(x.get("objective"), dict) else {}
            rows.append({"state": x["state"], "id": text(o.get("id"), 120), "objective": text(o.get("statement")), "lead": text(x.get("lead")),
                         "tail": text(x.get("tail")), "say": text(x.get("say"), 1200), "ask": "build" if x.get("ask") == "build" else ""})
        if rows:
            out[str(name)] = rows[:SAYS_MAX]
    return out


def names_in(out):
    """The samples a claim or an admin's change touched, from what it returned (owners.py, admin.py): a name each, the new
    one of a rename."""
    if not isinstance(out, dict):
        return []
    rows = [out.get("to") if "from" in out else None, out.get("keep_name"), out.get("sample_name")]
    for key in ("samples", "claimed", "changes", "removals", "repairs", "restoring", "entries", "merged"):
        for x in out.get(key) if isinstance(out.get(key), list) else []:
            if isinstance(x, dict):
                rows.append(x.get("sample_name") or x.get("keep_name"))
    return [n for n in dict.fromkeys(rows) if isinstance(n, str) and n]
