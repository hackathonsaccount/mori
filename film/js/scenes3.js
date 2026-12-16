/* ============================================================================
   Scenes 6–8: four goals, benchmark, close
   ========================================================================== */

/* ============================================================================
   SCENE 6 — FOUR GOALS (FEATURES LATENT; SENSORS + AUDIT COMPOSED)
   ========================================================================== */

SCENE_FN.fourgoals = function (t, sc, dur) {
  const F = FACTS.runs.features;
  const S = FACTS.runs.sensors;
  const A = FACTS.runs.audit;
  const fNode = F.v.nodes.find((n) => n.is_latent);
  const fMetric = F.rej.first_failure.metrics;
  const fGoal = FACTS.goals.find((g) => g.id === 'features');

  /* ==========================================================================
     PHASE A — second latent capability (0.25 → 7.08)
     ======================================================================== */
  withA(fadeIO(t, 0.25, 7.1, 0.5, 0.34), () => {
    eyebrowLeft('GOAL 02 · FEATURES · LATENT', 120, 158, { dot: C.sage, t0: 0.4, t });
    const r = rise(t, 0.55, 0.55, 18);
    withA(r.a, () => {
      runsText(
        [
          { t: 'The same engine finds a ', color: C.ink, weight: 600 },
          { t: 'second latent capability.', color: C.sageDeep, weight: 600, italic: true },
        ],
        120,
        234 + r.y,
        { size: 52, family: 'serif', ls: -0.8 },
      );
    });
    const r2 = rise(t, 2.25, 0.55, 12);
    withA(r2.a, () => {
      txt(fGoal.question, 122, 284 + r2.y, { size: 24, weight: 500, family: 'serif', italic: true, color: C.inkSoft });
    });

    /* left: plan + latent callout */
    const lp = rise(t, 0.9, 0.55, 20);
    if (lp.a > 0.002) {
      const x = 120, y = 326 + lp.y, w = 990, h = 424;
      ctx.save();
      ctx.globalAlpha *= lp.a;
      box(x, y, w, h, 24, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.07, blur: 28, y: 12 } });
      txt('SYNTHESISED PLAN · VERIFIED', x + 32, y + 46, { size: 13, family: 'mono', weight: 600, color: C.sageDeep, ls: 1.8 });
      pill(x + w - 32 - 274, y + 24, `${F.v.node_count} operators · uses a latent role`, { size: 13, mono: true, h: 32, w: 274, padX: 16, fg: C.sageDeep, bg: C.sageWash, border: rgba(C.sage, 0.4), upper: false, ls: 0.2 });
      const hl = chipHighlight(F.v.sequence, 'knapsack_cargo_planner', { fill: C.sageWash, stroke: rgba(C.sage, 0.8), color: C.sageDeep, lw: 1.6 });
      drawPlanChips(F.v.sequence, x + 32, y + 86, w - 64, {
        size: 13.5, h: 32, t, stagger: 1.0,
        decorate: (op, i) => {
          const base = hl[i];
          if (base) return base;
          return {};
        },
      });
      const ap = app(t, 3.95, 0.55);
      if (ap > 0.002) {
        ctx.save();
        ctx.globalAlpha *= ap;
        const by = y + 240;
        box(x + 32, by, w - 64, 156, 16, { fill: C.sageWash, stroke: rgba(C.sage, 0.42), lw: 1.4 });
        statusToken(x + 62, by + 36, 13, 'check', 1, { bg: C.sage, fg: '#fff', iconScale: 0.6, lw: 2.2 });
        runsText(
          [
            { t: `n4 · ${fNode ? fNode.title : 'Cargo Load Planner'} `, color: C.ink, weight: 600 },
            { t: 'as additive budget selector', color: C.sageDeep, weight: 600, italic: true },
          ],
          x + 88,
          by + 43,
          { size: 25, family: 'serif', ls: -0.2 },
        );
        paragraph(fNode ? fNode.summary : '', x + 54, by + 74, w - 110, 23, { size: 16.5, weight: 450, color: C.inkSoft });
        runsText(
          [
            { t: 'guarantee  ', color: C.sageDeep, weight: 600, family: 'mono', size: 13, ls: 0.8 },
            { t: fNode ? fNode.guarantee : '', color: C.muted, weight: 500, family: 'mono', size: 13 },
          ],
          x + 54,
          by + 132,
          {},
        );
        ctx.restore();
      }
      ctx.restore();
    }

    /* right: 10/10 + greedy vs exact */
    const rp = rise(t, 1.6, 0.55, 20);
    if (rp.a > 0.002) {
      const x = 1140, y = 326 + rp.y, w = 660, h = 424;
      ctx.save();
      ctx.globalAlpha *= rp.a;
      box(x, y, w, h, 24, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.07, blur: 28, y: 12 } });
      txt('INDEPENDENT VALIDATION', x + 32, y + 46, { size: 13, family: 'mono', weight: 600, color: C.sageDeep, ls: 1.8 });
      pill(x + w - 32 - 120, y + 24, 'LATENT', { size: 13, mono: true, ls: 1.6, fg: C.lavenderDeep, bg: C.lavenderWash, border: rgba(C.lavender, 0.45), h: 34, w: 120, padX: 16, dot: C.lavender, dotR: 3.2 });
      runsText(
        [
          { t: String(F.v.passed), color: C.sageDeep, weight: 500, size: 58 },
          { t: ` / ${F.v.total}`, color: C.ink, weight: 500, size: 34 },
        ],
        x + 32,
        y + 112,
        { family: 'serif', ls: -1 },
      );
      txt('CASES PASSED', x + 34, y + 136, { size: 12, family: 'mono', weight: 600, color: C.muted, ls: 1.4 });
      const defs = [['visible', 'visible'], ['holdout', 'held-out'], ['adversarial', 'adversarial']];
      defs.forEach(([key, label], i) => {
        const s = F.v.suites[key];
        const pp = easeOut(clamp((t - 2.0 - i * 0.1) / 0.4));
        if (pp <= 0.002) return;
        pill(x + 32 + i * 142, y + 150 + (1 - pp) * 5, `${label} ${s.passed}/${s.total}`, { size: 12.5, mono: true, h: 30, w: 134, padX: 11, fg: C.sageDeep, bg: C.sageWash, border: rgba(C.sage, 0.35), upper: false, alpha: pp, ls: 0.1, dot: C.sage, dotR: 3 });
      });
      line(x + 32, y + 196, x + w - 32, y + 196, C.line, 1.3);

      /* greedy vs exact bars (visible-1) */
      const barA = app(t, 3.5, 0.5);
      if (barA > 0.002 && fMetric) {
        ctx.save();
        ctx.globalAlpha *= barA;
        txt('VISIBLE-1 · INFORMATION GAIN', x + 32, y + 224, { size: 11.5, family: 'mono', weight: 600, color: C.faint, ls: 1.2 });
        const bx = x + 180, bw = 330;
        const grow = easeOut(clamp((t - 3.6) / 0.8));
        // greedy
        const maxV = fMetric.optimum_gain;
        txt('greedy panel', x + 32, y + 262, { size: 14, family: 'mono', weight: 500, color: C.muted });
        box(bx, y + 247, bw, 22, 11, { fill: C.paperWarm, stroke: null });
        box(bx, y + 247, bw * (fMetric.total_gain / maxV) * grow, 22, 11, { fill: rgba(C.clay, 0.75) });
        txt(String(fMetric.total_gain), x + w - 32, y + 263, { size: 16, family: 'mono', weight: 600, color: C.clayDeep, align: 'right' });
        // exact
        txt('exact optimum', x + 32, y + 300, { size: 14, family: 'mono', weight: 500, color: C.muted });
        box(bx, y + 285, bw, 22, 11, { fill: C.paperWarm, stroke: null });
        box(bx, y + 285, bw * grow, 22, 11, { fill: rgba(C.sage, 0.8) });
        txt(String(fMetric.optimum_gain), x + w - 32, y + 301, { size: 16, family: 'mono', weight: 600, color: C.sageDeep, align: 'right' });
        txt(`feasible at $${fMetric.total_cost_usd} of $${fMetric.budget_usd} budget · short by ${fMetric.gain_gap} gain`, x + 32, y + 338, { size: 13.5, family: 'mono', weight: 500, color: C.muted });
        ctx.restore();
      }
      line(x + 32, y + 354, x + w - 32, y + 354, C.line, 1.3, { alpha: app(t, 4.2, 0.4) });
      withA(app(t, 4.3, 0.5), () => {
        txt(`${F.audit.mutants_rejected}/${F.audit.mutants_tested} mutants caught  ·  ${F.abl.components_tested}/${F.abl.components_tested} components essential`, x + 32, y + 388, { size: 14, family: 'mono', weight: 500, color: C.inkSoft });
      });
      ctx.restore();
    }

    /* bottom certificate banner */
    const bp = rise(t, 4.9, 0.55, 14);
    if (bp.a > 0.002) {
      const x = 120, y = 786 + bp.y, w = 1680, h = 112;
      ctx.save();
      ctx.globalAlpha *= bp.a;
      box(x, y, w, h, 22, { fill: C.sageWash, stroke: rgba(C.sage, 0.45), lw: 1.5 });
      statusToken(x + 50, y + h / 2, 19, 'check', clamp((t - 5.0) / 0.45), { bg: C.sageDeep, fg: '#fff', iconScale: 0.58, lw: 2.8 });
      runsText(
        [
          { t: 'Necessity certificate ', color: C.ink, weight: 600 },
          { t: 'issued.', color: C.sageDeep, weight: 600, italic: true },
        ],
        x + 84,
        y + 52,
        { size: 27, family: 'serif', ls: -0.2 },
      );
      txt('exact selection via the cargo planner’s knapsack solver', x + 84, y + 80, { size: 13.5, family: 'mono', weight: 500, color: C.muted });
      const items = [
        [`${F.v.passed} / ${F.v.total}`, 'CASES PASSED'],
        [`${F.cert.checks.length} / ${F.cert.checks.length}`, 'CERTIFICATE CHECKS'],
        [`${F.abl.components_tested} / ${F.abl.components_tested}`, 'ESSENTIAL'],
        [`${F.audit.mutants_rejected} / ${F.audit.mutants_tested}`, 'MUTANTS REJECTED'],
      ];
      items.forEach((it, i) => {
        const ix = x + 690 + i * 248;
        if (i > 0) line(ix - 26, y + 26, ix - 26, y + h - 26, rgba(C.sage, 0.35), 1.3);
        txt(it[0], ix, y + 58, { size: 32, weight: 500, family: 'serif', color: C.sageDeep, ls: -0.5 });
        txt(it[1], ix, y + 82, { size: 11.5, family: 'mono', weight: 600, color: C.muted, ls: 1.1 });
      });
      ctx.restore();
    }
  });

  /* ==========================================================================
     PHASE B — composed goals: sensors & audit (7.1 → end)
     ======================================================================== */
  withA(fadeIO(t, 7.1, sc.dur + 0.06, 0.42, 0.24), () => {
    eyebrowLeft('GOALS 03 & 04 · COMPOSED', 120, 158, { dot: C.blue, t0: 7.18, t });
    const r = rise(t, 7.3, 0.55, 18);
    withA(r.a, () => {
      runsText(
        [
          { t: 'Not every capability is latent. ', color: C.ink, weight: 600 },
          { t: 'Some are simply composed.', color: C.blueDeep, weight: 600, italic: true },
        ],
        120,
        234 + r.y,
        { size: 52, family: 'serif', ls: -0.8 },
      );
    });
    const rSub = rise(t, 8.3, 0.55, 10);
    withA(rSub.a, () => {
      txt('When advertised contracts already suffice, MORI says so — and claims nothing more.', 122, 282 + rSub.y, { size: 22, weight: 450, color: C.inkSoft });
    });

    const cards = [
      { g: 'sensors', R: S, x: 120, t0: 7.45, accent: C.blue, deep: C.blueDeep, wash: C.blueWash, soft: C.blueSoft, label: 'GOAL 03 · SENSORS' },
      { g: 'audit', R: A, x: 985, t0: 11.92, accent: C.clay, deep: C.clayDeep, wash: C.clayWash, soft: C.claySoft, label: 'GOAL 04 · AUDIT' },
    ];
    cards.forEach(({ R, x, t0, accent, deep, wash, label }) => {
      const cp = rise(t, t0, 0.6, 22);
      if (cp.a <= 0.002) return;
      const y = 322 + cp.y, w = 815, h = 512;
      const goal = R.goal;
      ctx.save();
      ctx.globalAlpha *= cp.a;
      box(x, y, w, h, 26, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.08, blur: 30, y: 14 } });

      pill(x + 32, y + 28, label, { size: 12.5, mono: true, h: 32, padX: 13, ls: 1.4, fg: deep, bg: wash, border: rgba(accent, 0.32), dot: accent, dotR: 3 });
      pill(x + w - 32 - 142, y + 28, 'COMPOSED', { size: 12.5, mono: true, h: 32, w: 142, padX: 15, ls: 1.5, fg: C.sageDeep, bg: C.sageWash, border: rgba(C.sage, 0.4), dot: C.sage, dotR: 3 });
      txt(goal.short_title, x + 32, y + 106, { size: 35, weight: 600, family: 'serif', color: C.ink, ls: -0.4 });
      paragraph(goal.question, x + 32, y + 144, w - 64, 25, { size: 17.5, weight: 500, family: 'serif', italic: true, color: C.inkSoft });
      txt(`SYNTHESISED PLAN · ${R.v.node_count} OPERATORS · ADVERTISED CONTRACTS ONLY`, x + 32, y + 194, { size: 11.5, family: 'mono', weight: 600, color: C.faint, ls: 1.1 });
      const flow = drawPlanChips(R.v.sequence, x + 32, y + 208, w - 64, {
        size: 12.5, padX: 9, h: 29, t, stagger: t0 + 0.25, gapX: 6, gapY: 7,
      });
      const divY = Math.max(y + 330, flow.endY + 18);
      line(x + 32, divY, x + w - 32, divY, C.line, 1.3);

      // stats
      const sy = divY + 26;
      const pNum = easeOut(clamp((t - t0 - 0.35) / 0.5));
      runsText(
        [
          { t: String(Math.round(R.v.passed * pNum)), color: C.sageDeep, weight: 500, size: 54 },
          { t: ` / ${R.v.total}`, color: C.ink, weight: 500, size: 31 },
        ],
        x + 32,
        sy + 46,
        { family: 'serif', ls: -1 },
      );
      txt('CASES PASSED', x + 34, sy + 68, { size: 11.5, family: 'mono', weight: 600, color: C.muted, ls: 1.3 });
      const defs = [['visible', 'visible'], ['holdout', 'held-out'], ['adversarial', 'adversarial']];
      defs.forEach(([key, lb], i) => {
        const s = R.v.suites[key];
        pill(x + 232 + i * 178, sy + 8, `${lb} ${s.passed}/${s.total}`, { size: 12.5, mono: true, h: 30, w: 166, padX: 11, fg: C.sageDeep, bg: C.paperWarm, border: C.line, upper: false, ls: 0.1, dot: C.sage, dotR: 2.8, alpha: easeOut(clamp((t - t0 - 0.45 - i * 0.08) / 0.35)) });
      });
      txt(`${R.v.node_count} operators · ${R.abl.components_tested}/${R.abl.components_tested} essential under ablation`, x + 232, sy + 68, { size: 13, family: 'mono', weight: 500, color: C.muted });
      txt(`validator: ${R.audit.mutants_rejected}/${R.audit.mutants_tested} mutants rejected · ${R.audit.clean_controls_passed}/${R.audit.clean_controls} clean controls accepted`, x + 232, sy + 90, { size: 13, family: 'mono', weight: 500, color: C.muted });

      // footer: surface-only verified
      const fA = app(t, t0 + 0.65, 0.45);
      if (fA > 0.002) {
        withA(fA, () => {
          statusToken(x + 46, y + h - 36, 11, 'check', 1, { bg: C.sageWash, fg: C.sageDeep, ring: rgba(C.sage, 0.35), iconScale: 0.6, lw: 2.2 });
          txt('surface-only planner finds a verified plan — no latent role needed', x + 68, y + h - 30, { size: 14.5, weight: 500, color: C.inkSoft });
        });
      }
      ctx.restore();
    });

    /* bottom line */
    const tStamp = 13.35;
    const a = app(t, tStamp, 0.55);
    if (a > 0.002) {
      const ry = rise(t, tStamp, 0.55, 10);
      withA(a, () => {
        runsText(
          [
            { t: 'MORI calls it ', color: C.ink, weight: 500, italic: true },
            { t: 'composed', color: C.sageDeep, weight: 600, italic: true },
            { t: ', not latent.', color: C.ink, weight: 500, italic: true },
          ],
          960,
          896 + ry.y,
          { size: 37, family: 'serif', align: 'center', ls: -0.3 },
        );
        const up = easeInOut(clamp((t - tStamp - 0.35) / 0.55));
        if (up > 0) line(960 - 140 * up, 914, 960 + 140 * up, 914, rgba(C.sage, 0.45), 2);
      });
    }
    // four-goal classification strip at very bottom
    const sgA = app(t, 12.6, 0.5);
    if (sgA > 0.002) {
      withA(sgA, () => {
        const items = [
          ['ENERGY', 'latent', C.lavender, C.lavenderWash, C.lavenderDeep],
          ['FEATURES', 'latent', C.lavender, C.lavenderWash, C.lavenderDeep],
          ['SENSORS', 'composed', C.sage, C.sageWash, C.sageDeep],
          ['AUDIT', 'composed', C.sage, C.sageWash, C.sageDeep],
        ];
        const totalW = 4 * 250 + 3 * 12;
        items.forEach(([g, cls, dot, bg, fg], i) => {
          const x = 960 - totalW / 2 + i * 262;
          const pp = easeOut(clamp((t - 12.65 - i * 0.06) / 0.35));
          pill(x, 946, `${g}  ${cls}`, { size: 12.5, mono: true, h: 34, w: 250, padX: 16, fg, bg, border: rgba(dot, 0.35), ls: 1.2, dot, dotR: 3, upper: false, alpha: pp });
        });
      });
    }
  });
};

