// The checker's own test: every samples/*-ok.html must pass and every samples/*-bad.html must fail.
//   node samples.mjs --playwright <a project with playwright installed>
// Run it after any change to page.js, meter.mjs or web.mjs. A misreading found in a project becomes a sample here first.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url)), dir = path.join(here, 'samples');
const pages = fs.readdirSync(dir).filter((f) => /-(ok|bad)\.html$/.test(f));
const run = (f) => new Promise((done) => {
  let out = '';
  const p = spawn(process.execPath, [path.join(here, 'web.mjs'), ...process.argv.slice(2), path.join(dir, f)]);
  p.stdout.on('data', (d) => { out += d; }); p.stderr.on('data', (d) => { out += d; });
  p.on('close', () => {
    const last = out.trim().split('\n').pop(), want = f.endsWith('-ok.html') ? /^ok: 0 / : /^FAILED: \d+ rounded-corner defect/;
    const right = want.test(last); console.log(`${right ? 'ok   ' : 'WRONG'} ${f}: ${last.slice(0, 120)}`); if (!right) console.log(out.slice(0, 2000)); done(right);
  });
});
const queue = [...pages], results = [];
await Promise.all(Array.from({ length: 4 }, async () => { for (let f; (f = queue.shift());) results.push(await run(f)); }));
const wrong = results.filter((r) => !r).length;
console.log(wrong || !pages.length ? `FAILED: ${wrong} of ${pages.length} samples judged wrongly` : `ok: ${pages.length} samples judged rightly`);
process.exit(wrong || !pages.length ? 1 : 0);
