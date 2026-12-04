/* Offline harness for the pages' side of the portal's own sign-in (December 3, 2026), run headless against fakes
   (the page's elements, location, history, storage, fetch, the clock):
   - the sign-in page (app/templates/signin.html): what it says for each answer the server gives, what it sends,
     the Hub's tile filling in the email, a sign-out or an ended sign-in said, and inside another site's page the
     check that the browser keeps a sign-in there before any PIN box (else the view offered in a new tab);
   - the portal's page (app/templates/index.html, PortalSignin): back to the sign-in once the server says the
     sign-in ended, and Sign out.
   Then small breaks of each, which these checks must catch. The server's side: test_signin.py.

   Run:  node scripts/helpers/test_page_signin.js */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const T = path.join(__dirname, '..', '..', 'app', 'templates');
const SIGNIN = fs.readFileSync(path.join(T, 'signin.html'), 'utf8');
const INDEX = fs.readFileSync(path.join(T, 'index.html'), 'utf8');
const PAGE_SRC = (/<script>\n(\/\/ ── Theme \(Auto \/ Light \/ Dark\), as on the portal's page ──[\s\S]*?)<\/script>/.exec(SIGNIN) || [])[1];
const HOOK_SRC = (/<script>\n(\/\* ═══ Sign-in \(December 3, 2026\)[\s\S]*?)<\/script>/.exec(INDEX) || [])[1];
const T0 = new Date(2026, 11, 3, 14, 30, 0, 0).getTime();   // Thu Dec 3, 2026, 2:30 PM on this machine's clock

let pass = 0, fail = 0, quiet = false, failed = false;
function eq(label, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { if (!quiet) pass++; return; }
  failed = true;
  if (!quiet) { fail++; console.log('  FAIL ' + label + '\n       got:  ' + g + '\n       want: ' + w); }
}
const settle = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setImmediate(r)); };
const tile = (email) => '#hub=' + Buffer.from(JSON.stringify({ email: email, expiresAt: T0 + 86400000 }), 'binary').toString('base64');

/* ── the sign-in page, in a page of its own ──────────────────────────────────────────────────────────────────────
   o.state (the server's), o.hash, o.search, o.embedded, o.answers: {path: [status, body] | 'offline' | fn} */
