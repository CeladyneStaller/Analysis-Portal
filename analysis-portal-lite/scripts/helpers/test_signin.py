"""
Offline harness for the portal's own sign-in (app/signin.py, December 3, 2026): the signed cookie, where a request
came from, the gate around every route, the four routes the sign-in page uses, the daily check, who the header
shows, and the usage counts named by the sign-in. The app is called directly over ASGI; the R&D broker is a small
HTTP server on this machine that answers as each check needs. Nothing leaves the machine.

Run:  python3 scripts/helpers/test_signin.py
"""

import asyncio
import contextlib
import importlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["JOBS_DIR"] = tempfile.mkdtemp(prefix="signin_")
for k in ("USAGE_URL", "USAGE_TOKEN", "SIGNIN", "SIGNIN_TOKEN", "SESSION_SECRET", "FRAME_ANCESTORS"):
    os.environ.pop(k, None)

import app.main as portal  # noqa: E402
from app import signin  # noqa: E402

TOKEN = "test-signin-token-not-a-secret"
SECRET = "test-session-secret-not-a-secret"
POST_TOKEN = "test-usage-post-token-not-a-secret"
DAY = 24 * 3600 * 1000
_passed = 0
_failed = 0


def check(name, got, want):
    global _passed, _failed
    if got == want:
        _passed += 1
    else:
        _failed += 1
        print(f"  FAIL {name}\n       got:  {got!r}\n       want: {want!r}")


# ── the broker: records each request; answers each path as BROKER["answers"] says ───────────────────────────────
BROKER = {"seen": [], "answers": {}}


class FakeBroker(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        path = self.requestline.split()[1]
        BROKER["seen"].append({"path": path, "auth": self.headers.get("Authorization"), "body": json.loads(body or b"null")})
        status, answer = BROKER["answers"].get(path, (404, {"detail": "Not Found"}))
        raw = json.dumps(answer).encode() if answer is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeBroker)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BROKER_URL = "http://127.0.0.1:%d" % srv.server_address[1]
TORU = {"ok": True, "email": "toru@celadyne.com", "name": "Toru Sato", "orgRole": "lead"}


