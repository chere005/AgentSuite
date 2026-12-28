#!/usr/bin/env node
// Fails when a web page draws a rounded corner that looks pixelated at any display scale.
//
//   node web.mjs [--config round-check.config.mjs] [--out dir] [--quick] [url ...]
//
// It opens each scene in headless Chromium the way real screens show it, at every scale in the
// matrix below, lists the rounded boxes on screen (page.js) and measures them in the screenshot
// (meter.mjs). Playwright comes from the project being checked (or --playwright <dir>).
//
// A config file default-exports { scenes, ignore, matrix, playwright }:
//   scenes  [{ name, url, prepare: async (page) => {...}, steps: [async (page) => {...}] }]
//           each step is checked after it runs, for states a page reaches only by use
//   ignore  [{ match: 'text found in the box name', reason: 'why this is not a defect' }]
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { createRequire } from 'node:module';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { decodePng, measure, LIMITS } from './meter.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
// Before each look, let a timing test of any project finish first (../quiet-time.sh).
const { yieldToQuiet } = createRequire(import.meta.url)('../quiet-time.cjs');

// "os": Windows, Linux and macOS display scaling and browser zoom, where layout is in device pixels.
// "device": phones, tablets and anything scaled after layout, where it is not.
export const MATRIX = [
  { mode: 'os', scales: [1, 1.1, 1.25, 1.5, 1.75, 2, 2.5], widths: [1280, 820] },
  { mode: 'device', scales: [1.25, 1.5, 2, 3], widths: [390, 1024] },
];
export const QUICK = [{ mode: 'os', scales: [1, 1.25, 1.5], widths: [1280] }, { mode: 'device', scales: [1.5, 3], widths: [390] }];

function loadPlaywright(from) {
  const tried = [];
  for (const base of [from, process.cwd(), HERE].filter(Boolean)) for (const name of ['playwright', '@playwright/test', 'playwright-core']) {
    try { return createRequire(path.join(path.resolve(base), 'x.js'))(name); } catch { tried.push(`${name} from ${base}`); }
  }
  throw new Error(`Playwright was not found (${tried.join('; ')}). Pass --playwright <a folder that has it installed>.`);
}

function encodePng(w, h, rgba) {
  const raw = Buffer.alloc((w * 4 + 1) * h);
  for (let y = 0; y < h; y++) Buffer.from(rgba.buffer, rgba.byteOffset + y * w * 4, w * 4).copy(raw, y * (w * 4 + 1) + 1);
  const chunk = (tag, body) => { const b = Buffer.alloc(12 + body.length); b.writeUInt32BE(body.length, 0); b.write(tag, 4, 'latin1'); body.copy(b, 8); b.writeUInt32BE(zlib.crc32(b.subarray(4, 8 + body.length)), 8 + body.length); return b; };
  const head = Buffer.alloc(13); head.writeUInt32BE(w, 0); head.writeUInt32BE(h, 4); head[8] = 8; head[9] = 6;
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), chunk('IHDR', head), chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);
}

/** A crop around a box, each device pixel drawn 6 wide, so the defect can be seen. */
export function crop(img, box, zoom = 6) {
  const x0 = Math.max(0, Math.floor(box.x - 6)), y0 = Math.max(0, Math.floor(box.y - 6));
  const cw = Math.min(img.w - x0, Math.min(Math.ceil(box.w + 12), 110)), ch = Math.min(img.h - y0, Math.min(Math.ceil(box.h + 12), 80));
  const out = new Uint8Array(cw * zoom * ch * zoom * 4);
  for (let y = 0; y < ch * zoom; y++) for (let x = 0; x < cw * zoom; x++) {
    const s = ((y0 + Math.floor(y / zoom)) * img.w + x0 + Math.floor(x / zoom)) * 4, d = (y * cw * zoom + x) * 4;
    out[d] = img.data[s]; out[d + 1] = img.data[s + 1]; out[d + 2] = img.data[s + 2]; out[d + 3] = 255;
  }
  return encodePng(cw * zoom, ch * zoom, out);
}