function signinPage(src, o) {
  o = o || {};
  const P = { calls: [], replaced: [], reloads: 0, focused: null, listeners: {}, now: o.now || T0 };
  const el = (id, x) => Object.assign({ id: id, hidden: false, disabled: false, value: '', textContent: '', className: '', href: '',
    focus() { P.focused = id; }, addEventListener(t, fn) { P.listeners[id + ':' + t] = fn; } }, x || {});
  const msg = el('signinMsg', { hidden: true, lastChild: null });
  Object.defineProperty(msg, 'innerHTML', { set(v) { msg._html = v; msg.lastChild = { textContent: '' }; }, get() { return msg._html; } });
  const E = { signinState: el('signinState', { textContent: JSON.stringify(o.state || { ended: false, notSetUp: false }) }),
    signinSub: el('signinSub', { textContent: 'Analyze data · Recall analysis · Compare samples · Track trends' }), themeIcon: el('themeIcon'), themeLabel: el('themeLabel'),
    signinForm: el('signinForm'), signinMsg: msg, signinEmail: el('signinEmail'), signinPin: el('signinPin'), signinBtn: el('signinBtn', { textContent: 'Sign in' }),
    signinGate: el('signinGate', { hidden: true }), signinOpen: el('signinOpen', { href: '/' }) };
  P.E = E;
  const location = { pathname: o.pathname || '/', search: o.search || '', hash: o.hash || '',
    get href() { return 'https://portal.example' + this.pathname + this.search + this.hash; }, reload() { P.reloads++; } };
  const history = { state: null, replaceState(st, t, url) {
    P.replaced.push(url);
    const m = /^([^?#]*)(\?[^#]*)?(#.*)?$/.exec(url);
    location.pathname = m[1]; location.search = m[2] || ''; location.hash = m[3] || '';
  } };
  const store = {};
  const document = { body: { classList: { contains: (c) => c === 'embedded' && !!o.embedded } },
    documentElement: { setAttribute() {}, removeAttribute() {} }, getElementById: (id) => E[id] || null };
  const fetch = (url, opts) => {
    opts = opts || {};
    const call = { url: url, method: opts.method || 'GET', body: opts.body ? JSON.parse(opts.body) : undefined, headers: opts.headers, credentials: opts.credentials };
    P.calls.push(call);
    const a = (o.answers || {})[url.split('?')[0] + (url.indexOf('?check=1') > 0 ? '?check=1' : '')];
    if (a === 'offline' || a === undefined) return Promise.reject(new TypeError('Failed to fetch'));
    const [status, body] = typeof a === 'function' ? a(call) : a;
    return Promise.resolve({ ok: status >= 200 && status < 300, status: status, json: () => (body === undefined ? Promise.reject(new SyntaxError('x')) : Promise.resolve(body)) });
  };
  class FakeDate extends Date { constructor(...a) { super(...(a.length ? a : [P.now])); } static now() { return P.now; } }
  const ctx = { document: document, location: location, history: history, fetch: fetch, Date: FakeDate, JSON: JSON, Math: Math, String: String, Object: Object,
    Promise: Promise, localStorage: { getItem: (k) => store[k] || null, setItem: (k, v) => { store[k] = v; }, removeItem: (k) => { delete store[k]; } },
    atob: (s) => globalThis.atob(s) };
  vm.runInNewContext(src + '\nthis.__P = PortalSigninPage;', ctx);
  P.api = ctx.__P;
  P.location = location;
  P.msg = () => (E.signinMsg.hidden ? null : [E.signinMsg.className, /<circle cx="12" cy="12" r="9"\/><path d="M12 7v5l3 2"\/>/.test(E.signinMsg._html) ? 'clock'
    : /M12 8v5M12 16.5v\.01/.test(E.signinMsg._html) ? 'alert' : /M5 12l5 5 9-10/.test(E.signinMsg._html) ? 'check' : '?', E.signinMsg.lastChild.textContent]);
  P.submit = async (email, pin) => {
    if (email !== undefined) E.signinEmail.value = email;
    if (pin !== undefined) E.signinPin.value = pin;
    let prevented = false;
    const p = P.listeners['signinForm:submit']({ preventDefault() { prevented = true; } });
    await settle();
    await p;
    P.prevented = prevented;
  };
  return P;
}

async function signinChecks(src) {
  /* first sight */
  let P = signinPage(src);
  eq('first sight: no message, the email box takes the cursor, nothing asked of the server', [P.msg(), P.focused, P.calls.length, P.replaced], [null, 'signinEmail', 0, []]);
  P = signinPage(src, { hash: tile('  Toru@Celadyne.com '), search: '?view=x' });
  eq('from the Hub\'s tile: its email filled in, the cursor in PIN, the tile taken out of the address, the rest kept',
    [P.E.signinEmail.value, P.focused, P.replaced, P.location.hash], ['Toru@Celadyne.com', 'signinPin', ['/?view=x'], '']);
  for (const [what, hash] of [['not base64', '#hub=%%%'], ['no @', tile('toru')], ['an email that isn\'t text', '#hub=' + Buffer.from('{"email":7}').toString('base64')], ['nothing after it', '#hub=']]) {
    P = signinPage(src, { hash: hash });
    eq('a tile address with ' + what + ': nothing filled in, still taken out of the address', [P.E.signinEmail.value, P.focused, P.replaced], ['', 'signinEmail', ['/']]);
  }
  P = signinPage(src, { hash: '#results' });
  eq('another # in the address: left as it is', [P.replaced, P.location.hash], [[], '#results']);
  P = signinPage(src, { hash: '#abc=' + Buffer.from(JSON.stringify({ email: 'toru@celadyne.com' })).toString('base64') });
  eq('another page\'s # that happens to hold an email: not the tile\'s, nothing filled in', [P.E.signinEmail.value, P.replaced], ['', []]);
  P = signinPage(src, { hash: '#signedout' });
  eq('after Sign out: says so, and the word taken out of the address', [P.msg(), P.replaced], [['msg info', 'check', 'You’ve signed out on this browser.'], ['/']]);
  P = signinPage(src, { hash: '#ended' });
  eq('a sign-in that ended while the page was open: says so', [P.msg(), P.replaced], [['msg info', 'clock', 'Your sign-in has ended. Sign in again.'], ['/']]);
  P = signinPage(src, { state: { ended: true, notSetUp: false } });
  eq('a sign-in the server found ended: says so', P.msg(), ['msg info', 'clock', 'Your sign-in has ended. Sign in again.']);
  P = signinPage(src, { state: { ended: false, notSetUp: true } });
  eq('not set up: says so, and nothing can be typed or pressed', [P.msg(), P.E.signinEmail.disabled, P.E.signinPin.disabled, P.E.signinBtn.disabled, P.focused],
    [['msg amber', 'alert', 'Sign-in isn’t set up on this portal yet, so nothing can open.'], true, true, true, null]);

  /* signing in */
  let seen = null;
  P = signinPage(src, { answers: { '/api/signin': (c) => { seen = c; return [200, { ok: true, email: 'toru@celadyne.com', name: 'Toru Sato' }]; },
    '/api/signin/me': [200, { signedIn: true, email: 'toru@celadyne.com', name: 'Toru Sato' }] } });
  await P.submit('  toru@celadyne.com ', ' 4821 ');
  eq('Sign in: the form not sent the old way', P.prevented, true);
  eq('sent to this server: the email and PIN as typed, spaces aside, and that it is not inside another site\'s page',
    [seen.url, seen.method, seen.headers, seen.credentials, seen.body], ['/api/signin', 'POST', { 'Content-Type': 'application/json' }, 'same-origin', { email: 'toru@celadyne.com', pin: '4821', embedded: false }]);
  eq('the right PIN, and the browser kept the sign-in: the page loads again, as the portal', [P.calls.map((c) => c.url), P.reloads], [['/api/signin', '/api/signin/me'], 1]);
  P = signinPage(src, { answers: { '/api/signin': [200, { ok: true }], '/api/signin/me': [200, { signedIn: false }] } });
  await P.submit('toru@celadyne.com', '4821');
  eq('the right PIN, but the browser didn\'t keep the sign-in: says so, no reload',
    [P.msg(), P.reloads], [['msg amber', 'alert', 'This browser didn’t keep the sign-in. Allow cookies for this site, then sign in again.'], 0]);
  P = signinPage(src, { answers: {} });
  await P.submit('', '4821');
  eq('no email: asks for it, sends nothing', [P.msg(), P.focused, P.calls.length], [['msg red', 'alert', 'Enter your email and PIN.'], 'signinEmail', 0]);
  await P.submit('toru@celadyne.com', '   ');
  eq('no PIN: asks for it, sends nothing', [P.msg()[2], P.focused, P.calls.length], ['Enter your email and PIN.', 'signinPin', 0]);
  const wrong = (left, mins) => ({ answers: { '/api/signin': [401, { ok: false, reason: 'wrong', left: left, lockMinutes: mins }] } });
  P = signinPage(src, wrong(2, 15));
  await P.submit('toru@celadyne.com', '1111');
  eq('a wrong PIN: says how many tries are left and the wait after, the PIN box emptied, the cursor in it',
    [P.msg(), P.E.signinPin.value, P.focused, P.E.signinEmail.value], [['msg red', 'alert', 'That email and PIN don’t match. 2 more tries, then a 15-minute wait.'], '', 'signinPin', 'toru@celadyne.com']);
  P = signinPage(src, wrong(1, 30));
  await P.submit('toru@celadyne.com', '1111');
  eq('one try left, before a longer wait', P.msg()[2], 'That email and PIN don’t match. 1 more try, then a 30-minute wait.');
  eq('waits: minutes, then hours', [15, 30, 60, 120, 240, 480, 960, 1440].map(P.api.waitWords),
    ['a 15-minute wait', 'a 30-minute wait', 'a 1-hour wait', 'a 2-hour wait', 'a 4-hour wait', 'an 8-hour wait', 'a 16-hour wait', 'a 24-hour wait']);
  const at = (h, m, s, dd) => new Date(2026, 11, 3 + (dd || 0), h, m, s || 0, 0).getTime();
  eq('when a wait ends: this browser\'s time, to the next whole minute', [P.api.clock(at(14, 47)), P.api.clock(at(14, 46, 30)), P.api.clock(at(0, 5)), P.api.clock(at(12, 0)), P.api.clock(at(23, 59, 30))],
    ['2:47 PM', '2:47 PM', '12:05 AM', '12:00 PM', '12:00 AM tomorrow']);
  eq('tomorrow, and after', [P.api.clock(at(9, 15, 0, 1)), /^Dec 5, 9:15 AM$|^5 Dec, 9:15 AM$/.test(P.api.clock(at(9, 15, 0, 2)))], ['9:15 AM tomorrow', true]);
  P = signinPage(src, { answers: { '/api/signin': [429, { ok: false, reason: 'locked', scope: 'email', until: at(14, 47) }] } });
  await P.submit('toru@celadyne.com', '1111');
  eq('locked: too many for this email, until when, the PIN box emptied', [P.msg(), P.E.signinPin.value],
    [['msg amber', 'clock', 'Too many wrong PINs for this email. Try again after 2:47 PM.'], '']);
  P = signinPage(src, { answers: { '/api/signin': [429, { ok: false, reason: 'locked', scope: 'addr', until: at(15, 10) }] } });
  await P.submit('toru@celadyne.com', '1111');
  eq('locked: too many from this network', P.msg()[2], 'Too many wrong PINs from this network. Try again after 3:10 PM.');
  for (const [what, a] of [['the broker away (503)', [503, { ok: false, reason: 'unavailable' }]], ['no answer at all', 'offline'], ['an answer that isn\'t JSON', [502, undefined]]]) {
    P = signinPage(src, { answers: { '/api/signin': a } });
    await P.submit('toru@celadyne.com', '4821');
    eq('can\'t check (' + what + '): says so, the PIN kept to try again', [P.msg(), P.E.signinPin.value, P.E.signinBtn.disabled, P.E.signinBtn.textContent],
      [['msg amber', 'alert', 'The portal can’t check PINs right now. Try again in a minute.'], '4821', false, 'Sign in']);
  }
  P = signinPage(src, { answers: { '/api/signin': [503, { ok: false, reason: 'not_set_up' }] } });
  await P.submit('toru@celadyne.com', '4821');
  eq('the server not set up after all: says so, closed', [P.msg()[2], P.E.signinBtn.disabled], ['Sign-in isn’t set up on this portal yet, so nothing can open.', true]);
  let release;
  P = signinPage(src, { answers: { '/api/signin': () => [401, { ok: false, reason: 'wrong', left: 4, lockMinutes: 15 }] } });
  const realFetchHold = new Promise((r) => { release = r; });
  P.E.signinEmail.value = 'toru@celadyne.com'; P.E.signinPin.value = '1';
  const first = P.listeners['signinForm:submit']({ preventDefault() {} });
  eq('while it asks: the button says so and can\'t be pressed', [P.E.signinBtn.disabled, P.E.signinBtn.textContent], [true, 'Signing in…']);
  P.listeners['signinForm:submit']({ preventDefault() {} });
  await first; await settle(); release();
  eq('a second press meanwhile sends nothing more', P.calls.length, 1);

  /* inside another site's page */
  P = signinPage(src, { embedded: true, answers: { '/api/signin/probe': [200, { ok: true }], '/api/signin/probe?check=1': [200, { kept: true }] } });
  eq('inside another site\'s page: one line, and no PIN box until the browser is known to keep the sign-in', [P.E.signinSub.textContent, P.E.signinForm.hidden], ['Sign in to see this view.', true]);
  await settle();
  eq('kept: the boxes shown, the cursor in the email, the gate not', [P.calls.map((c) => c.url), P.E.signinForm.hidden, P.E.signinGate.hidden, P.focused],
    [['/api/signin/probe', '/api/signin/probe?check=1'], false, true, 'signinEmail']);
  seen = null;
  P.api && (P.E.signinEmail.value = 'toru@celadyne.com');
  P = signinPage(src, { embedded: true, answers: { '/api/signin/probe': [200, { ok: true }], '/api/signin/probe?check=1': [200, { kept: true }],
    '/api/signin': (c) => { seen = c; return [401, { ok: false, reason: 'wrong', left: 4, lockMinutes: 15 }]; } } });
  await settle();
  await P.submit('toru@celadyne.com', '1');
  eq('and says so when signing in', seen.body.embedded, true);
  P = signinPage(src, { embedded: true, search: '?view=7', answers: { '/api/signin/probe': [200, { ok: true }], '/api/signin/probe?check=1': [200, { kept: false }] } });
  await settle();
  eq('not kept: no PIN box; the view offered in a new tab, at this same address', [P.E.signinForm.hidden, P.E.signinGate.hidden, P.E.signinOpen.href, P.focused],
    [true, false, 'https://portal.example/?view=7', null]);
  P = signinPage(src, { embedded: true, answers: { '/api/signin/probe': 'offline' } });
  await settle();
  eq('the check itself failing: the PIN box, as the server is then the judge', [P.E.signinForm.hidden, P.E.signinGate.hidden], [false, true]);
  P = signinPage(src, { embedded: true, state: { ended: false, notSetUp: true } });
  await settle();
  eq('inside another site\'s page, not set up: no check, says so', [P.calls.length, P.E.signinForm.hidden, P.msg()[2]], [0, false, 'Sign-in isn’t set up on this portal yet, so nothing can open.']);
  P = signinPage(src, { answers: { '/api/signin/probe': [200, {}] } });
  eq('at the portal\'s own address: no check', P.calls.length, 0);
}

/* ── the portal's page: PortalSignin ─────────────────────────────────────────────────────────────────────────── */
function hookPage(src, o) {
  o = o || {};
  const P = { calls: [], replaced: [], reloads: 0, sent: [] };
  const location = { pathname: '/', search: o.search || '', hash: o.hash || '', reload() { P.reloads++; } };
  const history = { state: null, replaceState(st, t, url) { P.replaced.push(url); } };
  const fetch = function (url, opts) {
    P.calls.push({ url: url, method: (opts || {}).method || 'GET', self: this });
    const a = (o.answers || {})[url];
    if (a === 'offline') return Promise.reject(new TypeError('Failed to fetch'));
    const [status, why] = a || [200, null];
    return Promise.resolve({ status: status, ok: status < 300, headers: { get: (h) => (h === 'X-Portal-Signin' ? why : null) } });
  };
  const window = { fetch: fetch, location: location, history: history };
  const ctx = { window: window, PortalUsage: { send: (k) => { P.sent.push(k); P.calls.push({ url: '(counts)' }); return Promise.resolve(o.countsFail ? Promise.reject(new Error('x')) : true); } },
    Promise: Promise };
  vm.runInNewContext(src + '\nwindow.__S = PortalSignin;', ctx);
  P.S = window.__S;
  P.fetch = (url) => window.fetch(url);
  return P;
}

async function hookChecks(src) {
  let P = hookPage(src, { search: '?x=1', answers: { '/api/jobs': [401, 'ended'] } });
  let r = await P.fetch('/api/jobs');
  await settle();
  eq('a request answered 401 and "ended": back to this address, saying the sign-in ended, the page loaded again',
    [r.status, P.replaced, P.reloads], [401, ['/?x=1#ended'], 1]);
  await P.fetch('/api/jobs'); await settle();
  eq('only once', [P.replaced.length, P.reloads], [1, 1]);
  P = hookPage(src, { answers: { '/api/jobs': [401, 'required'] } });
  await P.fetch('/api/jobs'); await settle();
  eq('401 "required": back to the sign-in, nothing said', [P.replaced, P.reloads], [['/'], 1]);
  P = hookPage(src, { answers: { '/api/admin/unlock': [401, null], '/api/x': [403, 'ended'], '/api/y': [200, 'ended'] } });
  for (const u of ['/api/admin/unlock', '/api/x', '/api/y']) await P.fetch(u);
  await settle();
  eq('a 401 the gate didn\'t send, or any other answer: the page stays', [P.replaced, P.reloads], [[], 0]);
  r = await P.fetch('/api/y');
  eq('the answer handed on as it came', r.status, 200);
  P = hookPage(src, { search: '?x=1', answers: { '/api/signout': [200, null] } });
  await P.S.signOut(); await settle();
  eq('Sign out: the counts waiting sent first, then the sign-out, then the sign-in page saying so',
    [P.calls.map((c) => c.url + (c.method === 'POST' ? ' POST' : '')), P.sent, P.replaced, P.reloads], [['(counts)', '/api/signout POST'], [false], ['/?x=1#signedout'], 1]);
  P = hookPage(src, { answers: { '/api/signout': 'offline' }, countsFail: true });
  await P.S.signOut(); await settle();
  eq('the counts or the sign-out failing: the page still goes to the sign-in', [P.replaced, P.reloads], [['/#signedout'], 1]);
  P = hookPage(src, { answers: { '/api/signout': [401, 'ended'] } });
  await P.S.signOut(); await settle();
  eq('the sign-out not taken for a lost sign-in (one reload)', [P.replaced, P.reloads], [['/#signedout'], 1]);
}

/* where they sit in the pages */
function placeChecks(sp, ip) {
  eq('the sign-in page: one form, posted to this server if its script never ran (no PIN in an address)', [(sp.match(/<form /g) || []).length, /<form class="section" id="signinForm" method="post" action="\/api\/signin"/.test(sp)], [1, true]);
  eq('its boxes are a username and a current password, for password managers', [/id="signinEmail" name="email" type="email" autocomplete="username"/.test(sp), /id="signinPin" name="pin" type="password" autocomplete="current-password"/.test(sp)], [true, true]);
  eq('the server\'s word on it, in one place', (sp.match(/__SIGNIN_STATE__/g) || []).length, 1);
  eq('inside another site\'s page, marked before anything shows', sp.indexOf("document.body.classList.add('embedded')") < sp.indexOf('<div class="shell">'), true);
  eq('the portal\'s page: the hook right after the counter, before the page\'s own markup',
    [ip.indexOf('const PortalSignin = (function () {') > ip.indexOf('\nPortalUsage.start();\n'), ip.indexOf('const PortalSignin = (function () {') < ip.indexOf('<div class="shell">')], [true, true]);
  eq('Sign out is a button that calls it', /<button class="theme-toggle who-out" id="signOutBtn" onclick="PortalSignin\.signOut\(\)"/.test(ip), true);
}

const PAGE_MUTANTS = [
  ['the tile\'s email not filled in', "  if (hubEmail) $('signinEmail').value = hubEmail;\n", ''],
  ['any # taken for the tile', "  if (hash.indexOf('#hub=') === 0) {\n    try {", "  if (true) {\n    try {"],
  ['an email without an @ taken', "s.email.indexOf('@') > 0) hubEmail", "s.email.length > 0) hubEmail"],
  ['the tile left in the address', "  if (hash.indexOf('#hub=') === 0 || why) {", "  if (why) {"],
  ['the rest of the address lost', "history.replaceState(history.state, '', location.pathname + location.search); } catch", "history.replaceState(history.state, '', location.pathname); } catch"],
  ['sign-out not said', "  else if (why === 'out') say('info', 'check', 'You’ve signed out on this browser.');\n", ''],
  ['an ended sign-in not said', "else if (why === 'ended' || STATE.ended) say(", "else if (why === 'ended') say("],
  ['not set up still open', "    ['signinEmail', 'signinPin', 'signinBtn'].forEach((id) => { $(id).disabled = true; });\n", ''],
  ['the cursor always in the email', "function focusFirst() { (hubEmail || $('signinEmail').value ? $('signinPin') : $('signinEmail')).focus(); }", "function focusFirst() { $('signinEmail').focus(); }"],
  ['the form sent the old way', '    ev.preventDefault();\n    if (busy) return;', '    if (busy) return;'],
  ['two at once', '    if (busy) return;\n', ''],
  ['the PIN sent with its spaces', "pin = $('signinPin').value.trim();", "pin = $('signinPin').value;"],
  ['sent with nothing typed', "    if (!email || !pin) {", "    if (false) {"],
  ['never says it is inside another page', 'pin: pin, embedded: EMBEDDED })', 'pin: pin, embedded: false })'],
  ['in without checking the browser kept it', "      if (me.signedIn) { location.reload(); return; }", "      location.reload(); return;"],
  ['no reload once signed in', "      if (me.signedIn) { location.reload(); return; }", "      if (me.signedIn) { return; }"],
  ['the wrong PIN kept', "      $('signinPin').value = '';\n      $('signinPin').focus();\n      return;", "      $('signinPin').focus();\n      return;"],
  ['tries said as one', "(d.left === 1 ? 'try' : 'tries')", "'tries'"],
  ['the wait in the wrong words', "if (min < 60) return 'a ' + min + '-minute wait';", "if (min < 120) return 'a ' + min + '-minute wait';"],
  ['an 8-hour said a 8-hour', "(h === 8 || h === 11 || h === 18 ? 'an ' : 'a ')", "'a '"],
  ['a wait ending to the minute before', 'new Date(Math.ceil(ms / 60000) * 60000)', 'new Date(Math.floor(ms / 60000) * 60000)'],
  ['24-hour time', "(h % 12 || 12) + ':'", "h + ':'"],
  ['tomorrow not said', "ahead === 1 ? t + ' tomorrow' :", "ahead === 1 ? t :"],
  ['a lock by network said as by email', "(d.scope === 'addr' ? 'from this network' : 'for this email')", "'for this email'"],
  ['a lock\'s PIN kept', "'. Try again after ' + clock(d.until) + '.');\n      $('signinPin').value = '';", "'. Try again after ' + clock(d.until) + '.');"],
  ['not set up said as unavailable', "    if (r && d.reason === 'not_set_up') { closed(); return; }\n", ''],
  ['the button left pressed', "    busy = false;\n    $('signinBtn').disabled = false;", "    busy = false;"],
  ['no one line inside another page', "    $('signinSub').textContent = 'Sign in to see this view.';\n", ''],
  ['the PIN box before the check', "      $('signinForm').hidden = true;\n", ''],
  ['the gate where it keeps', "        if (k) { $('signinForm').hidden = false; focusFirst(); return; }", "        if (false) { return; }"],
  ['the new tab at the portal\'s first page', "        $('signinOpen').href = location.href;\n", ''],
  ['a failed check taken as not kept', "    } catch (e) { return true; }\n  }", "    } catch (e) { return false; }\n  }"],
  ['kept taken from any answer', "return (await r.json()).kept === true;", "return !!(await r.json());"],
  ['the check at the portal\'s own address too', "  if (EMBEDDED) {\n    $('signinSub')", "  if (true) {\n    $('signinSub')"]
];
const HOOK_MUTANTS = [
  ['no going back', '      if (why) lost(why);\n', ''],
  ['any 401', "const why = r && r.status === 401 && r.headers.get('X-Portal-Signin');", "const why = r && r.status === 401 && 'required';"],
  ['any answer with the word', "const why = r && r.status === 401 && r.headers.get('X-Portal-Signin');", "const why = r && r.headers.get('X-Portal-Signin');"],
  ['ended not said', "back(why === 'ended' ? '#ended' : '')", "back('')"],
  ['more than once', '    if (!gone) back(', '    if (true) back('],
  ['the answer swallowed', '      return r;\n    });\n  };', '    });\n  };'],
  ['a hash change only, no reload', '    window.location.reload();\n', ''],
  ['the address\'s query lost', "window.location.pathname + window.location.search + word", "window.location.pathname + word"],
  ['counts not sent first', "    return Promise.resolve(PortalUsage.send(false)).catch(() => false)\n      .then(() => f(", "    return Promise.resolve(true)\n      .then(() => f("],
  ['a failed count stops Sign out', "Promise.resolve(PortalUsage.send(false)).catch(() => false)", "Promise.resolve(PortalUsage.send(false))"],
  ['a failed sign-out stops Sign out', "{ method: 'POST', credentials: 'same-origin', cache: 'no-store' }).catch(() => null))", "{ method: 'POST', credentials: 'same-origin', cache: 'no-store' }))"],
  ['signed out with GET', "f('/api/signout', { method: 'POST',", "f('/api/signout', { method: 'GET',"],
  ['sign-out not said', ".then(() => back('#signedout'));", ".then(() => back(''));"],
  ['the sign-out through the hook', "      .then(() => f('/api/signout',", "      .then(() => window.fetch('/api/signout',"]
];

(async function main() {
  if (!PAGE_SRC || !HOOK_SRC) { console.log('  FAIL a script was not found: ' + [!PAGE_SRC && 'the sign-in page\'s', !HOOK_SRC && 'the portal page\'s hook'].filter(Boolean).join(', ')); console.log('0 passed, 1 failed'); process.exitCode = 1; return; }
  placeChecks(SIGNIN, INDEX);
  await signinChecks(PAGE_SRC);
  await hookChecks(HOOK_SRC);
  for (const [list, src, run] of [[PAGE_MUTANTS, PAGE_SRC, signinChecks], [HOOK_MUTANTS, HOOK_SRC, hookChecks]]) {
    for (const [label, a, b] of list) {
      quiet = false;
      const n = src.split(a).length - 1;
      if (n !== 1) { eq('mutant anchor found once: ' + label, n, 1); continue; }
      quiet = true;
      failed = false;
      try { await run(src.replace(a, b)); } catch (e) { failed = true; }
      quiet = false;
      eq('mutant caught: ' + label, failed, true);
    }
  }
  console.log(pass + ' passed, ' + fail + ' failed');
  process.exitCode = fail ? 1 : 0;
})();
