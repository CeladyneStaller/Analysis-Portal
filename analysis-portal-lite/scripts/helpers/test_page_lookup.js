/* Offline harness for "Use a past sample" (app/templates/index.html; December 2026): the page's own functions,
   taken from its source and run headless. Which samples the Sample Name search lists and how a row reads
   (lkListGroups, lkRowMeta), what a fill sets (lkFillPlan) and what its box and the search's foot say (lkBoxLines,
   lkFootLines), the scripts "New analysis from this sample" offers (lkMenuScripts), the claim strip (lkStrip), and
   the admin's Claims pane (admClaims*). Then small breaks of them that these checks must catch. Every name and
   number is invented.

   Run:  node scripts/helpers/test_page_lookup.js */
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
  const i = page.indexOf(`\nfunction ${name}(`);
  if (i < 0) throw new Error('no function ' + name);
  let depth = 0, j = page.indexOf('{', i);
  for (; j < page.length; j++) {
    if (page[j] === '{') depth++;
    else if (page[j] === '}' && --depth === 0) break;
  }
  return page.slice(i + 1, j + 1);
}
function constSrc(page, name) {
  const i = page.indexOf(`\nconst ${name} =`);
  if (i < 0) throw new Error('no const ' + name);
  return page.slice(i + 1, page.indexOf(';\n', i) + 1);
}

const CONSTS = ['LK_MONTHS', 'LK_MAX', 'LK_NEVER', 'LK_DURABILITY', 'LK_FAM_WORDS'];
const FNS = ['lkDay', 'lkDate', 'lkFieldWords', 'lkValueText', 'lkAnd', 'lkPerson', 'lkClaims', 'lkBy', 'lkIsMine',
             'lkClaimable', 'lkMatches', 'lkListGroups', 'lkRowMeta', 'lkFillPlan', 'lkFrom', 'lkResultsWord',
             'lkBoxLines', 'lkFootLines', 'lkMenuScripts', 'lkStrip', 'lkClaimedText', 'lkFamilyOfScript', 'lkFits',
             'lkA', 'lkDropText', 'lkRowLine', 'lkEntryStamp', 'lkForgetSettings', 'runKey', 'admRunDate', 'lkOwnNames',
             'admClaimsVisible', 'admClaimsPeople', 'admClaimId', 'admClaimsSummary', 'admClaimsItems'];

function load(page) {
  const src = 'var LK_SETTINGS = new Map();\n' + CONSTS.map(n => constSrc(page, n)).join('\n') + '\n'
    + FNS.map(n => fnSrc(page, n)).join('\n') + '\n'
    + `this.out = { ${FNS.join(', ')}, settings: LK_SETTINGS };`;
  const ctx = {};
  vm.runInNewContext(src, ctx);
  return ctx.out;
}

const ALEX = 'alex.kim@example.com', PARK = 'j.park@example.com';
const ME = { email: ALEX, name: 'Alex Kim' };
const PEOPLE = { [ALEX]: 'Alex Kim', [PARK]: 'J. Park' };
const NOW26 = new Date('2026-12-08T12:00:00Z'), NOW27 = new Date('2027-01-12T12:00:00Z');
const run = (name, ts, extra) => Object.assign({ sample_name: name, timestamp: ts, bin_id: 'K-' + name,
                                                 script: 'Fuel Cell Full Analysis', stand: 'FCTS 3' }, extra || {});
const RUNS = [
  run('270108_CT9-S1-BOL', '2027-01-08T15:10:00Z', { by: [ALEX] }),
  run('270109_CT9-S2-BOL', '2027-01-09T10:20:00Z', { by: [ALEX] }),
  run('270105_CT9-S3-BOL', '2027-01-05T11:00:00Z', { by: [PARK], stand: 'FCTS 2' }),
  run('261124_CT9-S0-BOL', '2026-11-24T10:00:00Z'),
  run('261120_CT9-S0-Cond', '2026-11-20T10:00:00Z', { claims: [{ e: ALEX, at: '2027-01-12' }] }),
  run('261119_EL4-A1', '2026-11-19T10:00:00Z', { script: 'Electrolyzer Pol Curve', stand: '', fam: 'elx',
                                                  claims: [{ e: PARK, at: '2027-01-09' }] }),
  run('261103_PX4-T1-BOL', '2026-11-03T10:00:00Z', { by: [PARK, ALEX] }),
];
const inFam = (r, fam) => (r.fam || 'fc') === fam;
const label = s => ({ 'Fuel Cell Full Analysis': 'Fuel Cell Performance Analysis', 'FC Durability': 'Fuel Cell Durability' })[s] || s;
const ana = a => ({ ecsa: 'ECSA', eis: 'EIS', crossover: 'H₂ crossover' })[a] || a;

const FULL = [
  { key: 'sample_name', label: 'Sample Name', type: 'text' },
  { key: 'image_format', label: 'Image Format', type: 'select', options: [{ value: 'png' }, { value: 'svg' }] },
  { key: 'stand', label: 'Test Stand', type: 'select', options: [{ value: 'keep' }, { value: 'FCTS 3' }] },
  { key: 'geo_area', label: 'Geometric Area (cm²)', type: 'number' },
  { key: 'loading', label: 'Cathode Pt Loading (mg/cm²)', type: 'number' },
  { key: 'interval_s', label: 'OCV Resampling Interval (seconds)', type: 'number' },
];
const ECSA = [
  { key: 'geo_area', label: 'Geometric Area (cm²)', type: 'number' },
  { key: 'cycle', label: 'Cycle to Analyze', type: 'select', options: [{ value: '2' }, { value: 'last' }] },
  { key: 'v_low', label: 'H_UPD Lower Bound (V vs RHE)', type: 'number' },
];
const FCD = ['ocv_threshold', 'xover_threshold', 'xover_window_lo', 'xover_window_hi', 'hold_min_h', 'settle_min',
             'ocv_window_min', 'ocv_persist_min', 'rate_window_h', 'ocv_plot_bin_min']
  .map(k => ({ key: k, label: k, type: 'number' }));
