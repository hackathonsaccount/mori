/* ============================================================================
   Scenes 1–3: hook, gap, mechanism
   ========================================================================== */

const SCENE_FN = {};

function withA(a, fn) {
  if (a <= 0.002) return;
  ctx.save();
  ctx.globalAlpha *= a;
  fn();
  ctx.restore();
}

function eyebrowLeft(text, x, y, o = {}) {
  const { color = C.muted, t0 = -1, t = 0, dot = null, size = 15.5, ls = 2.6 } = o;
  const a = t0 >= 0 ? easeOut(clamp((t - t0) / 0.5)) : 1;
  if (a <= 0.002) return;
  withA(a, () => {
    let tx = x;
    if (dot) {
      circle(x + 4, y - 5.5, 4, { fill: dot });
      tx = x + 18;
    }
    txt(text, tx, y, { size, family: 'mono', weight: 500, color, ls });
  });
}

function eyebrowCenter(text, cx, y, t, t0) {
  const a = easeOut(clamp((t - t0) / 0.5));
  if (a <= 0.002) return;
  const o = { size: 15.5, family: 'mono', weight: 500, ls: 3.2 };
  const w = measure(text, o);
  withA(a, () => {
    txt(text, cx, y, { ...o, color: C.muted, align: 'center' });
    const rw = 74 * easeOut(clamp((t - t0 - 0.12) / 0.65));
    line(cx - w / 2 - 28 - rw, y - 5.5, cx - w / 2 - 28, y - 5.5, C.lineStrong, 1.4);
    line(cx + w / 2 + 28, y - 5.5, cx + w / 2 + 28 + rw, y - 5.5, C.lineStrong, 1.4);
  });
}

/* reveal a text block with a soft rise */
function rise(t, t0, dur = 0.55, dist = 22) {
  const p = easeOut(clamp((t - t0) / dur));
  return { a: p, y: (1 - p) * dist };
}

/* ============================================================================
   SCENE 1 — HOOK
   ========================================================================== */
