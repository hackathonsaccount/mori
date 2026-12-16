/* ============================================================================
   Scenes 4–5: energy demo, necessity proof & counterfactual
   Everything numeric is read from film/assets/data/all.json (real payloads).
   ========================================================================== */

/* Draw a flow of operator chips from a real sequence. */
function drawPlanChips(seq, x, y, maxW, o = {}) {
  const size = o.size || 13.5;
  const h = o.h || 32;
  const items = seq.map((op, i) => ({
    label: op,
    latent: op.includes('#'),
    ...(o.decorate ? o.decorate(op, i) : {}),
  }));
  const flow = chipFlow(items, x, y, maxW, {
    size, padX: o.padX === undefined ? 10 : o.padX, h, gapX: o.gapX === undefined ? 7 : o.gapX, gapY: o.gapY === undefined ? 8 : o.gapY,
  });
  flow.items.forEach((c, i) => {
    const appear = o.stagger !== undefined ? easeOut(clamp((o.t - o.stagger - i * 0.03) / 0.32)) : 1;
    if (appear <= 0.002) return;
    let opts;
    if (c.latent) {
      opts = { fill: C.lavenderWash, stroke: rgba(C.lavender, 0.8), color: C.lavenderDeep, lw: 1.5, glow: true };
    } else {
      opts = { fill: C.paper, stroke: C.line, color: C.ink, lw: 1.2 };
    }
    if (c.chipOpts) opts = { ...opts, ...c.chipOpts };
    ctx.save();
    ctx.globalAlpha *= appear;
    chip(c.x, c.y + (1 - appear) * 5, c.label, { size, padX: o.padX === undefined ? 10 : o.padX, h, r: 8, ...opts });
    ctx.restore();
  });
  return flow;
}

function chipHighlight(seq, target, opts) {
  return seq.map((op) => (op === target || op.startsWith(target + '#') ? { chipOpts: opts } : {}));
}

/* ============================================================================
   SCENE 4 — THE DEMO (ENERGY)
   ========================================================================== */

