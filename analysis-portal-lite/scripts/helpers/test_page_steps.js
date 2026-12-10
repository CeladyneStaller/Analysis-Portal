/* Offline harness for how the page reads steps (app/templates/index.html; December 4, 2026): the protocol's
   steps run a to z, then za to zz, then zza to zzz, and the page reads them as the index and FC Durability do
   (record.STEP_LETTERS). The page's own functions, taken from its source and run headless: parseStepOf (a step
   in a plot name or label), stationStepLetter and stepLetterFolderOrder (Identify Folders' order),
   labelInName and plotMetrics (which summary row goes with which plot). Then small breaks of them that these
   checks must catch.

   December 9, 2026: a row's label is looked for in the name a plot's script wrote, the job's prefix taken off
   (ownPlotName, as record.reading_name does): a job with no sample name is named for its first file, whose label
   was in every plot's name, so that file's row went with every plot. The prefix ends after the name's one short
   label between hyphens; any other name, and an electrolyzer script's, is read whole, as before. A name is read
   by itself alone, never with the record's sample name, which a rename or a merge changes.

   Run:  node scripts/helpers/test_page_steps.js */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const PAGE = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'templates', 'index.html'), 'utf8');
const RECORD = fs.readFileSync(path.join(__dirname, 'record.py'), 'utf8');

let pass = 0, fail = 0, quiet = false, failed = false;
function eq(label, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { if (!quiet) pass++; return; }
  failed = true;
  if (!quiet) { fail++; console.log('  FAIL ' + label + '\n       got:  ' + g + '\n       want: ' + w); }
}

/* a top-level function of the page, by name, its body matched brace for brace */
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
/* a top-level const of the page, to the end of its statement */
function constSrc(page, name) {
  const i = page.indexOf(`\nconst ${name} =`);
  if (i < 0) throw new Error('no const ' + name);
  return page.slice(i + 1, page.indexOf(';\n', i) + 1);
}

/* the page's step readers in a context of their own; the run detail's readouts and the registry are stood in
   for: a plot's own readouts none, a row's values its numbers as they are */
function load(page) {
  const src = ['STEP_LETTERS', 'FCD_STEP_LETTERS', 'STEP_IN_NAME_RE', 'STEP_TOKEN_RE', 'FCD_STEP_TOKEN_RE',
               'FCD_NUM', 'FCD_TRH_RE', 'OUTPUT_SHORTS', 'OUTPUT_ELX_SHORTS']
    .map(n => constSrc(page, n)).join('\n') + '\n'
    + ['parseStepOf', 'ownPlotName', 'labelInName', 'stationStepLetter', 'naturalCompare', 'stepLetterFolderOrder',
       'summaryRows', 'rdReconcile', 'rdLay', 'plotMetrics'].map(n => fnSrc(page, n)).join('\n') + '\n'
    + `function rdReadouts() { return {}; }
       function rdRowValues(a, row) {
         const out = {};
         Object.keys(row).forEach(k => { if (typeof row[k] === 'number') out[k] = { value: row[k], unit: '' }; });
         return out;
       }
       this.out = { STEP_LETTERS, FCD_STEP_LETTERS, OUTPUT_SHORTS, OUTPUT_ELX_SHORTS, parseStepOf, ownPlotName, labelInName,
                    stationStepLetter, stepLetterFolderOrder, plotMetrics };`;
  const ctx = {};
  vm.runInNewContext(src, ctx);
  return ctx.out;
}

const TAIL = '_SYN-S1_PolarizationCurve_80Cell-95RH_0.2WH2-0.2WA';
const PAST_Z = ['y5', 'z12', 'za3', 'zb10', 'zy4', 'zz7', 'zza1', 'zzb2', 'zzz2', 'zzza1', 'z3b', 'za3b', 'zz1b', 'zza12c'];