def call(method, path, body=b"", headers=None, query=b""):
    """One request straight to the ASGI app: (status, headers as a list of (name, value) in lower case, body)."""
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https",
        "path": path, "raw_path": path.encode(), "query_string": query, "root_path": "",
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
        "client": ("10.1.2.3", 50000), "server": ("analysis-portal-production.up.railway.app", 443),
    }
    sent = []
    chunks = [body] if body else [b""]

    async def receive():
        part = chunks.pop(0) if chunks else b""
        return {"type": "http.request", "body": part, "more_body": bool(chunks)}

    async def send(message):
        sent.append(message)

    asyncio.run(portal.app(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    out = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return start["status"], [(k.decode().lower(), v.decode()) for k, v in start["headers"]], out


def hdr(hs, name):
    return [v for k, v in hs if k == name]


def jbody(b):
    try:
        return json.loads(b)
    except ValueError:
        return None


def env(**kw):
    for k, v in kw.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def sign_in(email="toru@celadyne.com", pin="4821", embedded=False, headers=None):
    BROKER["answers"]["/auth/pin"] = (200, dict(TORU, email=email))
    st, hs, b = call("POST", "/api/signin", json.dumps({"email": email, "pin": pin, "embedded": embedded}).encode(),
                     dict({"Content-Type": "application/json", "Sec-Fetch-Site": "same-origin"}, **(headers or {})))
    c = hdr(hs, "set-cookie")
    return st, jbody(b), c


def jar(set_cookie):
    """The Cookie header a browser would send back for these Set-Cookie lines."""
    return "; ".join(c.split(";")[0] for c in set_cookie if "Max-Age=0" not in c)


def state_of(page):
    m = re.search(rb'<script id="signinState" type="application/json">(.*?)</script>', page)
    return json.loads(m.group(1)) if m else None


# ════════════════════════════════════════════════════════════════════════════════════════════════════════════════
# the engine
# ════════════════════════════════════════════════════════════════════════════════════════════════════════════════
P = {"e": "toru@celadyne.com", "n": "Toru Sato", "exp": 2_000_000_000_000, "chk": 1_900_000_000_000}
tok = signin.sign(P, SECRET)
check("a signed sign-in reads back", signin.unsign(tok, SECRET), P)
check("three parts, v1 first, nothing of the secret in it", (tok.count("."), tok.split(".")[0], SECRET in tok), (2, "v1", False))
v, body, mac = tok.split(".")
other = signin.sign(dict(P, e="maya@celadyne.com"), SECRET).split(".")[1]
check("signed with another secret: not read", signin.unsign(tok, "another"), None)
check("its payload swapped for another's: not read", signin.unsign(".".join([v, other, mac]), SECRET), None)
check("its signature cut or changed: not read",
      [signin.unsign(".".join([v, body, m]), SECRET) for m in (mac[:-2], mac[:-1] + ("A" if mac[-1] != "A" else "B"), "", "!!")], [None] * 4)
check("another version, too few or too many parts, not text: not read",
      [signin.unsign(t, SECRET) for t in ("v2." + body + "." + mac, body + "." + mac, tok + ".x", None, 5)], [None] * 5)
bad = [{"n": "x", "exp": 1}, {"e": "", "exp": 1}, {"e": "a@b.c"}, {"e": "a@b.c", "exp": "1"}, {"e": 5, "exp": 1}, ["e", 1]]
check("a payload with no email or no end: not read", [signin.unsign(signin.sign(x, SECRET), SECRET) for x in bad], [None] * 6)
check("a payload that isn't JSON: not read", signin.unsign("v1." + signin._b64u(b"{not json") + "." + signin._b64u(signin._mac(SECRET, "v1." + signin._b64u(b"{not json"))), SECRET), None)

c = signin.cookie("portal_session", "abc", 60, False)
check("at the portal's own address: Lax, HttpOnly, Secure, the whole site", c, "portal_session=abc; Path=/; Max-Age=60; HttpOnly; Secure; SameSite=Lax")
c = signin.cookie("portal_embed", "abc", 60, True)
check("inside another site's page: None and Partitioned", c, "portal_embed=abc; Path=/; Max-Age=60; HttpOnly; Secure; SameSite=None; Partitioned")
now = 1_900_000_000_000
c = signin.session_cookie(dict(P, exp=now + 30 * DAY), SECRET, False, now)
check("a sign-in's cookie: kept 30 days and a week", re.search(r"Max-Age=(\d+)", c).group(1), str(37 * 86400))
check("named for where it was made", [signin.session_cookie(dict(P, exp=now + DAY), SECRET, e, now).split("=")[0] for e in (False, True)],
      ["portal_session", "portal_embed"])
check("an ended one: a week", re.search(r"Max-Age=(\d+)", signin.session_cookie(dict(P, exp=now - 5000), SECRET, False, now)).group(1), str(7 * 86400))
check("cookies read: spaces aside, the first of a name", signin.cookies({"cookie": " a=1;b=2 ; a=3;c=x=y; =z;d"}), {"a": "1", "b": "2", "c": "x=y", "d": ""})
check("no cookies", signin.cookies({}), {})

own = {"host": "analysis-portal-production.up.railway.app"}
check("from the portal's own page (Sec-Fetch-Site)", signin.from_own_page(dict(own, **{"sec-fetch-site": "same-origin"})), True)
check("from another site, or a sibling, or typed: not",
      [signin.from_own_page(dict(own, **{"sec-fetch-site": s})) for s in ("cross-site", "same-site", "none")], [False] * 3)
check("Sec-Fetch-Site decides over Origin", signin.from_own_page(dict(own, **{"sec-fetch-site": "cross-site", "origin": "https://analysis-portal-production.up.railway.app"})), False)
check("an older browser: Origin the portal's", signin.from_own_page(dict(own, origin="https://analysis-portal-production.up.railway.app")), True)
check("or the host the proxy says it was", signin.from_own_page({"host": "10.0.0.5:8080", "x-forwarded-host": "Analysis-Portal-Production.up.railway.app",
                                                                   "origin": "https://analysis-portal-production.up.railway.app"}), True)
check("Origin another site, or null: not", [signin.from_own_page(dict(own, origin=o)) for o in ("https://evil.example", "null", "https://analysis-portal-production.up.railway.app.evil.example")],
      [False] * 3)
check("neither (not a browser's request from another site): allowed", signin.from_own_page(own), True)
check("the address: X-Real-IP, as Railway's edge sets it", signin.client_addr({"client": ("10.0.0.9", 1)}, {"x-real-ip": "203.0.113.7", "x-forwarded-for": "198.51.100.1"}), "203.0.113.7")
check("else the first X-Forwarded-For", signin.client_addr({"client": ("10.0.0.9", 1)}, {"x-forwarded-for": "198.51.100.1, 10.0.0.2"}), "198.51.100.1")
check("else the connection's", signin.client_addr({"client": ("10.0.0.9", 1)}, {}), "10.0.0.9")
check("none at all, and never long", (signin.client_addr({}, {}), len(signin.client_addr({}, {"x-real-ip": "1" * 100}))), ("", 64))
check("frames: the portal itself, and the sites named", signin.frame_policy(["https://celadyne.atlassian.net"]), "frame-ancestors 'self' https://celadyne.atlassian.net")
env(FRAME_ANCESTORS="https://celadyne.atlassian.net, https://wiki.example.com:8443  javascript:alert(1) 'none' https://*.example.org;x")
check("FRAME_ANCESTORS: origins only, spaces or commas", signin.Settings().frames, ["https://celadyne.atlassian.net", "https://wiki.example.com:8443"])
env(FRAME_ANCESTORS=None)
check("initials: a name's first and last words", [signin.initials(n, "x@y.z") for n in ("Toru Sato", "maya", "  Ana  de la Cruz ")], ["TS", "M", "AC"])
check("no name: the email's", [signin.initials(None, e) for e in ("corey.staller@celadyne.com", "toru@celadyne.com", "a_b-c+d@x.y", "@x.y", "")],
      ["CS", "T", "AD", "?", "?"])
page = 'a<!--who--><span title="__WHO_EMAIL__">__WHO_INITIALS__|__WHO_NAME__</span><!--/who-->b'
check("the header: who, with their initials and email", signin.with_who(page, {"e": "toru@celadyne.com", "n": "Toru Sato"}),
      'a<span title="toru@celadyne.com">TS|Toru Sato</span>b')
check("no name on the roster: the email", signin.with_who(page, {"e": "new@celadyne.com", "n": None}), 'a<span title="new@celadyne.com">N|new@celadyne.com</span>b')
check("written as text, never as markup", signin.with_who(page, {"e": 'x"<i>@y.z', "n": '<b onclick="x">&</b>'}),
      'a<span title="x&quot;&lt;i&gt;@y.z">&lt;O|&lt;b onclick=&quot;x&quot;&gt;&amp;&lt;/b&gt;</span>b')
check("no sign-in (SIGNIN=off): the name and Sign out left out", signin.with_who(page, None), "ab")
check("a page without the place for them: as it is", signin.with_who("plain", {"e": "x@y.z"}), "plain")
real = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
filled = signin.with_who(real, {"e": "toru@celadyne.com", "n": "Toru Sato"})
check("the portal's page: its header gets who and Sign out", ('id="whoBox" title="toru@celadyne.com"' in filled, ">TS<" in filled, ">Toru Sato<" in filled,
                                                            'id="signOutBtn"' in filled, "__WHO_" in filled, "<!--who-->" in filled), (True, True, True, True, False, False))
check("and without a sign-in, none of it", ("whoBox" in signin.with_who(real, None), "signOutBtn" in signin.with_who(real, None)), (False, False))
sp = (ROOT / "app" / "templates" / "signin.html").read_text(encoding="utf-8")
pal = lambda t: t[t.index("  :root {\n    /* ── Dark theme (default) ── */"):t.index('  /* data-theme="dark" keeps the :root defaults')]
check("the sign-in page's palette is the portal page's, word for word", pal(sp), pal(real))
check("and so is its icon", [l for l in sp.split("\n") if 'rel="icon"' in l], [l for l in real.split("\n")[:12] if 'rel="icon"' in l])
check("the sign-in page keeps the theme where the portal does", ("localStorage.getItem('portal-theme')" in sp, sp.count("__SIGNIN_STATE__")), (True, 1))

env(SIGNIN=None, SIGNIN_TOKEN=None, SESSION_SECRET=None, USAGE_URL=None)
s = signin.Settings()
check("not set up: what's missing, by name", (s.ready, s.off, s.missing), (False, False, ["SIGNIN_TOKEN", "SESSION_SECRET", "USAGE_URL"]))
env(SIGNIN=" OFF ", SIGNIN_TOKEN=" t ", SESSION_SECRET="s", USAGE_URL="http://b/ ")
s = signin.Settings()
check("SIGNIN=off, any case; the rest trimmed", (s.off, s.token, s.url, s.ready), (True, "t", "http://b", True))

# the hourly check
env(SIGNIN=None, SIGNIN_TOKEN=TOKEN, SESSION_SECRET=SECRET, USAGE_URL=BROKER_URL)
cfg = signin.Settings()
BROKER["answers"]["/auth/check"] = (200, {"ok": True, "active": True, "email": "toru@celadyne.com", "name": "Toru S.", "orgRole": "lead"})
BROKER["seen"].clear()
check("the hourly check: still on the roster", signin.recheck(cfg, "toru@celadyne.com", now), ("active", "Toru S."))
check("asked with the sign-in token, about that email, and a sign-in that doesn't say when it began as 0",
      [(x["path"], x["auth"], x["body"]) for x in BROKER["seen"]], [("/auth/check", "Bearer " + TOKEN, {"email": "toru@celadyne.com", "i": 0})])
BROKER["seen"].clear()
signin.recheck(cfg, "toru@celadyne.com", now, 1_899_000_000_000)
check("and with when it began, when it does (so a PIN changed or reset in the Hub since ends it)", [x["body"] for x in BROKER["seen"]],
      [{"email": "toru@celadyne.com", "i": 1_899_000_000_000}])
check("checked every hour", signin.CHECK_MS, 60 * 60 * 1000)
check("when a sign-in began: its cookie's i, else 0", [signin.issued_at(x) for x in ({"i": 5}, {}, {"i": True}, {"i": "5"}, {"i": 5.0})],
      [5, 0, 0, 0, 0])
BROKER["answers"]["/auth/check"] = (200, {"ok": True, "active": True, "email": "toru@celadyne.com", "name": None, "orgRole": None})
check("no name on the roster: none", signin.recheck(cfg, "toru@celadyne.com", now), ("active", None))
BROKER["answers"]["/auth/check"] = (200, {"ok": True, "active": False, "email": "toru@celadyne.com", "name": None, "orgRole": None})
check("disabled, or gone from the roster: ended", signin.recheck(cfg, "toru@celadyne.com", now), ("ended", None))
BROKER["answers"]["/auth/check"] = (200, {"ok": True, "active": "yes", "email": "toru@celadyne.com", "name": "Toru", "orgRole": None})
check("active only when the broker says true", signin.recheck(cfg, "toru@celadyne.com", now), ("ended", None))
log = io.StringIO()
with contextlib.redirect_stdout(log):
    for st_, ans in ((503, {"ok": False, "reason": "unavailable"}), (401, {"detail": "unauthorized"}), (200, {"ok": "yes"}), (200, None), (200, [{"ok": True}])):
        BROKER["answers"]["/auth/check"] = (st_, ans)
        signin._failed_checks.clear()
        r1 = signin.recheck(cfg, "maya@celadyne.com", now)
        check(f"the broker answering {st_} {ans}: unknown, the sign-in stands", r1, ("unknown", None))
    BROKER["seen"].clear()
    BROKER["answers"]["/auth/check"] = (200, {"ok": True, "active": False})
    r2 = signin.recheck(cfg, "maya@celadyne.com", now + signin.RETRY_MS - 1)
    check("and not asked again for 5 minutes", (r2, len(BROKER["seen"])), (("unknown", None), 0))
    r3 = signin.recheck(cfg, "maya@celadyne.com", now + signin.RETRY_MS)
    check("then asked again", (r3, len(BROKER["seen"])), (("ended", None), 1))
    signin._checking.add("ana@celadyne.com")
    check("one check at a time for one person: the second waits for nothing", signin.recheck(cfg, "ana@celadyne.com", now), ("unknown", None))
    signin._checking.discard("ana@celadyne.com")
    env(USAGE_URL="http://127.0.0.1:9")
    signin._failed_checks.clear()
    check("a broker that isn't there: unknown", signin.recheck(signin.Settings(), "maya@celadyne.com", now), ("unknown", None))
    env(USAGE_URL=BROKER_URL)
check("said in the log when the broker can't be reached, without the address", [l for l in log.getvalue().splitlines() if l.startswith("[signin]")],
      ["[signin] the broker can't be reached: URLError"])

# ════════════════════════════════════════════════════════════════════════════════════════════════════════════════
# the gate and the routes
# ════════════════════════════════════════════════════════════════════════════════════════════════════════════════
SITE = {"Sec-Fetch-Site": "same-origin"}
log = io.StringIO()
with contextlib.redirect_stdout(log):
    # ── not set up: the portal opens nothing ─────────────────────────────────────────────────────────────────────
    env(SIGNIN=None, SIGNIN_TOKEN=None, SESSION_SECRET=None, USAGE_URL=None)
    st, hs, b = call("GET", "/")
    check("not set up: the page says so (503), and nothing else of the portal", (st, state_of(b), b"PortalUsage" in b, b"tab-analysis" in b),
          (503, {"ended": False, "notSetUp": True}, False, False))
    st, hs, b = call("GET", "/api/scripts")
    check("not set up: the API answers 503", (st, jbody(b)), (503, {"detail": signin.NOT_SET_UP, "signin": "not_set_up"}))
    st, hs, b = call("POST", "/api/signin", json.dumps({"email": "toru@celadyne.com", "pin": "4821"}).encode(), dict(SITE, **{"Content-Type": "application/json"}))
    check("not set up: signing in says so", (st, jbody(b)), (503, {"ok": False, "reason": "not_set_up"}))
    call("GET", "/api/jobs")
    env(SIGNIN_TOKEN=TOKEN)
    call("GET", "/api/jobs")
    env(SIGNIN_TOKEN=None)
said = [l for l in log.getvalue().splitlines() if l.startswith("[signin]")]
check("said in the log once for each set of missing settings, by name",
      said, ["[signin] the portal is closed: set SIGNIN_TOKEN, SESSION_SECRET, USAGE_URL (or SIGNIN=off for a portal meant to stay open)",
             "[signin] the portal is closed: set SESSION_SECRET, USAGE_URL (or SIGNIN=off for a portal meant to stay open)"])

# ── SIGNIN=off: as before December 3 ─────────────────────────────────────────────────────────────────────────────
env(SIGNIN="off")
st, hs, b = call("GET", "/")
check("SIGNIN=off: the portal opens, without who or Sign out, no frame limit",
      (st, b"tab-analysis" in b, b"whoBox" in b, b"signOutBtn" in b, hdr(hs, "content-security-policy")), (200, True, False, False, []))
check("SIGNIN=off: its API too", call("GET", "/api/jobs")[0], 200)
st, hs, b = call("POST", "/api/signin", b"{}", dict(SITE, **{"Content-Type": "application/json"}))
check("SIGNIN=off: no signing in", (st, jbody(b)), (404, {"ok": False, "reason": "off"}))
check("SIGNIN=off: nothing turned away for where it came from", call("POST", "/api/usage", b"{}", {"Sec-Fetch-Site": "cross-site"})[0], 204)

# ── set up, no sign-in ───────────────────────────────────────────────────────────────────────────────────────────
env(SIGNIN=None, SIGNIN_TOKEN=TOKEN, SESSION_SECRET=SECRET, USAGE_URL=BROKER_URL, FRAME_ANCESTORS="https://celadyne.atlassian.net")
st, hs, b = call("GET", "/")
check("no sign-in: the sign-in page at the portal's address (200), nothing else of the portal",
      (st, state_of(b), b'id="signinForm"' in b, b"tab-analysis" in b, b"PortalUsage" in b, b"/api/scripts" in b), (200, {"ended": False, "notSetUp": False}, True, False, False, False))
check("never kept by a cache", hdr(hs, "cache-control"), ["no-store"])
check("framed only by the portal and the Confluence site named", hdr(hs, "content-security-policy"), ["frame-ancestors 'self' https://celadyne.atlassian.net"])
check("any other page: the sign-in too, as 401", [(call("GET", p)[0], state_of(call("GET", p)[2])) for p in ("/docs", "/openapi.json", "/nope")],
      [(401, {"ended": False, "notSetUp": False})] * 3)
st, hs, b = call("HEAD", "/")
check("HEAD: the same answer without a body", (st, b, hdr(hs, "content-type")), (200, b"", ["text/html; charset=utf-8"]))
# (method, a path to ask, the route it reaches)
routes = [("GET", "/api/scripts", None), ("GET", "/api/jobs", None), ("GET", "/api/jobs/x", "/api/jobs/{job_id}"),
          ("GET", "/api/download/x/y.png", "/api/download/{job_id}/{filepath:path}"), ("GET", "/api/download-zip/x", "/api/download-zip/{job_id}"),
          ("GET", "/api/view/runs", None), ("GET", "/api/view/runs/k", "/api/view/runs/{key}"), ("GET", "/api/view/export", None),
          ("GET", "/api/view/cache", None), ("GET", "/api/diag/imports", None), ("POST", "/api/upload", None), ("POST", "/api/upload-multi", None),
          ("POST", "/api/compare", None), ("POST", "/api/view/render", None), ("POST", "/api/view/compare", None), ("POST", "/api/view/custom-export", None),
          ("POST", "/api/view/series", None), ("POST", "/api/usage", None),
          ("GET", "/api/view/runs/k/settings?script=x", "/api/view/runs/{key}/settings"), ("POST", "/api/view/claims", None)] + [
          ("POST", "/api/admin/" + a, None) for a in ("unlock", "duplicates", "merge", "rename", "stand", "build", "repair-stands", "rebuild-electrolyzer", "rebuild-fuel-cell", "backup",
                                                     "delete", "inspect-backup", "restore", "deaths", "deaths/detail", "deaths/dismiss", "deaths/restore", "deaths/settle",
                                                     "merge-groups", "compare", "not-duplicates", "not-duplicates/undo", "claims", "claims/remove")]
answers = [call(m, p, b"{}", SITE) for m, p, _ in routes]
check("all 44 API routes: 401 without a sign-in, saying so", sorted({(st_, jbody(b_)["signin"], tuple(hdr(h_, "x-portal-signin"))) for st_, h_, b_ in answers}),
      [(401, "required", ("required",))])
check("those are all of today's API routes but the sign-in page's own",
      sorted(r.path for r in portal.app.routes if getattr(r, "path", "").startswith("/api/") and not r.path.startswith("/api/signin") and r.path != "/api/signout"),
      sorted(t or p for _, p, t in routes))
st, hs, b = call("GET", "/api/signin/me")
check("who: nobody", (st, jbody(b)), (200, {"signedIn": False, "email": None, "name": None}))

# ── signing in ───────────────────────────────────────────────────────────────────────────────────────────────────
BROKER["seen"].clear()
st, body, sc = sign_in(headers={"X-Real-IP": "203.0.113.7"})
check("the right PIN: 200, who it is", (st, body), (200, {"ok": True, "email": "toru@celadyne.com", "name": "Toru Sato"}))
check("asked the broker with the sign-in token: the email, the PIN and the browser's address",
      [(x["path"], x["auth"], x["body"]) for x in BROKER["seen"]], [("/auth/pin", "Bearer " + TOKEN, {"email": "toru@celadyne.com", "pin": "4821", "addr": "203.0.113.7"})])
check("one cookie, for the portal's own address", [c.split("=")[0] + " | " + c.split(";", 1)[1].strip() for c in sc],
      ["portal_session | Path=/; Max-Age=%d; HttpOnly; Secure; SameSite=Lax" % (37 * 86400)])
p = signin.unsign(sc[0].split(";")[0].split("=", 1)[1], SECRET)
t = signin.now_ms()
check("signed in for 30 days, checked now", (p["e"], p["n"], abs(p["exp"] - (t + 30 * DAY)) < 60000, abs(p["chk"] - t) < 60000), ("toru@celadyne.com", "Toru Sato", True, True))
check("and the cookie says when the sign-in began", (p["i"] == p["chk"], abs(p["i"] - t) < 60000), (True, True))
COOKIE = {"Cookie": jar(sc)}
BROKER["answers"]["/auth/pin"] = (200, TORU)
st, hs, b = call("POST", "/api/signin", json.dumps({"email": "toru@celadyne.com", "pin": "4821", "embedded": "yes"}).encode(), dict(SITE, **{"Content-Type": "application/json"}))
check("inside another site's page only when the page says true", [c.split("=")[0] for c in hdr(hs, "set-cookie")], ["portal_session"])
st, body, sc_e = sign_in(embedded=True)
check("signed in inside another site's page: its own cookie, None and Partitioned", [c.split("=")[0] + " | " + c.split(";", 1)[1].strip() for c in sc_e],
      ["portal_embed | Path=/; Max-Age=%d; HttpOnly; Secure; SameSite=None; Partitioned" % (37 * 86400)])
BROKER["seen"].clear()
BROKER["seen"].clear()
sign_in(email=" Toru@Celadyne.com ")
check("the email passed on as typed: the broker reads it case and spaces aside", BROKER["seen"][-1]["body"]["email"], " Toru@Celadyne.com ")
BROKER["seen"].clear()
for b_ in (b"", b"not json", b"[]", json.dumps({"email": "toru@celadyne.com"}).encode(), json.dumps({"pin": "1"}).encode(),
           json.dumps({"email": " ", "pin": "1"}).encode(), json.dumps({"email": "a@b.c", "pin": ""}).encode(), json.dumps({"email": "a@b.c", "pin": 1234}).encode(),
           json.dumps({"email": "a@b.c", "pin": "1" * 129}).encode(), json.dumps({"email": "a" * 321, "pin": "1"}).encode()):
    st, hs, b = call("POST", "/api/signin", b_, dict(SITE, **{"Content-Type": "application/json"}))
    check(f"signing in with {b_[:40]!r}: 400, the broker not asked", (st, jbody(b), len(BROKER["seen"])), (400, {"ok": False, "reason": "missing"}, 0))
for (bst, ans), (want_st, want) in (
        ((401, {"ok": False, "reason": "wrong", "left": 3, "lockMinutes": 30}), (401, {"ok": False, "reason": "wrong", "left": 3, "lockMinutes": 30})),
        ((429, {"ok": False, "reason": "locked", "scope": "addr", "until": 1900000000000}), (429, {"ok": False, "reason": "locked", "scope": "addr", "until": 1900000000000})),
        ((503, {"ok": False, "reason": "unavailable"}), (503, {"ok": False, "reason": "unavailable"})),
        ((401, {"detail": "unauthorized"}), (503, {"ok": False, "reason": "unavailable"})),
        ((503, {"detail": "sign-in not configured"}), (503, {"ok": False, "reason": "unavailable"})),
        ((401, {"ok": False, "reason": "wrong", "left": "3"}), (503, {"ok": False, "reason": "unavailable"})),
        ((429, {"ok": False, "reason": "locked", "scope": "everyone", "until": 1}), (503, {"ok": False, "reason": "unavailable"})),
        ((200, {"ok": True, "email": ""}), (503, {"ok": False, "reason": "unavailable"})),
        ((200, None), (503, {"ok": False, "reason": "unavailable"})),
        ((200, [{"ok": True, "email": "toru@celadyne.com"}]), (503, {"ok": False, "reason": "unavailable"})),
        ((500, None), (503, {"ok": False, "reason": "unavailable"}))):
    BROKER["answers"]["/auth/pin"] = (bst, ans)
    with contextlib.redirect_stdout(io.StringIO()):
        st, hs, b = call("POST", "/api/signin", json.dumps({"email": "toru@celadyne.com", "pin": "0000"}).encode(), dict(SITE, **{"Content-Type": "application/json"}))
    check(f"the broker answering {bst} {ans}: {want_st} {want.get('reason')}, no cookie", (st, jbody(b), hdr(hs, "set-cookie")), (want_st, want, []))
log = io.StringIO()
with contextlib.redirect_stdout(log):
    BROKER["answers"]["/auth/pin"] = (401, {"detail": "unauthorized"})
    call("POST", "/api/signin", json.dumps({"email": "toru@celadyne.com", "pin": "0000"}).encode(), SITE)
    BROKER["answers"]["/auth/pin"] = (502, {"detail": "x"})
    call("POST", "/api/signin", json.dumps({"email": "toru@celadyne.com", "pin": "0000"}).encode(), SITE)
    env(USAGE_URL="http://127.0.0.1:9")
    st_away = call("POST", "/api/signin", json.dumps({"email": "toru@celadyne.com", "pin": "0000"}).encode(), SITE)[0]
    env(USAGE_URL=BROKER_URL)
check("a broker that isn't there: 503", st_away, 503)
check("each said in the log, without the token, the PIN or the address",
      [l for l in log.getvalue().splitlines() if l.startswith("[signin]")],
      ["[signin] the broker refused the portal: is SIGNIN_TOKEN the same on both, and set on the broker?",
       "[signin] the broker couldn't check the PIN: 502", "[signin] the broker can't be reached: URLError"])

# ── signed in ────────────────────────────────────────────────────────────────────────────────────────────────────
st, hs, b = call("GET", "/", headers=COOKIE)
check("signed in: the portal, with who and Sign out", (st, b"tab-analysis" in b, b'title="toru@celadyne.com"' in b, b">TS<" in b, b">Toru Sato<" in b, b"signOutBtn" in b),
      (200, True, True, True, True, True))
check("signed in: the API answers", call("GET", "/api/jobs", headers=COOKIE)[0], 200)
check("who: Toru", jbody(call("GET", "/api/signin/me", headers=COOKIE)[2]), {"signedIn": True, "email": "toru@celadyne.com", "name": "Toru Sato"})
check("signed in inside another site's page, with that cookie", call("GET", "/api/jobs", headers={"Cookie": jar(sc_e)})[0], 200)
check("a request that changes something, from the portal's own page: through", call("POST", "/api/usage", b"{}", dict(COOKIE, **SITE))[0], 204)
for h_ in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}, {"Origin": "https://evil.example"}):
    st, hs, b = call("POST", "/api/usage", b"{}", dict(COOKIE, **h_))
    check(f"from another site ({h_}): 403, signed in or not", (st, jbody(b)["detail"]), (403, "This request didn’t come from the portal’s own page."))
