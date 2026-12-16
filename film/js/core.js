/* ============================================================================
   MORI demo film — core helpers, palette, data facts, shared chrome
   Everything is drawn on a 1920×1080 Canvas 2D at a deterministic time t.
   ========================================================================== */

const W = 1920;
const H = 1080;

const C = {
  ivory: '#f3efe5',
  ivoryDeep: '#eae4d5',
  paper: '#faf7f0',
  paperWarm: '#f5f0e5',
  paperDeep: '#ece6d8',
  ink: '#22241f',
  inkSoft: '#3b3e36',
  muted: '#6e6b62',
  faint: '#928d7f',
  line: '#ded7c8',
  lineStrong: '#c8bfab',
  lavender: '#8c7aa8',
  lavenderDeep: '#65537f',
  lavenderSoft: '#dcd3e9',
  lavenderWash: '#eee9f5',
  blue: '#6f93ab',
  blueDeep: '#4c7189',
  blueSoft: '#d5e1eb',
  blueWash: '#e9f0f5',
  sage: '#6f8a6a',
  sageDeep: '#4f694a',
  sageSoft: '#d8e2d2',
  sageWash: '#ecf2e8',
  clay: '#c0765a',
  clayDeep: '#985239',
  claySoft: '#eed3c7',
  clayWash: '#f8ebe3',
  gold: '#b9943f',
  goldDeep: '#8a6b25',
  goldSoft: '#f0e3c4',
  goldWash: '#faf2df',
};

const FONT = {
  serif: '"Fraunces Variable", "Iowan Old Style", Georgia, serif',
  sans: '"Instrument Sans Variable", "Avenir Next", system-ui, sans-serif',
  mono: '"JetBrains Mono Variable", ui-monospace, "SF Mono", Menlo, monospace',
};

