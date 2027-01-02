#!/usr/bin/env node
// Judges a folder of Godot shots (what round_check.gd's shoot() saved): every <label>.png with its
// <label>.json goes through ../measure.mjs, and the result is grouped by box, since one drawing
// call fails the same way in many shots.
//
//   node check.mjs [--out crops-dir] [--ignore ignore.json] shots-dir
//
// ignore.json is [{ "match": "text in the box name", "reason": "why this is not a defect" }]; an
// entry needs a reason that would satisfy the owner. A <label>.lint file (round_check.gd writes one
// when a style box breaks a rule that needs no pixels) fails the run too.
//
// Some of the meter's limits are set per box here, for what it misreads on Godot renders (measured:
// README.md, "Where the meter is adjusted"). Its other limits, and the meter itself, are untouched.
//   outlines with a radius under TINY_RADIUS pixels are not measured (minRadius): the inner curve of
//            a 2 pixel outline is then under 4 pixels and a sound one reads anywhere from 1.3 to 1.9
//            pixels of ink. Their width is still checked, as a number (round_check.gd's lint).
//   arcBin   off for an outline whose radius is under SMALL_RADIUS pixels: a 10 degree stretch of
//            so small a curve is shorter than a pixel, and a sound 2 pixel outline reads as "fades".
//            The curve's ink as a whole (arcInk, arcToStraight) is still judged.
//   arcToStraight and arcBin are off for an outline with another box within NEAR pixels of one of
//            its edges, outside or inside: the meter counts the neighbour's outline into this one's straight edges,
//            which then read 3 pixels for a 2 pixel line. The curve's own ink (arcInk) is still judged.
//   softness is not judged for a box with a drop shadow or glow ("shadow" in its json): the shadow
//            beside the curve reads as blur above it and as a hard edge below it. Its outline is
//            still judged. Shots are better taken without shadows, so every edge is judged.
//   softness is not judged for a fill that lies just inside another box's outline (within NEAR
//            pixels of it, like the chosen tab of a tab bar): the outline around it reads as blur.
import fs from 'node:fs';
import path from 'node:path';
import { decodePng, measure, LIMITS } from '../meter.mjs';
import { crop } from '../web.mjs';

export const TINY_RADIUS = 6, SMALL_RADIUS = 11, NEAR = 6;

// Whether another box lies beside one of this one's edges: within NEAR pixels outside it, or inside
// it within NEAR pixels of its outline (a picture in a frame), and not around it.
function crowded(box, boxes) {
  const grown = { x: box.x - NEAR, y: box.y - NEAR, w: box.w + 2 * NEAR, h: box.h + 2 * NEAR };
  const inset = (box.stroke || 0) + NEAR;
  return boxes.some((o) => o !== box && !o.ignore
    && !(Math.abs(o.x - box.x) < 0.5 && Math.abs(o.y - box.y) < 0.5 && Math.abs(o.w - box.w) < 0.5 && Math.abs(o.h - box.h) < 0.5)
    && o.x < grown.x + grown.w && o.x + o.w > grown.x && o.y < grown.y + grown.h && o.y + o.h > grown.y   // touches the margin
    && !(o.x >= box.x + inset && o.y >= box.y + inset && o.x + o.w <= box.x + box.w - inset && o.y + o.h <= box.y + box.h - inset) // not well inside it
    && !(o.x <= grown.x && o.y <= grown.y && o.x + o.w >= grown.x + grown.w && o.y + o.h >= grown.y + grown.h)); // not around it
}

// Whether a box without an outline lies just inside the outline of another box.
function hugged(box, boxes) {
  if (box.stroke > 0) return false;
  return boxes.some((o) => o !== box && !o.ignore && o.stroke > 0
    && box.x >= o.x && box.y >= o.y && box.x + box.w <= o.x + o.w && box.y + box.h <= o.y + o.h
    && Math.min(box.x - o.x, box.y - o.y, o.x + o.w - box.x - box.w, o.y + o.h - box.y - box.h) < o.stroke + NEAR);
}

function limitsFor(box, boxes) {
  const radius = Math.max(...(Array.isArray(box.r) ? box.r : [box.r]));
  const limits = { ...LIMITS };
  if (box.stroke > 0 && crowded(box, boxes)) { limits.arcToStraight = 0; limits.arcBin = 0; }
  if (box.stroke > 0 && radius < TINY_RADIUS) limits.minRadius = TINY_RADIUS;
  if (box.stroke > 0 && radius < SMALL_RADIUS) limits.arcBin = 0;
  if (box.shadow > 0 || hugged(box, boxes)) { limits.softMin = 0; limits.softMax = Infinity; }
  return limits;
}