const DUR = [{ key: 'geo_area', label: 'Geometric Area (cm²)', type: 'number' },
             { key: 'loading', label: 'Cathode Pt Loading (mg/cm²)', type: 'number' }].concat(FCD);
const S_NEW = { key: 'K1', name: '270108_CT9-S1-BOL', stand: 'FCTS 3',
                last: { at: '2027-01-08T15:10:00Z', script: 'Fuel Cell Full Analysis', by: ALEX, by_name: 'Alex Kim' },
                runs: [{ at: '2027-01-08T15:10:00Z', script: 'Fuel Cell Full Analysis', by: ALEX }],
                fields: { geo_area: { status: 'run', value: 25, at: '2027-01-08T15:10:00Z', script: 'Fuel Cell Full Analysis' },
                          loading: { status: 'run', value: 0.25, at: '2027-01-08T15:10:00Z', script: 'Fuel Cell Full Analysis' },
                          interval_s: { status: 'run', value: 60, at: '2027-01-08T15:10:00Z', script: 'Fuel Cell Full Analysis' },
                          image_format: { status: 'run', value: 'svg' } } };
const S_OLD = { key: 'K2', name: '261124_CT9-S0-BOL', stand: 'FCTS 3',
                last: { at: '2026-11-24T10:00:00Z', script: 'Fuel Cell Full Analysis' },
                runs: [{ at: '2026-11-24T10:00:00Z', script: 'Fuel Cell Full Analysis', by: '' }],
                fields: { geo_area: { status: 'results', value: 25, analyses: ['ecsa', 'eis'] },
                          loading: { status: 'results', value: 0.25, analyses: ['ecsa'] },
                          interval_s: { status: 'not_recorded' } } };