const HEX_RGB = {};
function rgbOf(hex) {
  if (!HEX_RGB[hex]) {
    const h = hex.replace('#', '');
    HEX_RGB[hex] = [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }
  return HEX_RGB[hex];
}
function rgba(hex, a) {
  const [r, g, b] = rgbOf(hex);
  return `rgba(${r},${g},${b},${a})`;
}
function mix(h1, h2, t) {
  const a = rgbOf(h1), b = rgbOf(h2);
  const c = a.map((v, i) => Math.round(v + (b[i] - v) * t));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

const GOAL_META = {
  energy: { accent: C.lavender, deep: C.lavenderDeep, wash: C.lavenderWash, soft: C.lavenderSoft, label: 'Energy', short: 'Battery peak-shaving' },
  features: { accent: C.sage, deep: C.sageDeep, wash: C.sageWash, soft: C.sageSoft, label: 'Features', short: 'Feature panel under budget' },
  sensors: { accent: C.blue, deep: C.blueDeep, wash: C.blueWash, soft: C.blueSoft, label: 'Sensors', short: 'Sensor coupling diagnosis' },
  audit: { accent: C.clay, deep: C.clayDeep, wash: C.clayWash, soft: C.claySoft, label: 'Audit', short: 'Duplicate payment recovery' },
};

/* ------------------------------- state ---------------------------------- */

let TL = null;
let DATA = null;
let FACTS = null;
let IMG = {};
let SCENE_MAP = {};
let grainCanvas = null;

/* ------------------------------- math ----------------------------------- */

const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const lerp = (a, b, t) => a + (b - a) * t;
const easeOut = (t) => 1 - Math.pow(1 - clamp(t), 3);
const easeOutQuint = (t) => 1 - Math.pow(1 - clamp(t), 5);
const easeInOut = (t) => {
  t = clamp(t);
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
};
const smooth = (t) => {
  t = clamp(t);
  return t * t * (3 - 2 * t);
};
const easeOutBack = (t) => {
  t = clamp(t);
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
};
const prog = (t, a, dur) => clamp((t - a) / dur);
/* appear (0→1) at a, optional fade out starting at b */
function app(t, a, inD = 0.5, outD = 0.0001, b = Infinity) {
  const i = easeOut(clamp((t - a) / inD));
  const o = b === Infinity ? 1 : 1 - easeInOut(clamp((t - (b - outD)) / outD));
  return i * o;
}
function fadeIO(t, a, b, inD = 0.5, outD = 0.35) {
  const i = easeOut(clamp((t - a) / inD));
  const o = 1 - easeInOut(clamp((t - (b - outD)) / outD));
  return i * o;
}
function pulseAt(t, center, width = 0.5) {
  const d = (t - center) / width;
  return Math.exp(-d * d);
}

/* ------------------------------ drawing --------------------------------- */

function font(weight, size, family = 'sans', italic = false) {
  const fam = FONT[family] || FONT.sans;
  ctx.font = `${italic ? 'italic ' : ''}${weight} ${size}px ${fam}`;
}

function applyText(o) {
  const { size = 22, weight = 500, family = 'sans', color = C.ink, align = 'left', italic = false, ls = 0, baseline = 'alphabetic' } = o;
  font(weight, size, family, italic);
  ctx.letterSpacing = ls ? `${ls}px` : '0px';
  ctx.textAlign = align;
  ctx.textBaseline = baseline;
  ctx.fillStyle = color;
}

function txt(s, x, y, o = {}) {
  const alpha = o.alpha === undefined ? 1 : o.alpha;
  if (alpha <= 0.002) return;
  ctx.save();
  if (alpha < 1) ctx.globalAlpha *= alpha;
  applyText(o);
  ctx.fillText(s, x, y);
  ctx.restore();
}

function measure(s, o = {}) {
  ctx.save();
  applyText(o);
  const w = ctx.measureText(s).width;
  ctx.restore();
  return w;
}

function wrapLines(s, maxW, o = {}) {
  ctx.save();
  applyText(o);
  const words = s.split(/\s+/);
  const lines = [];
  let cur = '';
  for (const w of words) {
    const test = cur ? cur + ' ' + w : w;
    if (ctx.measureText(test).width > maxW && cur) {
      lines.push(cur);
      cur = w;
    } else {
      cur = test;
    }
  }
  if (cur) lines.push(cur);
  ctx.restore();
  return lines;
}

/* Draw wrapped paragraph; returns the y of the baseline after the last line. */
function paragraph(s, x, y, maxW, lineH, o = {}) {
  const lines = wrapLines(s, maxW, o);
  const alpha = o.alpha === undefined ? 1 : o.alpha;
  lines.forEach((line, i) => txt(line, x, y + i * lineH, { ...o, alpha }));
  return y + lines.length * lineH;
}

/* Rich single-line text: array of runs [{t, italic, color, weight, family, size}] */
function runsText(runs, x, y, base = {}) {
  let cx = x;
  const align = base.align || 'left';
  if (align !== 'left') {
    let total = 0;
    for (const r of runs) total += measure(r.t, { ...base, ...r });
    cx = align === 'center' ? x - total / 2 : x - total;
  }
  for (const r of runs) {
    const o = { ...base, ...r, align: 'left' };
    txt(r.t, cx, y, o);
    cx += measure(r.t, o);
  }
  return cx;
}

function rr(x, y, w, h, r) {
  ctx.beginPath();
  ctx.roundRect(x, y, Math.max(0, w), Math.max(0, h), typeof r === 'number' ? Math.min(r, w / 2, h / 2) : r);
}

/* Filled rounded rect with optional stroke */
function box(x, y, w, h, r, o = {}) {
  const { fill, stroke, lw = 1.5, alpha = 1, dash = null, shadow = null } = o;
  if (alpha <= 0.002 || w <= 0 || h <= 0) return;
  ctx.save();
  if (alpha < 1) ctx.globalAlpha *= alpha;
  if (shadow) {
    ctx.shadowColor = `rgba(34,36,31,${shadow.a === undefined ? 0.12 : shadow.a})`;
    ctx.shadowBlur = shadow.blur === undefined ? 34 : shadow.blur;
    ctx.shadowOffsetY = shadow.y === undefined ? 16 : shadow.y;
    ctx.shadowOffsetX = shadow.x || 0;
  }
  rr(x, y, w, h, r);
  if (fill) {
    ctx.fillStyle = fill;
    ctx.fill();
  }
  if (shadow) {
    ctx.shadowColor = 'transparent';
    ctx.shadowBlur = 0;
    ctx.shadowOffsetY = 0;
  }
  if (stroke) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = lw;
    if (dash) ctx.setLineDash(dash);
    ctx.stroke();
  }
  ctx.restore();
}

function withShadow(blur, y, a, fn) {
  ctx.save();
  ctx.shadowColor = `rgba(34,36,31,${a})`;
  ctx.shadowBlur = blur;
  ctx.shadowOffsetY = y;
  fn();
  ctx.restore();
}

function line(x1, y1, x2, y2, color, lw = 1.5, o = {}) {
  const { alpha = 1, dash = null, cap = 'round' } = o;
  if (alpha <= 0.002) return;
  ctx.save();
  if (alpha < 1) ctx.globalAlpha *= alpha;
  ctx.strokeStyle = color;
  ctx.lineWidth = lw;
  ctx.lineCap = cap;
  if (dash) ctx.setLineDash(dash);
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();
  ctx.restore();
}

function circle(cx, cy, r, o = {}) {
  const { fill, stroke, lw = 1.5, alpha = 1 } = o;
  if (alpha <= 0.002) return;
  ctx.save();
  if (alpha < 1) ctx.globalAlpha *= alpha;
  ctx.beginPath();
  ctx.arc(cx, cy, Math.max(0, r), 0, Math.PI * 2);
  if (fill) {
    ctx.fillStyle = fill;
    ctx.fill();
  }
  if (stroke) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = lw;
    ctx.stroke();
  }
  ctx.restore();
}

