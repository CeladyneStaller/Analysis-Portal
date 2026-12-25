/* Offline harness for what a sample counts toward in the R&D suite, on the page (app/templates/index.html, December 24,
   2026): the line under a finished analysis (countsHtml, countsToggle), drawn on a small fake page (page_dom.js); a finished
   job polled on for it (poll), its end dealt with once; and a stored sample opened by its name (openSample), from Add its
   build and from ?sample= in the address. Then small breaks of them that these checks must catch. The server's side:
   test_objectives.py. Every name and number is invented.

   Run:  node scripts/helpers/test_page_objectives.js */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { El } = require('./page_dom.js');

const PAGE = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'templates', 'index.html'), 'utf8');
let pass = 0, fail = 0, quiet = false, failed = false;
function eq(label, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { if (!quiet) pass++; return; }
  failed = true;
  if (!quiet) { fail++; console.log('  FAIL ' + label + '\n       got:  ' + g + '\n       want: ' + w); }
}
const between = (page, a, b) => {
  const i = page.indexOf(a), j = page.indexOf(b, i);
  if (i < 0 || j < 0) throw new Error('not found: ' + (i < 0 ? a : b));
  return page.slice(i, j);
};
function fnSrc(page, name) {
  const i = page.search(new RegExp(`\\n(async )?function ${name}\\(`));
  if (i < 0) throw new Error('no function ' + name);
  let depth = 0, j = page.indexOf('{', page.indexOf(')', i));
  for (; j < page.length; j++) if (page[j] === '{') depth++; else if (page[j] === '}' && --depth === 0) break;
  return page.slice(i + 1, j + 1);
}
const settle = async () => { for (let i = 0; i < 6; i++) await new Promise((r) => setImmediate(r)); };

const URL1 = 'https://suite.example/execution_app.html';
const row = (state, id, objective, lead, tail, say, ask) => ({ state, id, objective, lead, tail, say, ask: ask || '' });
const IN = row('in', 'OBJ-FC-2026Q4-03', 'Show a 20% RH gain', 'Counts toward', ', for all 5 of its KPIs.', 'It’s the best so far for current density at 0.6 V. The objective goes from 94 to 97.');
const IN2 = row('in', 'OBJ-2', 'Durable "HP6-12" <membranes>', 'Counts toward', ', in its stage-gates only.', '');
const BLANK = row('blank', 'OBJ-3', 'Lock the build', 'Doesn’t count yet toward', ': it has no cell build.', 'It asks for its base membrane.', 'build');
const NO = row('no', 'OBJ-4', 'Something else', 'Doesn’t count toward', '.', 'Base membrane is N211, not HP6-12.');
const NONE = row('none', '', '', 'Counts toward no objective.', '', 'None that follows the portal reads what it measured.');