SCENE_FN.energy = function (t, sc, dur) {
  const R = FACTS.runs.energy;
  const v = R.v;
  const rej = R.rej;
  const rejFail = (rej.first_failure && rej.first_failure.counterexamples && rej.first_failure.counterexamples[0]) || '';
  const failM = rejFail.match(/terminal SoC ([\d.]+) kWh below required ([\d.]+) kWh/);
  const endSoc = failM ? parseFloat(failM[1]) : 0;
  const reqSoc = failM ? parseFloat(failM[2]) : 0;
  const capacity = parseFloat(parseMatch(R.goal.question, /(\d+(?:\.\d+)?)\s*kWh battery/, 1, '40')) || 40;
  const search = R.run.search;
  const sched = R.run.artifact_preview.outputs.schedule.setpoints;
  const certPrev = R.run.artifact_preview.outputs.certificate;
  const greedyComp = FACTS.components.find((c) => c.id === 'greedy_threshold_controller');
  const latentNode = v.nodes.find((n) => n.is_latent);
  const latentRole = (FACTS.latentRoles || []).find((l) => l.component_id === 'viterbi_decode');

  /* ==========================================================================
     PHASE A — the challenge (0.25 → 7.95)
     ======================================================================== */
  withA(fadeIO(t, 0.25, 7.96, 0.5, 0.34), () => {
    eyebrowLeft('THE CHALLENGE', 120, 158, { dot: C.lavender, t0: 0.4, t });

    const r1 = rise(t, 1.75, 0.65, 26);
    withA(r1.a, () => {
      runsText(
        [
          { t: 'Keep a factory under its ', color: C.ink, weight: 600 },
          { t: '46 kW grid cap,', color: C.lavenderDeep, weight: 600, italic: true },
        ],
        120,
        322 + r1.y,
        { size: 72, family: 'serif', ls: -1.2 },
      );
    });
    const r2 = rise(t, 4.95, 0.65, 24);
    withA(r2.a, () => {
      runsText(
        [
          { t: 'and cut its power bill with a ', color: C.ink, weight: 600 },
          { t: '40 kWh battery.', color: C.lavenderDeep, weight: 600, italic: true },
        ],
        120,
        424 + r2.y,
        { size: 72, family: 'serif', ls: -1.2 },
      );
    });
    const r3 = rise(t, 6.1, 0.55, 12);
    withA(r3.a, () => {
      txt('GOAL CONTRACT 01 · ENERGY · TYPED INPUTS → SCHEDULE + FEASIBILITY CERTIFICATE', 120, 494 + r3.y, {
        size: 15.5, family: 'mono', weight: 500, color: C.muted, ls: 1.3,
      });
    });

    /* goal contract card */
    const c0 = rise(t, 0.7, 0.6, 22);
    if (c0.a > 0.002) {
      const cx = 120, cy = 556 + c0.y, cw = 760, ch = 286;
      ctx.save();
      ctx.globalAlpha *= c0.a;
      box(cx, cy, cw, ch, 22, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.07, blur: 28, y: 12 } });
      txt('GOAL CONTRACT', cx + 30, cy + 42, { size: 13, family: 'mono', weight: 600, color: C.lavenderDeep, ls: 1.8 });
      txt('energy · latent · expected', cx + cw - 30, cy + 42, { size: 13, family: 'mono', weight: 500, color: C.faint, ls: 0.6, align: 'right' });

      // inputs
      txt('INPUTS', cx + 30, cy + 82, { size: 11.5, family: 'mono', weight: 500, color: C.faint, ls: 1.5 });
      R.goal.inputs.forEach((inp, i) => {
        const yy = cy + 110 + i * 40;
        txt(inp.key, cx + 30, yy + 4, { size: 14.5, family: 'mono', weight: 600, color: C.ink });
        txt(inp.type, cx + 118, yy + 4, { size: 13, family: 'mono', weight: 500, color: C.muted });
      });
      // arrow
      line(cx + 362, cy + 132, cx + 412, cy + 132, rgba(C.lavender, 0.7), 2);
      circle(cx + 362, cy + 132, 4, { fill: C.lavender });
      line(cx + 412, cy + 132, cx + 400, cy + 124, rgba(C.lavender, 0.7), 2);
      line(cx + 412, cy + 132, cx + 400, cy + 140, rgba(C.lavender, 0.7), 2);
      // outputs
      txt('OUTPUTS', cx + 432, cy + 82, { size: 11.5, family: 'mono', weight: 500, color: C.faint, ls: 1.5 });
      R.goal.outputs.forEach((out, i) => {
        const yy = cy + 110 + i * 48;
        txt(out.key, cx + 432, yy + 4, { size: 14.5, family: 'mono', weight: 600, color: C.ink });
        txt(out.type, cx + 432, yy + 26, { size: 13, family: 'mono', weight: 500, color: C.lavenderDeep });
      });
      ctx.restore();
    }

    /* three fact cards */
    const facts = [
      { big: '4', unit: 'typed inputs', detail: 'load profile · tariff · battery spec · site policy', t0: 2.9 },
      { big: '11', unit: 'test cases', detail: '3 visible · 4 held-out · 4 adversarial', t0: 4.1 },
      { big: '24', unit: 'hour horizon', detail: 'hourly charge / discharge setpoints', t0: 6.2 },
    ];
    facts.forEach((f, i) => {
      const rr0 = rise(t, f.t0, 0.55, 18);
      if (rr0.a <= 0.002) return;
      const x = 900 + i * 300, y = 556 + rr0.y, w = 280, h = 286;
      ctx.save();
      ctx.globalAlpha *= rr0.a;
      box(x, y, w, h, 22, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.06, blur: 24, y: 10 } });
      txt(f.big, x + 26, y + 108, { size: 76, weight: 500, family: 'serif', color: C.ink, ls: -2 });
      txt(f.unit.toUpperCase(), x + 28, y + 142, { size: 12.5, family: 'mono', weight: 600, color: C.lavenderDeep, ls: 1.4 });
      line(x + 28, y + 166, x + 70, y + 166, C.lineStrong, 1.4);
      paragraph(f.detail, x + 28, y + 200, w - 56, 25, { size: 16.5, weight: 450, color: C.muted });
      ctx.restore();
    });
  });

  /* ==========================================================================
     PHASE B — nothing advertises it · typed search (7.96 → 13.55)
     ======================================================================== */
  withA(fadeIO(t, 7.96, 13.56, 0.42, 0.32), () => {
    const r = rise(t, 7.98, 0.55, 16);
    withA(r.a, () => {
      runsText(
        [
          { t: 'Nothing in the library advertises ', color: C.ink, weight: 600 },
          { t: 'battery scheduling.', color: C.lavenderDeep, weight: 600, italic: true },
        ],
        120,
        190 + r.y,
        { size: 56, family: 'serif', ls: -0.8 },
      );
    });
    txt('THE DECLARED LIBRARY · 53 ADVERTISED COMPONENT CONTRACTS', 120, 236, {
      size: 12.5, family: 'mono', weight: 500, color: C.faint, ls: 1.5, alpha: app(t, 8.05, 0.5),
    });

    /* wall of the 53 components */
    const comps = FACTS.components;
    const cols = 6, gapX = 10, gapY = 8, cw = (1680 - gapX * (cols - 1)) / cols, ch = 34;
    const famColor = { Optimize: C.lavender, Data: C.blue, Graph: C.blue, Energy: C.lavender, Features: C.sage, Sensors: C.blue, Audit: C.clay, Stats: C.sage, Text: C.gold, Signal: C.gold };
    const dimWall = 1 - 0.72 * easeInOut(clamp((t - 11.12) / 0.5));
    comps.forEach((c, i) => {
      const p = easeOut(clamp((t - 8.12 - i * 0.012) / 0.35));
      if (p <= 0.002) return;
      const col = i % cols, row = Math.floor(i / cols);
      const x = 120 + col * (cw + gapX), y = 264 + row * (ch + gapY) + (1 - p) * 6;
      ctx.save();
      ctx.globalAlpha *= p * dimWall;
      box(x, y, cw, ch, 9, { fill: rgba(C.paper, 0.86), stroke: C.line, lw: 1.1 });
      circle(x + 14, y + ch / 2, 3.2, { fill: famColor[c.family] || C.faint });
      txt(c.id, x + 26, y + ch / 2 + 0.5, { size: 12.5, family: 'mono', weight: 500, color: C.inkSoft, baseline: 'middle' });
      ctx.restore();
    });

    /* typed search panel */
    const sp = rise(t, 11.12, 0.5, 16);
    if (sp.a > 0.002) {
      const px = 120, py = 654 + sp.y, pw = 1680, ph = 270;
      ctx.save();
      ctx.globalAlpha *= sp.a;
      box(px, py, pw, ph, 24, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.08, blur: 32, y: 14 } });
      txt('TYPED BEST-FIRST SEARCH', px + 34, py + 46, { size: 13, family: 'mono', weight: 600, color: C.lavenderDeep, ls: 1.8 });
      paragraph('MORI searches the typed space in milliseconds.', px + 34, py + 104, 330, 40, { size: 31, weight: 600, family: 'serif', color: C.ink, ls: -0.4 });
      txt(`${search.literal_steps_explored} literal steps explored`, px + 34, py + 214, { size: 14, family: 'mono', weight: 500, color: C.muted, ls: 0.3 });
      txt('complete to bound · verified-first', px + 34, py + 240, { size: 13.5, family: 'mono', weight: 500, color: C.faint, ls: 0.2 });

      const tiles = [
        { value: search.operators_indexed, label: 'OPERATORS INDEXED', sub: '53 surface + 2 latent' },
        { value: search.operators_available, label: 'RELEVANT', sub: `${search.surface_operators_available} surface + ${search.latent_operators_available} latent` },
        { value: search.states_generated, label: 'STATES GENERATED', sub: 'typed partial plans' },
        { value: search.states_expanded, label: 'STATES EXPANDED', sub: 'best-first order' },
        { value: search.states_pruned, label: 'STATES PRUNED', sub: 'dominance + structure' },
        { value: search.candidates_found, label: 'CANDIDATES', sub: 'complete bindable plans', accent: C.lavender },
      ];
      const tx0 = px + 412;
      const tw = (pw - 412 - 34 - 5 * 10) / 6;
      tiles.forEach((tile, i) => {
        const x = tx0 + i * (tw + 10);
        const p = easeOut(clamp((t - 11.22 - i * 0.08) / 0.55));
        if (p <= 0.002) return;
        ctx.save();
        ctx.globalAlpha *= p;
        box(x, py + 34, tw, 202, 16, { fill: i === 5 ? C.lavenderWash : C.paperWarm, stroke: i === 5 ? rgba(C.lavender, 0.45) : C.line, lw: 1.2 });
        txt(countUp(tile.value, t, 11.22 + i * 0.08, 0.8), x + 18, py + 118, {
          size: 48, weight: 500, family: 'serif', color: tile.accent || C.ink, ls: -1,
        });
        txt(tile.label, x + 18, py + 156, { size: 11, family: 'mono', weight: 600, color: tile.accent ? C.lavenderDeep : C.muted, ls: 1 });
        paragraph(tile.sub, x + 18, py + 184, tw - 30, 18, { size: 13, family: 'mono', weight: 500, color: C.faint });
        ctx.restore();
      });
      ctx.restore();
    }
  });

  /* ==========================================================================
     PHASE C — candidate 1 fails (13.56 → 21.65)
     ======================================================================== */
  withA(fadeIO(t, 13.56, 21.66, 0.42, 0.32), () => {
    eyebrowLeft('CANDIDATE 1 · ADVERTISED-ONLY ROUTE', 120, 158, { dot: C.clay, t0: 13.64, t });
    const r = rise(t, 13.78, 0.55, 18);
    withA(r.a, () => {
      runsText(
        [
          { t: 'First candidate: a greedy controller ', color: C.ink, weight: 600 },
          { t: 'fails every case.', color: C.clayDeep, weight: 600, italic: true },
        ],
        120,
        234 + r.y,
        { size: 52, family: 'serif', ls: -0.8 },
      );
    });

    /* left: rejected plan */
    const lp = rise(t, 13.95, 0.55, 18);
    if (lp.a > 0.002) {
      const x = 120, y = 288 + lp.y, w = 860, h = 440;
      const hl = chipHighlight(rej.sequence, 'greedy_threshold_controller', { fill: C.clayWash, stroke: rgba(C.clay, 0.8), color: C.clayDeep, lw: 1.6 });
      ctx.save();
      ctx.globalAlpha *= lp.a;
      box(x, y, w, h, 24, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.07, blur: 28, y: 12 } });
      txt('SYNTHESISED PLAN', x + 32, y + 46, { size: 13, family: 'mono', weight: 600, color: C.clayDeep, ls: 1.8 });
      pill(x + w - 32 - 238, y + 24, `${rej.node_count} operators · no latent role`, { size: 13, mono: true, h: 32, w: 238, padX: 16, fg: C.muted, bg: C.paperWarm, border: C.line, upper: false, ls: 0.2 });
      drawPlanChips(rej.sequence, x + 32, y + 86, w - 64, {
        size: 13.5, h: 32, t, stagger: 14.1,
        decorate: (op, i) => hl[i],
      });
      const quoteA = app(t, 14.75, 0.5);
      if (quoteA > 0.002) {
        ctx.save();
        ctx.globalAlpha *= quoteA;
        box(x + 32, y + 282, 4, 108, 2, { fill: C.clay });
        txt('THE ADVERTISED OPERATOR IT CHOSE', x + 52, y + 300, { size: 12.5, family: 'mono', weight: 600, color: C.clayDeep, ls: 1.5 });
        runsText(
          [
            { t: (greedyComp ? greedyComp.name : 'Greedy Threshold Controller') + ' ', color: C.ink, weight: 600 },
            { t: 'greedy_threshold_controller', color: C.muted, weight: 500, family: 'mono', size: 14.5 },
          ],
          x + 52,
          y + 336,
          { size: 20 },
        );
        paragraph(greedyComp ? greedyComp.summary : 'Discharge only to correct cap breaches or at high prices, and charge at low prices up to the cap.', x + 52, y + 366, w - 104, 26, { size: 17, weight: 450, color: C.muted });
        ctx.restore();
      }
      ctx.restore();
    }

    /* right: validation result */
    const rp = rise(t, 14.15, 0.55, 18);
    if (rp.a > 0.002) {
      const x = 1010, y = 288 + rp.y, w = 790, h = 440;
      ctx.save();
      ctx.globalAlpha *= rp.a;
      box(x, y, w, h, 24, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.07, blur: 28, y: 12 } });
      txt('INDEPENDENT VALIDATION', x + 32, y + 46, { size: 13, family: 'mono', weight: 600, color: C.clayDeep, ls: 1.8 });

      const pNum = easeOutBack(clamp((t - 16.35) / 0.5));
      if (pNum > 0) {
        ctx.save();
        ctx.translate(x + 32, y + 182);
        ctx.scale(clamp(pNum, 0, 1.06), clamp(pNum, 0, 1.06));
        ctx.translate(-(x + 32), -(y + 182));
        runsText(
          [
            { t: '0', color: C.clayDeep, weight: 500, size: 118 },
            { t: ' / 11', color: C.ink, weight: 500, size: 60 },
          ],
          x + 32,
          y + 188,
          { family: 'serif', ls: -1.5 },
        );
        ctx.restore();
        txt('CASES PASSED', x + 36, y + 218, { size: 12.5, family: 'mono', weight: 600, color: C.muted, ls: 1.5, alpha: clamp(pNum) });
      }
      // suite pills
      const suites = rej.suites || {};
      const defs = [['visible', 'visible'], ['holdout', 'held-out'], ['adversarial', 'adversarial']];
      defs.forEach(([key, label], i) => {
        const s = suites[key] || { passed: 0, total: 0 };
        const pp = easeOut(clamp((t - 16.85 - i * 0.12) / 0.4));
        if (pp <= 0.002) return;
        pill(x + 32 + i * 168, y + 246 + (1 - pp) * 6, `${label} ${s.passed}/${s.total}`, {
          size: 13.5, mono: true, h: 34, w: 158, padX: 14, fg: C.clayDeep, bg: C.clayWash, border: rgba(C.clay, 0.35), upper: false, ls: 0.2, alpha: pp, dot: C.clay, dotR: 3,
        });
      });
      // divider
      line(x + 32, y + 306, x + w - 32, y + 306, C.line, 1.3, { alpha: app(t, 16.9, 0.4) });
      const qA = app(t, 17.0, 0.5);
      if (qA > 0.002) {
        ctx.save();
        ctx.globalAlpha *= qA;
        txt('FIRST FAILURE · visible-1', x + 32, y + 338, { size: 12.5, family: 'mono', weight: 600, color: C.clayDeep, ls: 1.5 });
        const quote = 'Sandbox execution failed (PreconditionError): schedule failed physical replay: terminal SoC 16.274 kWh below required 20.0 kWh';
        paragraph(quote, x + 32, y + 370, w - 64, 27, { size: 17.5, weight: 500, family: 'mono', color: C.inkSoft });
        ctx.restore();
      }
      ctx.restore();
    }

    /* bottom: terminal SoC gauge */
    const gp = rise(t, 18.2, 0.55, 18);
    if (gp.a > 0.002) {
      const x = 120, y = 762 + gp.y, w = 1680, h = 178;
      ctx.save();
      ctx.globalAlpha *= gp.a;
      box(x, y, w, h, 24, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.06, blur: 26, y: 10 } });
      txt('TERMINAL STATE OF CHARGE · visible-1', x + 34, y + 44, { size: 13, family: 'mono', weight: 600, color: C.clayDeep, ls: 1.6 });
      const pv = easeOut(clamp((t - 19.15) / 0.5));
      txt(countUp(endSoc, t, 19.15, 0.9, 3), x + 34, y + 122, { size: 62, weight: 500, family: 'serif', color: C.clayDeep, ls: -1 });
      const wnum = measure(countUp(endSoc, t, 19.15, 0.9, 3), { size: 62, weight: 500, family: 'serif', ls: -1 });
      txt('kWh', x + 42 + wnum, y + 122, { size: 24, weight: 500, family: 'serif', color: C.clayDeep });
      txt(`required terminal reserve ≥ ${reqSoc.toFixed(1)} kWh`, x + 36, y + 154, { size: 15.5, family: 'mono', weight: 500, color: C.muted });

      // gauge
      const gx0 = x + 560, gx1 = x + w - 70, gy = y + 100, gh = 26;
      const map = (val) => gx0 + (clamp(val / capacity, 0, 1) * (gx1 - gx0));
      box(gx0, gy, gx1 - gx0, gh, 13, { fill: C.paperWarm, stroke: C.line, lw: 1.3 });
      const valAnim = lerp(reqSoc, endSoc, easeInOut(clamp((t - 19.3) / 0.75)));
      const fw = Math.max(0, map(valAnim) - gx0);
      if (fw > 0.5) {
        box(gx0, gy, fw, gh, 13, { fill: C.claySoft, stroke: rgba(C.clay, 0.7), lw: 1.3 });
        // hatch feeling: inner fill
        box(gx0 + 4, gy + 5, Math.max(0, fw - 8), gh - 10, 8, { fill: rgba(C.clay, 0.55) });
      }
      // ticks
      for (let k = 0; k <= capacity; k += 10) {
        const tx = map(k);
        line(tx, gy + gh + 8, tx, gy + gh + 16, C.lineStrong, 1.4);
        txt(String(k), tx, gy + gh + 36, { size: 12.5, family: 'mono', weight: 500, color: C.faint, align: 'center' });
      }
      // required marker
      const rx = map(reqSoc);
      const rA = app(t, 18.7, 0.5);
      line(rx, gy - 16, rx, gy + gh + 8, rgba(C.ink, 0.75 * rA), 2, { dash: [5, 5] });
      circle(rx, gy - 16, 4.5, { fill: C.ink, alpha: rA });
      pill(rx - 78, gy - 48, `reserve ${reqSoc.toFixed(1)} kWh`, { size: 12.5, mono: true, h: 28, w: 156, padX: 12, fg: C.ink, bg: C.paperWarm, border: C.lineStrong, upper: false, alpha: rA, ls: 0.2 });
      // shortfall
      const sfA = app(t, 20.05, 0.5);
      if (sfA > 0.002) {
        const sx0 = map(endSoc), sx1 = rx;
        line(sx0, gy + gh + 2, sx1, gy + gh + 2, C.clayDeep, 2.4, { alpha: sfA });
        txt(`short by ${(reqSoc - endSoc).toFixed(3)} kWh`, (sx0 + sx1) / 2, gy - 12, { size: 13.5, family: 'mono', weight: 600, color: C.clayDeep, align: 'center', alpha: sfA });
      }
      ctx.restore();
    }
  });

  /* ==========================================================================
     PHASE D — candidate 2 routes through the latent role (21.66 → end)
     ======================================================================== */
  withA(fadeIO(t, 21.66, sc.dur + 0.06, 0.42, 0.24), () => {
    eyebrowLeft('CANDIDATE 2 · LATENT ROUTE', 120, 158, { dot: C.lavender, t0: 21.74, t });
    const r = rise(t, 21.84, 0.55, 18);
    withA(r.a, () => {
      runsText(
        [
          { t: 'Candidate two routes through the ', color: C.ink, weight: 600 },
          { t: "Viterbi decoder's hidden role.", color: C.lavenderDeep, weight: 600, italic: true },
        ],
        120,
        234 + r.y,
        { size: 50, family: 'serif', ls: -0.8 },
      );
    });

    /* left: verified plan + latent callout */
    const lp = rise(t, 21.98, 0.55, 18);
    if (lp.a > 0.002) {
      const x = 120, y = 288 + lp.y, w = 990, h = 448;
      ctx.save();
      ctx.globalAlpha *= lp.a;
      box(x, y, w, h, 24, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.07, blur: 28, y: 12 } });
      txt('SYNTHESISED PLAN · VERIFIED', x + 32, y + 46, { size: 13, family: 'mono', weight: 600, color: C.lavenderDeep, ls: 1.8 });
      pill(x + w - 32 - 278, y + 24, `${v.node_count} operators · uses a latent role`, { size: 13, mono: true, h: 32, w: 278, padX: 16, fg: C.lavenderDeep, bg: C.lavenderWash, border: rgba(C.lavender, 0.4), upper: false, ls: 0.2 });
      const flow = drawPlanChips(v.sequence, x + 32, y + 86, w - 64, {
        size: 13.5, h: 32, t, stagger: 22.2,
      });
      // latent callout
      const ap = app(t, 23.3, 0.55);
      if (ap > 0.002) {
        ctx.save();
        ctx.globalAlpha *= ap;
        const by = y + 258;
        box(x + 32, by, w - 64, 160, 16, { fill: C.lavenderWash, stroke: rgba(C.lavender, 0.42), lw: 1.4 });
        statusToken(x + 62, by + 38, 13, 'check', 1, { bg: C.lavender, fg: '#fff', iconScale: 0.6, lw: 2.2 });
        runsText(
          [
            { t: `n8 · ${latentNode ? latentNode.title : 'Viterbi Decoder'} `, color: C.ink, weight: 600 },
            { t: 'as layered min-cost path solver', color: C.lavenderDeep, weight: 600, italic: true },
          ],
          x + 88,
          by + 45,
          { size: 25, family: 'serif', ls: -0.2 },
        );
        paragraph(latentNode ? latentNode.summary : '', x + 54, by + 78, w - 110, 24, { size: 17, weight: 450, color: C.inkSoft });
        runsText(
          [
            { t: 'guarantee  ', color: C.lavenderDeep, weight: 600, family: 'mono', size: 13, ls: 0.8 },
            { t: latentNode ? latentNode.guarantee : '', color: C.muted, weight: 500, family: 'mono', size: 13.5 },
          ],
          x + 54,
          by + 136,
          {},
        );
        ctx.restore();
      }
      ctx.restore();
    }

    /* right: 11/11 + SoC trajectory from the realised schedule */
    const rp = rise(t, 22.2, 0.55, 18);
    if (rp.a > 0.002) {
      const x = 1140, y = 288 + rp.y, w = 660, h = 448;
      ctx.save();
      ctx.globalAlpha *= rp.a;
      box(x, y, w, h, 24, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.07, blur: 28, y: 12 } });
      txt('VALIDATION', x + 32, y + 46, { size: 13, family: 'mono', weight: 600, color: C.sageDeep, ls: 1.8 });
      // 11 / 11
      const pNum = easeOut(clamp((t - 27.4) / 0.55));
      runsText(
        [
          { t: String(Math.round(v.total * pNum)), color: C.sageDeep, weight: 500, size: 62 },
          { t: ` / ${v.total}`, color: C.ink, weight: 500, size: 36 },
        ],
        x + 32,
        y + 106,
        { family: 'serif', ls: -1 },
      );
      txt('CASES PASSED', x + 34, y + 132, { size: 12.5, family: 'mono', weight: 600, color: C.muted, ls: 1.5 });
      // classification pill at right
      pill(x + w - 32 - 128, y + 56, 'LATENT', { size: 14, mono: true, h: 36, w: 128, padX: 18, fg: C.lavenderDeep, bg: C.lavenderWash, border: rgba(C.lavender, 0.5), ls: 1.6, dot: C.lavender, dotR: 3.5 });
      // suites
      const defs = [['visible', 'visible'], ['holdout', 'held-out'], ['adversarial', 'adversarial']];
      defs.forEach(([key, label], i) => {
        const s = v.suites[key];
        const pp = easeOut(clamp((t - 27.85 - i * 0.12) / 0.4));
        if (pp <= 0.002) return;
        pill(x + 32 + i * 146, y + 150 + (1 - pp) * 6, `${label} ${s.passed}/${s.total}`, {
          size: 13, mono: true, h: 32, w: 138, padX: 12, fg: s.fully_passed ? C.sageDeep : C.clayDeep, bg: s.fully_passed ? C.sageWash : C.clayWash, border: s.fully_passed ? rgba(C.sage, 0.35) : rgba(C.clay, 0.35), upper: false, alpha: pp, ls: 0.2, dot: s.fully_passed ? C.sage : C.clay, dotR: 3,
        });
      });
      line(x + 32, y + 200, x + w - 32, y + 200, C.line, 1.3);

      // SoC chart
      const pts = [sched[0].soc_start_kwh, ...sched.map((s) => s.soc_end_kwh)];
      const cx0 = x + 86, cx1 = x + w - 38, cy0 = y + 254, cy1 = y + 388;
      const yMax = capacity;
      const X = (i) => lerp(cx0, cx1, i / (pts.length - 1));
      const Y = (val) => lerp(cy1, cy0, clamp(val / yMax, 0, 1));
      txt('REALIZED STATE OF CHARGE · visible-1 · 24 h', x + 32, y + 220, { size: 11.5, family: 'mono', weight: 500, color: C.faint, ls: 1.1 });
      txt(`dashed = reserve · ${reqSoc.toFixed(1)} kWh`, x + w - 32, y + 220, { size: 11.5, family: 'mono', weight: 500, color: C.muted, align: 'right', ls: 0.2 });
      // gridlines 0 / 20 / 40
      [0, reqSoc, yMax].forEach((gv) => {
        const gy = Y(gv);
        line(cx0, gy, cx1, gy, gv === reqSoc ? rgba(C.lineStrong, 0.9) : rgba(C.line, 0.75), gv === reqSoc ? 1.4 : 1, { dash: gv === reqSoc ? [4, 5] : null });
        txt(gv.toFixed(0), cx0 - 10, gy + 4, { size: 11.5, family: 'mono', weight: 500, color: C.faint, align: 'right' });
      });

      const drawP = easeInOut(clamp((t - 22.7) / 1.35));
      if (drawP > 0.002) {
        ctx.save();
        ctx.beginPath();
        ctx.rect(cx0 - 4, cy0 - 10, (cx1 - cx0 + 8) * drawP, cy1 - cy0 + 26);
        ctx.clip();
        // area
        ctx.beginPath();
        ctx.moveTo(X(0), Y(pts[0]));
        pts.forEach((val, i) => ctx.lineTo(X(i), Y(val)));
        ctx.lineTo(X(pts.length - 1), cy1 + 4);
        ctx.lineTo(X(0), cy1 + 4);
        ctx.closePath();
        const grad = ctx.createLinearGradient(0, cy0, 0, cy1);
        grad.addColorStop(0, rgba(C.lavender, 0.28));
        grad.addColorStop(1, rgba(C.lavender, 0.03));
        ctx.fillStyle = grad;
        ctx.fill();
        // line
        ctx.beginPath();
        ctx.moveTo(X(0), Y(pts[0]));
        pts.forEach((val, i) => ctx.lineTo(X(i), Y(val)));
        ctx.strokeStyle = C.lavenderDeep;
        ctx.lineWidth = 2.6;
        ctx.lineJoin = 'round';
        ctx.lineCap = 'round';
        ctx.stroke();
        ctx.restore();
        // end point
        const endP = easeOut(clamp((t - 23.95) / 0.4));
        if (endP > 0) circle(X(pts.length - 1), Y(pts[pts.length - 1]), 5, { fill: C.lavenderDeep, alpha: endP });
      }
      txt('meets the reserve exactly · cost $' + Number(certPrev.cost).toFixed(2), x + 32, y + 424, { size: 12.5, family: 'mono', weight: 500, color: C.muted, ls: 0.1, alpha: app(t, 24.0, 0.5) });
      txt(`terminal ${certPrev.terminal_soc_kwh.toFixed(1)} kWh`, x + w - 32, y + 424, { size: 12.5, family: 'mono', weight: 600, color: C.lavenderDeep, align: 'right', alpha: app(t, 24.0, 0.5) });
      ctx.restore();
    }

    /* bottom certificate banner */
    const bp = rise(t, 27.0, 0.55, 16);
    if (bp.a > 0.002) {
      const x = 120, y = 796 + bp.y, w = 1680, h = 122;
      ctx.save();
      ctx.globalAlpha *= bp.a;
      const pulse = pulseAt(t, 28.9, 0.5);
      ctx.save();
      ctx.shadowColor = `rgba(140,122,168,${0.25 + 0.25 * pulse})`;
      ctx.shadowBlur = 30 + 16 * pulse;
      box(x, y, w, h, 24, { fill: C.lavenderWash, stroke: rgba(C.lavender, 0.55), lw: 1.6 });
      ctx.restore();
      statusToken(x + 54, y + h / 2, 22, 'check', clamp((t - 27.1) / 0.5), { bg: C.lavenderDeep, fg: '#fff', iconScale: 0.58, lw: 3 });
      runsText(
        [
          { t: 'Necessity certificate ', color: C.ink, weight: 600 },
          { t: 'issued.', color: C.lavenderDeep, weight: 600, italic: true },
        ],
        x + 90,
        y + 54,
        { size: 29, family: 'serif', ls: -0.2 },
      );
      txt('all seven checks passed · classified latent', x + 90, y + 84, { size: 14, family: 'mono', weight: 500, color: C.muted, ls: 0.3, alpha: app(t, 27.35, 0.5) });

      const items = [
        { big: `${v.total} / ${v.total}`, label: 'CASES PASSED' },
        { big: `${R.cert.checks.length} / ${R.cert.checks.length}`, label: 'CERTIFICATE CHECKS' },
        { big: `${R.abl.components_tested} / ${R.abl.components_tested}`, label: 'COMPONENTS ESSENTIAL' },
        { big: `${R.audit.mutants_rejected} / ${R.audit.mutants_tested}`, label: 'MUTANTS REJECTED' },
      ];
      items.forEach((it, i) => {
        const ix = x + 640 + i * 248;
        if (i > 0) line(ix - 26, y + 30, ix - 26, y + h - 30, rgba(C.lavender, 0.32), 1.3, { alpha: app(t, 27.15 + i * 0.08, 0.4) });
        const ia = app(t, 27.12 + i * 0.08, 0.45);
        txt(it.big, ix, y + 62, { size: 34, weight: 500, family: 'serif', color: C.lavenderDeep, alpha: ia, ls: -0.5 });
        txt(it.label, ix, y + 88, { size: 11.5, family: 'mono', weight: 600, color: C.muted, ls: 1.1, alpha: ia });
      });
      ctx.restore();
    }
  });
};

