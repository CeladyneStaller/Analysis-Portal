/* A small fake page for the page's offline harnesses (test_page_help.js, test_page_build_form.js, test_page_build_filter.js,
   test_page_details.js, test_page_grouping.js, test_page_loading.js): elements made from markup, with the attributes, classes, data, text and
   selectors the page's code uses of them. Not a browser: nothing is laid out, and a click runs no onclick. */
const plainText = s => s.replace(/&(amp|lt|gt|quot|#39);/g, (x, e) => ({ amp: '&', lt: '<', gt: '>', quot: '"', '#39': "'" })[e]);
const VOID = new Set(['input', 'br', 'img', 'meta', 'link', 'hr']);
class El {
  constructor(doc, tag, attrs) {
    this.ownerDocument = doc; this.tagName = tag.toUpperCase(); this.attrs = Object.assign({}, attrs || {});
    this.children = []; this.parentElement = null; this.style = {}; this.hidden = 'hidden' in this.attrs;
    this._text = ''; this._runs = []; this.value = this.attrs.value || ''; this.disabled = 'disabled' in this.attrs; this.checked = 'checked' in this.attrs;
    Object.defineProperty(this.style, 'setProperty', { value: (k, v) => { this.style[k] = v; } });
    Object.defineProperty(this.style, 'removeProperty', { value: k => { delete this.style[k]; } });
    this.rect = { left: 100, top: 100, width: 80, height: 30 }; this.scrollTop = 0; this.offsetTop = 0;
    const self = this;
    this.classList = {
      contains: (c) => split(self.attrs.class || '').includes(c),
      add: (...cs) => cs.forEach(c => { if (!self.classList.contains(c)) self.attrs.class = ((self.attrs.class || '') + ' ' + c).trim(); }),
      remove: (...cs) => { self.attrs.class = split(self.attrs.class || '').filter(x => x && !cs.includes(x)).join(' '); },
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
  appendChild(c) { return this.insertBefore(c, null); }
  insertBefore(c, at) {
    c.remove();
    c.parentElement = this;
    this.children.splice(at ? this.children.indexOf(at) : this.children.length, 0, c);
    return c;
  }
  cloneNode(deep) {
    const e = new El(this.ownerDocument, this.tagName.toLowerCase(), this.attrs);
    e._text = this._text; e._runs = this._runs.slice();
    if (deep) this.children.forEach(c => e.appendChild(c.cloneNode(true)));
    return e;
  }
  remove() { const p = this.parentElement; if (p) { p.children.splice(p.children.indexOf(this), 1); this.parentElement = null; } }
  get nextElementSibling() { const p = this.parentElement; return (p && p.children[p.children.indexOf(this) + 1]) || null; }
  get firstChild() { return this.children[0] || null; }
  get type() { return this.attrs.type || (this.tagName === 'INPUT' ? 'text' : ''); }
  contains(o) { for (let n = o; n; n = n.parentElement) if (n === this) return true; return false; }
  get isConnected() { let n = this; while (n.parentElement) n = n.parentElement; return n === this.ownerDocument.root; }
  // Its own text (_runs: each piece, by the child it stands before) and its children's, in the markup's order.
  get textContent() {
    const own = this._runs.map(r => r[1]).join('') === this._text ? this._runs : [[0, this._text]], n = this.children.length;
    const at = i => own.filter(r => (i < n ? r[0] === i : r[0] >= n)).map(r => r[1]).join('');
    return this.children.map((c, i) => at(i) + c.textContent).join('') + at(n);
  }
  set textContent(v) { this.empty(); this._text = String(v); }
  get innerText() { return this.textContent; }
  get innerHTML() { return this._html || ''; }
  set innerHTML(h) { this._html = h; this.empty(); this._text = ''; parseInto(this, h); }
  // What was in it goes, and the focus with it to the page, as in a browser.
  empty() {
    const doc = this.ownerDocument, on = doc.activeElement;
    if (on && on !== this && this.contains(on)) doc.activeElement = doc.body || null;
    this.children.forEach(c => { c.parentElement = null; });
    this.children = []; this._runs = [];
  }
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
  querySelector(sel) {
    for (const c of this.children) { const at = matchSel(c, sel) ? c : c.querySelector(sel); if (at) return at; }
    return null;
  }
  scrollIntoView() { this.ownerDocument.scrolled.push(this.getAttribute('data-help') || this.id); }
  // `scrolledTo`: what the last focus scrolled to, as a browser does unless told not to.
  focus(o) { this.ownerDocument.activeElement = this; this.ownerDocument.scrolledTo = o && o.preventScroll ? null : this; }
  click() { this.ownerDocument.fire('click', this); }
  select() { this.setSelectionRange(0, String(this.value).length); }
  setSelectionRange(from, to) { this.selectionStart = from; this.selectionEnd = to; }
  addEventListener(t, fn) {
    this.on = this.on || {};
    const was = this.on[t];
    this.on[t] = was ? (e) => { was(e); fn(e); } : fn;
  }
}
function parseInto(parent, html) {
  const doc = parent.ownerDocument;
  const stack = [parent];
  const re = /<(\/?)([a-zA-Z][a-zA-Z0-9]*)((?:\s+[^\s=>\/]+(?:="[^"]*")?)*)\s*(\/?)>|([^<]+)/g;
  let m;
  while ((m = re.exec(html))) {
    const top = stack[stack.length - 1];
    if (m[5]) { top._text += plainText(m[5]); top._runs.push([top.children.length, plainText(m[5])]); continue; }
    if (m[1]) { const i = stack.map(x => x.tagName).lastIndexOf(m[2].toUpperCase()); if (i > 0) stack.length = i; continue; }
    const attrs = {};
    m[3].replace(/([^\s=]+)(?:="([^"]*)")?/g, (x, k, v) => { attrs[k] = v === undefined ? '' : plainText(v); return x; });
    const el = new El(doc, m[2], attrs);
    top.appendChild(el);
    if (!m[4] && !VOID.has(m[2].toLowerCase())) stack.push(el);
  }
}
// A selector as read once: [the tag it asks for, then each class, id and attribute as a test of an element].
const once = fn => { const kept = new Map(); return s => { if (!kept.has(s)) kept.set(s, fn(s)); return kept.get(s); }; };
const split = once(s => s.trim().split(/\s+/)), either = once(s => s.split(',').map(x => x.trim()));
const onePart = once(part => {
  if (part === '*') return ['', []];
  const m = /^([a-z0-9]+)?((?:[#.][\w-]+|\[[^\]]+\]|:not\(\[[^\]]+\]\))*)$/i.exec(part);
  if (!m) throw new Error('selector not supported: ' + part);
  const bits = m[2].match(/[#.][\w-]+|\[[^\]]+\]|:not\(\[[^\]]+\]\)/g) || [];
  return [m[1] ? m[1].toUpperCase() : '', bits.map(b => {
    const name = b.slice(1);
    if (b[0] === '#') return el => el.id === name;
    if (b[0] === '.') return el => el.classList.contains(name);
    const not = b.startsWith(':not('), [, a, v] = /\[([\w-]+)(?:="([^"]*)")?\]/.exec(b);
    const has = a === 'hidden' ? el => !!el.hidden : v === undefined ? el => el.getAttribute(a) !== null || (a === 'disabled' && el.disabled)
      : a === 'disabled' ? el => el.disabled : el => el.getAttribute(a) === v;
    return not ? el => !has(el) : has;
  })];
});
function matches(el, sel) { return either(sel).some(s => matchSel(el, s)); }
function matchOne(el, part) {
  if (!el || !el.getAttribute) return false;
  const [tag, tests] = onePart(part);
  return (!tag || el.tagName === tag) && tests.every(is => is(el));
}
function matchSel(el, sel) {
  if (sel.includes(',')) return matches(el, sel);
  const parts = split(sel);
  if (!matchOne(el, parts[parts.length - 1])) return false;
  let n = el.parentElement;
  for (let i = parts.length - 2; i >= 0; i--) {
    if (parts[i] === '>') {                                           // the parent itself
      i--;
      if (!n || !matchOne(n, parts[i])) return false;
    } else {
      while (n && !matchOne(n, parts[i])) n = n.parentElement;
      if (!n) return false;
    }
    n = n.parentElement;
  }
  return true;
}

module.exports = { El, matches };
