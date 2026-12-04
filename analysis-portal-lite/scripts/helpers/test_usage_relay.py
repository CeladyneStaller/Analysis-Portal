"""
Offline harness for the page's usage counts on this server (app/main.py, POST /api/usage; December 1, 2026): what
it passes on to the R&D broker, with what, and when it drops them. The app is called directly over ASGI; the broker
is a small HTTP server on this machine that records what reaches it. Nothing leaves the machine. Run with SIGNIN=off
(no sign-in, so no name on the counts): the name a signed-in person's counts carry is test_signin.py's.

Run:  python3 scripts/helpers/test_usage_relay.py
"""

import asyncio
import contextlib
import importlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ["JOBS_DIR"] = tempfile.mkdtemp(prefix="relay_")
for k in ("USAGE_URL", "USAGE_TOKEN", "SIGNIN_TOKEN", "SESSION_SECRET", "FRAME_ANCESTORS"):
    os.environ.pop(k, None)
os.environ["SIGNIN"] = "off"

import app.main as portal  # noqa: E402

TOKEN = "test-usage-post-token-not-a-secret"
_passed = 0
_failed = 0


def check(name, got, want):
    global _passed, _failed
    if got == want:
        _passed += 1
    else:
        _failed += 1
        print(f"  FAIL {name}\n       got:  {got!r}\n       want: {want!r}")


# ── the broker: records each request; answers as BROKER["answer"] says ────────────────────────────────────────
BROKER = {"seen": [], "answer": 204, "delay": 0.0}


class FakeBroker(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        # the path as sent: http.server would tidy a leading "//" that the real broker answers 404
        BROKER["seen"].append({"path": self.requestline.split()[1], "auth": self.headers.get("Authorization"),
                               "type": self.headers.get("Content-Type"), "body": json.loads(body or b"null")})
        time.sleep(BROKER["delay"])
        self.send_response(BROKER["answer"])
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeBroker)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BROKER_URL = "http://127.0.0.1:%d" % srv.server_address[1]