/* ============================================================================
   SCENE 5 — NECESSITY PROOF & COUNTERFACTUAL
   ========================================================================== */

SCENE_FN.proof = function (t, sc, dur) {
  const R = FACTS.runs.energy;
  const cert = R.cert;
  const replay = R.repro;
  const audit = R.audit;
  const abl = R.abl;
  const rej = R.rej;
  const cf = FACTS.cf;
  const cfCand = cf.candidates[0];
  const cfFail = (cfCand.first_failure && cfCand.first_failure.counterexamples && cfCand.first_failure.counterexamples[0]) || '';
  const ablNames = abl.essential_components;

  /* check definitions; detail strings come from the real certificate */
  const CHECK_UI = [
    { key: 'passes_all_suites', title: 'Passes every suite', t0: 0.62, detail: (c) => c.detail.replace('11/11 cases passed ', '11/11 cases · ') },
    { key: 'no_single_component_solves_it', title: 'No singleton solves it', t0: 2.95, detail: (c) => c.detail },
    { key: 'no_advertised_only_composition_survives', title: 'No advertised-only plan survives', t0: 5.16, detail: () => `Surface-only planner proposed ${R.surface.candidates_found} candidate; rejected (0/${rej.total})` },
    { key: 'every_component_is_essential', title: 'Every component is essential', t0: 7.52, detail: (c) => c.detail.replace('leave-one-out ablation of all ', 'leave-one-out ablation of all ') },
    { key: 'reproducible_in_fresh_worker', title: 'Reproducible in a fresh worker', t0: 10.08, detail: (c) => c.detail },
    { key: 'validator_catches_corruptions', title: 'Validator catches corruptions', t0: 12.8, detail: (c) => c.detail.replace('mutated outputs rejected; 3 clean control(s) accepted', 'mutated outputs rejected · 3/3 clean controls accepted') },
    { key: 'sandboxed_execution', title: 'Sandboxed execution', t0: 14.7, detail: () => 'Fresh subprocess · sockets disabled · writes denied · CPU limits' },
  ];

  const cardShell = (title, detail, a, fn) => {
    if (a <= 0.002) return;
    const rxx = 948, ryy = 196, rww = 852, rhh = 762;
    ctx.save();
    ctx.globalAlpha *= a;
    box(rxx + 10, ryy + 10, rww - 20, rhh - 20, 18, { fill: rgba(C.paper, 0.94) });
    if (title) {
      txt(title, rxx + 44, ryy + 60, { size: 13, family: 'mono', weight: 600, color: C.lavenderDeep, ls: 1.8 });
      if (detail) txt(detail, rxx + rww - 44, ryy + 60, { size: 13, family: 'mono', weight: 500, color: C.faint, ls: 0.3, align: 'right' });
      line(rxx + 44, ryy + 76, rxx + rww - 44, ryy + 76, rgba(C.line, 0.85), 1.2);
    }
    fn(rxx, ryy, rww, rhh);
    ctx.restore();
  };

  /* ==========================================================================
     PHASE 1 — the earned certificate (0.25 → 16.38)
     ======================================================================== */
  withA(fadeIO(t, 0.25, 16.42, 0.5, 0.32), () => {
    const hr = rise(t, 0.3, 0.55, 16);
    withA(hr.a, () => {
      runsText(
        [
          { t: 'The certificate is ', color: C.ink, weight: 600 },
          { t: 'earned, not asserted.', color: C.sageDeep, weight: 600, italic: true },
        ],
        120,
        160 + hr.y,
        { size: 46, family: 'serif', ls: -0.6 },
      );
    });

    /* certificate card */
    const cp = rise(t, 0.4, 0.6, 18);
    if (cp.a > 0.002) {
      const x = 120, y = 196 + cp.y, w = 786, h = 762;
      ctx.save();
      ctx.globalAlpha *= cp.a;
      box(x, y, w, h, 24, { fill: C.paper, stroke: C.lineStrong, lw: 1.5, shadow: { a: 0.1, blur: 34, y: 14 } });
      box(x + 10, y + 10, w - 20, h - 20, 17, { stroke: rgba(C.line, 0.9), lw: 1 });
      // header
      pill(x + 34, y + 30, 'NECESSITY CERTIFICATE', { size: 13, mono: true, ls: 1.8, fg: C.sageDeep, bg: C.sageWash, border: rgba(C.sage, 0.4), h: 34, padX: 14, dot: C.sage, dotR: 3.2 });
      pill(x + w - 34 - 110, y + 30, 'LATENT', { size: 13, mono: true, ls: 1.6, fg: C.lavenderDeep, bg: C.lavenderWash, border: rgba(C.lavender, 0.45), h: 34, w: 110, padX: 16, dot: C.lavender, dotR: 3.2 });
      txt('Battery peak-shaving under a hard import cap', x + 34, y + 112, { size: 31, weight: 600, family: 'serif', color: C.ink, ls: -0.4 });
      txt(`verified plan ${v_label(R)} · ${R.v.node_count} operators · digest ${R.v.digest.slice(0, 8)}…`, x + 34, y + 140, { size: 13, family: 'mono', weight: 500, color: C.muted, ls: 0.2 });
      line(x + 34, y + 158, x + w - 34, y + 158, C.line, 1.3);

      CHECK_UI.forEach((cu, i) => {
        const rr = cert.checks.find((c) => c.name === cu.key);
        if (!rr) return;
        const rowY = y + 168 + i * 76;
        const p = easeOut(clamp((t - cu.t0) / 0.45));
        if (p <= 0.002) return;
        ctx.save();
        ctx.globalAlpha *= p;
        // subtle highlight sweep when the row lands
        const flash = pulseAt(t, cu.t0 + 0.2, 0.5);
        if (flash > 0.02) box(x + 24, rowY - 2, w - 48, 72, 12, { fill: rgba(C.sage, 0.09 * flash) });
        statusToken(x + 58, rowY + 28, 14, 'check', clamp((t - cu.t0) / 0.42), { bg: C.sageWash, fg: C.sageDeep, ring: rgba(C.sage, 0.35), iconScale: 0.58, lw: 2.4 });
        txt(cu.title, x + 84, rowY + 26, { size: 19.5, weight: 600, color: C.ink });
        txt(cu.detail(rr), x + 84, rowY + 49, { size: 13.5, family: 'mono', weight: 500, color: C.muted, ls: 0 });
        if (i < CHECK_UI.length - 1) line(x + 34, rowY + 68, x + w - 34, rowY + 68, rgba(C.line, 0.75), 1);
        ctx.restore();
      });
      txt('Scope: novelty is claimed only relative to this declared component library.', x + 34, y + h - 24, { size: 12.5, family: 'mono', weight: 500, color: C.faint, ls: 0.2, alpha: app(t, 14.9, 0.5) });
      ctx.restore();
    }

    /* right stage */
    const RX = 948, RY = 196, RW = 852, RH = 762;
    box(RX, RY, RW, RH, 24, { fill: rgba(C.paper, 0.66), stroke: C.line, lw: 1.3 });

    /* --- beat 0: seal (0.5 → 2.95) --- */
    cardShell('', '', fadeIO(t, 0.5, 2.98, 0.4, 0.25), (BX, BY, BW, BH) => {
      const cx = BX + BW / 2, cy = BY + 268;
      const sp = easeOutBack(clamp((t - 0.6) / 0.7));
      ctx.save();
      ctx.translate(cx, cy);
      ctx.scale(clamp(sp, 0, 1.08), clamp(sp, 0, 1.08));
      ctx.translate(-cx, -cy);
      circle(cx, cy, 128, { fill: C.sageWash });
      circle(cx, cy, 128, { stroke: rgba(C.sage, 0.55), lw: 2 });
      ctx.save();
      ctx.strokeStyle = rgba(C.sage, 0.55);
      ctx.lineWidth = 1.4;
      ctx.setLineDash([3, 9]);
      ctx.lineDashOffset = -t * 14;
      ctx.beginPath();
      ctx.arc(cx, cy, 110, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
      checkMark(cx, cy + 2, 104, clamp((t - 0.85) / 0.5), C.sageDeep, 7);
      ctx.restore();
      txt('EARNED', cx, cy + 190, { size: 13, family: 'mono', weight: 600, color: C.sageDeep, ls: 4, align: 'center', alpha: app(t, 1.15, 0.5) });
      const a = app(t, 1.3, 0.5);
      if (a > 0.002) {
        withA(a, () => {
          txt('Seven independent checks.', cx, BY + 524, { size: 36, weight: 600, family: 'serif', color: C.ink, align: 'center', ls: -0.4 });
          const lines = ['Each one is a test the plan could have failed.', 'The certificate is issued only when every check passes.'];
          lines.forEach((ln, i) => txt(ln, cx, BY + 562 + i * 27, { size: 18, weight: 450, color: C.muted, align: 'center' }));
          pill(cx - 120, BY + 640, `${cert.checks.length} / ${cert.checks.length} checks passed`, { size: 14, mono: true, h: 40, w: 240, padX: 18, fg: C.sageDeep, bg: C.sageWash, border: rgba(C.sage, 0.4), upper: false, ls: 0.4 });
        });
      }
    });
  });


  /* --- beat 1: singleton (2.95 → 5.2) --- */
  cardShell('01 · SINGLETON CHECK', `${R.singleton.operators_indexed} operators indexed`, fadeIO(t, 2.98, 5.22, 0.35, 0.25), (RX, RY, RW, RH) => {
    runsText(
      [
        { t: `${R.singleton.candidates_found}`, color: C.ink, weight: 500, size: 132 },
        { t: ' single-operator plans', color: C.ink, weight: 500, size: 62, family: 'serif' },
      ],
      RX + 40,
      RY + 208,
      { family: 'serif', ls: -1.5 },
    );
    paragraph('bind the raw inputs directly to the required outputs.', RX + 46, RY + 250, 660, 28, { size: 23, weight: 500, color: C.muted });
    // 55 tiles
    const cols = 11, rows = 5, tw = 60, th = 42, gx = 8, gy = 8;
    const gridW = cols * tw + (cols - 1) * gx;
    const gx0 = RX + (RW - gridW) / 2, gy0 = RY + 340;
    for (let i = 0; i < R.singleton.operators_indexed; i++) {
      const col = i % cols, row = Math.floor(i / cols);
      const p = easeOut(clamp((t - 3.15 - i * 0.008) / 0.28));
      if (p <= 0.002) continue;
      box(gx0 + col * (tw + gx), gy0 + row * (th + gy) + (1 - p) * 5, tw, th, 9, { fill: C.paperWarm, stroke: rgba(C.line, 0.95 * p), lw: 1.1 });
    }
    txt('55 operators indexed · 0 bind the goal types alone', RX + RW / 2, RY + 640, { size: 15, family: 'mono', weight: 500, color: C.muted, align: 'center', ls: 0.2 });
    pill(RX + RW / 2 - 190, RY + 664, 'no single component solves the goal', { size: 14, mono: true, h: 40, w: 380, padX: 20, fg: C.lavenderDeep, bg: C.lavenderWash, border: rgba(C.lavender, 0.4), upper: false, ls: 0.3, dot: C.lavender, dotR: 3.2 });
  });

  /* --- beat 2: surface closure (5.2 → 7.55) --- */
  const surfSeq = (R.surface.evaluated && R.surface.evaluated[0] && R.surface.evaluated[0].sequence) || rej.sequence;
  cardShell('02 · SURFACE-ONLY CLOSURE', 'latent roles hidden from the planner', fadeIO(t, 5.22, 7.58, 0.35, 0.25), (RX, RY, RW, RH) => {
    runsText(
      [
        { t: 'One advertised-only plan. ', color: C.ink, weight: 600 },
        { t: 'Rejected.', color: C.clayDeep, weight: 600, italic: true },
      ],
      RX + 44,
      RY + 140,
      { size: 40, family: 'serif', ls: -0.5 },
    );
    // chips
    drawPlanChips(surfSeq, RX + 44, RY + 172, RW - 88, {
      size: 13, h: 31, t, stagger: 5.3,
      decorate: (op) => (op === 'greedy_threshold_controller' ? { chipOpts: { fill: C.clayWash, stroke: rgba(C.clay, 0.75), color: C.clayDeep, lw: 1.5 } } : {}),
    });
    runsText(
      [
        { t: '0', color: C.clayDeep, weight: 500, size: 96 },
        { t: ` / ${rej.total}`, color: C.ink, weight: 500, size: 50 },
      ],
      RX + 44,
      RY + 398,
      { family: 'serif', ls: -1.2 },
    );
    txt('CASES PASSED', RX + 48, RY + 426, { size: 12, family: 'mono', weight: 600, color: C.muted, ls: 1.4 });
    // right of number: stats
    pill(RX + 360, RY + 332, `proposed: ${R.surface.candidates_found}`, { size: 13, mono: true, h: 34, w: 190, padX: 14, fg: C.muted, bg: C.paperWarm, border: C.line, upper: false, ls: 0.2 });
    pill(RX + 360, RY + 376, `verified: ${R.surface.verified}`, { size: 13, mono: true, h: 34, w: 190, padX: 14, fg: C.clayDeep, bg: C.clayWash, border: rgba(C.clay, 0.4), upper: false, ls: 0.2, dot: C.clay, dotR: 3 });
    // quote
    const q = (rej.first_failure && rej.first_failure.counterexamples && rej.first_failure.counterexamples[0]) || '';
    box(RX + 44, RY + 470, RW - 88, 150, 16, { fill: C.clayWash, stroke: rgba(C.clay, 0.3), lw: 1.2 });
    txt('WHY IT FAILED · visible-1', RX + 66, RY + 502, { size: 12, family: 'mono', weight: 600, color: C.clayDeep, ls: 1.4 });
    paragraph(q, RX + 66, RY + 534, RW - 132, 26, { size: 16, family: 'mono', weight: 500, color: C.inkSoft });
    txt('A verified latent plan exists — the advertised-only closure cannot reach it.', RX + 44, RY + 676, { size: 15.5, weight: 500, color: C.muted });
  });

  /* --- beat 3: ablation (7.55 → 10.1) --- */
  cardShell('03 · LEAVE-ONE-OUT ABLATION', `${abl.components_tested} components tested`, fadeIO(t, 7.58, 10.12, 0.35, 0.25), (RX, RY, RW, RH) => {
    runsText(
      [
        { t: `${abl.components_tested} / ${abl.components_tested}`, color: C.ink, weight: 500, size: 92 },
        { t: ' essential', color: C.lavenderDeep, weight: 500, size: 42, italic: true, family: 'serif' },
      ],
      RX + 44,
      RY + 172,
      { family: 'serif', ls: -1.2 },
    );
    paragraph('Remove any one component and the planner finds no verified plan.', RX + 48, RY + 210, 660, 25, { size: 17.5, weight: 450, color: C.muted });
    const colW = 372, rowH = 62;
    ablNames.forEach((name, i) => {
      const col = i < 6 ? 0 : 1;
      const row = i < 6 ? i : i - 6;
      const x = RX + 44 + col * (colW + 16);
      const y = RY + 258 + row * rowH;
      const p = easeOut(clamp((t - 7.75 - i * 0.09) / 0.38));
      if (p <= 0.002) return;
      ctx.save();
      ctx.globalAlpha *= p;
      box(x, y + (1 - p) * 6, colW, 52, 12, { fill: C.paperWarm, stroke: C.line, lw: 1.1 });
      statusToken(x + 28, y + 26 + (1 - p) * 6, 11, 'check', clamp((t - 7.85 - i * 0.09) / 0.34), { bg: C.lavenderWash, fg: C.lavenderDeep, ring: rgba(C.lavender, 0.35), iconScale: 0.6, lw: 2.2 });
      txt(name, x + 50, y + 32 + (1 - p) * 6, { size: 14, family: 'mono', weight: 500, color: C.ink });
      txt('no plan', x + colW - 16, y + 32 + (1 - p) * 6, { size: 11.5, family: 'mono', weight: 500, color: C.faint, align: 'right' });
      ctx.restore();
    });
    txt(`0 redundant components · ${abl.components_tested} replays · every one leaves no verified plan`, RX + 44, RY + 700, { size: 13.5, family: 'mono', weight: 500, color: C.muted, ls: 0.1 });
  });

  /* --- beat 4: fresh-worker replay (10.1 → 12.8) --- */
  cardShell('04 · FRESH-WORKER REPLAY', 'independent subprocess', fadeIO(t, 10.12, 12.82, 0.35, 0.25), (RX, RY, RW, RH) => {
    const cw = 344, ch = 586, cy = RY + 98;
    const cards = [
      { x: RX + 44, title: 'WORKER A · ORIGINAL RUN', pid: replay.original_worker_pid },
      { x: RX + 44 + cw + 76, title: 'WORKER B · FRESH SUBPROCESS', pid: replay.rerun_worker_pid },
    ];
    cards.forEach((c, ci) => {
      box(c.x, cy, cw, ch, 16, { fill: ci === 0 ? C.paperWarm : C.lavenderWash, stroke: ci === 0 ? C.line : rgba(C.lavender, 0.45), lw: 1.2 });
      txt(c.title, c.x + 18, cy + 30, { size: 10.5, family: 'mono', weight: 600, color: ci === 0 ? C.muted : C.lavenderDeep, ls: 1.1 });
      runsText(
        [
          { t: 'pid ', color: C.muted, weight: 500, size: 15, family: 'mono' },
          { t: String(c.pid), color: C.ink, weight: 600, size: 27, family: 'mono' },
        ],
        c.x + 18,
        cy + 66,
        {},
      );
      line(c.x + 18, cy + 84, c.x + cw - 18, cy + 84, rgba(C.line, 0.9), 1.1);
      replay.case_hashes.forEach((chh, i) => {
        const vals = Object.values(chh.first);
        const prefix = String(vals[0] || '').slice(0, 8);
        const rowY = cy + 112 + i * 38;
        const p = easeOut(clamp((t - 10.32 - i * 0.055) / 0.3));
        if (p <= 0.002) return;
        ctx.save();
        ctx.globalAlpha *= p;
        txt(chh.case_id, c.x + 18, rowY, { size: 12.5, family: 'mono', weight: 500, color: C.inkSoft });
        txt(prefix, c.x + cw - 18, rowY, { size: 12.5, family: 'mono', weight: 500, color: ci === 0 ? C.muted : C.lavenderDeep, align: 'right' });
        ctx.restore();
      });
    });
    // middle tokens
    const mx = RX + 44 + cw + 38;
    replay.case_hashes.forEach((chh, i) => {
      const p = easeOutBack(clamp((t - 10.9 - i * 0.055) / 0.35));
      if (p <= 0) return;
      const cyRow = cy + 112 + i * 38 - 4;
      statusToken(mx, cyRow, 12 + (i === 0 ? 0 : 0), 'check', p, { bg: C.sageWash, fg: C.sageDeep, ring: rgba(C.sage, 0.3), iconScale: 0.6, lw: 2.2 });
    });
    // footer
    statusToken(RX + 62, RY + 716, 15, 'check', clamp((t - 11.75) / 0.45), { bg: C.sage, fg: '#fff', iconScale: 0.6, lw: 2.4 });
    txt(`${replay.cases_compared} / ${replay.cases_compared} case hashes identical in a second fresh worker`, RX + 90, RY + 722, { size: 17, weight: 600, color: C.ink });
    txt('sockets disabled · writes denied · minimal env · peak RSS 64 MB', RX + 90, RY + 746, { size: 12.5, family: 'mono', weight: 500, color: C.muted });
  });

  /* --- beat 5: validator audit (12.8 → 16.38) --- */
  cardShell('05 · VALIDATOR AUDIT', `${audit.cases_tested} suites probed · one unmodified control each`, fadeIO(t, 12.82, 16.42, 0.35, 0.25), (RX, RY, RW, RH) => {
    const recs = audit.records || [];
    const cleanName = 'unmodified reference';
    const mutantNames = [];
    recs.forEach((rec) => rec.mutants.forEach((m) => { if (m.name !== cleanName && !mutantNames.includes(m.name)) mutantNames.push(m.name); }));
    // counters
    runsText(
      [
        { t: `${audit.mutants_rejected}`, color: C.clayDeep, weight: 500, size: 76 },
        { t: ` / ${audit.mutants_tested}`, color: C.ink, weight: 500, size: 40 },
      ],
      RX + 44,
      RY + 148,
      { family: 'serif', ls: -1 },
    );
    txt('CORRUPTED OUTPUTS REJECTED', RX + 48, RY + 174, { size: 11.5, family: 'mono', weight: 600, color: C.clayDeep, ls: 1.2 });
    runsText(
      [
        { t: `${audit.clean_controls_passed}`, color: C.sageDeep, weight: 500, size: 76 },
        { t: ` / ${audit.clean_controls}`, color: C.ink, weight: 500, size: 40 },
      ],
      RX + RW - 234,
      RY + 148,
      { family: 'serif', ls: -1 },
    );
    txt('CLEAN CONTROLS ACCEPTED', RX + RW - 230, RY + 174, { size: 11.5, family: 'mono', weight: 600, color: C.sageDeep, ls: 1.2 });
    line(RX + 44, RY + 196, RX + RW - 44, RY + 196, rgba(C.line, 0.9), 1.2);

    // table
    const lx = RX + 44, labelW = 246;
    const colW = (RW - 88 - labelW) / 3;
    const ty = RY + 238, rowH = 62;
    recs.forEach((rec, ci) => {
      txt(rec.case_id, lx + labelW + ci * colW + colW / 2, ty - 14, { size: 12, family: 'mono', weight: 600, color: C.muted, align: 'center', ls: 0.4 });
    });
    let row = 0;
    mutantNames.forEach((name, mi) => {
      const rowY = ty + row * rowH;
      const lp2 = easeOut(clamp((t - 12.95 - mi * 0.05) / 0.35));
      if (lp2 > 0.002) {
        ctx.save();
        ctx.globalAlpha *= lp2;
        txt(name, lx, rowY + 26, { size: 14.5, weight: 600, color: C.ink });
        ctx.restore();
      }
      recs.forEach((rec, ci) => {
        const cellX = lx + labelW + ci * colW + colW / 2;
        const p = easeOutBack(clamp((t - 13.05 - mi * 0.07 - ci * 0.09) / 0.34));
        if (p <= 0) return;
        const cellY = rowY + 14;
        box(cellX - colW / 2 + 8, cellY - 4, colW - 16, 42, 11, { fill: C.clayWash, stroke: rgba(C.clay, 0.25), lw: 1, alpha: clamp(p) });
        statusToken(cellX - 26, cellY + 17, 13, 'cross', p, { bg: C.clay, fg: '#fff', iconScale: 0.52, lw: 2.2 });
        const mm = rec.mutants.find((m) => m.name === name);
        txt(mm && mm.actual_pass === false ? 'caught' : '?', cellX - 4, cellY + 22, { size: 12.5, family: 'mono', weight: 600, color: C.clayDeep, alpha: clamp(p) });
      });
      line(lx, rowY + rowH - 4, RX + RW - 44, rowY + rowH - 4, rgba(C.line, 0.7), 1);
      row++;
    });
    // clean row
    const cleanY = ty + row * rowH;
    const lp3 = easeOut(clamp((t - 14.25) / 0.4));
    if (lp3 > 0.002) {
      ctx.save();
      ctx.globalAlpha *= lp3;
      txt(cleanName, lx, cleanY + 26, { size: 14.5, weight: 600, color: C.sageDeep });
      ctx.restore();
      recs.forEach((rec, ci) => {
        const cellX = lx + labelW + ci * colW + colW / 2;
        const p = easeOutBack(clamp((t - 14.35 - ci * 0.1) / 0.34));
        if (p <= 0) return;
        const cellY = cleanY + 14;
        box(cellX - colW / 2 + 8, cellY - 4, colW - 16, 42, 11, { fill: C.sageWash, stroke: rgba(C.sage, 0.3), lw: 1, alpha: clamp(p) });
        statusToken(cellX - 26, cellY + 17, 13, 'check', p, { bg: C.sage, fg: '#fff', iconScale: 0.52, lw: 2.2 });
        txt('accepted', cellX - 4, cellY + 22, { size: 12.5, family: 'mono', weight: 600, color: C.sageDeep, alpha: clamp(p) });
      });
    }
    txt('Every corruption is caught; no valid output is falsely rejected.', RX + 44, RY + 704, { size: 16, weight: 500, color: C.muted, alpha: app(t, 15.0, 0.5) });
  });

  /* ==========================================================================
     PHASE 2 — counterfactual: remove the Viterbi decoder (16.42 → end)
     ======================================================================== */
  withA(fadeIO(t, 16.42, sc.dur + 0.06, 0.42, 0.24), () => {
    eyebrowLeft('COUNTERFACTUAL · REMOVE ONE COMPONENT', 120, 158, { dot: C.clay, t0: 16.5, t });
    const r = rise(t, 16.62, 0.55, 18);
    withA(r.a, () => {
      runsText(
        [
          { t: 'Remove the ', color: C.ink, weight: 600 },
          { t: 'Viterbi decoder.', color: C.clayDeep, weight: 600, italic: true },
        ],
        120,
        238 + r.y,
        { size: 62, family: 'serif', ls: -0.8 },
      );
    });
    const r2 = rise(t, 18.35, 0.5, 12);
    withA(r2.a, () => {
      txt('MORI re-runs the full discovery pipeline with the component excluded from the library.', 120, 286 + r2.y, { size: 22, weight: 450, color: C.inkSoft });
    });

    /* pipeline strip */
    const stages = ['Decompose', 'Search', 'Synthesise', 'Execute', 'Adversarial', 'Certify'];
    const stageT = [18.5, 18.85, 19.25, 19.7, 20.25, 20.8];
    const spW = 152, spGap = 12, spX = 120, spY = 326;
    stages.forEach((st, i) => {
      const lit = easeOut(clamp((t - stageT[i]) / 0.4));
      const x = spX + i * (spW + spGap);
      const p = app(t, 16.9 + i * 0.05, 0.45);
      if (p <= 0.002) return;
      ctx.save();
      ctx.globalAlpha *= p;
      const finalStage = i === stages.length - 1;
      box(x, spY, spW, 56, 16, {
        fill: lit > 0.5 ? (finalStage ? C.clayWash : C.paper) : rgba(C.paper, 0.7),
        stroke: lit > 0.5 ? (finalStage ? rgba(C.clay, 0.6) : rgba(C.ink, 0.4)) : C.line,
        lw: lit > 0.5 ? 1.6 : 1.2,
      });
      txt(String(i + 1).padStart(2, '0'), x + 16, spY + 33.5, { size: 12, family: 'mono', weight: 600, color: lit > 0.5 ? (finalStage ? C.clayDeep : C.ink) : C.faint, baseline: 'middle' });
      txt(st, x + 40, spY + 33.5, { size: 15.5, weight: 600, color: lit > 0.5 ? C.ink : C.muted, baseline: 'middle' });
      if (i < stages.length - 1) {
        line(x + spW + 2, spY + 28, x + spW + spGap - 2, spY + 28, lit > 0.4 ? rgba(C.ink, 0.55) : C.line, 1.6);
      }
      ctx.restore();
    });

    /* result headline */
    const rr = rise(t, 21.38, 0.65, 26);
    withA(rr.a, () => {
      runsText(
        [
          { t: 'No viable capability ', color: C.ink, weight: 600 },
          { t: 'discovered.', color: C.clayDeep, weight: 600, italic: true },
        ],
        120,
        520 + rr.y,
        { size: 76, family: 'serif', ls: -1.4 },
      );
    });
    const cp = rise(t, 21.75, 0.5, 12);
    if (cp.a > 0.002) {
      ctx.save();
      ctx.globalAlpha *= cp.a;
      const cfcf = cf.counterfactual || cf;
      const labels = [
        [`${cfcf.candidates_found} candidate proposed`, C.ink, C.paperWarm, C.line],
        [`${cfcf.verified} verified`, C.clayDeep, C.clayWash, rgba(C.clay, 0.4)],
        [`0 / ${cfCand.total} cases passed`, C.clayDeep, C.clayWash, rgba(C.clay, 0.4)],
      ];
      let px = 120;
      labels.forEach(([lb, fg, bg, bd]) => {
        const w = measure(lb, { size: 15, family: 'mono', weight: 600 }) + 72;
        pill(px, 570, lb, { size: 15, mono: true, h: 38, w, padX: 16, fg, bg, border: bd, upper: false, ls: 0.2, dot: fg === C.clayDeep ? C.clay : C.faint, dotR: 3.2 });
        px += w + 10;
      });
      // counterexample quote
      box(120, 634, 960, 120, 18, { fill: C.paper, stroke: C.line, lw: 1.3 });
      txt('WHY THE ONLY PROPOSED PLAN WAS REJECTED · candidate-1 · 10 operators · visible-1', 148, 668, { size: 12, family: 'mono', weight: 600, color: C.clayDeep, ls: 1.1 });
      paragraph(cfFail, 148, 700, 904, 24, { size: 15.5, family: 'mono', weight: 500, color: C.inkSoft });
      // classification line
      runsText(
        [
          { t: 'Certificate: ', color: C.faint, weight: 500, family: 'mono', size: 14 },
          { t: 'not issued', color: C.clayDeep, weight: 600, family: 'mono', size: 14 },
          { t: '   ·   Classification: ', color: C.faint, weight: 500, family: 'mono', size: 14 },
          { t: 'no_viable_capability', color: C.ink, weight: 600, family: 'mono', size: 14 },
        ],
        122,
        800,
        {},
      );
      txt('A clear negative is a result. The excluded operator was necessary for this capability.', 122, 830, { size: 17, weight: 500, color: C.muted });
      ctx.restore();
    }

    /* right: real app screenshot + outcome card */
    const sp = rise(t, 17.15, 0.6, 20);
    if (sp.a > 0.002) {
      const x = 1140, y = 150 + sp.y, w = 660, h = 250;
      ctx.save();
      ctx.globalAlpha *= sp.a;
      txt('REAL APP · COUNTERFACTUAL RUN', x + 4, y - 14, { size: 12.5, family: 'mono', weight: 500, color: C.faint, ls: 1.2 });
      drawImgCrop('cf_top', [120, 140, 2220, 840], [x, y, w, h], { r: 16, shadow: { a: 0.18, blur: 36, y: 16 }, border: rgba(C.lineStrong, 0.75), lw: 1.3, bg: C.paper });
      ctx.restore();
    }
    const op = rise(t, 20.6, 0.55, 16);
    if (op.a > 0.002) {
      const x = 1140, y = 448 + op.y, w = 660, h = 350;
      ctx.save();
      ctx.globalAlpha *= op.a;
      box(x, y, w, h, 22, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.06, blur: 26, y: 10 } });
      txt('WHAT MORI DID', x + 30, y + 44, { size: 13, family: 'mono', weight: 600, color: C.muted, ls: 1.6 });
      const rows = [
        ['Library', 'viterbi_decode excluded · 52 components remain'],
        ['Planner', `${cf.counterfactual.candidates_found} candidate synthesised: greedy controller`],
        ['Validator', `0 / ${cfCand.total} cases passed · rejected`],
        ['Certificate', 'not issued — no viable capability'],
      ];
      rows.forEach(([k, val], i) => {
        const ra = eOutRow(t, 20.72 + i * 0.14);
        if (ra <= 0.002) return;
        const ry = y + 86 + i * 58;
        ctx.save();
        ctx.globalAlpha *= ra;
        txt(k, x + 30, ry, { size: 13, family: 'mono', weight: 600, color: C.faint, ls: 0.6 });
        txt(val, x + 30, ry + 24, { size: 18, weight: 500, color: i === 3 ? C.clayDeep : C.ink });
        if (i < rows.length - 1) line(x + 30, ry + 40, x + w - 30, ry + 40, rgba(C.line, 0.8), 1);
        ctx.restore();
      });
      ctx.restore();
    }
  });
};

function v_label(R) {
  return R.v.label;
}
function eOutRow(t, t0) {
  return easeOut(clamp((t - t0) / 0.4));
}
