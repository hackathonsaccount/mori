import { useCallback, useEffect, useState } from 'react';
import { Activity, AlertTriangle, Download, FlaskConical, Play, RefreshCw, Repeat, ShieldCheck } from 'lucide-react';
import { getJSON, postJSON } from '../../api';
import { cx } from '../../lib';
import { Badge, Bullets, CodeBlock, Empty, ErrorBox, Fold, Kv, Loading, Notice, Panel, ci, downloadJSON, parseError, pct, V3Header } from './shared';

interface GoalLite {
  goal_id: string;
  title: string;
}

interface RobustCase {
  case_id: string;
  suite?: string;
  category?: string;
  title?: string;
  notes?: string;
  input_digest?: string;
  execution_ok?: boolean;
  passed: boolean;
  failure_category?: string | null;
  error_type?: string | null;
  error?: string | null;
  failed_checks?: string[];
  counterexamples?: unknown[];
  output_digest?: string;
}

interface RobustCategory {
  generated_cases: number;
  executed: number;
  passed: number;
  failed: number;
  pass_rate: number;
  wilson_95_ci: number[];
  failure_categories: Record<string, number>;
  skipped_generation: unknown[];
  mutations: unknown[];
  available: boolean;
  cases: RobustCase[];
  note?: string;
}

interface RobustSummary {
  cases_generated: number;
  cases_executed: number;
  passed: number;
  failed: number;
  pass_rate: number;
  wilson_95_ci: number[];
  failure_categories: Record<string, number>;
  failure_count: number;
}

interface RobustExperiment {
  schema: string;
  id: string;
  created_at?: string;
  goal_id: string;
  goal_title?: string;
  run_id?: string | null;
  seed: number;
  plan: Record<string, unknown>;
  plan_digest: string;
  plan_sequence: string[];
  categories: Record<string, RobustCategory>;
  summary: RobustSummary;
  distributions_tested: string[];
  reproducibility: {
    fresh_worker_rerun?: boolean;
    cases_compared?: number;
    mismatches?: unknown[];
    reproducible?: boolean;
    perturbed_cases_reproducible?: boolean;
    declared_cases_reproducible?: boolean;
    original_worker_pid?: number;
    rerun_worker_pid?: number;
    declared_worker_pids?: number[];
  };
  cross_platform_reproducibility: { available: boolean; status?: string; reason?: string };
  limitations?: string[];
  explicit_non_claims?: string[];
  unavailable?: unknown;
  wall_ms?: number;
  environment?: Record<string, unknown>;
}

interface ExperimentSummary {
  id: string;
  created_at?: string;
  goal_id: string;
  run_id?: string | null;
  seed: number;
  plan_digest?: string;
  summary?: RobustSummary;
  reproducible?: boolean;
  distributions_tested?: string[];
  result_digest?: string;
}

interface ReplayResult {
  schema: string;
  experiment_id: string;
  goal_id: string;
  plan_digest?: string;
  seed: number;
  replayed_at?: string;
  available: boolean;
  cases_compared: number;
  mismatches: unknown[];
  declared_cases_compared?: number;
  declared_mismatches?: unknown[];
  reproducible: boolean;
  replay_worker?: { pid?: number; sandbox_ok?: boolean; wall_ms?: number };
  perturbed_result_digest?: string;
  declared_result_digest?: string;
  note?: string;
  errors?: string[];
}

