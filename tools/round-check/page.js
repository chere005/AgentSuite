// Runs in the page: lists every rounded box that is on screen, in device pixels, for meter.mjs.
// Returned as a string by web.mjs; keep it free of imports.
(() => {
  const k = window.devicePixelRatio, vw = window.innerWidth, vh = window.innerHeight;
  const seenIds = (window.__roundSeen ||= new WeakMap());
  let next = (window.__roundNext ||= 1);
  const boxes = [], problems = [], notes = { pseudo: 0 };
  // color-mix(), oklch() and friends compute to color(srgb ...) and the like: a 1px canvas turns any of them into sRGB.
  const COLOUR = /(?:rgba?|color|oklab|oklch|lab|lch|hsla?|hwb)\([^)]*\)/;
  let ink = null;
  const rgba = (s) => {
    const m = COLOUR.exec(s || ''); if (!m) return null;
    if (/^rgba?/.test(m[0])) { const p = m[0].slice(m[0].indexOf('(') + 1, -1).split(/[\s,\/]+/).filter(Boolean).map(parseFloat); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; }
    ink ||= Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true });
    ink.clearRect(0, 0, 1, 1); ink.fillStyle = '#000'; ink.fillStyle = m[0]; ink.fillRect(0, 0, 1, 1);
    const d = ink.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255];
  };
  const path = (el) => {
    const parts = [];
    for (let e = el; e && e.nodeType === 1 && parts.length < 4; e = e.parentElement) {
      const id = e.getAttribute('data-testid') || e.id;
      let s = e.tagName.toLowerCase() + (id ? `#${id}` : '');
      if (!id && e.classList.length && !/^(css-|r-)/.test(e.classList[0])) s += '.' + e.classList[0];
      parts.unshift(s); if (id) break;
    }
    const text = (el.innerText || el.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 30);
    return parts.join(' > ') + (text ? ` "${text}"` : '');
  };
  const opacityOf = (el) => { let o = 1; for (let e = el; e && e.nodeType === 1; e = e.parentElement) o *= parseFloat(getComputedStyle(e).opacity); return o; };
  // The part of a corner the meter reads has to be this element's own, on screen and not covered.
  const owns = (el, x, y) => { if (x < 1 || y < 1 || x > vw - 1 || y > vh - 1) return false; const hit = document.elementFromPoint(x, y); return !!hit && (hit === el || el.contains(hit)); };
  // Can scrolling still bring this hidden point of an element into view? Then it is only passing the edge of its scroll box, or
  // passing under a bar that sticks there. What a container cuts off for good, or covers at the end of the scroll, is a defect.
  const passing = (el, x, y) => {
    const more = (e) => { const s = getComputedStyle(e), root = e === document.scrollingElement, can = (o) => (root ? !/hidden|clip/.test(o) : /auto|scroll/.test(o));
      return { top: can(s.overflowY) && e.scrollTop > 0.5, bottom: can(s.overflowY) && e.scrollTop + e.clientHeight < e.scrollHeight - 1, left: can(s.overflowX) && e.scrollLeft > 0.5, right: can(s.overflowX) && e.scrollLeft + e.clientWidth < e.scrollWidth - 1 }; };
    const moves = { top: false, bottom: false, left: false, right: false };
    let pos = getComputedStyle(el).position;
    for (let e = el.parentElement; e && e !== document.body && e !== document.documentElement && pos !== 'fixed'; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (pos === 'absolute' && s.position === 'static' && s.transform === 'none') continue;
      pos = s.position;
      if (s.overflowX === 'visible' && s.overflowY === 'visible') continue;
      const r = e.getBoundingClientRect(), z = e.offsetWidth ? r.width / e.offsetWidth : 1, l = r.x + e.clientLeft * z, t = r.y + e.clientTop * z, m = more(e);
      const beyond = [y < t && 'top', y > t + e.clientHeight * z && 'bottom', x < l && 'left', x > l + e.clientWidth * z && 'right'].filter(Boolean);
      if (beyond.length) return beyond.every((side) => m[side]);
      for (const side in m) moves[side] ||= m[side];
    }
    if (pos !== 'fixed' && document.scrollingElement) { const m = more(document.scrollingElement); for (const side in m) moves[side] ||= m[side]; }
    for (let c = document.elementFromPoint(x, y); c && !c.contains(el); c = c.parentElement) {
      const s = getComputedStyle(c), r = c.getBoundingClientRect();
      if (s.position === 'sticky') return ['top', 'bottom', 'left', 'right'].some((side) => s[side] !== 'auto' && moves[side]);
      if (s.position === 'fixed') return moves[r.y + r.height / 2 < vh / 2 ? 'top' : 'bottom'];
    }
    return false;
  };
  const cornersShown = (el, b, inset) => {
    const pts = [[b.x + b.r[0], b.y + b.r[0], 225], [b.x + b.w - b.r[1], b.y + b.r[1], 315], [b.x + b.w - b.r[2], b.y + b.h - b.r[2], 45], [b.x + b.r[3], b.y + b.h - b.r[3], 135]];
    return pts.map(([cx, cy, a], i) => { const d = Math.max(0, b.r[i] - inset), on = (deg) => [cx + Math.cos(deg * Math.PI / 180) * d, cy + Math.sin(deg * Math.PI / 180) * d]; return owns(el, ...on(a)) && [a - 30, a + 30].every((deg) => owns(el, ...on(deg)) || !passing(el, ...on(deg))) && cx - b.r[i] >= 3 / k && cy - b.r[i] >= 3 / k && cx + b.r[i] <= vw - 3 / k && cy + b.r[i] <= vh - 3 / k; });
  };
  const push = (el, kind, css, extra) => {
    // css: box in CSS px. Everything the meter gets is in device px.
    const b = { ...extra, kind, name: path(el) + (kind === 'border' || kind === 'fill' ? '' : ` (${kind})`), x: css.x * k, y: css.y * k, w: css.w * k, h: css.h * k, r: css.r.map((v) => v * k), stroke: (css.stroke || 0) * k, opacity: opacityOf(el) };
    b.id = seenIds.get(el) + ':' + kind + (extra.sides ? extra.sides.map(Number).join('') : '');
    if (kind === 'ring' || kind === 'outline') {
      const r = el.getBoundingClientRect(), cut = b.opacity > 0.02 && cutBy(el, { x: r.x, y: r.y, w: r.width, h: r.height }, css);
      if (cut) problems.push({ name: b.name, id: b.id + ':cut', problem: `${cut.px.toFixed(1)} device px of this ${kind} are cut off (${cut.sides}) by ${cut.by}: draw it inside the box or give the container room` });
    }
    boxes.push(b);
  };

  // An outline or ring outside its box is cut when a container that clips ends right at the box.
  // Not judged where the container can still scroll that way: there the box is only passing the edge.
  const cutBy = (el, box, ring) => {
    let pos = getComputedStyle(el).position; const gone = new Set();
    for (let e = el.parentElement; e && e !== document.body && e !== document.documentElement && pos !== 'fixed'; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (pos === 'absolute' && s.position === 'static' && s.transform === 'none') continue;   // not its containing block: does not clip it
      pos = s.position;
      if (s.overflowX === 'visible' && s.overflowY === 'visible') continue;
      const r = e.getBoundingClientRect(), z = e.offsetWidth ? r.width / e.offsetWidth : 1;
      const l = r.x + e.clientLeft * z, t = r.y + e.clientTop * z, R = l + e.clientWidth * z, B = t + e.clientHeight * z;
      const over = [['top', s.overflowY, t - box.y, t - ring.y, e.scrollTop > 0.5], ['left', s.overflowX, l - box.x, l - ring.x, e.scrollLeft > 0.5],
        ['bottom', s.overflowY, box.y + box.h - B, ring.y + ring.h - B, e.scrollTop + e.clientHeight < e.scrollHeight - 1 && !/hidden|clip/.test(s.overflowY)],
        ['right', s.overflowX, box.x + box.w - R, ring.x + ring.w - R, e.scrollLeft + e.clientWidth < e.scrollWidth - 1 && !/hidden|clip/.test(s.overflowX)]];
      const cut = over.filter(([side, o, inBox, inRing, more]) => !gone.has(side) && o !== 'visible' && !more && inBox * k < 0.6 && inRing * k > 0.6);
      if (cut.length) return { sides: cut.map((c) => c[0]).join(', '), px: Math.max(...cut.map((c) => c[3])) * k, by: path(e).replace(/ "[^"]*"$/, '') };
      for (const [side, o, inBox] of over) if (o !== 'visible' && inBox * k >= 0.6) gone.add(side);   // that side is out of sight in here already: a box further out cuts nothing that shows
    }
    return null;
  };

  const style = document.createElement('style');
  style.textContent = '*{pointer-events:auto !important}';
  document.documentElement.appendChild(style);
  try {
    for (const el of document.querySelectorAll('body *')) {
      const s = getComputedStyle(el);
      if (s.display === 'none' || s.visibility !== 'visible') continue;
      if (el.closest('[data-round-skip]')) continue;
      const rect = el.getBoundingClientRect();
      if (rect.width < 6 || rect.height < 6 || rect.bottom < 0 || rect.top > vh || rect.right < 0 || rect.left > vw) continue;
      if (!seenIds.has(el)) seenIds.set(el, next++);
      for (const pseudo of ['::before', '::after']) { const p = getComputedStyle(el, pseudo); if (p.content !== 'none' && parseFloat(p.borderTopLeftRadius) > 0 && (parseFloat(p.borderTopWidth) > 0 || rgba(p.backgroundColor)?.[3] > 0)) notes.pseudo++; }

      if (/pixelated|crisp-edges/.test(s.imageRendering) && (el instanceof HTMLImageElement || el instanceof HTMLCanvasElement || s.backgroundImage !== 'none'))
        problems.push({ name: path(el), id: seenIds.get(el) + ':rendering', problem: `image-rendering: ${s.imageRendering} draws this without smoothing` });
      if (el instanceof HTMLCanvasElement && el.width && rect.width * k >= 16 && el.width < rect.width * k * 0.98)
        problems.push({ name: path(el), id: seenIds.get(el) + ':canvas', problem: `canvas holds ${el.width} px but is shown ${Math.round(rect.width * k)} device px wide: size its backing store by devicePixelRatio` });
      if (el instanceof HTMLImageElement && el.complete && el.naturalWidth && rect.width * k >= 16 && !/\.svg(\?|#|$)|^data:image\/svg/i.test(el.currentSrc) && el.naturalWidth < rect.width * k * 0.95 && s.objectFit !== 'none')
        problems.push({ name: path(el), id: seenIds.get(el) + ':bitmap', problem: `bitmap is ${el.naturalWidth} px wide but shown ${Math.round(rect.width * k)} device px wide: use a vector or a larger image` });

      if (el instanceof SVGElement) {
        const tag = el.tagName.toLowerCase();
        if (tag !== 'rect' && tag !== 'circle') continue;
        const m = el.getScreenCTM(); if (!m || Math.abs(m.b) > 1e-3 || Math.abs(m.c) > 1e-3 || Math.abs(m.a - m.d) > 1e-3) continue;
        const sc = m.a, sw = s.stroke !== 'none' ? parseFloat(s.strokeWidth) * sc : 0, stroke = sw ? rgba(s.stroke) : null, fill = s.fill !== 'none' ? rgba(s.fill) : null;
        const r = tag === 'circle' ? rect.width / 2 : Math.min(parseFloat(s.rx) || 0, parseFloat(s.ry) || parseFloat(s.rx) || 0) * sc;
        if (!(r > 0) || (stroke && !/^(none|)$/.test(s.strokeDasharray))) continue;
        // A shape that is one stroke of an icon, with others drawn across it, cannot be read on its own.
        const mine = el.getBoundingClientRect(), crossed = [...(el.ownerSVGElement?.querySelectorAll('path,line,polyline,polygon,rect,circle,ellipse,text,use') || [])].some((o) => { if (o === el) return false; const b = o.getBoundingClientRect(); return b.width + b.height > 0 && b.left < mine.right + sw && b.right > mine.left - sw && b.top < mine.bottom + sw && b.bottom > mine.top - sw; });
        if (crossed) continue;
        const css = { x: rect.x - sw / 2, y: rect.y - sw / 2, w: rect.width + sw, h: rect.height + sw, r: [0, 0, 0, 0].map(() => r + sw / 2), stroke: sw };
        const shown = cornersShown(el, { ...css }, sw ? sw / 2 : 1);
        push(el, sw ? 'border' : 'fill', css, { strokeColor: stroke?.slice(0, 3), strokeAlpha: (stroke?.[3] ?? 1) * parseFloat(s.strokeOpacity || 1), fill: fill && [fill[0], fill[1], fill[2], fill[3] * parseFloat(s.fillOpacity || 1)], shown });
        continue;
      }
      if (!(el instanceof HTMLElement)) continue;
      const sx = el.offsetWidth ? rect.width / el.offsetWidth : 1, sy = el.offsetHeight ? rect.height / el.offsetHeight : 1;
      const tf = s.transform !== 'none' ? s.transform.match(/matrix\(([^)]+)\)/) : null;
      if (Math.abs(sx - sy) > 0.02 || (tf && (Math.abs(parseFloat(tf[1].split(',')[1])) > 1e-3))) continue;   // stretched or turned
      const rad = [s.borderTopLeftRadius, s.borderTopRightRadius, s.borderBottomRightRadius, s.borderBottomLeftRadius].map((v) => { const [a, b] = v.split(' '); const pct = (t, of) => (t.endsWith('%') ? parseFloat(t) / 100 * of : parseFloat(t)); return Math.min(pct(a, el.offsetWidth), pct(b || a, el.offsetHeight)) * sx; })
        .map((v) => Math.min(v, rect.width / 2, rect.height / 2));
      if (!rad.some((v) => v > 0)) continue;
      const bg = rgba(s.backgroundColor), plain = s.backgroundImage === 'none';
      const fill = plain ? bg : null;
      const widths = [s.borderTopWidth, s.borderRightWidth, s.borderBottomWidth, s.borderLeftWidth].map(parseFloat);
      const colors = [s.borderTopColor, s.borderRightColor, s.borderBottomColor, s.borderLeftColor];
      const styles = [s.borderTopStyle, s.borderRightStyle, s.borderBottomStyle, s.borderLeftStyle];
      const even = widths.every((v) => v === widths[0]) && colors.every((v) => v === colors[0]) && styles.every((v) => v === 'solid');
      const bc = rgba(colors[0]);
      const shadows = (s.boxShadow === 'none' ? '' : s.boxShadow).split(/,(?![^(]*\))/).map((m) => {
        const col = rgba(m), nums = m.replace(COLOUR, '').trim().split(/\s+/).filter((t) => /px$/.test(t)).map(parseFloat);
        return col && col[3] > 0.02 && nums.length >= 4 && !nums[0] && !nums[1] && !nums[2] && nums[3] > 0 ? { col, sp: nums[3] * sx, inset: /inset/.test(m) } : null;
      }).filter(Boolean);
      const bc0 = rgba(s.borderTopColor);
      const base = { x: rect.x, y: rect.y, w: rect.width, h: rect.height, r: rad };
      // A stripe down one side drawn as an inset shadow follows the curve: there it is what the corner is made of.
      const stripes = [null, null, null, null];
      for (const m of (s.boxShadow === 'none' ? '' : s.boxShadow).split(/,(?![^(]*\))/)) {
        const col = rgba(m), n = m.replace(COLOUR, '').trim().split(/\s+/).filter((t) => /px$/.test(t)).map(parseFloat);
        if (!/inset/.test(m) || !col || col[3] < 0.02 || n.length < 4 || n[2] || n[3] || !!n[0] === !!n[1]) continue;
        for (const i of n[0] > 0 ? [0, 3] : n[0] < 0 ? [1, 2] : n[1] > 0 ? [0, 1] : [2, 3]) stripes[i] = col;
      }
      // Something filled with the border's colour, clipped along the border's inner curve: both are softened there, and a seam shows.
      if (even && widths[0] > 0 && bc0 && bc0[3] > 0.99 && /hidden|clip/.test(s.overflowX + s.overflowY)) for (const c of el.children) {
        const cs = getComputedStyle(c), cb = rgba(cs.backgroundColor), r = c.getBoundingClientRect(), w = widths[0] * sx;
        if (cs.display === 'none' || cs.visibility !== 'visible' || !cb || cb[3] < 0.99 || cb.some((v, i) => i < 3 && Math.abs(v - bc0[i]) > 2)) continue;
        const l = r.x - rect.x - w < 1, t = r.y - rect.y - w < 1, R = rect.right - r.right - w < 1, B = rect.bottom - r.bottom - w < 1;
        if (r.width && r.height && [l && t, R && t, R && B, l && B].some((on, i) => on && rad[i] - w > 2))
          problems.push({ name: path(el), id: seenIds.get(el) + ':seam', problem: 'a seam shows round the corner: a child of the border\'s own colour lies against the border\'s inner curve. Make it part of the border (a wider side)' });
      }
      // An outline drawn inwards over the box's own edge hides that edge: the outline is judged instead.
      const oWide = parseFloat(s.outlineWidth), oOff = parseFloat(s.outlineOffset) || 0, oCol = s.outlineStyle === 'solid' && oWide > 0 ? rgba(s.outlineColor) : null;
      const hidden = !!oCol && oCol[3] > 0.99 && oOff < 0 && oWide + oOff > -0.5 && -oOff >= (even ? widths[0] : 0);
      if (even && widths[0] > 0 && bc && bc[3] > 0.02) {
        const bw = widths[0] * sx;
        // A solid ring of the border's own colour, touching it, is one outline with it.
        const same = (ring) => ring && bc[3] > 0.99 && ring.col[3] > 0.99 && ring.col.every((v, i) => Math.abs(v - bc[i]) < 1);
        const out = shadows.find((r) => !r.inset), inn = shadows.find((r) => r.inset);
        const so = same(out) ? out.sp : 0, si = same(inn) ? inn.sp : 0;
        if (so) shadows.splice(shadows.indexOf(out), 1);
        if (si) shadows.splice(shadows.indexOf(inn), 1);
        push(el, 'border', { x: base.x - so, y: base.y - so, w: base.w + 2 * so, h: base.h + 2 * so, r: rad.map((v) => (v > 0 ? v + so : 0)), stroke: bw + so + si }, { strokeColor: bc.slice(0, 3), strokeAlpha: bc[3], fill: plain ? fill : undefined, unknownFill: !plain, shown: hidden ? [false, false, false, false] : cornersShown(el, base, bw / 2) });
      } else {
        // Sides that differ (a stripe down the left, say): a corner is judged only where its two sides are alike.
        const line = [0, 1, 2, 3].map((i) => { const c = rgba(colors[i]); return widths[i] > 0 && styles[i] !== 'none' && c && c[3] > 0.02 ? `${styles[i]} ${widths[i]} ${colors[i]}` : ''; });
        const pairs = [[0, 3], [0, 1], [2, 1], [2, 3]], on = hidden ? [] : cornersShown(el, base, 1);
        for (const kind of new Set(line)) {
          const shown = pairs.map(([a, b], i) => on[i] && line[a] === kind && line[b] === kind);
          if (!shown.some(Boolean)) continue;
          if (!kind) { if ((bg && bg[3] > 0.02) || !plain || el instanceof HTMLImageElement) push(el, 'fill', base, { shown, stripes, fill: plain && bg ? bg : undefined }); continue; }
          const i = line.indexOf(kind), c = rgba(colors[i]);
          if (styles[i] === 'solid') push(el, 'border', { ...base, stroke: widths[i] * sx }, { strokeColor: c.slice(0, 3), strokeAlpha: c[3], fill: plain ? fill : undefined, unknownFill: !plain, sides: line.map((l) => l === kind), shown });
        }
      }
      // Rings drawn as shadows or outlines.
      const bwEven = even ? widths[0] * sx : 0;
      for (const { col, sp, inset } of shadows) {
        if (inset) { const css = { x: rect.x + bwEven, y: rect.y + bwEven, w: rect.width - 2 * bwEven, h: rect.height - 2 * bwEven, r: rad.map((v) => Math.max(0, v - bwEven)), stroke: sp }; push(el, 'inset ring', css, { strokeColor: col.slice(0, 3), strokeAlpha: col[3], fill: plain ? fill : undefined, unknownFill: !plain, shown: cornersShown(el, css, sp / 2) }); }
        else { const css = { x: rect.x - sp, y: rect.y - sp, w: rect.width + 2 * sp, h: rect.height + 2 * sp, r: rad.map((v) => (v > 0 ? v + sp : 0)), stroke: sp }; push(el, 'ring', css, { strokeColor: col.slice(0, 3), strokeAlpha: col[3], fill: null, shown: cornersShown(el, base, 1) }); }
      }
      if (s.outlineStyle === 'solid' && parseFloat(s.outlineWidth) > 0) {
        const col = rgba(s.outlineColor), ow = parseFloat(s.outlineWidth) * sx, off = (parseFloat(s.outlineOffset) || 0) * sx, g = ow + off;   // a negative offset draws it inside the box
        if (col && col[3] > 0.02) push(el, 'outline', { x: rect.x - g, y: rect.y - g, w: rect.width + 2 * g, h: rect.height + 2 * g, r: rad.map((v) => (v > 0 ? Math.max(0, v + g) : 0)), stroke: ow }, { strokeColor: col.slice(0, 3), strokeAlpha: col[3], fill: null, shown: cornersShown(el, base, 1) });
      }
    }
  } finally { style.remove(); window.__roundNext = next; }
  return { boxes, problems, notes, dpr: k, vw, vh, scrollH: document.documentElement.scrollHeight };
})()