function checks(page) {
  const f = load(page);

  // ── words ──
  eq('a day this year', f.lkDay('2027-01-09T10:20:00Z', NOW27), '9 Jan');
  eq('a day another year', f.lkDay('2027-01-09T10:20:00Z', NOW26), '9 Jan 2027');
  eq('no day', [f.lkDay('', NOW26), f.lkDay('soon', NOW26), f.lkDate(null)], ['', '', '']);
  eq('a date, always with its year', f.lkDate('2026-11-24T10:00:00Z'), '24 Nov 2026');
  eq('field words', ['Geometric Area (cm²)', 'Cathode Pt Loading (mg/cm²)', 'OCV Resampling Interval (seconds)',
                     'Cell ID (for folder scan)', 'Membrane Thickness (µm, 0 = skip)', 'H_UPD Lower Bound (V vs RHE)',
                     'Temperature (°C)', 'EIS Reference Voltage (V, blank=skip)', 'Tafel Region j_min (A/cm²)',
                     'Cycle to Analyze', ''].map(x => { const w = f.lkFieldWords(x); return `${w.name}|${w.unit}`; }),
     ['Geometric area|cm²', 'Cathode Pt loading|mg/cm²', 'OCV resampling interval|s', 'Cell ID|',
      'Membrane thickness|µm', 'H_UPD lower bound|V vs RHE', 'Temperature|°C', 'EIS reference voltage|V',
      'Tafel region j_min|A/cm²', 'Cycle to analyze|', '|']);
  eq('a value with its unit', [f.lkValueText(25, 'cm²'), f.lkValueText(0.1 + 0.2, ''), f.lkValueText('a2', ''),
                               f.lkValueText('60', 's')], ['25 cm²', '0.3', 'a2', '60 s']);
  eq('lists as words', [f.lkAnd([]), f.lkAnd(['a']), f.lkAnd(['a', '', 'b']), f.lkAnd(['a', 'b', 'c'])],
     ['', 'a', 'a and b', 'a, b and c']);
  eq('a person by name, else their email\'s first part', [f.lkPerson(PARK, PEOPLE), f.lkPerson('x.y@z.co', PEOPLE),
                                                         f.lkPerson('', PEOPLE)], ['J. Park', 'x.y', '']);

  // ── whose ──
  eq('mine: analysed or claimed', RUNS.map(r => f.lkIsMine(r, ME)), [true, true, false, false, true, false, true]);
  eq('nobody signed in: nothing is mine', f.lkIsMine(RUNS[0], null), false);
  eq('claimable: nobody recorded or claiming', RUNS.map(r => f.lkClaimable(r)), [false, false, false, true, false, false, false]);
  eq('the search matches as Recall\'s does', [f.lkMatches('270108_CT9-S1-BOL', 'ct9'), f.lkMatches('270108_CT9-S1-BOL', 'zz|S1-'),
                                               f.lkMatches('270108_CT9-S1-BOL', ' | '), f.lkMatches('270108', 'ct9')],
     [true, true, true, false]);

  // ── the list ──
  let g = f.lkListGroups(RUNS, 'ct9', ME, 'fc', inFam);
  eq('yours first, newest first; then the others', [g.yours.map(r => r.sample_name), g.others.map(r => r.sample_name)],
     [['270109_CT9-S2-BOL', '270108_CT9-S1-BOL', '261120_CT9-S0-Cond'], ['270105_CT9-S3-BOL', '261124_CT9-S0-BOL']]);
  g = f.lkListGroups(RUNS, '', ME, 'fc', inFam);
  eq('nothing typed: only yours', [g.yours.length, g.others.length], [4, 0]);
  g = f.lkListGroups(RUNS, 'EL4', ME, 'fc', inFam);
  eq('the other family left out', [g.yours.length, g.others.length], [0, 0]);
  g = f.lkListGroups(RUNS, 'EL4', ME, 'elx', inFam);
  eq('the form\'s own family in', g.others.map(r => r.sample_name), ['261119_EL4-A1']);
  g = f.lkListGroups(RUNS, 'ct9', null, 'fc', inFam);
  eq('nobody signed in: one list', [g.yours.length, g.others.map(r => r.sample_name)],
     [0, ['270109_CT9-S2-BOL', '270108_CT9-S1-BOL', '270105_CT9-S3-BOL', '261124_CT9-S0-BOL', '261120_CT9-S0-Cond']]);
  const many = Array.from({ length: 9 }, (_, i) => run(`2612${10 + i}_M${i}`, `2026-12-${10 + i}T10:00:00Z`, { by: [ALEX] }));
  g = f.lkListGroups(many, 'M', ME, 'fc', inFam);
  eq('at most six of each, the rest counted', [g.yours.length, g.moreYours, g.yours[0].sample_name], [6, 3, '261218_M8']);
  const tie = [run('B', '2027-01-01T00:00:00Z', { by: [ALEX] }), run('A', '2027-01-01T00:00:00Z', { by: [ALEX] })];
  eq('a tie on time: by name', f.lkListGroups(tie, '', ME, '', null).yours.map(r => r.sample_name), ['A', 'B']);

  // ── a row ──
  eq('my row: script, when, stand', f.lkRowMeta(RUNS[0], ME, PEOPLE, NOW27, label),
     'Fuel Cell Performance Analysis · analysed 8 Jan · FCTS 3');
  eq('someone else\'s: by whom', f.lkRowMeta(RUNS[2], ME, PEOPLE, NOW27, label),
     'Fuel Cell Performance Analysis · analysed 5 Jan by J. Park · FCTS 2');
  eq('a claim of mine', f.lkRowMeta(RUNS[4], ME, PEOPLE, NOW27, label),
     'Fuel Cell Performance Analysis · analysed 20 Nov 2026 · claimed by you · FCTS 3');
  eq('someone else\'s claim, no stand', f.lkRowMeta(RUNS[5], ME, PEOPLE, NOW27, label),
     'Electrolyzer Pol Curve · analysed 19 Nov 2026 · claimed by J. Park');
  eq('last analysed by me after someone else: no "by"', f.lkRowMeta(RUNS[6], ME, PEOPLE, NOW27, null),
     'Fuel Cell Full Analysis · analysed 3 Nov 2026 · FCTS 3');
  eq('nobody signed in: who, named', f.lkRowMeta(RUNS[0], null, PEOPLE, NOW27, null),
     'Fuel Cell Full Analysis · analysed 8 Jan by Alex Kim · FCTS 3');
  eq('nobody signed in: no claim is said, anyone\'s', [f.lkRowMeta(RUNS[4], null, PEOPLE, NOW27, null),
                                                       f.lkRowMeta(RUNS[5], null, PEOPLE, NOW27, null)],
     ['Fuel Cell Full Analysis · analysed 20 Nov 2026 · FCTS 3', 'Electrolyzer Pol Curve · analysed 19 Nov 2026']);

  // ── the plan ──
  let p = f.lkFillPlan(S_NEW, FULL, {});
  eq('a fill sets the form\'s settings, never the name, image format or stand',
     [p.set, p.filled, p.notRecorded], [{ geo_area: '25', loading: '0.25', interval_s: '60' },
                                         ['geo_area', 'loading', 'interval_s'], []]);
  p = f.lkFillPlan(S_OLD, FULL, {});
  eq('not recorded: left', [p.filled, p.notRecorded], [['geo_area', 'loading'], ['interval_s']]);
  p = f.lkFillPlan({ fields: { geo_area: { status: 'disagree', values: [5, 25] }, cycle: { status: 'run', value: 'first' },
                               v_low: { status: 'run', value: 0.08 } } }, ECSA, {});
  eq('disagreeing results, a choice the form lacks, a number',
     [p.disagree, p.skipped, p.set], [['geo_area'], ['cycle'], { v_low: '0.08' }]);
  p = f.lkFillPlan({ fields: { cycle: { status: 'results', value: 'last' } } }, ECSA, {});
  eq('a choice the form has', p.set, { cycle: 'last' });
  eq('no settings at all', f.lkFillPlan(null, FULL, {}).notRecorded, ['geo_area', 'loading', 'interval_s']);

  // ── where it came from ──
  eq('one run', f.lkFrom(S_NEW, f.lkFillPlan(S_NEW, FULL, {}), NOW26), 'from its 8 Jan 2027 run');
  eq('the stored results', f.lkFrom(S_OLD, f.lkFillPlan(S_OLD, FULL, {}), NOW26), 'from its stored results');
  const mixed = { fields: { geo_area: { status: 'run', value: 5, at: '2027-01-02T00:00:00Z' },
                            loading: { status: 'results', value: 0.4, analyses: ['ecsa'] } } };
  eq('both', f.lkFrom(mixed, f.lkFillPlan(mixed, FULL, {}), NOW27), 'from its runs and stored results');
  const two = { fields: { geo_area: { status: 'run', value: 5, at: '2027-01-02T00:00:00Z' },
                          loading: { status: 'run', value: 0.4, at: '2026-12-22T00:00:00Z' } } };
  eq('two runs: the latest', f.lkFrom(two, f.lkFillPlan(two, FULL, {}), NOW27), 'from its runs (the latest 2 Jan)');
  eq('nothing', f.lkFrom({ fields: {} }, f.lkFillPlan({ fields: {} }, FULL, {}), NOW27), '');
  eq('results named by analysis', f.lkResultsWord(['ecsa', 'eis', 'ecsa'], ana), 'its ECSA and EIS results');

  // ── the box ──
  const ctx = (extra) => Object.assign({ fields: FULL, script: 'Fuel Cell Full Analysis', scriptLabel: label, me: ME,
                                         people: PEOPLE, mode: 'sample', own: '', hasStand: true,
                                         standText: 'Keep stored stand, which is FCTS 3', imageText: 'PNG', label: ana,
                                         current: { interval_s: '60' } }, extra || {});
  let b = f.lkBoxLines(S_NEW, f.lkFillPlan(S_NEW, FULL, {}), ctx());
  eq('the box: title, meta, lines, buttons',
     [b.title, b.meta, b.lines, b.buttons],
     ['Filled from 270108_CT9-S1-BOL', 'Fuel Cell Performance Analysis · analysed 8 Jan 2027 by you',
      [['Filled', 'Geometric area 25 cm² · Cathode Pt loading 0.25 mg/cm² · OCV resampling interval 60 s'],
       ['Unchanged', 'Image format PNG · Test stand: Keep stored stand, which is FCTS 3'],
       ['Name', 'This run is added to the stored sample. Results for an analysis and step it already holds are replaced; the rest are kept.']],
      [['undo', 'Undo']]]);
  b = f.lkBoxLines(S_NEW, f.lkFillPlan(S_NEW, FULL, {}), ctx({ standWas: 'FCTS 2' }));
  eq('a stand the pick changed is said, not counted unchanged', [b.lines[1], b.lines[2]],
     [['Unchanged', 'Image format PNG'], ['Changed', 'Test stand: Keep stored stand, which is FCTS 3, from FCTS 2']]);
  b = f.lkBoxLines(S_NEW, f.lkFillPlan(S_NEW, DUR, {}), ctx({ fields: DUR, script: 'FC Durability' }));
  eq('FC Durability: its run replaces every durability measurement', b.lines[b.lines.length - 1],
     ['Name', 'This run is added to the stored sample. As an FC Durability run it replaces every durability '
      + 'measurement the sample holds; its other results are kept.']);
  b = f.lkBoxLines(S_NEW, f.lkFillPlan(S_NEW, FULL, {}), ctx({ own: '', mode: 'own' }));
  eq('the name cleared after a pick', [b.lines[b.lines.length - 1], b.buttons],
     [['Name', 'None yet: type one, or use the stored sample’s.'], [['sample', 'Use 270108_CT9-S1-BOL instead'], ['undo', 'Undo']]]);
  eq('"your" name: the one held before the search; a search term never; a dated name typed when none was held, '
     + 'or beside the one held',
     [f.lkOwnNames('270112_CT9-S3', 'ct9', 'S'), f.lkOwnNames('', 'ct9', 'S'), f.lkOwnNames('', 'ct9-s1', 'S'),
      f.lkOwnNames(' ', '', 'S'), f.lkOwnNames('', '270108_CT9-S1', '270108_CT9-S1-BOL'),
      f.lkOwnNames('270112_CT9-S3', '270108_CT9-S1', 'S'), f.lkOwnNames('270112_CT9-S3', '270109', 'S'),
      f.lkOwnNames('', '270109', 'S'), f.lkOwnNames('270112_CT9-S3', '271345_X', 'S'),
      f.lkOwnNames('x', '270108_CT9-S1-BOL', '270108_CT9-S1-BOL'), f.lkOwnNames('270108_CT9-S1', '270108_CT9-S1', 'S')],
     [{ own: '270112_CT9-S3', also: '' }, { own: '', also: '' }, { own: '', also: '' },
      { own: '', also: '' }, { own: '270108_CT9-S1', also: '' },
      { own: '270112_CT9-S3', also: '270108_CT9-S1' }, { own: '270112_CT9-S3', also: '' },
      { own: '', also: '' }, { own: '270112_CT9-S3', also: '' },
      { own: 'x', also: '' }, { own: '270108_CT9-S1', also: '' }]);
  b = f.lkBoxLines(S_NEW, f.lkFillPlan(S_NEW, FULL, {}), ctx({ own: '270112_CT9-S3', also: '270108_CT9-S1' }));
  eq('both offered back, the one held first', b.buttons,
     [['own', 'Use 270112_CT9-S3 instead'], ['also', 'Use 270108_CT9-S1 instead'], ['undo', 'Undo']]);
  b = f.lkBoxLines(S_NEW, f.lkFillPlan(S_NEW, FULL, {}), ctx({ own: '270112_CT9-S1-p2' }));
  eq('a name held before the search is offered back', b.buttons, [['own', 'Use 270112_CT9-S1-p2 instead'], ['undo', 'Undo']]);
  b = f.lkBoxLines(S_NEW, f.lkFillPlan(S_NEW, FULL, {}), ctx({ own: '270108_CT9-S1-BOL' }));
  eq('not the sample\'s own name', b.buttons, [['undo', 'Undo']]);
  b = f.lkBoxLines(S_NEW, f.lkFillPlan(S_NEW, FULL, {}), ctx({ own: '270112_CT9-S1-p2', mode: 'own' }));
  eq('keeping one\'s own name: a new sample, asked for its stand',
     [b.title, b.lines[b.lines.length - 1], b.buttons],
     ['Settings from 270108_CT9-S1-BOL',
      ['Name', '270112_CT9-S1-p2 is a new sample. Choose the stand it ran on: a new sample has no stored stand to keep.'],
      [['sample', 'Use 270108_CT9-S1-BOL instead'], ['undo', 'Undo']]]);
  b = f.lkBoxLines(S_NEW, f.lkFillPlan(S_NEW, FULL, {}), ctx({ own: '261124_CT9-S0-BOL', mode: 'own', stored: true, hasStand: false }));
  eq('one\'s own name stored already: added to it', b.lines[b.lines.length - 1],
     ['Name', '261124_CT9-S0-BOL: this run is added to that stored sample, with these settings.']);
  b = f.lkBoxLines(S_OLD, f.lkFillPlan(S_OLD, FULL, {}), ctx());
  eq('a sample from before: read from its results; the interval left at its value',
     [b.meta, b.lines[0], b.lines[2]],
     ['Fuel Cell Performance Analysis · analysed 24 Nov 2026',
      ['Filled', 'Geometric area 25 cm² · Cathode Pt loading 0.25 mg/cm², read from its ECSA and EIS results'],
      ['Not recorded', 'OCV resampling interval: left at 60 s, as the form had it']]);
  b = f.lkBoxLines(S_OLD, f.lkFillPlan(S_OLD, FULL, {}), ctx({ current: {} }));
  eq('not recorded, no value to name', b.lines[2], ['Not recorded', 'OCV resampling interval: left as the form had them']);
  b = f.lkBoxLines(S_NEW, f.lkFillPlan(S_NEW, DUR, {}), ctx({ fields: DUR, script: 'FC Durability' }));
  eq('another script\'s form: its settings not recorded, and why', b.lines[2],
     ['Not recorded', 'The other 10 settings: this sample has no Fuel Cell Durability run, so they stay as the form had them']);
  const ranDur = Object.assign({}, S_NEW, { runs: S_NEW.runs.concat([{ at: 'x', script: 'FC Durability', by: '' }]) });
  b = f.lkBoxLines(ranDur, f.lkFillPlan(ranDur, DUR, {}), ctx({ fields: DUR, script: 'FC Durability' }));
  eq('it ran that script: they weren\'t recorded', b.lines[2],
     ['Not recorded', 'The other 10 settings: they weren’t recorded, so they stay as the form had them']);
  const dis = { name: 'S', last: {}, fields: { geo_area: { status: 'disagree', values: [5, 25] },
                                                cycle: { status: 'run', value: 'first' } } };
  b = f.lkBoxLines(dis, f.lkFillPlan(dis, ECSA, {}), ctx({ fields: ECSA, imageText: '', hasStand: false }));
  eq('nothing filled; disagreeing results; a choice the form lacks',
     b.lines.slice(0, 3), [['Filled', 'Nothing: none of this form’s settings were recorded for this sample'],
                           ['Not filled', 'Geometric area: its results disagree (5 and 25 cm²), so it was left as the form had it'],
                           ['Not filled', 'Cycle to analyze: the form has no such choice now']]);
  b = f.lkBoxLines(Object.assign({}, S_NEW, { last: { at: '2027-01-05T11:00:00Z', script: 'X', by: PARK } }),
                   f.lkFillPlan(S_NEW, FULL, {}), ctx());
  eq('analysed by someone else, by name', b.meta, 'X · analysed 5 Jan 2027 by J. Park');

  // ── the foot ──
  let t = f.lkFootLines(S_NEW, f.lkFillPlan(S_NEW, FULL, {}), { fields: FULL, hasStand: true, now: NOW27 });
  eq('the foot: what it fills, from when, and its name',
     [t.head, t.chips, t.tail], ['would fill, from its 8 Jan run',
                                 ['Geometric area 25 cm²', 'Cathode Pt loading 0.25 mg/cm²', 'OCV resampling interval 60 s'],
                                 'and its name: this run would be added to that sample, which stays on FCTS 3.']);
  t = f.lkFootLines({ fields: {}, stand: '' }, f.lkFillPlan({ fields: {} }, FULL, {}), { fields: FULL, hasStand: false });
  eq('nothing recorded; no stand', [t.head, t.chips, t.tail],
     ['would fill nothing but its name: none of this form’s settings were recorded', [],
      'and its name: this run would be added to that sample.']);
  t = f.lkFootLines(S_NEW, f.lkFillPlan(S_NEW, FULL, {}), { fields: FULL, hasStand: false, now: NOW27 });
  eq('a form with no stand says nothing of the sample\'s', t.tail, 'and its name: this run would be added to that sample.');

  // ── the menu, the strip ──
  const fam = s => (/^Electrolyzer/.test(s) ? 'elx' : 'fc');
  const fams = r => new Set([r.fam || 'fc']);
  const MENU = ['FC Durability', 'Fuel Cell Full Analysis', 'Electrolyzer Pol Curve', 'Electrolyzer Durability'];
  eq('its family\'s scripts, its last first', f.lkMenuScripts(RUNS[0], MENU, fam, fams),
     ['Fuel Cell Full Analysis', 'FC Durability']);
  eq('an electrolyzer\'s', f.lkMenuScripts(RUNS[5], MENU, fam, fams), ['Electrolyzer Pol Curve', 'Electrolyzer Durability']);
  eq('no family known: every script', f.lkMenuScripts({ script: 'X' }, MENU, null, null), MENU);
  eq('the strip: claimable', f.lkStrip(RUNS[3], ME, PEOPLE),
     { kind: 'claim', text: 'Who ran this wasn’t recorded: it was stored before the portal kept that.' });
  eq('mine', f.lkStrip(RUNS[4], ME, PEOPLE),
     { kind: 'mine', text: 'Claimed by you on 12 Jan 2027. It counts as yours in the name search and under Me in Analysed by. '
       + 'Only the admin can take a claim back.' });
  eq('someone else\'s', f.lkStrip(RUNS[5], ME, PEOPLE), { kind: 'theirs', text: 'Claimed by J. Park on 9 Jan 2027.' });
  eq('none: who ran it is recorded, or nobody is signed in', [f.lkStrip(RUNS[0], ME, PEOPLE), f.lkStrip(RUNS[3], null, PEOPLE)],
     [null, null]);
  eq('what a claim said', f.lkClaimedText({ claimed: [{ key: 'a' }, { key: 'b' }],
                                            refused: [{ key: 'c', sample_name: 'C', reason: 'claimed by J. Park' }] }),
     'Claimed 2 samples. Only the admin can take a claim back. Not claimed: C (claimed by J. Park).');
  eq('one, and nothing', [f.lkClaimedText({ claimed: [{ key: 'a' }] }), f.lkClaimedText({})],
     ['Claimed 1 sample. Only the admin can take a claim back.', 'Nothing was claimed.']);
  eq('claimed, but the index not written', f.lkClaimedText({ claimed: [{ key: 'a' }, { key: 'b' }], index_error: 'HTTP 502' }),
     'Claimed 2 samples. Only the admin can take a claim back. The list of samples couldn’t be updated (HTTP 502): '
     + 'claim them again to finish.');

  // ── a sample-table row's line ──
  const rf = { own: 'CT9-S5', settings: S_NEW, plan: f.lkFillPlan(S_NEW, FULL, {}) };
  let rl = f.lkRowLine(rf, '270108_CT9-S1-BOL', 'S5-run', FULL);
  eq('a row with the sample\'s name: its line, its own name offered, Undo', [rl.text, rl.buttons],
     ['S5-run: the name and settings of 270108_CT9-S1-BOL (Geometric area 25 cm² · Cathode Pt loading 0.25 mg/cm² · '
      + 'OCV resampling interval 60 s).', [['own', 'Use CT9-S5 instead'], ['undo', 'Undo']]]);
  rl = f.lkRowLine(rf, 'CT9-S5', 'S5-run', FULL);
  eq('a row keeping its own name', [rl.text, rl.buttons],
     ['S5-run: the settings of 270108_CT9-S1-BOL (Geometric area 25 cm² · Cathode Pt loading 0.25 mg/cm² · OCV '
      + 'resampling interval 60 s), under the name CT9-S5.', [['sample', 'Use 270108_CT9-S1-BOL instead'], ['undo', 'Undo']]]);
  rl = f.lkRowLine(Object.assign({}, rf, { own: '270108_CT9-S1-BOL', plan: f.lkFillPlan({ fields: {} }, FULL, {}) }),
                   '270108_CT9-S1-BOL', 'S5-run', FULL);
  eq('nothing recorded; its own name the sample\'s: only Undo', [rl.text, rl.buttons],
     ['S5-run: the name and settings of 270108_CT9-S1-BOL (none of this form’s settings were recorded).', [['undo', 'Undo']]]);

  // ── the other family's form ──
  eq('a fill carries to its own family\'s forms only', [f.lkFits(['fc'], 'FC Durability'), f.lkFits(['fc'], 'Electrolyzer Pol Curve'),
                                                         f.lkFits(['fc', 'elx'], 'Electrolyzer Pol Curve'), f.lkFits([], 'X'),
                                                         f.lkFits(['fc'], '')], [true, false, true, true, false]);
  eq('and says so', [f.lkDropText('270108_CT9-S1-BOL', ['fc'], 'Electrolyzer Pol Curve', label),
                     f.lkDropText('261119_EL4-A1', ['elx'], 'FC Durability', label)],
     ['Not filled from 270108_CT9-S1-BOL: it is a fuel-cell sample, and Electrolyzer Pol Curve is an electrolyzer '
      + 'analysis. The name is as it was before the search.',
      'Not filled from 261119_EL4-A1: it is an electrolyzer sample, and Fuel Cell Durability is a fuel-cell analysis. '
      + 'The name is as it was before the search.']);

  // ── the settings read, read afresh when the entry changes ──
  const e0 = run('A', '2027-01-08T10:00:00Z', { by: [ALEX] });
  eq('an entry\'s stamp moves with a push, a rename, a stand, who, a claim, an Admin edit of its build; not with nothing',
     [f.lkEntryStamp(e0) === f.lkEntryStamp(Object.assign({}, e0)),
      ...[{ timestamp: 'x' }, { sample_name: 'B' }, { stand: 'FCTS 1' }, { by: [PARK] }, { claims: [{ e: PARK, at: 'x' }] },
          { build: { at: 'x', admin: true, values: { membrane: 'BM-1' } } }]
        .map(x => f.lkEntryStamp(e0) !== f.lkEntryStamp(Object.assign({}, e0, x)))],
     [true, true, true, true, true, true, true]);
  const was = [e0, run('C', '2027-01-08T10:00:00Z'), run('D', '2027-01-08T10:00:00Z')];
  const now = [Object.assign({}, e0, { sample_name: 'A-renamed' }), run('C', '2027-01-08T10:00:00Z')];
  f.settings.clear();
  ['K-A', 'K-C', 'K-D'].forEach(k => { f.settings.set(k + '\u0000FC Durability', 1); f.settings.set(k + '\u0000Fuel Cell Full Analysis', 2); });
  f.lkForgetSettings(was, now);
  eq('the list read again: the settings of a sample renamed or gone are dropped, the rest kept', [...f.settings.keys()],
     ['K-C\u0000FC Durability', 'K-C\u0000Fuel Cell Full Analysis']);

  // ── Admin › Claims ──
  const rows = [{ key: 'K4', sample_name: '261124_CT9-S0-BOL', e: ALEX, name: 'Alex Kim', at: '2027-01-12' },
                { key: 'K5', sample_name: '261120_CT9-S0-Cond', e: ALEX, name: 'Alex Kim', at: '2027-01-12' },
                { key: 'K6', sample_name: '261119_EL4-A1', e: PARK, name: '', at: '2027-01-09' }];
  const st = { rows, ticks: new Set([f.admClaimId(rows[0])]), person: '', q: '' };
  eq('every claim listed', f.admClaimsVisible(st).length, 3);
  eq('by person', f.admClaimsVisible(Object.assign({}, st, { person: PARK })).map(r => r.key), ['K6']);
  eq('by sample', f.admClaimsVisible(Object.assign({}, st, { q: 'cond' })).map(r => r.key), ['K5']);
  eq('the people, named and counted', f.admClaimsPeople(rows), [{ e: ALEX, name: 'Alex Kim', n: 2 }, { e: PARK, name: 'j.park', n: 1 }]);
  eq('one ticked', [f.admClaimsSummary(st), f.admClaimsItems(st)],
     ['1 ticked: Alex Kim’s claim on 261124_CT9-S0-BOL.', [{ key: 'K4', e: ALEX }]]);
  eq('none ticked; two', [f.admClaimsSummary(Object.assign({}, st, { ticks: new Set() })),
                          f.admClaimsSummary(Object.assign({}, st, { ticks: new Set(rows.slice(1).map(f.admClaimId)) }))],
     ['Tick the claims to take back.', '2 ticked.']);
}