SCENE_FN.hook = function (t, sc, dur) {
  brandDecor(1612, 318, 440, 0.8, t);

  /* ---- Beat A: "Every tool you own is advertised to do one thing." ---- */
  const outA = 1 - easeInOut(clamp((t - 3.28) / 0.36));
  withA(outA, () => {
    eyebrowCenter('CAPABILITY DISCOVERY & SYNTHESIS', 960, 300, t, 0.10);

    // line 1
    let r = rise(t, scvo(sc, 0.02), 0.6, 26);
    withA(r.a, () => txt('Every tool you own', 960, 468 + r.y, { size: 112, weight: 600, family: 'serif', align: 'center', color: C.ink, ls: -1.2 }));

    // line 2
    r = rise(t, vt(sc, 'is advertised'), 0.6, 22);
    withA(r.a, () => {
      runsText(
        [
          { t: 'is advertised to do ', color: C.ink, weight: 600 },
          { t: 'one thing.', color: C.lavenderDeep, weight: 600, italic: true },
        ],
        960,
        600 + r.y,
        { size: 112, family: 'serif', align: 'center', ls: -1.2 },
      );
    });

    // three real component cards (advertised contracts)
    const ids = ['viterbi_decode', 'csv_parse', 'knapsack_cargo_planner'];
    const famAccent = { Optimize: C.lavender, Data: C.blue, Graph: C.blue, Energy: C.lavender, Features: C.sage, Sensors: C.blue, Audit: C.clay, Stats: C.sage, Text: C.gold, Signal: C.gold };
    const cw = 506, ch = 152, gap = 22, x0 = 960 - (cw * 3 + gap * 2) / 2, cy = 690;
    ids.forEach((id, i) => {
      const comp = FACTS.components.find((c) => c.id === id);
      if (!comp) return;
      const t0 = 1.78 + i * 0.17;
      const rr0 = rise(t, t0, 0.55, 20);
      if (rr0.a <= 0.002) return;
      const x = x0 + i * (cw + gap);
      const y = cy + rr0.y;
      const acc = famAccent[comp.family] || C.lavender;
      ctx.save();
      ctx.globalAlpha *= rr0.a;
      box(x, y, cw, ch, 20, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.07, blur: 26, y: 12 } });
      pill(x + 22, y + 18, comp.family.toUpperCase(), { size: 12.5, mono: true, ls: 1.6, fg: C.muted, bg: C.paperWarm, border: C.line, h: 28, padX: 11, dot: acc, dotR: 3 });
      txt('advertised contract', x + cw - 22, y + 37, { size: 13, family: 'mono', color: C.faint, align: 'right', ls: 0.4 });
      txt(comp.name, x + 22, y + 84, { size: 25, weight: 600, color: C.ink });
      paragraph(comp.summary, x + 22, y + 113, cw - 44, 23, { size: 16.5, color: C.muted, weight: 450 });
      ctx.restore();
    });
  });

  /* ---- Beat B: "What becomes possible when they work together?" ---- */
  const tB = vt(sc, 'MORI asks');
  const inB = easeOut(clamp((t - tB) / 0.45));
  withA(inB, () => {
    eyebrowCenter('MORI ASKS A HARDER QUESTION', 960, 318, t, tB);
  });

  // line 1
  r = rise(t, vt(sc, 'what becomes'), 0.65, 30);
  withA(r.a, () => {
    runsText(
      [
        { t: 'What becomes ', color: C.ink, weight: 600 },
        { t: 'possible', color: C.lavenderDeep, weight: 600, italic: true },
        { t: '?', color: C.ink, weight: 600 },
      ],
      960,
      490 + r.y,
      { size: 122, family: 'serif', align: 'center', ls: -1.6 },
    );
  });

  // line 2
  r = rise(t, vt(sc, 'when those'), 0.65, 26);
  withA(r.a, () => {
    txt('when they work together?', 960, 620 + r.y, { size: 86, weight: 500, family: 'serif', color: C.inkSoft, align: 'center', ls: -0.8 });
  });

  // line 3 with seal
  const t3 = vt(sc, 'and can it');
  r = rise(t, t3, 0.6, 18);
  if (r.a > 0.002) {
    const text = 'and can it be proven?';
    const o = { size: 46, weight: 500, family: 'serif', italic: true, color: C.lavenderDeep };
    const tw = measure(text, o);
    const sealR = 24;
    const gapS = 22;
    const totalW = tw + gapS + sealR * 2;
    const sx = 960 - totalW / 2;
    withA(r.a, () => {
      txt(text, sx, 738 + r.y, { ...o });
      // underline swash
      const up = easeInOut(clamp((t - vt(sc, 'proven') + 0.12) / 0.55));
      if (up > 0) {
        ctx.save();
        ctx.strokeStyle = rgba(C.lavender, 0.55);
        ctx.lineWidth = 2.4;
        ctx.lineCap = 'round';
        ctx.beginPath();
        ctx.moveTo(sx + 6, 756);
        ctx.quadraticCurveTo(sx + tw * 0.5, 762, sx + 6 + (tw - 12) * up, 756);
        ctx.stroke();
        ctx.restore();
      }
      // seal
      const sp = prog(t, vt(sc, 'proven') - 0.08, 0.45);
      if (sp > 0) {
        const cxS = sx + tw + gapS + sealR;
        const cyS = 724;
        const sc0 = easeOutBack(sp);
        ctx.save();
        ctx.translate(cxS, cyS);
        ctx.scale(sc0, sc0);
        circle(0, 0, sealR, { fill: C.sageWash });
        circle(0, 0, sealR, { stroke: rgba(C.sage, 0.55), lw: 1.6 });
        checkMark(0, 1, 23, clamp(sp * 1.4 - 0.15), C.sageDeep, 3.2);
        ctx.restore();
      }
    });
  }

  // thin caption bottom
  withA(app(t, vt(sc, 'proven') + 0.55, 0.6), () => {
    txt('53 typed components  ·  4 goal contracts  ·  zero fabricated results', 960, 850, {
      size: 15.5, family: 'mono', color: C.faint, align: 'center', ls: 1.2,
    });
  });
};

