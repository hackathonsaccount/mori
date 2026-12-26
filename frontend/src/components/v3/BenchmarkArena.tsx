import { useCallback, useEffect, useMemo, useState } from 'react';
import { BarChart3, Download, Play, TriangleAlert } from 'lucide-react';
import { getJSON, postJSON } from '../../api';
import { cx } from '../../lib';
import { Badge, Bullets, Empty, ErrorBox, Fold, Kv, Loading, Notice, Panel, parseError, pct, V3Header, ci, downloadJSON, downloadText } from './shared';

const METHODS = [
  { id: 'mori', label: 'MORI' },
  { id: 'manual_predefined', label: 'Manual reference' },
  { id: 'surface_graph_search', label: 'Surface graph search' },
  { id: 'workflow_orchestration', label: 'Workflow orchestration' },
  { id: 'llm_tool_selection', label: 'LLM tool selection' },
  { id: 'llm_assisted_planning', label: 'LLM-assisted planning' },
  { id: 'coding_agent', label: 'Coding agent' },
];

interface ArenaGoal {
  goal_id?: string;
  id?: string;
  title: string;
  domain?: string;
  cases_total?: number;
}

interface ArenaAggregate {
  method: string;
  name: string;
  kind: string;
  available: boolean;
  unavailable_reason?: string | null;
  trials: number;
  goals_total: number;
  goal_trials_total: number;
  goal_trials_available: number;
  goal_trials_verified: number;
  completion_rate: number | null;
  completion_wilson_95_ci?: number[] | null;
  goals_solved_unique: number;
  goals_solved_ids: string[];
  tests_passed: number;
  tests_total: number;
  correctness_rate: number | null;
  correctness_wilson_95_ci?: number[] | null;
  invalid_plan_rate: number | null;
  false_positive_rate: number | null;
  search_states_mean: number | null;
  search_ms_mean: number | null;
  latency_total_ms_mean: number | null;
  latency_total_ms_median: number | null;
  latency_total_ms_p95: number | null;
  llm_tokens_total: number | null;
  estimated_cost_usd_total: number | null;
  reproducibility?: { rate: number | null; goals_with_repeated_trials?: number; note?: string };
  generalisation?: {
    context_suites?: { passed: number; total: number; rate: number; wilson_95_ci?: number[] };
    hidden_suites?: { passed: number; total: number; rate: number; wilson_95_ci?: number[] };
    adversarial_suite?: { passed: number; total: number; rate: number; wilson_95_ci?: number[] };
    visible_only_false_positives?: number;
  };
  certified_emergence?: {
    certified_goal_trials: number;
    certified_goals_unique: number;
    latent_goals_unique: number;
    composed_goal_trials: number;
    certified_emergence_rate: number | null;
    note?: string;
  };
  failure_analysis?: {
    counts: Record<string, number>;
    failed_goal_trials: number;
    sample_counterexamples?: unknown[];
  };
  validator_detection_rate?: number | null;
}

interface ArenaRow {
  method: string;
  goal_id: string;
  goal_title: string;
  goal_short_title: string;
  goal_family: string;
  available: boolean;
  verified: boolean;
  visible_only_success?: boolean;
  classification: string;
  certified?: boolean;
  tests_passed: number;
  tests_total: number;
  pass_rate?: number | null;
  suites?: Record<string, { passed: number; total: number }>;
  total_ms?: number | null;
  search_ms?: number | null;
  states_expanded?: number | null;
  failures?: unknown[];
  notes?: string | null;
  trial?: number;
}

interface ArenaResult {
  schema: string;
  generated_at: string;
  runner_wall_s: number;
  notes?: string;
  configuration: {
    goals: string[] | null;
    methods: string[];
    trials: number;
    llm_provider: string;
    llm_model?: string | null;
    skip_llm: boolean;
    same_validators_for_all_methods?: boolean;
    same_cases_for_all_methods?: boolean;
    repeated_trials?: number;
  };
  goals: ArenaGoal[];
  methods: { id: string; name: string; kind: string; description?: string; boundary?: string }[];
  aggregate: ArenaAggregate[];
  rows: ArenaRow[];
  per_domain: Record<string, Record<string, { goal_trials: number; available: number; verified: number; completion_rate: number | null; correctness_rate: number | null }>>;
  baseline_comparison: {
    available: boolean;
    reason?: string;
    baseline_path?: string;
    baseline_schema?: string;
    baseline_generated_at?: string;
    baseline_mori_version?: string;
    baseline_scope?: { goals: number; rows: number };
    matched_by_method?: Record<
      string,
      { matched_goal_trials: number; regression_count: number; improvement_count: number; unchanged: number; has_regressions: boolean; regressions: unknown[] }
    >;
    total_regressions?: number;
    scope_note?: string;
  };
  raw_files: { method: string; goal_id: string; file: string }[];
  raw_logs_directory?: string;
  environment?: Record<string, unknown>;
  limitations?: string[];
  explicit_non_claims?: string[];
}

