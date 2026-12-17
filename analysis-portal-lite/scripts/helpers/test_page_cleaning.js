/* Offline harness for the electrode cleaning's page parts (app/templates/index.html; December 9, 2026): the page's own
   functions, taken from its source and run headless. An index entry that only says why another is blank is no value
   (unitValues, cmpUnitMetrics) and says so under the one it explains in run detail (rdRowValues); Recall's blank cell
   says why (blankWhy); run detail draws a file's two figures in one column (rdCleaningCols); Trends charts each value
   apart, named for what it holds (TR_UNIT, trQuantity); Comparisons' Electrode cleaning chart asks for a step's
   diagnostics figure and draws its final cycle, or its H_UPD charge against cycle (cmpAsks, cmpPickLine); the
   durability ECSA charts leave the cleaning's line out. Then small breaks of them that these checks must catch. Every
   name and number is invented.

   Run:  node scripts/helpers/test_page_cleaning.js */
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
function ok(label, cond) { eq(label, !!cond, true); }

// A declaration's whole source, from its start to the brace that closes it (a function's body, an object's literal).
function declSrc(page, head) {
  const i = page.indexOf('\n' + head);
  if (i < 0) throw new Error('no ' + head);
  let depth = 0, j = page.indexOf('{', i + head.length - 1);
  for (; j < page.length; j++) {
    if (page[j] === '{') depth++;
    else if (page[j] === '}' && --depth === 0) break;
  }
  const end = page[j + 1] === ';' ? j + 2 : j + 1;
  return page.slice(i + 1, end);
}
const fnSrc = (page, name) => declSrc(page, `function ${name}(`);
function lineSrc(page, head) {
  const i = page.indexOf('\n' + head);
  if (i < 0) throw new Error('no ' + head);
  return page.slice(i + 1, page.indexOf(';\n', i) + 1);
}

function load(page) {
  const src = `
    var _regByName = {}, CMP_TYPE = 'polcurve', CMP_OPT = { clq: false };
    function anaOf(a) { return a; }
    function canonMetric(n) { return n; }
    function fmtNum(v) { return String(v); }
    function cmpElxPick() { return { why: 'x' }; }
    function cmpElxLabels() { return { x: 'x', y: 'y' }; }
    ${lineSrc(page, 'const regMetric =')}
    ${lineSrc(page, 'const CMP_CLEAN_LINE =')}
    ${lineSrc(page, 'const CMP_IR_PLOT =')}
    ${lineSrc(page, 'const cmpAnalysisOf =')}
    ${lineSrc(page, 'const zip =')}
    ${declSrc(page, 'const FCDUR_LIFETIMES =')}
    ${declSrc(page, 'const CMP_TYPES = {')}
    ${declSrc(page, 'const CMP_TYPE_HELP = {')}
    var _regBySource = {}, REG_AN = {}, PM = {}, RO = {};
    function rdReadouts(a, p) { return JSON.parse(JSON.stringify(RO[p.plot] || {})); }
    function regAnalysis(a) { return REG_AN[a] || null; }
    function plotMetrics(detail, bucket, p) { return JSON.parse(JSON.stringify(PM[p.plot] || {})); }
    function conditionSummary(c) { return c.step ? 'at ' + c.step : ''; }
    function pgHead(detail, p) { return '[' + p.plot + (p.renderable ? '' : ' not stored') + ']'; }
    function escapeHtml(s) { return String(s); }
    ${lineSrc(page, 'const cmpWholeType =')}
    ${lineSrc(page, 'const cmpElxType =')}
    ${declSrc(page, 'const CMP_METRICS =')}
    ${lineSrc(page, 'const CMP_METRIC_MAX =')}
    ${declSrc(page, 'const METRIC_DIR =')}
    ${lineSrc(page, 'const UNTINTED_METRICS =')}
    ${declSrc(page, 'const TR_UNIT =')}
    ${declSrc(page, 'const TR_QUANTITY =')}
    ${lineSrc(page, 'const TR_SEP =')}
    ${lineSrc(page, 'const trParts =')}
    ${declSrc(page, 'const TR_QUANTITY_OF =')}
    ${lineSrc(page, 'const trQuantity =')}
    ${['unitValues', 'blankWhy', 'cmpAsks', 'cmpStoredStep', 'cmpPickLine', 'rdRowValues', 'cmpUnitMetrics',
       'rdCleaningCols', 'rdCleaningHead', 'rdCleaningVals', 'cleanFig', 'summaryRows', 'rdLay', 'rdReconcile',
       'cmpUndrawn'].map(n => fnSrc(page, n)).join('\n')}
    ${declSrc(page, 'const CMP_UNDRAWN_WHY =')}
    ${lineSrc(page, 'const CLEAN_FIG_RE =')}
    function cpTrace() { return true; }
    var CMP_CYC_PLOT = '', CMP_CYC_LINE = /^$/;
    ${declSrc(page, 'const CP_Q = {')}
    var CMP_CYC = new Map(), CMP_PICKED = [];
    function cmpCycAxis() { return false; }
    function cmpPickSeries(sr) { return CMP_PICKED; }
    this.out = { unitValues, blankWhy, cmpAsks, cmpPickLine, rdRowValues, cmpUnitMetrics, rdCleaningCols, rdCleaningHead,
                 cmpUndrawn, CMP_UNDRAWN_WHY, CP_Q, cleanFig,
                 CMP_TYPES,
                 CMP_TYPE_HELP, METRIC_DIR, UNTINTED_METRICS, TR_UNIT, TR_SEP, trQuantity };
    this.set = (k, v) => { eval(k + ' = v'); };
  `;
  const ctx = { console };
  vm.runInNewContext(src, ctx);
  return ctx;
}

