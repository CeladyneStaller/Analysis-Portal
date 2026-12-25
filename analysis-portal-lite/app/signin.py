"""
Sign-in for the Analysis Portal (December 3, 2026).

The portal asks for the Hub's email and PIN itself and keeps the person signed in on that browser for 30 days.
Every route needs the sign-in but the four the sign-in page uses (below): without it the API answers 401 and a
page shows the sign-in box. The PIN is checked by the R&D broker (POST /auth/pin), which reads the Hub's users bin,
hashes the PIN as the Hub does and counts the wrong ones; this server passes each try on with SIGNIN_TOKEN, a
secret only it and the broker hold, with the browser's network address for the broker's limit by address. Every
hour it asks the broker again (POST /auth/check) whether the person is still on the roster, not disabled, and has had
no PIN change or reset since this sign-in began (the cookie's `i`), and ends the sign-in if not. The page's usage
counts take their name from the sign-in (main.py, /api/usage).

The sign-in is a cookie signed with SESSION_SECRET (HMAC-SHA256), HttpOnly and Secure:
  portal_session  signed in at the portal's own address: SameSite=Lax.
  portal_embed    signed in inside another site's page (a Confluence embed): SameSite=None and Partitioned, kept
                  by the browser for that site alone. A browser that won't keep it there is found out before the
                  page asks for a PIN (GET /api/signin/probe), and offered the view in a new tab instead.
It lasts 30 days from signing in; the cookie itself a week longer, so the page can say the sign-in ended.
Changing SESSION_SECRET signs everyone out.

A request that changes anything (not GET, HEAD or OPTIONS) must come from the portal's own pages: a browser's
Sec-Fetch-Site other than same-origin, or an Origin naming another site, gets 403. FRAME_ANCESTORS names the sites
that may show the portal in a frame (your Confluence site), besides the portal itself; unset, only the portal.

Settings, read on every request:
  SIGNIN_TOKEN     the same value as on the broker
  SESSION_SECRET   signs the cookie; this server only
  USAGE_URL        the broker's address, as for the usage counts
  FRAME_ANCESTORS  origins that may frame the portal, separated by spaces or commas
  SIGNIN=off       a portal meant to stay open, like a test portal: no sign-in and no frame limit, as before
Without SIGNIN_TOKEN, SESSION_SECRET or USAGE_URL (and SIGNIN not off) the portal opens nothing: its page says
sign-in isn't set up and its API answers 503.

Open without a sign-in:
  POST /api/signin        {email, pin, embedded}  -> 200 {ok, email, name} and the cookie
                          401 {reason: "wrong", left, lockMinutes}; 429 {reason: "locked", scope, until}
                          503 {reason: "unavailable" | "not_set_up"}; 400 {reason: "missing"}
  POST /api/signout       -> {ok}, both cookies cleared
  GET  /api/signin/probe  sets a test cookie as portal_embed is set; ?check=1 -> {kept}
  GET  /api/signin/me     -> {signedIn, email, name}
"""

import base64
import contextvars
import hashlib
import hmac
import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

DAY_MS = 24 * 60 * 60 * 1000
SESSION_MS = 30 * DAY_MS
CHECK_MS = 60 * 60 * 1000      # how often the broker is asked whether a sign-in still stands (December 3: was a day)
RETRY_MS = 5 * 60 * 1000
COOKIE_EXTRA_S = 7 * 24 * 60 * 60
SESSION, EMBED, PROBE = "portal_session", "portal_embed", "portal_probe"
SAFE = ("GET", "HEAD", "OPTIONS")
WHO = contextvars.ContextVar("portal_who", default="")     # who a request is by, for what it does further in (objectives.py)
OPEN = {("POST", "/api/signin"), ("POST", "/api/signout"), ("GET", "/api/signin/probe"), ("GET", "/api/signin/me")}
NOT_SET_UP = "Sign-in isn’t set up on this portal."
SIGNIN_PAGE = Path(__file__).parent / "templates" / "signin.html"
NO_STORE = {"Cache-Control": "no-store"}


def now_ms():
    return int(time.time() * 1000)


class Settings:
    def __init__(self):
        self.off = (os.environ.get("SIGNIN") or "").strip().lower() == "off"
        self.token = (os.environ.get("SIGNIN_TOKEN") or "").strip()
        self.secret = (os.environ.get("SESSION_SECRET") or "").strip()
        self.url = (os.environ.get("USAGE_URL") or "").strip().rstrip("/")
        self.frames = [o for o in re.split(r"[\s,]+", os.environ.get("FRAME_ANCESTORS") or "")
                       if re.fullmatch(r"https?://[A-Za-z0-9*.-]+(:[0-9]+)?", o)]
        self.missing = [n for n, v in (("SIGNIN_TOKEN", self.token), ("SESSION_SECRET", self.secret), ("USAGE_URL", self.url)) if not v]
        self.ready = not self.missing


