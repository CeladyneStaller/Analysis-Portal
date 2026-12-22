/* Offline harness for Admin › Cell build (app/templates/index.html; December 2026): the page's own functions, taken
   from its source and run headless against a stand-in for the page. What the table shows for the samples ticked, one or
   several (admCbBase, admCbValue, admCbUnchanged); what is sent of what was changed (admCbTyped, admCbLayer,
   admCbEmpty, admCbChanges); the list, its filter and its search (admCbRows, admCbBrief, admPickShown); what would
   change, asked of the server, what isn't kept, and when Save turns on (admCbPreview, admCbAsk, admCbLoneText); saving,
   the window out of reach meanwhile (adminApply), and what it says when some of it wasn't (admCbSaidOf). Then small
   breaks of them that these checks must catch. The table itself is in test_page_build.js, the tab drawn on a page in
   test_page_build_form.js. Every name and number is invented.

   Run:  node scripts/helpers/test_page_admin_build.js */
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
function constSrc(page, name) {
  const m = page.match(new RegExp(`\\nconst ${name} = [\\s\\S]*?;(?=\\s*(?://.*)?\\n)`));
  if (!m) throw new Error('no const ' + name);
  return m[0];
}

const CONSTS = ['SB_FORM', 'SB_ADMIN', 'SB_ROWS', 'SB_SIDES', 'SB_BARE', 'LK_MONTHS', 'ADM_CB_WAIT_MS', 'ADM_CB_FOOT', 'admPlural'];
const FNS = ['sbKey', 'sbBuildFields', 'sbEntered', 'sbLoadingEntered', 'sbText', 'sbBare', 'sbUnits', 'sbFieldName', 'sbStoredOf', 'sbFromText',
             'lkFormFields', 'lkFamilyOfScript', 'lkFieldWords', 'lkValueText', 'lkDate', 'lkAnd', 'runKey', 'escapeHtml', 'escapeAttr',
             'admPickShown', 'admStandMatch', 'admCbForm', 'admCbText', 'admCbStored', 'admCbBase', 'admCbUnchanged', 'admCbChanges', 'admCbValue',
             'admCbShown', 'admCbBrief', 'admCbRows', 'admCbPicked', 'admCbTyped', 'admCbLayer', 'admCbEmpty', 'admCbEmptied', 'admCbLoading',
             'admCbName', 'admCbPreview', 'admCbAsk', 'admCbLoneText', 'admCbSaidOf', 'adminApply', 'admHold', 'adminShowModal', 'admDupApply'];

const text = (key, label) => ({ key, label, type: 'text', default: '', group: 'build' });
const layer = (key, label, ls) => ({ key, label, type: 'select', default: ls[0], group: 'build', options: ls.map(x => ({ value: x, label: x })) });
const form = (anode, metal, loading) => [
  { key: 'geo_area', label: 'Geometric Area (cm²)', type: 'number', default: 5, group: 'sample' },
  text('membrane', 'Base Membrane'), text('membrane_lot', 'Base Membrane Lot'),
  layer('anode_layer', 'Anode Layer', anode), text('anode_type', 'Anode Type'), text('anode_lot', 'Anode Lot'), text('anode_tape', 'Anode Catalyst Tape'),
  text('anode_tape_lot', 'Anode Catalyst Tape Lot'), { key: 'anode_loading', label: `Anode Catalyst Loading (mg ${metal}/cm²)`, type: 'number', default: '', group: 'build' },
  layer('cathode_layer', 'Cathode Layer', ['GDL', 'GDE']), text('cathode_type', 'Cathode Type'), text('cathode_lot', 'Cathode Lot'),
  text('cathode_tape', 'Cathode Catalyst Tape'), text('cathode_tape_lot', 'Cathode Catalyst Tape Lot'),
  { key: 'loading', label: 'Cathode Catalyst Loading (mg Pt/cm²)', type: 'number', default: loading, group: 'build' }];
const DEFS = { 'Fuel Cell ECSA': { params: [{ key: 'loading', label: 'Cathode Pt Loading (mg/cm²)', type: 'number' }] },
               'FC Durability': { params: form(['GDL', 'GDE'], 'Pt', 0.4) }, 'Electrolyzer Pol Curve': { params: form(['PTL', 'PTE'], 'Ir', '') } };

const B1 = { membrane: 'BM-15R', membrane_lot: 'ML-2611-04', anode_layer: 'GDL', anode_type: 'GDL-C230', anode_tape: 'CT-Pt10-03', anode_loading: 0.1,
             cathode_layer: 'GDE', cathode_type: 'GDE-P40', loading: 0.4 };
const B2 = Object.assign({}, B1, { membrane_lot: 'ML-2611-02', cathode_layer: 'GDL', cathode_type: 'GDL-C230', cathode_tape: 'CT-Pt40-01', loading: 0.3 });
const row = (key, name, family, values, more) => Object.assign({ key, sample_name: name, family, run_date: '2026-12-18', stand: 'FCTS 2',
  build: values ? { at: '2026-12-18T10:00:00Z', script: 'FC Durability', values } : null }, more || {});
const SAMPLES = () => [row('K1', '261221_BX7-S1', 'fc', B1), row('K2', '261221_BX7-S2', 'fc', B2), row('K3', '261210_BX6-S3', 'fc', null),
                       row('K5', '261216_EL5-A1', 'elx', { anode_layer: 'PTL', anode_type: 'PTL-T250', loading: 0.4 }), row('K6', '261201_EL4-A2', 'elx', null)];

/* The page, enough of it: elements made as they are asked for, a table's boxes among them, and the calls out, logged.
   An answer marked `wait` is held until release(n), in the order asked. */