/* ============================================================================
   SCENE 2 — THE GAP
   ========================================================================== */
SCENE_FN.gap = function (t, sc, dur) {
  eyebrowLeft('THE GAP', 120, 160, { dot: C.clay, t0: 0.15, t });
  let r = rise(t, 0.2, 0.55, 18);
  withA(r.a, () => {
    runsText(
      [
        { t: 'Checking that it runs ', color: C.ink, weight: 600 },
        { t: 'is the easy part.', color: C.lavenderDeep, weight: 600, italic: true },
      ],
      120,
      248 + r.y,
      { size: 68, family: 'serif', ls: -0.8 },
    );
  });
  // right stamp
  withA(app(t, 0.9, 0.6), () => {
    pill(1800 - 292, 204, '5 conditions  ·  1 usually checked', { size: 14, mono: true, fg: C.muted, bg: rgba(C.paper, 0.6), border: C.line, h: 38, padX: 18, w: 292, align: 'center', dot: C.clay, dotR: 3.2 });
  });

  const gates = [
    { title: 'It runs', detail: 'Passes visible, held-out and adversarial tests.', kind: 'run' },
    { title: 'No single tool could', detail: 'No component binds the raw inputs to the outputs alone.', kind: 'rare' },
    { title: 'No advertised-only plan', detail: 'The surface-only planner has no verified solution.', kind: 'rare' },
    { title: 'Every part is essential', detail: 'Leave-one-out ablation breaks the plan.', kind: 'none' },
    { title: 'Reproducible & tested', detail: 'Fresh-worker hashes match; the validator catches corruptions.', kind: 'none' },
  ];
  const cw = 316, ch = 322, gap = 22, x0 = 126, y0 = 330;

  const tRun0 = vt(sc, 'checking');
  const tRunDone = vt(sc, 'whether a workflow runs', 'end') - 0.25;
  const tRare2 = vt(sc, 'impossible');
  const tRare3 = vt(sc, 'advertised contracts');
  const tRare2b = vt(sc, 'single tool', 'start');

  gates.forEach((g, i) => {
    const enter = rise(t, 0.32 + i * 0.07, 0.5, 16);
    if (enter.a <= 0.002) return;
    const x = x0 + i * (cw + gap);
    const y = y0 + enter.y;
    let hl = 0, accent = C.lavender, wash = C.lavenderWash, token = 'none', tokenP = 0, badge = null, badgeTone = null;
    if (g.kind === 'run') {
      hl = easeInOut(clamp((t - tRun0) / 0.5));
      accent = C.sage; wash = C.sageWash;
      tokenP = prog(t, tRunDone, 0.45);
      if (hl > 0.35) badge = { label: 'checked', t0: tRun0 + 0.2 };
    } else if (g.kind === 'rare') {
      const tHi = i === 1 ? tRare2 : tRare3;
      hl = easeInOut(clamp((t - tHi) / 0.5));
      accent = C.lavender; wash = C.lavenderWash;
      if (hl > 0.35) badge = { label: 'rarely checked', t0: tHi + 0.15 };
    } else {
      badge = { label: 'almost never checked', t0: vt(sc, 'almost never certified') + 0.1 + (i - 3) * 0.1 };
    }
    const borderCol = hl > 0.01 ? mix(C.line, accent, hl) : g.kind === 'none' ? rgba(C.lineStrong, 0.95) : C.line;
    const fill = hl > 0.01 ? mix(C.paper, wash, hl) : rgba(C.paper, 0.78);
    const dimIdle = g.kind === 'none' ? 0.9 : 1;

    ctx.save();
    ctx.globalAlpha *= enter.a * dimIdle;
    ctx.translate(0, 0);
    box(x, y, cw, ch, 22, {
      fill,
      stroke: hl > 0.01 ? borderCol : rgba(C.lineStrong, 0.85),
      lw: hl > 0.01 ? 1.7 : 1.4,
      dash: hl > 0.6 ? null : [6, 7],
      shadow: hl > 0.5 ? { a: 0.07, blur: 26, y: 12 } : null,
    });
    txt(String(i + 1).padStart(2, '0'), x + 24, y + 42, { size: 15, family: 'mono', weight: 500, color: hl > 0.5 ? accent : C.faint, ls: 1 });
    // status token (top right)
    const tx = x + cw - 38, ty = y + 36;
    if (g.kind === 'run') {
      if (tokenP > 0) statusToken(tx, ty, 14, 'check', tokenP, { bg: C.sageWash, fg: C.sageDeep, ring: rgba(C.sage, 0.35) });
      else circle(tx, ty, 11, { stroke: C.lineStrong, lw: 1.5, alpha: 0.8 });
    } else if (g.kind === 'rare') {
      circle(tx, ty, 13, { fill: hl > 0.5 ? rgba(C.lavender, 0.16) : 'transparent', stroke: hl > 0.5 ? C.lavender : C.lineStrong, lw: 1.5 });
      txt('?', tx, ty + 1.5, { size: 17, family: 'serif', weight: 600, color: hl > 0.5 ? C.lavenderDeep : C.faint, align: 'center', baseline: 'middle' });
    } else {
      circle(tx, ty, 11, { stroke: rgba(C.lineStrong, 0.9), lw: 1.4 });
      line(tx - 4, ty, tx + 4, ty, C.faint, 1.6, { alpha: 0.7 });
    }
    // title (wrap if needed)
    const titleSize = 25;
    const lines = wrapLines(g.title, cw - 44, { size: titleSize, weight: 600, family: 'sans' });
    lines.forEach((ln, li) => txt(ln, x + 24, y + 108 + li * 31, { size: titleSize, weight: 600, color: C.ink }));
    const detailY = y + 108 + lines.length * 31 + 18;
    paragraph(g.detail, x + 24, detailY, cw - 44, 25, { size: 17.5, weight: 450, color: C.muted });
    // badge at bottom
    if (badge) {
      const bp = app(t, badge.t0, 0.45);
      if (bp > 0.002) {
        const isRun = g.kind === 'run';
        const isRare = g.kind === 'rare';
        pill(x + 22, y + ch - 50 + (1 - bp) * 6, badge.label, {
          size: 13, mono: true, h: 30, padX: 12, ls: 0.4,
          fg: isRun ? C.sageDeep : isRare ? C.lavenderDeep : C.muted,
          bg: isRun ? C.sageWash : isRare ? C.lavenderWash : C.paperWarm,
          border: isRun ? rgba(C.sage, 0.4) : isRare ? rgba(C.lavender, 0.4) : C.line,
          alpha: bp,
          upper: false,
        });
      }
    }
    ctx.restore();
  });

  /* ---- the line: composition vs emergent capability ---- */
  const tLine = vt(sc, 'That is the line');
  const lp = easeInOut(clamp((t - tLine) / 0.95));
  if (lp > 0.002) {
    const ly = 776;
    const xa = 126, xb = 1794;
    const xe = lerp(xa, xb, lp);
    withA(clamp(lp * 4), () => {
      line(xa, ly, xe, ly, C.lineStrong, 2);
      if (lp > 0.93) {
        line(xb, ly, xb - 14, ly - 8, C.lineStrong, 2);
        line(xb, ly, xb - 14, ly + 8, C.lineStrong, 2);
      }
    });
    // divider tick
    const tickX = x0 + 2 * cw + 1.5 * gap;
    withA(clamp((lp - 0.35) * 4), () => {
      circle(tickX, ly, 6, { fill: C.ivory, stroke: C.lineStrong, lw: 2 });
    });
    // labels above line
    withA(app(t, tLine + 0.3, 0.45), () => {
      pill(xa, ly - 50, 'COMPOSITION', { size: 14.5, mono: true, ls: 1.8, fg: C.sageDeep, bg: C.sageWash, border: rgba(C.sage, 0.35), h: 36, padX: 16, dot: C.sage, dotR: 3.5 });
    });
    const tEm = vt(sc, 'genuinely new');
    withA(app(t, tEm - 0.25, 0.45), () => {
      const w = measure('EMERGENT CAPABILITY', { size: 14.5, family: 'mono', weight: 500, ls: 1.8 }) + 32 + 22;
      pill(xb - w, ly - 50, 'EMERGENT CAPABILITY', { size: 14.5, mono: true, ls: 1.8, fg: C.lavenderDeep, bg: C.lavenderWash, border: rgba(C.lavender, 0.4), h: 36, padX: 16, dot: C.lavender, dotR: 3.5 });
    });

    // left copy
    withA(app(t, tLine + 0.55, 0.5), () => {
      const ry = rise(t, tLine + 0.55, 0.5, 10);
      txt('Does the workflow run?', xa + 4, 836 + ry.y, { size: 25, weight: 500, color: C.inkSoft });
    });
    // right copy
    const tCap = vt(sc, 'composition');
    const tNew = vt(sc, 'and a genuinely');
    withA(app(t, tCap + 0.15, 0.55), () => {
      const ry = rise(t, tCap + 0.15, 0.5, 10);
      txt('Was the outcome out of reach for every single tool —', xb - 4, 836 + ry.y, { size: 31, weight: 500, family: 'serif', italic: true, color: C.ink, align: 'right' });
    });
    withA(app(t, tNew + 0.45, 0.55), () => {
      const ry = rise(t, tNew + 0.45, 0.5, 10);
      txt('and for every advertised-only combination?', xb - 4, 882 + ry.y, { size: 31, weight: 500, family: 'serif', italic: true, color: C.lavenderDeep, align: 'right' });
    });
  }

  // final line
  const tNever = vt(sc, 'almost never certified');
  const na = app(t, tNever + 0.2, 0.5);
  if (na > 0.002) {
    const ry = rise(t, tNever + 0.2, 0.55, 12);
    withA(na, () => {
      txt('— almost never certified.', 960, 962 + ry.y, { size: 36, weight: 600, family: 'serif', italic: true, color: C.clayDeep, align: 'center' });
      const up = easeInOut(clamp((t - tNever - 0.7) / 0.5));
      if (up > 0) line(960 - 180 * up, 978, 960 + 180 * up, 978, rgba(C.clay, 0.45), 2);
    });
  }
};

