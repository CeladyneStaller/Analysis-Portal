"""
What a sample counts toward in the R&D suite (app/objectives.py, December 24, 2026): what the broker is told and when, what
becomes of its answer, the finished job that carries it, who made an admin's change, and the area an index entry carries.
The app is called directly over ASGI and the R&D broker is a small HTTP server on this machine. JSONBin is mocked; every
name and number is invented. Then small breaks of the code, which these checks must catch.

Run:  python3 scripts/helpers/test_objectives.py
"""

import asyncio
import contextlib
import copy
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="objectives_"))
for k in ("USAGE_URL", "USAGE_TOKEN", "SIGNIN", "SIGNIN_TOKEN", "SESSION_SECRET", "FRAME_ANCESTORS", "EXECUTION_URL"):
    os.environ.pop(k, None)
os.environ.update(JOBS_DIR=str(TMP / "jobs"), ADMIN_CODE="code", JSONBIN_API_KEY="k", JSONBIN_COLLECTION_ID="c",
                  JSONBIN_INDEX_BIN_ID="IDX", MPLBACKEND="Agg")

import app.main as portal                                            # noqa: E402
from app import objectives as ob, signin                              # noqa: E402
from scripts.helpers import admin, jsonbin, owners                    # noqa: E402
from scripts.helpers.record import build_index_entry, entry_area, merge_detail_record, merge_index_entry   # noqa: E402

TOKEN, SECRET = "test-signin-token-not-a-secret", "test-session-secret-not-a-secret"
MAYA, DANA = "maya@example.com", "dana@example.com"
S13, S14 = "270112_LR-SSC-13", "270112_LR-SSC-14"
_passed = _failed = _missed = 0
_quiet = False


def check(name, got, want):
    global _passed, _failed, _missed
    if got == want:
        _passed += 0 if _quiet else 1
    elif _quiet:
        _missed += 1
    else:
        _failed += 1
        print(f"  FAIL {name}\n       got:  {got!r}\n       want: {want!r}")


# ── the broker: records each request, and answers as BROKER says: a list is taken one after another, the last kept ──
BROKER = {"seen": [], "answers": [], "hold": None}


class FakeBroker(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        BROKER["seen"].append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        if BROKER["hold"]:
            BROKER["hold"].wait(5)
        l = BROKER["answers"]
        status, answer = (l.pop(0) if len(l) > 1 else l[0]) if l else (404, {"detail": "Not Found"})
        answer = answer(body) if callable(answer) else answer
        raw = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeBroker)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d" % srv.server_address[1]
IN = {"state": "in", "objective": {"id": "OBJ-1", "statement": "Show a 20% RH gain"}, "lead": "Counts toward", "tail": ", for all 5 of its KPIs.",
      "say": "It’s the best so far for current density at 0.6 V.", "ask": ""}
BLANK = {"state": "blank", "objective": {"id": "OBJ-2", "statement": "Lock the build"}, "lead": "Doesn’t count yet toward", "tail": ": it has no cell build.",
         "say": "It asks for its base membrane.", "ask": "build"}
SAYS = lambda *rows, follow=2: lambda b: {"ok": True, "follow": follow, "changed": [], "says": {n: list(rows) for n in b["names"]}}   # noqa: E731


def setup(answers=None, **env):
    """The sign-in's settings, and the broker's answers. Nothing asked yet."""
    quiet_until_done()
    BROKER["seen"].clear()
    BROKER["answers"] = [answers] if isinstance(answers, tuple) else list(answers or [])
    ob._away["until"] = 0.0
    ob._known["follow"] = None
    for k, v in dict({"USAGE_URL": URL, "SIGNIN_TOKEN": TOKEN, "SESSION_SECRET": SECRET, "SIGNIN": None, "EXECUTION_URL": None}, **env).items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def quiet_until_done():
    """Everything asked of the pushes and of the broker is over."""
    portal.push_executor.submit(lambda: None).result(10)
    ob._one.submit(lambda: None).result(10)
    ob._one.submit(lambda: None).result(10)


def told():
    quiet_until_done()
    return [x["body"] for x in BROKER["seen"]]