/* animated check mark: p 0..1 draws the tick */
function checkMark(cx, cy, size, p, color = C.sageDeep, lw = 2.8) {
  p = clamp(p);
  if (p <= 0) return;
  const pts = [
    [cx - 0.42 * size, cy + 0.02 * size],
    [cx - 0.12 * size, cy + 0.32 * size],
    [cx + 0.46 * size, cy - 0.30 * size],
  ];
  const seg1 = Math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]);
  const seg2 = Math.hypot(pts[2][0] - pts[1][0], pts[2][1] - pts[1][1]);
  const L = p * (seg1 + seg2);
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = lw;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.beginPath();
  ctx.moveTo(pts[0][0], pts[0][1]);
  if (L <= seg1) {
    const q = L / seg1;
    ctx.lineTo(lerp(pts[0][0], pts[1][0], q), lerp(pts[0][1], pts[1][1], q));
  } else {
    ctx.lineTo(pts[1][0], pts[1][1]);
    const q = clamp((L - seg1) / seg2);
    ctx.lineTo(lerp(pts[1][0], pts[2][0], q), lerp(pts[1][1], pts[2][1], q));
  }
  ctx.stroke();
  ctx.restore();
}

function crossMark(cx, cy, size, p, color = C.clayDeep, lw = 2.8) {
  p = clamp(p);
  if (p <= 0) return;
  const a = 0.36 * size;
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = lw;
  ctx.lineCap = 'round';
  ctx.beginPath();
  const p1 = clamp(p * 2);
  ctx.moveTo(cx - a, cy - a);
  ctx.lineTo(cx - a + 2 * a * p1, cy - a + 2 * a * p1);
  if (p > 0.5) {
    const p2 = clamp((p - 0.5) * 2);
    ctx.moveTo(cx + a, cy - a);
    ctx.lineTo(cx + a - 2 * a * p2, cy - a + 2 * a * p2);
  }
  ctx.stroke();
  ctx.restore();
}

/* Circular status token: kind = check | cross | dot | none */
function statusToken(cx, cy, r, kind, p = 1, o = {}) {
  const { bg = C.sageWash, fg = C.sageDeep, ring = null, iconScale = 0.56, lw = 2.6 } = o;
  if (p <= 0.002) return;
  ctx.save();
  ctx.globalAlpha *= clamp(p * 2.2);
  if (kind === 'check') {
    circle(cx, cy, r * easeOutBack(p), { fill: bg });
    if (ring) circle(cx, cy, r, { stroke: ring, lw: 1.4 });
    checkMark(cx, cy, r * iconScale * 1.55, clamp(p * 1.25), fg, lw);
  } else if (kind === 'cross') {
    circle(cx, cy, r * easeOutBack(p), { fill: bg });
    if (ring) circle(cx, cy, r, { stroke: ring, lw: 1.4 });
    crossMark(cx, cy, r * iconScale * 1.45, clamp(p * 1.25), fg, lw);
  } else if (kind === 'dot') {
    circle(cx, cy, r * easeOutBack(p), { fill: bg });
    circle(cx, cy, r * 0.36, { fill: fg });
  } else if (kind === 'ring') {
    circle(cx, cy, r, { stroke: fg, lw: 2 });
  }
  ctx.restore();
}