check("signing in from another site: 403", call("POST", "/api/signin", b"{}", {"Sec-Fetch-Site": "cross-site"})[0], 403)
check("reading from another site: allowed (it can't see the answer)", call("GET", "/api/jobs", headers=dict(COOKIE, **{"Sec-Fetch-Site": "cross-site"}))[0], 200)

# ── ended ────────────────────────────────────────────────────────────────────────────────────────────────────────
for label, cookie_value in (("signed with another secret", signin.sign(dict(P, exp=t + DAY, chk=t), "another")),
                            ("tampered", jar(sc).split("=", 1)[1][:-3] + "AAA"),
                            ("past its 30 days", signin.sign(dict(P, exp=t - 1000, chk=t - 2000), SECRET)),
                            ("a moment past its end", signin.sign(dict(P, exp=signin.now_ms() - 300, chk=signin.now_ms() - 400), SECRET))):
    st, hs, b = call("GET", "/", headers={"Cookie": "portal_session=" + cookie_value})
    check(f"a sign-in {label}: the sign-in page, saying it ended, and the cookie cleared",
          (st, state_of(b), [c for c in hdr(hs, "set-cookie")]), (200, {"ended": True, "notSetUp": False}, ["portal_session=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax"]))
    st, hs, b = call("GET", "/api/jobs", headers={"Cookie": "portal_embed=" + cookie_value})
    check(f"... and the API: 401 ended, the embed's cookie cleared as it was set",
          (st, jbody(b)["signin"], hdr(hs, "x-portal-signin"), hdr(hs, "set-cookie")), (401, "ended", ["ended"], ["portal_embed=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=None; Partitioned"]))