/* ============================================================================
   SCENE 7 — BENCHMARK
   ========================================================================== */

SCENE_FN.benchmark = function (t, sc, dur) {
  const B = FACTS.bench;
  const agg = FACTS.agg;
  const rows = FACTS.rows;
  const goalOrder = ['energy', 'features', 'sensors', 'audit'];
  const goalMeta = (id) => GOAL_META[id];
  const caseSum = { visible: 0, holdout: 0, adversarial: 0 };
  B.goals.forEach((g) => {
    Object.keys(caseSum).forEach((k) => { caseSum[k] += (g.suite_counts && g.suite_counts[k]) || 0; });
  });
  const totalCases = caseSum.visible + caseSum.holdout + caseSum.adversarial;
  const runnerWall = Number(B.runner_wall_s || 0).toFixed(1);

  /* ==========================================================================
     PHASE A — protocol (0.25 → 8.12)
     ======================================================================== */
  withA(fadeIO(t, 0.25, 8.14, 0.5, 0.34), () => {
    eyebrowLeft('BENCHMARK · SAME VALIDATORS FOR EVERY METHOD', 120, 158, { dot: C.ink, t0: 0.4, t });
    const r = rise(t, 0.55, 0.55, 18);
    withA(r.a, () => {
      runsText(
        [
          { t: 'Then we ', color: C.ink, weight: 600 },
          { t: 'measure it.', color: C.ink, weight: 600, italic: true },
        ],
        120,
        238 + r.y,
        { size: 64, family: 'serif', ls: -1 },
      );
    });
    withA(app(t, 1.1, 0.5), () => {
      pill(1800 - 286, 204, `${runnerWall} s runner wall · offline`, { size: 13, mono: true, h: 36, w: 286, padX: 16, fg: C.muted, bg: rgba(C.paper, 0.7), border: C.line, upper: false, ls: 0.2, dot: C.sage, dotR: 3 });
    });

    /* row 1: goal cards */
    const gw = (1680 - 3 * 16) / 4, gh = 164, gy = 300;
    B.goals.forEach((g, i) => {
      const p = rise(t, 1.75 + i * 0.12, 0.55, 18);
      if (p.a <= 0.002) return;
      const m = goalMeta(g.id);
      const x = 120 + i * (gw + 16), y = gy + p.y;
      const cases = g.suite_counts.visible + g.suite_counts.holdout + g.suite_counts.adversarial;
      ctx.save();
      ctx.globalAlpha *= p.a;
      box(x, y, gw, gh, 20, { fill: C.paper, stroke: C.line, lw: 1.4, shadow: { a: 0.06, blur: 24, y: 10 } });
      pill(x + 22, y + 18, m.label.toUpperCase(), { size: 11.5, mono: true, h: 28, padX: 11, ls: 1.4, fg: m.deep, bg: m.wash, border: rgba(m.accent, 0.32), dot: m.accent, dotR: 2.8 });
      txt(`${cases} cases`, x + gw - 22, y + 37, { size: 13, family: 'mono', weight: 600, color: C.ink, align: 'right' });
      txt(g.short_title, x + 22, y + 94, { size: 25, weight: 600, family: 'serif', color: C.ink, ls: -0.3 });
      txt(`${g.suite_counts.visible} visible · ${g.suite_counts.holdout} held-out · ${g.suite_counts.adversarial} adversarial`, x + 22, y + 130, { size: 13, family: 'mono', weight: 500, color: C.muted });
      ctx.restore();
    });

    /* row 2: method tiles */
    const methods = [
      { id: 'mori', kind: 'proposed', desc: 'Best-first typed search over surface + latent roles, isolated validation, necessity certificate.', col: C.lavenderDeep, bg: C.lavenderWash, bd: rgba(C.lavender, 0.45) },
      { id: 'manual_predefined', kind: 'reference', desc: 'Hand-authored valid plan per goal — an expert upper bound that encodes the answer.', col: C.goldDeep, bg: C.goldWash, bd: rgba(C.gold, 0.45) },
      { id: 'surface_graph_search', kind: 'baseline', desc: 'MORI’s planner with latent roles disabled — advertised contracts only.', col: C.muted, bg: C.paperWarm, bd: C.line },
      { id: 'workflow_orchestration', kind: 'baseline', desc: 'Greedy keyword and type chaining of advertised tools, with no backtracking.', col: C.muted, bg: C.paperWarm, bd: C.line },
      { id: 'llm_tool_selection', kind: 'baseline', desc: 'Local qwen3.5:4b picks an operator sequence from the catalogue in three attempts.', col: C.muted, bg: C.paperWarm, bd: C.line, notRun: true },
      { id: 'coding_agent', kind: 'baseline', desc: 'Local qwen3.5:4b writes a standalone solve() function in Python, two attempts.', col: C.muted, bg: C.paperWarm, bd: C.line, notRun: true },
    ];
    const mw = (1680 - 5 * 12) / 6, mh = 176, my = 500;
    const availById = {};
    B.methods.forEach((m) => {
      const a = B.aggregate.find((x) => x.method === m.id);
      availById[m.id] = a ? a.available : false;
    });
    methods.forEach((m, i) => {
      const p = rise(t, 4.45 + i * 0.08, 0.5, 16);
      if (p.a <= 0.002) return;
      const x = 120 + i * (mw + 12), y = my + p.y;
      const info = B.methods.find((mm) => mm.id === m.id) || {};
      const notRun = m.notRun || availById[m.id] === false;
      ctx.save();
      ctx.globalAlpha *= p.a * (notRun ? 0.62 : 1);
      box(x, y, mw, mh, 18, { fill: notRun ? rgba(C.paper, 0.55) : C.paper, stroke: notRun ? C.lineStrong : C.line, lw: 1.3, dash: notRun ? [5, 5] : null });
      txt(m.kind.toUpperCase(), x + 20, y + 34, { size: 10.5, family: 'mono', weight: 600, color: m.col, ls: 1.3 });
      if (notRun) {
        circle(x + mw - 26, y + 30, 4, { fill: C.clay });
        txt('not run', x + mw - 38, y + 34, { size: 10.5, family: 'mono', weight: 600, color: C.clayDeep, align: 'right' });
      }
      txt(info.name || m.id, x + 20, y + 70, { size: 21, weight: 600, family: 'sans', color: C.ink });
      paragraph(m.desc, x + 20, y + 98, mw - 40, 19, { size: 13.5, weight: 450, color: C.muted });
      ctx.restore();
    });

    /* row 3: methodology strip */
    const facts = [
      { title: 'Same hidden suites', body: `${totalCases} cases: ${caseSum.visible} visible · ${caseSum.holdout} held-out · ${caseSum.adversarial} adversarial. Expected values are never shown to any method.` },
      { title: 'Same verification rule', body: 'A plan is verified only if it executes in isolation and every check passes on every visible, held-out and adversarial case.' },
      { title: 'Same independent validators', body: 'Each goal has its own oracle and checks. MORI runs declarative plans only — never generated code.' },
    ];
    const fw = (1680 - 40) / 3, fh = 176, fy = 712;
    facts.forEach((f, i) => {
      const p = rise(t, 5.55 + i * 0.14, 0.55, 16);
      if (p.a <= 0.002) return;
      const x = 120 + i * (fw + 20), y = fy + p.y;
      const hl = i === 2 ? pulseAt(t, vt(sc, 'independent validators') + 0.2, 0.45) : 0;
      ctx.save();
      ctx.globalAlpha *= p.a;
      box(x, y, fw, fh, 20, { fill: mix(C.paper, C.lavenderWash, 0.5 * hl), stroke: hl > 0.05 ? mix(C.line, C.lavender, hl * 0.8) : C.line, lw: 1.4 });
      txt(String(i + 1).padStart(2, '0'), x + 24, y + 40, { size: 13, family: 'mono', weight: 600, color: C.lavenderDeep, ls: 1 });
      txt(f.title, x + 54, y + 41, { size: 22, weight: 600, family: 'serif', color: C.ink, ls: -0.2 });
      paragraph(f.body, x + 24, y + 80, fw - 48, 23, { size: 15.5, weight: 450, color: C.muted });
      ctx.restore();
    });
  });

  /* ==========================================================================
     PHASE B — the results table (8.05 → end)
     ======================================================================== */
  withA(fadeIO(t, 8.05, sc.dur + 0.06, 0.42, 0.24), () => {
    eyebrowLeft('RESULTS · VERIFIED ON ALL SUITES', 120, 142, { dot: C.ink, t0: 8.1, t });
    const hr = rise(t, 8.18, 0.55, 16);
    withA(hr.a, () => {
      runsText(
        [
          { t: 'One table. ', color: C.ink, weight: 600 },
          { t: 'Every method judged the same way.', color: C.ink, weight: 600, italic: true },
        ],
        120,
        200 + hr.y,
        { size: 46, family: 'serif', ls: -0.6 },
      );
    });

    /* columns */
    const colMethod = 156;
    const colGoal = [486, 730, 974, 1218];
    const colSum = 1490;
    // table header
    const hA = app(t, 8.2, 0.5);
    if (hA > 0.002) {
      withA(hA, () => {
        txt('METHOD', colMethod, 250, { size: 11.5, family: 'mono', weight: 600, color: C.faint, ls: 1.4 });
        goalOrder.forEach((gid, i) => {
          const m = goalMeta(gid);
          circle(colGoal[i] + 5, 246, 3.4, { fill: m.accent });
          txt(m.label.toUpperCase(), colGoal[i] + 17, 250, { size: 11.5, family: 'mono', weight: 600, color: C.faint, ls: 1.4 });
        });
        txt('GOALS VERIFIED', colSum, 250, { size: 11.5, family: 'mono', weight: 600, color: C.faint, ls: 1.4 });
        line(140, 262, 1800, 262, C.line, 1.3);
      });
    }

    const rowDefs = [
      { id: 'mori', name: 'MORI', sub: 'latent-aware typed planner + certificate', t0: 8.27, cellT: [8.55, 8.9, 10.7, 10.92], countT: 11.22 },
      { id: 'manual_predefined', name: 'Manual composition', sub: 'hand-authored · upper bound, not discovery', t0: 16.37, cellT: [16.5, 16.62, 18.1, 18.22], countT: 18.8 },
      { id: 'surface_graph_search', name: 'Surface graph search', sub: 'MORI planner, latent roles hidden', t0: 11.88, cellT: [12.02, 12.32, 13.15, 13.4], countT: 13.82 },
      { id: 'workflow_orchestration', name: 'Workflow orchestration', sub: 'greedy keyword + type chaining', t0: 14.38, cellT: [14.52, 14.72, 14.98, 15.68], countT: 15.98 },
      { id: 'llm_tool_selection', name: 'LLM tool selection', sub: 'local qwen3.5:4b · 3 attempts', t0: 23.68, unavailable: true, unavailT: 26.02 },
      { id: 'coding_agent', name: 'Coding agent', sub: 'local qwen3.5:4b · standalone solve()', t0: 24.58, unavailable: true, unavailT: 26.68 },
    ];

    const rowH = 86, rowGap = 2;
    const tableTop = 274;
    rowDefs.forEach((rd, ri) => {
      const y = tableTop + ri * rowH;
      const activeP = easeOut(clamp((t - rd.t0) / 0.42));
      const a = 0.34 + 0.66 * activeP;
      const info = B.methods.find((m) => m.id === rd.id) || {};
      const aggRow = agg[rd.id] || {};
      const isMori = rd.id === 'mori';
      const isManual = rd.id === 'manual_predefined';
      const isUn = !!rd.unavailable || aggRow.available === false;

      // row highlight card once active
      if (activeP > 0.002) {
        ctx.save();
        ctx.globalAlpha *= activeP;
        let fill = C.paper, stroke = C.line, lw = 1.2, dash = null, shadow = { a: 0.05, blur: 18, y: 6 };
        if (isMori) { fill = C.paper; stroke = rgba(C.lavender, 0.55); lw = 1.6; shadow = { a: 0.09, blur: 28, y: 12 }; }
        else if (isManual) { fill = C.goldWash; stroke = rgba(C.gold, 0.5); dash = [6, 6]; shadow = null; }
        else if (isUn) { fill = rgba(C.paper, 0.42); stroke = C.lineStrong; dash = [5, 6]; shadow = null; }
        box(136, y, 1664, rowH - 8, 16, { fill, stroke, lw, dash, shadow });
        ctx.restore();
      }

      ctx.save();
      ctx.globalAlpha *= a;
      // method name
      runsText(
        [
          { t: rd.name, color: C.ink, weight: 600, size: 21 },
        ],
        colMethod,
        y + 34,
        {},
      );
      txt(rd.sub, colMethod, y + 56, { size: 12.5, weight: 450, color: isUn && activeP > 0.5 ? C.faint : C.muted });

      if (!isUn) {
        // goal cells
        goalOrder.forEach((gid, ci) => {
          const row = rows[`${rd.id}|${gid}`];
          if (!row) return;
          const ct = rd.cellT[ci];
          const cp = easeOutBack(clamp((t - ct) / 0.42));
          if (cp <= 0 && activeP <= 0.05) return;
          const cx = colGoal[ci], ccy = y + 34;
          if (cp > 0) {
            const pp = easeOut(clamp((t - ct) / 0.35));
            ctx.save();
            ctx.globalAlpha *= pp;
            let kind = row.verified ? 'check' : 'cross';
            let bg = row.verified ? C.sageWash : C.clayWash;
            let fg = row.verified ? C.sageDeep : C.clayDeep;
            statusToken(cx + 11, ccy, 11, kind, clamp(cp, 0, 1), { bg, fg, iconScale: 0.58, lw: 2.2 });
            let line1, line2, c1 = C.ink;
            if (row.verified) {
              if (isMori && row.classification) {
                line1 = row.classification;
                c1 = row.classification === 'latent' ? C.lavenderDeep : C.sageDeep;
              } else if (isManual) {
                line1 = 'verified';
                c1 = C.inkSoft;
              } else {
                line1 = 'verified';
                c1 = C.inkSoft;
              }
              line2 = `${row.tests_passed} / ${row.tests_total} cases`;
            } else {
              const bindFailed = (row.failures || []).some((f) => typeof f === 'string' && f.startsWith('binding failed'));
              line1 = bindFailed ? 'not bindable' : 'rejected';
              c1 = C.clayDeep;
              line2 = `${row.tests_passed} / ${row.tests_total} cases`;
            }
            txt(line1, cx + 30, y + 38, { size: 15.5, weight: 600, color: c1 });
            txt(line2, cx + 30, y + 57, { size: 12.5, family: 'mono', weight: 500, color: C.muted });
            ctx.restore();
          }
        });
        // summary
        const sp = easeOutBack(clamp((t - rd.countT) / 0.5));
        if (sp > 0) {
          const sy = y + 42;
          ctx.save();
          ctx.globalAlpha *= clamp(sp, 0, 1);
          ctx.translate(colSum, sy);
          const sc = clamp(sp, 0.6, 1.1);
          ctx.scale(sc, sc);
          ctx.translate(-colSum, -sy);
          runsText(
            [
              { t: String(aggRow.goals_verified), color: C.ink, weight: 500, size: 34 },
              { t: ` / ${aggRow.goals_total}`, color: C.muted, weight: 500, size: 22 },
            ],
            colSum,
            sy + 4,
            { family: 'serif', ls: -0.5 },
          );
          ctx.restore();
          const subTxt = isManual && t >= 20.45 ? `${aggRow.tests_passed} / ${aggRow.tests_total} checks · upper bound` : `${aggRow.tests_passed} / ${aggRow.tests_total} checks passed`;
          txt(subTxt, colSum, y + 60, { size: 12, family: 'mono', weight: 500, color: isManual && t >= 20.45 ? C.goldDeep : C.muted, alpha: clamp(sp) });
          if (isMori) {
            pill(colSum + 150, y + 17, 'CERTIFIED', { size: 10.5, mono: true, h: 24, padX: 9, ls: 1.1, fg: C.lavenderDeep, bg: C.lavenderWash, border: rgba(C.lavender, 0.4), alpha: clamp(sp) * app(t, 11.9, 0.4) });
          }
        } else if (activeP > 0.4) {
          txt('…', colSum, y + 42, { size: 24, weight: 500, family: 'serif', color: C.faint });
        }
      } else {
        // unavailable row
        const up = easeOut(clamp((t - rd.unavailT) / 0.45));
        goalOrder.forEach((gid, ci) => {
          txt('—', colGoal[ci] + 4, y + 42, { size: 17, family: 'mono', weight: 500, color: C.faint, alpha: 0.4 + 0.6 * up });
        });
        if (up > 0.002) {
          ctx.save();
          ctx.globalAlpha *= up;
          pill(colSum, y + 17, 'UNAVAILABLE', { size: 11.5, mono: true, h: 30, w: 170, padX: 14, ls: 1.2, fg: C.clayDeep, bg: C.clayWash, border: rgba(C.clay, 0.4), dash: [4, 4] });
          txt('not run · no local runtime', colSum, y + 64, { size: 12, family: 'mono', weight: 500, color: C.muted });
          ctx.restore();
        } else if (activeP > 0.4) {
          txt('pending', colSum, y + 40, { size: 12.5, family: 'mono', weight: 500, color: C.faint });
        }
      }
      ctx.restore();
    });

    /* Manual upper-bound annotation */
    const ubA = app(t, 20.5, 0.55);
    if (ubA > 0.002) {
      withA(ubA, () => {
        const lines = [
          'Manual composition is an upper bound — an expert writes the answer by hand.',
          'Not discovery; no certificate. MORI finds the same four plans automatically.',
        ];
        lines.forEach((ln, i) => txt(ln, 120, 840 + i * 25, { size: 15.5, weight: 500, color: i === 0 ? C.goldDeep : C.muted, alpha: 1 - app(t, 23.6, 0.4) * 0.0 }));
      });
    }

    /* bottom legend / footnote */
    const legA = app(t, 8.5, 0.5);
    if (legA > 0.002) {
      withA(legA, () => {
        const ly = 920;
        let lx = 120;
        const put = (drawIcon, label, col = C.muted) => {
          drawIcon(lx + 8, ly - 4);
          txt(label, lx + 26, ly, { size: 13.5, weight: 500, color: col });
          lx += 26 + measure(label, { size: 13.5, weight: 500 }) + 26;
        };
        put((x, y) => statusToken(x, y, 10, 'check', 1, { bg: C.sageWash, fg: C.sageDeep, iconScale: 0.6, lw: 2 }), 'verified on all suites');
        put((x, y) => statusToken(x, y, 10, 'cross', 1, { bg: C.clayWash, fg: C.clayDeep, iconScale: 0.52, lw: 2 }), 'rejected by the validator');
        put((x, y) => txt('—', x, y + 5, { size: 15, family: 'mono', weight: 600, color: C.faint, align: 'center' }), 'not run (runtime unavailable)');
      });
    }

    /* runtime note + never estimated */
    const noteA = app(t, 24.05, 0.55);
    if (noteA > 0.002) {
      withA(noteA, () => {
        txt('ollama 127.0.0.1:11434 unreachable · configured model qwen3.5:4b · recorded as unavailable, never estimated', 1800, 865, { size: 13, family: 'mono', weight: 500, color: C.faint, align: 'right', alpha: noteA });
      });
    }
    const neA = app(t, 29.72, 0.5);
    if (neA > 0.002) {
      withA(neA, () => {
        const ry = rise(t, 29.72, 0.5, 10);
        runsText(
          [
            { t: 'Never ', color: C.clayDeep, weight: 600, italic: true },
            { t: 'estimated.', color: C.clayDeep, weight: 600, italic: true },
          ],
          1800,
          940 + ry.y,
          { size: 42, family: 'serif', align: 'right', ls: -0.4 },
        );
        const up = easeInOut(clamp((t - 29.95) / 0.45));
        if (up > 0) line(1800 - 250 * up, 956, 1800, 956, rgba(C.clay, 0.45), 2);
      });
    }
  });
};