interface LatestResponse {
  ok: boolean;
  available: boolean;
  message?: string;
  result?: ArenaResult;
  report_markdown?: string;
}

export default function BenchmarkArena() {
  const [latest, setLatest] = useState<LatestResponse | null>(null);
  const [goals, setGoals] = useState<ArenaGoal[]>([]);
  const [bootError, setBootError] = useState<string | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [scope, setScope] = useState<'core' | 'one' | 'all'>('core');
  const [oneGoal, setOneGoal] = useState('audit');
  const [methods, setMethods] = useState<string[]>(['mori', 'manual_predefined', 'surface_graph_search', 'workflow_orchestration']);
  const [trials, setTrials] = useState(1);
  const [skipLlm, setSkipLlm] = useState(true);
  const [provider, setProvider] = useState('auto');
  const [model, setProviderModel] = useState('');
  const [notes, setNotes] = useState('');
  const [selMethod, setSelMethod] = useState('mori');
  const [selRowMethod, setSelRowMethod] = useState('mori');

  const load = useCallback(async () => {
    try {
      const [l, g] = await Promise.all([
        getJSON<LatestResponse>('/api/v3/arena/latest'),
        getJSON<{ goals: ArenaGoal[] }>('/api/v3/universal/goals'),
      ]);
      setLatest(l);
      setGoals(g.goals || []);
      setBootError(null);
    } catch (err) {
      setBootError(parseError(err));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const toggleMethod = (id: string) => {
    setMethods((prev) => (prev.includes(id) ? prev.filter((m) => m !== id) : [...prev, id]));
  };

  const run = async () => {
    setBusy(true);
    setRunError(null);
    try {
      const payload: Record<string, unknown> = {
        methods,
        trials,
        skip_llm: skipLlm,
        notes,
      };
      if (scope === 'core') {
        payload.goals = null;
        payload.include_extended = false;
      } else if (scope === 'one') {
        payload.goals = [oneGoal];
        payload.include_extended = false;
      } else {
        payload.goals = null;
        payload.include_extended = true;
      }
      if (!skipLlm) {
        payload.provider = provider;
        if (model.trim()) payload.model = model.trim();
      }
      const out = await postJSON<ArenaResult>('/api/v3/arena/run', payload);
      setLatest({ ok: true, available: true, result: out });
    } catch (err) {
      setRunError(parseError(err));
    } finally {
      setBusy(false);
    }
  };

  const result = latest?.available ? latest.result : undefined;
  const agg = result?.aggregate || [];
  const selAgg = agg.find((a) => a.method === selMethod) || agg[0];
  const domains = useMemo(() => {
    const set = new Set<string>();
    if (result) {
      for (const byMethod of Object.values(result.per_domain || {})) {
        for (const d of Object.keys(byMethod || {})) set.add(d);
      }
    }
    return [...set].sort();
  }, [result]);
  const rowMethods = useMemo(() => [...new Set((result?.rows || []).map((r) => r.method))], [result]);
  const shownRows = useMemo(() => (result?.rows || []).filter((r) => r.method === selRowMethod), [result, selRowMethod]);

  useEffect(() => {
    if (result && !rowMethods.includes(selRowMethod)) setSelRowMethod(rowMethods[0] || 'mori');
  }, [result, rowMethods, selRowMethod]);

  return (
    <div className="page-shell v3-page">
      <V3Header
        kicker="MORI 3.0 · Benchmark Arena"
        title={
          <>
            Every method gets the same cases,
            <br />
            <em>the same validators and the same budget.</em>
          </>
        }
        lede="Run MORI against surface graph search, workflow orchestration, LLM baselines, a coding-agent baseline and a manual reference upper bound. Unavailable baselines are recorded with their real reason — never filled in."
      />

      {bootError && <ErrorBox message={bootError} onRetry={() => void load()} />}

      <div className="v3-stack">
        <Panel
          title="Configure an arena run"
          subtitle="MORI 2.0 baseline comparisons come from benchmark/results/mori2_full/latest.json; regressions are reported, not hidden."
        >
          <div className="v3-form">
            <div className="v3-form-row">
              <div className="v3-field">
                <label htmlFor="v3-arena-scope">Goal scope</label>
                <select
                  id="v3-arena-scope"
                  className="v3-select"
                  value={scope}
                  onChange={(e) => setScope(e.target.value as 'core' | 'one' | 'all')}
                >
                  <option value="core">Core 4 goals (fastest)</option>
                  <option value="one">Single goal</option>
                  <option value="all">All extended goals (slow)</option>
                </select>
              </div>
              {scope === 'one' && (
                <div className="v3-field">
                  <label htmlFor="v3-arena-goal">Goal</label>
                  <select id="v3-arena-goal" className="v3-select" value={oneGoal} onChange={(e) => setOneGoal(e.target.value)}>
                    {goals.map((g) => (
                      <option key={g.goal_id} value={g.goal_id}>
                        {g.goal_id} — {g.title}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              <div className="v3-field v3-field--narrow">
                <label htmlFor="v3-arena-trials">Repeated trials</label>
                <select id="v3-arena-trials" className="v3-select" value={trials} onChange={(e) => setTrials(Number(e.target.value))}>
                  {[1, 2, 3, 5].map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <div className="v3-label" style={{ marginBottom: 6 }}>
                Baselines and methods
              </div>
              <div className="v3-chip-row">
                {METHODS.map((m) => (
                  <label key={m.id} className={cx('v3-chip', methods.includes(m.id) && 'v3-chip--on')} style={{ cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={methods.includes(m.id)}
                      onChange={() => toggleMethod(m.id)}
                      style={{ marginRight: 4 }}
                    />
                    {m.label}
                  </label>
                ))}
              </div>
            </div>

            <div className="v3-form-row">
              <label className="v3-checkbox">
                <input type="checkbox" checked={skipLlm} onChange={(e) => setSkipLlm(e.target.checked)} />
                Skip LLM / coding-agent model calls (safe offline default)
              </label>
              {!skipLlm && (
                <>
                  <div className="v3-field v3-field--narrow">
                    <label htmlFor="v3-arena-provider">LLM provider</label>
                    <select id="v3-arena-provider" className="v3-select" value={provider} onChange={(e) => setProvider(e.target.value)}>
                      <option value="auto">Auto</option>
                      <option value="deepseek">DeepSeek</option>
                      <option value="openai_compatible">OpenAI-compatible</option>
                      <option value="ollama">Ollama</option>
                    </select>
                  </div>
                  <div className="v3-field">
                    <label htmlFor="v3-arena-model">Model override (optional)</label>
                    <input
                      id="v3-arena-model"
                      className="v3-input"
                      value={model}
                      onChange={(e) => setProviderModel(e.target.value)}
                      placeholder="provider default"
                    />
                  </div>
                </>
              )}
            </div>
            {!skipLlm && (
              <Notice tone="warn">
                Enabling LLM baselines may make paid network calls using credentials configured in the server environment. No API key is
                ever displayed or sent to the browser.
              </Notice>
            )}
            <div className="v3-field">
              <label htmlFor="v3-arena-notes">Run notes</label>
              <input
                id="v3-arena-notes"
                className="v3-input"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="e.g. local verification run"
              />
            </div>
            <div className="v3-actions">
              <button
                type="button"
                className="btn btn--primary"
                onClick={() => void run()}
                disabled={busy || methods.length === 0 || (scope === 'one' && !oneGoal)}
              >
                {busy ? <><BarChart3 size={15} className="spin" /> Running arena…</> : <><Play size={15} /> Run benchmark arena</>}
              </button>
              {busy && <span className="v3-small">Running {trials * (scope === 'core' ? 4 : scope === 'all' ? 48 : 1) * methods.length} goal-trials locally. This can take a while.</span>}
            </div>
            {runError && <ErrorBox message={runError} />}
          </div>
        </Panel>

        {latest && !latest.available && (
          <Empty title="No Benchmark Arena run recorded yet.">
            {latest.message || 'Configure a run above. Results come only from a real execution on this machine.'}
          </Empty>
        )}

        {result && (
          <>
            <Panel
              title="Arena aggregate"
              subtitle={`${result.schema} · generated ${result.generated_at} · wall ${result.runner_wall_s}s`}
              actions={
                <>
                  <Badge tone="info">{result.configuration.trials} trial(s)</Badge>
                  <Badge tone={result.configuration.skip_llm ? 'neutral' : 'warn'}>
                    {result.configuration.skip_llm ? 'LLM skipped' : `LLM: ${result.configuration.llm_provider}`}
                  </Badge>
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => downloadJSON('mori-arena-latest.json', result)}>
                    <Download size={13} /> Result JSON
                  </button>
                </>
              }
            >
              <div className="v3-table-wrap">
                <table className="v3-table">
                  <thead>
                    <tr>
                      <th>Method</th>
                      <th>Available</th>
                      <th>Completion</th>
                      <th>Correctness</th>
                      <th>Certified goals</th>
                      <th>Invalid plan rate</th>
                      <th>False positives</th>
                      <th>Mean latency</th>
                      <th>Cost</th>
                      <th>Failures</th>
                    </tr>
                  </thead>
                  <tbody>
                    {agg.map((a) => (
                      <tr
                        key={a.method}
                        onClick={() => setSelMethod(a.method)}
                        style={{ cursor: 'pointer', background: selAgg?.method === a.method ? 'var(--lavender-wash)' : undefined }}
                      >
                        <td>
                          <strong>{a.method === 'mori' ? 'MORI' : a.name}</strong>
                          <div className="v3-small">{a.method}</div>
                        </td>
                        <td>
                          {a.available ? (
                            <Badge tone="ok">yes</Badge>
                          ) : (
                            <Badge tone="warn" title={a.unavailable_reason || undefined}>
                              unavailable
                            </Badge>
                          )}
                        </td>
                        <td className="is-num">
                          {pct(a.completion_rate)}
                          {a.completion_wilson_95_ci && <div className="v3-small">{ci(a.completion_wilson_95_ci)}</div>}
                        </td>
                        <td className="is-num">
                          {pct(a.correctness_rate)}
                          <div className="v3-small">
                            {a.tests_passed}/{a.tests_total}
                          </div>
                        </td>
                        <td className="is-num">
                          {a.certified_emergence?.certified_goals_unique ?? '—'}
                          <div className="v3-small">{a.goals_solved_unique} goal(s) solved</div>
                        </td>
                        <td className="is-num">{pct(a.invalid_plan_rate)}</td>
                        <td className="is-num">{pct(a.false_positive_rate)}</td>
                        <td className="is-num">
                          {a.latency_total_ms_mean != null ? `${a.latency_total_ms_mean.toFixed(0)} ms` : '—'}
                        </td>
                        <td className="is-num">{a.estimated_cost_usd_total != null ? `$${a.estimated_cost_usd_total.toFixed(2)}` : '—'}</td>
                        <td>
                          {a.failure_analysis && Object.keys(a.failure_analysis.counts || {}).length > 0 ? (
                            <div className="v3-inline-list">
                              {Object.entries(a.failure_analysis.counts).map(([k, v]) => (
                                <Badge key={k} tone="warn">
                                  {k}: {v}
                                </Badge>
                              ))}
                            </div>
                          ) : (
                            <span className="v3-small">none</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {agg.some((a) => !a.available) && (
                <Notice tone="warn">
                  Unavailable methods are counted honestly in failure analysis rather than scored as zero or fabricated:{' '}
                  {agg
                    .filter((a) => !a.available)
                    .map((a) => `${a.method} — ${a.unavailable_reason || 'reason unavailable'}`)
                    .join(' · ')}
                </Notice>
              )}

              {selAgg && (
                <div className="v3-grid v3-grid--2">
                  <div className="v3-stack" style={{ gap: 8 }}>
                    <div className="v3-label">Selected method: {selAgg.name}</div>
                    <Kv
                      items={[
                        { label: 'Kind', value: selAgg.kind },
                        { label: 'Boundary', value: (selAgg as unknown as { boundary?: string }).boundary || '—' },
                        { label: 'Unique solved goals', value: (selAgg.goals_solved_ids || []).join(', ') || '—' },
                        { label: 'Reproducibility', value: selAgg.reproducibility?.rate != null ? pct(selAgg.reproducibility.rate) : selAgg.reproducibility?.note || '—' },
                        { label: 'Visible-only false positives', value: selAgg.generalisation ? String(selAgg.generalisation.visible_only_false_positives ?? 0) : '—' },
                        {
                          label: 'Certified emergence',
                          value: selAgg.certified_emergence
                            ? `${selAgg.certified_emergence.certified_goal_trials}/${selAgg.goal_trials_total} trials certified · ${selAgg.certified_emergence.latent_goals_unique} latent goal(s)`
                            : '—',
                        },
                        { label: 'Validator mutant detection', value: selAgg.validator_detection_rate != null ? pct(selAgg.validator_detection_rate) : '—' },
                        { label: 'Search states mean', value: selAgg.search_states_mean != null ? selAgg.search_states_mean.toFixed(1) : '—' },
                        { label: 'LLM tokens total', value: selAgg.llm_tokens_total != null ? String(selAgg.llm_tokens_total) : '—' },
                      ]}
                    />
                  </div>
                  <div className="v3-stack" style={{ gap: 8 }}>
                    <div className="v3-label">Generalisation suites (selected method)</div>
                    {selAgg.generalisation ? (
                      <div className="v3-stat-grid">
                        {[
                          ['Visible suite', selAgg.generalisation.context_suites],
                          ['Held-out suite', selAgg.generalisation.hidden_suites],
                          ['Adversarial suite', selAgg.generalisation.adversarial_suite],
                        ].map(([label, v]) => {
                          const s = v as { passed: number; total: number; rate: number; wilson_95_ci?: number[] } | undefined;
                          return (
                            <div key={label as string} className="v3-stat">
                              <div className="v3-stat__label">{label as string}</div>
                              <div className="v3-stat__value">{s ? pct(s.rate) : '—'}</div>
                              <div className="v3-stat__sub">{s ? `${s.passed}/${s.total} · ${ci(s.wilson_95_ci)}` : 'n/a'}</div>
                            </div>
                          );
                        })}
                      </div>
                    ) : (
                      <p className="v3-muted">No generalisation breakdown for this method.</p>
                    )}
                    {selAgg.failure_analysis?.sample_counterexamples && selAgg.failure_analysis.sample_counterexamples.length > 0 && (
                      <Fold summary={`Sample counterexamples (${selAgg.failure_analysis.sample_counterexamples.length})`}>
                        <Bullets items={selAgg.failure_analysis.sample_counterexamples} />
                      </Fold>
                    )}
                  </div>
                </div>
              )}
            </Panel>

            <Panel title="Per-domain breakdown" subtitle="Completion and correctness by goal family for every method.">
              <div className="v3-table-wrap">
                <table className="v3-table">
                  <thead>
                    <tr>
                      <th>Method</th>
                      {domains.map((d) => (
                        <th key={d}>{d}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {agg.map((a) => (
                      <tr key={a.method}>
                        <td>
                          <strong>{a.method}</strong>
                        </td>
                        {domains.map((d) => {
                          const cell = result.per_domain?.[a.method]?.[d];
                          return (
                            <td key={d} className="is-num">
                              {cell ? `${pct(cell.completion_rate)} (${cell.verified}/${cell.goal_trials})` : '—'}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>

            <Panel
              title="Per-goal rows"
              subtitle="Raw trial rows: availability, verification, classification, suite outcomes and failures."
              actions={
                <select className="v3-select" value={selRowMethod} onChange={(e) => setSelRowMethod(e.target.value)} aria-label="Method for rows">
                  {rowMethods.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              }
            >
              <div className="v3-table-wrap">
                <table className="v3-table">
                  <thead>
                    <tr>
                      <th>Goal</th>
                      <th>Trial</th>
                      <th>Available</th>
                      <th>Verified</th>
                      <th>Classification</th>
                      <th>Tests</th>
                      <th>Suites (V/H/A)</th>
                      <th>Total ms</th>
                      <th>Failures</th>
                    </tr>
                  </thead>
                  <tbody>
                    {shownRows.map((r, i) => (
                      <tr key={`${r.goal_id}-${r.trial ?? i}`}>
                        <td>
                          <strong>{r.goal_id}</strong>
                          <div className="v3-small">{r.goal_short_title}</div>
                        </td>
                        <td>{r.trial ?? 1}</td>
                        <td>{r.available ? <Badge tone="ok">yes</Badge> : <Badge tone="warn">no</Badge>}</td>
                        <td>{r.verified ? <Badge tone="ok">verified</Badge> : <Badge tone="bad">not verified</Badge>}</td>
                        <td>{r.classification || '—'}</td>
                        <td className="is-num">
                          {r.tests_passed}/{r.tests_total}
                        </td>
                        <td className="is-num">
                          {r.suites
                            ? `${r.suites.visible?.passed ?? 0}/${r.suites.visible?.total ?? 0} · ${r.suites.holdout?.passed ?? 0}/${r.suites.holdout?.total ?? 0} · ${r.suites.adversarial?.passed ?? 0}/${r.suites.adversarial?.total ?? 0}`
                            : '—'}
                        </td>
                        <td className="is-num">{r.total_ms != null ? `${r.total_ms.toFixed(0)}` : '—'}</td>
                        <td>
                          {r.failures && r.failures.length > 0 ? (
                            <Fold summary={`${r.failures.length} failure(s)`}>
                              <Bullets items={r.failures} />
                            </Fold>
                          ) : (
                            <span className="v3-small">none</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>

            <Panel title="Comparison against MORI 2.0 baseline" subtitle={result.baseline_comparison.scope_note || ''}>
              {result.baseline_comparison.available ? (
                <>
                  <Kv
                    items={[
                      { label: 'Baseline schema', value: result.baseline_comparison.baseline_schema || '—' },
                      { label: 'Baseline generated', value: result.baseline_comparison.baseline_generated_at || '—' },
                      { label: 'Baseline MORI version', value: result.baseline_comparison.baseline_mori_version || '—' },
                      { label: 'Baseline scope', value: result.baseline_comparison.baseline_scope ? `${result.baseline_comparison.baseline_scope.goals} goals · ${result.baseline_comparison.baseline_scope.rows} rows` : '—' },
                      { label: 'Total regressions', value: String(result.baseline_comparison.total_regressions ?? 0) },
                    ]}
                  />
                  {result.baseline_comparison.matched_by_method && (
                    <div className="v3-table-wrap">
                      <table className="v3-table">
                        <thead>
                          <tr>
                            <th>Method</th>
                            <th>Matched goal-trials</th>
                            <th>Regressions</th>
                            <th>Improvements</th>
                            <th>Unchanged</th>
                          </tr>
                        </thead>
                        <tbody>
                          {Object.entries(result.baseline_comparison.matched_by_method).map(([method, cmp]) => (
                            <tr key={method}>
                              <td>{method}</td>
                              <td className="is-num">{cmp.matched_goal_trials}</td>
                              <td className="is-num">{cmp.regression_count}</td>
                              <td className="is-num">{cmp.improvement_count}</td>
                              <td className="is-num">{cmp.unchanged}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </>
              ) : (
                <Notice tone="warn">Baseline comparison unavailable: {result.baseline_comparison.reason || 'baseline file not found.'}</Notice>
              )}
            </Panel>

            <Panel title="Report, environment & limitations">
              <div className="v3-actions">
                {latest?.report_markdown && (
                  <button
                    type="button"
                    className="btn btn--ghost btn--sm"
                    onClick={() => downloadText('mori-arena-report.md', latest.report_markdown || '', 'text/markdown')}
                  >
                    <Download size={13} /> Download markdown report
                  </button>
                )}
                {result.raw_logs_directory && <span className="v3-small">Raw logs: {result.raw_logs_directory}</span>}
                <Badge tone="neutral">{result.raw_files.length} raw JSON export(s)</Badge>
              </div>
              <Fold summary="Environment and isolation metadata">
                <Kv
                  items={[
                    { label: 'MORI version', value: String(result.environment?.mori_version ?? '—') },
                    { label: 'Python', value: String(result.environment?.python ?? '—') },
                    { label: 'Platform', value: String(result.environment?.platform ?? '—') },
                    { label: 'Machine', value: String(result.environment?.machine ?? '—') },
                    { label: 'CPU count', value: String(result.environment?.cpu_count ?? '—') },
                    { label: 'LLM available', value: String((result.environment?.llm as Record<string, unknown> | undefined)?.available ?? '—') },
                    { label: 'LLM reason', value: String((result.environment?.llm as Record<string, unknown> | undefined)?.reason ?? '—') },
                    { label: 'Container isolation', value: String((result.environment?.isolation as Record<string, unknown> | undefined)?.container_isolation ?? 'unavailable') },
                  ]}
                />
              </Fold>
              <Fold summary="Limitations">
                <Bullets items={result.limitations} />
              </Fold>
              {latest?.report_markdown && (
                <Fold summary="Markdown report preview">
                  <pre className="v3-markdown">{latest.report_markdown}</pre>
                </Fold>
              )}
              <Fold summary="Explicit non-claims">
                <Bullets items={result.explicit_non_claims} />
              </Fold>
            </Panel>
          </>
        )}
      </div>
    </div>
  );
}
