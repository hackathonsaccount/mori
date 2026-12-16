import { useEffect, useMemo, useState } from 'react';
import {
  ArrowDownToLine,
  ArrowRight,
  ArrowUpRight,
  Check,
  ChevronDown,
  Clock,
  Cpu,
  FileText,
  FlaskConical,
  Info,
  Minus,
  ShieldCheck,
  TriangleAlert,
  X,
} from 'lucide-react';
import type { BenchmarkAggregate, BenchmarkData, BenchmarkRow, GoalSummary } from '../types';
import { getJSON } from '../api';
import {
  clockTime,
  cx,
  familyAccent,
  formatCompactNumber,
  formatMs,
  prettyLabel,
  relTime,
  safeStringify,
} from '../lib';
import { AccentDot, EmptyState, Eyebrow, Spinner } from './Bits';

const GOAL_ORDER = ['energy', 'features', 'sensors', 'audit'];

const METHOD_SHORT: Record<string, string> = {
  mori: 'MORI',
  manual_predefined: 'Manual reference',
  surface_graph_search: 'Surface graph search',
  llm_tool_selection: 'LLM tool selection',
  workflow_orchestration: 'Workflow orchestration',
  coding_agent: 'Coding agent',
};

export default function Benchmark({ onOpenMethod }: { onOpenMethod: () => void }) {
  const [data, setData] = useState<BenchmarkData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getJSON<BenchmarkData>('/api/benchmark')
      .then((d) => {
        if (alive) setData(d);
      })
      .catch((e) => {
        if (alive) setError(e instanceof Error ? e.message : String(e));
      });
    return () => {
      alive = false;
    };
  }, []);

  if (error) {
    return (
      <div className="page-shell bench-page">
        <div className="error-card card">
          <h1>Could not load the benchmark.</h1>
          <p>{error}</p>
        </div>
      </div>
    );
  }
  if (!data) {
    return (
      <div className="page-shell bench-page">
        <div className="map-loading">
          <Spinner size={18} /> Loading measured results…
        </div>
      </div>
    );
  }
  if (!data.available || !data.aggregate || !data.rows) {
    return <BenchmarkNotRun message={data.message} onOpenMethod={onOpenMethod} />;
  }

  return <BenchmarkReport data={data} onOpenMethod={onOpenMethod} />;
}

function BenchmarkNotRun({ message, onOpenMethod }: { message?: string; onOpenMethod: () => void }) {
  return (
    <div className="page-shell bench-page">
      <header className="page-head">
        <div className="page-head__main">
          <Eyebrow>Measured benchmark</Eyebrow>
          <h1>
            Six ways to find a capability.
            <br />
            <em>The same hidden test.</em>
          </h1>
        </div>
        <p className="page-head__lede">
          MORI is measured against five baselines on the same visible, held-out and adversarial cases. No number on this page is
          written by hand; everything comes from one recorded local run.
        </p>
      </header>
      <div className="card bench-empty">
        <FlaskConical size={22} strokeWidth={1.6} />
        <h2>No benchmark run has been recorded yet.</h2>
        <p>
          {message || 'Run the benchmark locally to produce real results. Nothing is pre-filled or estimated.'}
        </p>
        <div className="code-block">
          <code>uv run mori benchmark</code>
        </div>
        <p className="bench-empty__note">
          The LLM and coding-agent baselines use a local model through Ollama when one is available; if it is not running, those
          rows are recorded as unavailable with the real error rather than being filled in.
        </p>
        <button type="button" className="btn btn--ghost" onClick={onOpenMethod}>
          Read the method <ArrowRight size={15} />
        </button>
      </div>
    </div>
  );
}

