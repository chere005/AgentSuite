// Measures, in a screenshot taken at true device pixels, whether rounded corners are drawn
// smoothly. No dependencies: any stack that can save a PNG and list its rounded boxes can use it.
//
// A box is { name, x, y, w, h, r, stroke, strokeColor, fillColor } in device pixels of the image:
//   r            corner radius (one number, or [tl, tr, br, bl])
//   stroke       outline width, 0 for none; the outline lies inside the box's edge
//   strokeColor  [r, g, b] of the outline, when stroke > 0
//
// Two things make a corner look pixelated, and each has its own measure:
//   thin    an outline under about two device pixels wide. Its straight edges land on whole pixels at
//           full strength, but its curves are spread over neighbours at part strength, and light added
//           up that way reads as a thinner, broken line. Measured as ink: the outline's coverage summed
//           in linear light, per pixel of its length.
//   hard    a curve with no blended pixels at all (drawn without anti-aliasing, or a small bitmap
//           scaled up), or with far too many (a bitmap stretched and blurred). Measured as softness.
import zlib from 'node:zlib';

export const LIMITS = {
  minRadius: 3,        // corners smaller than this have no curve to judge
  visible: 6,          // CIE76 colour difference below which a line cannot be seen against its ground
  arcInk: 1.3,         // least ink on a curve, in device pixels of full-strength line
  arcToStraight: 0.7,  // a curve carries at least this share of its straight edges' ink
  arcBin: 0.55,        // ... and no 10 degree stretch of it falls below this share
  softMin: 0.3,        // softness of an anti-aliased edge is about 0.7; none at all is 0
  softMax: 1.5,        // a stretched bitmap is 2 or more
};

export function decodePng(buf) {
  if (buf.readUInt32BE(0) !== 0x89504e47) throw new Error('not a PNG');
  let pos = 8, w = 0, h = 0, depth = 0, type = 0, palette = null, trns = null;
  const idat = [];
  while (pos < buf.length) {
    const len = buf.readUInt32BE(pos), tag = buf.toString('latin1', pos + 4, pos + 8), body = buf.subarray(pos + 8, pos + 8 + len);
    if (tag === 'IHDR') {
      w = body.readUInt32BE(0); h = body.readUInt32BE(4); depth = body[8]; type = body[9];
      if (body[12]) throw new Error('interlaced PNGs are not supported');
    } else if (tag === 'PLTE') palette = body;
    else if (tag === 'tRNS') trns = body;
    else if (tag === 'IDAT') idat.push(body);
    else if (tag === 'IEND') break;
    pos += 12 + len;
  }
  if (depth !== 8 && depth !== 16) throw new Error(`PNG bit depth ${depth} is not supported`);
  const channels = { 0: 1, 2: 3, 3: 1, 4: 2, 6: 4 }[type];
  const bpp = channels * (depth / 8), stride = w * bpp;
  const raw = zlib.inflateSync(Buffer.concat(idat));
  const px = Buffer.alloc(stride * h);
  for (let y = 0; y < h; y++) {
    const f = raw[y * (stride + 1)], src = y * (stride + 1) + 1, dst = y * stride;
    for (let i = 0; i < stride; i++) {
      const a = i >= bpp ? px[dst + i - bpp] : 0, b = y ? px[dst + i - stride] : 0, c = y && i >= bpp ? px[dst + i - stride - bpp] : 0;
      let v = raw[src + i];
      if (f === 1) v += a; else if (f === 2) v += b; else if (f === 3) v += (a + b) >> 1;
      else if (f === 4) { const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c); v += pa <= pb && pa <= pc ? a : pb <= pc ? b : c; }
      px[dst + i] = v;
    }
  }
  const data = new Uint8Array(w * h * 4), step = depth / 8;
  for (let i = 0; i < w * h; i++) {
    const s = i * bpp, d = i * 4;
    if (type === 3) { const k = px[s] * 3; data[d] = palette[k]; data[d + 1] = palette[k + 1]; data[d + 2] = palette[k + 2]; data[d + 3] = trns && px[s] < trns.length ? trns[px[s]] : 255; }
    else if (type === 0 || type === 4) { data[d] = data[d + 1] = data[d + 2] = px[s]; data[d + 3] = type === 4 ? px[s + step] : 255; }
    else { data[d] = px[s]; data[d + 1] = px[s + step]; data[d + 2] = px[s + 2 * step]; data[d + 3] = type === 6 ? px[s + 3 * step] : 255; }
  }
  return { w, h, data };
}

const lin = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
const LIN = Float64Array.from({ length: 256 }, (_, i) => lin(i));

function lab([r, g, b]) {
  const X = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047, Y = 0.2126 * r + 0.7152 * g + 0.0722 * b, Z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883;
  const f = (t) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
  return [116 * f(Y) - 16, 500 * (f(X) - f(Y)), 200 * (f(Y) - f(Z))];
}
/** How different two linear colours look (CIE76). */
export function seen(a, b) { const p = lab(a), q = lab(b); return Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]); }

