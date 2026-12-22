/* Offline harness for Admin › Fuel cell (app/templates/index.html; December 17, 2026): the page's own functions,
   taken from its source and run headless against a stand-in for the page. The tab; what the pane says
   (admPaneFcRebuild); a scan's report (admFcScan, admFcCount, admFcRender, admFcNotes, admRbUnits); an answer that
   arrives after another pane was opened, here and in the electrolyzer pane (admRebuildScan); and the Rebuild
   button (adminApply): the backup before anything is written, the confirm, then the apply with what prepare
   handed back. Then small breaks of them that these checks must catch.

   Every sample name and number here is invented.

   Run:  node scripts/helpers/test_page_fc_rebuild.js */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const PAGE = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'templates', 'index.html'), 'utf8');

let pass = 0, fail = 0, quiet = false, failed = false;
function eq(label, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { if (!quiet) pass++; return; }
  failed = true;
  if (!quiet) { fail++; console.log('  FAIL ' + label + '\n       got:  ' + g + '\n       want: ' + w); }
}

function fnSrc(page, name) {
  const i = page.search(new RegExp(`\\n(async )?function ${name}\\(`));
  if (i < 0) throw new Error('no function ' + name);
  let depth = 0, j = page.indexOf('{', page.indexOf(')', i));
  for (; j < page.length; j++) {
    if (page[j] === '{') depth++;
    else if (page[j] === '}' && --depth === 0) break;
  }
  return page.slice(i + 1, j + 1);
}

const FNS = ['admPane', 'admPaneFcRebuild', 'admFcNotes', 'admFcRender', 'admFcCount', 'admKb', 'admFcScan',
             'admRebuildScan', 'admRbValue', 'admRbUnits', 'admRebuildDone', 'adminApply', 'admHold', 'escapeHtml', 'escapeAttr'];
const OTHER_PANES = ['admPaneDuplicates', 'admPaneRename', 'admPaneStand', 'admPaneAddDelete', 'admPaneRebuild',
                     'admPaneDeaths', 'admPaneClaims', 'admPaneBuild'];

/* The page, enough of it: elements made as they are asked for, the Admin tabs, and the calls out, logged. An
   answer marked `wait` is held until release(), as a slow scan's is. */
function load(page) {
  const src = FNS.map(n => fnSrc(page, n)).join('\n') + '\n'
    + OTHER_PANES.map(n => `function ${n}() { LOG.push(['pane', '${n}']); }`).join('\n') + `
    function admRebuildRender(d) { return 'the electrolyzer report: ' + d.total; }
    var ADM_PANE = 0, ADM_STATE = {}, LOG = [], ANSWERS = {}, CONFIRM = true, SAVED = 'portal-backup-fc.json';
    var ELS = {}, HELD = [], ADM_HELD = null, UNREAD = '';
    function el(id) {
      return ELS[id] || (ELS[id] = { id, textContent: '', innerHTML: '', disabled: false, hidden: false,
                                      className: '', dataset: {}, checked: false });
    }
    var TABS = [0, 1, 2, 8, 4, 7, 3, 5, 6].map(i => ({ dataset: { pane: String(i) }, on: false,
      classList: { toggle(c, v) { this.owner.on = v; } } }));
    TABS.forEach(t => { t.classList.owner = t; });
    var document = { getElementById: el, querySelectorAll: () => TABS };
    async function adminPost(p, body) {
      LOG.push(['post', p, body]);
      const a = ANSWERS[p + ':' + (body.apply ? 'apply' : body.prepare ? 'prepare' : 'scan')];
      if (a && a.wait) await new Promise(res => HELD.push(res));
      const v = a && a.wait ? a.value : a;
      if (v && v.thrown) throw new Error(v.thrown);
      return JSON.parse(JSON.stringify(v));
    }
    function adminSaveBackup(b, tag) { LOG.push(['save', tag, b && b.kind]); return SAVED; }
    async function adminRefresh() { LOG.push(['refresh']); if (UNREAD) throw new Error(UNREAD); }
    function confirm(t) { LOG.push(['confirm', t]); return CONFIRM; }
    function alert(t) { LOG.push(['alert', t]); }
    function admDupApply() { LOG.push(['dup-apply']); }
    this.out = { el, TABS, log: () => LOG, release: () => { HELD.splice(0).forEach(r => r()); },
                 set: (o) => { if ('pane' in o) ADM_PANE = o.pane;
                               if ('answers' in o) ANSWERS = o.answers;
                               if ('confirm' in o) CONFIRM = o.confirm;
                               if ('saved' in o) SAVED = o.saved;
                               if ('unread' in o) UNREAD = o.unread;
                               LOG = []; },
                 ${FNS.join(', ')} };`;
  const ctx = {};
  vm.runInNewContext(src, ctx);
  return ctx.out;
}