# ── the cookie: a payload signed with SESSION_SECRET ─────────────────────────────────────────────────────────────
def _b64u(b):
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def _unb64u(s):
    try:
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except ValueError:
        return None


def _mac(secret, msg):
    return hmac.new(secret.encode("utf-8"), msg.encode("ascii"), hashlib.sha256).digest()


def sign(payload, secret):
    body = _b64u(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return "v1." + body + "." + _b64u(_mac(secret, "v1." + body))


def unsign(token, secret):
    """The payload this secret signed into the token, or None."""
    parts = token.split(".") if isinstance(token, str) else []
    if len(parts) != 3 or parts[0] != "v1":
        return None
    got = _unb64u(parts[2])
    if got is None or not hmac.compare_digest(got, _mac(secret, "v1." + parts[1])):
        return None
    try:
        p = json.loads(_unb64u(parts[1]) or b"")
    except ValueError:
        return None
    return p if isinstance(p, dict) and isinstance(p.get("e"), str) and p["e"] and isinstance(p.get("exp"), int) else None


def cookie(name, value, max_age, embedded):
    attrs = ["SameSite=None", "Partitioned"] if embedded else ["SameSite=Lax"]
    return "; ".join([f"{name}={value}", "Path=/", f"Max-Age={max_age}", "HttpOnly", "Secure"] + attrs)


def session_cookie(payload, secret, embedded, now):
    """The Set-Cookie for a sign-in: kept a week past its end."""
    return cookie(EMBED if embedded else SESSION, sign(payload, secret), max(0, (payload["exp"] - now) // 1000) + COOKIE_EXTRA_S, embedded)


def cookies(headers):
    out = {}
    for part in (headers.get("cookie") or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k and k not in out:
            out[k] = v
    return out


# ── where a request came from ────────────────────────────────────────────────────────────────────────────────────
def from_own_page(headers):
    """Whether a request that changes something came from the portal's own pages. A browser says so in
    Sec-Fetch-Site; one too old to, in Origin on any request from another site. Neither: not a browser's
    cross-site request (a browser can't make one without them)."""
    site = headers.get("sec-fetch-site")
    if site:
        return site == "same-origin"
    origin = headers.get("origin")
    if not origin:
        return True
    return urlsplit(origin).netloc.lower() in {h.strip().lower() for h in (headers.get("host"), headers.get("x-forwarded-host")) if h}


def client_addr(scope, headers):
    """The browser's network address: X-Real-IP, which Railway's edge sets to the client's address and replaces if
    a browser sends one; else the first X-Forwarded-For entry; else the connection's."""
    addr = (headers.get("x-real-ip") or headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if not addr:
        client = scope.get("client")
        addr = client[0] if client else ""
    return addr[:64]


def frame_policy(frames):
    return "frame-ancestors " + " ".join(["'self'"] + frames)


# ── asking the broker ────────────────────────────────────────────────────────────────────────────────────────────
def broker_post(cfg, path, body, timeout=10):
    """(status, JSON body or None) of a POST to the broker with SIGNIN_TOKEN; status 0 when it can't be reached."""
    req = urllib.request.Request(cfg.url + path, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Authorization": "Bearer " + cfg.token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except Exception as e:  # noqa: BLE001 — away, refused, timed out
        print(f"[signin] the broker can't be reached: {type(e).__name__}", flush=True)
        return 0, None
    try:
        data = json.loads(raw or b"null")
    except ValueError:
        data = None
    return status, data if isinstance(data, dict) else None


def issued_at(p):
    """When a sign-in began, from its cookie's `i` (ms); 0 for a cookie from before December 3, which didn't say."""
    i = p.get("i")
    return i if isinstance(i, int) and not isinstance(i, bool) else 0


_failed_checks = {}            # email -> when the hourly check last couldn't reach the broker
_checking = set()
_lock = threading.Lock()


def recheck(cfg, email, now, issued=0):
    """The hourly check: "active" (and the roster's name), "ended", or "unknown" when the broker didn't answer (the
    sign-in stands, and the check is tried again 5 minutes on). `issued` is when the sign-in began (ms): a PIN changed
    or reset in the Hub after it ends it; 0, a sign-in from before the cookie said, counts as older than any change."""
    with _lock:
        if email in _checking or now - _failed_checks.get(email, -RETRY_MS) < RETRY_MS:
            return "unknown", None
        _checking.add(email)
    try:
        status, data = broker_post(cfg, "/auth/check", {"email": email, "i": issued})
    finally:
        with _lock:
            _checking.discard(email)
    if status == 200 and data and data.get("ok") is True:
        with _lock:
            _failed_checks.pop(email, None)
        name = data.get("name")
        return ("active", name if isinstance(name, str) and name else None) if data.get("active") is True else ("ended", None)
    with _lock:
        _failed_checks[email] = now
    return "unknown", None


# ── the gate ─────────────────────────────────────────────────────────────────────────────────────────────────────
def signin_page(ended=False, not_set_up=False):
    state = json.dumps({"ended": bool(ended), "notSetUp": bool(not_set_up)}).replace("</", "<\\/")
    return SIGNIN_PAGE.read_text(encoding="utf-8").replace("__SIGNIN_STATE__", state).encode("utf-8")


def _headers(scope):
    h = {}
    for k, v in scope.get("headers") or []:
        k = k.decode("latin-1").lower()
        v = v.decode("latin-1")
        h[k] = h[k] + "; " + v if k == "cookie" and k in h else h.get(k, v)
    return h


async def _answer(scope, send, status, body, ctype, extra):
    hs = [(b"content-type", ctype), (b"content-length", str(len(body)).encode()), (b"cache-control", b"no-store")] + extra
    await send({"type": "http.response.start", "status": status, "headers": hs})
    await send({"type": "http.response.body", "body": b"" if scope["method"] == "HEAD" else body})


def _json(obj):
    return json.dumps(obj).encode("utf-8")


class SigninGate:
    """Pure ASGI, around the whole app: every request passes here first."""

    def __init__(self, app):
        self.app = app
        self._said = None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cfg = Settings()
        if cfg.off:
            scope["portal_session"] = None
            return await self.app(scope, receive, send)
        headers = _headers(scope)
        method, path = scope["method"], scope["path"]
        extra = [(b"content-security-policy", frame_policy(cfg.frames).encode("latin-1"))]
        api = path.startswith("/api/")
        if method not in SAFE and not from_own_page(headers):
            return await _answer(scope, send, 403, _json({"detail": "This request didn’t come from the portal’s own page."}),
                                 b"application/json", extra)
        sess, ended = None, False
        if cfg.ready:
            jar = cookies(headers)
            name = SESSION if jar.get(SESSION) else EMBED if jar.get(EMBED) else None
            if name:
                now = now_ms()
                p = unsign(jar[name], cfg.secret)
                if p is None or now >= p["exp"]:
                    ended = True
                elif now - p.get("chk", 0) >= CHECK_MS:
                    seen, roster_name = await run_in_threadpool(recheck, cfg, p["e"], now, issued_at(p))
                    if seen == "ended":
                        ended = True
                    else:
                        sess = p
                        if seen == "active":
                            sess = dict(p, chk=now, n=roster_name)
                            extra.append((b"set-cookie", session_cookie(sess, cfg.secret, name == EMBED, now).encode("latin-1")))
                else:
                    sess = p
                if ended:
                    extra.append((b"set-cookie", cookie(name, "", 0, name == EMBED).encode("latin-1")))
        scope["portal_session"] = sess
        WHO.set(sess["e"] if sess else "")
        if (method, path) in OPEN:
            return await self.app(scope, receive, _adding(send, extra))
        if not cfg.ready:
            if self._said != cfg.missing:
                self._said = cfg.missing
                print("[signin] the portal is closed: set " + ", ".join(cfg.missing) + " (or SIGNIN=off for a portal meant to stay open)", flush=True)
            if api or method not in SAFE:
                return await _answer(scope, send, 503, _json({"detail": NOT_SET_UP, "signin": "not_set_up"}), b"application/json", extra)
            return await _answer(scope, send, 503, signin_page(not_set_up=True), b"text/html; charset=utf-8", extra)
        if sess is None:
            if api or method not in SAFE:
                why = "ended" if ended else "required"
                return await _answer(scope, send, 401, _json({"detail": "Sign in to use the portal.", "signin": why}), b"application/json",
                                     extra + [(b"x-portal-signin", why.encode())])
            return await _answer(scope, send, 200 if path == "/" else 401, signin_page(ended=ended), b"text/html; charset=utf-8", extra)
        return await self.app(scope, receive, _adding(send, extra))


def _adding(send, extra):
    async def wrapped(message):
        if message["type"] == "http.response.start" and extra:
            message = dict(message, headers=list(message.get("headers") or []) + extra)
        await send(message)
    return wrapped


# ── who is signed in, in the portal's header ─────────────────────────────────────────────────────────────────────
def initials(name, email):
    words = (name or "").split()
    if not words:
        words = [w for w in re.split(r"[._+-]+", (email or "").split("@")[0]) if w]
    return (words[0][0] + (words[-1][0] if len(words) > 1 else "")).upper() if words else "?"


def with_who(page, sess):
    """The portal's page with who is signed in at the right of its header; with no sign-in (SIGNIN=off), without
    the name and Sign out."""
    a, b = page.find("<!--who-->"), page.find("<!--/who-->")
    if a < 0 or b < a:
        return page
    if not sess:
        return page[:a] + page[b + len("<!--/who-->"):]
    name = sess.get("n") or sess["e"]
    block = (page[a + len("<!--who-->"):b].replace("__WHO_EMAIL__", html.escape(sess["e"]))
             .replace("__WHO_INITIALS__", html.escape(initials(sess.get("n"), sess["e"])))
             .replace("__WHO_NAME__", html.escape(name)))
    return page[:a] + block + page[b + len("<!--/who-->"):]


# ── the four open routes ─────────────────────────────────────────────────────────────────────────────────────────
router = APIRouter()


def _reply(status, body, *set_cookies):
    r = JSONResponse(status_code=status, content=body, headers=NO_STORE)
    for c in set_cookies:
        r.headers.append("set-cookie", c)
    return r


@router.post("/api/signin")
async def signin(request: Request):
    cfg = Settings()
    if cfg.off:
        return _reply(404, {"ok": False, "reason": "off"})
    if not cfg.ready:
        return _reply(503, {"ok": False, "reason": "not_set_up"})
    try:
        body = await request.json()
    except ValueError:
        body = None
    body = body if isinstance(body, dict) else {}
    email, pin = body.get("email"), body.get("pin")
    if not (isinstance(email, str) and email.strip() and len(email) <= 320 and isinstance(pin, str) and pin and len(pin) <= 128):
        return _reply(400, {"ok": False, "reason": "missing"})
    embedded = body.get("embedded") is True
    addr = client_addr(request.scope, _headers(request.scope))
    status, data = await run_in_threadpool(broker_post, cfg, "/auth/pin", {"email": email, "pin": pin, "addr": addr})
    data = data or {}
    if status == 200 and data.get("ok") is True and isinstance(data.get("email"), str) and data["email"]:
        now = now_ms()
        name = data.get("name") if isinstance(data.get("name"), str) and data.get("name") else None
        p = {"e": data["email"], "n": name, "exp": now + SESSION_MS, "chk": now, "i": now}
        return _reply(200, {"ok": True, "email": p["e"], "name": name}, session_cookie(p, cfg.secret, embedded, now))
    if status == 401 and data.get("reason") == "wrong" and isinstance(data.get("left"), int) and isinstance(data.get("lockMinutes"), int):
        return _reply(401, {"ok": False, "reason": "wrong", "left": data["left"], "lockMinutes": data["lockMinutes"]})
    if status == 429 and data.get("reason") == "locked" and data.get("scope") in ("email", "addr") and isinstance(data.get("until"), int):
        return _reply(429, {"ok": False, "reason": "locked", "scope": data["scope"], "until": data["until"]})
    if status in (401, 503) and "reason" not in data:
        print("[signin] the broker refused the portal: is SIGNIN_TOKEN the same on both, and set on the broker?", flush=True)
    elif status:
        print(f"[signin] the broker couldn't check the PIN: {status}", flush=True)
    return _reply(503, {"ok": False, "reason": "unavailable"})


@router.post("/api/signout")
async def signout():
    return _reply(200, {"ok": True}, cookie(SESSION, "", 0, False), cookie(EMBED, "", 0, True))


@router.get("/api/signin/probe")
async def probe(request: Request):
    if request.query_params.get("check"):
        return _reply(200, {"kept": cookies(_headers(request.scope)).get(PROBE) == "1"}, cookie(PROBE, "", 0, True))
    return _reply(200, {"ok": True}, cookie(PROBE, "1", 120, True))


@router.get("/api/signin/me")
async def me(request: Request):
    s = request.scope.get("portal_session")
    return _reply(200, {"signedIn": bool(s), "email": s["e"] if s else None, "name": s.get("n") if s else None})
