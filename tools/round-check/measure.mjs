#!/usr/bin/env node
// Fails when a screenshot shows a rounded corner that looks pixelated. For stacks that draw their own
// UI (Godot, JUCE, native): the app saves a screenshot at true device pixels and a list of its boxes.
//
//   node measure.mjs [--out dir] [--label text] shot.png boxes.json [shot2.png boxes2.json ...]
//
// boxes.json is an array of
//   { "name": "Deck chip", "x": 40, "y": 12, "w": 180, "h": 48, "r": 24,
//     "stroke": 2, "strokeColor": [240, 138, 148], "ignore": "reason, if this one is not a defect" }
// in pixels of the image. r may be [topLeft, topRight, bottomRight, bottomLeft]. stroke is the
// outline's width (0 or absent for none); the outline lies inside the box. Colours are sRGB 0-255.
// Optional: "strokeAlpha" (0-1), "fill": [r, g, b, a] under a translucent outline, "opacity" (0-1).
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { decodePng, measure } from './meter.mjs';
import { crop } from './web.mjs';

export function checkShot(pngPath, boxes, { outDir = null, label = path.basename(pngPath) } = {}) {
  const img = decodePng(fs.readFileSync(pngPath));
  const failures = []; let corners = 0;
  for (const box of boxes) {
    if (box.ignore) continue;
    const res = measure(img, box);
    corners += res.corners.length;
    if (!res.problems.length) continue;
    const fail = { label, name: box.name, problems: res.problems };
    if (outDir) { fs.mkdirSync(outDir, { recursive: true }); fail.crop = path.join(outDir, `${label.replace(/[^\w.-]+/g, '_')}-${String(failures.length + 1).padStart(3, '0')}.png`); fs.writeFileSync(fail.crop, crop(img, box)); }
    failures.push(fail);
  }
  return { failures, corners };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2); let outDir = null, label; const pairs = [];
  for (let i = 0; i < args.length; i++) {
    if (args[i] === '--out') outDir = args[++i]; else if (args[i] === '--label') label = args[++i];
    else if (args[i] === '--help' || args[i] === '-h') { console.log(fs.readFileSync(fileURLToPath(import.meta.url), 'utf8').split('\n').slice(1, 12).map((l) => l.replace(/^\/\/ ?/, '')).join('\n')); process.exit(0); }
    else pairs.push(args[i]);
  }
  if (!pairs.length || pairs.length % 2) { console.error('Give pairs of: screenshot.png boxes.json'); process.exit(2); }
  let bad = 0, corners = 0;
  for (let i = 0; i < pairs.length; i += 2) {
    const r = checkShot(pairs[i], JSON.parse(fs.readFileSync(pairs[i + 1], 'utf8')), { outDir, label: label || path.basename(pairs[i]) });
    corners += r.corners;
    for (const f of r.failures) { bad++; console.log(`FAIL ${f.name} (${f.label})`); for (const p of f.problems) console.log(`     ${p}`); if (f.crop) console.log(`     see: ${f.crop}`); }
  }
  console.log(`${bad ? 'FAILED' : 'ok'}: ${bad} rounded-corner defect${bad === 1 ? '' : 's'}; ${corners} corners measured.`);
  if (!corners) console.log('Nothing was measured: check the boxes against the screenshot.');
  process.exit(bad || !corners ? 1 : 0);
}