function load(page) {
  const src = CONSTS.map(n => constSrc(page, n)).join('\n') + '\n' + FNS.map(n => fnSrc(page, n)).join('\n') + `
    var scriptDefs = this.defs, _viewRuns = [], ADM_SAMPLES = [], ADM_PICKS = {}, ADM_PANE = 8, ADM_STATE = {}, ADM_CB = { fam: 'fc', q: '', has: '' };
    var LOG = [], ELS = {}, HELD = [], ANSWER = null, TIMERS = [], SAVED = 'portal-backup-cell-build.json', SETTINGS = {}, UNREAD = '', ADM_HELD = null, SCAN = null;
    var LK_SETTINGS = { clear() { LOG.push(['settings-cleared']); } };
    function scriptDisplayName(s) { return s === 'FC Durability' ? 'Fuel Cell Durability' : s; }
    function classes() { const on = new Set(); return { on, toggle(c, v) { (v === undefined ? !on.has(c) : v) ? on.add(c) : on.delete(c); }, add(c) { on.add(c); } }; }
    function el(id) {
      if (ELS[id]) return ELS[id];
      const e = ELS[id] = { id, textContent: '', hidden: false, disabled: false, className: '', dataset: {}, checked: false, firstChild: { classList: classes() }, classList: classes() };
      let html = '';
      Object.defineProperty(e, 'innerHTML', { get: () => html, set: v => { html = v; e.firstChild = { classList: classes() }; } });
      return e;
    }
    // The window's tabs and its pane, which can be put out of reach.
    const REACH = ['tabs', 'body', 'back'].map(id => ({ set inert(v) { LOG.push([v ? 'held' : 'let go', id]); } }));
    var document = { getElementById: id => el(id), querySelectorAll: sel => sel === '#admModal .adm-tabs, #admBody, #admBack' ? REACH : [] };
    const admPicked = id => [...(ADM_PICKS[id] || [])];
    function setTimeout(fn, ms) { TIMERS.push({ fn, ms, on: true }); return TIMERS.length; }
    function clearTimeout(n) { if (n && TIMERS[n - 1]) TIMERS[n - 1].on = false; }
    async function adminPost(p, body) {
      LOG.push(['post', p, JSON.parse(JSON.stringify(body))]);
      const a = typeof ANSWER === 'function' ? ANSWER(p, body) : ANSWER;
      if (a && a.wait) await new Promise(res => HELD.push(res));
      const v = a && a.wait ? a.value : a;
      if (v && v.thrown) throw new Error(v.thrown);
      return JSON.parse(JSON.stringify(v));
    }
    async function lkSettings(key, script) { LOG.push(['settings', key, script]); const v = SETTINGS[key]; if (!v) throw new Error('no answer'); return v; }
    function admCbFill() { LOG.push(['fill']); const st = ADM_STATE.cb; st.base = admCbBase(admCbPicked(), st.fields); }
    function admCbMark() {}
    function admPickAgain(id, rows) { LOG.push(['list', rows.map(r => r.sample_name)]); }
    function adminSaveBackup(b, tag) { LOG.push(['save', tag, b && b.kind]); return SAVED; }
    async function adminRefresh() { LOG.push(['refresh']); if (UNREAD) throw new Error(UNREAD); }
    function admPane(i) { LOG.push(['pane', i]); ADM_PANE = i; ADM_STATE = { pane: i, dup: i === 0 ? {} : null }; el('admFoot').textContent = 'the tab’s own'; el('admApply').textContent = 'the tab’s own'; el('admApply').disabled = true; }
    function alert(t) { LOG.push(['alert', t]); }
    function confirm(t) { LOG.push(['confirm', t]); return true; }
    function viewForgetRuns() {} function rdReopenDetail() {} function admRebuildDone() {}
    const PortalUsage = { action() {} };
    function admDupFoot() { LOG.push(['dup-foot', ADM_STATE.dup && ADM_STATE.dup.flash]); }
    async function admScan() { LOG.push(['scan']); if (SCAN) await SCAN(); }
    const start = (fam, keys) => {
      ADM_CB.fam = fam; ADM_PICKS.admCbList = new Set(keys);
      const f = admCbForm(fam);
      ADM_STATE = { cb: { fields: f.fields, script: f.script, base: {}, set: {}, bad: '', seq: 0, ready: null, timer: 0 } };
      ADM_STATE.cb.base = admCbBase(admCbPicked(), f.fields);
      LOG = []; TIMERS = []; HELD = []; ELS = {};
      return ADM_STATE.cb;
    };
    this.out = { el, start, log: () => LOG, settle: () => new Promise(r => setImmediate_(r)),
                 tick: keys => { ADM_PICKS.admCbList = new Set(keys); ADM_STATE.cb.base = admCbBase(admCbPicked(), ADM_STATE.cb.fields); },
                 timers: () => { const t = TIMERS.filter(x => x.on); TIMERS = []; t.forEach(x => x.fn()); return t.map(x => x.ms); },
                 release: n => { const r = HELD[n]; HELD[n] = null; r(); }, state: () => ADM_STATE.cb, samples: () => ADM_SAMPLES,
                 set: o => { if ('answer' in o) ANSWER = o.answer; if ('samples' in o) ADM_SAMPLES = o.samples; if ('settings' in o) SETTINGS = o.settings;
                             if ('pane' in o) ADM_STATE = { pane: o.pane }; if ('tab' in o) { ADM_PANE = o.tab; ADM_STATE = o.state; } if ('has' in o) ADM_CB.has = o.has; if ('saved' in o) SAVED = o.saved; if ('unread' in o) UNREAD = o.unread; if ('scan' in o) SCAN = o.scan; },
                 held: () => !!ADM_HELD,
                 ${FNS.join(', ')} };`;
  const ctx = { defs: DEFS, setImmediate_: setImmediate };
  vm.runInNewContext(src, ctx);
  return ctx.out;
}

const plain = html => html.replace(/<[^>]+>/g, '|').replace(/\s+/g, ' ').replace(/(\| ?)+/g, '|');
const box = (key, value, bad) => ({ dataset: { cb: key }, value, type: 'text', validity: { badInput: !!bad } });