/* a page with the code under test. o.answers: what each GET of a job gives, one after another */
function page(src, o) {
  o = o || {};
  const P = { log: [], cleared: [], alerts: [], opened: [], tabs: [], reads: [], replaced: [] };
  const doc = { activeElement: null, scrolled: [], fire() {} };
  doc.root = new El(doc, 'body', {});
  doc.body = doc.root;
  const list = new El(doc, 'div', { id: 'jlist' });
  doc.root.appendChild(list);
  doc.querySelector = (s) => doc.root.querySelector(s);
  const env = {
    document: doc, console: { error: (e) => { P.log.push('error ' + (e && e.message)); } }, CSS: { escape: (s) => s }, setInterval: () => 1, clearInterval: (n) => { P.cleared.push(n); },
    escapeHtml: (s) => String(s === null || s === undefined ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;'),
    fetch: async (u) => { const a = o.answers.length > 1 ? o.answers.shift() : o.answers[0]; P.log.push('get ' + u); return { ok: a !== 500, status: a === 404 ? 404 : a === 500 ? 500 : 200, json: async () => a }; },
    forgetJobIds: (l) => P.log.push('forget ' + l), sbRunOver: (id, st) => P.log.push('over ' + id + ' ' + st), sbGiveBack: () => P.log.push('give back'), sbSync: () => P.log.push('sync'), SB_SENT: {},
    viewIndexChanged: () => P.log.push('history out of date'), alert: (t) => P.alerts.push(t), switchTab: (t) => P.tabs.push(t), runKey: (r) => r.bin_id, sdOpen: (f, k) => P.opened.push(f + ' ' + k),
    loadViewRuns: async (force, quietly) => { P.reads.push([force, quietly]); if (o.unread) return; vm.runInContext('_viewLoaded = true; _viewRuns = ' + JSON.stringify(o.stored || []), ctx); },
    URLSearchParams, window: { location: { search: o.search || '', pathname: '/', hash: o.hash || '' }, history: { state: null, replaceState: (a, b, u) => P.replaced.push(u) }, addEventListener: (t, fn) => { P[t] = fn; } }, encodeURIComponent, String, JSON, Array, Map, Set, Promise
  };
  const ctx = vm.createContext(env);
  vm.runInContext(`
    const escapeAttr = escapeHtml, jobs = new Map(), polling = { J1: 7 };
    let _viewRuns = ${JSON.stringify(o.had || [])}, _viewLoaded = ${!!o.had};
    ${between(src, 'const _pollBusy = new Set();', '// ── Render job ──').replace(/^const /gm, 'var ')}
    function renderJob(id, d) {
      jobs.set(id, d);
      let el = document.querySelector('#j-' + id);
      if (!el) { el = document.querySelector('#jlist').cloneNode(false); el.id = 'j-' + id; document.querySelector('#jlist').appendChild(el); }
      el.innerHTML = countsHtml(id, d);
    }
    ${fnSrc(src, 'openSample')}
    ${between(src, '// ?sample=NAME: the page opens at that sample', '</script>')}
    this.api = { poll, countsHtml, countsToggle, openSample, renderJob, polling, open: countsOpen };
  `, ctx);
  P.api = ctx.api;
  P.jobEl = () => doc.querySelector('#j-J1');
  P.doc = doc;
  return P;
}
const job = (counts, more) => Object.assign({ job_id: 'J1', status: 'complete', push_pending: false, counts_pending: false, sample_name: '261012_LR-SSC-13', metrics_push: { pushed: true }, counts: counts ? { says: counts, url: URL1 } : undefined }, more || {});
const lines = (P) => P.jobEl().querySelectorAll('.job-cnt').map((el) => [el.className.replace('job-cnt', '').trim(), el.querySelectorAll('p').map((p) => p.textContent), (el.querySelector('button') || {}).textContent || '']);

async function checks(src) {
  // ── the line
  let P = page(src);
  const draw = (l, more) => { P.api.renderJob('J1', job(l, more)); return lines(P); };
  eq('what it counts toward: a tick, the objective, what it changed', draw([IN]), [['y', ['Counts toward Show a 20% RH gain, for all 5 of its KPIs.', 'It’s the best so far for current density at 0.6 V. The objective goes from 94 to 97.'], '']]);
  const a = P.jobEl().querySelector('a');
  eq('the objective opens its samples in the suite, in a tab of its own', [a.getAttribute('href'), a.getAttribute('target'), a.getAttribute('rel'), a.dataset.help], [URL1 + '?objective=OBJ-FC-2026Q4-03&tab=samples', '_blank', 'noopener', 'an.counts.open']);
  eq('with no more to say, no second line', draw([IN2])[0][1], ['Counts toward Durable "HP6-12" <membranes>, in its stage-gates only.']);
  eq('its words are text, never markup', draw([row('no', 'O', 'X', 'A <b>lead</b>', ' & <i>tail</i>', 'say <u>so</u>')])[0][1], ['A <b>lead</b> X & <i>tail</i>', 'say <u>so</u>']);
  eq('no build: amber, and the way to add one', draw([BLANK]), [['w', ['Doesn’t count yet toward Lock the build: it has no cell build.', 'It asks for its base membrane.'], 'Add its build']]);
  eq('...for this sample', P.jobEl().querySelector('button').dataset.sample, '261012_LR-SSC-13');
  eq('not built as asked: plain, with why', draw([NO]), [['', ['Doesn’t count toward Something else.', 'Base membrane is N211, not HP6-12.'], '']]);
  eq('no objective reads it: no link', [draw([NONE]), P.jobEl().querySelector('a')], [[['', ['Counts toward no objective.', 'None that follows the portal reads what it measured.'], '']], null]);
  eq('nothing follows the portal: nothing at all', [draw(null), draw([]), P.jobEl().innerHTML.trim()], [[], [], '']);
  eq('nor under one that failed or still runs', [draw([IN], { status: 'failed' }), draw([IN], { status: 'running' })], [[], []]);
  eq('on its way: said, when something followed the portal the last time', [draw(null, { counts_pending: true, counts_say: true })[0][1], draw(null, { counts_pending: true, counts_say: false })], [['Looking up what this sample counts toward…'], []]);

  // ── several objectives
  eq('several: all it counts toward, the others behind a button', [draw([IN, IN2, BLANK, NO]).map((x) => x[1][0].slice(0, 20)), P.jobEl().querySelector('.job-cnts > button') === null ? null : P.jobEl().querySelectorAll('button').map((b) => [b.textContent, b.getAttribute('aria-expanded')])], [['Counts toward Show a', 'Counts toward Durabl'], [['2 other objectives', 'false']]]);
  P.api.countsToggle('J1');
  eq('pressed: all of them, and back', [lines(P).length, P.jobEl().querySelectorAll('button').map((b) => b.textContent), (P.doc.activeElement || {}).textContent], [4, ['Add its build', 'Show less'], 'Show less']);
  P.api.countsToggle('J1');
  eq('...pressed again: folded, the focus still on it', [lines(P).length, (P.doc.activeElement || {}).textContent], [2, '2 other objectives']);
  eq('it counts toward none of several: the first reason, and the rest', [draw([BLANK, NO]).length, P.jobEl().querySelectorAll('button').map((b) => b.textContent)], [1, ['Add its build', '1 other objective']]);
  P.api.countsToggle('J9');
  eq('a job no longer here: nothing breaks', P.api.open.has('J9'), true);

  // ── polled on for it
  P = page(src, { answers: [job(null, { push_pending: true }), job(null, { counts_pending: true, counts_say: true }), job(null, { counts_pending: true, counts_say: true }), job([IN])] });
  await P.api.poll('J1');
  eq('its push still to come: polled on', [P.cleared.length, P.log.filter((x) => /over/.test(x))], [0, []]);
  await P.api.poll('J1');
  eq('stored: its end is dealt with, and it is polled on for the line', [P.cleared.length, P.log.filter((x) => !/^get/.test(x)), lines(P)[0][0]], [0, ['over J1 true', 'history out of date'], 'wait']);
  await P.api.poll('J1');
  eq('...once', P.log.filter((x) => !/^get/.test(x)).length, 2);
  await P.api.poll('J1');
  eq('the line is in: no longer polled, nothing else done again', [P.cleared, 'J1' in P.api.polling, P.log.filter((x) => !/^get/.test(x)).length, lines(P)[0][0]], [[7], false, 2, 'y']);
  P = page(src, { answers: [job(null)] });
  await P.api.poll('J1');
  eq('nothing to wait for: polling stops as it did', [P.cleared, P.log.filter((x) => !/^get/.test(x))], [[7], ['over J1 true', 'history out of date']]);
  P = page(src, { answers: [job(null, { metrics_push: { pushed: false } })] });
  await P.api.poll('J1');
  eq('not stored: as before too', [P.cleared, P.log.filter((x) => !/^get/.test(x))], [[7], ['over J1 false', 'give back', 'sync']]);

  // ── a sample by its name
  const S = [{ sample_name: 'A', bin_id: 'B1', timestamp: '2026-10-01T00:00:00Z' }, { sample_name: 'A', bin_id: 'B2', timestamp: '2026-10-05T00:00:00Z' }, { sample_name: 'B', bin_id: 'B3' }];
  P = page(src, { had: S });
  eq('stored and read: Recall, with its details, the latest entry of two', [await P.api.openSample('A'), P.tabs, P.reads, P.opened], [true, ['view'], [], ['rc B2']]);
  P = page(src, { had: S, stored: S.concat([{ sample_name: 'C', bin_id: 'B4' }]) });
  eq('stored since the list was read: read again first', [await P.api.openSample('C'), P.reads, P.opened], [true, [[true, true]], ['rc B4']]);
  P = page(src, { stored: S });
  eq('the list not read yet: read, then opened', [await P.api.openSample('B'), P.opened], [true, ['rc B3']]);
  P = page(src, { stored: S });
  eq('not stored: it says so', [await P.api.openSample('Z'), P.opened, P.alerts], [false, [], ['Z isn’t stored in the portal. It may have been renamed or deleted.']]);
  P = page(src, { unread: true });
  eq('the list couldn’t be read: it says that', [await P.api.openSample('A'), P.alerts], [false, ['The stored samples couldn’t be read. Try again in a minute.']]);
  P = page(src, { stored: [{ sample_name: '261012_LR SSC/13', bin_id: 'B9' }], search: '?sample=261012_LR%20SSC%2F13&x=1', hash: '#top' });
  P.DOMContentLoaded(); await settle();
  eq('from the address, which goes back to plain', [P.opened, P.replaced], [['rc B9'], ['/?x=1#top']]);
  P = page(src, { stored: S, search: '?sample=A' });
  P.DOMContentLoaded(); await settle();
  eq('...with nothing else in it', P.replaced, ['/']);
  P = page(src, { stored: S, search: '?other=1' });
  P.DOMContentLoaded(); await settle();
  eq('no sample named: the page opens as it always did', [P.opened, P.tabs, P.replaced], [[], [], []]);
}

const MUTANTS = [
  ['its words go into the page as markup', '${escapeHtml(r.lead)}${to}${escapeHtml(r.tail)}', '${r.lead}${to}${r.tail}'],
  ['the objective’s name too', '>${escapeHtml(r.objective || r.id)}</a>', '>${r.objective || r.id}</a>'],
  ['the id goes into the address as it is', '?objective=${encodeURIComponent(r.id)}&tab=samples', '?objective=x&tab=samples'],
  ['the others aren’t offered', 'const more = rest ?', 'const more = false ?'],
  ['every one is shown at once', '(open ? rows : first)', '(rows)'],
  ['the first reason first, whatever counts', 'first = counts.length ? counts : rows.slice(0, 1)', 'first = rows.slice(0, 1)'],
  ['a failed job keeps its line', "if (d.status !== 'complete') return '';\n  const c = d.counts", 'const c = d.counts'],
  ['polling ends before the line is in', 'if (!d.counts_pending) {\n        clearInterval(polling[id]);\n        delete polling[id];\n      }', 'clearInterval(polling[id]);\n        delete polling[id];'],
  ['its end is dealt with at every poll', 'if (_pollOver.has(id)) return;', ''],
  ['a sample stored since isn’t looked for', 'if (!_viewLoaded || !find()) await', 'if (!_viewLoaded) await'],
  ['the oldest entry of two', "(String(a.timestamp || '') < String(b.timestamp || '') ? 1 : -1)", "(String(a.timestamp || '') < String(b.timestamp || '') ? -1 : 1)"],
  ['the address keeps the sample', "at.delete('sample');", ''],
  ['the focus is lost with the button', '.job-cnts > button`);\n  if (b) b.focus();', '.job-cnts > button`);']
];
(async () => {
  await checks(PAGE);
  quiet = true;
  for (const [name, old, now] of MUTANTS) {
    if (PAGE.split(old).length !== 2) { fail++; console.log(`  FAIL the text to break is there ${PAGE.split(old).length - 1} times: ${name}`); continue; }
    failed = false;
    try { await checks(PAGE.replace(old, () => now)); } catch (e) { failed = true; }
    if (failed) pass++; else { fail++; console.log('  FAIL not caught: ' + name); }
  }
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