/* Pill label. opts: size, fg, bg, border, family, weight, mono, dot(color), padX, h, upper, ls, icon(fn) */
function pill(x, y, label, o = {}) {
  const size = o.size || 15;
  const family = o.family || (o.mono === false ? 'sans' : 'mono');
  const weight = o.weight || (family === 'mono' ? 500 : 600);
  const upper = o.upper ? label.toUpperCase() : label;
  const ls = o.ls === undefined ? (family === 'mono' ? 0.6 : 0) : o.ls;
  const padX = o.padX === undefined ? size * 0.9 : o.padX;
  const h = o.h || Math.round(size * 2.0);
  const oText = { size, family, weight, ls };
  const tw = measure(upper, oText);
  const dotR = o.dotR === undefined ? 3.5 : o.dotR;
  const dotPad = o.dot ? dotR * 2 + size * 0.45 : 0;
  const lead = o.lead || 0; // extra leading icon width
  const w = o.w !== undefined ? o.w : padX * 2 + tw + dotPad + lead;
  ctx.save();
  if (o.alpha !== undefined) ctx.globalAlpha *= o.alpha;
  const r = o.r === undefined ? h / 2 : o.r;
  rr(x, y, w, h, r);
  if (o.bg) {
    ctx.fillStyle = o.bg;
    ctx.fill();
  }
  if (o.border) {
    ctx.strokeStyle = o.border;
    ctx.lineWidth = o.borderW || 1.3;
    if (o.dash) ctx.setLineDash(o.dash);
    ctx.stroke();
  }
  let tx = x + padX;
  if (o.dot) {
    circle(tx + dotR, y + h / 2, dotR, { fill: o.dot });
    tx += dotR * 2 + size * 0.45;
  }
  if (o.leadFn) {
    o.leadFn(tx + lead / 2 - 2, y + h / 2, size);
    tx += lead;
  }
  txt(upper, tx, y + h / 2 + (o.dy || 0), {
    size,
    family,
    weight,
    color: o.fg || C.ink,
    ls,
    baseline: 'middle',
    alpha: o.textAlpha === undefined ? 1 : o.textAlpha,
  });
  ctx.restore();
  return { w, h };
}

/* Code chip (mono operator name in a small rounded rectangle) */
function chip(x, y, label, o = {}) {
  const size = o.size || 16;
  const family = o.family || 'mono';
  const weight = o.weight || 500;
  const padX = o.padX === undefined ? size * 0.62 : o.padX;
  const h = o.h || Math.round(size * 1.95);
  const tw = measure(label, { size, family, weight, ls: o.ls || 0 });
  const w = o.w !== undefined ? o.w : tw + padX * 2;
  const r = o.r === undefined ? 9 : o.r;
  ctx.save();
  if (o.alpha !== undefined) ctx.globalAlpha *= o.alpha;
  rr(x, y, w, h, r);
  if (o.fill) {
    ctx.fillStyle = o.fill;
    ctx.fill();
  }
  if (o.stroke) {
    ctx.strokeStyle = o.stroke;
    ctx.lineWidth = o.lw || 1.3;
    if (o.dash) ctx.setLineDash(o.dash);
    ctx.stroke();
  }
  if (o.glow) {
    ctx.save();
    ctx.shadowColor = rgba(C.lavender, 0.45);
    ctx.shadowBlur = 18;
    rr(x, y, w, h, r);
    ctx.fillStyle = o.fill;
    ctx.fill();
    ctx.restore();
  }
  txt(label, x + padX, y + h / 2 + 0.5, {
    size,
    family,
    weight,
    color: o.color || C.ink,
    ls: o.ls || 0,
    baseline: 'middle',
  });
  ctx.restore();
  return { w, h };
}

/* Width a chip would occupy, without drawing it. */
function chipW(label, o = {}) {
  const size = o.size || 16;
  const family = o.family || 'mono';
  const weight = o.weight || 500;
  const padX = o.padX === undefined ? size * 0.62 : o.padX;
  const extra = o.extra || 0;
  return measure(label, { size, family, weight, ls: o.ls || 0 }) + padX * 2 + extra;
}

/* Lay out chips left-to-right with wrapping. items: string | {label, ...chipOpts}. */
function chipFlow(items, x, y, maxW, o = {}) {
  const size = o.size || 15;
  const h = o.h || Math.round(size * 1.95);
  const gapX = o.gapX === undefined ? 8 : o.gapX;
  const gapY = o.gapY === undefined ? 8 : o.gapY;
  const out = [];
  let cx = x;
  let cy = y;
  let row = 0;
  for (const it of items) {
    const item = typeof it === 'string' ? { label: it } : it;
    const merged = { ...o, ...item };
    const w = item.w !== undefined ? item.w : chipW(item.label, merged);
    if (cx > x && cx + w > x + maxW) {
      cx = x;
      cy += h + gapY;
      row++;
    }
    out.push({ ...item, x: cx, y: cy, w, h });
    cx += w + gapX;
  }
  return { items: out, endY: cy + h, rows: row + 1 };
}

function fmtNum(v, d = 0) {
  return Number(v).toFixed(d).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}