function checks(page) {
  let P;
  try { P = load(page); } catch (e) { eq('the page\'s step readers load: ' + e.message, false, true); return; }

  /* the same letters as the index's */
  const py = n => (new RegExp(`^${n} = r'([^']*)'$`, 'm').exec(RECORD) || [])[1];
  eq('the page reads a step\'s letters as record.STEP_LETTERS does, a .fcd step\'s as '
     + 'record.FCD_STEP_LETTERS', [P.STEP_LETTERS, P.FCD_STEP_LETTERS],
     [py('STEP_LETTERS'), py('FCD_STEP_LETTERS')]);

  /* parseStepOf: a step in a plot name or a label */
  eq('parseStepOf: a station step past z is a step, however far the protocol runs',
     PAST_Z.map(s => P.parseStepOf(`261008_SYN-S1-FCAnalysis-polcurve_${s}${TAIL}`)), PAST_Z);
  eq('... a Scribner step too, in the case it is written',
     ['za3', 'ZZA1', 'zzz2B'].map(s => P.parseStepOf(`ocv_${s}_Purge_25C-Dry_0o5N2-0o5N2_0kPa`)),
     ['za3', 'ZZA1', 'zzz2B']);
  const notSteps = ['Gen2', 'Rev2A', 'Ramp0', 'shutdown1', 'MEA7', 'FCS6', 'cm2', 'az3', 'aza1', 'zaz1', 'za', 'zzz'];
  eq('... but no other run of letters: sample-name fragments, words, a letter before a z',
     notSteps.map(t => P.parseStepOf(`261008_${t}_SYN-S1_OCV_80Cell-95RH`)), notSteps.map(() => ''));
  eq('... and a step after such a fragment is still found',
     P.parseStepOf('261008_SYN-S1_Rev2A_za3_OCV_80Cell-95RH'), 'za3');

  /* stationStepLetter: a step file's letters, as FC Durability reads its name */
  const csv = s => `Run/H/${s}_SYN-S1_OCV_90Cell-30RH_0.1WH2-0.1WA.csv`;
  const fcd = s => `Run/H/${s}_IV_80C-95RH_0o2H2-0o2Air_0kPa.fcd`;
  eq('stationStepLetter: a station file past z, its letters',
     ['y5', 'z12', 'za3', 'zb10', 'zz7', 'zza1', 'zzz2', 'ZZA3B', 'zzza1'].map(s => P.stationStepLetter(csv(s))),
     ['y', 'z', 'za', 'zb', 'zz', 'zza', 'zzz', 'zza', 'zzza']);
  eq('... a .fcd past z the same',
     ['y5', 'z12', 'za3', 'zz7', 'zza1', 'ZZZ2B', 'zzza1'].map(s => P.stationStepLetter(fcd(s))),
     ['y', 'z', 'za', 'zz', 'zza', 'zzz', 'zzza']);
  eq('... a .fcd with any two letters too, as before steps ran past z, but no other run of letters in either',
     ['Ramp0', 'Gen2', 'az3', 'zaz1', 'ab3', 'SD1', 'abc1'].map(s => [P.stationStepLetter(csv(s)),
                                                                       P.stationStepLetter(fcd(s))]),
     [[null, null], [null, null], [null, 'az'], [null, null], [null, 'ab'], [null, 'sd'], [null, null]]);
  eq('... nor a file that is no step file',
     [P.stationStepLetter('Run/H/za3_SYN-S1_PolarizationCurve_80Cell-95RH_0.2WH2-0.2WA_FILTERDATA.csv'),
      P.stationStepLetter('Run/H/za3_notes.csv'), P.stationStepLetter('Run/H/zza1_IV_notes.fcd')],
     [null, null, null]);

  /* stepLetterFolderOrder: Identify Folders lists the folders by their earliest step */
  const files = [];
  const add = (dir, ss) => ss.forEach(s => files.push({ path: `SynRun/${dir}/${csv(s).split('/').pop()}` }));
  add('2_Hold', ['y1', 'z1', 'z2']); add('0_Late', ['za1', 'za3', 'zb1', 'zz1']); add('1_BOL', ['a1', 'b1']);
  add('00_Last', ['zza1', 'zzz2']); add('notes', []); files.push({ path: 'SynRun/notes/readme.csv' });
  eq('Identify Folders: folders past z listed after z, by their earliest step, whatever their names; a folder '
     + 'with no step file left out',
     P.stepLetterFolderOrder(files).map(g => `${g.displayName}:${g.files.length}`),
     ['1_BOL:2', '2_Hold:3', '0_Late:4', '00_Last:2']);

  /* labelInName and plotMetrics: a row goes with the plot whose name holds its label where it starts a part
     of the name; anywhere would put a1's row on za1's plot and za1's on zza1's */
  eq('labelInName: where it starts a part of the name, never inside a later step\'s',
     [[`za1${TAIL}`, `SYN-S1-FCAnalysis-polcurve_za1${TAIL}`], [`za1${TAIL}`, `SYN-S1-FCAnalysis-polcurve_zza1${TAIL}`],
      [`a1${TAIL}`, `SYN-S1-FCAnalysis-polcurve_za1${TAIL}`], [`a1${TAIL}`, `polcurve_a1${TAIL}_tafel`],
      [`a1${TAIL}`, `a1${TAIL}`], ['fcdur', 'S-FCDurability-fcdur_timeline'], ['', 'polcurve_a1'],
      ['1_IV', 'polcurve_b11_IV'], [`za1${TAIL}`, `polcurve_zza1${TAIL}_za1${TAIL}`],
      ['a1_X', 'polcurve_éa1_X'], ['a1_X', 'polcurve_²a1_X'], ['a1_X', 'polcurve_Ra1_X']]
       .map(([l, n]) => P.labelInName(l, n)),
     [true, false, false, true, true, true, false, false, true, true, true, false]);
  const detail = { summary: [
    { Analysis: 'polcurve', Label: `zza1${TAIL}`, OCV: 0.91, HFR: 41 },
    { Analysis: 'polcurve', Label: `za1${TAIL}`, OCV: 0.93 },
    { Analysis: 'polcurve', Label: `a1${TAIL}`, OCV: 0.95, Tafel: 70 }] };
  const plot = s => ({ plot: `SYN-S1-FCAnalysis-polcurve_${s}${TAIL}`, conditions: { step: s }, values: {} });
  eq('the run detail: each step\'s plot its own row\'s values, none from an earlier step whose label it holds',
     ['a1', 'za1', 'zza1'].map(s => P.plotMetrics(detail, 'polcurve', plot(s))),
     [{ OCV: { value: 0.95, unit: '' }, Tafel: { value: 70, unit: '' } }, { OCV: { value: 0.93, unit: '' } },
      { OCV: { value: 0.91, unit: '' }, HFR: { value: 41, unit: '' } }]);
  eq('... a step-less plot (an overlay) none of theirs',
     P.plotMetrics(detail, 'polcurve', { plot: 'SYN-S1-FCAnalysis-polcurve_overlay', conditions: {}, values: {} }), {});

  /* ownPlotName: the name a plot's script wrote, the job's prefix taken off as record.reading_name takes it off */
  const tuple = n => { const t = (new RegExp(`^${n} = \\(([^)]*)\\)`, 'm').exec(RECORD) || [])[1];
                       return t ? t.split(',').map(s => s.trim().replace(/^'|'$/g, '')).filter(Boolean) : null; };
  eq('the page knows the short labels record.OUTPUT_SHORTS has, and the electrolyzer scripts\' among them',
     JSON.stringify([P.OUTPUT_SHORTS, P.OUTPUT_ELX_SHORTS]), JSON.stringify([tuple('OUTPUT_SHORTS'), tuple('_ELX_SHORTS')]));
  const E26 = 'CT9-EIS-Q4_BOL-FCAnalysis-eis_b26_S_GEIS', HOLD = 'S-FCAnalysis-ocv_c3_S_Hold-OCV-test_80Cell';
  const ELX = '260727_A1_E0-ElxPolCurve-polcurve', DUR = 'S_A1-ElxDurability-elx_dur';
  eq('ownPlotName: past the name\'s one short label between hyphens; whole with two or more, with a label the list '
     + 'lacks, or an electrolyzer script\'s; the script\'s own hyphens kept; a name with no prefix as it is',
     ['261210_CT9_Q4_BOL-FCAnalysis-ecsa_b3_S_ECSA', 'b3_S_ECSA-FCAnalysis-ecsa_b5_S_ECSA', 'FCAnalysis-ecsa_b3',
      'S-x-b2_foo-FCAnalysis-ecsa_b3', E26, HOLD, ELX, DUR, 'S_Q4-NewTool-ecsa_b3', 'S-PolCurveDown-polcurve_b5_80C',
      'S-MyECSA-ecsa_b3', 'S-FCAnalysisX-ecsa_b3', 'a4_CV-500mVs_80C-100RH', 'polcurve_b14_80C', undefined]
       .map(n => P.ownPlotName(n)),
     ['ecsa_b3_S_ECSA', 'ecsa_b5_S_ECSA', 'ecsa_b3', 'ecsa_b3', E26, HOLD, ELX, DUR, 'S_Q4-NewTool-ecsa_b3',
      'polcurve_b5_80C', 'S-MyECSA-ecsa_b3', 'S-FCAnalysisX-ecsa_b3', 'a4_CV-500mVs_80C-100RH', 'polcurve_b14_80C', '']);
  /* a job with no sample name, named for its first file: that file's label starts every plot's name */
  const blank = { sample_name: 'b3_S_ECSA', summary: [
    { Analysis: 'ecsa', Label: 'b3_S_ECSA', ECSA: 56 }, { Analysis: 'ecsa', Label: 'b5_S_ECSA', ECSA: 52 }] };
  const ecsa = (s, n) => ({ plot: `${s}-FCAnalysis-ecsa_${n}`, conditions: n === 'batch_overlay' ? {} : { step: n.slice(0, 2) },
                            values: {} });
  eq('the run detail, a job with no sample name: each plot its own file\'s row, an overlay none',
     ['b3_S_ECSA', 'b5_S_ECSA', 'batch_overlay'].map(n => P.plotMetrics(blank, 'ecsa', ecsa('b3_S_ECSA', n))),
     [{ ECSA: { value: 56, unit: '' } }, { ECSA: { value: 52, unit: '' } }, {}]);
  eq('... the same after the sample is renamed (its plots keep the name they were stored with)',
     ['b3_S_ECSA', 'b5_S_ECSA', 'batch_overlay'].map(n => P.plotMetrics({ ...blank, sample_name: 'CT9_renamed' }, 'ecsa',
                                                                         ecsa('b3_S_ECSA', n))),
     [{ ECSA: { value: 56, unit: '' } }, { ECSA: { value: 52, unit: '' } }, {}]);
}