def call(app, method, path, body=b"", headers=None):
    """One request straight to the ASGI app: (status, headers in lower case, body, seconds)."""
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https",
        "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
        "client": ("127.0.0.1", 50000), "server": ("analysis-portal-production.up.railway.app", 443),
    }
    sent = []
    chunks = [body[i:i + 16384] for i in range(0, len(body), 16384)] or [b""]

    async def receive():
        part = chunks.pop(0) if chunks else b""
        return {"type": "http.request", "body": part, "more_body": bool(chunks)}

    async def send(message):
        sent.append(message)

    t0 = time.monotonic()
    asyncio.run(app(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    out = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return start["status"], {k.decode().lower(): v.decode() for k, v in start["headers"]}, out, time.monotonic() - t0


def post(batch):
    raw = batch if isinstance(batch, bytes) else json.dumps(batch).encode()
    return call(portal.app, "POST", "/api/usage", raw, {"Content-Type": "application/json"})


def settled():
    """Every batch handed on so far has gone (the relay sends one at a time)."""
    portal.usage_executor.submit(lambda: None).result(timeout=30)


def configure(url=None, token=None):
    global portal
    for k, v in (("USAGE_URL", url), ("USAGE_TOKEN", token)):
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    portal = importlib.reload(portal)


B = {"client": "portal-1", "email": "toru@celadyne.com", "app": "portal", "src": "direct", "dev": "desktop",
     "counts": [["2026-12-01", "open", "", "analysis", 1], ["2026-12-01", "sheet", "portal.run", "analysis", 2]],
     "slots": [[1964868, "open", "", "analysis", 1], [1964868, "sheet", "portal.run", "analysis", 2]]}

log = io.StringIO()
with contextlib.redirect_stdout(log):
    # ── not set up (the test portal): 204, and nothing goes anywhere ───────────────────────────────────────────
    st, h, body, _ = post(B)
    settled()
    unset = (st, body, len(BROKER["seen"]))
    for url, token in ((BROKER_URL, None), (None, TOKEN)):
        configure(url, token)
        post(B)
        settled()
    half = len(BROKER["seen"])

    # ── set up: passed on, as the portal's counts, with the broker's usage token ──────────────────────────────
    configure(BROKER_URL + "/", TOKEN)
    st, h, body, _ = post(B)
    settled()
    first = BROKER["seen"][-1] if BROKER["seen"] else None
    BROKER["seen"].clear()
    post(dict(B, app="exec", client="calm-1", email=None, extra="x"))
    post({"counts": [], "src": "embed", "dev": "phone"})
    settled()
    as_portal = [(x["body"]["app"], x["body"]["client"], x["body"]["email"], sorted(x["body"])) for x in BROKER["seen"]]
    BROKER["seen"].clear()

    # ── by the quarter hour (December 1): a list goes on as it came; anything else is left out, the day counts kept ──
    post(dict(B, slots={"q": 1}))
    post(dict(B, slots="many"))
    post({k: v for k, v in B.items() if k != "slots"})
    settled()
    no_slots = [("slots" in x["body"], x["body"]["counts"]) for x in BROKER["seen"]]
    BROKER["seen"].clear()

    # ── what isn't a batch is dropped, still with a 204 ────────────────────────────────────────────────────────
    junk = [b"", b"not json", b"[1, 2]", b'"text"', json.dumps(dict(B, counts="many")).encode(), json.dumps({"email": "x@y.z"}).encode(),
            json.dumps(dict(B, counts=[["2026-12-01", "active", "", "analysis", 1]] * 4000)).encode()]
    junk_status = [post(j)[0] for j in junk]
    settled()
    junk_seen = len(BROKER["seen"])

    # ── the page never waits on the broker, and a broker that refuses or is away costs it nothing ──────────────
    BROKER["delay"] = 1.5
    st_slow, _, _, secs = post(B)
    settled()
    BROKER["delay"] = 0.0
    BROKER["answer"] = 401
    st_refused, _, _, _ = post(B)
    settled()
    BROKER["answer"] = 204
    configure("http://127.0.0.1:9", TOKEN)
    st_away, _, _, _ = post(B)
    settled()

    # ── only POST, and the page as before ──────────────────────────────────────────────────────────────────
    st_get = call(portal.app, "GET", "/api/usage")[0]
    st_page, h_page, page, _ = call(portal.app, "GET", "/", headers={"Origin": "https://celadynestaller.github.io"})

lines = [l for l in log.getvalue().splitlines() if l.startswith("[usage]")]
check("not set up: 204, nothing passed on", unset, (204, b"", 0))
check("only one of USAGE_URL and USAGE_TOKEN: nothing passed on either", half, 0)
check("set up: 204, and the batch reaches the broker's POST /usage", (st, body, first and first["path"]), (204, b"", "/usage"))
check("with the usage token, as JSON", (first and first["auth"], first and first["type"]), ("Bearer " + TOKEN, "application/json"))
check("as the page sent it, its quarter hours too, but the name: the sign-in's, never the page's (none here)", first and first["body"], dict(B, email=""))
check("always as the portal's counts, its client, the sign-in's name, nothing else the page added",
      as_portal, [("portal", "portal-1", "", ["app", "client", "counts", "dev", "email", "slots", "src"]),
                  ("portal", "portal-1", "", ["app", "client", "counts", "dev", "email", "src"])])
check("quarter hours that aren't a list, or none (a page from before): left out, the day counts passed on", no_slots, [(False, B["counts"])] * 3)
check("not JSON, not an object, counts that aren't a list or none, a body past 64 KB: 204, and dropped", (junk_status, junk_seen), ([204] * len(junk), 0))
check("a slow broker: the page has its 204 at once", (st_slow, secs < 0.5), (204, True))
check("a broker that refuses, or isn't there: the page still has 204", (st_refused, st_away), (204, 204))
check("each failure said in the server's log, without the token or the address", lines,
      ["[usage] counts not passed on: HTTPError 401", "[usage] counts not passed on: URLError"])
check("nothing said when it isn't set up, or when all goes well", len(lines), 2)
check("only POST", st_get, 405)
check("the page, with its counter, as before (no CORS)", (st_page, "access-control-allow-origin" in h_page, b"PortalUsage.start();" in page, b"fetch('/api/usage'" in page),
      (200, False, True, True))

srv.shutdown()
shutil.rmtree(os.environ["JOBS_DIR"], ignore_errors=True)
print(f"{_passed} passed, {_failed} failed")
sys.exit(1 if _failed else 0)