function countUp(value, t, t0, dur = 0.8, decimals = 0) {
  const p = easeOut(clamp((t - t0) / dur));
  const v = value * p;
  return decimals ? v.toFixed(decimals) : fmtNum(Math.round(v));
}

function parseMatch(s, re, group = 1, fallback = null) {
  const m = String(s || '').match(re);
  return m && m[group] !== undefined ? m[group] : fallback;
}

/* ------------------------------- images --------------------------------- */

function drawImgCover(name, x, y, w, h, o = {}) {
  const im = IMG[name];
  if (!im) return;
  const { r = 0, zoom = 1, fx = 0.5, fy = 0.5, alpha = 1, border = null, lw = 1.5, shadow = null, clipOnly = false } = o;
  if (alpha <= 0.002 || w <= 0 || h <= 0) return;
  ctx.save();
  if (alpha < 1) ctx.globalAlpha *= alpha;
  rr(x, y, w, h, r);
  if (!clipOnly) {
    if (shadow) {
      ctx.save();
      ctx.shadowColor = `rgba(34,36,31,${shadow.a === undefined ? 0.16 : shadow.a})`;
      ctx.shadowBlur = shadow.blur === undefined ? 38 : shadow.blur;
      ctx.shadowOffsetY = shadow.y === undefined ? 18 : shadow.y;
      ctx.fillStyle = C.paper;
      ctx.fill();
      ctx.restore();
    } else {
      ctx.fillStyle = C.paper;
      ctx.fill();
    }
  }
  ctx.clip();
  // cover fit
  const ir = im.naturalWidth / im.naturalHeight;
  const br = w / h;
  let sw, sh, sx, sy;
  if (ir > br) {
    sh = im.naturalHeight / zoom;
    sw = sh * br;
    sx = (im.naturalWidth - sw) * fx;
    sy = (im.naturalHeight - sh) * fy;
  } else {
    sw = im.naturalWidth / zoom;
    sh = sw / br;
    sx = (im.naturalWidth - sw) * fx;
    sy = (im.naturalHeight - sh) * fy;
  }
  ctx.drawImage(im, sx, sy, sw, sh, x, y, w, h);
  ctx.restore();
  if (border && !clipOnly) {
    ctx.save();
    if (alpha < 1) ctx.globalAlpha *= alpha;
    rr(x, y, w, h, r);
    ctx.strokeStyle = border;
    ctx.lineWidth = lw;
    ctx.stroke();
    ctx.restore();
  }
}

/* Draw an explicit source crop (source rect in image pixels) into dest rect */
function drawImgCrop(name, src, dst, o = {}) {
  const im = IMG[name];
  if (!im || !src) return;
  const { r = 0, alpha = 1, border = null, lw = 1.5, shadow = null, bg = null, shadowOnly = false } = o;
  const [dx, dy, dw, dh] = dst;
  if (alpha <= 0.002 || dw <= 0 || dh <= 0) return;
  ctx.save();
  if (alpha < 1) ctx.globalAlpha *= alpha;
  rr(dx, dy, dw, dh, r);
  if (shadow) {
    ctx.save();
    ctx.shadowColor = `rgba(34,36,31,${shadow.a === undefined ? 0.16 : shadow.a})`;
    ctx.shadowBlur = shadow.blur === undefined ? 38 : shadow.blur;
    ctx.shadowOffsetY = shadow.y === undefined ? 18 : shadow.y;
    ctx.fillStyle = bg || C.paper;
    ctx.fill();
    ctx.restore();
  } else if (bg) {
    ctx.fillStyle = bg;
    ctx.fill();
  }
  if (!shadowOnly) {
    ctx.clip();
    ctx.drawImage(im, src[0], src[1], src[2], src[3], dx, dy, dw, dh);
  }
  ctx.restore();
  if (border) {
    ctx.save();
    if (alpha < 1) ctx.globalAlpha *= alpha;
    rr(dx, dy, dw, dh, r);
    ctx.strokeStyle = border;
    ctx.lineWidth = lw;
    ctx.stroke();
    ctx.restore();
  }
}

/* Styled product window: shadow, rounded clip, thin border, optional caption above */
function productWindow(name, x, y, w, h, o = {}) {
  const { r = 22, alpha = 1, zoom = 1, fx = 0.5, fy = 0.5, src = null, caption = null, captionColor = C.muted, border = rgba(C.lineStrong, 0.75) } = o;
  if (alpha <= 0.002) return;
  ctx.save();
  ctx.globalAlpha *= alpha;
  if (src) {
    drawImgCrop(name, src, [x, y, w, h], { r, shadow: { a: 0.20, blur: 48, y: 22 }, border, bg: C.paper });
  } else {
    drawImgCover(name, x, y, w, h, { r, zoom, fx, fy, shadow: { a: 0.20, blur: 48, y: 22 }, border });
  }
  ctx.restore();
  if (caption) {
    txt(caption, x + 4, y - 16, { size: 15, family: 'mono', weight: 500, color: captionColor, ls: 0.8, alpha: alpha * 0.9 });
  }
}

