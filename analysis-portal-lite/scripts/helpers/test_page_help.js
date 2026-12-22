/* Offline harness for Help (app/templates/index.html, PortalHelp; December 8, 2026): the module taken from the page's
   source and run headless against a small fake page (elements, events, timers, the clock, storage). Its words in
   one place: search, New, the notes a browser hasn't seen, the card's placement and what it says. The card's timing
   (0.45 s, 0.09 s between buttons, 0.18 s to go, 0.7 s for an icon's name while descriptions are off, 0.35 s from
   the keyboard), Stop describing buttons and Undo, the Help window and its sections, Show me, About this script, the
   guides and the dot and banner. Then the real words through it, the page's hooks in its source, and small breaks of
   the module that these checks must catch. Every name and number is invented.

   Run:  node scripts/helpers/test_page_help.js */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..', '..');
const PAGE = fs.readFileSync(path.join(ROOT, 'app', 'templates', 'index.html'), 'utf8');
const SRC = (/<script>\n(\/\* ═══ Help \(December 8, 2026\)[\s\S]*?PortalHelp\.start\(\);)\n<\/script>/.exec(PAGE) || [])[1];

let pass = 0, fail = 0, quiet = false, failed = false;
function eq(label, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { if (!quiet) pass++; return; }
  failed = true;
  if (!quiet) { fail++; console.log('  FAIL ' + label + '\n       got:  ' + g + '\n       want: ' + w); }
}