const REG = {
  cleaning: {
    'Final ECSA': { name: 'Final ECSA', unit: 'm²/g', sources: ['ECSA_m2_per_g'] },
    'Cycles to converge': { name: 'Cycles to converge', unit: 'cycles', sources: ['convergence_cycle'] },
    'DL reduction': { name: 'DL reduction', unit: '%' },
    'Cycles run': { name: 'Cycles run', unit: 'cycles', sources: ['cycles_unconverged'],
                    explains: ['Cycles to converge', 'Not reached in {} cycles'] },
  },
  ecsa: { 'Average ECSA': { name: 'Average ECSA', unit: 'm²/g' } },
};

function checks(page) {
  const C = load(page), f = C.out;
  C.set('_regByName', REG);

  // ── an entry that only says why another is blank is no value ──
  eq('a cleaning that converged: its three values', f.unitValues({ Analysis: 'cleaning',
     key_values: { 'Final ECSA': 58.8, 'Cycles to converge': 11, 'DL reduction': 38.1 } }),
     [['Final ECSA', 58.8, false], ['Cycles to converge', 11, false], ['DL reduction', 38.1, false]]);
  eq('one that did not: two values, the cycles it ran no value of its own', f.unitValues({ Analysis: 'cleaning',
     key_values: { 'Final ECSA': 56.3, 'DL reduction': 30.6, 'Cycles run': 10 } }),
     [['Final ECSA', 56.3, false], ['DL reduction', 30.6, false]]);
  eq('another analysis\'s values as before', f.unitValues({ Analysis: 'ecsa', key_values: { 'Average ECSA': 44.4 } }),
     [['Average ECSA', 44.4, false]]);

  // ── run detail: a summary row's values; the cycles a file ran unconverged no value, but why one is blank ──
  C.set('_regBySource', { cleaning: { ECSA_m2_per_g: 'Final ECSA', convergence_cycle: 'Cycles to converge',
                                      cycles_unconverged: 'Cycles run' } });
  C.set('REG_AN', { cleaning: { bookkeeping: ['geo_area'] } });
  eq('run detail: a file that never converged says so under Cycles to converge, no Cycles run of its own',
     f.rdRowValues('cleaning', { Label: 'x', Analysis: 'cleaning', ECSA_m2_per_g: 56.3, cycles_unconverged: 10, geo_area: 5,
                                  Q_ratio_final: 0.999 }),
     { 'Final ECSA': { value: 56.3, unit: 'm²/g' }, 'Cycles to converge': { value: 'Not reached in 10 cycles', unit: '' },
       Q_ratio_final: { value: 0.999, unit: '', bare: true } });
  eq('one that converged: the cycle it did', f.rdRowValues('cleaning', { Label: 'x', Analysis: 'cleaning', convergence_cycle: 11 }),
     { 'Cycles to converge': { value: 11, unit: 'cycles' } });
  eq('a cycle and a reason in one row: the cycle stands', f.rdRowValues('cleaning', { Label: 'x', convergence_cycle: 11,
                                                                                     cycles_unconverged: 10 }),
     { 'Cycles to converge': { value: 11, unit: 'cycles' } });

  // ── run detail: a file's two figures in one column, the stored one first, their values once ──
  const fig = (plot, step, renderable) => ({ plot, renderable, conditions: { step } });
  // A stored figure's name: the job's prefix, as the server puts it on every output ({sample}-{script}-), then the
  // script's own name. This sample's name holds a step-shaped Q4.
  const P = '261210_CT9_Q4_BOL-FCAnalysis-';
  C.set('PM', {
    [P + 'cleaning_diagnostics_S1_a2']: { 'Final ECSA': { value: 56.3, unit: 'm²/g' }, 'Q_H_UPD': { value: 0.21, unit: 'mC/cm²' } },
    [P + 'cleaning_cycles_S1_a2']: { 'Final ECSA': { value: 99, unit: 'm²/g' }, 'Scan rate': { value: 500, unit: 'mV/s' } },
    [P + 'cleaning_diagnostics_S1_a4']: { 'Final ECSA': { value: 52.0, unit: 'm²/g' } },
  });
  const figs = [fig(P + 'cleaning_cycles_S1_a2', 'a2', false), fig(P + 'cleaning_diagnostics_S1_a2', 'a2', true),
                fig(P + 'cleaning_cycles_S1_a4', 'a4', false), fig(P + 'cleaning_diagnostics_S1_a4', 'a4', true),
                fig(P + 'cleaning_diagnostics_S1_a2_again', 'a2', true), fig(P + 'cleaning_cycles_S1_a2_again', 'a2', false)];
  const cols = f.rdCleaningCols({}, 'cleaning', figs);
  eq('one column a file, its stored figure first, its step and conditions',
     cols.map(c => [c.step, c.cond, c.plot.plot, c.plots.map(p => p.plot)]),
     [['a2', 'at a2', P + 'cleaning_diagnostics_S1_a2', [P + 'cleaning_diagnostics_S1_a2', P + 'cleaning_cycles_S1_a2']],
      ['a4', 'at a4', P + 'cleaning_diagnostics_S1_a4', [P + 'cleaning_diagnostics_S1_a4', P + 'cleaning_cycles_S1_a4']],
      ['a2', 'at a2', P + 'cleaning_diagnostics_S1_a2_again', [P + 'cleaning_diagnostics_S1_a2_again', P + 'cleaning_cycles_S1_a2_again']]]);
  eq('…its values once: the stored figure\'s first, then what only the other has', cols[0].vals,
     { 'Final ECSA': { value: 56.3, unit: 'm²/g' }, 'Q_H_UPD': { value: 0.21, unit: 'mC/cm²' },
       'Scan rate': { value: 500, unit: 'mV/s' } });
  eq('another analysis: a column a figure, as before', f.rdCleaningCols({}, 'ecsa', figs), null);
  // Each file's own row, by the label its figures are named by: two cleanings at one step never read alike.
  C.set('RO', { [P + 'cleaning_diagnostics_a2_S1_x10']: { 'Q ratio': { value: 1.01, unit: '' } } });
  const at = { summary: [
    { Label: 'a2_S1_x10', Analysis: 'cleaning', ECSA_m2_per_g: 57.4, cycles_unconverged: 10 },
    { Label: 'a2_S1_x30-rerun', Analysis: 'cleaning', ECSA_m2_per_g: 60.0, convergence_cycle: 10 },
    { Label: 'a2 S1 spaced/x', Analysis: 'cleaning', ECSA_m2_per_g: 55.0 },
    { Label: 'a2_S1_x10', Analysis: 'ecsa', ECSA_m2_per_g: 1.0 }] };
  const by = names => f.rdCleaningCols(at, 'cleaning', names.map(n => fig(P + 'cleaning_diagnostics_' + n, 'a2', true)))
    .map(c => [(c.vals['Final ECSA'] || {}).value, (c.vals['Cycles to converge'] || {}).value || null,
               (c.vals['Q ratio'] || {}).value || null]);
  eq('two cleanings at one step: each column its own file\'s values, its readouts too',
     by(['a2_S1_x10', 'a2_S1_x30-rerun', 'a2_S1_spaced-x']),
     [[57.4, 'Not reached in 10 cycles', 1.01], [60, 10, null], [55, null, null]]);
  eq('…in any order of the rows', (() => { at.summary.reverse(); const g = by(['a2_S1_x30-rerun', 'a2_S1_x10']);
                                           at.summary.reverse(); return g; })(),
     [[60, 10, null], [57.4, 'Not reached in 10 cycles', 1.01]]);
  eq('a figure no row is named by: what plotMetrics gives', f.rdCleaningCols(at, 'cleaning',
     [fig(P + 'cleaning_diagnostics_S1_a4', 'a4', true)])[0].vals, { 'Final ECSA': { value: 52.0, unit: 'm²/g' } });
  ok('…which the grid falls back to; a file\'s figures head its column',
     page.includes('  const cols = rdCleaningCols(detail, bucket, plots) || plots.map(p => ({')
     && page.includes('    cells += cols.map(c => c.plots ? rdCleaningHead(detail, c.plots, jobId) : pgHead(detail, c.plot, jobId)).join(\'\');'));
  const kept = '<div class="pg-kept" title="Left out of the store: the figure is among the run’s own output files">';
  eq('the head: the stored figure drawn, the one left out of the store said in a line, not an empty box',
     f.rdCleaningHead({}, cols[0].plots, 'J'),
     `<div class="pg-head pg-heads">[${P}cleaning_diagnostics_S1_a2]${kept}All-cycles figure: plot data not stored</div></div>`);
  eq('…both stored: both drawn, nothing said', f.rdCleaningHead({}, [fig(P + 'cleaning_diagnostics_x', 'a2', true),
                                                                       fig(P + 'cleaning_cycles_x', 'a2', true)], 'J'),
     `<div class="pg-head pg-heads">[${P}cleaning_diagnostics_x][${P}cleaning_cycles_x]</div>`);
  eq('…none stored: the one placeholder', f.rdCleaningHead({}, [fig(P + 'cleaning_diagnostics_x', 'a2', false),
                                                                fig(P + 'cleaning_cycles_x', 'a2', false)], 'J'),
     `[${P}cleaning_diagnostics_x not stored]`);
  eq('…the figure left out named for what it is', f.rdCleaningHead({}, [fig(P + 'cleaning_cycles_x', 'a2', true),
                                                                        fig(P + 'cleaning_diagnostics_x', 'a2', false)], 'J'),
     `<div class="pg-head pg-heads">[${P}cleaning_cycles_x]${kept}Diagnostics figure: plot data not stored</div></div>`);
  eq('a figure named as the script names it, with no job prefix: read alike', f.rdCleaningCols({}, 'cleaning',
     [fig('cleaning_cycles_S1_a2', 'a2', false), fig('cleaning_diagnostics_S1_a2', 'a2', true)])
     .map(c => c.plots.map(p => p.plot)), [['cleaning_diagnostics_S1_a2', 'cleaning_cycles_S1_a2']]);
  eq('cleanFig: the kind and the file, past the job\'s prefix; nothing of another figure',
     ['261210_CT9-Q4-BOL-FCDurability-cleaning_diagnostics_a2_bol_S_EClean20x', 'cleaning_cycles_a2_S_x',
      'S-FCAnalysis-cleaning_cycles_a2-cleaning_x', 'S-FCAnalysis-ecsa_b3_S_ECSA', ''].map(n => f.cleanFig({ plot: n })),
     [{ kind: 'diagnostics', file: 'a2_bol_S_EClean20x' }, { kind: 'cycles', file: 'a2_S_x' },
      { kind: 'cycles', file: 'a2-cleaning_x' }, null, null]);

  // ── Trends: each cleaning value its own chart, named for what it holds ──
  const K = (a, u) => a + f.TR_SEP + u;
  eq('Trends: the cleaning\'s values in their units, so each is its own chart',
     ['Final ECSA', 'Cycles to converge', 'DL reduction'].map(n => f.TR_UNIT[n]), ['m²/g', 'cycles', '%']);
  eq('…named for what they hold', [K('cleaning', 'cycles'), K('cleaning', '%'), K('cleaning', 'm²/g')].map(f.trQuantity),
     ['Cycles to converge', 'Double-layer reduction', 'ECSA']);
  eq('…another analysis\'s by their units, as before',
     [K('fc_durability', 'cycles'), K('fc_durability', '%'), K('polcurve', 'V'), K('x', 'furlongs')].map(f.trQuantity),
     ['Lifetime in RH cycles', 'Loss', 'Voltage', '']);
  eq('…on the chart\'s tab, in its pick list, on its axis and in its exported title',
     (page.match(/trQuantity\((k|key|TR_ACTIVE)\) \|\| u \|\| '/g) || []).length, 4);
  eq('Recall and Trends tint a higher final ECSA and fewer cycles to converge better, the double layer\'s fall neither',
     [f.METRIC_DIR['Final ECSA'], f.METRIC_DIR['Cycles to converge'], f.METRIC_DIR['DL reduction'],
      f.UNTINTED_METRICS.has('DL reduction')], [1, -1, undefined, true]);
  ok('Comparisons\' exported table: the same', page.includes(
     "        if ((regMetric(cmpAnalysisOf(CMP_TYPE), canonMetric(k)) || {}).explains) return;   // no value (December 2026)"));

  // ── Recall's blank cell says why ──
  const unit = (step, kv, cond) => ({ Analysis: 'cleaning', step, key_values: kv, Conditions: cond || {} });
  const run = { Data: [unit('a2', { 'Final ECSA': 56.3, 'Cycles run': 50 }, { RH_pct: 100 }),
                       unit('c40', { 'Final ECSA': 52.0, 'Cycles run': 10 }, { RH_pct: 50 }),
                       { Analysis: 'ecsa', step: 'b5', key_values: { 'Cycles run': 7 } }] };
  eq('not reached: in how many cycles', f.blankWhy({ Data: run.Data.slice(0, 1) }, 'cleaning', 'Cycles to converge', null),
     'Not reached in 50 cycles');
  eq('two cleanings, neither reached', f.blankWhy(run, 'cleaning', 'Cycles to converge', null),
     'Not reached in 50 or 10 cycles');
  eq('only those in the condition scope', f.blankWhy(run, 'cleaning', 'Cycles to converge', d => d.Conditions.RH_pct === 50),
     'Not reached in 10 cycles');
  eq('the same count once', f.blankWhy({ Data: [unit('a2', { 'Cycles run': 50 }), unit('a5', { 'Cycles run': 50 })] },
                                       'cleaning', 'Cycles to converge', null), 'Not reached in 50 cycles');
  eq('nothing says why: nothing said', [f.blankWhy({ Data: [unit('a2', { 'Final ECSA': 1 })] }, 'cleaning', 'Cycles to converge', null),
                                       f.blankWhy(run, 'cleaning', 'DL reduction', null), f.blankWhy(run, 'ecsa', 'Average ECSA', null)],
     ['', '', '']);
  ok('Recall\'s blank cell carries it as its title',
     page.includes("const why = blankWhy(r, analysis, metric, vfCondScope(analysis));")
     && page.includes('return `<td class="num miss${sep}"${why ? ` title="${escapeAttr(why)}"` : \'\'}>—</td>`;'));

  // ── Comparisons: the Electrode cleaning chart ──
  const T = f.CMP_TYPES;
  C.set('CMP_TYPE', 'cleaning');
  eq('its legend: the cleaning\'s values in the registry\'s order, not the cycles it ran',
     f.cmpUnitMetrics({ kv: { 'DL reduction': 30.6, 'Cycles run': 10, 'Final ECSA': 56.3 } }),
     [{ name: 'Final ECSA', value: 56.3 }, { name: 'DL reduction', value: 30.6 }]);
  eq('…one that converged: all three', f.cmpUnitMetrics({ kv: { 'Cycles to converge': 11, 'DL reduction': 38.1,
                                                                'Final ECSA': 58.8 } }).map(m => m.name),
     ['Final ECSA', 'Cycles to converge', 'DL reduction']);
  C.set('CMP_TYPE', 'polcurve');
  eq('its type: the cleaning\'s diagnostics figure, no statistical curve, its option',
     [T.cleaning.label, T.cleaning.analysis, T.cleaning.plotType, T.cleaning.stats, T.cleaning.whole, T.cleaning.opts],
     ['Electrode cleaning', 'cleaning', 'cleaning_diagnostics', false, undefined, [['clq', 'H_UPD charge against cycle instead']]]);
  eq('after ECSA, then Activation (December 17), before the durability charts', Object.keys(T).slice(3, 7),
     ['ecsa', 'cleaning', 'activation', 'fcdur_ocv']);
  eq('its help', f.CMP_TYPE_HELP.cleaning, 'cmp.type.clean');
  eq('a step asks for the diagnostics figure', f.cmpAsks('cleaning', 'K1', 'a2'),
     [{ key: 'K1', analysis: 'cleaning', step: 'a2', plot_type: 'cleaning_diagnostics' }]);
  eq('the other fuel-cell steps ask as before', f.cmpAsks('ecsa', 'K1', 'b5'), [{ key: 'K1', analysis: 'ecsa', step: 'b5' }]);
  T.x_step = { label: 'X', analysis: 'ecsa', plotType: 'ecsa_x' };
  eq('a step type asks for its analysis\'s units, not its own id', f.cmpAsks('x_step', 'K1', 'b5'),
     [{ key: 'K1', analysis: 'ecsa', step: 'b5', plot_type: 'ecsa_x' }]);
  delete T.x_step;
  const line = (label, n, y0) => ({ label, x: [...Array(n).keys()].map(i => i + 1), y: [...Array(n).keys()].map(i => y0 + i) });
  const sr = { axes: [{ ylabel: 'Q_H_UPD (mC/cm²)', lines: [line('Q anodic', 4, 20), line('Q cathodic', 4, 21)] },
                      { ylabel: 'Double-layer current (mA/cm²)', lines: [line('Double-layer current', 4, 9)] },
                      { ylabel: 'j/ν (mF/cm²)', lines: [line('Cycle 1', 3, -5), line('Final (cycle 4)', 3, 5)] }] };
  C.set('CMP_TYPE', 'cleaning');
  eq('its final cycle, j/ν against potential', f.cmpPickLine(sr),
     { pts: [[1, 5], [2, 6], [3, 7]], xlabel: 'Potential (V)', ylabel: 'j/ν (mF/cm²)' });
  C.set('CMP_OPT', { clq: true });
  eq('ticked: its cathodic H_UPD charge against cycle, with markers', f.cmpPickLine(sr),
     { pts: [[1, 21], [2, 22], [3, 23], [4, 24]], xlabel: 'Cycle', ylabel: 'Q_H_UPD, cathodic (mC/cm²)', dots: true });
  const coarse = { axes: [{ ylabel: 'Q_H_UPD (mC/cm²)', lines: [] }, sr.axes[1], sr.axes[2]] };
  eq('a figure with no charge (too few points): nothing to draw', f.cmpPickLine(coarse), null);
  C.set('CMP_OPT', { clq: false });
  eq('…its final cycle drawn all the same', f.cmpPickLine(coarse).pts.length, 3);
  C.set('CMP_TYPE', 'ecsa');
  eq('another type draws as before: the first panel\'s first line', f.cmpPickLine(sr).pts[0], [1, 20]);
  ok('ticked, the chart reads cycles, on whole numbers',
     page.includes("  if (clq) { xlab = 'Cycle'; ylab = 'Q_H_UPD, cathodic (mC/cm²)'; }")
     && page.includes('intX: !!t.intX || clq,'));
  ok('the option\'s help', page.includes("j065: 'cmp.j065', efit: 'cmp.efit', clq: 'cmp.clq', ajoin: 'cmp.ajoin' }[k]"));
  ok('off by default, and in a view saved before it', (page.match(/ehold: '', efit: false, clq: false/g) || []).length === 2);
  ok('switching it drops the zoom, whose axes change',
     page.includes(`onchange="CMP_OPT['\${k}']=this.checked;\${k === 'clq' ? 'cmpResetView()' : k === 'ajoin' ? 'cmpActJoinView()' : 'cmpRender()'}">`));
  ok('a cleaning it cannot draw is named in the note, with why',
     page.includes("    if (!line && CMP_TYPE === 'cleaning') {\n      const why = CMP_OPT.clq ? 'no H_UPD charge stored (too few points to integrate)' : 'no final cycle stored';\n      if (!undrawn.has(why)) undrawn.set(why, []);\n      undrawn.get(why).push(`${cmpNameOf(u.key, sr.sample_name)} · ${u.step}`);\n      return;\n    }"));

  // ── the durability ECSA charts leave the cleaning's line out ──
  T.fcdur_ecsa.whole = true;
  C.set('CMP_TYPE', 'fcdur_ecsa');
  C.set('CMP_PICKED', []);
  eq('Durability — ECSA: a test whose plot holds only the cleaning\'s line is not drawn, and says why',
     [f.cmpUndrawn('K', { axes: [] }), /^no ECSA CV in this test/.test(f.CMP_UNDRAWN_WHY['no ECSA CV'])], ['no ECSA CV', true]);
  C.set('CMP_PICKED', [{ name: 'ECSA' }]);
  eq('…one with an ECSA CV is drawn', f.cmpUndrawn('K', { axes: [] }), '');
  C.set('CMP_TYPE', 'fcdur_hfr');
  C.set('CMP_PICKED', []);
  eq('…another durability chart as before', f.cmpUndrawn('K', { axes: [] }), '');
  C.set('CMP_TYPE', 'polcurve');
  eq('Durability — ECSA: the ECSA CV\'s series, not the cleaning\'s',
     ['ECSA, 100% RH', 'Cleaning, 500 mV/s, final cycles', 'Cleaning, final cycles', ''].map(l => T.fcdur_ecsa.series(l)),
     [true, false, false, false]);
  const rf = Object.values(f.CP_Q).flat().find(q => q && q.id === 'rf');
  eq('the custom plot\'s roughness factor too: the ECSA CV\'s series, not the cleaning\'s',
     [rf.dur.plot, ...['ECSA, 100% RH', 'Cleaning, 500 mV/s, final cycles', 'Cleaning, earlier repeats', ''].map(l => rf.dur.lines(l))],
     ['fcdur_ecsa_vs_time', true, false, false, false]);
}

checks(PAGE);

// ── small breaks that the checks above must catch ───────────────────────────────────────────────────────────────────
const PAGE_MUTANTS = [
  ['an explaining entry counted as a value', '    if ((regMetric(d.Analysis, canonMetric(raw)) || {}).explains) return;\n', ''],
  ['the blank cell says nothing', '        return `<td class="num miss${sep}"${why ? ` title="${escapeAttr(why)}"` : \'\'}>—</td>`;',
   '        return `<td class="num miss${sep}">—</td>`;'],
  ['the condition scope ignored', "    .filter(d => String(d.Analysis || '') === analysis && (!scope || scope(d)))",
   "    .filter(d => String(d.Analysis || '') === analysis)"],
  ['another analysis\'s reason taken', "    .filter(d => String(d.Analysis || '') === analysis && (!scope || scope(d)))",
   '    .filter(d => !scope || scope(d))'],
  ['a count said twice', "  const vals = [...new Set((r.Data || [])", "  const vals = [...((r.Data || [])"],
  ['the counts not joined', "ex.explains[1].replace('{}', vals.map(fmtNum).join(' or '))", "ex.explains[1].replace('{}', fmtNum(vals[0]))"],
  ['any metric explained', '    .find(m => m && Array.isArray(m.explains) && m.explains[0] === metric);',
   '    .find(m => m && Array.isArray(m.explains));'],
  ['no plot type asked for', "  if (!t.whole) return [{ key, analysis: cmpAnalysisOf(type), step: code, ...(t.plotType ? { plot_type: t.plotType } : {}),",
   "  if (!t.whole) return [{ key, analysis: cmpAnalysisOf(type), step: code,"],
  ['the type\'s id as its analysis', "  if (!t.whole) return [{ key, analysis: cmpAnalysisOf(type), step: code, ...(t.plotType ? { plot_type: t.plotType } : {}),",
   "  if (!t.whole) return [{ key, analysis: type, step: code, ...(t.plotType ? { plot_type: t.plotType } : {}),"],
  ['the first cycle drawn', "(q ? /^Q cathodic/ : /^Final/).test(l.label || '')", "(q ? /^Q cathodic/ : /^Cycle 1/).test(l.label || '')"],
  ['the anodic charge drawn', "(q ? /^Q cathodic/ : /^Final/).test(l.label || '')", "(q ? /^Q anodic/ : /^Final/).test(l.label || '')"],
  ['the option ignored', '    const q = !!CMP_OPT.clq;', '    const q = false;'],
  ['a missing panel drawn from the first', '    if (!ln) return null;\n', ''],
  ['no markers on the charge', "ylabel: 'Q_H_UPD, cathodic (mC/cm²)', dots: true }", "ylabel: 'Q_H_UPD, cathodic (mC/cm²)' }"],
  ['the chart\'s labels not switched', "  if (clq) { xlab = 'Cycle'; ylab = 'Q_H_UPD, cathodic (mC/cm²)'; }", ''],
  ['cycles not whole', 'intX: !!t.intX || clq,', 'intX: !!t.intX,'],
  ['a statistical curve offered', "               x: 'Potential (V)', y: 'j/ν (mF/cm²)', stats: false,", "               x: 'Potential (V)', y: 'j/ν (mF/cm²)',"],
  ['no help for the type', "  cleaning: 'cmp.type.clean',", ''],
  ['no help for the option', ", clq: 'cmp.clq', ajoin: 'cmp.ajoin' }[k]", ", ajoin: 'cmp.ajoin' }[k]"],
  ['the cleaning\'s line on the durability chart', '                 series: l => !!l && !CMP_CLEAN_LINE.test(l), opts: [] },', '                 series: l => !!l, opts: [] },'],
  ['…and on the custom plot', "lines: l => !!l && !CMP_CLEAN_LINE.test(l) } },", 'lines: l => !!l } },'],
  ['every line called the cleaning\'s', 'const CMP_CLEAN_LINE = /^Cleaning\\b/;', 'const CMP_CLEAN_LINE = /Cleaning|ECSA/;'],
  ['run detail shows the cycles a file ran',
   "      if (m.explains) {\n        if (!(m.explains[0] in out)) out[m.explains[0]] = { value: m.explains[1].replace('{}', fmtNum(row[k])), unit: '' };\n        return;\n      }\n", ''],
  ['run detail says nothing of why', "        if (!(m.explains[0] in out)) out[m.explains[0]] = { value: m.explains[1].replace('{}', fmtNum(row[k])), unit: '' };\n", ''],
  ['the reason over a value', "        if (!(m.explains[0] in out)) out[m.explains[0]] =", '        out[m.explains[0]] ='],
  ['the legend shows the cycles a file ran',
   "  Object.entries(unit.kv || {}).forEach(([k, v]) => {\n    if ((regMetric(cmpAnalysisOf(CMP_TYPE), canonMetric(k)) || {}).explains) return;   // no value (December 2026)\n",
   "  Object.entries(unit.kv || {}).forEach(([k, v]) => {\n"],
  ['the legend\'s values by name', "  cleaning:  ['Final ECSA', 'Cycles to converge', 'DL reduction'],\n  activation:", '  activation:'],
  ['every analysis a column a file', "  if (anaOf(bucket) !== 'cleaning') return null;\n  const by = new Map();", '  const by = new Map();'],
  ['a file\'s figures in two columns', "    const k = (cleanFig(p) || { file: String(p.plot || '') }).file;", "    const k = String(p.plot || '');"],
  ['files at one step in one column', "    const k = (cleanFig(p) || { file: String(p.plot || '') }).file;", "    const k = String((p.conditions || {}).step || '');"],
  ['a stored name read from its start', 'const CLEAN_FIG_RE = /^(?:.*?-)?cleaning_(cycles|diagnostics)_(.+)$/;', 'const CLEAN_FIG_RE = /^cleaning_(cycles|diagnostics)_(.+)$/;'],
  ['the figure\'s own name not its file\'s', "  const file = (cleanFig(plot) || { file: String(plot.plot || '') }).file;", "  const file = String(plot.plot || '');"],
  ['the unstored figure first', '    ps.sort((x, y) => (y.renderable ? 1 : 0) - (x.renderable ? 1 : 0));\n', ''],
  ['the other figure\'s values dropped', '    ps.forEach(p => Object.entries(rdCleaningVals(detail, bucket, p))', '    ps.slice(0, 1).forEach(p => Object.entries(rdCleaningVals(detail, bucket, p))'],
  ['the other figure\'s value over the stored one\'s', '      if (!(n in vals)) vals[n] = v;', '      vals[n] = v;'],
  ['the grid a column a figure', '  const cols = rdCleaningCols(detail, bucket, plots) || plots.map(p => ({', '  const cols = plots.map(p => ({'],
  ['a file\'s head as one figure\'s', '    cells += cols.map(c => c.plots ? rdCleaningHead(detail, c.plots, jobId) : pgHead(detail, c.plot, jobId))',
   '    cells += cols.map(c => pgHead(detail, c.plot, jobId))'],
  ['an unstored figure drawn as an empty box', '${drawn.map(p => pgHead(detail, p, jobId)).join(\'\')}${plots', '${plots.map(p => pgHead(detail, p, jobId)).join(\'\')}${plots'],
  ['an unstored figure not said', ".filter(p => !p.renderable).map(p => `<div class=\"pg-kept\"", ".filter(p => false).map(p => `<div class=\"pg-kept\""],
  ['none stored: nothing', '  if (!drawn.length) return pgHead(detail, plots[0], jobId);\n', "  if (!drawn.length) return '';\n"],
  ['another file\'s row at the step', "    return !!label && (label === file || label.replace(/ /g, '_').replace(/[\\\\/]/g, '-') === file);",
   "    return !!label && file.split('_')[0] === label.split(/[_ ]/)[0];"],
  ['a label not spelt as the figure\'s name', "    return !!label && (label === file || label.replace(/ /g, '_').replace(/[\\\\/]/g, '-') === file);",
   '    return !!label && label === file;'],
  ['another analysis\'s row taken', '    if (row.Analysis && row.Analysis !== bucket) return false;\n', ''],
  ['the readouts dropped', '  const out = rdReadouts(bucket, plot);\n  named.forEach(', '  const out = {};\n  named.forEach('],
  ['no row named: nothing', '  if (!named.length) return plotMetrics(detail, bucket, plot, false);\n', ''],
  ['a test with only the cleaning\'s line drawn as nothing, unsaid', "  if (CMP_TYPE === 'fcdur_ecsa' && !cmpPickSeries(sr).length) return 'no ECSA CV';\n", ''],
  ['every whole chart says no ECSA CV', "  if (CMP_TYPE === 'fcdur_ecsa' && !cmpPickSeries(sr).length) return 'no ECSA CV';", "  if (!cmpPickSeries(sr).length) return 'no ECSA CV';"],
  ['every unstored figure called the all-cycles one', "diagnostics: 'Diagnostics figure' })", "diagnostics: 'All-cycles figure' })"],
  ['the cleaning\'s units unknown to Trends', "  'Final ECSA': 'm²/g', 'Cycles to converge': 'cycles', 'DL reduction': '%',\n", ''],
  ['Trends names its charts by unit alone', "const trQuantity = k => TR_QUANTITY_OF[k] || TR_QUANTITY[trParts(k).u] || '';", "const trQuantity = k => TR_QUANTITY[trParts(k).u] || '';"],
  ['the double layer\'s fall called a loss', ",\n                         ['cleaning' + TR_SEP + '%']: 'Double-layer reduction' };", ' };'],
  ['the axis named by unit', "escapeHtml(trQuantity(key) || u || 'value')", "escapeHtml(TR_QUANTITY[u] || u || 'value')"],
  ['the exported title named by unit', "title: `${trQuantity(TR_ACTIVE) || u || 'Trend'} over time", "title: `${TR_QUANTITY[u] || u || 'Trend'} over time"],
  ['more cycles to converge tinted better', "  'Final ECSA': 1, 'Cycles to converge': -1,", "  'Final ECSA': 1, 'Cycles to converge': 1,"],
  ['the double layer\'s fall tinted', "'RH cycles tested', 'DL reduction', 'V @ j_max', 'Duration']);", "'RH cycles tested', 'V @ j_max', 'Duration']);"],
  ['the zoom kept when the axes change', "${k === 'clq' ? 'cmpResetView()' : k === 'ajoin' ? 'cmpActJoinView()' : 'cmpRender()'}",
   "${k === 'ajoin' ? 'cmpActJoinView()' : 'cmpRender()'}"],
  ['an undrawn cleaning not named', "    if (!line && CMP_TYPE === 'cleaning') {\n", "    if (false) {\n"],
  ['Comparisons\' table shows them', "        if ((regMetric(cmpAnalysisOf(CMP_TYPE), canonMetric(k)) || {}).explains) return;   // no value (December 2026)\n", ''],
  ['the option on by default', "ecyc: 'last', eir: false, ehold: '', efit: false, clq: false,\n                ajoin: true, ahold: '' };",
   "ecyc: 'last', eir: false, ehold: '', efit: false, clq: true,\n                ajoin: true, ahold: '' };"],
];
quiet = true;
for (const [lbl, a, b] of PAGE_MUTANTS) {
  const n = PAGE.split(a).length - 1;
  if (n !== 1) { quiet = false; eq('page mutant anchor found once: ' + lbl, n, 1); quiet = true; continue; }
  failed = false;
  try { checks(PAGE.replace(a, () => b)); } catch (e) { failed = true; }   // a mutant that throws is caught too
  quiet = false;
  eq('page mutant caught: ' + lbl, failed, true);
  quiet = true;
}
quiet = false;
console.log(`${pass} passed, ${fail} failed`);
if (fail) process.exitCode = 1;