async function checks(page) {
  const P = load(page);
  P.set({ samples: SAMPLES() });

  // ── the fields ──
  const fc = P.admCbForm('fc'), ex = P.admCbForm('elx');
  eq('a kind\'s fields, from the first of its forms that has a build', [fc.script, fc.fields.length, ex.script, ex.fields[2].options.map(o => o.value)],
     ['FC Durability', 14, 'Electrolyzer Pol Curve', ['PTL', 'PTE']]);
  eq('a fuel cell\'s cathode loading isn\'t edited; an electrolyzer\'s is', [fc, ex].map(f => f.fields.filter(x => x.readonly).map(x => x.key)), [['loading'], []]);
  eq('…the form\'s own field left as it is', DEFS['FC Durability'].params.some(f => f.readonly), false);

  // ── what the ticked samples store ──
  P.start('fc', ['K1']);
  let b = P.state().base;
  eq('one sample: its own, numbers as a box shows them, nothing where none is stored', [b.membrane, b.anode_loading, b.anode_lot],
     [{ same: true, value: 'BM-15R' }, { same: true, value: '0.1' }, { same: true, value: '' }]);
  P.start('fc', ['K1', 'K2']);
  b = P.state().base;
  eq('two: what they share, and what they don\'t', [b.membrane, b.membrane_lot, b.anode_layer, b.cathode_layer, b.cathode_tape, b.cathode_lot],
     [{ same: true, value: 'BM-15R' }, { same: false, value: '' }, { same: true, value: 'GDL' }, { same: false, value: '' }, { same: false, value: '' }, { same: true, value: '' }]);
  P.start('fc', ['K1', 'K3']);
  eq('one stored and one with none: they differ, so nothing is taken for both', [P.state().base.membrane, P.state().base.anode_lot], [{ same: false, value: '' }, { same: true, value: '' }]);

  // ── what counts as a change ──
  const T = { type: 'text' }, N = { type: 'number' };
  eq('the stored value typed again, spaces and all, is no change; another is, and so is none',
     [P.admCbUnchanged({ same: true, value: 'BM-15R' }, T, ' BM-15R '), P.admCbUnchanged({ same: true, value: 'BM-15R' }, T, 'bm-15r'), P.admCbUnchanged({ same: true, value: 'BM-15R' }, T, '')],
     [true, false, false]);
  eq('where they differ, an empty box is no change and any value is one', [P.admCbUnchanged({ same: false, value: '' }, T, ' '), P.admCbUnchanged({ same: false, value: '' }, T, 'X')], [true, false]);
  eq('0.10 is 0.1; an empty loading isn\'t 0', [P.admCbUnchanged({ same: true, value: '0.1' }, N, '0.10'), P.admCbUnchanged({ same: true, value: '0' }, N, ''), P.admCbUnchanged({ same: true, value: '' }, N, '0'),
     P.admCbUnchanged({ same: true, value: '010' }, T, '10')], [true, false, false, false]);

  // ── changing ──
  const st = () => P.state();
  P.set({ answer: { samples: [], total: 0, builds: {} } });
  P.start('fc', ['K1']);
  P.admCbTyped(box('membrane_lot', 'ML-2611-05'));
  eq('typed: kept as changed, and nothing asked yet', [st().set, P.log().length], [{ membrane_lot: 'ML-2611-05' }, 0]);
  eq('…what would change is, once the typing rests', P.timers(), [350]);
  await P.settle();
  eq('…with the samples and only what changed', P.log().filter(x => x[0] === 'post'), [['post', 'build', { keys: ['K1'], set: { membrane_lot: 'ML-2611-05' } }]]);
  P.admCbTyped(box('membrane_lot', 'ML-2611-05'));
  eq('the change event that follows the typing asks nothing more', P.timers(), []);
  P.admCbTyped(box('membrane_lot', 'ML-2611-04'));
  eq('typed back to what is stored: no change', st().set, {});
  P.admCbLayer('cathode', 'GDL');
  eq('a layer pressed: chosen', st().set, { cathode_layer: 'GDL' });
  P.admCbLayer('cathode', 'GDL');
  eq('…pressed again: back to what is stored', st().set, {});
  P.admCbLayer('cathode', 'GDE');
  eq('…the stored one pressed: no change', st().set, {});
  P.admCbLayer('cathode', 'GDL'); P.admCbLayer('cathode', 'GDE');
  eq('…another, then the stored one: no change', st().set, {});
  P.start('fc', ['K1', 'K2']);
  P.admCbEmpty('membrane_lot');
  eq('where they differ, emptied by its button', [st().set, P.admCbEmptied(st(), 'membrane_lot')], [{ membrane_lot: '' }, true]);
  P.admCbEmpty('membrane_lot');
  eq('…and kept again by it', [st().set, P.admCbEmptied(st(), 'membrane_lot')], [{}, false]);
  P.start('fc', ['K1']);
  P.admCbTyped(box('membrane', ''));
  eq('one sample\'s box emptied: a change, with no button for it', [st().set, P.admCbEmptied(st(), 'membrane')], [{ membrane: '' }, false]);
  Object.assign(st().set, { anode_tape: 'CT-9', anode_tape_lot: 'CTL-9', anode_layer: 'GDE' });
  eq('a tape typed before its side went on a bare layer isn\'t sent', P.admCbChanges(st()), { membrane: '', anode_layer: 'GDE' });
  st().set.anode_layer = 'GDL';
  eq('…and is, back on one that takes it', Object.keys(P.admCbChanges(st())), ['membrane', 'anode_tape', 'anode_tape_lot', 'anode_layer']);
  P.start('fc', ['K1']);
  st().set.cathode_tape = 'CT-9';
  eq('…nor on a side stored on one', P.admCbChanges(st()), {});
  P.start('fc', ['K1']);
  st().set.membrane = 'BM-12';
  eq('beside a lot, the type as the table shows it: changed or stored', [P.admCbShown().membrane, P.admCbShown().anode_layer], ['BM-12', 'GDL']);
  P.admCbTyped(box('anode_loading', '', true));
  eq('a loading that isn\'t a number is neither emptied nor sent', [st().bad, 'anode_loading' in st().set], ['anode_loading', false]);
  P.timers(); await P.settle();
  eq('…and Save stays off, saying which', [P.log().filter(x => x[0] === 'post').length, P.el('admApply').disabled, plain(P.el('admCbOut').innerHTML)], [0, true, '|Anode catalyst loading: not a number.|']);
  P.admCbTyped(box('anode_loading', '0.2'));
  eq('…until it is one', [st().bad, st().set.anode_loading], ['', '0.2']);
  P.admCbTyped(box('anode_loading', '', true)); P.timers(); P.admCbTyped(box('anode_loading', '0.2'));
  eq('…even the one typed before', [st().bad, P.timers()], ['', [350]]);

  // ── the list ──
  P.start('fc', []);
  eq('one kind at a time', P.admCbRows().map(r => r.sample_name), ['261221_BX7-S1', '261221_BX7-S2', '261210_BX6-S3']);
  eq('what each was built from, in brief', P.samples().map(P.admCbBrief), [
    { text: 'BM-15R · GDL GDL-C230 · GDE GDE-P40', dim: false }, { text: 'BM-15R · GDL GDL-C230 · GDL GDL-C230', dim: false }, { text: 'no build', dim: true },
    { text: 'PTL PTL-T250', dim: false }, { text: 'no build', dim: true }]);
  eq('…one of a loading alone', P.admCbBrief({ build: { values: { loading: 0.4 } } }), { text: 'build', dim: false });
  const filter = { match: (r, v) => !v || (v === 'some') === !!r.build };
  const shown = (q, has) => P.admPickShown({ dataset: { q, stand: has }, _opts: { filter } }, P.admCbRows()).map(r => r.key);
  eq('found by name, or by a lot or type they were built with', [shown('bx6', ''), shown('ml-2611-02', ''), shown('GDL-C230', ''), shown('0.1', '')], [['K3'], ['K2'], ['K1', 'K2'], ['K1', 'K2']]);
  eq('those with no build stored, those with one', [shown('', 'none'), shown('', 'some'), shown('bx6', 'some')], [['K3'], ['K1', 'K2'], []]);
  eq('the other panes\' lists as they were: by name or stand, a stand or its family', [
    P.admPickShown({ dataset: { q: 'fcts' }, _opts: {} }, [{ key: 1, sample_name: 'a', stand: 'FCTS 1' }, { key: 2, sample_name: 'b', stand: '' }]).map(r => r.key),
    P.admPickShown({ dataset: { stand: 'All FCTS' }, _opts: { standFilter: true } }, [{ key: 1, sample_name: 'a', stand: 'FCTS 1' }, { key: 2, sample_name: 'b', stand: 'Scribner 1' }]).map(r => r.key),
    P.admPickShown({ dataset: { stand: '(none)' }, _opts: { standFilter: true } }, [{ key: 1, sample_name: 'a', stand: 'FCTS 1' }, { key: 2, sample_name: 'b', stand: '' }]).map(r => r.key)],
    [[1], [1], [2]]);

  // ── what would change ──
  const now = { K1: SAMPLES()[0].build, K3: null };
  const answer = (changes, more) => Object.assign({ samples: changes, total: changes.length, builds: now, applied: false }, more || {});
  P.start('fc', []);
  P.admCbPreview();
  eq('nothing ticked: nothing asked, Save off, no list', [P.log(), P.el('admApply').disabled, P.el('admApply').textContent, P.el('admCbOut').innerHTML], [[], true, 'Save build', '']);
  P.set({ answer: answer([]) });
  P.start('fc', ['K1', 'K3']);
  P.admCbPreview(); await P.settle();
  eq('ticked, nothing changed: their builds as stored now are read, Save off, and what to do said',
     [P.log(), P.el('admApply').disabled, plain(P.el('admCbOut').innerHTML)],
     [[['post', 'build', { keys: ['K1', 'K3'], set: {} }]], true, '|Change a field to see what would be written.|']);
  st().set = { cathode_layer: 'GDL' };
  P.set({ answer: answer([], { same: 1, lone: [{ side: 'cathode', names: ['261210_BX6-S3'], n: 1 }] }) });
  P.admCbPreview(); await P.settle();
  eq('a layer alone: said for which it isn\'t kept, and what the others have', plain(P.el('admCbOut').innerHTML),
     '|The cathode’s layer isn’t kept for 261210_BX6-S3, which has nothing else there: add its type or lot. 1 sample already has this.|');
  P.start('elx', []);
  eq('…of one sample; an electrolyzer\'s cathode takes a loading; more than are named; both sides', [
    P.admCbLoneText([{ side: 'anode', names: ['A'], n: 1 }], 1), P.admCbLoneText([{ side: 'cathode', names: ['A'], n: 1 }], 1),
    P.admCbLoneText([{ side: 'anode', names: ['A', 'B', 'C'], n: 5 }], 9), P.admCbLoneText([{ side: 'anode', names: ['A', 'B'], n: 2 }, { side: 'cathode', names: ['A'], n: 1 }], 3), P.admCbLoneText([], 1)], [
    'The anode’s layer isn’t kept on its own: add its type, lot or loading.', 'The cathode’s layer isn’t kept on its own: add its type, lot or loading.',
    'The anode’s layer isn’t kept for A, B, C and 2 more, which have nothing else there: add its type, lot or loading.',
    'The anode’s layer isn’t kept for A and B, which have nothing else there: add its type, lot or loading. The cathode’s layer isn’t kept for A, which has nothing else there: add its type, lot or loading.', '']);
  P.start('fc', ['K1', 'K3']);
  P.set({ answer: answer([], { same: 2 }) });
  st().set = { membrane: 'BM-15R' };
  P.admCbPreview(); await P.settle();
  eq('nothing new to any', [plain(P.el('admCbOut').innerHTML), P.el('admApply').dataset.off], ['|The samples ticked already have this.|', 'Nothing would change.']);
  P.set({ answer: answer([], { same: 1 }) });
  P.tick(['K1']); P.admCbPreview(); await P.settle();
  eq('…to the one', plain(P.el('admCbOut').innerHTML), '|The sample already has this.|');
  P.set({ answer: answer([{ key: 'K1', sample_name: '261221_BX7-S1', changes: [{ key: 'membrane_lot', from: 'ML-2611-04', to: null }, { key: 'anode_loading', from: 0.1, to: 0.30000000000000004 }] },
                          { key: 'K3', sample_name: '261210_<b>', changes: [{ key: 'cathode_layer', from: null, to: 'GDE' }, { key: 'cathode_type', from: null, to: 'GDE-<P>' }] }],
                         { same: 1, token: 'T1', lone: [{ side: 'anode', names: ['261210_<b>'], n: 1 }] }) });
  P.start('fc', ['K1', 'K3', 'K2']);
  st().set = { cathode_layer: 'GDE', cathode_type: 'GDE-<P>' };
  P.admCbPreview();
  eq('while it is asked, Save is off', [P.el('admApply').disabled, st().ready], [true, null]);
  await P.settle();
  eq('what would change, each detail named by its side\'s layer, with its unit, from what to what, a name\'s markup shown as text',
     plain(P.el('admCbOut').innerHTML), '|2 samples would change · 1 already has this|Sample|Detail|Now|After|'
     + '261221_BX7-S1|Base membrane lot|ML-2611-04|→|none|Anode catalyst loading|0.1 mg Pt/cm²|→|0.3 mg Pt/cm²|'
     + '261210_&lt;b&gt;|Cathode layer|none|→|GDE|Cathode GDE type|none|→|GDE-&lt;P&gt;|'
     + 'The anode’s layer isn’t kept for 261210_&lt;b&gt;, which has nothing else there: add its type, lot or loading.|');
  eq('Save on for exactly that, counting the builds, and the foot saying how much',
     [P.el('admApply').disabled, P.el('admApply').textContent, st().ready, P.el('admFoot').textContent],
     [false, 'Save 2 builds', { keys: ['K1', 'K3', 'K2'], set: { cathode_layer: 'GDE', cathode_type: 'GDE-<P>' }, token: 'T1' }, '4 details would change on 2 samples. A backup is taken first and downloads.']);
  P.admCbTyped(box('membrane', 'BM-1'));
  eq('typed since: Save off at once', [P.el('admApply').disabled, st().ready, P.el('admApply').textContent], [true, null, 'Save build']);
  P.set({ answer: { thrown: 'Choose the cathode\'s layer, GDL or GDE: none is stored for 261210_BX6-S3.' } });
  P.timers(); await P.settle();
  eq('refused: said under the table and beside Save, which stays off', [plain(P.el('admCbOut').innerHTML), P.el('admCbOut').firstChild.classList.on.has('bad'), P.el('admApply').disabled, P.el('admApply').dataset.off, P.el('admFoot').textContent],
     ['|Choose the cathode&#39;s layer, GDL or GDE: none is stored for 261210_BX6-S3.|', true, true, 'Choose the cathode\'s layer, GDL or GDE: none is stored for 261210_BX6-S3.', 'It can’t be saved as it stands: the line under the table says why.']);
  const many = Array.from({ length: 3 }, (_, i) => ({ key: 'K1', sample_name: 'S' + i, changes: [{ key: 'membrane', from: null, to: 'X' }] }));
  P.set({ answer: answer(many, { total: 450 }) });
  P.start('fc', ['K1']); st().set = { membrane: 'X' };
  P.admCbPreview(); await P.settle();
  eq('more than are listed: said', [P.el('admCbOut').innerHTML.includes('The first 3 are listed; all 450 would change.'), P.el('admFoot').textContent, P.el('admApply').textContent], [true, '450 samples would change.', 'Save 450 builds']);

  P.set({ answer: { samples: [{ key: 'K6', sample_name: '261201_EL4-A2', changes: [{ key: 'anode_loading', from: null, to: 2 }, { key: 'loading', from: 0.4, to: 0.5 }] }], total: 1, builds: { K6: null } } });
  P.start('elx', ['K6']); st().set = { loading: '0.5' };
  P.admCbPreview(); await P.settle();
  eq('an electrolyzer\'s loadings, each in its own metal; one sample, one build', [plain(P.el('admCbOut').innerHTML).split('|After|')[1], P.el('admFoot').textContent, P.el('admApply').textContent],
     ['261201_EL4-A2|Anode catalyst loading|none|→|2 mg Ir/cm²|Cathode catalyst loading|0.4 mg Pt/cm²|→|0.5 mg Pt/cm²|', '2 details would change. A backup is taken first and downloads.', 'Save build']);

  // Answers out of order, and one for a pane left.
  const wait = (to) => ({ wait: true, value: answer([{ key: 'K1', sample_name: '261221_BX7-S1', changes: [{ key: 'membrane', from: 'BM-15R', to }] }]) });
  P.start('fc', ['K1']);
  P.set({ answer: wait('FIRST') }); st().set = { membrane: 'FIRST' }; P.admCbPreview();
  P.set({ answer: wait('SECOND') }); st().set = { membrane: 'SECOND' }; P.admCbPreview();
  P.release(1); await P.settle();
  const second = P.el('admCbOut').innerHTML;
  P.release(0); await P.settle();
  eq('an answer to an earlier question changes nothing', [second.includes('SECOND'), P.el('admCbOut').innerHTML === second, st().ready.set], [true, true, { membrane: 'SECOND' }]);
  P.set({ answer: wait('LATE') }); P.admCbPreview();
  P.set({ pane: 2 });
  P.el('admCbOut').innerHTML = 'another pane'; P.el('admApply').disabled = true;
  P.release(2); await P.settle();
  eq('nor one for a pane since left', [P.el('admCbOut').innerHTML, P.el('admApply').disabled], ['another pane', true]);
  P.start('fc', ['K1']); st().set = { membrane: 'X' }; P.admCbPreview(350); P.set({ pane: 2 }); P.timers(); await P.settle();
  eq('…whose question then isn\'t asked', P.log(), []);

  // The list read a while ago: the builds as they are now.
  P.set({ samples: SAMPLES(), answer: { samples: [], total: 0, builds: { K1: { at: '2026-12-21T10:00:00Z', admin: true, values: { membrane: 'BM-NEW' } } } } });
  P.start('fc', ['K1']);
  P.admCbPreview(); await P.settle();
  eq('a build stored since the list was read: the table, its loading and the list take it', [st().base.membrane.value, P.log().map(x => x[0]), P.samples()[0].build.values],
     ['BM-NEW', ['post', 'fill', 'settings', 'list'], { membrane: 'BM-NEW' }]);
  P.set({ answer: { samples: [], total: 0, builds: { K1: P.samples()[0].build } } });
  P.start('fc', ['K1']); P.admCbPreview(); await P.settle();
  eq('…drawn again only when one changed', P.log().map(x => x[0]), ['post']);

  // ── a fuel cell's cathode loading ──
  P.set({ samples: SAMPLES(), settings: { K3: { fields: { loading: { status: 'results', value: 0.3 } } } } });
  const loading = async keys => { P.start('fc', keys); await P.admCbLoading(P.admCbPicked()); return [P.el('admcb-loading').textContent, P.log().filter(x => x[0] === 'settings')]; };
  eq('as its build has it', await loading(['K1']), ['0.4', []]);
  eq('as its runs or results had it, for one with no build', await loading(['K3']), ['0.3', [['settings', 'K3', 'FC Durability']]]);
  eq('several: each its own', await loading(['K1', 'K3']), ['Each sample’s own', []]);
  P.set({ settings: { K3: { fields: { loading: { status: 'disagree', values: [0.2, 0.4] } } } } });
  eq('results that disagree', (await loading(['K3']))[0], 'Its results disagree: 0.2 and 0.4');
  P.set({ settings: { K3: { fields: { loading: { status: 'not_recorded' } } } } });
  eq('none recorded', (await loading(['K3']))[0], 'Not recorded');
  P.set({ settings: {} });
  eq('not read', (await loading(['K3']))[0], 'Couldn’t be read');
  P.start('elx', ['K5']); await P.admCbLoading(P.admCbPicked());
  eq('an electrolyzer\'s is a box of its own', [P.el('admcb-loading').textContent, P.log()], ['', []]);

  // ── saving ──
  const saved = { applied: true, saved: 2, total: 2, failed: [], builds: {}, samples: [], backup: { kind: 'analysis-portal-backup' } };
  const ready = () => { P.start('fc', ['K1', 'K3']); st().ready = { keys: ['K1', 'K3'], set: { membrane: 'BM-12' }, token: 'T1' }; st().set = { membrane: 'BM-12', membrane_lot: 'typed since' };
                        P.el('admApply').textContent = 'Save 2 builds'; };
  const HELD = ['tabs', 'body', 'back'].map(x => ['held', x]), FREE = ['tabs', 'body', 'back'].map(x => ['let go', x]);
  P.set({ answer: saved, samples: SAMPLES() });
  ready();
  await P.adminApply();
  eq('saved: only what the preview showed, under its token, the tabs and the pane out of reach meanwhile; the backup under its own name; the settings read forgotten; the store read again and the pane drawn afresh',
     P.log(), [...HELD, ['post', 'build', { apply: true, keys: ['K1', 'K3'], set: { membrane: 'BM-12' }, token: 'T1' }], ['settings-cleared'], ['save', 'cell-build', 'analysis-portal-backup'], ['refresh'], ['pane', 8], ...FREE]);
  eq('…and said', P.el('admFoot').textContent, 'Done — backup saved as portal-backup-cell-build.json');
  P.set({ answer: Object.assign({}, saved, { saved: 1, failed: [{ sample_name: '261210_BX6-S3', error: 'RuntimeError: gateway timeout' }] }) });
  ready(); await P.adminApply();
  eq('one not written: the rest saved, and which wasn\'t said', P.log().filter(x => x[0] === 'alert' || x[0] === 'pane'), [['pane', 8], ['alert', 'Saved 1 build, not 261210_BX6-S3 (RuntimeError: gateway timeout).']]);
  eq('…and still beside the buttons after, not "Done"', P.el('admFoot').textContent, 'Saved 1 build, not 261210_BX6-S3 (RuntimeError: gateway timeout). Backup saved as portal-backup-cell-build.json.');
  P.set({ saved: null });
  ready(); await P.adminApply();
  eq('…with a backup this browser couldn\'t save', P.el('admFoot').textContent, 'Saved 1 build, not 261210_BX6-S3 (RuntimeError: gateway timeout). The backup could not be saved to this browser; use ⭳ Backup before the next change.');
  P.set({ answer: saved });
  ready(); await P.adminApply();
  eq('…or all saved but that', P.el('admFoot').textContent, 'Done. The backup could not be saved to this browser; use ⭳ Backup before the next change.');
  P.set({ saved: 'portal-backup-cell-build.json' });
  P.set({ unread: 'JSONBin call failed after 3 attempts' });
  ready(); await P.adminApply();
  eq('saved, but the list not read again: that said, not an error alone', P.log().filter(x => x[0] === 'alert').map(x => x[1]),
     ['It was saved. The list of samples couldn’t be read again (JSONBin call failed after 3 attempts): reload the page to see it.']);
  P.set({ unread: '' });
  P.set({ answer: Object.assign({}, saved, { applied: false, saved: 0, failed: [{ sample_name: '261221_BX7-S1', error: 'E' }, { sample_name: '261210_BX6-S3', error: 'E' }] }) });
  ready(); await P.adminApply();
  eq('none written: said, nothing drawn afresh, and what would change asked again', [P.log().filter(x => x[0] === 'alert').map(x => x[1]), P.log().some(x => x[0] === 'pane' || x[0] === 'save'), P.log().filter(x => x[0] === 'post').length],
     [['Not saved: 261221_BX7-S1 (E); 261210_BX6-S3 (E).'], false, 2]);
  eq('…Save on again for another try, the window within reach', [P.el('admApply').disabled, P.log().slice(-3)], [false, FREE]);
  P.set({ answer: { wait: true, value: { thrown: 'The store did not answer.' } } });
  ready();
  const out = P.adminApply();
  eq('until it is answered, out of reach and Working', [P.log().slice(0, 3), P.el('admApply').textContent, P.el('admApply').disabled], [HELD, 'Working…', true]);
  P.adminShowModal();                                                 // the window closed and opened: drawn anew
  eq('…also when the window is closed and opened, which says why', [P.held(), P.el('admApply').textContent, P.el('admApply').disabled, P.el('admFoot').textContent],
     [true, 'Working…', true, 'Still working on what was last asked: this opens again once it is done.']);
  P.release(0); await out;
  eq('failed then: said, and the tab drawn once more with its own button, nothing asked of it', [P.log().filter(x => x[0] === 'alert').length, P.el('admApply').textContent, P.el('admFoot').textContent, P.log().filter(x => x[0] === 'post').length, P.held()],
     [1, 'the tab’s own', 'the tab’s own', 1, false]);
  P.adminShowModal();
  eq('opened with nothing being written: as ever', P.el('admFoot').textContent, 'the tab’s own');
  const one = P.admHold(), two = P.admHold();
  one();
  eq('a change begun since holds the window for itself', P.held(), true);
  two();
  eq('…until it is done', P.held(), false);
  P.start('fc', []);
  P.set({ tab: 2, state: { stand: { keys: ['K1'], to: 'FCTS 1' } }, answer: { thrown: 'The store did not answer.' } });
  P.el('admApply').textContent = 'Set stand';
  await P.adminApply();
  eq('another tab\'s change that failed: its button as it was', [P.el('admApply').textContent, P.el('admApply').disabled, P.log().slice(-3)], ['Set stand', false, FREE]);
  // Duplicates' merge, reviewed: let go once it is written, before every record is read again.
  const merge = { dup: { review: { groups: [{}], prep: { backup: { kind: 'analysis-portal-backup' }, token: 'T' } } } };
  let during = null;
  const dup = async more => { P.start('fc', []); P.set(Object.assign({ tab: 0, state: merge, answer: { merged: [{}] }, scan: () => { during = P.held(); } }, more || {})); await P.adminApply(); return P.log(); };
  eq('a merge written: the window is let go before the scan that follows, and says what was merged', [(await dup()).filter(x => ['refresh', 'pane', 'scan', 'dup-foot'].includes(x[0])), during, P.held()],
     [[['refresh'], ['pane', 0], ['scan'], ['dup-foot', 'Merged 1 group — backup saved as portal-backup-cell-build.json.']], false, false]);
  eq('…another tab opened during it: left alone, no error', (await dup({ scan: () => { P.set({ tab: 2, state: { stand: {} } }); } })).filter(x => ['dup-foot', 'alert'].includes(x[0])), []);
  eq('…the list not read again: that said', (await dup({ unread: 'gateway timeout' })).filter(x => x[0] === 'alert').map(x => x[1]),
     ['Merged 1 group — backup saved as portal-backup-cell-build.json. The list of samples couldn’t be read again (gateway timeout): reload the page to see it.']);
  P.set({ unread: '', scan: null });
  P.set({ tab: 8, state: {} });
  eq('the index not updated: said how to finish', P.admCbSaidOf(Object.assign({}, saved, { index_error: 'RuntimeError: x' })),
     'The samples’ records hold the new build, but the list of samples couldn’t be updated (RuntimeError: x): make the same change again to finish.');
  eq('someone else saved the same meanwhile', P.admCbSaidOf({ applied: false, total: 0 }), 'The samples already have this build, so nothing was written.');
  eq('all of it saved: nothing to say', P.admCbSaidOf(saved), '');
}

