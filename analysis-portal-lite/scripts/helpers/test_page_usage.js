/* Offline harness for the page's usage counts (app/templates/index.html, PortalUsage; December 1, 2026):
   the counter run headless against fakes (window, location, history, storage, document, fetch, timers, the
   clock): who it names, from the Hub's tile (#hub=) and after; what it sends, where and when, by the day and by the
   quarter hour. Then the page
   around it, checked in its source: its hooks, and where the counter starts. Then small breaks of the counter
   and of the page that these checks must catch. The Usage page that shows the counts is rd-gantt-v2's
   (calm/apps/usage); its browser test runs this page for real.

   Run:  node scripts/helpers/test_page_usage.js */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const PAGE = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'templates', 'index.html'), 'utf8');
const SRC = (/<script>\n(\/\* ═══ Usage counts[\s\S]*?PortalUsage\.start\(\);)\n<\/script>/.exec(PAGE) || [])[1];
const T0 = Date.UTC(2026, 11, 1, 17, 0, 30);   // Tue Dec 1, 2026, 10:00:30 in Denver
const DAY = (() => { const d = new Date(T0); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); })();
const HOUR = 3600000;

let pass = 0, fail = 0, quiet = false, failed = false;
function eq(label, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { if (!quiet) pass++; return; }
  failed = true;
  if (!quiet) { fail++; console.log('  FAIL ' + label + '\n       got:  ' + g + '\n       want: ' + w); }
}

/* the Hub tile's address, as the Hub's tile function writes it */
const tile = (email, expiresAt) => '#hub=' + Buffer.from(JSON.stringify({ email: email, expiresAt: expiresAt }), 'binary').toString('base64');

/* the counter in a page of its own: o.hash, o.search, o.storage (shared between "loads" of one browser), o.noStorage,
   o.embed, o.phone, o.tablet, o.answer, o.now */
function page(src, o) {
  o = o || {};
  const P = { now: o.now || T0, timers: [], posts: [], doc: {}, win: {}, replaced: [], store: o.storage || {} };
  const on = (map) => (t, fn) => { (map[t] = map[t] || []).push(fn); };
  const document = { visibilityState: 'visible', addEventListener: on(P.doc) };
  const location = { pathname: '/', search: o.search || '', hash: o.hash || '' };
  const history = {
    state: null,
    replaceState(state, title, url) {
      P.replaced.push(url);
      const m = /^([^?#]*)(\?[^#]*)?(#.*)?$/.exec(url);
      location.pathname = m[1]; location.search = m[2] || ''; location.hash = m[3] || '';
    }
  };
  const localStorage = {
    getItem: (k) => (Object.prototype.hasOwnProperty.call(P.store, k) ? P.store[k] : null),
    setItem: (k, v) => { P.store[k] = String(v); }
  };
  const self = {};
  const window = Object.assign(self, {
    location: location, history: history, atob: (s) => globalThis.atob(s),
    addEventListener: on(P.win),
    matchMedia: (q) => ({ matches: !!(o.phone || o.tablet) && /coarse/.test(q) }),
    screen: o.phone ? { width: 390, height: 844 } : o.tablet ? { width: 1024, height: 1366 } : { width: 1920, height: 1080 }
  });
  if (o.noStorage) Object.defineProperty(window, 'localStorage', { get() { throw new Error('SecurityError'); } });
  else window.localStorage = localStorage;
  window.self = self; window.top = o.embed ? {} : self;
  class FakeDate extends Date { constructor(...a) { super(...(a.length ? a : [P.now])); } static now() { return P.now; } }
  const fetch = (url, opts) => {
    P.posts.push({ url: url, method: opts.method, headers: opts.headers, keepalive: opts.keepalive, cache: opts.cache, body: JSON.parse(opts.body) });
    return o.answer === 'offline' ? Promise.reject(new TypeError('Failed to fetch')) : Promise.resolve({ ok: o.answer !== 500, status: o.answer === 500 ? 500 : 204 });
  };
  const ctx = {
    window: window, document: document, fetch: fetch, Date: FakeDate, JSON: JSON, Math: Math, Object: Object, String: String, Promise: Promise,
    setTimeout: (fn, ms) => { P.timers.push({ fn: fn, at: P.now + ms, id: P.timers.length + 1 }); return P.timers.length; },
    clearTimeout: (id) => { P.timers = P.timers.filter((t) => t.id !== id); }
  };
  vm.runInNewContext(src + '\nwindow.__U = PortalUsage;', ctx);
  P.U = window.__U;
  P.location = location;
  P.advance = (ms) => { P.now += ms; P.timers.filter((t) => t.at <= P.now).forEach((t) => { P.timers = P.timers.filter((x) => x !== t); t.fn(); }); };
  P.fire = (t) => (P.doc[t] || []).forEach((f) => f({ type: t }));
  P.hide = () => { document.visibilityState = 'hidden'; P.fire('visibilitychange'); };
  P.show = () => { document.visibilityState = 'visible'; };
  P.leave = () => (P.win.pagehide || []).forEach((f) => f({ type: 'pagehide' }));
  P.counts = (b) => (b || P.posts[P.posts.length - 1].body).counts.map((c) => c.slice(1).join(':')).sort();
  P.sent = async () => { P.U.send(false); await settle(); return P.posts[P.posts.length - 1].body.email; };
  return P;
}
const settle = async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setImmediate(r)); };