# ── the hourly check, at the gate ─────────────────────────────────────────────────────────────────────────────────
signin._failed_checks.clear()
old = {"Cookie": "portal_session=" + signin.sign({"e": "toru@celadyne.com", "n": "Toru", "exp": t + 10 * DAY, "chk": t - DAY - 1}, SECRET)}
BROKER["answers"]["/auth/check"] = (200, {"ok": True, "active": True, "email": "toru@celadyne.com", "name": "Toru Sato", "orgRole": "lead"})
BROKER["seen"].clear()
st, hs, b = call("GET", "/api/jobs", headers=old)
sc2 = hdr(hs, "set-cookie")
p2 = signin.unsign(sc2[0].split(";")[0].split("=", 1)[1], SECRET) if sc2 else {}
check("a day on: the broker asked, the request answered, the sign-in renewed with the roster's name and the same end",
      (st, [x["path"] for x in BROKER["seen"]], p2.get("n"), p2.get("exp") == t + 10 * DAY, abs(p2.get("chk", 0) - signin.now_ms()) < 60000),
      (200, ["/auth/check"], "Toru Sato", True, True))
check("kept to its end and a week (within a second)", abs(int(re.search(r"Max-Age=(\d+)", sc2[0]).group(1)) - (17 * 86400)) <= 2, True)
check("a cookie from before December 3: asked with i 0, so a PIN changed or reset since ends it", [x["body"].get("i") for x in BROKER["seen"]], [0])
BROKER["seen"].clear()
call("GET", "/api/jobs", headers={"Cookie": jar(sc2)})
check("then not asked again within the hour", len(BROKER["seen"]), 0)
signin._failed_checks.clear()
began = t - 3 * DAY
recent = {"Cookie": "portal_session=" + signin.sign({"e": "toru@celadyne.com", "n": "Toru", "exp": t + 10 * DAY, "chk": t - 60 * 60 * 1000 + 60000, "i": began}, SECRET)}
BROKER["seen"].clear()
call("GET", "/api/jobs", headers=recent)
check("checked 59 minutes ago: not asked", len(BROKER["seen"]), 0)
hour = {"Cookie": "portal_session=" + signin.sign({"e": "toru@celadyne.com", "n": "Toru", "exp": t + 10 * DAY, "chk": t - 60 * 60 * 1000 - 1, "i": began}, SECRET)}
st, hs, b = call("GET", "/api/jobs", headers=hour)
sc3 = hdr(hs, "set-cookie")
p3 = signin.unsign(sc3[0].split(";")[0].split("=", 1)[1], SECRET) if sc3 else {}
check("an hour on: asked, with when the sign-in began; renewed keeping it",
      ([x["body"] for x in BROKER["seen"]], p3.get("i")), ([{"email": "toru@celadyne.com", "i": began}], began))