export default function RobustnessLab() {
  const [goals, setGoals] = useState<GoalLite[]>([]);
  const [experiments, setExperiments] = useState<ExperimentSummary[]>([]);
  const [bootError, setBootError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [goalId, setGoalId] = useState('csv_parse');
  const [seed, setSeed] = useState('');
  const [perCategory, setPerCategory] = useState(4);
  const [current, setCurrent] = useState<RobustExperiment | null>(null);
  const [replay, setReplay] = useState<ReplayResult | null>(null);

  const loadList = useCallback(async () => {
    const res = await getJSON<{ experiments: ExperimentSummary[] }>('/api/v3/robustness/experiments');
    setExperiments(res.experiments || []);
    return res.experiments || [];
  }, []);

  const boot = useCallback(async () => {
    try {
      const [g] = await Promise.all([
        getJSON<{ goals: GoalLite[] }>('/api/v3/universal/goals'),
        loadList(),
      ]);
      setGoals(g.goals || []);
      setBootError(null);
    } catch (err) {
      setBootError(parseError(err));
    }
  }, [loadList]);

  useEffect(() => {
    void boot();
  }, [boot]);

  const openExperiment = async (id: string) => {
    setBusy(`load:${id}`);
    setActionError(null);
    setNote(null);
    setReplay(null);
    try {
      const rec = await getJSON<RobustExperiment>(`/api/v3/robustness/experiments/${encodeURIComponent(id)}`);
      setCurrent(rec);
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const runExperiment = async () => {
    setBusy('run');
    setActionError(null);
    setNote(null);
    setReplay(null);
    try {
      const body: Record<string, unknown> = { goal_id: goalId, per_category: perCategory };
      if (seed.trim() !== '') {
        const n = Number(seed);
        if (!Number.isInteger(n) || n < 0) {
          setActionError('Seed must be a non-negative integer (or blank for a fresh random seed).');
          setBusy(null);
          return;
        }
        body.seed = n;
      }
      const out = await postJSON<RobustExperiment>('/api/v3/robustness/run', body);
      setCurrent(out);
      setNote(`Robustness experiment ${out.id} finished with seed ${out.seed}.`);
      await loadList();
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const replayExperiment = async () => {
    if (!current) return;
    setBusy('replay');
    setActionError(null);
    setNote(null);
    try {
      const out = await postJSON<ReplayResult>(`/api/v3/robustness/experiments/${encodeURIComponent(current.id)}/replay`, {});
      setReplay(out);
      setNote(out.reproducible ? 'Deterministic replay matched the recorded experiment.' : 'Replay did not reproduce the recorded experiment.');
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const categories = current ? Object.entries(current.categories || {}) : [];

  return (
    <div className="page-shell v3-page">
      <V3Header
        kicker="MORI 3.0 · Robustness Laboratory"
        title={
          <>
            Probe the verified plan with noise,
            <br />
            <em>missing data, outliers and fresh seeds — and replay it.</em>
          </>
        }
        lede="Every robustness experiment records its exact seed, mutation plan, per-category pass rates with Wilson confidence intervals, failure categories and a fresh-worker deterministic replay. Results are scoped to the tested distributions."
      />

      {bootError && <ErrorBox message={bootError} onRetry={() => void boot()} />}
      {actionError && <ErrorBox message={actionError} />}
      {note && <Notice tone={note.includes('did not') ? 'bad' : 'ok'}>{note}</Notice>}

      <div className="v3-stack" style={{ marginTop: 14 }}>
        <Panel
          title="Configure a robustness experiment"
          subtitle="The goal's stored verified plan (or a fresh discovery run if none is stored) is executed against deterministic generated perturbations in isolated workers."
        >
          <div className="v3-form">
            <div className="v3-form-row">
              <div className="v3-field">
                <label htmlFor="v3-rob-goal">Goal</label>
                <select id="v3-rob-goal" className="v3-select" value={goalId} onChange={(e) => setGoalId(e.target.value)}>
                  {goals.map((g) => (
                    <option key={g.goal_id} value={g.goal_id}>
                      {g.goal_id} — {g.title}
                    </option>
                  ))}
                </select>
              </div>
              <div className="v3-field v3-field--narrow">
                <label htmlFor="v3-rob-seed">Seed (optional)</label>
                <input
                  id="v3-rob-seed"
                  className="v3-input"
                  inputMode="numeric"
                  value={seed}
                  onChange={(e) => setSeed(e.target.value)}
                  placeholder="fresh random"
                />
              </div>
              <div className="v3-field v3-field--narrow">
                <label htmlFor="v3-rob-percat">Cases per category</label>
                <select id="v3-rob-percat" className="v3-select" value={perCategory} onChange={(e) => setPerCategory(Number(e.target.value))}>
                  {[1, 2, 4, 6, 8, 12].map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              </div>
              <div className="v3-actions">
                <button type="button" className="btn btn--primary" onClick={() => void runExperiment()} disabled={busy !== null || !goalId}>
                  {busy === 'run' ? (
                    <>
                      <FlaskConical size={15} className="spin" /> Running perturbations…
                    </>
                  ) : (
                    <>
                      <Play size={15} /> Run robustness experiment
                    </>
                  )}
                </button>
              </div>
            </div>
            <p className="v3-small">
              Categories tested: fresh_seed, noise, outlier, boundary, missing_data and distribution_shift (availability depends on what
              the goal's generators can perturb). All execution happens in the same restricted subprocess boundary used for verification.
            </p>
          </div>
        </Panel>

        <div className="v3-grid v3-grid--2" style={{ alignItems: 'start' }}>
          <Panel
            title="Experiment history"
            subtitle={`${experiments.length} stored experiment(s)`}
            actions={
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => void loadList()} disabled={busy !== null}>
                <RefreshCw size={13} /> Refresh
              </button>
            }
          >
            {experiments.length === 0 ? (
              <Empty title="No robustness experiments yet.">
                Run one above to inspect pass rates, failure categories and reproducibility.
              </Empty>
            ) : (
              <div className="v3-card-list">
                {experiments.map((e) => (
                  <button
                    key={e.id}
                    type="button"
                    className={cx('v3-item v3-item--selectable', current?.id === e.id && 'v3-item--active')}
                    onClick={() => void openExperiment(e.id)}
                  >
                    <div className="v3-item__head">
                      <span className="v3-item__title">
                        {e.goal_id}{' '}
                        <span className="v3-small">· seed {e.seed}</span>
                      </span>
                      <Badge tone={e.reproducible ? 'ok' : 'bad'}>{e.reproducible ? 'reproducible' : 'not reproduced'}</Badge>
                    </div>
                    <div className="v3-item__meta">
                      <span className="v3-mono">{e.id}</span>
                      {e.summary && (
                        <Badge tone={e.summary.failed > 0 ? 'warn' : 'ok'}>
                          {e.summary.passed}/{e.summary.cases_executed} passed
                        </Badge>
                      )}
                      {busy === `load:${e.id}` && <span className="v3-small">loading…</span>}
                    </div>
                    {e.summary && (
                      <span className="v3-small">
                        pass rate {pct(e.summary.pass_rate)} · CI {ci(e.summary.wilson_95_ci)}
                      </span>
                    )}
                  </button>
                ))}
              </div>
            )}
          </Panel>

          {current ? (
            <div className="v3-stack">
              <Panel
                title="Experiment result"
                subtitle={`${current.schema} · ${current.goal_title || current.goal_id}`}
                actions={
                  <>
                    <Badge tone={current.summary.failed === 0 ? 'ok' : 'warn'}>
                      {current.summary.passed}/{current.summary.cases_executed} passed
                    </Badge>
                    <button
                      type="button"
                      className="btn btn--ghost btn--sm"
                      onClick={() => void replayExperiment()}
                      disabled={busy !== null}
                    >
                      {busy === 'replay' ? (
                        <Loading label="Replaying…" />
                      ) : (
                        <>
                          <Repeat size={13} /> Deterministic replay
                        </>
                      )}
                    </button>
                    <button
                      type="button"
                      className="btn btn--ghost btn--sm"
                      onClick={() => downloadJSON(`${current.id}.json`, current)}
                    >
                      <Download size={13} /> JSON
                    </button>
                  </>
                }
              >
                <div className="v3-stat-grid">
                  <div className="v3-stat">
                    <div className="v3-stat__label">Cases executed</div>
                    <div className="v3-stat__value">{current.summary.cases_executed}</div>
                    <div className="v3-stat__sub">{current.summary.cases_generated} generated</div>
                  </div>
                  <div className="v3-stat">
                    <div className="v3-stat__label">Pass rate</div>
                    <div className="v3-stat__value">{pct(current.summary.pass_rate)}</div>
                    <div className="v3-stat__sub">Wilson 95% CI {ci(current.summary.wilson_95_ci)}</div>
                  </div>
                  <div className="v3-stat">
                    <div className="v3-stat__label">Failures</div>
                    <div className="v3-stat__value">{current.summary.failed}</div>
                    <div className="v3-stat__sub">
                      {Object.keys(current.summary.failure_categories || {}).length > 0
                        ? Object.entries(current.summary.failure_categories)
                            .map(([k, v]) => `${k}: ${v}`)
                            .join(' · ')
                        : 'no failure categories'}
                    </div>
                  </div>
                  <div className="v3-stat">
                    <div className="v3-stat__label">Fresh-worker replay</div>
                    <div className="v3-stat__value">{current.reproducibility.reproducible ? 'reproduced' : 'failed'}</div>
                    <div className="v3-stat__sub">
                      PID {current.reproducibility.original_worker_pid ?? '—'} → {current.reproducibility.rerun_worker_pid ?? '—'}
                    </div>
                  </div>
                </div>

                <Kv
                  items={[
                    { label: 'Experiment id', value: <span className="v3-mono">{current.id}</span> },
                    { label: 'Goal', value: `${current.goal_id}${current.goal_title ? ` · ${current.goal_title}` : ''}` },
                    { label: 'Seed', value: String(current.seed) },
                    { label: 'Run id', value: current.run_id || '—' },
                    { label: 'Plan sequence', value: (current.plan_sequence || []).join(' → ') || '—' },
                    { label: 'Plan digest', value: <span className="v3-mono">{current.plan_digest}</span> },
                    { label: 'Distributions tested', value: (current.distributions_tested || []).join(', ') || '—' },
                    { label: 'Result digest', value: <span className="v3-mono">{String((current as unknown as { result_digest?: string }).result_digest || '—')}</span> },
                  ]}
                />

                {replay && (
                  <Notice tone={replay.reproducible ? 'ok' : 'bad'}>
                    <strong>Replay {replay.reproducible ? 'matched' : 'mismatched'}.</strong> {replay.cases_compared} perturbed case(s) and{' '}
                    {replay.declared_cases_compared ?? 0} declared case(s) compared · {replay.mismatches.length} mismatch(es)
                    {replay.replay_worker?.pid ? ` · replay worker PID ${replay.replay_worker.pid}` : ''}
                    {replay.replay_worker?.sandbox_ok === false ? ' · worker sandbox failed' : ''}
                    <pre className="v3-markdown" style={{ marginTop: 8, maxHeight: 200 }}>
                      {JSON.stringify(replay, null, 2)}
                    </pre>
                  </Notice>
                )}

                <div className="v3-table-wrap">
                  <table className="v3-table">
                    <thead>
                      <tr>
                        <th>Category</th>
                        <th>Executed</th>
                        <th>Passed</th>
                        <th>Failed</th>
                        <th>Pass rate</th>
                        <th>Wilson 95% CI</th>
                        <th>Failure categories</th>
                        <th>Mutations</th>
                      </tr>
                    </thead>
                    <tbody>
                      {categories.map(([name, cat]) => (
                        <tr key={name}>
                          <td>
                            <strong>{name}</strong>
                            {!cat.available && <div className="v3-small">unavailable for this goal</div>}
                            {cat.note && <div className="v3-small">{cat.note}</div>}
                          </td>
                          <td className="is-num">{cat.executed}</td>
                          <td className="is-num">{cat.passed}</td>
                          <td className="is-num">{cat.failed}</td>
                          <td className="is-num">{pct(cat.pass_rate)}</td>
                          <td className="is-num">{ci(cat.wilson_95_ci)}</td>
                          <td>
                            {Object.keys(cat.failure_categories || {}).length > 0
                              ? Object.entries(cat.failure_categories)
                                  .map(([k, v]) => `${k}: ${v}`)
                                  .join(', ')
                              : '—'}
                          </td>
                          <td className="is-num">{Array.isArray(cat.mutations) ? cat.mutations.length : 0}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {categories.some(([, c]) => (c.cases || []).some((x) => !x.passed)) && (
                  <Fold summary="Failed cases and counterexamples" defaultOpen>
                    <div className="v3-card-list">
                      {categories.flatMap(([name, cat]) =>
                        (cat.cases || [])
                          .filter((c) => !c.passed)
                          .map((c) => (
                            <div key={`${name}-${c.case_id}`} className="v3-item">
                              <div className="v3-item__head">
                                <span className="v3-item__title">
                                  {name} · {c.title || c.case_id}
                                </span>
                                <Badge tone="bad">{c.failure_category || c.error_type || 'failed'}</Badge>
                              </div>
                              <p className="v3-small v3-mono">{c.case_id}</p>
                              {c.error && <p className="v3-muted">{c.error}</p>}
                              {c.failed_checks && c.failed_checks.length > 0 && <p className="v3-small">Failed checks: {c.failed_checks.join(', ')}</p>}
                              {c.counterexamples && c.counterexamples.length > 0 && <CodeBlock value={c.counterexamples} maxHeight={160} />}
                            </div>
                          )),
                      )}
                    </div>
                  </Fold>
                )}

                <Fold summary={`All generated cases (${current.summary.cases_generated})`}>
                  <CodeBlock value={categories.flatMap(([, c]) => c.cases || [])} maxHeight={300} />
                </Fold>
                <Fold summary="Plan, environment & worker details">
                  <CodeBlock value={{ plan: current.plan, environment: current.environment, reproducibility: current.reproducibility }} maxHeight={300} />
                </Fold>
              </Panel>
            </div>
          ) : (
            <Panel title="Experiment detail">
              <Empty title="No experiment selected.">
                Run a new robustness experiment or select one from the history list to inspect its generated cases, failure categories and
                replay controls.
              </Empty>
            </Panel>
          )}
        </div>

        {current && (
          <Panel title="Scope, cross-platform status & limitations">
            <Notice tone="warn">
              <strong>Cross-platform reproducibility is unavailable here.</strong>{' '}
              {current.cross_platform_reproducibility?.reason ||
                'Only one operating system/architecture was executed in this environment; cross-platform replication is not inferred.'}
            </Notice>
            <div className="v3-grid v3-grid--2">
              <div className="v3-stack" style={{ gap: 6 }}>
                <div className="v3-label">Experiment limitations</div>
                <Bullets items={current.limitations} />
              </div>
              <div className="v3-stack" style={{ gap: 6 }}>
                <div className="v3-label">Explicit non-claims</div>
                <Bullets items={current.explicit_non_claims} />
              </div>
            </div>
            {current.unavailable !== undefined && current.unavailable !== null && (
              <Fold summary="Unavailable probes">
                <CodeBlock value={current.unavailable} maxHeight={180} />
              </Fold>
            )}
          </Panel>
        )}
      </div>
    </div>
  );
}
