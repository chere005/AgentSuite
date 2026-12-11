// Checks tools/palette.mjs against tools/palette-vectors.json.
//   node tools/palette-vectors.test.mjs          verify (exit 1 on any mismatch)
//   node tools/palette-vectors.test.mjs --write  recompute every "expected" from the reference, then review the diff
import { readFileSync, writeFileSync } from 'node:fs';
import { adapt, remix } from './palette.mjs';

const file = new URL('./palette-vectors.json', import.meta.url);
const data = JSON.parse(readFileSync(file, 'utf8'));
const run = {
  adapt: c => adapt(c.hex, c.background, data.palette),
  remix: c => remix(c.stored, c.authoredPaper, c.displayedPaper, c.share),
};

if (process.argv.includes('--write')) {
  for (const kind of Object.keys(run)) for (const c of data[kind]) c.expected = run[kind](c);
  const lines = (list) => '[\n' + list.map(c => '  ' + JSON.stringify(c)).join(',\n') + '\n ]';
  const { format, version, palette, adapt: a, remix: r } = data;
  writeFileSync(file, `{\n "format": ${JSON.stringify(format)},\n "version": ${version},\n "palette": ${JSON.stringify(palette)},\n` +
    ` "adapt": ${lines(a)},\n "remix": ${lines(r)}\n}\n`);
  console.log('vectors rewritten');
} else {
  const bad = [];
  let count = 0;
  for (const kind of Object.keys(run)) for (const c of data[kind]) {
    count++;
    const got = run[kind](c);
    if (got !== c.expected || !/^#[0-9a-f]{6}$/.test(got)) bad.push(`${kind} ${JSON.stringify(c)} -> ${got}`);
  }
  if (bad.length) { console.error(bad.join('\n')); process.exit(1); }
  console.log(`${count} palette vectors match`);
}
