/* Offline harness for how the page reads steps (app/templates/index.html; December 4, 2026): the protocol's
   steps run a to z, then za to zz, then zza to zzz, and the page reads them as the index and FC Durability do
   (record.STEP_LETTERS). The page's own functions, taken from its source and run headless: parseStepOf (a step
   in a plot name or label), stationStepLetter and stepLetterFolderOrder (Identify Folders' order),
   labelInName and plotMetrics (which summary row goes with which plot). Then small breaks of them that these
   checks must catch.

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
               'FCD_NUM', 'FCD_TRH_RE']
    .map(n => constSrc(page, n)).join('\n') + '\n'
    + ['parseStepOf', 'labelInName', 'stationStepLetter', 'naturalCompare', 'stepLetterFolderOrder',
       'summaryRows', 'rdReconcile', 'rdLay', 'plotMetrics'].map(n => fnSrc(page, n)).join('\n') + '\n'
    + `function rdReadouts() { return {}; }
       function rdRowValues(a, row) {
         const out = {};
         Object.keys(row).forEach(k => { if (typeof row[k] === 'number') out[k] = { value: row[k], unit: '' }; });
         return out;
       }
       this.out = { STEP_LETTERS, FCD_STEP_LETTERS, parseStepOf, labelInName, stationStepLetter,
                    stepLetterFolderOrder, plotMetrics };`;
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
  ['plotMetrics: a label anywhere in the plot name', 'const belongs = label && (labelInName(label, plot.plot)',
   'const belongs = label && (plot.plot.includes(label)'],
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