/* Breaks of the page these checks must catch: [what, the text, what it becomes, the text it comes after]. */
const MUTANTS = [
  ['a fuel cell\'s cathode loading made editable', "fam === 'fc' && f.key === 'loading' ? Object.assign", "false ? Object.assign"],
  ['the first sample\'s value shown for all', "out[f.key] = { same, value: same ? vals[0] || '' : '' };", "out[f.key] = { same, value: vals[0] || '' };"],
  ['samples that differ taken for alike', 'const same = vals.every(v => v === vals[0]);', 'const same = true;'],
  ['none stored passed over in comparing', 'const vals = rows.map(r => admCbStored(r, f.key));', 'const vals = rows.map(r => admCbStored(r, f.key)).filter(Boolean);'],
  ['0.10 taken for a change', "  return v === base.value || (field.type === 'number'", "  return v === base.value || (false"],
  ['010 taken for 10 in a name', "(field.type === 'number' && v !== ''", "(v !== ''"],
  ['a tape sent for a bare side', "    delete out[sbKey(side, 'tape')];\n", ''],
  ['a tape\'s lot sent for a bare side', "    delete out[sbKey(side, 'tape_lot')];\n", ''],
  ['the layer stored forgotten in what is sent', "    if (!sbBare(admCbValue(st, sbKey(side, 'layer')))) return;", "    if (!sbBare(st.set[sbKey(side, 'layer')])) return;"],
  ['both kinds listed', "  return ADM_SAMPLES.filter(r => r.family === ADM_CB.fam)", '  return ADM_SAMPLES.filter(r => true)'],
  ['the builds not searched', "find: Object.values((r.build || {}).values || {}).map(admCbText).join(' ')", "find: ''"],
  ['a pane\'s own filter passed over', '(o.filter ? o.filter.match(r, from) : admStandMatch(r.stand, from))', 'admStandMatch(r.stand, from)'],
  ['the stand not searched', '[r.sample_name, r.stand, r.find].some', '[r.sample_name, r.find].some'],
  ['a change typed back still sent', "if (admCbUnchanged(st.base[key], f, el.value)) delete st.set[key]; else st.set[key] = el.value;", 'st.set[key] = el.value;'],
  ['asked at every key', '  admCbPreview(ADM_CB_WAIT_MS);', '  admCbPreview();'],
  ['asked again by the change event', '    if (!wasBad && was === (key in st.set ? st.set[key] : null)) return;', '    if (false) return;'],
  ['a number that isn\'t one taken for emptied', '  if (!bad) {\n', '  if (true) {\n'],
  ['a layer pressed again kept', 'if (st.set[key] === value || (b.same && b.value === value)) delete st.set[key];', 'if (b.same && b.value === value) delete st.set[key];'],
  ['the stored layer sent as a change', 'if (st.set[key] === value || (b.same && b.value === value)) delete st.set[key];', 'if (st.set[key] === value) delete st.set[key];'],
  ['Empty that can\'t be taken back', "  if (admCbEmptied(st, key)) delete st.set[key]; else st.set[key] = '';", "  st.set[key] = '';"],
  ['Save left on while typing', '  apply.disabled = true;\n  delete apply.dataset.off;', '  delete apply.dataset.off;', 'function admCbPreview'],
  ['what was ready kept while typing', '  st.ready = null;\n', '', 'function admCbPreview'],
  ['a late answer taken', '  if (ADM_STATE.cb !== st || st.seq !== seq) return;\n  // The builds as stored now', '  // The builds as stored now'],
  ['an answer for a pane left taken', '  if (ADM_STATE.cb !== st || st.seq !== seq) return;\n  // The builds as stored now', '  if (st.seq !== seq) return;\n  // The builds as stored now'],
  ['asked for a pane left', '  if (ADM_STATE.cb !== st) return;                                 // another pane since\n', ''],
  ['the builds as stored now not taken', '    r.build = d.builds[r.key];\n', ''],
  ['the loading left as it was read', '    admCbLoading(admCbPicked());\n', ''],
  ['drawn again for nothing', "|| JSON.stringify(r.build || null) === JSON.stringify(d.builds[r.key])) return;", ') return;'],
  ['Save on with nothing to change', "    apply.dataset.off = 'Nothing would change.';\n    return;\n", "    apply.dataset.off = 'Nothing would change.';\n"],
  ['a name\'s markup drawn', "`<tr><td>${i ? '' : escapeHtml(x.sample_name)}</td>", "`<tr><td>${i ? '' : x.sample_name}</td>"],
  ['a value\'s markup drawn', ": String(v));\n  out.innerHTML", ": String(v)).replace('&lt;P&gt;', '<P>');\n  out.innerHTML"],
  ['a layer not kept passed over', "[lone, same].filter(Boolean).join(' ')", 'same'],
  ['…beside changes that are', "${lone ? `<p class=\"adm-note\">${escapeHtml(lone)}</p>` : ''}", ''],
  ['a fuel cell\'s cathode told to add a loading', "side === 'cathode' && ADM_CB.fam === 'fc' ? 'type or lot' : 'type, lot or loading'", "'type, lot or loading'"],
  ['those it isn\'t kept for counted as having it', "d.same ? ` · ${admPlural(d.same, 'already has', 'already have')} this` : ''", "keys.length - d.total ? ` · ${admPlural(keys.length - d.total + 1, 'already has', 'already have')} this` : ''"],
  ['the anode\'s unit on the cathode\'s', "unit[k === 'loading' ? 'cathode' : 'anode']", "unit['cathode']", 'async function admCbAsk'],
  ['a type named by the layer before', "admCbName(c.key, set[key] || own || '')", "admCbName(c.key, own || '')"],
  ['a refusal not said beside Save', "    document.getElementById('admFoot').textContent = 'It can’t be saved as it stands: the line under the table says why.';\n", ''],
  ['a loading read for every sample', "  if (rows.length > 1) { say('Each sample’s own'); return; }\n", ''],
  ['the stored loading not shown', '  if (stored) { say(stored); return; }\n', ''],
  ['what was typed since saved too', "Object.assign({ apply: true }, ADM_STATE.cb.ready)", "Object.assign({ apply: true }, ADM_STATE.cb.ready, { set: ADM_STATE.cb.set })"],
  ['saved without apply', "Object.assign({ apply: true }, ADM_STATE.cb.ready)", "Object.assign({}, ADM_STATE.cb.ready)"],
  ['saved whatever the store holds by now', "st.ready = { keys, set, token: d.token };", "st.ready = { keys, set };"],
  ['the window within reach while it saves', '  const free = admHold();\n', '  const free = () => {};\n'],
  ['…and left out of it', '  } finally {\n    free();\n  }\n', '  } finally {\n  }\n'],
  ['…or let go by a change that isn\'t the last', 'if (ADM_HELD === me) { ADM_HELD = null; reach(true); }', 'ADM_HELD = null; reach(true);'],
  ['…or held through the scan after a merge', '  free();                                             // the scan', '  // the scan'],
  ['opened while a change is written, and nothing said', '  if (ADM_HELD) {   ', '  if (false) {   '],
  ['a merge\'s scan writing to another tab', '  if (ADM_STATE === pane) {                           // another tab', '  if (true) {                           // another tab'],
  ['a merge said to have failed when only the list could not be read', "await adminRefresh().catch(e => { throw Object.assign(e, { written: msg }); });", 'await adminRefresh();'],
  ['the button given back to a pane drawn anew', 'const again = () => { if (ADM_STATE === pane) {', 'const again = () => { if (true) {'],
  ['…or left saying Working', " btn.textContent = label; } else admPane(ADM_PANE); };", ' btn.textContent = label; } };'],
  ['…or its changes asked again there', '    if (ADM_STATE === pane && ADM_PANE === 8) admCbPreview();', '    if (ADM_PANE === 8) admCbPreview();'],
  ['the button not given back', '    again();\n    // Its preview', '    // Its preview'],
  ['a save said to have failed when only the list could not be read', '    written = true;\n    const saved = ', '    const saved = '],
  ['Done said of a partial save', "(partly ? `${partly} Backup saved as ${saved}.` : `Done — backup saved as ${saved}`)", "`Done — backup saved as ${saved}`"],
  ['a partial save not said', '    if (partly) alert(partly);\n', ''],
  ['a save that wrote nothing taken for done', '      if (!res.applied) throw new Error(partly);\n', ''],
  ['the settings read before kept', '      if (!res.applied) throw new Error(partly);\n      LK_SETTINGS.clear();\n', '      if (!res.applied) throw new Error(partly);\n'],
  ['the backup named as another\'s', "'fc-rebuild', 'cell-build'][ADM_PANE]", "'fc-rebuild', 'claims'][ADM_PANE]"],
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