signin._failed_checks.clear()
st, hs, b = call("GET", "/api/jobs", headers={"Cookie": old["Cookie"].replace("portal_session=", "portal_embed=")})
check("an embed's sign-in renewed as it was set: its name, None and Partitioned",
      [(c.split("=")[0], c.endswith("SameSite=None; Partitioned")) for c in hdr(hs, "set-cookie")], [("portal_embed", True)])
BROKER["answers"]["/auth/check"] = (200, {"ok": True, "active": False, "email": "toru@celadyne.com", "name": None, "orgRole": None})
st, hs, b = call("GET", "/", headers=old)
check("disabled in the Hub: ended at the next check, the cookie cleared", (st, state_of(b)["ended"], hdr(hs, "set-cookie")),
      (200, True, ["portal_session=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax"]))
BROKER["answers"]["/auth/check"] = (503, {"ok": False, "reason": "unavailable"})
signin._failed_checks.clear()
st, hs, b = call("GET", "/api/jobs", headers=old)
check("the broker away at the check: the request answered, nothing renewed", (st, hdr(hs, "set-cookie")), (200, []))

# ── signing out, and the probe ───────────────────────────────────────────────────────────────────────────────────
st, hs, b = call("POST", "/api/signout", b"", dict(COOKIE, **SITE))
check("Sign out: both cookies cleared, each as it was set", (st, jbody(b), hdr(hs, "set-cookie")),
      (200, {"ok": True}, ["portal_session=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax",
                           "portal_embed=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=None; Partitioned"]))