/* ============================================================================
   SCENE 3 — THE METHOD
   ========================================================================== */
SCENE_FN.mechanism = function (t, sc, dur) {
  eyebrowLeft('THE METHOD', 120, 152, { dot: C.lavender, t0: 0.1, t });
  let r = rise(t, 0.12, 0.55, 18);
  withA(r.a, () => {
    runsText(
      [
        { t: 'Every component reads ', color: C.ink, weight: 600 },
        { t: 'two ways.', color: C.lavenderDeep, weight: 600, italic: true },
      ],
      120,
      232 + r.y,
      { size: 64, family: 'serif', ls: -0.8 },
    );
  });

  /* stats top-right, counting in sync with the VO */
  const stats = [
    { key: 'components', value: 53, label: 'COMPONENTS', t0: vt(sc, 'fifty-three') - 0.05 },
    { key: 'operators', value: 55, label: 'OPERATORS', t0: vt(sc, 'every advertised') },
    { key: 'latent', value: 2, label: 'LATENT ROLES', t0: vt(sc, 'latent role') - 0.05, accent: C.lavender },
  ];
  const stX = [1490, 1612, 1734];
  stats.forEach((s, i) => {
    const p = easeOut(clamp((t - s.t0) / 0.7));
    if (p <= 0.002) return;
    const val = Math.round(s.value * p);
    const col = s.accent || C.ink;
    txt(String(val), stX[i], 208, { size: 58, weight: 500, family: 'serif', color: col, alpha: p, ls: -0.5 });
    txt(s.label, stX[i], 238, { size: 11.5, family: 'mono', weight: 500, color: C.muted, ls: 1.1, alpha: p });
    if (i > 0) line(stX[i] - 18, 166, stX[i] - 18, 236, C.line, 1.2, { alpha: p });
  });

  /* two cards: each flips from its advertised contract to its latent role */
  const cards = [
    {
      id: 'viterbi_decode',
      surfaceTitle: 'Viterbi Decoder',
      surfaceSummary: 'Decode the most likely hidden-state sequence of an HMM using Viterbi dynamic programming.',
      surfaceIo: 'HmmObservationSequence + HmmParameters  →  HmmStatePath',
      roleTitle: 'Viterbi Decoder',
      roleName: 'layered min-cost path solver',
      roleKey: 'viterbi_decode#layered_argmin_path',
      roleSummary: 'Solve any finite-horizon additive-cost decision problem whose states and transitions form a layered acyclic graph.',
      roleGuarantee: 'global optimum on the compiled finite-state model (backpointer proof)',
      tIn: 0.72,
      tFlip: vt(sc, 'latent role') - 0.02,
    },
    {
      id: 'knapsack_cargo_planner',
      surfaceTitle: 'Cargo Load Planner',
      surfaceSummary: 'Maximise cargo value for a freight container under a single weight limit using exact 0/1 knapsack DP.',
      surfaceIo: 'CargoManifest + ContainerSpec  →  CargoPlan',
      roleTitle: 'Cargo Load Planner',
      roleName: 'additive budget selector',
      roleKey: 'knapsack_cargo_planner#additive_budget_selection',
      roleSummary: 'Choose a subset of indivisible items that maximises additive value under a single additive capacity constraint.',
      roleGuarantee: 'global optimum for the additive 0/1 model (DP induction over capacity)',
      tIn: 0.9,
      tFlip: vt(sc, 'latent role') + 0.16,
    },
  ];
  const cw = 828, ch = 270, cy = 300, cxs = [120, 972];
  cards.forEach((card, i) => {
    const enter = rise(t, card.tIn, 0.6, 22);
    if (enter.a <= 0.002) return;
    const x = cxs[i], y = cy + enter.y;
    const flip = easeInOut(clamp((t - card.tFlip) / 0.62));
    const back = flip >= 0.5;
    const sx = Math.max(0.04, Math.abs(Math.cos(flip * Math.PI)));
    const borderCol = back ? rgba(C.lavender, 0.7) : rgba(C.lineStrong, 0.9);
    const fillCol = back ? mix(C.paper, C.lavenderWash, 0.72) : C.paper;
    ctx.save();
    ctx.globalAlpha *= enter.a;
    box(x, y, cw, ch, 26, { fill: fillCol, stroke: borderCol, lw: back ? 1.8 : 1.4, shadow: { a: back ? 0.10 : 0.07, blur: 34, y: 16 } });
    if (back) {
      // soft lavender glow pulse right after the flip
      const gp = pulseAt(t, card.tFlip + 0.45, 0.55);
      if (gp > 0.01) box(x - 3, y - 3, cw + 6, ch + 6, 29, { stroke: rgba(C.lavender, 0.45 * gp), lw: 3 });
    }
    // flipping content
    ctx.save();
    ctx.translate(x + cw / 2, 0);
    ctx.scale(sx, 1);
    ctx.translate(-(x + cw / 2), 0);
    const tx = x + 34;
    if (!back) {
      pill(tx, y + 26, 'ADVERTISED CONTRACT', { size: 13, mono: true, ls: 1.6, fg: C.blueDeep, bg: C.blueWash, border: rgba(C.blue, 0.35), h: 32, padX: 14, dotR: 3 });
      txt(card.id, x + cw - 34, y + 47, { size: 14.5, family: 'mono', color: C.faint, align: 'right' });
      txt(card.surfaceTitle, tx, y + 112, { size: 37, weight: 600, family: 'serif', color: C.ink });
      paragraph(card.surfaceSummary, tx, y + 152, cw - 68, 29, { size: 20, weight: 450, color: C.inkSoft });
      txt(card.surfaceIo, tx, y + ch - 28, { size: 14.5, family: 'mono', color: C.muted });
    } else {
      pill(tx, y + 26, 'LATENT ROLE', { size: 13, mono: true, ls: 1.6, fg: C.lavenderDeep, bg: C.lavenderWash, border: rgba(C.lavender, 0.45), h: 32, padX: 14, dotR: 3 });
      txt(card.roleKey, x + cw - 34, y + 47, { size: 14, family: 'mono', color: C.lavenderDeep, align: 'right', alpha: 0.85 });
      runsText(
        [
          { t: card.roleTitle + ' ', color: C.ink, weight: 600 },
          { t: 'as ' + card.roleName, color: C.lavenderDeep, weight: 600, italic: true },
        ],
        tx,
        y + 108,
        { size: 33, family: 'serif', ls: -0.3 },
      );
      paragraph(card.roleSummary, tx, y + 148, cw - 68, 29, { size: 20, weight: 450, color: C.inkSoft });
      runsText(
        [
          { t: 'guarantee  ', color: C.lavender, weight: 600, family: 'mono', size: 13.5, ls: 1 },
          { t: card.roleGuarantee, color: C.muted, weight: 500, family: 'mono', size: 14.5 },
        ],
        tx,
        y + ch - 26,
        {},
      );
    }
    ctx.restore();
    ctx.restore();
  });

  /* pipeline stage rail */
  const stageDefs = [
    { title: 'Decompose', desc: 'Match the goal contract. Type every input and output.', t0: 2.72 },
    { title: 'Search', desc: 'Best-first typed search over surface + latent operators.', t0: vt(sc, 'searches') },
    { title: 'Synthesise', desc: 'Bind candidates into declarative dataflow DAGs.', t0: vt(sc, 'synthesizes') },
    { title: 'Execute & validate', desc: 'Fresh isolated worker; independent oracles on hidden suites.', t0: vt(sc, 'tests it') },
    { title: 'Adversarial proof', desc: 'Singletons, surface closure, ablation, replay, mutations.', t0: vt(sc, 'attacks') },
    { title: 'Certify', desc: 'Necessity certificate — or an honest no.', t0: vt(sc, 'necessity') },
  ];
  const sw = 266, sh = 206, sgap = 18, sy = 612, sx0 = 117;
  // base connectors
  for (let i = 0; i < 5; i++) {
    const x1 = sx0 + i * (sw + sgap) + sw;
    const x2 = sx0 + (i + 1) * (sw + sgap);
    const lit = easeOut(clamp((t - stageDefs[i].t0) / 0.4));
    line(x1 + 2, sy + 52, x2 - 2, sy + 52, mix(C.line, rgba(C.lavender, 0.8), lit), 2, { cap: 'round' });
  }
  stageDefs.forEach((st, i) => {
    const x = sx0 + i * (sw + sgap);
    const enter = rise(t, 1.15 + i * 0.06, 0.5, 14);
    if (enter.a <= 0.002) return;
    const lit = easeOut(clamp((t - st.t0) / 0.45));
    const y = sy + enter.y;
    const idleA = lerp(0.62, 1, lit);
    ctx.save();
    ctx.globalAlpha *= enter.a * idleA;
    box(x, y, sw, sh, 20, {
      fill: lit > 0.02 ? mix(C.paperWarm, C.paper, lit) : rgba(C.paper, 0.72),
      stroke: lit > 0.02 ? mix(C.line, rgba(C.lavender, 0.8), lit) : rgba(C.lineStrong, 0.9),
      lw: lit > 0.5 ? 1.7 : 1.3,
      shadow: lit > 0.5 ? { a: 0.08, blur: 28, y: 12 } : null,
    });
    txt(String(i + 1).padStart(2, '0'), x + 20, y + 36, { size: 14, family: 'mono', weight: 500, color: lit > 0.5 ? C.lavenderDeep : C.faint, ls: 1 });
    // status token
    const tx = x + sw - 32, ty = y + 30;
    if (lit > 0.05) {
      statusToken(tx, ty, 12, 'check', prog(t, st.t0 + 0.12, 0.45), { bg: C.lavenderWash, fg: C.lavenderDeep, ring: rgba(C.lavender, 0.4), iconScale: 0.62 });
    } else {
      circle(tx, ty, 9, { stroke: rgba(C.lineStrong, 0.95), lw: 1.4 });
    }
    const tl = wrapLines(st.title, sw - 40, { size: 23, weight: 600 });
    tl.forEach((ln, li) => txt(ln, x + 20, y + 88 + li * 28, { size: 23, weight: 600, color: C.ink }));
    paragraph(st.desc, x + 20, y + 88 + tl.length * 28 + 12, sw - 40, 22.5, { size: 16.5, weight: 450, color: C.muted });
    ctx.restore();
  });

  /* bottom strip: isolation + suites + certificate */
  const by = 884;
  withA(app(t, 2.9, 0.5), () => {
    txt('INSIDE THE PIPELINE', 120, by + 31, { size: 13, family: 'mono', weight: 500, color: C.faint, ls: 1.8 });
  });
  const chipsRow = [
    { label: 'fresh subprocess  ·  no network  ·  no writes', t0: vt(sc, 'isolated worker') - 0.08, dot: C.sage, fg: C.inkSoft },
    { label: 'visible', t0: vt(sc, 'visible'), dot: G_META('energy').accent, fg: C.inkSoft },
    { label: 'held-out', t0: vt(sc, 'held-out'), dot: C.blue, fg: C.inkSoft },
    { label: 'adversarial', t0: vt(sc, 'adversarial'), dot: C.clay, fg: C.inkSoft },
  ];
  let cxp = 372;
  chipsRow.forEach((c) => {
    const p = easeOut(clamp((t - c.t0) / 0.45));
    if (p <= 0.002) return;
    const size = 15;
    const tw = measure(c.label, { size, family: 'mono', weight: 500, ls: 0.3 });
    const w = tw + 34 + 18;
    ctx.save();
    ctx.globalAlpha *= p;
    box(cxp, by + (1 - p) * 8, w, 40, 20, { fill: rgba(C.paper, 0.82), stroke: C.line, lw: 1.3 });
    circle(cxp + 18, by + 20 + (1 - p) * 8, 3.5, { fill: c.dot });
    txt(c.label, cxp + 30, by + 25 + (1 - p) * 8, { size, family: 'mono', weight: 500, color: c.fg, ls: 0.3 });
    ctx.restore();
    cxp += w + 10;
  });
  const tCert = vt(sc, 'survives');
  const cp = easeOutBack(clamp((t - tCert) / 0.55));
  if (cp > 0) {
    const label = 'necessity certificate';
    const tw = measure(label, { size: 15, family: 'mono', weight: 600, ls: 0.6 });
    const w = tw + 64;
    const x = 1800 - w, y = by - 4;
    ctx.save();
    ctx.translate(x + w / 2, y + 24);
    ctx.scale(clamp(cp, 0, 1.08), clamp(cp, 0, 1.08));
    ctx.translate(-(x + w / 2), -(y + 24));
    const gp = pulseAt(t, vt(sc, 'necessity certificate') + 0.1, 0.5);
    box(x - 3, y - 3, w + 6, 54, 30, { stroke: rgba(C.lavender, 0.4 * gp), lw: 3 });
    box(x, y, w, 48, 24, { fill: C.lavenderWash, stroke: rgba(C.lavender, 0.6), lw: 1.5 });
    statusToken(x + 26, y + 24, 12, 'check', 1, { bg: C.lavender, fg: '#fff', iconScale: 0.6, lw: 2.4 });
    txt(label, x + 46, y + 29.5, { size: 15, family: 'mono', weight: 600, color: C.lavenderDeep, ls: 0.6 });
    ctx.restore();
  }
};

function G_META(id) {
  return GOAL_META[id] || GOAL_META.energy;
}