export function measure(img, box, limits = LIMITS) {
  const { w: W, h: H, data } = img;
  const at = (x, y) => {
    x = Math.round(x - 0.5); y = Math.round(y - 0.5);
    if (x < 0 || y < 0 || x >= W || y >= H) return null;
    const i = (y * W + x) * 4; return [LIN[data[i]], LIN[data[i + 1]], LIN[data[i + 2]]];
  };
  // The ground beside a line: the middle of a few samples, and whether they agree.
  const ground = (points) => {
    const got = points.map(([x, y]) => at(x, y)).filter(Boolean);
    if (got.length < 2) return null;
    const mid = [0, 1, 2].map((k) => got.map((p) => p[k]).sort((a, b) => a - b)[got.length >> 1]);
    return got.every((p) => seen(p, mid) < 4) ? mid : null;
  };
  const cover = (p, from, to) => {
    let n = 0, d = 0;
    for (let k = 0; k < 3; k++) { n += (p[k] - from[k]) * (to[k] - from[k]); d += (to[k] - from[k]) ** 2; }
    return d ? Math.max(0, Math.min(1, n / d)) : 0;
  };

  const { x, y, w, h } = box, sw = box.stroke || 0, pad = 2.5, far = pad + 1.5;
  const radii = (Array.isArray(box.r) ? box.r : [box.r, box.r, box.r, box.r]).map((r) => Math.max(0, Math.min(r, w / 2, h / 2)));
  // The outline's colour as drawn: over the box's own fill, at the box's opacity. Browsers mix in sRGB.
  const mix = (under, over, a) => under.map((v, k) => v + (over[k] - v) * a);
  const toS = (p) => p.map((v) => 255 * (v <= 0.0031308 ? v * 12.92 : 1.055 * Math.pow(v, 1 / 2.4) - 0.055));
  const toL = (p) => p.map((v) => lin(Math.max(0, Math.min(255, v))));
  const inkOver = (out, inn) => {
    if (!box.strokeColor) return null;
    const o = toS(out), a = box.strokeAlpha ?? 1, op = box.opacity ?? 1;
    if (box.fill === undefined) return a >= 0.999 && op >= 0.999 ? toL(box.strokeColor) : toL(mix(toS(inn), box.strokeColor, a * op));
    const base = box.fill ? mix(o, box.fill, box.fill[3] ?? 1) : o;
    return toL(mix(o, mix(base, box.strokeColor, a), op));
  };
  const result = { name: box.name, corners: [], straight: null, problems: [], skipped: [] };

  // Straight edges, for outlines: ink per pixel of length.
  const edges = [];
  if (sw > 0 && box.strokeColor) {
    const runs = [
      ['top', x + radii[0] + 2, x + w - radii[1] - 2, (t) => [t, y], [0, 1]],
      ['bottom', x + radii[3] + 2, x + w - radii[2] - 2, (t) => [t, y + h], [0, -1]],
      ['left', y + radii[0] + 2, y + h - radii[3] - 2, (t) => [x, t], [1, 0]],
      ['right', y + radii[1] + 2, y + h - radii[2] - 2, (t) => [x + w, t], [-1, 0]],
    ];
    for (const [side, from, to, point, inward] of runs) {
      const a = Math.ceil(from), b = Math.floor(to);
      if (b - a < 4) continue;
      const steps = []; for (let t = a; t < b; t++) steps.push(t + 0.5);
      const off = (t, d) => { const [px, py] = point(t); return [px + inward[0] * d, py + inward[1] * d]; };
      const probe = [steps[0], steps[steps.length >> 1], steps[steps.length - 1]];
      const out = ground(probe.map((t) => off(t, -far))), inn = ground(probe.map((t) => off(t, sw + far)));
      if (!out || !inn) continue;
      const ink = inkOver(out, inn);
      if (seen(ink, out) < limits.visible || seen(ink, inn) < limits.visible) continue;
      let sum = 0, n = 0;
      for (const t of steps) {
        let col = 0, ok = true;
        for (let d = -pad; d <= sw + pad; d++) { const p = at(...off(t, d)); if (!p) { ok = false; break; } col += cover(p, d < sw / 2 ? out : inn, ink); }
        if (ok) { sum += col; n++; }
      }
      if (n) edges.push({ side, ink: sum / n });
    }
    if (edges.length) result.straight = edges.reduce((a, e) => a + e.ink, 0) / edges.length;
  }

  const centres = [[x + radii[0], y + radii[0], 180], [x + w - radii[1], y + radii[1], 270], [x + w - radii[2], y + h - radii[2], 0], [x + radii[3], y + h - radii[3], 90]];
  centres.forEach(([cx, cy, start], i) => {
    const r = radii[i], where = ['top left', 'top right', 'bottom right', 'bottom left'][i];
    if (r < limits.minRadius || (box.shown && !box.shown[i])) return;
    const polar = (deg, d) => { const a = (start + deg) * Math.PI / 180; return [cx + Math.cos(a) * d, cy + Math.sin(a) * d]; };
    const probe = [25, 45, 65];
    const out = ground(probe.map((a) => polar(a, r + far)));
    const inDist = r - sw - far;
    const inn = inDist > 0.5 ? ground(probe.map((a) => polar(a, inDist))) : ground([[cx, cy], [cx + 0.6, cy + 0.6], [cx - 0.6, cy - 0.6]]);
    if (!out || !inn) { result.skipped.push(`${where}: something else is drawn over this corner`); return; }
    const ink = sw > 0 ? inkOver(out, inn) : null;
    const ringShows = sw > 0 && ink && seen(ink, out) >= limits.visible && seen(ink, inn) >= limits.visible;
    const shape = sw > 0 && ink && seen(ink, out) >= limits.visible ? ink : inn;   // what the outer curve is made of
    const corner = { where, r };

    const span = r + pad + 1;
    if (ringShows) {
      const rc = r - sw / 2, bins = new Array(6).fill(0);
      for (let Y = Math.floor(cy - span); Y <= Math.ceil(cy + span); Y++) for (let X = Math.floor(cx - span); X <= Math.ceil(cx + span); X++) {
        const dx = X + 0.5 - cx, dy = Y + 0.5 - cy, d = Math.hypot(dx, dy);
        if (Math.abs(d - rc) > sw / 2 + pad) continue;
        const rel = ((Math.atan2(dy, dx) * 180 / Math.PI - start) % 360 + 360) % 360;
        if (rel < 15 || rel >= 75) continue;
        const p = at(X + 0.5, Y + 0.5); if (!p) continue;
        bins[Math.floor((rel - 15) / 10)] += cover(p, d < rc ? inn : out, ink);
      }
      const per = rc * 10 * Math.PI / 180;
      const each = bins.map((v) => v / per);
      corner.ink = each.reduce((a, v) => a + v, 0) / each.length;
      corner.least = Math.min(...each);
      const base = result.straight ?? sw;
      corner.share = base ? corner.ink / base : null;
      if (corner.ink < limits.arcInk) result.problems.push(`${where}: the outline's curve has ${corner.ink.toFixed(2)} px of ink; a curve needs ${limits.arcInk} or it breaks up (draw outlines at least 2 device pixels wide)`);
      else if (corner.share !== null && corner.share < limits.arcToStraight) result.problems.push(`${where}: the outline is thinner on the curve (${corner.ink.toFixed(2)} px) than on its straight edges (${base.toFixed(2)} px)`);
      else if (base && corner.least / base < limits.arcBin) result.problems.push(`${where}: part of the outline's curve fades to ${(corner.least / base * 100).toFixed(0)}% of its straight edges`);
    }
    if (seen(shape, out) >= limits.visible) {
      // Softness of the outer curve: 4c(1-c) summed over the pixels along it, per pixel of length.
      // Only the pixels the curve itself passes through: what lies further in belongs to the box.
      // Browsers place a box's edge on a whole pixel, so the curve may sit up to a pixel or so from
      // where layout puts it: take the nearest position where an edge is found.
      const near = [];
      for (let Y = Math.floor(cy - span); Y <= Math.ceil(cy + span); Y++) for (let X = Math.floor(cx - span); X <= Math.ceil(cx + span); X++) {
        const dx = X + 0.5 - cx, dy = Y + 0.5 - cy, d = Math.hypot(dx, dy);
        if (Math.abs(d - r) > 3) continue;
        const rel = ((Math.atan2(dy, dx) * 180 / Math.PI - start) % 360 + 360) % 360;
        if (rel < 15 || rel >= 75) continue;
        const p = at(X + 0.5, Y + 0.5); if (!p) continue;
        const c = cover(p, out, shape); near.push([d - r, 4 * c * (1 - c)]);
      }
      let soft = 0;
      const inward = sw > 0 ? Math.min(1.5, sw / 2) : 1.5;   // further in is the outline's inner edge
      for (let shift = -1.5; shift <= 1.5; shift += 0.5) { let sum = 0; for (const [d, v] of near) if (d - shift >= -inward && d - shift <= 1.5) sum += v; soft = Math.max(soft, sum); }
      corner.soft = soft / (r * 60 * Math.PI / 180);
      const thin = sw > 0 && sw < 5;   // an outline's inner edge can fall in the same pixels; its ink is judged above
      if (corner.soft < limits.softMin) result.problems.push(`${where}: the curve is hard-edged (softness ${corner.soft.toFixed(2)}): drawn without anti-aliasing, or a bitmap scaled up`);
      else if (!thin && corner.soft > limits.softMax) result.problems.push(`${where}: the curve is blurred (softness ${corner.soft.toFixed(2)}): a bitmap drawn above its own resolution`);
    } else if (!ringShows) return;
    result.corners.push(corner);
  });
  return result;
}