function BenchmarkReport({ data, onOpenMethod }: { data: BenchmarkData; onOpenMethod: () => void }) {
  const agg = data.aggregate!;
  const rows = data.rows || [];
  const goals = data.goals || [];
  const methods = data.methods || [];
  const [selMethod, setSelMethod] = useState<string>('mori');
  const [selGoal, setSelGoal] = useState<string>('energy');

  const goalById = useMemo(() => new Map<string, GoalSummary>(goals.map((g) => [g.id, g])), [goals]);
  const rowKey = (m: string, g: string) => `${m}::${g}`;
  const rowBy = useMemo(() => {
    const m = new Map<string, BenchmarkRow>();
    for (const r of rows) m.set(rowKey(r.method, r.goal_id), r);
    return m;
  }, [rows]);

  const aggBy = useMemo(() => new Map<string, BenchmarkAggregate>(agg.map((a) => [a.method, a])), [agg]);
  const mori = aggBy.get('mori');
  const manual = aggBy.get('manual_predefined');
  const orderedAgg = useMemo(() => {
    const order = methods.map((m) => m.id);
    return [...agg].sort((a, b) => {
      const ia = order.indexOf(a.method);
      const ib = order.indexOf(b.method);
      return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
    });
  }, [agg, methods]);

  const available = orderedAgg.filter((a) => a.available);
  const automated = available.filter((a) => a.method !== 'manual_predefined' && a.kind !== 'reference');
  const bestBaseline = [...automated]
    .filter((a) => a.method !== 'mori')
    .sort((a, b) => b.goals_verified - a.goals_verified || b.tests_passed - a.tests_passed)[0];

  const selectedRow = rowBy.get(rowKey(selMethod, selGoal)) ?? null;
  const selectedAgg = aggBy.get(selMethod) ?? null;
  const selGoalSummary = goalById.get(selGoal);
  const hiddenGap = mori ? mori.visible_only_success_goals.length : 0;

  const totalCases = data.methodology?.cases_total ?? goals.reduce((acc, g) => acc + Object.values(g.suite_counts || {}).reduce((a, b) => a + b, 0), 0);

  return (
    <div className="page-shell page-shell--wide bench-page">
      <header className="page-head bench-head">
        <div className="page-head__main">
          <Eyebrow>Measured benchmark</Eyebrow>
          <h1>
            Six ways to find a capability.
            <br />
            <em>The same hidden test.</em>
          </h1>
        </div>
        <p className="page-head__lede">
          One library, four goal contracts, {totalCases} cases split into visible, held-out and adversarial suites. Every method is
          judged by the same independent validators. Numbers below are copied directly from the recorded run — including the
          failures and the awkward parts.
        </p>
      </header>

      <div className="bench-meta">
        <span className="bench-meta__item">
          <Clock size={13} /> Run {data.generated_at ? relTime(data.generated_at) : '—'} · {data.runner_wall_s !== undefined ? `${Math.round(data.runner_wall_s)} s wall` : ''}
        </span>
        <span className="bench-meta__item">
          <Cpu size={13} /> {data.environment?.machine ?? 'local'} · {data.environment?.platform ?? ''}
        </span>
        {data.environment?.ollama && (
          <span className={cx('bench-meta__item', !data.environment.ollama.available && 'is-warn')}>
            <FlaskConical size={13} /> {data.environment.ollama.configured_model}
            {data.environment.ollama.model_info?.quantization_level ? ` (${data.environment.ollama.model_info.quantization_level})` : ''} · {data.environment.ollama.available ? 'available' : 'unavailable'}
          </span>
        )}
        <span className="bench-meta__spacer" />
        <a className="bench-dl" href="/api/benchmark/report" target="_blank" rel="noreferrer">
          <FileText size={13} /> REPORT.md
        </a>
        <a className="bench-dl" href="/api/benchmark/raw" download>
          <ArrowDownToLine size={13} /> latest.json
        </a>
      </div>

      {/* Headline cards */}
      <section className="bench-headlines" aria-label="Headline results">
        <div className="bench-quad bench-quad--mori">
          <Eyebrow tone="accent">MORI</Eyebrow>
          <div className="bench-quad__big">
            {mori?.goals_verified ?? 0}
            <span>/{mori?.goals_total ?? goals.length}</span>
          </div>
          <div className="bench-quad__label">goals verified, end to end</div>
          <ul className="bench-quad__facts">
            <li>
              <Check size={12} /> {mori?.certified_goals ?? 0} necessity certificates ({mori?.certified_latent ?? 0} latent · {mori?.certified_composed ?? 0} composed)
            </li>
            <li>
              <Check size={12} /> {mori?.tests_passed ?? 0}/{mori?.tests_total ?? 0} hidden checks passed
            </li>
            <li>
              <Check size={12} /> {mori?.validator_mutants_rejected ?? 0}/{mori?.validator_mutants_tested ?? 0} corrupted outputs caught by the validator
            </li>
            <li>
              <Check size={12} /> {mori?.all_essential_goals ?? 0}/{mori?.goals_verified ?? 0} plans fully essential under ablation
            </li>
          </ul>
        </div>

        <div className="bench-quad">
          <Eyebrow>Strongest automated baseline</Eyebrow>
          {bestBaseline ? (
            <>
              <div className="bench-quad__big">
                {bestBaseline.goals_verified}
                <span>/{bestBaseline.goals_total}</span>
              </div>
              <div className="bench-quad__label">{bestBaseline.name} · goals verified</div>
              <p className="bench-quad__text">
                {bestBaseline.tests_passed}/{bestBaseline.tests_total} checks passed. {bestBaseline.false_positive_declarations > 0
                  ? `${bestBaseline.false_positive_declarations} visible-only success${bestBaseline.false_positive_declarations === 1 ? '' : 'es'} (would have looked correct before hidden tests).`
                  : 'No visible-only successes.'}
              </p>
            </>
          ) : (
            <EmptyState title="No automated baseline available" />
          )}
        </div>

        <div className="bench-quad">
          <Eyebrow>Manual reference</Eyebrow>
          <div className="bench-quad__big">
            {manual?.goals_verified ?? 0}
            <span>/{manual?.goals_total ?? goals.length}</span>
          </div>
          <div className="bench-quad__label">upper bound, not discovery</div>
          <p className="bench-quad__text">
            A hand-authored plan per goal that encodes the answer. Useful as a ceiling for validation — it is not an automated
            discovery method and is never counted as one.
          </p>
        </div>

        <div className="bench-quad">
          <Eyebrow>What made the difference</Eyebrow>
          <div className="bench-quad__big bench-quad__big--sm">
            {mori?.emergence_certified_goals ?? 0}
            <span> emergent</span>
          </div>
          <div className="bench-quad__label">certified goals requiring a latent affordance or non-obvious closure</div>
          <p className="bench-quad__text">
            {hiddenGap === 0
              ? 'MORI passed every suite on every goal it verified; no verified goal rests on visible cases alone.'
              : `${hiddenGap} visible-only success${hiddenGap === 1 ? '' : 'es'} recorded.`}{' '}
            Emergence is always relative to the declared library.
          </p>
        </div>
      </section>

      {/* Verification matrix */}
      <section className="card bench-matrix-card" aria-label="Method by goal verification matrix">
        <div className="card__head">
          <div>
            <Eyebrow>Verification matrix</Eyebrow>
            <h2>Passed checks per goal</h2>
          </div>
          <span className="mono-label">click any cell for that method's real run</span>
        </div>
        <div className="matrix-scroll">
          <table className="matrix">
            <thead>
              <tr>
                <th className="matrix__corner">Method</th>
                {GOAL_ORDER.map((gid) => {
                  const g = goalById.get(gid);
                  return (
                    <th key={gid}>
                      <span className="matrix__goal">
                        {g && <AccentDot tone={g.accent} size={7} />}
                        {g?.short_title ?? prettyLabel(gid)}
                      </span>
                      <span className="matrix__cases">
                        {g ? Object.values(g.suite_counts || {}).reduce((a, b) => a + b, 0) : ''} cases
                      </span>
                    </th>
                  );
                })}
                <th className="matrix__tot">Total</th>
              </tr>
            </thead>
            <tbody>
              {orderedAgg.map((a) => {
                const isSel = selMethod === a.method;
                return (
                  <tr key={a.method} className={cx(isSel && 'matrix__row--sel', !a.available && 'matrix__row--na')}>
                    <th scope="row">
                      <button
                        type="button"
                        className="matrix__method"
                        onClick={() => setSelMethod(a.method)}
                        title={`Select ${a.name}`}
                      >
                        <span className="matrix__method-name">{a.name}</span>
                        <span className="matrix__method-kind">{a.kind === 'reference' ? 'reference · not discovery' : a.kind}</span>
                      </button>
                    </th>
                    {GOAL_ORDER.map((gid) => {
                      const r = rowBy.get(rowKey(a.method, gid));
                      const cellSel = selMethod === a.method && selGoal === gid;
                      return (
                        <td key={gid} className="matrix__cell-wrap">
                          <button
                            type="button"
                            className={cx(
                              'matrix__cell',
                              !r || !r.available ? 'is-na' : r.verified ? 'is-ok' : r.tests_passed > 0 ? 'is-partial' : 'is-no',
                              cellSel && 'is-sel',
                            )}
                            onClick={() => {
                              setSelMethod(a.method);
                              setSelGoal(gid);
                            }}
                            aria-pressed={cellSel}
                          >
                            {!r || !r.available ? (
                              <>
                                <Minus size={13} /> <span>n/a</span>
                              </>
                            ) : (
                              <>
                                <span className="matrix__cell-verdict">
                                  {r.verified ? <Check size={12} strokeWidth={2.8} /> : <X size={12} strokeWidth={2.6} />}
                                  {r.tests_passed}/{r.tests_total}
                                </span>
                                <span className="matrix__cell-sub">
                                  {r.verified ? 'verified' : r.tests_passed > 0 ? 'partial' : 'rejected'}
                                </span>
                              </>
                            )}
                          </button>
                        </td>
                      );
                    })}
                    <td className="matrix__tot">
                      {a.available ? (
                        <span className={cx('matrix__total', a.goals_verified === a.goals_total && 'is-full')}>
                          {a.goals_verified}/{a.goals_total} goals
                        </span>
                      ) : (
                        <span className="matrix__total matrix__total--na">unavailable</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="bench-footnote">
          A goal counts as verified only when a candidate executes in the isolated worker and passes every check in all three
          suites. <em>Partial</em> means some checks passed but the candidate was rejected. <em>n/a</em> means the baseline could
          not run in this environment — the raw log records the real error.
        </p>
      </section>

      {/* Detail of selected cell */}
      {selectedRow && selectedAgg && (
        <section className="card bench-detail" aria-label="Selected benchmark row">
          <div className="bench-detail__head">
            <div>
              <Eyebrow>
                {selectedAgg.name} · {selGoalSummary?.short_title ?? prettyLabel(selGoal)}
              </Eyebrow>
              <h2>
                {selectedRow.available ? (
                  selectedRow.verified ? (
                    <>
                      {selectedRow.tests_passed}/{selectedRow.tests_total} checks passed · <em>verified</em>
                    </>
                  ) : (
                    <>
                      {selectedRow.tests_passed}/{selectedRow.tests_total} checks passed · <em>rejected</em>
                    </>
                  )
                ) : (
                  <>
                    Baseline <em>unavailable</em>
                  </>
                )}
              </h2>
            </div>
            <div className="bench-detail__stats">
              <div className="stat">
                <span className="stat__val">{selectedRow.candidates_proposed}</span>
                <span className="stat__label">plan{selectedRow.candidates_proposed === 1 ? '' : 's'} proposed</span>
              </div>
              <div className="stat">
                <span className="stat__val">
                  {selectedRow.verified_plans}/{selectedRow.valid_plans}
                </span>
                <span className="stat__label">verified / bindable</span>
              </div>
              <div className="stat">
                <span className="stat__val">{selectedRow.search_ms !== null ? formatMs(selectedRow.search_ms) : '—'}</span>
                <span className="stat__label">{selectedRow.method === 'mori' ? 'typed search' : 'plan / generate time'}</span>
              </div>
              <div className="stat">
                <span className="stat__val">{selectedRow.total_ms ? formatMs(selectedRow.total_ms) : '—'}</span>
                <span className="stat__label">total</span>
              </div>
            </div>
          </div>

          {selGoalSummary && (
            <p className="bench-detail__question">
              <span className="mini-label">Challenge</span> {selGoalSummary.question}
            </p>
          )}

          {!selectedRow.available ? (
            <div className="bench-unavailable">
              <TriangleAlert size={15} />
              <div>
                <strong>This baseline did not run.</strong>
                <p>{selectedRow.notes || (selectedRow.details as { unavailable_reason?: string } | undefined)?.unavailable_reason || 'No reason recorded.'}</p>
              </div>
            </div>
          ) : (
            <>
              <div className="bench-suite-row">
                {['visible', 'holdout', 'adversarial'].map((s) => {
                  const v = selectedRow.suites?.[s];
                  const tone = !v ? 'na' : v.passed === v.total ? 'ok' : v.passed > 0 ? 'part' : 'no';
                  return (
                    <div key={s} className={cx('suite-box', `suite-box--${tone}`)}>
                      <span className="suite-box__label">{s === 'visible' ? 'Visible' : s === 'holdout' ? 'Held-out' : 'Adversarial'}</span>
                      <span className="suite-box__val">
                        {v ? `${v.passed}/${v.total}` : '—'}
                      </span>
                      <span className="suite-box__bar" aria-hidden>
                        <span style={{ width: v && v.total ? `${Math.round((v.passed / v.total) * 100)}%` : '0%' }} />
                      </span>
                    </div>
                  );
                })}
              </div>

              {selectedRow.notes && (
                <div className="bench-note">
                  <Info size={14} />
                  <p>{selectedRow.notes}</p>
                </div>
              )}

              <RowDetails row={selectedRow} />

              {selectedRow.failures.length > 0 && (
                <div className="bench-failures">
                  <div className="mini-label">Recorded failures &amp; counterexamples</div>
                  <ul>
                    {selectedRow.failures.slice(0, 4).map((f, i) => (
                      <li key={i}>{f}</li>
                    ))}
                  </ul>
                  {selectedRow.failures.length > 4 && (
                    <p className="bench-footnote">+{selectedRow.failures.length - 4} more in the raw log.</p>
                  )}
                </div>
              )}
            </>
          )}
        </section>
      )}

      {/* Aggregate table */}
      <section className="card bench-agg-card" aria-label="Aggregate results">
        <div className="card__head">
          <div>
            <Eyebrow>Across all {goals.length} goals</Eyebrow>
            <h2>Aggregate, unrounded</h2>
          </div>
          <span className="mono-label">all {totalCases} checks</span>
        </div>
        <div className="agg-scroll">
          <table className="agg-table">
            <thead>
              <tr>
                <th>Method</th>
                <th>Verified goals</th>
                <th>Certificates</th>
                <th>Checks passed</th>
                <th>Visible-only passes</th>
                <th>Avg search</th>
                <th>Total wall time</th>
              </tr>
            </thead>
            <tbody>
              {orderedAgg.map((a) => (
                <tr key={a.method} className={cx(a.method === 'mori' && 'agg-row--mori', !a.available && 'agg-row--na')}>
                  <th scope="row">
                    <span className="agg-method">{a.name}</span>
                    <span className="agg-kind">{a.kind === 'reference' ? 'reference, not discovery' : a.kind}</span>
                  </th>
                  <td>
                    {a.available ? (
                      <span className={cx('agg-num', a.goals_verified === a.goals_total && 'is-full')}>
                        {a.goals_verified}/{a.goals_total}
                      </span>
                    ) : (
                      <span className="agg-na">unavailable</span>
                    )}
                  </td>
                  <td>
                    {a.method === 'mori' ? (
                      <span>
                        {a.certified_goals} <span className="agg-sub">({a.certified_latent} latent · {a.certified_composed} composed)</span>
                      </span>
                    ) : (
                      <span className="agg-sub">—</span>
                    )}
                  </td>
                  <td>
                    {a.available ? (
                      <span className="agg-pass">
                        <span className="agg-pass__num">
                          {a.tests_passed}/{a.tests_total}
                        </span>
                        <span className="agg-pass__bar" aria-hidden>
                          <span style={{ width: `${Math.round(a.pass_rate * 100)}%` }} />
                        </span>
                      </span>
                    ) : (
                      <span className="agg-na">—</span>
                    )}
                  </td>
                  <td>
                    {a.available ? (
                      <span className={a.false_positive_declarations > 0 ? 'agg-warn' : 'agg-sub'}>{a.false_positive_declarations}</span>
                    ) : (
                      <span className="agg-na">—</span>
                    )}
                  </td>
                  <td>{a.available && a.avg_search_ms !== null ? formatMs(a.avg_search_ms) : <span className="agg-na">—</span>}</td>
                  <td>{a.available ? formatMs(a.sum_total_ms) : <span className="agg-na">—</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="bench-footnote">
          <strong>Search time</strong> is wall-clock to propose plan(s): typed search for MORI, graph search, greedy chaining, or LLM
          generation for the baselines; zero for the hand-authored reference. <strong>Total wall time</strong> includes validation
          and the full proof pipeline. <strong>Visible-only passes</strong> counts goals that passed every visible case but failed a
          held-out or adversarial case — a generalisation-gap diagnostic, not a formal false-positive rate for methods that make no
          certification claim.
        </p>
      </section>

      {/* Stacked bars */}
      <section className="card bench-bars-card" aria-label="Checks passed by goal">
        <div className="card__head">
          <div>
            <Eyebrow>Checks passed</Eyebrow>
            <h2>Where each method succeeds and fails</h2>
          </div>
          <div className="bench-legend">
            {GOAL_ORDER.map((gid) => {
              const g = goalById.get(gid);
              return (
                <span key={gid} className="bench-legend__item">
                  <AccentDot tone={g?.accent ?? 'neutral'} size={7} /> {g?.short_title ?? prettyLabel(gid)}
                </span>
              );
            })}
          </div>
        </div>
        <div className="bench-bars">
          {orderedAgg.map((a) => {
            const segs = GOAL_ORDER.map((gid) => {
              const r = rowBy.get(rowKey(a.method, gid));
              const g = goalById.get(gid);
              return { gid, accent: g?.accent ?? 'neutral', passed: r?.available ? r.tests_passed : 0, total: r?.tests_total ?? 0, available: r?.available ?? false };
            });
            const anyAvailable = segs.some((s) => s.available);
            return (
              <div key={a.method} className={cx('bench-bar-row', !anyAvailable && 'is-na')}>
                <div className="bench-bar-row__label">
                  <span>{a.name}</span>
                  {a.method === 'mori' && <span className="bench-bar-row__tag">proposed</span>}
                </div>
                <div className="bench-bar-row__track" role="img" aria-label={`${a.name}: ${a.tests_passed} of ${a.tests_total} checks passed`}>
                  {anyAvailable ? (
                    segs.map((s) => {
                      const pct = s.total ? (s.passed / s.total) * 100 : 0;
                      return (
                        <span
                          key={s.gid}
                          className={cx('bench-seg', `tone-bg-${s.accent}`)}
                          style={{ width: `${pct}%` }}
                          title={`${goalById.get(s.gid)?.short_title ?? s.gid}: ${s.passed}/${s.total} checks passed`}
                        />
                      );
                    })
                  ) : (
                    <span className="bench-bar-row__na">unavailable in this run</span>
                  )}
                </div>
                <div className="bench-bar-row__val">
                  {anyAvailable ? (
                    <>
                      <strong>{a.tests_passed}</strong>/{a.tests_total}
                    </>
                  ) : (
                    '—'
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Method boundaries */}
      <section className="bench-boundaries">
        <div className="bench-boundaries__head">
          <Eyebrow>What each baseline can and cannot see</Eyebrow>
          <h2>The comparison is only fair if the boundaries are explicit.</h2>
        </div>
        <div className="boundary-grid">
          {methods.map((m) => {
            const a = aggBy.get(m.id);
            return (
              <div key={m.id} className={cx('boundary-card', m.id === 'mori' && 'boundary-card--mori', a && !a.available && 'boundary-card--na')}>
                <div className="boundary-card__top">
                  <h3>{m.name}</h3>
                  <span className={cx('boundary-card__status', a?.available ? (a.goals_verified > 0 ? 'is-ok' : 'is-no') : 'is-na')}>
                    {a?.available ? `${a.goals_verified}/${a.goals_total} goals` : 'unavailable'}
                  </span>
                </div>
                <p className="boundary-card__desc">{m.description}</p>
                <div className="boundary-card__boundary">
                  <span className="mini-label">Boundary</span>
                  <p>{m.boundary}</p>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Provenance / caveats */}
      <section className="card bench-prov">
        <div className="bench-prov__col">
          <Eyebrow>Provenance &amp; honest caveats</Eyebrow>
          <h2>How to read these numbers</h2>
          {data.notes && (
            <div className="bench-prov__notes">
              {data.notes.split(/(?<=\.)\s+/).map((sentence, i) => (
                <p key={i}>{sentence}</p>
              ))}
            </div>
          )}
          <ul className="bench-caveats">
            <li>
              <strong>One machine, one run.</strong> Timings are single-run wall-clock on an {data.environment?.processor && data.environment.processor !== 'unknown' ? data.environment.processor : 'Apple Silicon'} machine
              {data.environment?.cpu_count ? ` with ${data.environment.cpu_count} logical cores` : ''} and {data.environment?.machine ?? 'arm64'}; they show order of magnitude, not a controlled speed contest.
            </li>
            <li>
              <strong>The LLM baseline is small and local.</strong> It runs a 4B-parameter model, not a frontier system. A stronger model
              would likely plan some goals correctly; the point of the row is that its proposals are bound, executed and validated
              by the same proof lab as everything else — and that every attempt is logged.
            </li>
            <li>
              <strong>The manual reference is not a competitor.</strong> It encodes the answer by hand and exists to show the plans are
              solvable and the validators accept a correct solution.
            </li>
            <li>
              <strong>Emergence is library-relative.</strong> MORI certifies that a capability needs a composition or latent reuse
              relative to the declared component library — never that it is novel in the world.
            </li>
          </ul>
        </div>
        <div className="bench-prov__col bench-prov__col--side">
          <div className="prov-block">
            <div className="mini-label">Environment</div>
            <dl className="spec-dl">
              <div className="spec-dl__row">
                <dt>Platform</dt>
                <dd>{data.environment?.platform ?? '—'}</dd>
              </div>
              <div className="spec-dl__row">
                <dt>Python</dt>
                <dd>{data.environment?.python ?? '—'}</dd>
              </div>
              <div className="spec-dl__row">
                <dt>Packages</dt>
                <dd>
                  {Object.entries(data.environment?.packages ?? {}).map(([k, v]) => (
                    <span key={k} className="mono-val">
                      {k} {v}
                    </span>
                  ))}
                </dd>
              </div>
              <div className="spec-dl__row">
                <dt>LLM runtime</dt>
                <dd>
                  {data.environment?.ollama?.configured_model ?? '—'}
                  {data.environment?.ollama?.num_ctx ? ` · ctx ${data.environment.ollama.num_ctx}` : ''}
                </dd>
              </div>
              {data.environment?.ollama?.model_info && (
                <div className="spec-dl__row">
                  <dt>Model info</dt>
                  <dd>
                    <span className="mono-val">
                      {formatCompactNumber(data.environment.ollama.model_info.size_bytes ? Math.round(data.environment.ollama.model_info.size_bytes / 1e6) : null)}M params · digest{' '}
                      {String(data.environment.ollama.model_info.digest ?? '').slice(0, 10)}
                    </span>
                  </dd>
                </div>
              )}
              <div className="spec-dl__row">
                <dt>Runner wall</dt>
                <dd>{data.runner_wall_s !== undefined ? `${data.runner_wall_s.toFixed(1)} s` : '—'}</dd>
              </div>
              <div className="spec-dl__row">
                <dt>Generated</dt>
                <dd>{data.generated_at ? clockTime(data.generated_at) : '—'}</dd>
              </div>
            </dl>
          </div>
          <div className="prov-block">
            <div className="mini-label">Raw evidence ({data.raw_files?.length ?? 0} files)</div>
            <p className="prov-block__text">
              Every per-method, per-goal run is stored with full generation text, binding traces and case details.
            </p>
            <div className="prov-actions">
              <a className="btn btn--ghost btn--sm" href="/api/benchmark/raw" download>
                <ArrowDownToLine size={13} /> Download latest.json
              </a>
              <a className="btn btn--ghost btn--sm" href="/api/benchmark/report" target="_blank" rel="noreferrer">
                <FileText size={13} /> Open REPORT.md
              </a>
            </div>
          </div>
          <div className="prov-block prov-block--cta">
            <p>How MORI certifies a capability, and what it explicitly does not claim.</p>
            <button type="button" className="btn btn--primary btn--sm" onClick={onOpenMethod}>
              Read the method <ArrowUpRight size={14} />
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}

function RowDetails({ row }: { row: BenchmarkRow }) {
  const det = (row.details || {}) as Record<string, any>;
  const seq: string[] | undefined =
    (Array.isArray(det.sequence) && det.sequence.length > 0 ? det.sequence : undefined) ??
    (Array.isArray(det.verified_sequence) && det.verified_sequence.length > 0 ? det.verified_sequence : undefined) ??
    (Array.isArray(det.proposed_sequence) && det.proposed_sequence.length > 0 ? det.proposed_sequence : undefined);
  const proposed = Array.isArray(det.proposed) ? det.proposed : [];
  const attempts = Array.isArray(det.attempts) ? det.attempts : [];
  const allCandidates = Array.isArray(det.all_candidates) ? det.all_candidates : [];
  const trace = Array.isArray(det.trace) ? det.trace : [];
  const bindError = typeof det.bind_error === 'string' ? det.bind_error : null;
  const [openAttempt, setOpenAttempt] = useState<number | null>(null);
  const [openCandidates, setOpenCandidates] = useState(false);
  const [openTrace, setOpenTrace] = useState(false);

  useEffect(() => {
    setOpenAttempt(null);
    setOpenCandidates(false);
    setOpenTrace(false);
  }, [row.method, row.goal_id]);

  const seqLabel =
    row.method === 'mori'
      ? 'Verified plan'
      : row.method === 'manual_predefined'
        ? 'Hand-authored reference plan'
        : row.method === 'llm_tool_selection'
          ? 'Best verified sequence'
          : row.method === 'workflow_orchestration'
            ? 'Workflow chain proposed'
            : 'Best sequence';

  return (
    <div className="row-details">
      {seq && seq.length > 0 && (
        <div className="row-detail-block">
          <div className="mini-label">
            {seqLabel} · {seq.length} operators
            {Array.isArray(det.latent_ops) && det.latent_ops.length > 0 && (
              <span className="latent-mini">
                <FlaskConical size={9} /> uses latent
              </span>
            )}
          </div>
          <div className="seq-flow">
            {seq.map((op, i) => (
              <span key={`${op}-${i}`} className="seq-flow__step">
                {i > 0 && <span className="seq-arrow">→</span>}
                <code className={op.includes('#') ? 'is-latent' : undefined}>{op}</code>
              </span>
            ))}
          </div>
        </div>
      )}

      {bindError && !seq && (
        <div className="row-detail-block">
          <div className="mini-label">Binding error</div>
          <p className="row-detail-error">{bindError}</p>
        </div>
      )}

      {proposed.length > 0 && row.method !== 'mori' && (
        <details className="row-details__fold">
          <summary>
            <ChevronDown size={13} /> {proposed.length} plan{proposed.length === 1 ? '' : 's'} proposed by search
          </summary>
          <ul className="proposed-list">
            {proposed.map((p: any, i: number) => (
              <li key={i}>
                <div className="proposed-list__head">
                  <span className="mono-label">candidate-{i + 1}</span>
                  <span>{p.node_count} nodes</span>
                  {typeof p.cost_units === 'number' && <span>cost {p.cost_units.toFixed(1)}u</span>}
                </div>
                <div className="seq-inline">
                  {(p.sequence || []).map((s: string, j: number) => (
                    <span key={`${s}-${j}`}>
                      {j > 0 && <span className="seq-arrow">→</span>}
                      <code>{s}</code>
                    </span>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}

      {allCandidates.length > 0 && (
        <div className="row-detail-block">
          <button type="button" className="text-btn" onClick={() => setOpenCandidates((v) => !v)}>
            {openCandidates ? 'Hide' : 'Show'} all {allCandidates.length} evaluated candidate{allCandidates.length === 1 ? '' : 's'}
          </button>
          {openCandidates && (
            <div className="allcand-list">
              {allCandidates.map((c: any, i: number) => (
                <div key={c.digest ?? i} className={cx('allcand', c.verified ? 'is-ok' : 'is-no')}>
                  <div className="allcand__head">
                    <span className="cand__label">{c.label}</span>
                    <span className={cx('allcand__verdict', c.verified ? 'is-ok' : 'is-no')}>
                      {c.verified ? <Check size={11} /> : <X size={11} />} {c.passed}/{c.total}
                    </span>
                    {c.uses_latent && <span className="latent-mini">latent</span>}
                  </div>
                  <div className="seq-inline seq-inline--sm">
                    {(c.sequence || []).map((s: string, j: number) => (
                      <span key={`${s}-${j}`}>
                        {j > 0 && <span className="seq-arrow">→</span>}
                        <code>{s}</code>
                      </span>
                    ))}
                  </div>
                  {c.first_failure?.counterexamples?.[0] && <p className="allcand__fail">{c.first_failure.counterexamples[0]}</p>}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {attempts.length > 0 && (
        <div className="row-detail-block">
          <div className="mini-label">
            {attempts.length} generation attempt{attempts.length === 1 ? '' : 's'} · every raw response is logged
          </div>
          <div className="attempt-list">
            {attempts.map((att: any, i: number) => {
              const gen = att.generation || {};
              const open = openAttempt === i;
              const bound = att.bound_sequence || att.validation;
              return (
                <div key={i} className="attempt">
                  <button type="button" className="attempt__head" onClick={() => setOpenAttempt(open ? null : i)} aria-expanded={open}>
                    <span className="attempt__num">Attempt {att.attempt ?? i + 1}</span>
                    <span className="attempt__strategy">{prettyLabel(String(att.strategy ?? '').replace(/-/g, ' '))}</span>
                    <span className="attempt__facts">
                      {gen.ok ? (
                        <>
                          {gen.wall_ms !== undefined ? formatMs(gen.wall_ms) : ''}
                          {gen.eval_count ? ` · ${gen.eval_count} tokens` : ''}
                        </>
                      ) : (
                        <span className="is-no">generation failed</span>
                      )}
                    </span>
                    <span className={cx('attempt__verdict', att.validation ? (att.validation.verified ? 'is-ok' : 'is-no') : att.bind_error ? 'is-no' : 'is-wait')}>
                      {att.validation ? (
                        <>
                          {att.validation.verified ? <Check size={11} /> : <X size={11} />} {att.validation.passed}/{att.validation.total}
                        </>
                      ) : att.bind_error ? (
                        'not bindable'
                      ) : att.parse_error ? (
                        'unparseable'
                      ) : (
                        'proposed'
                      )}
                    </span>
                    <ChevronDown size={14} className={cx('attempt__chev', open && 'is-open')} />
                  </button>
                  {open && (
                    <div className="attempt__body">
                      {att.parse_error && <p className="attempt__err">{att.parse_error}</p>}
                      {att.bind_error && <p className="attempt__err">Binding: {att.bind_error}</p>}
                      {bound && (
                        <div className="attempt__seq">
                          <span className="mini-label">{att.validation ? 'Bound &amp; evaluated sequence' : 'Bound sequence'}</span>
                          <div className="seq-inline seq-inline--sm">
                            {(att.bound_sequence || []).map((s: string, j: number) => (
                              <span key={`${s}-${j}`}>
                                {j > 0 && <span className="seq-arrow">→</span>}
                                <code>{s}</code>
                              </span>
                            ))}
                          </div>
                        </div>
                      )}
                      {att.validation?.first_failure?.counterexamples?.[0] && (
                        <p className="allcand__fail">{att.validation.first_failure.counterexamples[0]}</p>
                      )}
                      {att.raw_text && (
                        <>
                          <div className="mini-label">Raw model response</div>
                          <pre className="json-block json-block--sm">{att.raw_text}</pre>
                        </>
                      )}
                      {att.code && (
                        <>
                          <div className="mini-label">Generated Python (executed in the baseline's separate guarded worker)</div>
                          <pre className="json-block json-block--sm">{att.code}</pre>
                        </>
                      )}
                      {att.execution && (
                        <p className="attempt__exec">
                          Execution: {att.execution.ok ? 'ran' : 'failed'}
                          {att.execution.error ? ` — ${att.execution.error}` : ''}
                          {att.execution.passed !== undefined ? ` · ${att.execution.passed}/${att.execution.total} cases passed` : ''}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {trace.length > 0 && (
        <div className="row-detail-block">
          <button type="button" className="text-btn" onClick={() => setOpenTrace((v) => !v)}>
            {openTrace ? 'Hide' : 'Show'} beam trace ({trace.length} steps)
          </button>
          {openTrace && (
            <div className="trace-table">
              {trace.map((t: any, i: number) => (
                <div key={i} className="trace-table__row">
                  <span className="mono-label">d{t.depth}</span>
                  <code>{t.operator}</code>
                  <span>relevance {Number(t.relevance).toFixed(2)}</span>
                  <span>type gain {t.type_gain}</span>
                  <span>Δ {Number(t.delta_score).toFixed(2)}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {row.method === 'mori' && det.cover && (
        <details className="row-details__fold">
          <summary>
            <ChevronDown size={13} /> Necessity certificate summary
          </summary>
          <pre className="json-block json-block--sm">{safeStringify(det.cover, 5000)}</pre>
        </details>
      )}
    </div>
  );
}