checks(PAGE);

/* small breaks of the page, each of which checks must catch */
const PAGE_MUTANTS = [
  ['the letters one letter', 'const STEP_LETTERS = String.raw`[Zz]*[A-Za-z]`;', 'const STEP_LETTERS = String.raw`[A-Za-z]`;'],
  ['the letters one or two', 'const STEP_LETTERS = String.raw`[Zz]*[A-Za-z]`;', 'const STEP_LETTERS = String.raw`[A-Za-z]{1,2}`;'],
  ['the letters one to three of any', 'const STEP_LETTERS = String.raw`[Zz]*[A-Za-z]`;', 'const STEP_LETTERS = String.raw`[A-Za-z]{1,3}`;'],
  ['the letters any run', 'const STEP_LETTERS = String.raw`[Zz]*[A-Za-z]`;', 'const STEP_LETTERS = String.raw`[A-Za-z]+`;'],
  ['the letters at most zz and one', 'const STEP_LETTERS = String.raw`[Zz]*[A-Za-z]`;', 'const STEP_LETTERS = String.raw`[Zz]{0,2}[A-Za-z]`;'],
  ['the letters lower case only', 'const STEP_LETTERS = String.raw`[Zz]*[A-Za-z]`;', 'const STEP_LETTERS = String.raw`z*[a-z]`;'],
  ['a step in a name: one letter again', 'String.raw`(?:^|_)(${STEP_LETTERS}\\d+[A-Za-z]?)(?=_|$)`',
   'String.raw`(?:^|_)([A-Za-z]\\d+[A-Za-z]?)(?=_|$)`'],
  ['a step in a name: anywhere, not a whole part', 'String.raw`(?:^|_)(${STEP_LETTERS}\\d+[A-Za-z]?)(?=_|$)`',
   'String.raw`(${STEP_LETTERS}\\d+[A-Za-z]?)`'],
  ['a step token: one letter again', 'String.raw`^(${STEP_LETTERS})\\d+[A-Za-z]?$`', 'String.raw`^([A-Za-z])\\d+[A-Za-z]?$`'],
  ['parseStepOf: its own one-letter pattern', 'const m = String(text).match(STEP_IN_NAME_RE);',
   'const m = String(text).match(/(?:^|_)([A-Za-z]\\d+[A-Za-z]?)(?=_|$)/);'],
  ['stationStepLetter, .fcd: one or two letters again',
   "    const m = FCD_STEP_TOKEN_RE.exec(tokens[0]);\n    return m && tokens.slice(1)",
   "    const m = /^([A-Za-z]{1,2})\\d+[A-Za-z]?$/.exec(tokens[0]);\n    return m && tokens.slice(1)"],
  ['stationStepLetter, .fcd: a station step\'s letters only',
   "    const m = FCD_STEP_TOKEN_RE.exec(tokens[0]);\n    return m && tokens.slice(1)",
   "    const m = STEP_TOKEN_RE.exec(tokens[0]);\n    return m && tokens.slice(1)"],
  ['the .fcd letters: one or two of any', 'const FCD_STEP_LETTERS = String.raw`(?:[A-Za-z]{2}|[Zz]*[A-Za-z])`;',
   'const FCD_STEP_LETTERS = String.raw`[A-Za-z]{1,2}`;'],
  ['the .fcd letters: one to three of any', 'const FCD_STEP_LETTERS = String.raw`(?:[A-Za-z]{2}|[Zz]*[A-Za-z])`;',
   'const FCD_STEP_LETTERS = String.raw`[A-Za-z]{1,3}`;'],
  ['labelInName: any character not a letter or digit in the ASCII sense', "/[A-Za-z0-9]/.test(name[i - 1])",
   "/[\\p{L}\\p{N}]/u.test(name[i - 1])"],
  ['stationStepLetter, .csv: one letter again', "  const m = STEP_TOKEN_RE.exec(tokens[0]);\n  if (!m) return null;",
   "  const m = /^([A-Za-z])\\d+[A-Za-z]?$/.exec(tokens[0]);\n  if (!m) return null;"],
  ['labelInName: anywhere', "    if (i === 0 || !/[A-Za-z0-9]/.test(name[i - 1])) return true;", '    return true;'],
  ['labelInName: after a letter, not a digit', "    if (i === 0 || !/[A-Za-z0-9]/.test(name[i - 1])) return true;",
   "    if (i === 0 || !/[A-Za-z]/.test(name[i - 1])) return true;"],
  ['labelInName: the first place only', 'for (let i = name.indexOf(label); i >= 0; i = name.indexOf(label, i + 1)) {',
   'for (let i = name.indexOf(label); i >= 0; i = -1) {'],
  ['plotMetrics: a label anywhere in the plot name',
   'const belongs = label && (labelInName(label, ownPlotName(plot.plot))',
   'const belongs = label && (ownPlotName(plot.plot).includes(label)'],
  ['plotMetrics: a label in the whole stored name, the job\'s prefix too',
   'const belongs = label && (labelInName(label, ownPlotName(plot.plot))',
   'const belongs = label && (labelInName(label, plot.plot)'],
  ['ownPlotName: no prefix taken off', '  return cuts.length === 1 ? name.slice(cuts[0][1]) : name;', '  return name;'],
  ['ownPlotName: two short labels, the first ends the prefix', '  return cuts.length === 1 ? name.slice(cuts[0][1]) : name;',
   '  return cuts.length ? name.slice(cuts[0][1]) : name;'],
  ['ownPlotName: two short labels, the last ends the prefix', '  return cuts.length === 1 ? name.slice(cuts[0][1]) : name;',
   '  return cuts.length ? name.slice(cuts[cuts.length - 1][1]) : name;'],
  ['ownPlotName: an electrolyzer script\'s plot past its prefix',
   '  if (cuts.some(([s]) => OUTPUT_ELX_SHORTS.includes(s))) return name;\n', ''],
  ['ownPlotName: a short label only at the start', "new RegExp('(?:^|-)(' + OUTPUT_SHORTS.join('|') + ')(?=-)', 'g')",
   "new RegExp('^(' + OUTPUT_SHORTS.join('|') + ')(?=-)', 'g')"],
  ['ownPlotName: a short label ending a word', "new RegExp('(?:^|-)(' + OUTPUT_SHORTS.join('|') + ')(?=-)', 'g')",
   "new RegExp('(' + OUTPUT_SHORTS.join('|') + ')(?=-)', 'g')"],
  ['the electrolyzer labels: one missing', "const OUTPUT_ELX_SHORTS = ['ElxPolCurve', 'ElxDurability'];",
   "const OUTPUT_ELX_SHORTS = ['ElxPolCurve'];"],
  ['the short labels: one missing', "'PolCurve', 'PolCurveDown', 'PolCurveHFRcmp'", "'PolCurve', 'PolCurveHFRcmp'"],
];
quiet = true;
for (const [label, a, b] of PAGE_MUTANTS) {
  const n = PAGE.split(a).length - 1;
  if (n !== 1) { quiet = false; eq('page mutant anchor found once: ' + label, n, 1); quiet = true; continue; }
  failed = false;
  checks(PAGE.replace(a, () => b));          // as written: no $` or $& patterns in b
  quiet = false;
  eq('page mutant caught: ' + label, failed, true);
  quiet = true;
}
quiet = false;
console.log(`${pass} passed, ${fail} failed`);
if (fail) process.exitCode = 1;