st, hs, b = call("GET", "/api/signin/probe")
check("the probe sets a test cookie as an embed's sign-in is set", (st, hdr(hs, "set-cookie")),
      (200, ["portal_probe=1; Path=/; Max-Age=120; HttpOnly; Secure; SameSite=None; Partitioned"]))
st, hs, b = call("GET", "/api/signin/probe", headers={"Cookie": "portal_probe=1"}, query=b"check=1")
check("kept: says so, and clears it", (jbody(b), hdr(hs, "set-cookie")), ({"kept": True}, ["portal_probe=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=None; Partitioned"]))
check("not kept: says so", jbody(call("GET", "/api/signin/probe", query=b"check=1")[2]), {"kept": False})

# ── the usage counts, named by the sign-in ───────────────────────────────────────────────────────────────────────
env(USAGE_TOKEN=POST_TOKEN)
portal = importlib.reload(portal)
BROKER["answers"]["/usage"] = (204, None)
BROKER["seen"].clear()
batch = {"client": "portal-1", "email": "someone.else@celadyne.com", "app": "portal", "src": "direct", "dev": "desktop",
         "counts": [["2026-12-03", "open", "", "analysis", 1]]}
st = call("POST", "/api/usage", json.dumps(batch).encode(), dict(COOKIE, **SITE))[0]
portal.usage_executor.submit(lambda: None).result(timeout=30)
got = [(x["path"], x["auth"], x["body"]["email"]) for x in BROKER["seen"]]
check("a batch passed on in the name of who is signed in, whatever the page says", (st, got), (204, [("/usage", "Bearer " + POST_TOKEN, "toru@celadyne.com")]))
BROKER["seen"].clear()
st = call("POST", "/api/usage", json.dumps(batch).encode(), SITE)[0]
portal.usage_executor.submit(lambda: None).result(timeout=30)
check("without a sign-in: 401, nothing passed on", (st, len(BROKER["seen"])), (401, 0))

srv.shutdown()
shutil.rmtree(os.environ["JOBS_DIR"], ignore_errors=True)
print(f"{_passed} passed, {_failed} failed")
sys.exit(1 if _failed else 0)