checks(PAGE);

const PAGE_MUTANTS = [
  ['a day always with its year', '  return Number(m[1]) === year ? day : `${day} ${m[1]}`;', '  return `${day} ${m[1]}`;'],
  ['a unit taken from a phrase', "    if (first && !/^[a-z]{3,}\\s/.test(first)) unit = first === 'seconds' ? 's' : first;",
   "    if (first) unit = first === 'seconds' ? 's' : first;"],
  ['words not in sentence case', "(i === 0 || /[A-Z].*[A-Z]|\\d|_|^Pt$|^Tafel$/.test(w)) ? w : w.toLowerCase()",
   "true ? w : w.toLowerCase()"],
  ['a claim not counted as mine', '  return lkBy(entry).includes(me.email) || lkClaims(entry).some(c => c.e === me.email);',
   '  return lkBy(entry).includes(me.email);'],
  ['a claimed sample claimable', '  return !!entry && !lkBy(entry).length && !lkClaims(entry).length;',
   '  return !!entry && !lkBy(entry).length;'],
  ['the alternatives not split', "  const q = String(query || '').toLowerCase().split('|').map(x => x.trim()).filter(Boolean);",
   "  const q = [String(query || '').toLowerCase().trim()].filter(Boolean);"],
  ['the family not checked', '(!fam || !inFam || inFam(r, fam))', '(true)'],
  ['oldest first', "  const newest = (a, b) => String(b.timestamp || '').localeCompare(String(a.timestamp || ''))",
   "  const newest = (a, b) => String(a.timestamp || '').localeCompare(String(b.timestamp || ''))"],
  ['others listed with nothing typed', '  if (!q && me) others = [];', ''],
  ['no cap', '  return { yours: yours.slice(0, LK_MAX), others: others.slice(0, LK_MAX),',
   '  return { yours: yours, others: others,'],
  ['"by" for my own runs', "  if (last && !(me && last === me.email)) when +=", '  if (last) when +='],
  ['a claim of mine not said', "  if (me && mineClaim && !by.includes(me.email)) parts.push('claimed by you');", ''],
  ['claims said with no sign-in', '  else if (me && !by.length && lkClaims(entry).length && !mineClaim)',
   '  else if (!by.length && lkClaims(entry).length && !mineClaim)'],
  ['a changed stand counted unchanged', '  if (c.hasStand && !c.standWas) unchanged.push(', '  if (c.hasStand) unchanged.push('],
  ['a changed stand not said', "  if (c.hasStand && c.standWas) out.lines.push(['Changed',", "  if (false) out.lines.push(['Changed',"],
  ['FC Durability told the general rule', "    out.lines.push(['Name', c.script === LK_DURABILITY", "    out.lines.push(['Name', false"],
  ['no name taken for a new sample\'s', "    out.lines.push(['Name', !c.own ? 'None yet", "    out.lines.push(['Name', false ? 'None yet"],
  ['a row\'s own name read as the sample\'s', '  const text = cur === sample ? `${folder}: the name and settings',
   '  const text = true ? `${folder}: the name and settings'],
  ['a row offered the sample\'s own name back', "  else if (fill.own && fill.own !== sample) buttons.push(['own',",
   "  else if (fill.own) buttons.push(['own',"],
  ['a dated name typed not taken for a name', "  return { own: named ? t : '', also: '' };", "  return { own: '', also: '' };"],
  ['a search term taken for a name', "  return { own: named ? t : '', also: '' };", "  return { own: t, also: '' };"],
  ['a bare date taken for a name', "/^\\d{6}[_-]\\S/.test(t) && ", ''],
  ['a dated name typed not offered beside the one held', "  if (b) return { own: b, also: named && t !== b ? t : '' };",
   "  if (b) return { own: b, also: '' };"],
  ['a dated name typed put before the one held', "  if (b) return { own: b, also: named && t !== b ? t : '' };",
   "  if (b) return { own: named && t !== b ? t : b, also: named && t !== b ? b : '' };"],
  ['the second name not offered', "    if (c.also && c.also !== name && c.also !== c.own) out.buttons.push(['also',",
   "    if (false) out.buttons.push(['also',"],
  ['an index not written kept quiet', '  if (res && res.index_error) parts.push(', '  if (false) parts.push('],
  ['a fill carried to the other family', '  return !!script && (!(fams || []).length || fams.includes(lkFamilyOfScript(script)));',
   '  return !!script;'],
  ['"a" before a vowel', "function lkA(word) { return /^[aeiou]/i.test(String(word || '')) ? 'an' : 'a'; }",
   "function lkA(word) { return 'a'; }"],
  ['a stamp blind to a rename', "e.n_jobs || '', e.sample_name || '', e.stand || '',", "e.n_jobs || '', e.stand || '',"],
  ['a stamp blind to an Admin edit', 'lkClaims(e), e.build || null]);', 'lkClaims(e)]);'],
  ['a stamp blind to claims', '                         lkBy(e), lkClaims(e), e.build || null]);', '                         lkBy(e), e.build || null]);'],
  ['a changed entry\'s settings kept', '    if (!now.has(key) || now.get(key) !== was.get(key)) LK_SETTINGS.delete(k);',
   '    if (!now.has(key)) LK_SETTINGS.delete(k);'],
  ['a gone entry\'s settings kept', '    if (!now.has(key) || now.get(key) !== was.get(key)) LK_SETTINGS.delete(k);',
   '    if (now.has(key) && now.get(key) !== was.get(key)) LK_SETTINGS.delete(k);'],
  ['the name filled as a setting', "    if (!key || LK_NEVER.includes(key)) return;", '    if (!key) return;'],
  ['a choice the form lacks set', "        if (!opts.includes(text)) { plan.skipped.push(key); return; }", ''],
  ['results not filled', "    if (g.status === 'run' || g.status === 'results') {", "    if (g.status === 'run') {"],
  ['disagreement filled as not recorded', "    } else if (g.status === 'disagree') {", "    } else if (false) {"],
  ['the run\'s date not the latest', "  if (runs.length) return `from its runs (the latest ${lkDay(runs[runs.length - 1], now)})`;",
   "  if (runs.length) return `from its runs (the latest ${lkDay(runs[0], now)})`;"],
  ['the own name offered when it is the sample\'s', "    if (c.own && c.own !== name) out.buttons.push",
   "    if (c.own) out.buttons.push"],
  ['the stand not asked for', "${c.hasStand ? ' Choose the stand it ran on: a new sample has no stored stand to keep.' : ''}", ''],
  ['"no run of this script" always', "    const ran = ((settings && settings.runs) || []).some(r => r.script === c.script);",
   '    const ran = false;'],
  ['results not said to be results', '    out.lines.push([\'Filled\', results.length && results.length === plan.filled.length',
   '    out.lines.push([\'Filled\', false'],
  ['who as an email', "  const who = last.by ? (c.me && last.by === c.me.email ? 'you' : (last.by_name || lkPerson(last.by, c.people))) : '';",
   "  const who = last.by ? (c.me && last.by === c.me.email ? 'you' : last.by) : '';"],
  ['the stand in the foot when the form has none', "(c.hasStand && stand ? `, which stays on ${stand}.` : '.')",
   "(stand ? `, which stays on ${stand}.` : '.')"],
  ['the other family offered', "  const list = (menu || []).filter(s => !fams || !familyOf || !familyOf(s) || fams.has(familyOf(s)));",
   '  const list = (menu || []).slice();'],
  ['the last script not first', '  return list.slice().sort((a, b) => (b === last) - (a === last));', '  return list.slice();'],
  ['a recorded sample offered to claim', "  if (!lkBy(entry).length) return { kind: 'claim',", "  if (true) return { kind: 'claim',"],
  ['someone else\'s claim taken for mine', '  const mine = claims.find(c => c.e === me.email);', '  const mine = claims[0];'],
  ['the person filter ignored', '  return (st.rows || []).filter(r => (!st.person || r.e === st.person)',
   '  return (st.rows || []).filter(r => (true)'],
  ['ticked claims of others sent', '  return (st.rows || []).filter(r => st.ticks.has(admClaimId(r))).map(r => ({ key: r.key, e: r.e }));',
   '  return (st.rows || []).map(r => ({ key: r.key, e: r.e }));'],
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
