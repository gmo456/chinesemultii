// Check the English meanings the quiz shows for HSK 1-6.
// For each word it works out the meaning the page shows (data/hsk_meaning_fixes.js, or the cleaned
// CC-CEDICT meaning) and reports, per level:
//   - fix keys that match no word, meanings two words share, meanings containing Chinese
//   - fixes that share no keyword with the word's full CC-CEDICT entry (the dictionary behind mdbg.net):
//     usually synonyms ("colour" / "color"), but worth a look
// Usage: node scripts/check_meanings.js webfile/HSK_topicsortedlevel1.html data/hsk_word_list2025.tsv data/hsk_meaning_fixes.js report.tsv
const fs = require('fs');
const [,, page, tsv, fixesJs, out] = process.argv;
const html = fs.readFileSync(page, 'utf8');
const code = html.slice(html.indexOf('const CJK ='), html.indexOf('\n', html.indexOf('const CJK ='))) + '\n' +
             html.slice(html.indexOf('// Dictionary senses'), html.indexOf('};', html.indexOf('const MEANING_FALLBACK')) + 2);
const { cleanDefinition, MEANING_FALLBACK } = new Function(code + '; return { cleanDefinition, MEANING_FALLBACK };')();
const window = {}; new Function('window', fs.readFileSync(fixesJs, 'utf8'))(window);
const FIX = window.HSK_MEANING_FIXES;
const lines = fs.readFileSync(tsv, 'utf8').split(/\r?\n/).filter(Boolean);
const head = lines[0].split('\t'), col = n => head.indexOf(n);
const STOP = new Set('a an the of to in on for and or by with as at from sth sb sth. one some be is it its into up out (sth) etc than that this'.split(' '));
const stem = w => w.toLowerCase().replace(/[^a-z]/g, '').replace(/(ies)$/, 'y').replace(/(ing|ed|es|s|ly)$/, '');
const words = s => new Set(s.split(/[^A-Za-z]+/).map(stem).filter(w => w.length > 2 && !STOP.has(w)));
const rows = [], seen = new Set(), usedKeys = {};
for (const l of lines.slice(1)) {
  const c = l.split('\t'); const m = (c[col('level')] || '').match(/\d+/); if (!m) continue;
  const lv = +m[0]; if (lv > 6) continue;
  const raw = c[col('word')], py = c[col('pinyin')], shown = raw.replace(/\d+$/, '');
  if (seen.has(lv + raw + py)) continue; seen.add(lv + raw + py);
  const f = FIX[lv] || {}; const key = [raw + '|' + py, raw, shown].find(k => k in f);
  if (key) (usedKeys[lv] = usedKeys[lv] || new Set()).add(key);
  const dict = c[col('definition_cc-cedict')] || '';
  const en = (key && f[key]) || cleanDefinition(dict) || MEANING_FALLBACK[shown] || '';
  rows.push({ lv, raw, py, en, fixed: !!key, dict });
}
let report = '';
for (const lv of [1, 2, 3, 4, 5, 6]) {
  const level = rows.filter(r => r.lv === lv);
  const unused = Object.keys(FIX[lv] || {}).filter(k => !(usedKeys[lv] || new Set()).has(k));
  const byEn = {}; level.forEach(r => (byEn[r.en.toLowerCase()] = byEn[r.en.toLowerCase()] || []).push(r.raw));
  const dupes = Object.entries(byEn).filter(([, v]) => v.length > 1);
  const cjk = level.filter(r => /[\u3400-\u9fff]/.test(r.en)).length;
  const noOverlap = level.filter(r => r.fixed).filter(r => { const d = words(r.dict); return ![...words(r.en)].some(w => d.has(w)); });
  console.log(`HSK ${lv}: ${level.length} words, ${level.filter(r => r.fixed).length} fixed, unused fix keys ${unused.length}${unused.length ? ' ' + unused.slice(0, 8).join(',') : ''}, duplicate meanings ${dupes.length}, Chinese in meaning ${cjk}, fixes with no word in common with CC-CEDICT ${noOverlap.length}`);
  dupes.forEach(([en, v]) => report += `DUP\t${lv}\t${v.join(',')}\t${en}\n`);
  noOverlap.forEach(r => report += `CHECK\t${lv}\t${r.raw}\t${r.py}\t${r.en}\t${r.dict.slice(0, 160)}\n`);
}
fs.writeFileSync(out, report);