const text = html => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
const U = (analysis, step, values) => ({ analysis, step, values: values || {} });
const V = { j_max: 0.7465, 'V @ j_max': 0.6, Duration: 89 };
const SIZE = { now: 12317, after: 13539, limit: 900000, room: 892000, warn: 720000 };
const GAINS = [{ analysis: 'activation', name: 'j_max' }, { analysis: 'activation', name: 'V @ j_max' },
               { analysis: 'activation', name: 'Duration' }];
function scan(extra) {
  return Object.assign({
    entries: [
      { key: 'BQ', sample_name: '261204_Synth-Q_Q4_BOL', bin_id: 'BQ',
        units_before: [U('activation', 'q4'), U('ecsa', 'q4', { 'Average ECSA': 51.2765 }),
                       U('ecsa', 'q4', { 'Average ECSA': 51.2765 })],
        units_after: [U('activation', 'b1', V), U('ecsa', 'b3', { 'Average ECSA': 51.2765 }),
                      U('ecsa', '', { 'Average ECSA': 51.2765 })],
        gained: GAINS, removed: [], plots_refiled: 5, record_changed: true, entry_changed: true, body_bytes: 30210 },
      { key: 'BK', sample_name: '261211_Synth-K', bin_id: 'BK',
        units_before: [U('activation', 'b1')], units_after: [U('activation', 'b1', V)],
        gained: [{ analysis: 'activation', name: 'j_max' }],
        removed: [{ analysis: 'polcurve', name: 'HFR', detail_only: true },
                  { analysis: 'ecsa', name: 'Roughness', detail_only: false }],
        plots_refiled: 1, record_changed: true, entry_changed: true, body_bytes: 9000 },
    ],
    total: 2, current: 3, scanned: 10, applied: false, left_as_stored: [],
    too_large: [{ key: 'BL', sample_name: '261205_Synth-L', body_bytes: 400100 }],
    unreadable: [{ key: 'BU', sample_name: '261206_Synth-U', bin_id: 'BU', error: 'gateway timeout' }],
    left_for_electrolyzer: [{ key: 'BE', sample_name: '260714_Synth-E0', electrolyzer: 'old' },
                            { key: 'BF', sample_name: '260728_Synth-E1', electrolyzer: 'rebuild' },
                            { key: 'BG', sample_name: '260801_Synth-E2', electrolyzer: 'too_large' }],
    index_bytes: SIZE,
  }, extra || {});
}