def said(fn):
    """What it prints, and what it returns."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        r = fn()
        quiet_until_done()
    return out.getvalue(), r


def call(method, path, body=None, who=DANA):
    """One request to the app over ASGI, signed in as `who`: (status, JSON)."""
    now = signin.now_ms()
    head = {"content-type": "application/json", "sec-fetch-site": "same-origin"}
    if who:
        head["cookie"] = "portal_session=" + signin.sign({"e": who, "n": "Dana Ortiz", "exp": now + 10 ** 9, "chk": now, "i": now}, SECRET)
    raw = json.dumps(body).encode() if body is not None else b""
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https", "path": path,
             "raw_path": path.encode(), "query_string": b"", "root_path": "", "headers": [(k.encode(), v.encode()) for k, v in head.items()],
             "client": ("10.1.2.3", 50000), "server": ("portal.example", 443)}
    sent, chunks = [], [raw]

    async def receive():
        return {"type": "http.request", "body": chunks.pop(0) if chunks else b"", "more_body": False}

    async def send(m):
        sent.append(m)
    asyncio.run(portal.app(scope, receive, send))
    out = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return next(m for m in sent if m["type"] == "http.response.start")["status"], json.loads(out or b"null")


def finish(name=S13, by=MAYA, pushed=True, script="Fuel Cell Full Analysis", job="job-1"):
    """A job that has just finished, taken through the push: what each poll of it then says."""
    portal.jobs[job] = {"job_id": job, "status": "running", "script": script, "sample_name": name, "params": {}, "submitted_at": "2027-01-12T10:00:00"}
    if by:
        portal.job_by[job] = (by, "Maya Okafor")
    real = jsonbin.push_job_metrics
    jsonbin.push_job_metrics = pushed if callable(pushed) else lambda **kw: {"pushed": pushed, "reason": None if pushed else "no store", "bin_id": "B1"}
    fut = Future()
    fut.set_result({"output_files": ["x.png"], "output_groups": {}, "script_result": {}, "sample_name": name})
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            portal._on_job_done(job, fut)
            portal.push_executor.submit(lambda: None).result(10)
    finally:
        jsonbin.push_job_metrics = real
    return lambda: {k: portal.jobs[job].get(k) for k in ("status", "push_pending", "counts_pending", "counts_say", "counts")}


def checks():
    # ════════════════════════════════════════════════════ what is sent, and when nothing is
    setup((200, SAYS(IN)))
    got = []
    check("told in the background", ob.tell([S13, " " + S14 + " ", S13, "", None, "x" * 300], "stored", MAYA, then=got.append), True)
    check("the names once each, the reason and who", told(), [{"names": [S13, S14], "why": "stored", "by": MAYA}])
    check("to the broker's route, with the secret they share", [(x["path"], x["auth"]) for x in BROKER["seen"]], [("/portal/samples", "Bearer " + TOKEN)])
    row = {"state": "in", "id": "OBJ-1", "objective": "Show a 20% RH gain", "lead": "Counts toward", "tail": ", for all 5 of its KPIs.",
           "say": "It’s the best so far for current density at 0.6 V.", "ask": ""}
    check("what it says of each, once", got, [{S13: [row], S14: [row]}])
    ob.tell([f"270112_S{n}" for n in range(70)], "corrected")
    check("at most 50 names at a time: the broker works all of them out again anyway", (len(told()[-1]["names"]), told()[-1]["by"]), (50, ""))
    ob.tell([], "corrected", DANA)
    check("no name known: still told", told()[-1], {"names": [], "why": "corrected", "by": DANA})
    for what, env in (("sign-in off, a test portal", {"SIGNIN": "off"}), ("no secret", {"SIGNIN_TOKEN": None}), ("no broker", {"USAGE_URL": None})):
        setup((200, SAYS(IN)), **env)
        got = []
        check(what + ": nothing is sent, and nobody is called back", (ob.tell([S13], "stored", MAYA, then=got.append), told(), got), (False, [], []))

    # ════════════════════════════════════════════════════ its answers
    setup((200, SAYS(IN, follow=0)))
    got = []
    ob.tell([S13], "stored", MAYA, then=got.append)
    told()
    check("no objective follows the portal: nothing to show, and none expected next time", (got, ob.expected()), ([{}], False))
    setup((200, SAYS(dict(IN, extra="x", lead=5), BLANK, {"state": "?"}, "x", *[IN] * 20)))
    got = []
    ob.tell([S13], "stored", MAYA, then=got.append)
    told()
    check("only what the page shows goes on, text as text, twelve at most", ([sorted(x) for x in got[0][S13][:2]], got[0][S13][0]["lead"], got[0][S13][1]["ask"], [x["state"] for x in got[0][S13]]),
          ([sorted(row)] * 2, "", "build", ["in", "blank"] + ["in"] * 10))
    check("and an answer is expected next time", ob.expected(), True)
    check("an answer of another shape", [ob.told(x) for x in ({"follow": 1}, {"follow": 1, "says": []}, {"follow": 1, "says": {S13: "x"}}, {"follow": 1, "says": {S13: []}})], [{}] * 4)

    # ════════════════════════════════════════════════════ a broker that can't answer
    real = ob.AGAIN_S
    ob.AGAIN_S = (0.05, 0.05)
    try:
        setup([(503, {"ok": False, "reason": "unavailable"}), (503, {"ok": False, "reason": "failed"}), (200, SAYS(IN))])
        got = []
        out, _ = said(lambda: (ob.tell([S13], "stored", MAYA, then=got.append), time.sleep(0.5)))
        check("asked again after 20 seconds and after 2 minutes; the page is told once, that there is no answer", (len(told()), got, [x["names"] for x in told()]), (3, [None], [[S13]] * 3))
        check("said in the log, with why", out.count("no answer from the broker (503: unavailable)") + out.count("(503: failed)"), 2)
        setup((503, {"ok": False, "reason": "unavailable"}))
        said(lambda: (ob.tell([S13], "stored"), time.sleep(0.5)))
        check("twice more, then left to the broker itself", len(told()), 3)
        setup((503, {"ok": False, "reason": "off"}))
        said(lambda: (ob.tell([S13], "stored"), time.sleep(0.3)))
        check("a broker whose objectives are turned off isn't asked again", len(told()), 1)
        setup((400, {"ok": False, "reason": "bad"}))
        said(lambda: (ob.tell([S13], "stored"), time.sleep(0.3)))
        check("nor one that wouldn't take the question", len(told()), 1)
        setup((401, {"detail": "no"}))
        out, _ = said(lambda: (ob.tell([S13], "stored"), time.sleep(0.3)))
        check("a secret that isn't the same on both: said, not asked again", (len(told()), "is SIGNIN_TOKEN the same on both?" in out, TOKEN in out), (1, True, False))
        setup((404, {"detail": "Not Found"}))
        out, _ = said(lambda: (ob.tell([S13], "stored"), time.sleep(0.2), quiet_until_done(), ob.tell([S14], "stored")))
        check("a broker from before is left alone for an hour", (len(told()), "deploy its December 24 patch" in out, ob.on(), round((ob._away["until"] - time.monotonic()) / 60)), (1, True, False, 60))
        setup((200, SAYS(IN)), USAGE_URL="http://127.0.0.1:9")
        got = []
        out, _ = said(lambda: (ob.tell([S13], "stored", then=got.append), time.sleep(0.4)))
        check("one that can't be reached: no answer, and nothing breaks", (got, "unreachable" in out), ([None], True))
    finally:
        ob.AGAIN_S = real
    check("asked again after 20 s and 2 min; an hour's rest; half a minute for an answer", (ob.AGAIN_S, ob.AWAY_S, ob.TIMEOUT_S), ((20, 120), 3600, 30))

    # ════════════════════════════════════════════════════ a finished analysis
    setup((200, SAYS(IN, BLANK)))
    BROKER["hold"] = hold = threading.Event()
    state = finish()
    first = state()
    check("stored: its push is over, and what it counts toward is on its way, in the same moment", (first["status"], first["push_pending"], first["counts_pending"], first["counts"]), ("complete", False, True, None))
    hold.set()
    BROKER["hold"] = None
    check("told that this sample was stored, by whoever analysed it", told(), [{"names": [S13], "why": "stored", "by": MAYA}])
    last = state()
    check("then the job says it, with the page to open", (last["counts_pending"], [x["state"] for x in last["counts"]["says"]], last["counts"]["url"]), (False, ["in", "blank"], ob.EXECUTION_URL))
    st, b = call("GET", "/api/jobs/job-1", who=MAYA)
    check("a poll of the job carries it", (st, b["counts"] == last["counts"], b["counts_pending"]), (200, True, False))
    check("the next one says a line is coming", finish(job="job-2")()["counts_say"], True)
    told()
    setup((200, SAYS(IN, follow=0)))
    state = finish(job="job-3")
    told()
    check("nothing follows the portal: no line, and none awaited", (state()["counts"], state()["counts_pending"], bool(state()["counts_say"])), (None, False, False))
    setup((503, {"ok": False, "reason": "off"}))
    state = finish(job="job-4")
    said(told)
    check("no answer: no line, and the page stops asking", (state()["counts"], state()["counts_pending"]), (None, False))
    for what, kw, env in (("not stored", {"pushed": False}, {}), ("the push broke", {"pushed": lambda **k: 1 / 0}, {}), ("no sample name", {"name": ""}, {}), ("a test portal", {}, {"SIGNIN": "off"})):
        setup((200, SAYS(IN)), **env)
        state = finish(job="job-5", **kw)
        check(what + ": the broker isn't told, and nothing is awaited", (told(), bool(state()["counts_pending"]), state()["push_pending"], state()["status"]), ([], False, False, "complete"))
    setup((200, SAYS(IN)))
    finish(script="Plot Comparison", job="job-6")
    check("a comparison of stored plots isn't a sample", told(), [])
    setup((200, SAYS(IN)))
    finish(by=None, job="job-7")
    check("with nobody recorded: told without a name", told(), [{"names": [S13], "why": "stored", "by": ""}])
    for v, want in ((None, ob.EXECUTION_URL), ("https://suite.example/exec.html", "https://suite.example/exec.html"), ("javascript:alert(1)", ob.EXECUTION_URL), ("https://x.example/a\"b", ob.EXECUTION_URL)):
        os.environ.pop("EXECUTION_URL", None)
        if v:
            os.environ["EXECUTION_URL"] = v
        check(f"the suite's page: {v}", ob.execution_url(), want)
    os.environ.pop("EXECUTION_URL", None)

    # ════════════════════════════════════════════════════ claims and an admin's changes
    setup((200, SAYS(IN)))
    real_claim = owners.claim_samples
    owners.claim_samples = lambda keys, e, n: {"claimed": [{"key": "K1", "sample_name": S13}] if keys != ["none"] else [], "refused": []}
    try:
        call("POST", "/api/view/claims", {"keys": ["K1"]})
        check("claimed: told, by who claimed it", told(), [{"names": [S13], "why": "claimed", "by": DANA}])
        call("POST", "/api/view/claims", {"keys": ["none"]})
        check("none could be claimed: nothing to tell", len(told()), 1)
    finally:
        owners.claim_samples = real_claim
    done = lambda **x: lambda *a, apply=False, **kw: dict(x, applied=bool(apply))   # noqa: E731
    CASES = (
        ("rename", "rename_sample", {"key": "K1", "new_name": S14}, done(**{"from": S13, "to": S14}), "corrected", [S14]),
        ("build", "set_build", {"keys": ["K1"], "set": {}}, done(samples=[{"key": "K1", "sample_name": S13}]), "corrected", [S13]),
        ("stand", "set_stand", {"keys": ["K1"], "stand": "FCTS 1"}, done(changes=[{"key": "K1", "sample_name": S13}]), "corrected", [S13]),
        ("claims/remove", "remove_claims", {"items": []}, done(removals=[{"sample_name": S13}]), "corrected", [S13]),
        ("merge", "merge_duplicate_group", {"keys": ["a", "b"], "keep_name": S13}, done(keep_name=S13), "corrected", [S13]),
        ("merge-groups", "merge_groups", {"groups": []}, done(merged=[{"keep_name": S13}, {"keep_name": S14}]), "corrected", [S13, S14]),
        ("restore", "restore_backup", {"backup": {}, "names": []}, done(restoring=[{"sample_name": S13}]), "corrected", [S13]),
        ("rebuild-fuel-cell", "rebuild_fuel_cell", {}, done(entries=[{"sample_name": S13}]), "corrected", [S13]),
        ("deaths/restore", "restore_death", {"key": "K1", "id": "d"}, done(sample_name=S13), "corrected", [S13]),
        ("delete", "delete_samples", {"keys": ["K1"]}, done(samples=[{"sample_name": S13}]), "removed", [S13]),
    )
    for route, fn, body, fake, why, names in CASES:
        setup((200, SAYS(IN)))
        was = getattr(admin, fn)
        fake.__name__ = fn
        setattr(admin, fn, fake)
        try:
            a, _ = call("POST", "/api/admin/" + route, dict(body, code="code"))
            check(route + ", a preview: nothing is told", (a, told()), (200, []))
            call("POST", "/api/admin/" + route, dict(body, code="code", apply=True))
            check(route + ", applied: told, by the admin signed in", told(), [{"names": names, "why": why, "by": DANA}])
        finally:
            setattr(admin, fn, was)
    setup((200, SAYS(IN)))
    was = admin.find_duplicates
    admin.find_duplicates = lambda: {"groups": []}
    try:
        call("POST", "/api/admin/duplicates", {"code": "code"})
        check("a scan changes nothing: nothing is told", told(), [])
    finally:
        admin.find_duplicates = was
    setup((200, SAYS(IN)))
    was = admin.set_build
    admin.set_build = lambda *a, apply=False, **kw: {"applied": False, "samples": [{"sample_name": S13}]}
    try:
        call("POST", "/api/admin/build", {"code": "code", "keys": ["K1"], "apply": True})
        check("applied, with nothing left to change: nothing is told", told(), [])
    finally:
        admin.set_build = was
    check("names from what a change returned", [ob.names_in(x) for x in (None, {"to": "x"}, {"from": "a", "to": "b"}, {"samples": [{"sample_name": S13}, {"sample_name": S13}, 5, {}]})], [[], [], ["b"], [S13]])
    check("the admin's own code reaches nobody", "code" in json.dumps(BROKER["seen"]), False)

    # ════════════════════════════════════════════════════ the area an index entry carries
    def rec(job, area=None, rows=None, params=None):
        out = {"schema": 2, "job_id": job, "sample_name": S13, "script": "Fuel Cell Full Analysis", "timestamp": f"2027-01-{job}T10:00:00Z", "input_files": [job + ".csv"],
               "metrics": {"polcurve": {f"polcurve_{job}": {"conditions": {"step": "b4"}, "values": {}}}}, "summary": rows or []}
        if area is not None or params:
            out["params"] = dict(params or {}, **({"geo_area": area} if area is not None else {}))
        return out
    m = merge_detail_record(merge_detail_record(None, rec("10", "5.0")), rec("11", 25))
    check("the latest run's area", (entry_area(m), build_index_entry(m, "B1").get("area")), (25.0, 25.0))
    check("one that kept no area leaves the one before", entry_area(merge_detail_record(m, rec("12"))), 25.0)
    check("as typed on the form, or as a number; never nothing, less or not one", [entry_area(rec("10", a)) for a in ("5.0", 5, " 4.41 ", 0, -1, "x", None, True)], [5.0, 5.0, 4.41, None, None, None, None, None])
    check("a sample stored before settings were kept: what its results repeat, when they agree", [entry_area(rec("10", rows=r)) for r in ([{"geo_area": 5.0}, {"geo_area": 5}], [{"geo_area": 5}, {"geo_area": 25}], [{"x": 1}])], [5.0, None, None])
    check("none: the entry has no such field", "area" in build_index_entry(rec("10"), "B1"), False)
    old = {"sample_name": S13, "bin_id": "B1", "timestamp": "2027-01-01T00:00:00Z", "Data": [], "area": 5.0}
    check("analysed again: the entry takes the sample's area as it now is", (merge_index_entry(old, build_index_entry(m, "B1")).get("area"), "area" in merge_index_entry(old, build_index_entry(rec("10"), "B1"))), (25.0, False))


checks()

# ── breaks of the code, each caught ──
MUTANTS = [
    ("app/objectives.py", "a test portal's samples go to the suite", "return not cfg.off and bool(cfg.token)", "return bool(cfg.token)"),
    ("app/objectives.py", "the callback called twice, once a retry", "_one.submit(_ask, names, why, by, None, tries)", "_one.submit(_ask, names, why, by, print, tries); _one.submit(_ask, names, why, by, None, tries)"),
    ("app/objectives.py", "asked forever", "tries < len(AGAIN_S):\n                t = threading.Timer(AGAIN_S[tries],", "tries < 99:\n                t = threading.Timer(AGAIN_S[-1],"),
    ("app/objectives.py", "an old broker asked each time", '_away["until"] = time.monotonic() + AWAY_S', "pass"),
    ("app/objectives.py", "with nothing following, its words are shown", 'if not data.get("follow") or not', "if not"),
    ("app/objectives.py", "any address opens", "return url if re.fullmatch", "return url if url or re.fullmatch"),
    ("app/objectives.py", "what the broker sends goes on as it is", 'if not isinstance(x, dict) or x.get("state") not in STATES:', "if not isinstance(x, dict):"),
    ("app/objectives.py", "never called back when it breaks", "    finally:\n        if then:\n            then(out)", "    else:\n        if then and out:\n            then(out)"),
    ("app/main.py", "the push isn't over until the broker answers", '                jobs[job_id]["push_pending"] = False\n        if asked', '                jobs[job_id]["push_pending"] = asked\n        if asked'),
    ("app/main.py", "told though nothing was stored", "asked = stored and bool(name)", "asked = bool(name)"),
    ("app/main.py", "a poll between the two sees the job done", '                    jobs[job_id]["counts_pending"] = True\n', "                    pass\n"),
    ("app/main.py", "waiting for ever without an answer", '            jobs[job_id]["counts_pending"] = False\n', "            pass\n"),
    ("app/main.py", "a preview is told", 'if isinstance(out, dict) and (out.get("applied") is True or out.get("rebuilt")):', "if True:"),
    ("app/main.py", "a deletion is a correction", '"removed" if getattr', '"corrected" if getattr'),
    ("app/signin.py", "nobody is named on an admin's change", '        WHO.set(sess["e"] if sess else "")\n', ""),
    ("scripts/helpers/record.py", "the first run's area", "for job in reversed(record_jobs(record)):\n        x = of(", "for job in record_jobs(record):\n        x = of("),
    ("scripts/helpers/record.py", "an area of another run stays", "    for key in ('build', 'area'):\n", "    for key in ('build',):\n"),
]


def mutant(path, old, new):
    """The checks against the code with one thing broken, in a process of its own: whether they noticed."""
    import subprocess
    d = Path(tempfile.mkdtemp(prefix="objm_"))
    try:
        for part in ("app", "scripts"):
            shutil.copytree(ROOT / part, d / part, ignore=shutil.ignore_patterns("__pycache__", "fixtures"))
        shutil.copy(ROOT / "RELEASES.md", d)
        f = d / path
        s = f.read_text(encoding="utf-8")
        if s.count(old) != 1:
            return f"the text to break is there {s.count(old)} times"
        f.write_text(s.replace(old, new), encoding="utf-8")
        r = subprocess.run([sys.executable, str(d / "scripts/helpers/test_objectives.py"), "--no-mutants"], capture_output=True, text=True, timeout=120,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        return None if r.returncode else "survived"
    finally:
        shutil.rmtree(d, ignore_errors=True)


if "--no-mutants" not in sys.argv:
    for path, name, old, new in MUTANTS:
        why = mutant(path, old, new)
        check(f"caught: {name}", why, None)
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{_passed} passed, {_failed} failed")
os._exit(1 if _failed else 0)