// ── a small fake page ────────────────────────────────────────────────────────────────────────────────────────────
const VOID = new Set(['input', 'br', 'img', 'meta', 'link', 'hr']);
class El {
  constructor(doc, tag, attrs) {
    this.ownerDocument = doc; this.tagName = tag.toUpperCase(); this.attrs = Object.assign({}, attrs || {});
    this.children = []; this.parentElement = null; this.style = {}; this.hidden = 'hidden' in this.attrs;
    this._text = ''; this.value = this.attrs.value || ''; this.disabled = 'disabled' in this.attrs;
    this.rect = { left: 100, top: 100, width: 80, height: 30 }; this.scrollTop = 0; this.offsetTop = 0;
    const self = this;
    this.classList = {
      contains: (c) => (self.attrs.class || '').split(/\s+/).includes(c),
      add: (c) => { if (!self.classList.contains(c)) self.attrs.class = ((self.attrs.class || '') + ' ' + c).trim(); },
      remove: (c) => { self.attrs.class = (self.attrs.class || '').split(/\s+/).filter(x => x && x !== c).join(' '); },
      toggle: (c, on) => { const v = on === undefined ? !self.classList.contains(c) : !!on; v ? self.classList.add(c) : self.classList.remove(c); return v; }
    };
    this.dataset = new Proxy({}, {
      get: (t, k) => self.getAttribute('data-' + String(k).replace(/[A-Z]/g, m => '-' + m.toLowerCase())) ?? undefined,
      set: (t, k, v) => { self.setAttribute('data-' + String(k).replace(/[A-Z]/g, m => '-' + m.toLowerCase()), v); return true; },
      deleteProperty: (t, k) => { self.removeAttribute('data-' + String(k).replace(/[A-Z]/g, m => '-' + m.toLowerCase())); return true; }
    });
  }
  get id() { return this.attrs.id || ''; }
  set id(v) { this.attrs.id = v; }
  get className() { return this.attrs.class || ''; }
  set className(v) { this.attrs.class = v; }
  getAttribute(n) { return Object.prototype.hasOwnProperty.call(this.attrs, n) ? this.attrs[n] : null; }
  setAttribute(n, v) { this.attrs[n] = String(v); }
  removeAttribute(n) { delete this.attrs[n]; }
  appendChild(c) { c.parentElement = this; this.children.push(c); return c; }
  contains(o) { for (let n = o; n; n = n.parentElement) if (n === this) return true; return false; }
  get isConnected() { let n = this; while (n.parentElement) n = n.parentElement; return n === this.ownerDocument.root; }
  get textContent() { return this._text + this.children.map(c => c.textContent).join(''); }
  set textContent(v) { this.children = []; this._text = String(v); }
  get innerText() { return this.textContent; }
  get innerHTML() { return this._html || ''; }
  set innerHTML(h) { this._html = h; this.children = []; this._text = ''; parseInto(this, h); }
  get offsetWidth() { return this.attrs.class && this.attrs.class.includes('mini') ? 120 : 336; }
  get offsetHeight() { return 140; }
  getBoundingClientRect() { const r = this.rect; return { left: r.left, top: r.top, width: r.width, height: r.height, right: r.left + r.width, bottom: r.top + r.height }; }
  getClientRects() {
    for (let n = this; n; n = n.parentElement) {
      if (n.hidden || n.style.display === 'none' || n._none) return [];
      if (n.classList.contains('tabview') && !n.classList.contains('active')) return [];
    }
    return this.isConnected ? [{}] : [];
  }
  matches(sel) { if (sel === ':focus-visible') return !!this.focusVisible; return matches(this, sel); }
  closest(sel) { for (let n = this; n; n = n.parentElement) if (matches(n, sel)) return n; return null; }
  querySelectorAll(sel) { const out = []; const walk = (n) => n.children.forEach(c => { if (matchSel(c, sel)) out.push(c); walk(c); }); walk(this); return out; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  scrollIntoView() { this.ownerDocument.scrolled.push(this.getAttribute('data-help') || this.id); }
  focus() { this.ownerDocument.activeElement = this; }
  click() { this.ownerDocument.fire('click', this); }
  addEventListener(t, fn) { (this.on = this.on || {})[t] = fn; }
}
function parseInto(parent, html) {
  const doc = parent.ownerDocument;
  const stack = [parent];
  const re = /<(\/?)([a-zA-Z][a-zA-Z0-9]*)((?:\s+[^\s=>\/]+(?:="[^"]*")?)*)\s*(\/?)>|([^<]+)/g;
  let m;
  while ((m = re.exec(html))) {
    const top = stack[stack.length - 1];
    if (m[5]) { top._text += m[5].replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'"); continue; }
    if (m[1]) { const i = stack.map(x => x.tagName).lastIndexOf(m[2].toUpperCase()); if (i > 0) stack.length = i; continue; }
    const attrs = {};
    m[3].replace(/([^\s=]+)(?:="([^"]*)")?/g, (x, k, v) => { attrs[k] = v === undefined ? '' : v.replace(/&quot;/g, '"').replace(/&amp;/g, '&'); return x; });
    const el = new El(doc, m[2], attrs);
    top.appendChild(el);
    if (!m[4] && !VOID.has(m[2].toLowerCase())) stack.push(el);
  }
}
function matches(el, sel) { return sel.split(',').some(s => matchSel(el, s.trim())); }
function matchOne(el, part) {
  if (!el || !el.getAttribute) return false;
  const re = /^([a-z0-9]+)?((?:[#.][\w-]+|\[[^\]]+\]|:not\(\[[^\]]+\]\))*)$/i;
  const m = re.exec(part);
  if (!m) throw new Error('selector not supported: ' + part);
  if (m[1] && el.tagName !== m[1].toUpperCase()) return false;
  const bits = m[2].match(/[#.][\w-]+|\[[^\]]+\]|:not\(\[[^\]]+\]\)/g) || [];
  return bits.every(b => {
    if (b[0] === '#') return el.id === b.slice(1);
    if (b[0] === '.') return el.classList.contains(b.slice(1));
    const not = b.startsWith(':not(');
    const a = /\[([\w-]+)(?:="([^"]*)")?\]/.exec(b);
    const has = a[2] === undefined ? el.getAttribute(a[1]) !== null || (a[1] === 'disabled' && el.disabled)
      : (a[1] === 'disabled' ? el.disabled : el.getAttribute(a[1]) === a[2]);
    return not ? !has : has;
  });
}
function matchSel(el, sel) {
  if (sel.includes(',')) return matches(el, sel);
  const parts = sel.trim().split(/\s+/);
  if (!matchOne(el, parts[parts.length - 1])) return false;
  let n = el.parentElement;
  for (let i = parts.length - 2; i >= 0; i--) {
    while (n && !matchOne(n, parts[i])) n = n.parentElement;
    if (!n) return false;
    n = n.parentElement;
  }
  return true;
}

function makePage(o) {
  o = o || {};
  const P = { now: o.now || Date.UTC(2026, 11, 9, 17, 0, 0), timers: [], seq: 0, store: o.storage || {}, switched: [],
              listeners: { win: [], doc: [] } };
  const doc = { scrolled: [], readyState: 'complete', activeElement: null };
  const E = (tag, attrs, kids) => { const e = new El(doc, tag, attrs); (kids || []).forEach(k => e.appendChild(k)); return e; };
  doc.root = E('html');
  doc.body = E('body');
  doc.root.appendChild(doc.body);
  doc.documentElement = doc.root;
  doc.createElement = (t) => new El(doc, t);
  doc.getElementById = (id) => doc.root.querySelector('#' + id);
  doc.querySelector = (s) => doc.root.querySelector(s);
  doc.querySelectorAll = (s) => doc.root.querySelectorAll(s);
  doc.addEventListener = (t, fn, cap) => P.listeners.doc.push({ t, fn, cap: !!cap });
  doc.fire = (type, target, extra) => fire(type, target, extra);
  const tab = (id, label, key, on) => E('button', { class: 'tab' + (on ? ' active' : ''), id: 'tab-' + id, 'data-help': key }, []);
  const go = E('button', { id: 'go', 'data-help': 'an.run', 'data-off': 'Choose a script first.', disabled: '' });
  const about = E('button', { id: 'phAbout', 'data-help': 'an.script.about' }, [E('span')]);
  about.children[0]._text = 'About the scripts';
  const sel = E('select', { id: 'sel', 'data-step': 'an.script' });
  const help = E('button', { id: 'helpBtn', 'data-help': 'top.help' }, [E('span', { id: 'phDot', hidden: '' })]);
  const refresh = E('button', { 'data-help': 'rc.refresh' });
  const chipx = E('span', { class: 'x', 'data-help': 'rc.chip.x' });
  const row = E('tr', { class: 'run-row', 'data-help': 'none', 'data-step': 'rc.row' });
  const veil = E('div', { class: 'adm-veil', id: 'admModal' }, [E('button', { 'data-help': 'adm.pane.dup' })]);
  doc.body.appendChild(E('header', {}, [E('div', { class: 'hdr-tools' }, [E('button', { id: 'adminBtn', 'data-help': 'top.admin' }), help])]));
  doc.body.appendChild(E('div', { class: 'tabbar' }, [tab('analysis', 'Analysis', 'top.tab.analysis', true), tab('view', 'Recall', 'top.tab.recall'),
    tab('compare', 'Comparisons', 'top.tab.compare'), tab('trends', 'Trends', 'top.tab.trends')]));
  doc.body.appendChild(E('div', { class: 'ph-banner', id: 'phBanner', hidden: '' }));
  doc.body.appendChild(E('div', { class: 'tabview active', id: 'view-analysis' }, [about, sel, go, E('div', { id: 'drop', 'data-help': 'an.browse' })]));
  doc.body.appendChild(E('div', { class: 'tabview', id: 'view-view' }, [refresh, chipx, E('table', {}, [row])]));
  doc.body.appendChild(E('div', { class: 'tabview', id: 'view-compare' }));
  doc.body.appendChild(E('div', { class: 'tabview', id: 'view-trends' }));
  doc.body.appendChild(veil);
  const fab = E('div', { id: 'compareFabGroup', hidden: '' });
  fab.rect = { left: 1180, top: 836, width: 236, height: 40 };
  doc.body.appendChild(fab);
  const data = E('script', { id: 'portalHelpData', type: 'application/json' });
  data._text = JSON.stringify(o.data || DATA);
  doc.body.appendChild(data);
  P.doc = doc;
  P.el = { go, about, sel, help, refresh, chipx, row, veil, fab };
  function fire(type, target, extra) {
    const ev = Object.assign({ type, target, stopped: false, stopPropagation() { this.stopped = true; } }, extra || {});
    for (const l of P.listeners.win) if (l.t === type && l.cap) { l.fn(ev); if (ev.stopped) return ev; }
    for (const l of P.listeners.doc) if (l.t === type && l.cap) { l.fn(ev); if (ev.stopped) return ev; }
    if (target && target.on && target.on[type]) target.on[type](ev);
    if (ev.bubbles === false) return ev;
    for (const l of P.listeners.doc) if (l.t === type && !l.cap) l.fn(ev);
    for (const l of P.listeners.win) if (l.t === type && !l.cap) l.fn(ev);
    return ev;
  }
  P.fire = fire;
  P.over = (el, pt) => fire('pointerover', el, { pointerType: pt || 'mouse', relatedTarget: null });
  P.away = () => fire('pointerover', doc.body, { pointerType: 'mouse' });
  P.advance = (ms) => {
    const end = P.now + ms;
    for (;;) {
      const due = P.timers.filter(t => t.at <= end).sort((a, b) => a.at - b.at || a.seq - b.seq)[0];
      if (!due) break;
      P.now = due.at;
      if (due.every) due.at += due.every; else P.timers.splice(P.timers.indexOf(due), 1);
      due.fn();
    }
    P.now = end;
  };
  class FakeDate extends Date {
    constructor(...a) { if (a.length) super(...a); else super(P.now); }
    static now() { return P.now; }
  }
  const win = {
    document: doc, Date: FakeDate, JSON, Math, Object, Array, String, Number, Boolean, RegExp, Error, Set, Map, Proxy, console,
    innerWidth: 1440, innerHeight: 900,
    localStorage: o.noStorage ? undefined : {
      getItem: (k) => (Object.prototype.hasOwnProperty.call(P.store, k) ? P.store[k] : null),
      setItem: (k, v) => { P.store[k] = String(v); },
      removeItem: (k) => { delete P.store[k]; }
    },
    getComputedStyle: (n) => ({ display: n.hidden || n._none ? 'none' : 'block' }),
    addEventListener: (t, fn, cap) => P.listeners.win.push({ t, fn, cap: !!cap }),
    setTimeout: (fn, ms) => { const t = { id: ++P.seq, seq: P.seq, at: P.now + (ms || 0), fn }; P.timers.push(t); return t.id; },
    clearTimeout: (id) => { const i = P.timers.findIndex(t => t.id === id); if (i >= 0) P.timers.splice(i, 1); },
    setInterval: (fn, ms) => { const t = { id: ++P.seq, seq: P.seq, at: P.now + ms, every: ms, fn }; P.timers.push(t); return t.id; },
    clearInterval: (id) => { const i = P.timers.findIndex(t => t.id === id); if (i >= 0) P.timers.splice(i, 1); },
    scriptDefs: o.scripts || SCRIPTS_DEFS,
    files: [], samples: [], ADM_PANE: 0,
    switchTab: (name) => {
      P.switched.push(name);
      ['analysis', 'view', 'compare', 'trends'].forEach(t => {
        doc.getElementById('tab-' + t).classList.toggle('active', t === name);
        doc.getElementById('view-' + t).classList.toggle('active', t === name);
      });
    }
  };
  win.window = win;
  P.win = win;
  return P;
}
function load(src, o) {
  const P = makePage(o);
  vm.runInNewContext(src + '\nthis.PortalHelp = PortalHelp;', P.win);
  P.H = P.win.PortalHelp;
  P.card = () => P.doc.getElementById('phCard');
  P.helpEl = () => P.doc.getElementById('phHelp');
  P.peek = () => P.H.peek();
  P.ph = (name, arg) => {   // a click on a Help button by its data-ph
    const all = P.doc.root.querySelectorAll('[data-ph="' + name + '"]').filter(e => arg === undefined || e.getAttribute('data-arg') === arg);
    if (!all.length) throw new Error('no data-ph ' + name + ' ' + (arg || ''));
    P.fire('click', all[0]);
  };
  return P;
}

// ── synthetic words ──────────────────────────────────────────────────────────────────────────────────────────────
const w = (label, does, tab, group, extra) => Object.assign({ label, does, tab, group }, extra || {});
const DATA = {
  words: {
    'top.admin': w('Admin', 'Opens the admin functions.', 'top', 'Header', { who: 'Anyone with the admin code' }),
    'top.help': w('Help', 'Opens Help.', 'top', 'Header'),
    'top.tab.analysis': w('Analysis', 'The Analysis tab.', 'top', 'Header'),
    'top.tab.recall': w('Recall', 'The Recall tab.', 'top', 'Header'),
    'top.tab.compare': w('Comparisons', 'The Comparisons tab.', 'top', 'Header'),
    'top.tab.trends': w('Trends', 'The Trends tab.', 'top', 'Header'),
    'top.new.see': w('See what’s new', 'Opens What’s new.', 'top', 'Header'),
    'top.new.dismiss': w('Dismiss', 'Hides the note.', 'top', 'Header'),
    'an.run': w('Run Analysis', 'Sends the files.', 'analysis', 'The form', { off: 'Choose a script and add the files first.', find: 'start go' }),
    'an.script.about': w('About this script', 'Opens Help at the script.', 'analysis', 'The form'),
    'an.browse': w('Drop files here or browse', 'Opens the file picker.', 'analysis', 'The form'),
    'rc.refresh': w('Refresh', 'Reads the runs <again> & more.', 'recall', 'Finding runs'),
    'rc.chip.x': w('Remove this filter', 'Takes the filter off.', 'recall', 'Finding runs', { icon: true }),
    'rc.rd.xlsx': w('Download xlsx — whole sample', 'Downloads a workbook.', 'recall', 'An open run', { where: 'At the top of an open run.', open: 'rc.row' }),
    'rc.gone': w('Gone', 'Never on the page.', 'recall', 'An open run', { where: 'Somewhere else.' }),
    'adm.pane.dup': w('Duplicates', 'Finds duplicates.', 'admin', 'Panes'),
    'help.showme': w('Show me', 'Rings it.', 'help', 'Help'),
    'help.close': w('Close', 'Closes Help.', 'help', 'Help')
  },
  tabs: {
    analysis: { name: 'Analysis', intro: 'Run a script.', groups: ['The form'], guides: ['run'] },
    recall: { name: 'Recall', intro: 'Every run.', groups: ['Finding runs', 'An open run', 'analysis:The form'], guides: ['find'] },
    compare: { name: 'Comparisons', intro: 'Overlay.', groups: [], guides: [] },
    trends: { name: 'Trends', intro: 'Over time.', groups: [], guides: [] },
    admin: { name: 'Admin window', intro: 'Changes.', groups: ['Panes'], guides: [] }
  },
  order: ['analysis', 'recall', 'compare', 'trends', 'admin'],
  guides: {
    run: { title: 'Run an analysis', blurb: 'Choose, add, run.', tab: 'analysis', steps: [
      { say: 'Open the Analysis tab.', key: 'top.tab.analysis', done: 'tab:analysis' },
      { say: 'Choose the script.', key: 'an.script', done: 'value:an.script' },
      { say: 'Add the files.', key: 'an.browse', done: 'files' },
      { say: 'Press Run Analysis.', key: 'an.run' }] },
    find: { title: 'Find a run', blurb: 'Search and open.', tab: 'recall', steps: [
      { say: 'Open the Recall tab.', key: 'top.tab.recall', done: 'tab:view' },
      { say: 'Press Refresh.', key: 'rc.refresh' },
      { say: 'Remove a filter.', key: 'rc.chip.x', click: ['rc.chip.x', 'rc.gone'] }] }
  },
  caps: [{ area: 'Analysis', items: [{ text: 'Run a fuel-cell performance analysis', admin: false, since: '' }] },
         { area: 'Admin window', items: [{ text: 'Merge duplicates', admin: true, since: '2026-12-07' }, { text: 'Rename a sample', admin: true, since: '' }] }],
  scripts: {
    'Full': { family: 'Fuel cell', does: 'Runs every analysis.', files: 'Station files.', stores: 'Key values.',
              values: { sample_name: { why: 'Names the run.', sample: true, blank: 'from the files' }, loading: { why: 'Turns ECSA into m² per gram of Pt.', sample: true },
                        image_format: { why: 'The plots’ file type.', sample: false } } },
    'Durability': { family: 'Fuel cell', does: 'An OCV hold.', files: 'Folders.', stores: 'Hours to death.',
                    values: { sample_name: { why: 'Names the run.', sample: true }, ocv_threshold: { why: 'Death on OCV below this.', sample: false } } }
  },
  notes: [
    { date: '2026-12-08', title: 'Help', show: ['top.help'], quiet: false, admin: false, text: 'Rest the pointer on a button.' },
    { date: '2026-12-07', title: 'Duplicates', show: ['adm.pane.dup'], quiet: true, admin: true, text: 'Admin only.' },
    { date: '2026-12-04', title: 'Steps past z', show: [], quiet: false, admin: false, text: 'Steps za to zz.' },
    { date: '2026-11-04', title: 'A fix', show: ['an.run'], quiet: true, admin: false, text: 'Export fixed.' }
  ]
};
const SCRIPTS_DEFS = {
  'Durability': { name: 'Durability', label: 'Fuel Cell Durability', params: [
    { key: 'sample_name', label: 'Sample Name', type: 'text', default: '' },
    { key: 'ocv_threshold', label: 'OCV Death Threshold (V)', type: 'number', default: 0.7 }] },
  'Full': { name: 'Full', label: 'Fuel Cell Performance Analysis', params: [
    { key: 'sample_name', label: 'Sample Name', type: 'text', default: '' },
    { key: 'image_format', label: 'Image Format', type: 'select', default: 'png', options: [{ value: 'png', label: 'PNG' }, { value: 'svg', label: 'SVG' }] },
    { key: 'loading', label: 'Cathode Pt Loading (mg/cm²)', type: 'number', default: 0.2 }] }
};

// ── the checks ───────────────────────────────────────────────────────────────────────────────────────────────────
function checks(src) {
  let P = load(src);
  const G = P.win;
  // words in one place
  eq('a query’s words: lower case, two letters or more', G.phToks('Pt  loading, a'), ['pt', 'loading']);
  eq('a word counts where a word of the text starts with it', [G.phScore('Cathode Pt Loading', ['pt']), G.phScore('empty', ['pt'])], [1, 0]);
  eq('each word counts once', G.phScore('Run Analysis', ['run', 'analysis', 'zz']), 2);
  const T8 = G.phToday(Date.UTC(2026, 11, 8, 18, 0, 0));
  eq('New for 21 days from the note’s date', [G.phNewKeys(DATA.notes, T8)['top.help'], G.phNewKeys(DATA.notes, T8 + 20)['top.help'],
                                               G.phNewKeys(DATA.notes, T8 + 21)['top.help'], G.phNewKeys(DATA.notes, T8 - 1)['top.help']],
     ['2026-12-08', '2026-12-08', undefined, undefined]);
  eq('a quiet note’s keys read New too', !!G.phNewKeys(DATA.notes, T8)['adm.pane.dup'], true);
  eq('first visit: only the newest loud note is unseen', G.phUnseen(DATA.notes, null).map(n => n.title), ['Help']);
  eq('later: the loud notes not seen; quiet and admin ones never', G.phUnseen(DATA.notes, ['2026-12-08 Help']).map(n => n.title), ['Steps past z']);
  eq('a card goes under its button, inside the window', G.phPlace({ left: 100, top: 100, bottom: 130 }, 336, 140, 1440, 900), { left: 100, top: 138 });
  eq('over it when there’s no room under', G.phPlace({ left: 100, top: 800, bottom: 830 }, 336, 140, 1440, 900), { left: 100, top: 652 });
  eq('kept 12 px inside the right edge', G.phPlace({ left: 1300, top: 100, bottom: 130 }, 336, 140, 1440, 900).left, 1092);
  eq('and the left', G.phPlace({ left: 4, top: 100, bottom: 130 }, 336, 140, 1440, 900).left, 12);
  const card = (k, a, o) => G.phCard(DATA, k, a || {}, Object.assign({ newKeys: {}, whereName: 'Analysis', inAdmin: false }, o || {}));
  eq('a card: name, words, Help for the tab', [card('an.run').name, card('an.run').does, card('an.run').helpFor],
     ['Run Analysis', 'Sends the files.', 'Help for Analysis']);
  eq('why it’s off only while it is off, the page’s reason first',
     [card('an.run').off, card('an.run', { disabled: true }).off, card('an.run', { disabled: true, off: 'Choose a script first.' }).off],
     ['', 'Choose a script and add the files first.', 'Choose a script first.']);
  eq('who: outside the Admin window only', [card('top.admin').who, card('top.admin', {}, { inAdmin: true }).who], ['Anyone with the admin code', '']);
  eq('a note and a name from the element', [card('an.run', { note: 'Stored as X.' }).note, card('an.run', { name: 'Identify Folders' }).name],
     ['Stored as X.', 'Identify Folders']);
  eq('no Help for … on Help’s own buttons', card('help.showme').helpFor, '');
  eq('a key with no words says so', card('an.nothing').does, 'No words yet.');
  eq('New on the card', card('top.help', {}, { newKeys: { 'top.help': '2026-12-08' } }).isNew, true);
  const html = G.phCardHtml(card('rc.refresh'), false);
  eq('the card’s words are escaped', html.includes('Reads the runs &lt;again&gt; &amp; more.'), true);
  eq('the card’s foot: Help for and Stop describing buttons', [html.includes('data-ph="helpfor"'), html.includes('data-ph="stop"')], [true, true]);
  eq('stopped: Descriptions off with Undo', [G.phCardHtml(card('rc.refresh'), true).includes('Descriptions off'),
                                            G.phCardHtml(card('rc.refresh'), true).includes('data-ph="undo"')], [true, true]);
  const groups = G.phGroups(DATA, 'recall');
  eq('This tab’s groups: its own, one borrowed, then the header', groups.map(g => g.name),
     ['Finding runs', 'An open run', 'The form', 'Header and tabs']);
  eq('a borrowed group lists the other tab’s buttons', groups[2].keys, ['an.run', 'an.script.about', 'an.browse']);
  eq('the Admin window has no header group', G.phGroups(DATA, 'admin').map(g => g.name), ['Panes']);
  const types = G.phTypes(DATA, Object.values(SCRIPTS_DEFS));
  eq('analysis types: the menu’s order and names, values split', types.map(t => [t.label, t.sample.length, t.settings.length, t.count]),
     [['Fuel Cell Durability', 1, 1, 2], ['Fuel Cell Performance Analysis', 2, 1, 3]]);
  eq('defaults as the form shows them', types[1].sample.map(v => v.def).concat(types[1].settings.map(v => v.def)), ['from the files', '0.2', 'PNG']);
  eq('a blank default with no words for it', G.phDefault({ default: '' }, {}), 'blank');
  const s1 = G.phSearch(DATA, 'pt loading', Object.values(SCRIPTS_DEFS));
  eq('search: a value finds its script, with what it asks for', s1.scripts.map(s => [s.label, s.match]),
     [['Fuel Cell Performance Analysis', 'Asks for Cathode Pt Loading (mg/cm²): Turns ECSA into m² per gram of Pt.']]);
  const s2 = G.phSearch(DATA, 'run', Object.values(SCRIPTS_DEFS));
  eq('search: buttons by name first, then the guides that start a word with it', [s2.buttons[0], s2.guides], ['an.run', ['run', 'find']]);
  eq('search: the phrases people use', G.phSearch(DATA, 'start', []).buttons, ['an.run']);
  eq('search: notes and capabilities', [G.phSearch(DATA, 'steps', []).notes.map(n => n.title), G.phSearch(DATA, 'merge', []).caps.map(c => c.area)],
     [['Steps past z'], ['Admin window']]);
  eq('search: one letter is no query', G.phSearch(DATA, 'a', []), null);
  const probe = { tab: () => 'analysis', value: (k) => (k === 'an.script' ? 'Full' : ''), files: () => 0, open: () => false, pane: () => -1,
                  count: (css) => (css === '.on' ? 2 : 0) };
  eq('step rules', ['tab:analysis', 'tab:view', 'value:an.script', 'value:an.name', 'files', 'open:x', 'pane:0', 'css:.on:2', 'css:.on:3', 'css:.on', 'nonsense']
    .map(r => G.phStepTrue(r, probe)), [true, false, true, false, false, false, false, true, false, true, false]);
  eq('a guide starts past the steps already true', G.phGuideStart(DATA.guides.run, probe), 2);
  eq('a click moves to the step after the one it does, current or later',
     [G.phGuideClick(DATA.guides.find, 1, ['rc.refresh']), G.phGuideClick(DATA.guides.find, 1, ['rc.chip.x']),
      G.phGuideClick(DATA.guides.find, 1, ['rc.gone']), G.phGuideClick(DATA.guides.find, 2, ['rc.refresh']),
      G.phGuideClick(DATA.guides.find, 0, ['top.tab.recall'])], [2, 3, 3, -1, -1]);

  // the page: parts made, the dot, the banner, About
  eq('starts once the page is there', P.peek().ready, true);
  eq('the card, ring, guide card and Help window are made', ['phCard', 'phHelp'].map(id => !!P.doc.getElementById(id)), [true, true]);
  eq('first visit: the newest note is new: the dot, and the banner', [P.el.help.children[0].hidden, P.doc.getElementById('phBanner').hidden], [false, false]);
  eq('the banner says when and what', P.doc.getElementById('phBanner').textContent.includes('Updated December 8: Help.'), true);
  eq('first visit stores the others as seen', JSON.parse(P.store['portal-help-seen']).sort(),
     ['2026-11-04 A fix', '2026-12-04 Steps past z', '2026-12-07 Duplicates'].sort());
  eq('About reads About the scripts with no script chosen', P.el.about.children[0].textContent, 'About the scripts');
  P.el.sel.value = 'Full';
  P.fire('change', P.el.sel, { bubbles: false });
  eq('and About this script once one is, chosen by code too (a change that doesn’t bubble)', P.el.about.children[0].textContent, 'About this script');

  // the card's timing
  P.over(P.el.refresh);
  P.advance(440);
  eq('no card before 0.45 s', P.card().hidden, true);
  P.advance(20);
  eq('the card at 0.45 s: its words', [P.card().hidden, P.peek().tip && P.peek().tip.key], [false, 'rc.refresh']);
  P.over(P.el.go);
  P.advance(80);
  eq('another button with a card up: not before 0.09 s', P.peek().tip.key, 'rc.refresh');
  P.advance(15);
  eq('its card at 0.09 s', P.peek().tip.key, 'an.run');
  eq('a disabled button’s card says why it’s off', P.card().textContent.includes('Choose a script first.'), true);
  P.away();
  P.advance(100);
  P.over(P.card().children[0]);
  P.advance(400);
  eq('the pointer moving on to the card keeps it', P.peek().tip.key, 'an.run');
  P.over(P.el.refresh);
  P.advance(50);
  P.over(P.card().children[0]);
  P.advance(300);
  eq('crossing another button on the way to the card: the card stays as it is', P.peek().tip.key, 'an.run');
  P.over(P.el.refresh);
  P.advance(50);
  P.over(P.el.go);
  P.advance(300);
  eq('back on its own button: the card stays as it is', P.peek().tip.key, 'an.run');
  P.away();
  P.advance(170);
  eq('gone 0.18 s after the pointer leaves: not before', P.card().hidden, false);
  P.advance(15);
  eq('gone at 0.18 s', [P.card().hidden, P.peek().tip], [true, null]);
  eq('no timers left once the card is gone', P.peek().timers, []);
  P.over(P.el.refresh); P.advance(460);
  P.fire('pointerdown', P.el.refresh);
  eq('pressing a button closes its card', P.card().hidden, true);
  P.over(P.el.row); P.advance(900);
  eq('none: a run’s row gets no card', P.card().hidden, true);
  P.over(P.el.refresh, 'touch'); P.advance(900);
  eq('a touch gets no card', P.card().hidden, true);
  P.over(P.el.refresh); P.advance(460);
  let ev = P.fire('keydown', P.doc.body, { key: 'Escape' });
  eq('Escape closes the card, and goes no further', [P.card().hidden, ev.stopped], [true, true]);
  P.el.refresh.focusVisible = true;
  P.fire('focusin', P.el.refresh);
  P.advance(340);
  eq('keyboard focus: not before 0.35 s', P.card().hidden, true);
  P.advance(15);
  eq('keyboard focus: the card at 0.35 s', P.card().hidden, false);
  P.fire('focusout', P.el.refresh); P.advance(200);
  P.el.refresh.focusVisible = false;
  P.fire('focusin', P.el.refresh); P.advance(900);
  eq('a click’s focus: no card', P.card().hidden, true);
  P.over(P.el.about); P.advance(460);
  eq('who and Help for … on the header’s Admin', (P.over(P.doc.getElementById('adminBtn')), P.advance(100), P.card().textContent.includes('Anyone with the admin code')), true);
  P.away(); P.advance(200);

  // Stop describing buttons, Undo, and off
  P.over(P.el.refresh); P.advance(460);
  const top0 = P.card().style.top;
  P.ph('stop');
  eq('Stop describing buttons: the card says so', [P.card().textContent.includes('Descriptions off'), P.peek().stopped], [true, true]);
  eq('in the same box, so the pointer stays on it for Undo', [P.card().style.top, P.card().style.minHeight], [top0, '140px']);
  P.ph('undo');
  eq('Undo: the card as it was', [P.card().textContent.includes('Reads the runs'), P.peek().stopped, P.peek().off], [true, false, false]);
  P.ph('stop');
  P.away(); P.advance(200);
  eq('Stop, then away: off, kept in this browser', [P.peek().off, P.store['portal-help-cards']], [true, 'off']);
  P.over(P.el.refresh); P.advance(2000);
  eq('off: a button with words on it shows nothing', P.card().hidden, true);
  P.over(P.el.chipx); P.advance(690);
  eq('off: an icon’s name, not before 0.7 s', P.card().hidden, true);
  P.advance(15);
  eq('off: an icon’s name at 0.7 s, in a small card', [P.card().hidden, P.card().className, P.card().textContent], [false, 'ph-card mini', 'Remove this filter']);
  P.away(); P.advance(200);
  let Q = load(src, { storage: { 'portal-help-cards': 'off' } });
  eq('off, read back on the next visit', Q.peek().off, true);
  Q.H.open();
  eq('Help says they’re off, with Turn on', Q.helpEl().querySelector('.ph-body').textContent.includes('Button descriptions are off'), true);
  Q.ph('turnon');
  eq('Turn on: on, and nothing kept', [Q.peek().off, Q.store['portal-help-cards']], [false, undefined]);
  Q.ph('switch');
  eq('the switch turns them off', [Q.peek().off, Q.store['portal-help-cards'], Q.helpEl().querySelector('.ph-switch').getAttribute('aria-checked')], [true, 'off', 'false']);
  Q = load(src, { noStorage: true });
  Q.over(Q.el.refresh); Q.advance(460);
  eq('no storage: cards still work', Q.card().hidden, false);
  Q.ph('dismiss');
  eq('no storage: Dismiss holds for the visit', Q.doc.getElementById('phBanner').hidden, true);
  Q.ph('helpfor');
  Q.ph('sec', 'new');
  eq('no storage: What’s new clears the dot for the visit', Q.el.help.children[0].hidden, true);

  // Help
  P = load(src);
  P.H.open();
  const body = () => P.helpEl().querySelector('.ph-body').textContent;
  eq('Help opens on the tab you’re on', [P.helpEl().classList.contains('show'), P.peek().help.sec, P.peek().help.pill], [true, 'tab', 'analysis']);
  eq('This tab: its title, intro, guides, buttons and the header', ['Run a script.', 'Run an analysis', 'Run Analysis', 'Header and tabs', 'Analysis types']
    .map(t => body().includes(t)), [true, true, true, true, true]);
  eq('the window says where it is', P.helpEl().querySelector('.ph-on').textContent, 'on Analysis');
  eq('the analysis types open on the form’s script, else the first', P.peek().help.script, 'Durability');
  P.ph('script', 'Full');
  eq('picking a type shows its values', [P.peek().help.script, body().includes('Turns ECSA into m² per gram of Pt.'), body().includes('Cathode Pt Loading')], ['Full', true, true]);
  P.ph('close');
  P.el.sel.value = 'Durability';
  P.H.open();
  eq('Help opens again on the form’s script, not the one picked before', P.peek().help.script, 'Durability');
  P.ph('pill', 'recall');
  eq('a tab’s pill: its words', [body().includes('Every run.'), body().includes('Refresh'), body().includes('Analysis types')], [true, true, false]);
  const rowOf = (k) => P.helpEl().querySelectorAll('[data-row="' + k + '"]')[0];
  eq('Show me where the button can be shown', !!rowOf('rc.refresh').querySelector('[data-ph="show"]'), true);
  eq('where, for a button that only shows once something is open', [!!rowOf('rc.gone').querySelector('[data-ph="show"]'), rowOf('rc.gone').textContent.includes('Somewhere else.')], [false, true]);
  eq('Show me when what opens it is there', !!rowOf('rc.rd.xlsx').querySelector('[data-ph="show"]'), true);
  P.ph('show', 'rc.refresh');
  eq('Show me closes Help', P.helpEl().classList.contains('show'), false);
  P.advance(400);
  eq('Show me goes to its tab, scrolls to it and rings it', [P.switched, P.doc.scrolled, P.peek().ring], [['view'], ['rc.refresh'], true]);
  P.advance(3700);
  eq('the ring goes after 3.6 s', P.peek().ring, false);
  P.H.open();
  eq('Help opens on Recall now', P.peek().help.pill, 'recall');
  P.ph('close');
  P.win.switchTab('analysis');
  P.switched.length = 0;
  let opened = 0;
  P.el.row.on = { click: () => { opened++; P.doc.getElementById('view-view').appendChild(new El(P.doc, 'button', { 'data-help': 'rc.rd.xlsx' })); } };
  P.H.open();
  P.ph('pill', 'recall');
  P.ph('show', 'rc.rd.xlsx');
  P.advance(1200);
  eq('Show me through what opens it: its tab, the row pressed once, the button ringed', [P.switched, opened, P.peek().ring], [['view'], 1, true]);
  P.advance(3700);
  P.H.open();
  P.ph('sec', 'caps');
  eq('capabilities: everything, with counts', [body().includes('Merge duplicates'), P.helpEl().textContent.includes('Everything · 3'), P.helpEl().textContent.includes('Without the admin code · 1')], [true, true, true]);
  P.ph('caps', 'open');
  eq('without the admin code', [body().includes('Merge duplicates'), body().includes('Run a fuel-cell')], [false, true]);
  eq('since when, short', (P.ph('caps', 'all'), body().includes('Dec 7')), true);
  const secBtn = P.helpEl().querySelectorAll('[data-ph="sec"]').find(e => e.getAttribute('data-arg') === 'guides');
  secBtn.focus();
  P.fire('click', secBtn);
  const now = P.doc.activeElement;
  eq('choosing a section keeps the keyboard on it', [now !== secBtn, now && now.getAttribute('data-arg'), P.helpEl().contains(now)], [true, 'guides', true]);
  eq('Guides: every tab’s', [body().includes('Run an analysis'), body().includes('Find a run')], [true, true]);
  P.ph('sec', 'new');
  eq('What’s new: the notes, the unseen one marked', [body().includes('Steps past z'), P.helpEl().querySelectorAll('.ph-ndot').length], [true, 1]);
  eq('seen: the dot and the banner go', [P.el.help.children[0].hidden, P.doc.getElementById('phBanner').hidden], [true, true]);
  eq('an admin note carries its tag', body().includes('Admin'), true);
  const q = P.helpEl().querySelector('.ph-q');
  q.value = 'pt loading';
  q.on.input({ target: q });
  eq('search: the analysis type that asks for it', [body().includes('Asks for Cathode Pt Loading'), P.helpEl().querySelectorAll('.ph-sec.on').length], [true, 0]);
  P.ph('showtype', 'Full');
  eq('Show on a type: This tab on Analysis at that type', [P.peek().help.sec, P.peek().help.pill, P.peek().help.script, P.peek().help.q], ['tab', 'analysis', 'Full', '']);
  q.value = 'zzzz qqqq';
  q.on.input({ target: q });
  eq('search: nothing matches', body().includes('Nothing matches'), true);
  ev = P.fire('keydown', P.doc.body, { key: 'Escape' });
  eq('Escape closes Help', [P.helpEl().classList.contains('show'), ev.stopped], [false, true]);
  P.el.sel.value = 'Full';
  P.H.about();
  eq('About this script: Help at Analysis’s types, on the form’s script', [P.peek().help.pill, P.peek().help.script], ['analysis', 'Full']);
  P.ph('close');
  P.over(P.el.go); P.advance(460);
  P.ph('helpfor');
  eq('Help for …: opens Help on the tab you’re on', [P.helpEl().classList.contains('show'), P.peek().help.pill, P.card().hidden], [true, 'recall', true]);
  P.ph('close');
  P.el.veil.classList.add('show');
  P.H.open();
  eq('with the Admin window open, Help opens on it', P.peek().help.pill, 'admin');
  P.ph('close');
  P.el.veil.classList.remove('show');
  P.fire('click', P.helpEl());

  // the banner on its own
  P = load(src);
  P.ph('dismiss');
  eq('Dismiss: the banner goes, the dot stays', [P.doc.getElementById('phBanner').hidden, P.el.help.children[0].hidden], [true, false]);
  eq('kept: the banner stays gone', load(src, { storage: P.store }).doc.getElementById('phBanner').hidden, true);
  P = load(src);
  P.ph('seenew');
  eq('See what’s new: Help at What’s new, all seen', [P.peek().help.sec, P.el.help.children[0].hidden], ['new', true]);

  // guides
  P = load(src);
  P.H.open();
  P.ph('start', 'run');
  eq('Start: Help closes, the guide card shows past the steps already true', [P.helpEl().classList.contains('show'), P.peek().guide.i,
     P.doc.root.querySelector('.ph-guide').hidden], [false, 1, false]);
  eq('the card says it works on real data, and the step', [P.doc.root.querySelector('.ph-guide').textContent.includes('real data'),
     P.doc.root.querySelector('.ph-guide').textContent.includes('Step 2 of 4')], [true, true]);
  eq('kept in this browser', JSON.parse(P.store['portal-help-guide']).id, 'run');
  eq('the guide card at the bottom right', P.doc.root.querySelector('.ph-guide').style.bottom, '24px');
  P.el.fab.hidden = false;
  P.advance(450);
  eq('lifted over Compare Selected while it shows', P.doc.root.querySelector('.ph-guide').style.bottom, '76px');
  P.el.fab.hidden = true;
  P.el.sel.value = 'Full';
  P.advance(450);
  eq('a step ticks when it happens', P.peek().guide.i, 2);
  P.win.files.push({});
  P.fire('change', P.el.sel);
  P.advance(450);
  eq('and the next', P.peek().guide.i, 3);
  eq('a disabled step says why', P.doc.root.querySelector('.ph-guide').textContent.includes('Choose a script first.'), true);
  P.fire('click', P.el.go);
  P.advance(100);
  eq('a click on the step’s button ticks it: done', [P.peek().guide.i, P.doc.root.querySelector('.ph-guide').textContent.includes('Done')], [4, true]);
  eq('done: nothing kept, no timers left', [P.store['portal-help-guide'], P.peek().timers], [undefined, []]);
  P.ph('end');
  eq('Close: the card goes', [P.peek().guide, P.doc.root.querySelector('.ph-guide').hidden], [null, true]);
  P = load(src);
  P.H.open(); P.ph('sec', 'guides'); P.ph('start', 'find');
  eq('a guide on another tab starts at its first step', P.peek().guide.i, 0);
  P.fire('click', P.el.chipx); P.advance(100);
  eq('a click on a later step’s button moves on past it', P.peek().guide.i, 3);
  P = load(src);
  P.H.open(); P.ph('sec', 'guides'); P.ph('start', 'find');
  P.ph('skip');
  eq('Skip step', P.peek().guide.i, 1);
  const kept = Object.assign({}, P.store);
  P.now += 3600000;
  const R = load(src, { storage: kept, now: P.now });
  eq('a guide under way comes back on the next visit', R.peek().guide && [R.peek().guide.id, R.peek().guide.i], ['find', 1]);
  const late = load(src, { storage: Object.assign({}, kept), now: P.now + 86400000 });
  eq('but not after a day', [late.peek().guide, late.store['portal-help-guide']], [null, undefined]);
  P.ph('end');
  eq('End guide: no timers left', P.peek().timers, []);

  // without words (a page served with no help data): nothing breaks, nothing shows
  const N = load(src, { data: null });
  N.doc.getElementById('portalHelpData')._text = 'null';
  const N2 = (() => { const p = makePage({}); p.doc.getElementById('portalHelpData')._text = 'null'; vm.runInNewContext(src + '\nthis.PortalHelp = PortalHelp;', p.win); return p; })();
  N2.fire('pointerover', N2.el.refresh, { pointerType: 'mouse' }); N2.advance(900);
  eq('no words: not ready, no card, no Help', [N2.win.PortalHelp.peek().ready, N2.doc.getElementById('phCard')], [false, null]);
}

// ── the real words through the module ────────────────────────────────────────────────────────────────────────────
function realData() {
  const dir = path.join(ROOT, 'app', 'help');
  const read = (n) => JSON.parse(fs.readFileSync(path.join(dir, n + '.json'), 'utf8'));
  const D = { words: {}, tabs: {}, order: ['analysis', 'recall', 'compare', 'trends', 'admin'], guides: {}, caps: [], scripts: {}, notes: [] };
  const shared = read('shared');
  const TAB = { top: 'top', help: 'help', ui: 'ui', an: 'analysis', rc: 'recall', cmp: 'compare', tr: 'trends', adm: 'admin' };
  Object.entries(shared.words).forEach(([k, v]) => { D.words[k] = Object.assign({}, v, { tab: TAB[k.split('.')[0]] }); });
  [['analysis', 'analysis'], ['recall', 'recall'], ['compare', 'comparisons'], ['trends', 'trends'], ['admin', 'admin']].forEach(([t, f]) => {
    const b = read(f);
    Object.entries(b.words).forEach(([k, v]) => { D.words[k] = Object.assign({}, v, { tab: t }); });
    D.tabs[t] = { name: b.tab.name, intro: b.tab.intro, groups: b.tab.groups, guides: b.tab.guides || [] };
    Object.entries(b.guides || {}).forEach(([g, v]) => { D.guides[g] = Object.assign({}, v, { tab: t }); });
    if ((b.caps || []).length) D.caps.push({ area: b.tab.name, items: b.caps.map(c => ({ text: c.text, admin: !!c.admin, since: c.since || '', key: c.key || '' })) });
    Object.assign(D.scripts, b.scripts || {});
  });
  const rel = fs.readFileSync(path.join(ROOT, 'RELEASES.md'), 'utf8');
  rel.split(/^## /m).slice(1).forEach(block => {
    const [head, ...rest] = block.split('\n');
    const m = /^(\d{4}-\d{2}-\d{2}) · (.+)$/.exec(head.trim());
    const n = { date: m[1], title: m[2], show: [], quiet: false, admin: false, text: '' };
    const text = [];
    rest.forEach(l => { const t = l.trim(); if (t.startsWith('show:')) n.show = t.slice(5).split(',').map(x => x.trim()).filter(Boolean);
      else if (t === 'quiet: yes') n.quiet = true; else if (t === 'admin: yes') n.admin = n.quiet = true; else if (t) text.push(t); });
    n.text = text.join(' ');
    D.notes.push(n);
  });
  return D;
}
function real(src) {
  const D = realData();
  const menu = {};
  ['FC Durability', 'Fuel Cell Full Analysis', 'Electrolyzer Pol Curve', 'Electrolyzer Durability'].forEach(n => {
    menu[n] = { name: n, label: n, params: Object.keys(D.scripts[n].values).map(k => ({ key: k, label: k, type: 'number', default: 1 })) };
  });
  const P = load(src, { data: D, scripts: menu });
  eq('the real words load', P.peek().ready, true);
  D.order.forEach(t => {
    P.H.open(); P.ph('pill', t);
    const text = P.helpEl().querySelector('.ph-body').textContent;
    eq('This tab on ' + t + ': its intro and a button’s words', [text.includes(D.tabs[t].intro), text.includes(D.words[Object.keys(D.words).find(k => D.words[k].tab === t)].does)], [true, true]);
    P.ph('close');
  });
  P.H.open();
  const q = P.helpEl().querySelector('.ph-q');
  q.value = 'pt loading'; q.on.input({ target: q });
  // Every script asks for a Pt loading since the cell build (December 21): the electrolyzer forms' cathode's too.
  eq('real words: “pt loading” finds the scripts that ask for it, not the empty words',
     P.win.phSearch(D, 'pt loading', Object.values(menu)).scripts.map(s => s.name).sort(),
     ['Electrolyzer Durability', 'Electrolyzer Pol Curve', 'FC Durability', 'Fuel Cell Full Analysis']);
  eq('real words: every guide starts', Object.keys(D.guides).every(g => { P.H.open(); P.ph('sec', 'guides'); P.ph('start', g); const ok = P.peek().guide && P.peek().guide.id === g; P.ph('end'); return ok; }), true);
  eq('real words: 42 capabilities, 33 without the admin code', [D.caps.reduce((n, a) => n + a.items.length, 0), D.caps.reduce((n, a) => n + a.items.filter(c => !c.admin).length, 0)], [42, 33]);
}

// ── the page around Help, in its source ──────────────────────────────────────────────────────────────────────────
function hooks(page) {
  const has = (s) => page.includes(s);
  eq('the module is on the page, once', (page.match(/const PortalHelp = \(function/g) || []).length, 1);
  eq('its words’ slot, filled by the server', has('<script id="portalHelpData" type="application/json">null</script>'), true);
  eq('Help in the header beside Admin', /id="adminBtn"[\s\S]{0,400}id="helpBtn" data-help="top\.help" onclick="PortalHelp\.open\(\)"/.test(page), true);
  eq('the dot on Help', has('<span class="ph-dot" id="phDot"'), true);
  eq('the banner under the tabs', /<div class="tabbar">[\s\S]{0,700}<\/div>\n  <div class="ph-banner" id="phBanner"/.test(page), true);
  eq('About this script beside Script', /<label class="field-label" for="sel">Script<\/label>\s*<button type="button" class="ph-about" id="phAbout" data-help="an\.script\.about" onclick="PortalHelp\.about\(\)">/.test(page), true);
  eq('Run Analysis says why it’s off', has("document.getElementById('go').dataset.off = submitting"), true);
  eq('Compare Historical says why it’s off', has('go.dataset.off = _viewCompareSel.size < 2'), true);
  eq('Create curve says why it’s off', has('add.dataset.off = data && data.error'), true);
  eq('the Admin window’s Apply carries its pane’s key', has("apply.dataset.help = ['adm.apply.dup', 'adm.apply.rename'"), true);
  eq('Identify Folders has its own key', has("btn.dataset.help = isSeq && uploadMode === 'folder' ? 'an.identify.folders' : 'an.identify';"), true);
  eq('the module starts before the page’s markup', page.indexOf('PortalHelp.start();') < page.indexOf('<div class="shell">'), true);
  eq('Help is not counted, and sends nothing', [/PortalUsage|fetch\(|XMLHttpRequest|sendBeacon/.test(SRC)], [false]);
  eq('the gallery still reads the plot buttons’ onclick', has("btn.getAttribute('onclick')") && has('data-help="an.plot.open" onclick="openLightbox('), true);
}

// ── small breaks of the module that these checks must catch ─────────────────────────────────────────────────────
const MUTANTS = [
  ['a card slower', "later('show', off ? 700 : (tip ? 90 : 450)", "later('show', off ? 700 : (tip ? 90 : 500)"],
  ['between buttons slower', "later('show', off ? 700 : (tip ? 90 : 450)", "later('show', off ? 700 : (tip ? 150 : 450)"],
  ['an icon’s name sooner', "later('show', off ? 700 : (tip ? 90 : 450)", "later('show', off ? 600 : (tip ? 90 : 450)"],
  ['the card lingers', "if (tip) later('hide', 180, hideTip);\n  }\n  function over", "if (tip) later('hide', 400, hideTip);\n  }\n  function over"],
  ['keyboard slower', "later('show', 350, () => showTip(key, el));", "later('show', 500, () => showTip(key, el));"],
  ['a click’s focus shows a card', "if (!kb || (off && !icon(key))) return;", "if (off && !icon(key)) return;"],
  ['touch gets cards', "if (!ready || (e.pointerType && e.pointerType !== 'mouse' && e.pointerType !== 'pen')) return;", "if (!ready) return;"],
  ['none gets a card', "if (!h.key || h.key === 'none') { leaveSoon(); return; }", "if (!h.key) { leaveSoon(); return; }"],
  ['the card doesn’t keep itself', "if (h.key === '#card') { clearT('hide'); clearT('show'); want = null; return; }", "if (h.key === '#card') { return; }"],
  ['pressing keeps the card', "    if (tip) hideTip();\n  }\n  function focusIn", "  }\n  function focusIn"],
  ['Escape passes on', "if (tip || T.show) { clearT('show'); want = null; hideTip(); e.stopPropagation(); return; }", "if (tip || T.show) { clearT('show'); want = null; hideTip(); return; }"],
  ['off for every button', "if (off && !icon(h.key)) {", "if (false) {"],
  ['Stop not kept', "if (stopped) { stopped = false; off = true; store(K_CARDS, 'off'); }", "if (stopped) { stopped = false; off = true; }"],
  ['the setting not read back', "off = read(K_CARDS) === 'off';", "off = false;"],
  ['off when enabled too', "off: a.disabled ? (a.off || w.off || '') : '',", "off: a.off || w.off || '',"],
  ['words before the page’s reason', "off: a.disabled ? (a.off || w.off || '') : '',", "off: a.disabled ? (w.off || a.off || '') : '',"],
  ['who in the Admin window', "who: !o.inAdmin && w.who ? w.who : '',", "who: w.who || '',"],
  ['words unescaped', "c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;', \"'\": '&#39;' })[c]);", "c => c);"],
  ['search matches inside words', "toks.forEach(x => { if (t.indexOf(' ' + x) >= 0) n++; });", "toks.forEach(x => { if (t.indexOf(x) >= 0) n++; });"],
  ['New for 30 days', "if (d == null || today < d || today - d >= 21) return;", "if (d == null || today < d || today - d >= 30) return;"],
  ['quiet notes light the dot', "const loud = (notes || []).filter(n => !n.quiet && !n.admin);", "const loud = (notes || []).filter(n => !n.admin);"],
  ['a first visit lights every note', "if (seen == null) return loud.slice(0, 1);", "if (seen == null) return loud;"],
  ['the card under its button regardless', "const top = (below >= h + 12 || below >= above) ? r.bottom + 8 : r.top - 8 - h;", "const top = r.bottom + 8;"],
  ['the card past the right edge', "const left = Math.max(12, Math.min(r.left, vw - w - 12));", "const left = Math.max(12, r.left);"],
  ['no header in This tab', "}).concat(tab === 'admin' ? [] : [{ name: 'Header and tabs'", "}).concat(true ? [] : [{ name: 'Header and tabs'"],
  ['borrowed groups not read', "const i = g.indexOf(':'), src = i > 0 ? g.slice(0, i) : tab, name = i > 0 ? g.slice(i + 1) : g;", "const src = tab, name = g;"],
  ['values not split', "(v.sample ? sample : settings).push(", "(settings).push("],
  ['blank defaults as blank', "if (d === '' || d == null) return (v && v.blank) || 'blank';", "if (d === '' || d == null) return 'blank';"],
  ['Show me on what can’t be shown', "const can = canShow(k);", "const can = true;"],
  ['Show me stays on its tab', "if (tab && typeof switchTab === 'function') switchTab(tab);", ""],
  ['the ring never goes', "if (ms) later('ring', ms, () => { ring = null; placeRing(); });", ""],
  ['Help opens where it was', "pill: o.pill || w,", "pill: o.pill || H.pill,"],
  ['Help ignores the form’s script', "script: o.script || formScript() });", "script: o.script || H.script || formScript() });"],
  ['What’s new not marked seen', "    if (H.sec === 'new') markSeen();\n    render();", "    render();"],
  ['Dismiss not kept', "if (u[0]) store(K_BANNER, phNoteId(u[0]));", ""],
  ['capabilities unfiltered', "const items = a.items.filter(c => all || !c.admin);", "const items = a.items;"],
  ['a guide starts at step 1', "guide = { id: id, i: phGuideStart(g, probe), at: now() };", "guide = { id: id, i: 0, at: now() };"],
  ['later steps don’t count', "for (let j = i; j < g.steps.length; j++) {", "for (let j = i; j < i + 1; j++) {"],
  ['a guide not kept', "function saveGuide() { store(K_GUIDE, guide ? JSON.stringify(guide) : null); }", "function saveGuide() {}"],
  ['a guide kept for ever', "if (g && D.guides[g.id] && now() - g.at < PH_DAY)", "if (g && D.guides[g.id])"],
  ['a done guide keeps ticking', "if (guide.i >= g.steps.length) { clearInterval(T.guide); T.guide = 0; store(K_GUIDE, null); } else saveGuide();", "saveGuide();"],
  ['the step’s reason not said', "const why = el && disabledEl(el) ?", "const why = false ?"],
  ['About not following the script', "if (t) t.textContent = s && s.value ? 'About this script' : 'About the scripts';", ""],
  ['state rules unread', "if (kind === 'value') return !!probe.value(arg);", "if (kind === 'value') return false;"],
  ['crossing a button on the way to the card moves it', "if (h.key === '#card') { clearT('hide'); clearT('show'); want = null; return; }", "if (h.key === '#card') { clearT('hide'); return; }"],
  ['back on its button, another card comes', "if (tip && tip.el === h.el) { clearT('hide'); clearT('show'); want = null; return; }", "if (tip && tip.el === h.el) { clearT('hide'); return; }"],
  ['Stop redraws in a smaller box', "card.style.minHeight = h + 'px';", ""],
  ['Show me ignores what opens it', "const first = can(k) || (w.open ? can(w.open) : null);", "const first = can(k);"],
  ['Show me doesn’t wait for it', "if (++tries < 30) later('showme', 150, go);", ""],
  ['focus lost on a redraw', "if (again) { try { again.focus(); } catch (e) { /* as it is */ } }", ""],
  ['a change by code not heard', "if (guide) later('geval', 120, evalGuide); }, true);", "if (guide) later('geval', 120, evalGuide); });"],
  ['nothing kept without storage', "catch (e) { return Object.prototype.hasOwnProperty.call(MEM, k) ? MEM[k] : null; }", "catch (e) { return null; }"],
  ['the guide card over the compare buttons', "guideEl.style.bottom = lift + 'px';", ""],
  ['css counts ignored', "return probe.count(j > 0 && /^\\d+$/.test(arg.slice(j + 1)) ? arg.slice(0, j) : arg) >= n;", "return probe.count(arg) >= 1;"]
];

if (!SRC) { console.log('  FAIL the Help module is not on the page'); process.exit(1); }
checks(SRC);
real(SRC);
hooks(PAGE);
for (const [label, a, b] of MUTANTS) {
  const n = SRC.split(a).length - 1;
  if (n !== 1) { eq('mutant anchor found once: ' + label, n, 1); continue; }
  quiet = true; failed = false;
  try { checks(SRC.replace(a, b)); } catch (e) { failed = true; }
  quiet = false;
  eq('mutant caught: ' + label, failed, true);
}
console.log(`${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