/* ============================================================================
   SCENE 8 — CLOSE
   ========================================================================== */

SCENE_FN.close = function (t, sc, dur) {
  const aggM = FACTS.agg.mori || {};
  const cfNo = [FACTS.cf, FACTS.cfFeatures].filter((c) => c && c.classification === 'no_viable_capability').length;
  const cfTotal = 2;
  const repGoals = aggM.reproducible_goals !== undefined ? aggM.reproducible_goals : 4;
  const goalsTotal = aggM.goals_total !== undefined ? aggM.goals_total : 4;

  /* ==========================================================================
     PHASE A — three claims (0.25 → 7.85)
     ======================================================================== */
  withA(fadeIO(t, 0.25, 7.86, 0.5, 0.38), () => {
    eyebrowLeft('WHAT THE PROOF BUYS', 120, 158, { dot: C.lavender, t0: 0.35, t });
    const rows = [
      {
        t0: 0.58,
        runs: [
          { t: 'Everything runs locally ', color: C.ink, weight: 600 },
          { t: 'and deterministically.', color: C.lavenderDeep, weight: 600, italic: true },
        ],
        ev: 'isolated worker · no network · no file writes · no API keys in the loop',
      },
      {
        t0: 3.12,
        runs: [
          { t: 'Every claim reproduces ', color: C.ink, weight: 600 },
          { t: 'in a fresh worker.', color: C.lavenderDeep, weight: 600, italic: true },
        ],
        ev: `${repGoals} / ${goalsTotal} goals reproduced with identical case hashes in a second fresh subprocess`,
      },
      {
        t0: 5.58,
        runs: [
          { t: 'Every result is allowed ', color: C.ink, weight: 600 },
          { t: 'to be no.', color: C.lavenderDeep, weight: 600, italic: true },
        ],
        ev: `${cfNo} / ${cfTotal} counterfactual removals returned an honest “no viable capability discovered”`,
      },
    ];
    const ys = [300, 480, 660];
    rows.forEach((row, i) => {
      const p = rise(t, row.t0, 0.6, 22);
      if (p.a <= 0.002) return;
      const y = ys[i];
      withA(p.a, () => {
        runsText(row.runs, 122, y + p.y, { size: 64, family: 'serif', ls: -1 });
        // evidence line
        const ea = easeOut(clamp((t - row.t0 - 0.35) / 0.5));
        if (ea > 0.002) {
          withA(ea, () => {
            circle(130, y + 40, 4, { fill: C.lavender });
            txt(row.ev, 148, y + 45, { size: 16, family: 'mono', weight: 500, color: C.muted, ls: 0.1 });
          });
        }
        const lp = easeInOut(clamp((t - row.t0 - 0.15) / 0.8));
        if (lp > 0.01) line(122, y + 86, 122 + 1600 * lp, y + 86, rgba(C.lineStrong, 0.85), 1.3);
      });
    });
  });

  /* ==========================================================================
     PHASE B — end card (7.8 → end)
     ======================================================================== */
  withA(fadeIO(t, 7.8, sc.dur + 0.06, 0.5, 0.2), () => {
    // faint brand decor behind
    brandDecor(1668, 300, 450, 0.26, t);
    brandDecor(246, 842, 400, 0.22, t + 3);

    const cx = 960;
    const mp = easeOutBack(clamp((t - 7.86) / 0.65));
    if (mp > 0) {
      ctx.save();
      ctx.translate(cx, 172);
      const sc0 = clamp(mp, 0, 1.08);
      ctx.scale(sc0, sc0);
      ctx.translate(-cx, -172);
      brandMark(cx - 45, 124, 90, 1);
      ctx.restore();
    }
    const np = rise(t, 7.95, 0.65, 22);
    withA(np.a, () => {
      txt('MORI', cx, 386 + np.y, { size: 152, weight: 600, family: 'serif', color: C.ink, align: 'center', ls: -2 });
    });
    const a1 = app(t, 8.45, 0.55);
    if (a1 > 0.002) {
      withA(a1, () => {
        txt('It doesn’t tell you what its components are for.', cx, 452, { size: 30, weight: 500, family: 'serif', italic: true, color: C.inkSoft, align: 'center' });
      });
    }
    const a2 = rise(t, 10.2, 0.65, 18);
    withA(a2.a, () => {
      runsText(
        [
          { t: 'It discovers ', color: C.ink, weight: 500, italic: true },
          { t: 'what becomes possible.', color: C.lavenderDeep, weight: 600, italic: true },
        ],
        cx,
        530 + a2.y,
        { size: 56, family: 'serif', align: 'center', ls: -0.6 },
      );
    });
    const opA = app(t, 10.7, 0.6);
    if (opA > 0.002) {
      withA(opA, () => {
        // ornament
        const w = 84;
        line(cx - 240 - w, 568, cx - 240, 568, C.lineStrong, 1.4);
        line(cx + 240, 568, cx + 240 + w, 568, C.lineStrong, 1.4);
        circle(cx, 568, 4, { fill: C.lavender });
        // stats row
        const stats = [
          [String(FACTS.stats.components), 'COMPONENTS'],
          [String(FACTS.stats.operators), 'OPERATORS'],
          [String(FACTS.stats.latent_roles), 'LATENT ROLES'],
          ['4', 'GOAL CONTRACTS'],
          [`${aggM.goals_verified !== undefined ? aggM.goals_verified : 4} / ${aggM.goals_total !== undefined ? aggM.goals_total : 4}`, 'CERTIFIED'],
        ];
        const blockW = 220, totalW = stats.length * blockW;
        const sx = cx - totalW / 2;
        stats.forEach((st, i) => {
          const bx = sx + i * blockW + blockW / 2;
          if (i > 0) line(sx + i * blockW, 606, sx + i * blockW, 668, C.line, 1.2);
          txt(st[0], bx, 642, { size: 42, weight: 500, family: 'serif', color: i === 2 ? C.lavenderDeep : C.ink, align: 'center', ls: -0.5 });
          txt(st[1], bx, 666, { size: 11.5, family: 'mono', weight: 600, color: C.muted, ls: 1.2, align: 'center' });
        });
        // command pill
        const cmd = 'uv run mori serve';
        const cw0 = measure(cmd, { size: 18, family: 'mono', weight: 500 }) + 96;
        box(cx - cw0 / 2, 724, cw0, 56, 28, { fill: C.ink, shadow: { a: 0.16, blur: 24, y: 10 } });
        circle(cx - cw0 / 2 + 28, 752, 4.5, { fill: C.lavender });
        txt(cmd, cx - cw0 / 2 + 44, 758, { size: 18, family: 'mono', weight: 500, color: '#f5f1e6' });
        txt('runs locally · deterministic · offline · fresh-worker verified', cx, 816, { size: 13.5, family: 'mono', weight: 500, color: C.muted, align: 'center', ls: 0.3 });
        // credit
        txt('CAPABILITY DISCOVERY & SYNTHESIS · 2026 · figures from recorded runs', cx, 986, { size: 12.5, family: 'mono', weight: 500, color: C.faint, align: 'center', ls: 1.2, alpha: app(t, 11.25, 0.6) });
      });
    }
  });
};