function checks(page) {
  const P = load(page);

  // ── the tab ─────────────────────────────────────────────────────────────────────────────────────────────────
  const tabs = [...page.matchAll(/<button class="adm-tab[^"]*" data-pane="(\d)" data-help="([^"]+)" onclick="admPane\((\d),this\)">([^<]+)<\/button>/g)]
    .map(m => [m[1], m[2], m[3], m[4]]);
  eq('the tabs: Fuel cell after Electrolyzer, pane 7, its help', tabs.map(t => t[3]),
     ['Duplicates', 'Rename', 'Test stand', 'Cell build', 'Electrolyzer', 'Fuel cell', 'Add / Delete', 'Deaths', 'Claims']);
  eq('... its pane and help', tabs.find(t => t[3] === 'Fuel cell'), ['7', 'adm.pane.fc', '7', 'Fuel cell']);

  // ── the pane ────────────────────────────────────────────────────────────────────────────────────────────────
  P.set({});
  P.admPane(7);
  const apply = P.el('admApply');
  eq('opened: its Rebuild button off until a scan, with its own help; the foot says what it writes',
     [apply.textContent, apply.disabled, apply.className, apply.dataset.help, P.el('admFoot').textContent],
     ['Rebuild', true, 'btn btn-go', 'adm.apply.fcrebuild', 'Rewrites the records it re-files, then the index once.']);
  eq('... its tab on, the others off', P.TABS.filter(t => t.on).map(t => t.dataset.pane), ['7']);
  eq('... no other pane drawn', P.log(), []);
  const body = P.el('admBody').innerHTML;
  eq('what it says: what is missing and why, what it does and does not',
     ['break-ins analysed before December 17 show no j_max, V @ j_max or Duration', '(…_Q4_…) has every plot under',
      'rewrites each such entry from its stored record, as analysing the sample again would, and files that '
      + 'record\'s plots under their own steps',
      'Nothing is re-analysed, and electrolyzer units are left as they are']
       .map(s => text(body).includes(s)),
     [true, true, true, true]);
  eq('... its scan button, its note and where the report goes',
     [/<button class="btn btn-sm" data-help="adm.fc.scan" onclick="admFcScan\(this\)">Scan fuel-cell runs<\/button>/.test(body),
      body.includes('id="admFcNote"'), body.includes('id="admFcOut"')], [true, true, true]);
  P.admPane(4);
  eq('the electrolyzer pane keeps its own button and help', [apply.textContent, apply.dataset.help],
     ['Rebuild', 'adm.apply.rebuild']);

  // ── a unit, a value ─────────────────────────────────────────────────────────────────────────────────────────
  eq('units: one a line, a unit with no step says so, units alike counted',
     text(P.admRbUnits([U('activation', 'b1', V), U('ecsa', '', { 'Average ECSA': 51.27654 }),
                        U('ecsa', 'q4', { 'Average ECSA': 51.2765 }), U('ecsa', 'q4', { 'Average ECSA': 51.2765 })],
                       'no step')),
     'activation · b1 j_max 0.7465, V @ j_max 0.6, Duration 89 ecsa · no step Average ECSA 51.28 '
     + 'ecsa · q4 Average ECSA 51.28 ×2');
  eq('... the count saying only what it shows', /title="2 units with this step and these values">×2</.test(
    P.admRbUnits([U('ecsa', 'q4', { a: 1 }), U('ecsa', 'q4', { a: 1 })], 'no step')), true);
  eq('... units without values counted, named when few', text(P.admRbUnits([U('activation', 'q4'),
                                                                             U('activation', '')], 'no step')),
     '2 units without values: activation · q4, activation');
  eq('... the electrolyzer pane\'s word unchanged', text(P.admRbUnits([U('elx_eis', '', { HFR: 0.03 })])),
     'elx_eis · no cell HFR 0.03');

  // ── a scan ──────────────────────────────────────────────────────────────────────────────────────────────────
  const html = P.admFcRender(scan());
  const rows = [...html.matchAll(/<tr>\s*<td>([\s\S]*?)<\/tr>/g)].map(m => text(m[1]));
  eq('a row per entry: the sample, its fuel-cell units now and after, its notes', rows, [
    '261204_Synth-Q_Q4_BOL ecsa · q4 Average ECSA 51.28 ×2 1 unit without values: activation · q4 → activation · b1 '
    + 'j_max 0.7465, V @ j_max 0.6, Duration 89 ecsa · b3 Average ECSA 51.28 ecsa · no step Average ECSA 51.28 '
    + 'gains j_max, V @ j_max, Duration 5 plots filed again by their own file names, not the sample name',
    '261211_Synth-K 1 unit without values: activation · b1 → activation · b1 j_max 0.7465, V @ j_max 0.6, '
    + 'Duration 89 gains j_max HFR now in run detail only no longer in the index: ecsa Roughness 1 plot filed '
    + 'again by its own file name, not the sample name']);
  eq('... the values gained named on the pill, each with its analysis in its title',
     /title="activation j_max, activation V @ j_max, activation Duration">gains j_max, V @ j_max, Duration</.test(html),
     true);
  eq('... many names: the first three, and how many more', text(P.admFcNotes({ removed: [], plots_refiled: 0,
    gained: ['a', 'b', 'c', 'd', 'e'].map(name => ({ analysis: 'x', name })) })), 'gains a, b, c and 2 more');
  eq('... its heading', text(html).startsWith('2 entries would change'), true);
  const notes = [...html.matchAll(/<p class="adm-note[^"]*">([\s\S]*?)<\/p>/g)].map(m => text(m[1]));
  eq('what is left as it is, and why', notes, [
    'One record would go over the size limit once filed again and is left as stored, rather than lose plot data: '
    + '261205_Synth-L.',
    'One sample holds electrolyzer runs stored under earlier rules and is left as it is: 260728_Synth-E1. '
    + 'Admin › Electrolyzer rebuilds those; scan here again after.',
    '2 samples hold electrolyzer runs no rebuild can bring up to date (from before electrolyzer plots had buckets '
    + 'of their own, or too large to file again) and are left as they are: 260714_Synth-E0, 260801_Synth-E2. '
    + 'Analysing them again does.',
    'One record could not be read and is left as stored: 261206_Synth-U — gateway timeout']);
  eq('the scan counted: every sample once', P.admFcCount(scan()),
     '10 samples checked: 2 to rebuild, 3 already current, 3 with electrolyzer runs left as they are, 1 too large, '
     + '1 unreadable.');
  eq('... and with nothing left over', P.admFcCount({ scanned: 1, total: 0, current: 1 }),
     '1 sample checked: 0 to rebuild, 1 already current.');
  const many = scan({ total: 401, left_for_electrolyzer: [{ sample_name: 'A', electrolyzer: 'rebuild' },
                                                           { sample_name: 'B', electrolyzer: 'rebuild' }],
                      too_large: [], unreadable: [] });
  const mt = text(P.admFcRender(many));
  eq('more than listed: said so; several left to the electrolyzer rebuild', [
    mt.includes('The first 2 are listed; all 401 are rebuilt.'),
    mt.includes('2 samples hold electrolyzer runs stored under earlier rules and are left as they are: A, B.'),
    mt.startsWith('401 entries would change')], [true, true, true]);
  eq('nothing to rebuild', text(P.admFcRender({ entries: [], total: 0 })), 'Every fuel-cell entry is already current.');
  eq('a note left out when it has nothing to say', P.admFcNotes({ gained: [], removed: [], plots_refiled: 0 }),
     '<span class="adm-dim">—</span>');
  const idx = s => [...P.admFcRender(scan({ index_bytes: Object.assign({}, SIZE, s), too_large: [], unreadable: [],
                                            left_for_electrolyzer: [] }))
    .matchAll(/<p class="adm-note[^"]*">([\s\S]*?)<\/p>/g)].map(m => text(m[1]));
  eq('the index: nothing said while it is well inside the limit', idx({}), []);
  eq('... past 80% of it, said', idx({ now: 700000, after: 731234.5 }),
     ['The index would grow from 700 kB to 731.2 kB, 81% of the 900 kB the store takes in one write.']);
  eq('... within what a push needs of the limit, said, and nothing can be rebuilt', idx({ now: 880000, after: 895000 }),
     ['The index would grow to 895 kB, within 8 kB of the 900 kB the store takes in one write, which a push needs '
      + 'room in, so nothing can be rebuilt until it is smaller.']);
  eq('... past it by less than its rounding: in bytes', idx({ now: 899000, after: 900001 }),
     ['The index would grow to 900,001 B, within 8 kB of the 900,000 B the store takes in one write, which a push '
      + 'needs room in, so nothing can be rebuilt until it is smaller.']);
  const evil = '261207_A&B <b>"x\'s"</b>';
  const eh = P.admFcRender(scan({ entries: [Object.assign(scan().entries[1], { sample_name: evil })],
                                  too_large: [{ sample_name: evil }], unreadable: [{ sample_name: evil, error: '<i>no</i>' }],
                                  left_for_electrolyzer: [{ sample_name: evil, electrolyzer: 'rebuild' },
                                                          { sample_name: evil, electrolyzer: 'old' }] }));
  eq('names and errors escaped wherever they are shown', [eh.includes('<b>'), eh.includes('<i>'),
    (eh.match(/261207_A&amp;B &lt;b&gt;&quot;x&#39;s&quot;&lt;\/b&gt;/g) || []).length, eh.includes('&lt;i&gt;no&lt;/i&gt;')],
     [false, false, 5, true]);

  // ── scanning ────────────────────────────────────────────────────────────────────────────────────────────────
  return (async () => {
    const sb = { disabled: false };
    P.set({ answers: { 'rebuild-fuel-cell:scan': { wait: true, value: scan() } } });
    P.admPane(7);
    const pending = P.admFcScan(sb);
    eq('scanning: Scan off, the note says so', [sb.disabled, P.el('admFcNote').textContent], [true, 'Scanning…']);
    P.release();
    await pending;
    eq('a scan: one call, asking for nothing to be written', P.log(), [['post', 'rebuild-fuel-cell', {}]]);
    eq('... its note, its report, Scan on again, and Rebuild on, saying how many',
       [P.el('admFcNote').textContent, P.el('admFcOut').innerHTML === P.admFcRender(scan()), sb.disabled,
        apply.disabled, apply.textContent],
       [P.admFcCount(scan()), true, false, false, 'Rebuild 2']);
    P.set({ answers: { 'rebuild-fuel-cell:scan': { entries: [], total: 0, current: 1, scanned: 1 } } });
    await P.admFcScan(sb);
    eq('nothing to rebuild: Rebuild stays off', [P.el('admFcNote').textContent, apply.disabled, apply.textContent],
       ['1 sample checked: 0 to rebuild, 1 already current.', true, 'Rebuild']);
    P.set({ answers: { 'rebuild-fuel-cell:scan': scan({ index_bytes: Object.assign({}, SIZE, { after: 892001 }) }) } });
    await P.admFcScan(sb);
    eq('an index that would leave a push no room: Rebuild stays off', [apply.disabled, apply.textContent],
       [true, 'Rebuild']);
    P.set({ answers: { 'rebuild-fuel-cell:scan': scan({ index_bytes: Object.assign({}, SIZE, { after: 892000 }) }) } });
    await P.admFcScan(sb);
    eq('... one that leaves it just enough: Rebuild on', [apply.disabled, apply.textContent], [false, 'Rebuild 2']);
    P.set({ answers: { 'rebuild-fuel-cell:scan': { thrown: 'The admin code is wrong.' } } });
    P.el('admFcOut').innerHTML = 'old';
    await P.admFcScan(sb);
    eq('a scan that fails: says why, shows nothing, Rebuild off, Scan on again',
       [P.el('admFcNote').textContent, P.el('admFcOut').innerHTML, apply.disabled, sb.disabled],
       ['The admin code is wrong.', '', true, false]);

    // An answer that arrives after another pane was opened, or this one afresh, is dropped.
    for (const [what, scanPane, call, ask] of [['fuel cell', 7, 'admFcScan', 'rebuild-fuel-cell'],
                                               ['electrolyzer', 4, 'admRebuildScan', 'rebuild-electrolyzer']]) {
      P.set({ answers: { [ask + ':scan']: { wait: true, value: scan() } } });
      P.admPane(scanPane);
      const later = P[call]({ disabled: false });
      P.admPane(3);
      P.release();
      await later;
      eq(`${what}: a scan answered after Add / Delete was opened leaves its button as that pane set it`,
         [apply.textContent, apply.disabled, apply.className], ['Unlist', true, 'btn btn-danger']);
      P.set({ answers: { [ask + ':scan']: { wait: true, value: scan() } } });
      P.admPane(scanPane);
      const again = P[call]({ disabled: false });
      P.admPane(scanPane);
      P.release();
      await again;
      eq(`${what}: ... and after its own pane was opened afresh`, [apply.textContent, apply.disabled], ['Rebuild', true]);
    }

    // ── Rebuild ─────────────────────────────────────────────────────────────────────────────────────────────
    const prep = Object.assign(scan(), { keys: ['BQ', 'BK'], token: 'T0K3N',
                                         backup: { kind: 'analysis-portal-backup' } });
    const done = { rebuilt: 2, applied: true, failed: [] };
    P.set({ pane: 7, answers: { 'rebuild-fuel-cell:prepare': prep, 'rebuild-fuel-cell:apply': done } });
    P.admPane(7);
    P.set({});
    apply.textContent = 'Rebuild 2';
    apply.disabled = false;
    P.el('admBody').innerHTML = 'the report of the scan';
    await P.adminApply();
    const log = P.log();
    eq('Rebuild: prepare, the backup saved under its own name, a confirm naming it, then the apply with what '
       + 'prepare handed back; then the index read again and the pane drawn afresh',
       log.map(x => x[0] === 'post' ? ['post', x[1], x[2]] : x[0] === 'confirm' ? ['confirm'] : x).filter(x => x[0] !== 'pane'),
       [['post', 'rebuild-fuel-cell', { prepare: true }], ['save', 'fc-rebuild', 'analysis-portal-backup'], ['confirm'],
        ['post', 'rebuild-fuel-cell', { apply: true, keys: ['BQ', 'BK'], token: 'T0K3N' }], ['refresh']]);
    eq('... the confirm', log.find(x => x[0] === 'confirm')[1], 'The backup has been downloaded as '
       + 'portal-backup-fc.json. Check that it was saved, then press OK to rebuild 2 entries.');
    eq('... the pane drawn afresh after the apply, its Rebuild off until a scan, and the foot says what was done',
       [P.el('admBody').innerHTML.includes('Scan fuel-cell runs'), apply.textContent, apply.disabled,
        P.el('admFoot').textContent],
       [true, 'Rebuild', true, 'Rebuilt 2 entries — backup saved as portal-backup-fc.json']);
    eq('... nothing else sent', log.filter(x => x[0] === 'post').map(x => x[1]), ['rebuild-fuel-cell', 'rebuild-fuel-cell']);

    P.set({ confirm: false });
    apply.textContent = 'Rebuild 2';
    await P.adminApply();
    eq('not confirmed: nothing written, the button as it was',
       [P.log().filter(x => x[0] === 'post').map(x => x[2]), apply.disabled, apply.textContent],
       [[{ prepare: true }], false, 'Rebuild 2']);
    P.set({ confirm: true, saved: null });
    await P.adminApply();
    eq('a backup that could not be saved: nothing written, and said so',
       [P.log().filter(x => x[0] === 'post').map(x => x[2]), P.log().filter(x => x[0] === 'alert').map(x => x[1]),
        P.log().some(x => x[0] === 'confirm')],
       [[{ prepare: true }], ['The backup could not be saved, so nothing was changed.'], false]);
    P.set({ saved: 'b.json', answers: { 'rebuild-fuel-cell:prepare': Object.assign(scan(), { total: 0, keys: [] }) } });
    await P.adminApply();
    eq('nothing to rebuild by the time Rebuild is pressed: no backup, no write, and said so',
       [P.log().map(x => x[0]).filter(x => x !== 'pane'), P.el('admFoot').textContent],
       [['post'], 'Nothing needed rebuilding.']);
    P.set({ answers: { 'rebuild-fuel-cell:prepare': { thrown: 'The index would grow to 900,001 B, past the 900,000 B '
                                                                + 'the store takes in one write, so nothing was written.' } } });
    apply.textContent = 'Rebuild 2';
    await P.adminApply();
    eq('prepare refused (the index would not fit): said so, nothing saved or written, the button as it was',
       [P.log().filter(x => x[0] !== 'pane').map(x => x[0]), P.log().filter(x => x[0] === 'alert').map(x => x[1]),
        apply.disabled, apply.textContent],
       [['post', 'alert'], ['The index would grow to 900,001 B, past the 900,000 B the store takes in one write, so '
                            + 'nothing was written.'], false, 'Rebuild 2']);
    P.set({ answers: { 'rebuild-fuel-cell:prepare': prep,
                       'rebuild-fuel-cell:apply': { rebuilt: 1, applied: true,
                                                    failed: [{ key: 'BK', sample_name: '261211_Synth-K', error: 'RuntimeError: gateway timeout' }] } } });
    await P.adminApply();
    eq('a record that could not be written: said which, and the rest counted',
       [P.log().filter(x => x[0] === 'alert').map(x => x[1]), P.el('admFoot').textContent],
       [['1 record(s) could not be written and were left as they are:\n261211_Synth-K: RuntimeError: gateway timeout'],
        'Rebuilt 1 entry — backup saved as b.json']);
    P.set({ unread: 'gateway timeout' });
    await P.adminApply();
    eq('rebuilt, but the list not read again: that said, not an error alone', P.log().filter(x => x[0] === 'alert').map(x => x[1]),
       ['It was saved. The list of samples couldn’t be read again (gateway timeout): reload the page to see it.']);
    P.set({ unread: '' });
  })();
}

/* Breaks of the page these checks must catch: [what, the text, what it becomes, the text it comes after]. */
const MUTANTS = [
  ['a rebuild said to have failed when only the list could not be read', "{ apply: true, keys: prep.keys, token: prep.token });\n      written = true;\n",
   "{ apply: true, keys: prep.keys, token: prep.token });\n", 'ADM_PANE === 7'],
  ['the backup named as the electrolyzer rebuild\'s', "'claims', 'fc-rebuild', 'cell-build'][ADM_PANE]", "'claims', 'elx-rebuild', 'cell-build'][ADM_PANE]"],
  ['prepare asked of the electrolyzer rebuild', "adminPost('rebuild-fuel-cell', { prepare: true })",
   "adminPost('rebuild-electrolyzer', { prepare: true })"],
  ['apply sent without its token', '{ apply: true, keys: prep.keys, token: prep.token }', '{ apply: true, keys: prep.keys }',
   'ADM_PANE === 7'],
  ['applied without the confirm', 'if (!saved || !confirm(', 'if (!saved || false && !confirm(', 'ADM_PANE === 7'],
  ['the pane not drawn afresh', 'admPane(7);\n      admRebuildDone', 'admRebuildDone'],
  ['pane 7 sent to the delete branch', '} else if (ADM_PANE === 7) {', '} else if (ADM_PANE === 77) {'],
  ['its Rebuild with the electrolyzer\'s help', "'adm.apply.claims', 'adm.apply.fcrebuild', 'adm.apply.build'][i]",
   "'adm.apply.claims', 'adm.apply.rebuild', 'adm.apply.build'][i]"],
  ['its tab another pane\'s', 'data-pane="7" data-help="adm.pane.fc"', 'data-pane="4" data-help="adm.pane.fc"'],
  ['a unit with no step said to have no cell', '${escapeHtml(u.step || none)}', "${escapeHtml(u.step || 'no cell')}"],
  ['Rebuild on with nothing to rebuild', 'apply.disabled = !d.total || !fits;', 'apply.disabled = false;'],
  ['Rebuild on with an index that would not fit', 'apply.disabled = !d.total || !fits;', 'apply.disabled = !d.total;'],
  ['the samples left to the electrolyzer rebuild not shown', 'const elx = d.left_for_electrolyzer || [];',
   'const elx = [];'],
  ['those no rebuild sorts out told as the others',
   "const later = elx.filter(x => x.electrolyzer === 'rebuild'), stuck = elx.filter(x => x.electrolyzer !== 'rebuild');",
   'const later = elx, stuck = [];'],
  ['the index measured against the limit, not the room a push needs', 'd.index_bytes.after <= d.index_bytes.room;',
   'd.index_bytes.after <= d.index_bytes.limit;'],
  ['sizes that round alike given in kB', "admKb(size.after) === admKb(size.limit)", 'false'],
  ['more than listed not said', 'if (d.total > d.entries.length) {', 'if (false) {', 'function admFcRender'],
  ['the gains named in full, however many', 'names.slice(0, 3).join', 'names.join', 'function admFcNotes'],
  ['plots re-filed not said', 'if (r.plots_refiled) {', 'if (false) {'],
  ['a value leaving the index called detail', 'const lost = r.removed.filter(x => !x.detail_only);',
   'const lost = [];', 'function admFcNotes'],
  ['the index past 80% not said', '} else if (size && size.after > size.warn) {', '} else if (false) {'],
  ['the index past the room a push needs not said', 'if (size && size.after > size.room) {', 'if (false) {'],
  ['samples left over not counted', "if (elx) parts.push(", "if (false) parts.push(", 'function admFcCount'],
  ['a name not escaped where it is left over', "const names = xs => xs.map(x => escapeHtml(x.sample_name)).join(', ');",
   "const names = xs => xs.map(x => x.sample_name).join(', ');"],
  ['a late fuel-cell answer taken', 'if (ADM_STATE !== st) return;\n    ADM_STATE.fcrebuild = d;', 'ADM_STATE.fcrebuild = d;'],
  ['a late electrolyzer answer taken', 'if (ADM_STATE !== st) return;\n    ADM_STATE.rebuild = d;', 'ADM_STATE.rebuild = d;'],
  ['Scan on while it runs', 'if (btn) btn.disabled = true;', '', 'async function admFcScan'],
  ['Scan left off after it ran', 'if (btn) btn.disabled = false;', '', 'async function admFcScan'],
];

(async () => {
  await checks(PAGE);
  quiet = true;
  for (const [what, a, b, after] of MUTANTS) {
    const at = after ? PAGE.indexOf(after) : 0;
    const i = PAGE.indexOf(a, at);
    if (at < 0 || i < 0) { fail++; console.log('  FAIL mutant not applied: ' + what); continue; }
    failed = false;
    try {
      await checks(PAGE.slice(0, i) + b + PAGE.slice(i + a.length));
    } catch (e) {
      failed = true;
    }
    quiet = false;
    eq('mutant caught: ' + what, failed, true);
    quiet = true;
  }
  quiet = false;
  console.log(`${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
