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
  minRadius: 5,        // corners smaller than this have no curve to judge
  binRadius: 12,       // ... and only larger ones are also judged stretch by stretch
  visible: 6,          // CIE76 colour difference below which a line cannot be seen against its ground
  arcInk: 1.2,         // least ink on a curve, in device pixels of full-strength line (a 1px outline has 0.5 to 0.9, a 2px one 1.24 or more wherever it falls on the pixels)
  arcToStraight: 0.6,  // a curve carries at least this share of its straight edges' ink
  arcBin: 0.45,        // ... and no 10 degree stretch of it falls below this share
  softMin: 0.2,        // softness of an anti-aliased edge is about 0.7, down to 0.27 on a small dot; none at all is 0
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
      if (box.sides && !box.sides[['top', 'right', 'bottom', 'left'].indexOf(side)]) continue;   // sides drawn another way
      const a = Math.ceil(from), b = Math.floor(to);
      if (b - a < 4) continue;
      const steps = []; for (let t = a; t < b; t++) steps.push(t + 0.5);
      const off = (t, d) => { const [px, py] = point(t); return [px + inward[0] * d, py + inward[1] * d]; };
      // Row by row across the edge: the ground on each side is the first pair of rows that match and
      // are one colour along the run, so a focus ring or a neighbour a few pixels off is not taken for it.
      const rowAt = (d) => {
        const px = steps.map((t) => at(...off(t, d))); if (px.some((p) => !p)) return null;
        const lo = [0, 1, 2].map((k) => Math.min(...px.map((p) => p[k]))), hi = [0, 1, 2].map((k) => Math.max(...px.map((p) => p[k])));
        return { px, colour: [0, 1, 2].map((k) => px.reduce((s, p) => s + p[k], 0) / px.length), even: seen(lo, hi) < 4 };
      };
      const settleRow = (from, step) => {
        for (let i = 0; i < 8; i++) {
          const d = from + i * step, r1 = rowAt(d), r2 = rowAt(d + step);
          if (!r1 || !r2) return null;
          if (r1.even && r2.even && seen(r1.colour, r2.colour) < 1.5) return { colour: r2.colour, d: d + step };
        }
        return null;
      };
      const frac = (point(steps[0])[inward[0] ? 0 : 1] % 1 + 1) % 1, first = inward[0] + inward[1] > 0 ? 0.5 - frac : frac - 0.5;   // d of the first pixel row outside
      const outAt = settleRow(first - (first > -0.01 ? 1 : 0), -1), innAt = settleRow(Math.ceil(sw) + first + (first < -0.99 ? 1 : 0) + 1, 1);
      if (!outAt || !innAt || outAt.d < -3.6) continue;
      const out = outAt.colour, inn = innAt.colour;
      const ink = inkOver(out, inn);
      if (seen(ink, out) < limits.visible || seen(ink, inn) < limits.visible) continue;
      let sum = 0, n = steps.length;
      for (let d = outAt.d; d <= innAt.d + 0.01; d++) { const row = rowAt(d); if (!row) { n = 0; break; } for (const p of row.px) sum += cover(p, d < sw / 2 ? out : inn, ink); }
      if (n) edges.push({ side, ink: sum / n });
    }
    if (edges.length) result.straight = edges.reduce((a, e) => a + e.ink, 0) / edges.length;
  }

  const centres = [[x + radii[0], y + radii[0], 180], [x + w - radii[1], y + radii[1], 270], [x + w - radii[2], y + h - radii[2], 0], [x + radii[3], y + h - radii[3], 90]];
  centres.forEach(([cx, cy, start], i) => {
    const r = radii[i], where = ['top left', 'top right', 'bottom right', 'bottom left'][i];
    if (r < limits.minRadius || (box.shown && !box.shown[i])) return;
    const polar = (deg, d) => { const a = (start + deg) * Math.PI / 180; return [cx + Math.cos(a) * d, cy + Math.sin(a) * d]; };
    // The colour at each distance from the curve, averaged along it. The ground on either side is
    // the first stretch where that colour stops changing, so a neighbour a few pixels away (a box
    // nested in a box, a ring around a button) is not taken for it.
    const span0 = r + 8, sums = new Map();
    for (let Y = Math.floor(cy - span0); Y <= Math.ceil(cy + span0); Y++) for (let X = Math.floor(cx - span0); X <= Math.ceil(cx + span0); X++) {
      const dx = X + 0.5 - cx, dy = Y + 0.5 - cy, d = Math.hypot(dx, dy) - r;
      if (d < -7 - sw || d > 7) continue;
      const rel = ((Math.atan2(dy, dx) * 180 / Math.PI - start) % 360 + 360) % 360;
      if (rel < 15 || rel >= 75) continue;
      const p = at(X + 0.5, Y + 0.5); if (!p) continue;
      for (const key of [Math.floor(d * 2), Math.floor(d * 2) - 1]) {   // rings 1 px wide, every half pixel
        const e = sums.get(key) || { n: 0, sum: [0, 0, 0], lo: [9, 9, 9], hi: [0, 0, 0] };
        for (let k = 0; k < 3; k++) { e.sum[k] += p[k]; e.lo[k] = Math.min(e.lo[k], p[k]); e.hi[k] = Math.max(e.hi[k], p[k]); }
        e.n++; sums.set(key, e);
      }
    }
    // A ring counts as ground only if it is one colour all the way along: text or a picture behind is not.
    const ringAt = (d) => { const e = sums.get(Math.round(d * 2) - 1); return e && e.n >= 2 ? { colour: e.sum.map((v) => v / e.n), even: seen(e.lo, e.hi) < 4 } : null; };
    const settle = (from, step) => {
      for (let i = 0; i < 8; i++) {
        const d = from + i * step, a = ringAt(d), b = ringAt(d + step), c = ringAt(d + 2 * step);
        if (!a || !b) return null;
        if (a.even && b.even && seen(a.colour, b.colour) < 1.5 && (!c || seen(a.colour, c.colour) < 3)) return { colour: b.colour, d: d + step };
      }
      return null;
    };
    const outAt = settle(1, 0.5); let innAt = settle(-sw - 1, -0.5);
    // A picture that nearly touches the curve leaves no room to read the fill beside it: use the known fill.
    const known = !sw && (box.stripes?.[i] || ((!innAt || innAt.d < -2.5) && box.fill));
    if (known && outAt) {
      const colour = toL(mix(toS(outAt.colour), known, (known[3] ?? 1) * (box.opacity ?? 1))), edge = ringAt(-1)?.colour;
      // ... unless a picture covers that fill right up to the curve: then the curve is the picture's, in its own colour.
      const c = edge ? cover(edge, outAt.colour, colour) : 0, blend = outAt.colour.map((v, k) => v + (colour[k] - v) * c);
      if (box.stripes?.[i] || !edge || seen(edge, blend) < limits.visible) innAt = { d: -1, colour };
    }
    const out = outAt?.colour, inn = innAt?.colour;
    if (!out || !inn) { result.skipped.push(`${where}: something else is drawn over this corner`); return; }
    if (outAt.d > 2) { result.skipped.push(`${where}: a neighbour sits too close to read this corner at this scale`); return; }
    const ink = sw > 0 ? inkOver(out, inn) : null;
    const ringShows = sw > 0 && ink && seen(ink, out) >= limits.visible && seen(ink, inn) >= limits.visible;
    const shape = sw > 0 && ink && seen(ink, out) >= limits.visible ? ink : inn;   // what the outer curve is made of
    const corner = { where, r };

    const span = r + pad + 1;
    if (ringShows) {
      const rc = r - sw / 2, bins = new Array(6).fill(0);
      for (let Y = Math.floor(cy - span); Y <= Math.ceil(cy + span); Y++) for (let X = Math.floor(cx - span); X <= Math.ceil(cx + span); X++) {
        const dx = X + 0.5 - cx, dy = Y + 0.5 - cy, d = Math.hypot(dx, dy);
        if (d - r > outAt.d || d - r < innAt.d) continue;   // between the two grounds, and no further
        const rel = ((Math.atan2(dy, dx) * 180 / Math.PI - start) % 360 + 360) % 360;
        if (rel < 15 || rel >= 75) continue;
        const p = at(X + 0.5, Y + 0.5); if (!p) continue;
        bins[Math.floor((rel - 15) / 10)] += cover(p, d < rc ? inn : out, ink);
      }
      const per = rc * 10 * Math.PI / 180;
      const each = bins.map((v) => v / per);
      corner.ink = each.reduce((a, v) => a + v, 0) / each.length;
      corner.least = Math.min(...each);
      // More ink than the outline is wide is something beside the edge (a shadow, a letter, the box's own fill), not outline.
      const base = Math.min(result.straight ?? sw, sw + 0.3);
      corner.share = base ? corner.ink / base : null;
      if (corner.ink < limits.arcInk) result.problems.push(`${where}: the outline's curve has ${corner.ink.toFixed(2)} px of ink; a curve needs ${limits.arcInk} or it breaks up (draw outlines at least 2 device pixels wide)`);
      else if (corner.share !== null && corner.share < limits.arcToStraight) result.problems.push(`${where}: the outline is thinner on the curve (${corner.ink.toFixed(2)} px) than on its straight edges (${base.toFixed(2)} px)`);
      else if (base && r >= limits.binRadius && corner.least / base < limits.arcBin) result.problems.push(`${where}: part of the outline's curve fades to ${(corner.least / base * 100).toFixed(0)}% of its straight edges`);
    }
    if (seen(shape, out) >= limits.visible) {
      // Softness of the outer curve: 4c(1-c) summed over the pixels along it, per pixel of length.
      // Only the pixels the curve itself passes through: what lies further in belongs to the box.
      // Browsers place a box's edge on a whole pixel, so the curve may sit up to a pixel or so from
      // where layout puts it: take the nearest position where an edge is found.
      // An outline too faint to see on its ground shows no curve of its own: what is seen is the fill's, at the outline's inner edge.
      const e = sw > 0 && shape === inn ? Math.max(1, r - sw) : r;
      const near = [];
      for (let Y = Math.floor(cy - span); Y <= Math.ceil(cy + span); Y++) for (let X = Math.floor(cx - span); X <= Math.ceil(cx + span); X++) {
        const dx = X + 0.5 - cx, dy = Y + 0.5 - cy, d = Math.hypot(dx, dy);
        if (Math.abs(d - e) > 3) continue;
        const rel = ((Math.atan2(dy, dx) * 180 / Math.PI - start) % 360 + 360) % 360;
        if (rel < 15 || rel >= 75) continue;
        const p = at(X + 0.5, Y + 0.5); if (!p) continue;
        const c = cover(p, out, shape); near.push([d - e, 4 * c * (1 - c), c >= 0.5]);
      }
      // A blur blends as much on the box's side of the middle as on the ground's. Blending on the ground's side alone is a
      // second ground there (a pale track on a card), so blur counts twice the side that has less.
      let soft = 0, blur = 0;
      const inward = sw > 0 && e === r ? Math.min(1.5, sw / 2) : Math.min(1.5, -innAt.d - (r - e));   // further in is the outline's inner edge, or what the box holds
      for (let shift = -1.5; shift <= 1.5; shift += 0.5) {
        let sum = 0, own = 0;
        for (const [d, v, mostly] of near) if (d - shift >= -inward && d - shift <= 1.5 && d <= outAt.d + r - e) { sum += v; if (mostly) own += v; }   // past outAt.d is a neighbour's edge
        soft = Math.max(soft, sum); blur = Math.max(blur, 2 * Math.min(own, sum - own));
      }
      corner.soft = soft / (e * 60 * Math.PI / 180);
      corner.blur = blur / (e * 60 * Math.PI / 180);
      const thin = sw > 0 && sw < 5;   // an outline's inner edge can fall in the same pixels; its ink is judged above
      if (corner.soft < limits.softMin) result.problems.push(`${where}: the curve is hard-edged (softness ${corner.soft.toFixed(2)}): drawn without anti-aliasing, or a bitmap scaled up`);
      else if (!thin && corner.blur > limits.softMax) result.problems.push(`${where}: the curve is blurred (softness ${corner.blur.toFixed(2)}): a bitmap drawn above its own resolution`);
    } else if (!ringShows) return;
    result.corners.push(corner);
  });
  return result;
}