/* -------------------------- voice-over timing --------------------------- */

const normWord = (s) => s.toLowerCase().replace(/[^a-z0-9]/g, '');

function phraseOffset(segId, phrase, which = 'start') {
  const seg = TL.vo[segId];
  if (!seg) return 0;
  const ws = seg.words.map((w) => normWord(w.text));
  const ps = phrase.split(/\s+/).map(normWord).filter(Boolean);
  for (let i = 0; i + ps.length <= ws.length; i++) {
    let ok = true;
    for (let k = 0; k < ps.length; k++) {
      if (ws[i + k] !== ps[k]) {
        ok = false;
        break;
      }
    }
    if (ok) {
      const a = seg.words[i];
      const b = seg.words[i + ps.length - 1];
      return which === 'end' ? b.offset_s + b.duration_s : a.offset_s;
    }
  }
  console.warn('[timing] phrase not found:', segId, phrase);
  return 0;
}

/* local time (seconds since scene start) of a spoken phrase */
function vt(scene, phrase, which = 'start') {
  return scvo(scene, phraseOffset(scene.vo, phrase, which));
}
function scvo(scene, offset) {
  return scene.vo_start + offset;
}

/* ----------------------------- background -------------------------------- */

function makeGrain() {
  const g = document.createElement('canvas');
  g.width = 320;
  g.height = 320;
  const gc = g.getContext('2d');
  const id = gc.createImageData(320, 320);
  let seed = 1234567;
  const rnd = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  };
  for (let i = 0; i < id.data.length; i += 4) {
    const v = rnd();
    const dark = v < 0.5;
    const a = Math.abs(v - 0.5) * 2;
    id.data[i] = dark ? 34 : 255;
    id.data[i + 1] = dark ? 36 : 250;
    id.data[i + 2] = dark ? 31 : 240;
    id.data[i + 3] = Math.round(a * 26);
  }
  gc.putImageData(id, 0, 0);
  grainCanvas = g;
}

function drawBackground(t) {
  ctx.save();
  ctx.fillStyle = C.ivory;
  ctx.fillRect(0, 0, W, H);
  // soft lavender wash, top right (like the app)
  let g = ctx.createRadialGradient(W * 0.84, -H * 0.06, 0, W * 0.84, -H * 0.06, W * 0.68);
  g.addColorStop(0, rgba(C.lavender, 0.16));
  g.addColorStop(0.55, rgba(C.lavender, 0.05));
  g.addColorStop(1, rgba(C.lavender, 0));
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);
  // pale blue wash, left
  g = ctx.createRadialGradient(W * 0.05, H * 0.1, 0, W * 0.05, H * 0.1, W * 0.55);
  g.addColorStop(0, rgba(C.blue, 0.12));
  g.addColorStop(0.55, rgba(C.blue, 0.035));
  g.addColorStop(1, rgba(C.blue, 0));
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);
  // faint warm sage wash, bottom right
  g = ctx.createRadialGradient(W * 0.95, H * 1.02, 0, W * 0.95, H * 1.02, W * 0.5);
  g.addColorStop(0, rgba(C.sage, 0.07));
  g.addColorStop(1, rgba(C.sage, 0));
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);
  ctx.restore();
  if (grainCanvas) {
    ctx.save();
    ctx.globalAlpha = 0.55;
    ctx.fillStyle = ctx.createPattern(grainCanvas, 'repeat');
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }
}