// One shot: the boxes that fail, and how many corners were measured (as ../measure.mjs checkShot).
function checkShot(pngPath, boxes, { outDir = null, label, only = null }) {
  const img = decodePng(fs.readFileSync(pngPath));
  const failures = []; let corners = 0;
  for (const box of boxes) {
    if (box.ignore || (only && box !== only)) continue;
    const res = measure(img, box, limitsFor(box, boxes));
    corners += res.corners.length;
    if (!res.problems.length) continue;
    const fail = { label, name: box.name, problems: res.problems, box };
    if (outDir) { fs.mkdirSync(outDir, { recursive: true }); fail.crop = path.join(outDir, `${label.replace(/[^\w.-]+/g, '_')}.png`); fs.writeFileSync(fail.crop, crop(img, box)); }
    failures.push(fail);
  }
  return { failures, corners };
}

const args = process.argv.slice(2);
let outDir = null, ignoreFile = null, dir = null;
for (let i = 0; i < args.length; i++) {
  if (args[i] === '--out') outDir = args[++i];
  else if (args[i] === '--ignore') ignoreFile = args[++i];
  else dir = args[i];
}
if (!dir) { console.error('usage: node check.mjs [--out crops-dir] [--ignore ignore.json] shots-dir'); process.exit(2); }
const ignore = ignoreFile ? JSON.parse(fs.readFileSync(ignoreFile, 'utf8')) : [];
for (const e of ignore) if (!e.match || !e.reason) { console.error('every ignore entry needs "match" and "reason"'); process.exit(2); }

const shots = fs.readdirSync(dir).filter((f) => f.endsWith('.json') && fs.existsSync(path.join(dir, f.slice(0, -5) + '.png'))).sort();
const groups = new Map(), lint = new Map(), used = new Set();
let corners = 0, boxes = 0, ignored = 0;
for (const f of shots) {
  const label = f.slice(0, -5);
  const list = JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));
  for (const b of list) {
    const hit = ignore.find((e) => b.name.includes(e.match));
    if (hit) { b.ignore = hit.reason; used.add(hit.match); ignored++; }
  }
  boxes += list.length;
  const r = checkShot(path.join(dir, label + '.png'), list, { outDir: null, label });
  corners += r.corners;
  for (const fail of r.failures) {
    if (!groups.has(fail.name)) groups.set(fail.name, []);
    groups.get(fail.name).push({ label, problems: fail.problems, box: fail.box, boxes: list });
  }
  const lintFile = path.join(dir, label + '.lint');
  if (fs.existsSync(lintFile)) for (const line of fs.readFileSync(lintFile, 'utf8').split('\n').filter(Boolean)) {
    if (ignore.some((e) => line.includes(e.match))) continue;
    if (!lint.has(line)) lint.set(line, []);
    lint.get(line).push(label);
  }
}

// One enlarged crop per failing box: its first failing shot.
if (outDir && groups.size) {
  fs.mkdirSync(outDir, { recursive: true });
  for (const [name, fails] of groups) {
    const first = fails[0];
    const r = checkShot(path.join(dir, first.label + '.png'), first.boxes, { outDir, label: `${name}--${first.label}`, only: first.box });
    first.crop = r.failures[0]?.crop;
  }
}

for (const [name, fails] of [...groups].sort((a, b) => b[1].length - a[1].length)) {
  console.log(`FAIL ${name}: ${fails.length} shot${fails.length === 1 ? '' : 's'}`);
  console.log(`     ${fails[0].problems[0]}`);
  console.log(`     in: ${fails.slice(0, 4).map((f) => f.label).join(', ')}${fails.length > 4 ? ', …' : ''}`);
  if (fails[0].crop) console.log(`     see: ${fails[0].crop}`);
}
for (const [line, labels] of lint) console.log(`LINT ${line}  (${labels.length} shot${labels.length === 1 ? '' : 's'}, first ${labels[0]})`);
for (const e of ignore) if (!used.has(e.match)) console.log(`note: the ignore entry "${e.match}" matched nothing; remove it`);
const bad = groups.size + lint.size;
console.log(`${bad ? 'FAILED' : 'ok'}: ${groups.size} box${groups.size === 1 ? '' : 'es'} with rounded-corner defects, ${lint.size} lint; ${shots.length} shots, ${boxes} boxes, ${corners} corners measured${ignored ? `, ${ignored} ignored` : ''}.`);
if (!corners) console.log('Nothing was measured: the shots script recorded no rounded boxes.');
process.exit(bad || !corners ? 1 : 0);