async function checks(src) {
  /* counting needs nothing: no sign-in, no token */
  let P = page(src);
  eq('it counts from the start, with no sign-in and no token: its opening, on the Analysis tab', [P.U.peek().on, P.U.peek().tab, P.U.peek().counts.map((c) => c.join(':')).sort()],
    [true, 'analysis', ['open::analysis:1', 'tab:analysis:analysis:1']]);
  P.U.start();
  eq('starting again changes nothing', [P.U.peek().n, Object.keys(P.doc).sort(), (P.doc.pointerdown || []).length], [2, ['keydown', 'pointerdown', 'scroll', 'touchstart', 'visibilitychange', 'wheel'], 1]);
  P.U.tab('view'); P.U.tab('view'); P.U.tab('nope'); P.U.tab('');
  P.U.action('recall'); P.U.action('recall'); P.U.action('typed text'); P.U.action('constructor');
  P.fire('keydown'); P.fire('scroll');
  eq('a tab counts when it changes; an action on the list counts on the tab it was on; one active minute however busy',
    P.U.peek().counts.map((c) => c.join(':')).sort(), ['active::view:1', 'open::analysis:1', 'sheet:portal.recall:view:2', 'tab:analysis:analysis:1', 'tab:view:view:1']);
  P.advance(30000); P.fire('wheel'); P.advance(29000);
  eq('within the minute after the first count: nothing sent yet', P.posts.length, 0);
  P.advance(2000); await settle();
  const p0 = P.posts[0];
  eq('a minute after the first count: one batch, to this page\'s own server, as JSON, with no credential', [P.posts.length, p0.url, p0.method, p0.headers, p0.keepalive, p0.cache],
    [1, '/api/usage', 'POST', { 'Content-Type': 'application/json' }, false, 'no-store']);
  eq('the batch: no name without a sign-in, the portal, how it was opened', [p0.body.client, p0.body.email, p0.body.app, p0.body.src, p0.body.dev], ['portal-1', '', 'portal', 'direct', 'desktop']);
  /* two active minutes on Recall: 10:00 (the key and the scroll) and 10:01 (the wheel, 30 s on) */
  eq('the counts: today, kind, key, tab, n', p0.body.counts.map((c) => c.join(':')).sort(),
    [DAY + ':active::view:2', DAY + ':open::analysis:1', DAY + ':sheet:portal.recall:view:2', DAY + ':tab:analysis:analysis:1', DAY + ':tab:view:view:1']);
  eq('the same counts by the quarter hour, all in 10:00 to 10:15 (as a number of quarter hours since 1970, UTC)', p0.body.slots.map((c) => c.join(':')).sort(),
    p0.body.counts.map((c) => [Math.floor(T0 / 900000)].concat(c.slice(1)).join(':')).sort());
  eq('nothing left waiting', P.U.peek().n, 0);
  P.fire('pointerdown');
  eq('the same minute (10:01) as the last one sent: not again', P.U.peek().n, 0);
  P.advance(30000); P.fire('pointerdown');
  eq('the next minute counts', P.U.peek().counts.map((c) => c.join(':')), ['active::view:1']);
  P.U.tab('trends'); P.U.action('export');
  P.hide();
  await settle();
  eq('hidden: what waits goes at once, kept alive', [P.posts.length, P.posts[1].keepalive, P.counts().length], [2, true, 3]);
  P.advance(60000); P.fire('pointerdown'); P.advance(60000 * 3);
  eq('hidden: no active minute, nothing sent', [P.U.peek().n, P.posts.length], [0, 2]);
  P.show();
  P.U.action('download');
  P.fire('visibilitychange'); await settle();
  eq('back in view: nothing sent, what waits still waits', [P.posts.length, P.U.peek().n], [2, 1]);
  P.U.send(false); await settle();
  P.U.action('admin'); P.leave(); await settle();
  eq('leaving the page: sent at once, kept alive', [P.posts.length, P.posts[3].keepalive, P.counts()], [4, true, ['sheet:portal.admin:trends:1']]);
  P.leave(); await settle();
  eq('nothing waiting: nothing sent', P.posts.length, 4);

  /* the minute runs from a batch's first count: a count just after a batch waits its own minute */
  P = page(src);
  P.advance(50000); P.U.action('run');
  P.advance(11000); await settle();
  eq('a minute after the opening: sent, the later count with it', [P.posts.length, P.counts().length], [1, 3]);
  P.advance(4000); P.U.action('plot');
  P.advance(50000); await settle();
  eq('50 s after a new first count: still waiting', P.posts.length, 1);
  P.advance(11000); await settle();
  eq('a minute after it: sent', P.posts.length, 2);

  /* 200 different counts go at once; the same one counted 300 times is one */
  P = page(src);
  for (let i = 0; i < 300; i++) P.U.action('run');
  eq('one action 300 times waits as one count', [P.U.peek().n, P.posts.length], [3, 0]);
  P.U.send(false); await settle();
  eq('sent as one count of 300', P.counts(), ['open::analysis', 'sheet:portal.run:analysis', 'tab:analysis:analysis'].map((x, i) => x + ':' + [1, 300, 1][i]).sort());
  for (let d = 0; d < 199; d++) { P.now += 86400000; P.U.action('run'); }
  eq('199 different counts wait', [P.U.peek().n, P.posts.length], [199, 1]);
  P.now += 86400000; P.U.action('run'); await settle();
  eq('the 200th goes at once', [P.posts.length, P.posts[1].body.counts.length, P.U.peek().n], [2, 200, 0]);

  /* across a quarter hour: the day's counts add up, each quarter hour keeps its own */
  const T1 = Date.UTC(2026, 11, 1, 17, 14, 50), Q0 = Math.floor(T1 / 900000);
  const DAY1 = (() => { const d = new Date(T1); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); })();
  P = page(src, { now: T1 });
  P.fire('keydown');
  P.advance(20000); P.fire('keydown'); P.U.action('run');
  eq('waiting: by the day, and by the quarter hour', [P.U.peek().counts.map((c) => c.join(':')).sort(), P.U.peek().slots.map((c) => c.join(':')).sort()],
    [['active::analysis:2', 'open::analysis:1', 'sheet:portal.run:analysis:1', 'tab:analysis:analysis:1'],
      [Q0 + ':active::analysis:1', Q0 + ':open::analysis:1', Q0 + ':tab:analysis:analysis:1', (Q0 + 1) + ':active::analysis:1', (Q0 + 1) + ':sheet:portal.run:analysis:1'].sort()]);
  P.U.send(false); await settle();
  const b1 = P.posts[0].body;
  eq('sent: the day counts, two active minutes in one', b1.counts.map((c) => c.join(':')).sort(),
    [DAY1 + ':active::analysis:2', DAY1 + ':open::analysis:1', DAY1 + ':sheet:portal.run:analysis:1', DAY1 + ':tab:analysis:analysis:1']);
  eq('and the quarter hours: 10:14:50 in one, 10:15:10 in the next, as numbers', [b1.slots.map((c) => c.join(':')).sort(), b1.slots.every((c) => typeof c[0] === 'number')],
    [[Q0 + ':active::analysis:1', Q0 + ':open::analysis:1', Q0 + ':tab:analysis:analysis:1', (Q0 + 1) + ':active::analysis:1', (Q0 + 1) + ':sheet:portal.run:analysis:1'].sort(), true]);

  /* who: the Hub's tile says, the page keeps it until that sign-in ends */
  const browser = {};
  P = page(src, { storage: browser, hash: tile('  Toru@Celadyne.com ', T0 + 30 * 24 * HOUR), search: '?x=1' });
  eq('from the Hub\'s tile: kept in this browser, in lower case, with the sign-in\'s end', JSON.parse(browser.portal_hub_v1), { email: 'toru@celadyne.com', expiresAt: T0 + 30 * 24 * HOUR });
  eq('and taken out of the address at once, the rest of it kept', [P.replaced, P.location.hash, P.location.search], [['/?x=1'], '', '?x=1']);
  eq('its counts name Toru', await P.sent(), 'toru@celadyne.com');
  P = page(src, { storage: browser, now: T0 + 10 * 24 * HOUR });
  eq('ten days on, from a bookmark (no tile): still Toru, the address untouched', [await P.sent(), P.replaced], ['toru@celadyne.com', []]);
  P = page(src, { storage: browser, now: T0 + 29 * 24 * HOUR });
  P.now = T0 + 30 * 24 * HOUR + 1;
  eq('a page left open past the sign-in\'s end: no name from then on', await P.sent(), '');
  P = page(src, { storage: browser, hash: tile('maya@celadyne.com', T0 + 24 * HOUR) });
  eq('someone else through the tile on this computer: their name now', [await P.sent(), JSON.parse(browser.portal_hub_v1).email], ['maya@celadyne.com', 'maya@celadyne.com']);
  const kept = browser.portal_hub_v1;
  const bad = [['not base64', '#hub=%%%'], ['not JSON', '#hub=' + Buffer.from('{email:').toString('base64')], ['no email', tile(undefined, T0 + HOUR)],
    ['an email with nothing before the @', tile('@celadyne.com', T0 + HOUR)], ['an email that isn\'t text', '#hub=' + Buffer.from(JSON.stringify({ email: 7, expiresAt: T0 + HOUR })).toString('base64')],
    ['a sign-in already over', tile('ken@celadyne.com', T0 - 1)], ['an end that isn\'t a time', '#hub=' + Buffer.from(JSON.stringify({ email: 'ken@celadyne.com', expiresAt: String(T0 + HOUR) })).toString('base64')],
    ['nothing after it', '#hub=']];
  for (const [what, hash] of bad) {
    P = page(src, { storage: browser, hash: hash });
    eq('a tile address with ' + what + ': taken out of the address, and the name kept stays', [P.replaced, browser.portal_hub_v1, await P.sent()], [['/'], kept, 'maya@celadyne.com']);
  }
  P = page(src, { storage: browser, hash: '#results' });
  eq('another # in the address: left as it is', [P.replaced, P.location.hash], [[], '#results']);
  browser.portal_hub_v1 = '{not json';
  P = page(src, { storage: browser });
  eq('a kept name that is broken: no name, and counting goes on', [await P.sent(), P.U.peek().on], ['', true]);
  P = page(src, { noStorage: true, hash: tile('toru@celadyne.com', T0 + HOUR) });
  eq('storage turned off: no name, counting goes on, the address still cleaned', [await P.sent(), P.replaced], ['', ['/']]);

  /* where and on what */
  let Q = page(src, { storage: browser, embed: true, phone: true, hash: tile('toru@celadyne.com', T0 + HOUR) });
  Q.U.send(false); await settle();
  eq('in a frame (a Confluence embed), on a phone', [Q.posts[0].body.src, Q.posts[0].body.dev], ['embed', 'phone']);
  Q = page(src, { tablet: true }); Q.U.send(false); await settle();
  eq('a tablet (a coarse pointer on a big screen) is no phone', Q.posts[0].body.dev, 'desktop');
  Q = page(src, { answer: 'offline' }); let r = await Q.U.send(false);
  eq('offline: the batch is dropped, quietly', [r, Q.U.peek().n], [false, 0]);
  Q = page(src, { answer: 500 }); r = await Q.U.send(false);
  eq('a server that refuses: false', r, false);
  Q = page(src); r = await Q.U.send(false);
  eq('a server that takes it: true', r, true);
  eq('the tabs and actions it knows', [Q.U.TABS, Q.U.ACTIONS], [['analysis', 'view', 'compare', 'trends'], ['run', 'compare', 'recall', 'plot', 'overlay', 'export', 'download', 'view', 'admin']]);
}