/* decorative overlapping rounded squares (brand motif) */
function brandDecor(cx, cy, s, alpha, t = 0) {
  const drift = Math.sin(t * 0.25) * 6;
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.lineWidth = 1.6;
  ctx.strokeStyle = C.lineStrong;
  rr(cx - s * 0.5 + drift, cy - s * 0.5, s * 0.72, s * 0.72, s * 0.24);
  ctx.stroke();
  ctx.strokeStyle = rgba(C.lavender, 0.55);
  ctx.fillStyle = rgba(C.lavender, 0.07);
  rr(cx - s * 0.18 - drift, cy - s * 0.18, s * 0.72, s * 0.72, s * 0.24);
  ctx.fill();
  ctx.stroke();
  circle(cx - s * 0.14 + drift, cy - s * 0.14, s * 0.018, { fill: C.lavender });
  // dotted arc
  ctx.strokeStyle = rgba(C.lineStrong, 0.9);
  ctx.setLineDash([2, 8]);
  ctx.beginPath();
  ctx.moveTo(cx - s * 0.62, cy + s * 0.46);
  ctx.quadraticCurveTo(cx - s * 0.1, cy + s * 0.44, cx + s * 0.62, cy + s * 0.62);
  ctx.stroke();
  ctx.setLineDash([]);
  circle(cx + s * 0.62, cy + s * 0.62, 4, { fill: rgba(C.ink, 0.35) });
  ctx.restore();
}

/* MORI mark (vector, matches the app favicon/brand mark) */
function brandMark(x, y, size, alpha = 1) {
  if (alpha <= 0.002) return;
  const u = size / 28;
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.lineWidth = 1.7 * Math.max(1, u * 0.9);
  ctx.strokeStyle = C.ink;
  rr(x + 3.5 * u, y + 3.5 * u, 14 * u, 14 * u, 4.5 * u);
  ctx.stroke();
  rr(x + 10.5 * u, y + 10.5 * u, 14 * u, 14 * u, 4.5 * u);
  ctx.fillStyle = rgba(C.lavender, 0.12);
  ctx.fill();
  ctx.strokeStyle = C.lavender;
  ctx.stroke();
  circle(x + 10.5 * u, y + 10.5 * u, 2.1 * u, { fill: C.ink });
  ctx.restore();
}

/* ------------------------------- chrome ---------------------------------- */

const SCENE_ACCENT = {
  hook: C.lavender,
  gap: C.clay,
  mechanism: C.lavender,
  energy: C.lavender,
  proof: C.sage,
  fourgoals: C.blue,
  benchmark: C.ink,
  close: C.lavender,
};

function drawChrome(t) {
  const scenes = TL.scenes;
  // top bar
  brandMark(88, 40, 30);
  txt('MORI', 132, 63, { size: 27, weight: 600, family: 'serif', color: C.ink, ls: 0.4 });
  line(222, 42, 222, 62, C.lineStrong, 1.3);
  txt('Discover what becomes possible.', 238, 58, { size: 16.5, weight: 500, color: C.muted });

  // current chapter (right)
  let current = scenes[0];
  for (const sc of scenes) if (t >= sc.start) current = sc;
  const accent = SCENE_ACCENT[current.id] || C.ink;
  const label = current.label;
  const lw = measure(label, { size: 14.5, family: 'mono', weight: 500, ls: 2.2 });
  txt(label, 1832, 58, { size: 14.5, family: 'mono', weight: 500, color: C.muted, ls: 2.2, align: 'right' });
  circle(1832 - lw - 16, 53, 4, { fill: accent });

  // chapter progress rail
  const x0 = 88;
  const x1 = 1832;
  const n = scenes.length;
  const gap = 9;
  const segW = (x1 - x0 - gap * (n - 1)) / n;
  scenes.forEach((sc, i) => {
    const sx = x0 + i * (segW + gap);
    box(sx, 1042, segW, 3, 1.5, { fill: rgba(C.ink, 0.11) });
    if (t >= sc.end) {
      box(sx, 1042, segW, 3, 1.5, { fill: rgba(C.ink, 0.42) });
    } else if (t >= sc.start) {
      const f = clamp((t - sc.start) / (sc.end - sc.start));
      box(sx, 1042, segW * f, 3, 1.5, { fill: rgba(C.ink, 0.78) });
    }
  });
  txt('MORI · demo film', x0, 1068, { size: 12.5, family: 'mono', weight: 500, color: C.faint, ls: 0.6 });
  const mm = Math.floor(TL.duration / 60);
  const ss = Math.floor(TL.duration % 60);
  txt(`${mm}:${String(ss).padStart(2, '0')}`, x1, 1068, { size: 12.5, family: 'mono', weight: 500, color: C.faint, ls: 0.6, align: 'right' });
}

/* ------------------------------ assets/data ------------------------------ */

const IMAGE_MANIFEST = [
  'landing', 'landing_challenges', 'landing_typed', 'unsupported', 'landing_how',
  'energy_top', 'energy_live_02.jpg', 'energy_live_08.jpg', 'energy_candidates', 'energy_cert',
  'energy_proof_cases', 'energy_adversary', 'energy_stages', 'energy_arch', 'energy_graph',
  'cf_live_01.jpg', 'cf_cert', 'cf_top', 'cf_candidates', 'cf_necessity', 'cf_proof',
  'features_cert', 'features_arch', 'features_top', 'features_proof',
  'sensors_cert', 'sensors_arch', 'audit_cert', 'audit_arch',
  'map_viterbi', 'map_page', 'map_overview', 'benchmark_top', 'benchmark_page', 'benchmark_headlines',
  'method_top', 'method_page',
];