/** Check what one page shows now. Returns { checked, failures } and scrolls the window through the page. */
export async function checkPage(page, { label = '', ignore = [], seen = new Set(), outDir = null, shotDir = null, limits = LIMITS } = {}) {
  const script = fs.readFileSync(path.join(HERE, 'page.js'), 'utf8');
  const failures = [], counts = { boxes: 0, corners: 0, pseudo: 0 };
  const skip = (name) => ignore.find((i) => name.includes(i.match));
  await page.evaluate(() => document.fonts?.ready);
  for (let guard = 0; guard < 40; guard++) {
    const found = await page.evaluate(script);
    const png = await page.screenshot({ caret: 'hide' }), img = decodePng(png);
    if (shotDir) { fs.mkdirSync(shotDir, { recursive: true }); fs.writeFileSync(path.join(shotDir, `${label.replace(/[^\w.-]+/g, '_')}.png`), png); }   // what was measured, to look at
    // Anything that moved, faded or went away while the picture was taken is left for a later look.
    const after = new Map((await page.evaluate(script)).boxes.map((b) => [b.id, b]));
    found.boxes = found.boxes.filter((b) => { const a = after.get(b.id); return a && ['x', 'y', 'w', 'h', 'opacity', 'stroke'].every((k) => Math.abs(a[k] - b[k]) < 0.01) && String(a.strokeColor) === String(b.strokeColor); });
    counts.pseudo = Math.max(counts.pseudo, found.notes.pseudo);
    for (const p of found.problems) { if (seen.has(p.id) || skip(p.name)) continue; seen.add(p.id); failures.push({ label, name: p.name, problems: [p.problem] }); }
    for (const box of found.boxes) {
      if (skip(box.name)) continue;
      // Each corner is judged once, the first time it is on screen.
      const fresh = box.shown.map((s, i) => s && !seen.has(`${box.id}:${i}`));
      if (!fresh.some(Boolean)) continue;
      const res = measure(img, { ...box, shown: fresh }, limits);
      fresh.forEach((f, i) => f && seen.add(`${box.id}:${i}`));
      counts.boxes++; counts.corners += res.corners.length;
      if (!res.problems.length) continue;
      const fail = { label, name: box.name, kind: box.kind, widthPx: +box.stroke.toFixed(2), problems: res.problems };
      if (outDir) { fs.mkdirSync(outDir, { recursive: true }); fail.crop = path.join(outDir, `${String(failures.length + 1).padStart(3, '0')}-${label.replace(/[^\w.-]+/g, '_')}.png`); fs.writeFileSync(fail.crop, crop(img, box)); }
      failures.push(fail);
    }
    const more = await page.evaluate(() => { const before = window.scrollY; window.scrollBy(0, Math.floor(window.innerHeight * 0.85)); return window.scrollY > before; });
    if (!more) break;
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  return { counts, failures };
}

export async function run({ scenes, ignore = [], matrix = MATRIX, playwright, outDir = null, log = console.log }) {
  const { chromium } = loadPlaywright(playwright);
  const failures = []; let boxes = 0, corners = 0, pseudo = 0, views = 0;
  for (const { mode, scales, widths } of matrix) for (const scale of scales) for (const width of widths) {
    const height = width < 600 ? 844 : 800;
    const browser = await chromium.launch(mode === 'os' ? { args: [`--force-device-scale-factor=${scale}`, `--window-size=${width},${height}`] } : {});
    try {
      const context = await browser.newContext(mode === 'os' ? { viewport: null } : { viewport: { width, height }, deviceScaleFactor: scale });
      for (const scene of scenes) {
        await yieldToQuiet('round check');
        const page = await context.newPage();
        const label = `${scene.name} ${mode} ${scale}x ${width}w`;
        const seen = new Set();
        const pass = async (extra = '') => { const r = await checkPage(page, { label: label + extra, ignore, seen, outDir }); failures.push(...r.failures); boxes += r.counts.boxes; corners += r.counts.corners; pseudo = Math.max(pseudo, r.counts.pseudo); views++; };
        await page.goto(scene.url, { waitUntil: 'load' });
        if (scene.prepare) await scene.prepare(page, { mode, scale, width });
        await pass();
        for (const [i, step] of (scene.steps || []).entries()) { await yieldToQuiet('round check'); await step(page, { mode, scale, width }); await pass(` step ${i + 1}`); }
        await page.close();
      }
    } finally { await browser.close(); }
  }
  // One line per distinct defect, with the scales it shows at.
  const grouped = new Map();
  for (const f of failures) {
    const key = f.name + '|' + f.problems.map((p) => p.replace(/[\d.]+/g, '#')).join('|');
    const g = grouped.get(key) || { ...f, at: [] }; g.at.push(f.label); grouped.set(key, g);
  }
  for (const g of grouped.values()) {
    log(`FAIL ${g.name}${g.widthPx ? ` [${g.kind}, ${g.widthPx} device px]` : ''}`);
    for (const p of g.problems) log(`     ${p}`);
    log(`     at: ${g.at.slice(0, 6).join(', ')}${g.at.length > 6 ? ` and ${g.at.length - 6} more` : ''}${g.crop ? `\n     see: ${g.crop}` : ''}`);
  }
  log(`${grouped.size ? 'FAILED' : 'ok'}: ${grouped.size} rounded-corner defect${grouped.size === 1 ? '' : 's'}; ${corners} corners on ${boxes} boxes measured in ${views} views.` + (pseudo ? ` Not measured: ${pseudo} ::before/::after shapes (look at those by eye).` : ''));
  if (!corners) log('Nothing was measured: check that the scenes show the app.');
  return { failures: [...grouped.values()], corners, boxes, views };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2), opt = { urls: [] };
  for (let i = 0; i < args.length; i++) {
    if (args[i] === '--config') opt.config = args[++i]; else if (args[i] === '--out') opt.out = args[++i];
    else if (args[i] === '--playwright') opt.playwright = args[++i]; else if (args[i] === '--quick') opt.quick = true;
    else if (args[i] === '--help' || args[i] === '-h') { console.log(fs.readFileSync(fileURLToPath(import.meta.url), 'utf8').split('\n').slice(1, 14).map((l) => l.replace(/^\/\/ ?/, '')).join('\n')); process.exit(0); }
    else opt.urls.push(args[i]);
  }
  const config = opt.config ? (await import(pathToFileURL(path.resolve(opt.config)).href)).default : {};
  const scenes = [...(config.scenes || []), ...opt.urls.map((u) => ({ name: path.basename(u), url: /^[a-z]+:/.test(u) ? u : pathToFileURL(path.resolve(u)).href }))];
  if (!scenes.length) { console.error('Nothing to check: give a URL, a file, or --config.'); process.exit(2); }
  const result = await run({ scenes, ignore: config.ignore, matrix: opt.quick ? QUICK : config.matrix || MATRIX, playwright: opt.playwright || config.playwright || (opt.config && path.dirname(path.resolve(opt.config))), outDir: opt.out });
  process.exit(result.failures.length || !result.corners ? 1 : 0);
}
