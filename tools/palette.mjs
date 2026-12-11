// Reference implementation of the AgentSuite palette standard (palettes.md). ES module, no dependencies.
// Apps copy this file (JS) or port it (other languages) and must pass tools/palette-vectors.json.
//   node tools/palette.mjs <hex> <background-hex> [palette.json]   prints adapt(hex, background, palette)

export const DARK_LUMINANCE = 0.18;
export const MIN_CONTRAST = 3;
export const STEP = 0.02;
export const TARGET_CONTRAST = 4.5;

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

export function parseHex(hex) {
  const m = /^#([0-9a-fA-F]{6})$/.exec(String(hex));
  if (!m) throw new Error(`bad hex ${hex}`);
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function toHex(rgb) {
  return '#' + rgb.map(v => clamp(Math.round(v), 0, 255).toString(16).padStart(2, '0')).join('');
}

const toLinear = c => { c /= 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
const fromLinear = l => 255 * (l <= 0.0031308 ? 12.92 * l : 1.055 * l ** (1 / 2.4) - 0.055);

/** WCAG 2.x relative luminance. */
export function luminance(hex) {
  const [r, g, b] = parseHex(hex).map(toLinear);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** WCAG 2.x contrast ratio, 1..21. */
export function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** sRGB hex to [L, C, h] (OKLCH, h in degrees). */
export function toOklch(hex) {
  const [r, g, b] = parseHex(hex).map(toLinear);
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s;
  const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  const C = Math.hypot(A, B);
  return [L, C, C < 1e-6 ? 0 : ((Math.atan2(B, A) * 180 / Math.PI) + 360) % 360];
}

function oklchToLinear(L, C, h) {
  const a = C * Math.cos(h * Math.PI / 180), b = C * Math.sin(h * Math.PI / 180);
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
}

const inGamut = lin => lin.every(v => v >= -1e-6 && v <= 1 + 1e-6);

/** [L, C, h] to hex. Chroma is reduced (hue and L kept) until the colour fits sRGB. */
export function fromOklch([L, C, h]) {
  L = clamp(L, 0, 1);
  let lin = oklchToLinear(L, C, h);
  if (!inGamut(lin)) {
    let lo = 0, hi = C;
    for (let i = 0; i < 40; i++) {
      const mid = (lo + hi) / 2;
      if (inGamut(oklchToLinear(L, mid, h))) lo = mid; else hi = mid;
    }
    lin = oklchToLinear(L, lo, h);
  }
  return toHex(lin.map(v => fromLinear(clamp(v, 0, 1))));
}

const lower = hex => String(hex).toLowerCase();

/** Show `hex` (an authored colour) on `background`. Returns lowercase #rrggbb. */
export function adapt(hex, background, palette) {
  hex = lower(hex);
  const entries = [...Object.values(palette?.ink ?? {}), ...Object.values(palette?.colors ?? {})];
  const dark = luminance(background) < DARK_LUMINANCE;
  // a. an authored palette colour maps to its other-mode variant
  for (const e of entries) {
    if (dark && lower(e.light) === hex) return lower(e.dark);
    if (!dark && lower(e.dark) === hex) return lower(e.light);
  }
  // b. already readable
  if (contrast(hex, background) >= MIN_CONTRAST) return hex;
  // c. keep the hue: from the background's lightness, step toward the readable side (lighter on dark,
  //    darker on light) until the contrast reaches TARGET_CONTRAST (or L hits 0 or 1)
  const [, C, h] = toOklch(hex);
  const dir = dark ? 1 : -1;
  let target = toOklch(background)[0];
  for (;;) {
    target = clamp(Math.round((target + dir * STEP) * 1e6) / 1e6, 0, 1);
    const out = fromOklch([target, C, h]);
    if (contrast(out, background) >= TARGET_CONTRAST || target <= 0 || target >= 1) return out;
  }
}

/**
 * Highlighter strokes are stored pre-mixed: stored = base*(1-share) + paper*share (per channel).
 * Un-mix with the authored paper, re-mix with the displayed paper at the same share. share in [0,1).
 */
export function remix(stored, authoredPaper, displayedPaper, share) {
  if (!(share >= 0 && share < 1)) return lower(stored);
  const s = parseHex(stored), a = parseHex(authoredPaper), d = parseHex(displayedPaper);
  return toHex(s.map((v, i) => {
    const base = clamp((v - a[i] * share) / (1 - share), 0, 255);
    return base * (1 - share) + d[i] * share;
  }));
}

if (typeof process !== 'undefined' && process.argv[1]) {
  const { pathToFileURL } = await import('node:url');
  if (import.meta.url === pathToFileURL(process.argv[1]).href) {
    const { readFileSync } = await import('node:fs');
    const [, , hex, bg, file] = process.argv;
    if (hex && bg) console.log(adapt(hex, bg, file ? JSON.parse(readFileSync(file, 'utf8')) : {}));
  }
}