/* the page around the counter: its hooks, and where the counter starts */
function pageChecks(PAGE) {
  const acts = (PAGE.match(/PortalUsage\.action\('([a-z]+)'\)/g) || []).map((x) => /'([a-z]+)'/.exec(x)[1]);
  const listed = ['run', 'compare', 'recall', 'plot', 'overlay', 'export', 'download', 'view', 'admin'];
  eq('every action the page counts is on the list, and each is counted somewhere', [acts.filter((a) => listed.indexOf(a) < 0), listed.filter((a) => acts.indexOf(a) < 0)], [[], []]);
  eq('analyses started: counted after each upload the server took (one sample, a folder, several)', (PAGE.match(/if \(!r\.ok\) \{ alert\(d\.detail \|\| 'Upload failed'\); return; \}\n\s+PortalUsage\.action\('run'\);/g) || []).length, 3);
  eq('a tab chosen is counted', /function switchTab\(name\) \{\n\s+PortalUsage\.tab\(name\);/.test(PAGE), true);
  eq('the four tabs are the counter\'s', (PAGE.match(/onclick="switchTab\('([a-z]+)'\)"/g) || []).map((x) => /'([a-z]+)'/.exec(x)[1]), ['analysis', 'view', 'compare', 'trends']);
  eq('the counts go to this page\'s own server, and only from the counter', (PAGE.match(/fetch\('\/api\/usage'/g) || []).length, 1);
  const at = PAGE.indexOf('\nPortalUsage.start();\n');
  eq('the counter starts first in the page, before its markup and its own script', at > PAGE.indexOf('<body>') && at < PAGE.indexOf('<div class="shell">') && at < PAGE.indexOf('// ── State ──'), true);
}

const MUTANTS = [
  ['counts only with a name', "      if (on) return;\n      on = true;", "      if (on || !who()) return;\n      on = true;"],
  ['starts twice', "      if (on) return;\n      on = true;", "      on = true;"],
  ['no opening', "      add('open', '');\n", ''],
  ['no first tab', "      add('tab', 'analysis');\n", ''],
  ['a tab counted again', "if (!on || name === tab || TABS.indexOf(name) < 0) return;", "if (!on || TABS.indexOf(name) < 0) return;"],
  ['any tab name', "if (!on || name === tab || TABS.indexOf(name) < 0) return;", "if (!on || name === tab) return;"],
  ['any action name', "action(name) { if (ACTIONS.indexOf(name) >= 0) add('sheet', 'portal.' + name); },", "action(name) { add('sheet', 'portal.' + name); },"],
  ['actions without the portal\'s prefix', "add('sheet', 'portal.' + name)", "add('sheet', name)"],
  ['every count new', '    if (!(k in q)) n++;', '    n++;'],
  ['the 200th waits', 'if (n >= MAX) send(false);', 'if (n > MAX) send(false);'],
  ['the minute from the last count', 'else if (timer == null) timer = setTimeout(', 'else timer = setTimeout('],
  ['nothing left reset', '    q = {}; n = 0;', '    q = {};'],
  ['empty batches sent', '    if (!n) return Promise.resolve(false);\n', ''],
  ['hidden still counts minutes', '    if (!showing()) return;\n    const m', '    const m'],
  ['every event a minute', '    if (m === lastMin) return;\n', ''],
  ['back in view sends', 'function hidden() { if (!showing()) send(true); }', 'function hidden() { send(true); }'],
  ['leaving not kept alive', "window.addEventListener('pagehide', () => send(true));", "window.addEventListener('pagehide', () => send(false));"],
  ['counts sent to the broker from the page', "fetch('/api/usage', {", "fetch('https://web-production-b17a2.up.railway.app/usage', {"],
  ['never named', "email: who(), app: 'portal'", "email: '', app: 'portal'"],
  ['an app the broker doesn\'t know', "app: 'portal', src:", "app: 'analysis', src:"],
  ['always direct', "src: where(), dev: device()", "src: 'direct', dev: device()"],
  ['a tablet is a phone', "return coarse && Math.min(s.width || 9999, s.height || 9999) < 768 ? 'phone' : 'desktop';", "return coarse ? 'phone' : 'desktop';"],
  ['offline throws', '.then((r) => !!(r && r.ok), () => false);', '.then((r) => !!(r && r.ok));'],
  ['a refusal counts as taken', '.then((r) => !!(r && r.ok), () => false);', '.then(() => true, () => false);'],
  ['one event left out', "const EVENTS = ['pointerdown', 'keydown', 'wheel', 'touchstart', 'scroll'];", "const EVENTS = ['keydown', 'wheel', 'touchstart', 'scroll'];"],
  ['the tile\'s sign-in not kept', "    if (s && st) { try { st.setItem(WHO, JSON.stringify(s)); }", "    if (false) { try { st.setItem(WHO, JSON.stringify(s)); }"],
  ['a bad sign-in replaces a good one', '    if (s && st) {', '    if (st) {'],
  ['the address left as it is', "    try { window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search); }", '    try { }'],
  ['the rest of the address lost', "window.location.pathname + window.location.search); }", "window.location.pathname); }"],
  ['any # taken for the tile\'s', "    if (h.indexOf('#hub=') !== 0) return;\n", ''],
  ['the sign-in read from the wrong place', '    try { s = signin(JSON.parse(window.atob(h.slice(5)))); }', '    try { s = signin(JSON.parse(window.atob(h.slice(4)))); }'],
  ['a sign-in kept past its end', " && s.expiresAt > Date.now() ?", " ?"],
  ['an end of any kind', " && typeof s.expiresAt === 'number' &&", " &&"],
  ['the email not lowered', 'const em = s.email.trim().toLowerCase();', 'const em = s.email.trim();'],
  ['an email with nothing before the @', "return em.indexOf('@') >= 1 &&", "return em.indexOf('@') >= 0 &&"],
  ['a broken kept name stops counting', "    try { s = signin(JSON.parse((st && st.getItem(WHO)) || 'null')); } catch (e) { s = null; }", "    s = signin(JSON.parse((st && st.getItem(WHO)) || 'null'));"],
  ['no storage, no page', "  function store() { try { return window.localStorage; } catch (e) { return null; } }", '  function store() { return window.localStorage; }'],
  /* by the quarter hour (December 1) */
  ['no quarter hour in the key', "const k = day() + SEP + Math.floor(Date.now() / Q_MS) + SEP + kind", "const k = day() + SEP + 0 + SEP + kind"],
  ['quarter hours of a minute', "WHO = 'portal_hub_v1', Q_MS = 900000;", "WHO = 'portal_hub_v1', Q_MS = 60000;"],
  ['quarter hours as text', 'g = [at ? Number(p[1]) : p[0], p[2], p[3], p[4]]', 'g = [at ? p[1] : p[0], p[2], p[3], p[4]]'],
  ['a count kept, not added', '      m[gk][4] += q[k];', '      m[gk][4] = q[k];'],
  ['the day counts by the quarter hour', '    const counts = sums(0), slots = sums(1);', '    const counts = sums(1), slots = sums(1);'],
  ['the quarter hours by the day', '    const counts = sums(0), slots = sums(1);', '    const counts = sums(0), slots = sums(0);'],
  ['no quarter hours sent', 'dev: device(), counts: counts, slots: slots };', 'dev: device(), counts: counts };']
];

/* small breaks of the page around the counter, each of which pageChecks must catch */
const PAGE_MUTANTS = [
  ['a tab chosen not counted', 'function switchTab(name) {\n  PortalUsage.tab(name);\n', 'function switchTab(name) {\n'],
  ['one upload not counted', "if (!r.ok) { alert(d.detail || 'Upload failed'); return; }\n      PortalUsage.action('run');", "if (!r.ok) { alert(d.detail || 'Upload failed'); return; }", 1],
  ['a stored plot not counted', "  PortalUsage.action('plot');\n", ''],
  ['an action off the list', "PortalUsage.action('view');", "PortalUsage.action('views');"],
  ['the counter never started', '\nPortalUsage.start();\n', '\n'],
  ['the counter started after the page\'s script', '\nPortalUsage.start();\n', '\n', 0, (pg) => pg.replace('\n</body>', '\n<script>\nPortalUsage.start();\n</script>\n</body>')],
  ['the counter started after the page\'s markup', '\nPortalUsage.start();\n', '\n', 0, (pg) => pg.replace('<div class="shell">', '<div class="shell"><script>\nPortalUsage.start();\n</script>')],
  ['counts sent from elsewhere too', "const r = await fetch('/api/upload', {", "fetch('/api/usage', {}); const r = await fetch('/api/upload', {", 1]
];

(async function main() {
  if (!SRC) { console.log('  FAIL the usage counter was not found in the page'); console.log('0 passed, 1 failed'); process.exitCode = 1; return; }
  pageChecks(PAGE);
  await checks(SRC);
  quiet = true;
  for (const [label, a, b] of MUTANTS) {
    const n = SRC.split(a).length - 1;
    if (n !== 1) { quiet = false; eq('mutant anchor found once: ' + label, n, 1); quiet = true; continue; }
    failed = false;
    try { await checks(SRC.replace(a, b)); } catch (e) { failed = true; }
    quiet = false;
    eq('mutant caught: ' + label, failed, true);
    quiet = true;
  }
  for (const [label, a, b, first, then] of PAGE_MUTANTS) {
    const n = PAGE.split(a).length - 1;
    if (first ? n < 1 : n !== 1) { quiet = false; eq('page mutant anchor found' + (first ? '' : ' once') + ': ' + label, n, 1); quiet = true; continue; }
    let pg = PAGE.replace(a, b);
    if (then) pg = then(pg);
    failed = false;
    pageChecks(pg);
    quiet = false;
    eq('page mutant caught: ' + label, failed, true);
    quiet = true;
  }
  quiet = false;
  console.log(`${pass} passed, ${fail} failed`);
  if (fail) process.exitCode = 1;
})();