function loadImage(name) {
  return new Promise((resolve, reject) => {
    const im = new Image();
    const file = name.includes('.') ? name : `${name}.png`;
    im.onload = () => {
      IMG[name] = im;
      resolve(im);
    };
    im.onerror = () => reject(new Error(`image failed: ${file}`));
    im.src = `assets/shots/${file}`;
  });
}

function buildFacts() {
  const cat = DATA.catalog;
  const runs = {};
  for (const g of ['energy', 'features', 'sensors', 'audit']) {
    const run = DATA[`run_${g}`];
    const v = run.candidates.find((c) => c.digest === run.verified_candidate) || run.candidates[0];
    const rej = run.candidates.find((c) => c.digest !== run.verified_candidate) || null;
    runs[g] = {
      run,
      v,
      rej,
      cert: run.certificate,
      abl: run.ablation,
      singleton: run.singleton,
      surface: run.surface_closure,
      repro: run.reproducibility,
      audit: run.validator_audit,
      goal: run.goal,
    };
  }
  const bench = DATA.benchmark;
  const agg = {};
  bench.aggregate.forEach((a) => (agg[a.method] = a));
  const rows = {};
  bench.rows.forEach((r) => (rows[`${r.method}|${r.goal_id}`] = r));
  FACTS = {
    stats: cat.stats,
    components: cat.components,
    latentRoles: cat.latent_roles || [],
    goals: DATA.goals.goals,
    runs,
    cf: DATA.cf_energy,
    cfFeatures: DATA.cf_features,
    unsupported: DATA.unsupported,
    method: DATA.method,
    bench,
    agg,
    rows,
  };
}

async function initFilm() {
  const [tl, data] = await Promise.all([
    fetch('timeline.json').then((r) => r.json()),
    fetch('assets/data/all.json').then((r) => r.json()),
  ]);
  TL = tl;
  DATA = data;
  buildFacts();
  TL.scenes.forEach((sc) => (SCENE_MAP[sc.id] = sc));

  await Promise.all([
    document.fonts.load('600 40px "Fraunces Variable"'),
    document.fonts.load('italic 600 40px "Fraunces Variable"'),
    document.fonts.load('500 24px "Fraunces Variable"'),
    document.fonts.load('500 24px "Instrument Sans Variable"'),
    document.fonts.load('600 24px "Instrument Sans Variable"'),
    document.fonts.load('700 24px "Instrument Sans Variable"'),
    document.fonts.load('500 20px "JetBrains Mono Variable"'),
    document.fonts.load('600 20px "JetBrains Mono Variable"'),
  ]);
  await document.fonts.ready;

  await Promise.all(IMAGE_MANIFEST.map(loadImage));
  makeGrain();
  cv = document.getElementById('film');
  ctx = cv.getContext('2d', { alpha: false });
  window.FILM_READY = true;
}

/* Main frame entry point */
function renderFrame(t) {
  t = clamp(t, 0, TL.duration - 1e-5);
  ctx.save();
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalAlpha = 1;
  ctx.globalCompositeOperation = 'source-over';
  drawBackground(t);

  for (const sc of TL.scenes) {
    if (t < sc.start || t >= sc.end) continue;
    const local = t - sc.start;
    const dur = sc.end - sc.start;
    ctx.save();
    // gentle scene in/out opacity
    const fin = sc.id === 'hook' ? clamp(local / 0.5) : easeOut(clamp(local / 0.42));
    const fout = 1 - easeInOut(clamp((local - (dur - 0.28)) / 0.28));
    ctx.globalAlpha = Math.min(fin, fout);
    const drift = sc.id === 'hook' ? 0 : (1 - easeOut(clamp(local / 0.5))) * 14;
    ctx.translate(0, drift);
    const fn = SCENE_FN[sc.id];
    if (fn) fn(local, sc, dur);
    ctx.restore();
  }
  drawChrome(t);
  ctx.restore();
}

function frameDataURL(t, quality = 0.93) {
  renderFrame(t);
  return cv.toDataURL('image/jpeg', quality);
}

window.initFilm = initFilm;
window.renderFrame = renderFrame;
window.frameDataURL = frameDataURL;
