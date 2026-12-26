import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, Bug, Download, FlaskConical, PlusCircle, ShieldAlert, Wrench } from 'lucide-react';
import { getJSON, postJSON } from '../../api';
import { cx } from '../../lib';
import { Badge, Bullets, CheckRow, CodeBlock, Empty, ErrorBox, Fold, Kv, Loading, Notice, Panel, parseError, pct, V3Header, downloadJSON } from './shared';

interface AciTemplate {
  kind: string;
  title: string;
  summary: string;
  keywords: string[];
  input_type: string;
  output_type: string;
  default_params: Record<string, unknown>;
  preconditions: string[];
  postconditions: string[];
  oracle: string;
}

interface SandboxInfo {
  type: string;
  worker: string;
  restrictions: string[];
  not_claimed: string[];
  timeout_s: number;
  cpu_seconds: number;
}

interface AciCapabilities {
  schema: string;
  version: string;
  lifecycle: string[];
  templates: AciTemplate[];
  sandbox: SandboxInfo;
  limitations?: string[];
}

interface Invention {
  schema: string;
  id: string;
  status: string;
  kind?: string | null;
  objective?: string;
  request?: string;
  created_at?: string;
  component_id?: string | null;
  registered?: boolean;
  registered_at?: string | null;
  component_spec?: Record<string, unknown>;
  params?: Record<string, unknown>;
  source?: string;
  source_digest?: string;
  ast_audit?: { ok: boolean; reasons: string[]; functions?: string[] };
  type_check?: { ok: boolean; type_errors: string[] };
  test_records?: { case_id: string; suite: string; passed: boolean; problems: string[] }[];
  adversarial_records?: { case_id: string; suite: string; passed: boolean; problems: string[] }[];
  mutation_audit?: Record<string, unknown>;
  reproducibility?: Record<string, unknown>;
  ablation?: Record<string, unknown>;
  verification?: Record<string, unknown>;
  trace?: { stage: string; status: string; message: string; details?: Record<string, unknown>; at?: string }[];
  registry?: Record<string, unknown>;
  sandbox?: SandboxInfo;
  classification?: string;
  rejection_reasons?: string[];
  limitations?: string[];
  explicit_non_claims?: string[];
  wall_ms?: number;
}

const EXAMPLES = [
  'Clamp 2x+1 between -10 and 10',
  'Normalize text: lowercase, collapse whitespace and strip punctuation',
  'Filter scores above 0.5 and keep the top 3',
  'Write a sonnet about the sea',
];

export default function AutonomousInvention() {
  const [caps, setCaps] = useState<AciCapabilities | null>(null);
  const [inventions, setInventions] = useState<Invention[]>([]);
  const [bootError, setBootError] = useState<string | null>(null);
  const [request, setRequest] = useState(EXAMPLES[0]);
  const [kind, setKind] = useState('');
  const [busy, setBusy] = useState<'invent' | 'load' | 'gap' | 'failures' | null>(null);
  const [inventError, setInventError] = useState<string | null>(null);
  const [current, setCurrent] = useState<Invention | null>(null);

  const [goals, setGoals] = useState<{ goal_id: string; title: string }[]>([]);
  const [gapGoal, setGapGoal] = useState('text_normalize');
  const [gapResult, setGapResult] = useState<Record<string, unknown> | null>(null);
  const [runId, setRunId] = useState('');
  const [runs, setRuns] = useState<{ id: string; goal_id: string; goal_short_title: string; classification: string }[]>([]);
  const [failureResult, setFailureResult] = useState<Record<string, unknown> | null>(null);
  const [toolError, setToolError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [c, inv, g, r] = await Promise.all([
        getJSON<AciCapabilities>('/api/v3/acie/capabilities'),
        getJSON<{ inventions: Invention[] }>('/api/v3/acie/inventions'),
        getJSON<{ goals: { goal_id: string; title: string }[] }>('/api/v3/universal/goals'),
        getJSON<{ runs: { id: string; goal_id: string; goal_short_title: string; classification: string }[] }>('/api/runs?limit=20'),
      ]);
      setCaps(c);
      setInventions(inv.inventions || []);
      setGoals(g.goals || []);
      setRuns(r.runs || []);
      setBootError(null);
    } catch (err) {
      setBootError(parseError(err));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const invent = async () => {
    setBusy('invent');
    setInventError(null);
    try {
      const payload: Record<string, unknown> = { request };
      if (kind.trim()) payload.kind = kind.trim();
      const out = await postJSON<Invention>('/api/v3/acie/invent', payload);
      setCurrent(out);
      void load();
    } catch (err) {
      setInventError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const openDetail = async (id: string) => {
    setBusy('load');
    setInventError(null);
    try {
      setCurrent(await getJSON<Invention>(`/api/v3/acie/inventions/${encodeURIComponent(id)}`));
    } catch (err) {
      setInventError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const analyzeGap = async () => {
    setBusy('gap');
    setToolError(null);
    try {
      setGapResult(await postJSON<Record<string, unknown>>('/api/v3/acie/gap', { goal_id: gapGoal }));
    } catch (err) {
      setToolError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const analyzeFailures = async () => {
    setBusy('failures');
    setToolError(null);
    try {
      setFailureResult(await postJSON<Record<string, unknown>>('/api/v3/acie/failures', { run_id: runId }));
    } catch (err) {
      setToolError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="page-shell v3-page">
      <V3Header
        kicker="MORI 3.0 · Autonomous Invention"
        title={
          <>
            When no capability exists,
            <br />
            <em>propose one — then try to break it.</em>
          </>
        }
        lede="ACIE detects capability gaps, maps them to bounded component templates, generates code, and independently tests it inside a fresh restricted subprocess. Failures stay rejected with their reasons."
      />

      {bootError && <ErrorBox message={bootError} onRetry={() => void load()} />}

      {caps && (
        <>
          <Panel
            title="Invention lifecycle & security boundary"
            subtitle="No promotion without an independent reference oracle, adversarial cases, mutation audit, ablation and fresh-worker reproduction."
            actions={<Badge tone="accent">{caps.templates.length} bounded templates</Badge>}
          >
            <div className="v3-pipeline" aria-label="ACIE lifecycle">
              {caps.lifecycle.map((s) => (
                <span key={s} className="v3-pipeline__step is-done">
                  {s}
                </span>
              ))}
            </div>
            <div className="v3-grid v3-grid--2">
              <div className="v3-stack" style={{ gap: 8 }}>
                <div className="v3-label">Supported template families</div>
                {caps.templates.map((t) => (
                  <div key={t.kind} className="v3-item">
                    <div className="v3-item__head">
                      <span className="v3-item__title">{t.title}</span>
                      <Badge tone="info">{t.kind}</Badge>
                    </div>
                    <p className="v3-muted">{t.summary}</p>
                    <p className="v3-small">
                      {t.input_type} → {t.output_type} · oracle: {t.oracle}
                    </p>
                  </div>
                ))}
              </div>
              <Notice tone="warn">
                <strong>Honest isolation boundary</strong>
                <p style={{ margin: '4px 0' }}>{caps.sandbox.type} · worker {caps.sandbox.worker}</p>
                <ul className="v3-bullets" style={{ marginTop: 6 }}>
                  {caps.sandbox.not_claimed.map((x, i) => (
                    <li key={i}>{x}</li>
                  ))}
                </ul>
                <p className="v3-small" style={{ marginTop: 6 }}>
                  Limits: {caps.sandbox.timeout_s}s wall clock, {caps.sandbox.cpu_seconds}s CPU.
                </p>
              </Notice>
            </div>
          </Panel>

          <div className="v3-stack" style={{ marginTop: 18 }}>
            <Panel
              title="Request a new bounded capability"
              subtitle="Only requests expressible through the reviewed templates can be invented. Everything else is rejected explicitly."
            >
              <div className="v3-form">
                <div className="v3-field">
                  <label htmlFor="v3-acie-request">Capability request</label>
                  <textarea
                    id="v3-acie-request"
                    className="v3-textarea"
                    rows={3}
                    value={request}
                    onChange={(e) => setRequest(e.target.value)}
                    placeholder="e.g. Clamp 2x+1 between -10 and 10"
                  />
                </div>
                <div className="v3-chip-row">
                  {EXAMPLES.map((ex) => (
                    <button key={ex} type="button" className="v3-chip" onClick={() => setRequest(ex)}>
                      {ex}
                    </button>
                  ))}
                </div>
                <div className="v3-form-row">
                  <div className="v3-field v3-field--narrow">
                    <label htmlFor="v3-acie-kind">Template (optional)</label>
                    <select id="v3-acie-kind" className="v3-select" value={kind} onChange={(e) => setKind(e.target.value)}>
                      <option value="">Detect from request</option>
                      {caps.templates.map((t) => (
                        <option key={t.kind} value={t.kind}>
                          {t.kind}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="v3-actions">
                    <button
                      type="button"
                      className="btn btn--primary"
                      onClick={() => void invent()}
                      disabled={busy !== null || !request.trim()}
                    >
                      {busy === 'invent' ? <><FlaskConical size={15} className="spin" /> Proposing & testing…</> : <><Wrench size={15} /> Propose, verify & register</>}
                    </button>
                  </div>
                </div>
                {inventError && <ErrorBox message={inventError} />}
              </div>
              {current && <InventionDetail inv={current} />}
            </Panel>

            <Panel title="Invention history" subtitle="Unsuccessful proposals are retained with rejection reasons.">
              {inventions.length === 0 ? (
                <Empty title="No ACIE inventions yet.">
                  Try a bounded request above, such as “Clamp 2x+1 between -10 and 10”.
                </Empty>
              ) : (
                <div className="v3-card-list">
                  {inventions.map((inv) => (
                    <button
                      key={inv.id}
                      type="button"
                      className={cx('v3-item v3-item--selectable', current?.id === inv.id && 'v3-item--active')}
                      onClick={() => void openDetail(inv.id)}
                    >
                      <div className="v3-item__head">
                        <span className="v3-item__title">{inv.objective || inv.request || inv.id}</span>
                        <Badge tone={inv.status === 'REGISTERED' ? 'ok' : 'bad'}>{inv.status}</Badge>
                      </div>
                      <div className="v3-item__meta">
                        <span className="v3-mono">{inv.id}</span>
                        {inv.component_id && <Badge tone="accent">{inv.component_id}</Badge>}
                        {inv.kind && <Badge tone="neutral">{inv.kind}</Badge>}
                        {busy === 'load' && <span className="v3-small">loading…</span>}
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </Panel>

            <div className="v3-grid v3-grid--2">
              <Panel
                title="Capability gap analysis"
                subtitle="Static type search: which goal types cannot be bridged by existing operators?"
              >
                <div className="v3-form-row">
                  <div className="v3-field">
                    <label htmlFor="v3-gap-goal">Goal</label>
                    <select id="v3-gap-goal" className="v3-select" value={gapGoal} onChange={(e) => setGapGoal(e.target.value)}>
                      {goals.map((g) => (
                        <option key={g.goal_id} value={g.goal_id}>
                          {g.goal_id} — {g.title}
                        </option>
                      ))}
                    </select>
                  </div>
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => void analyzeGap()} disabled={busy !== null}>
                    {busy === 'gap' ? <Loading label="Searching…" /> : <><Bug size={14} /> Analyze gap</>}
                  </button>
                </div>
                {gapResult && (
                  <div className="v3-stack" style={{ gap: 8 }}>
                    <div className="v3-statusline">
                      <Badge tone={gapResult.reachable_without_new_component ? 'ok' : 'warn'}>
                        reachable: {String(gapResult.reachable_without_new_component)}
                      </Badge>
                      <Badge tone="info">{String(gapResult.candidates_found)} candidate sequence(s)</Badge>
                    </div>
                    <p className="v3-muted">{String(gapResult.note || '')}</p>
                    <Fold summary="Static type search details">
                      <CodeBlock value={gapResult} maxHeight={260} />
                    </Fold>
                  </div>
                )}
              </Panel>

              <Panel
                title="Rejected candidate analysis"
                subtitle="Inspect failures, counterexamples and refinement proposals from a stored run."
              >
                <div className="v3-form-row">
                  <div className="v3-field">
                    <label htmlFor="v3-failure-run">Stored run</label>
                    <select id="v3-failure-run" className="v3-select" value={runId} onChange={(e) => setRunId(e.target.value)}>
                      <option value="">Select a run…</option>
                      {runs.map((r) => (
                        <option key={r.id} value={r.id}>
                          {r.id} · {r.goal_id} · {r.classification}
                        </option>
                      ))}
                    </select>
                  </div>
                  <button
                    type="button"
                    className="btn btn--ghost btn--sm"
                    onClick={() => void analyzeFailures()}
                    disabled={busy !== null || !runId}
                  >
                    {busy === 'failures' ? <Loading label="Analyzing…" /> : <><ShieldAlert size={14} /> Analyze failures</>}
                  </button>
                </div>
                {runs.length === 0 && <p className="v3-small">Run a discovery first to analyze its rejected candidates.</p>}
                {failureResult && (
                  <div className="v3-stack" style={{ gap: 8 }}>
                    <div className="v3-statusline">
                      <Badge tone="info">classification: {String(failureResult.classification ?? '—')}</Badge>
                      <Badge tone="neutral">{String(failureResult.rejected_candidates ?? 0)} rejected candidate(s)</Badge>
                    </div>
                    <p className="v3-muted">{String(failureResult.note || '')}</p>
                    {Array.isArray(failureResult.counterexamples) && (failureResult.counterexamples as unknown[]).length > 0 && (
                      <CodeBlock value={failureResult.counterexamples} maxHeight={180} />
                    )}
                    <Fold summary="Full failure analysis">
                      <CodeBlock value={failureResult} maxHeight={280} />
                    </Fold>
                  </div>
                )}
              </Panel>
            </div>

            {toolError && <ErrorBox message={toolError} />}
          </div>
        </>
      )}

      {!caps && !bootError && <Loading label="Loading ACIE capabilities…" />}
    </div>
  );
}

function InventionDetail({ inv }: { inv: Invention }) {
  const registered = inv.status === 'REGISTERED';
  const rejected = inv.status === 'REJECTED';
  const ver = inv.verification || {};
  const repro = inv.reproducibility || {};
  const mutation = inv.mutation_audit || {};
  const ablation = inv.ablation || {};
  const source = inv.source || '';

  return (
    <div className="v3-stack" style={{ marginTop: 10 }}>
      <hr className="v3-divider" />
      <div className="v3-statusline">
        <Badge tone={registered ? 'ok' : rejected ? 'bad' : 'warn'}>{inv.status}</Badge>
        {inv.component_id && <Badge tone="accent">{inv.component_id}</Badge>}
        {inv.kind && <Badge tone="info">{inv.kind}</Badge>}
        {inv.classification && <Badge tone="neutral">{inv.classification}</Badge>}
        <span className="v3-mono">{inv.id}</span>
      </div>

      {registered ? (
        <>
          <div className="v3-stat-grid">
            <div className="v3-stat">
              <div className="v3-stat__label">Independent verification</div>
              <div className="v3-stat__value">{ver.all_cases_passed ? 'passed' : 'failed'}</div>
              <div className="v3-stat__sub">
                {String(ver.cases_passed ?? 0)} / {String(ver.cases_total ?? 0)} cases · CI {pct((ver.wilson_95_ci as number[] | undefined)?.[0])}–{pct((ver.wilson_95_ci as number[] | undefined)?.[1])}
              </div>
            </div>
            <div className="v3-stat">
              <div className="v3-stat__label">Mutation audit</div>
              <div className="v3-stat__value">
                {String(mutation.mutants_rejected ?? 0)}/{String(mutation.mutants_tested ?? 0)}
              </div>
              <div className="v3-stat__sub">mutants rejected by validator</div>
            </div>
            <div className="v3-stat">
              <div className="v3-stat__label">Ablation</div>
              <div className="v3-stat__value">{ablation.necessary ? 'necessary' : 'not shown'}</div>
              <div className="v3-stat__sub">
                {String(ablation.cases_failed_without_component ?? 0)} failures without component
              </div>
            </div>
            <div className="v3-stat">
              <div className="v3-stat__label">Reproducibility</div>
              <div className="v3-stat__value">{repro.reproducible ? 'fresh worker' : 'failed'}</div>
              <div className="v3-stat__sub">
                pids {String(repro.original_worker_pid ?? '—')} → {String(repro.rerun_worker_pid ?? '—')}
              </div>
            </div>
          </div>

          <div className="v3-grid v3-grid--2">
            <div className="v3-stack" style={{ gap: 8 }}>
              <div className="v3-label">Verification gates</div>
              <div>
                <CheckRow ok={Boolean(inv.ast_audit?.ok)}>AST audit {inv.ast_audit?.ok ? 'passed' : 'failed'}</CheckRow>
                <CheckRow ok={Boolean(inv.type_check?.ok)}>Type check {inv.type_check?.ok ? 'passed' : 'failed'}</CheckRow>
                <CheckRow ok={Boolean(ver.all_cases_passed)}>
                  Independent oracle + declared tests: {String(ver.cases_passed ?? 0)}/{String(ver.cases_total ?? 0)}
                </CheckRow>
                <CheckRow ok={Boolean(mutation.all_correct) || (Number(mutation.mutants_rejected) === Number(mutation.mutants_tested) && Number(mutation.mutants_tested) > 0)}>
                  Mutation audit: {String(mutation.mutants_rejected ?? 0)}/{String(mutation.mutants_tested ?? 0)} rejected
                </CheckRow>
                <CheckRow ok={Boolean(ablation.necessary)}>Ablation: component is necessary on tested cases</CheckRow>
                <CheckRow ok={Boolean(repro.reproducible)}>
                  Reproduced in a fresh worker process (PID {String(repro.original_worker_pid ?? '—')} vs {String(repro.rerun_worker_pid ?? '—')})
                </CheckRow>
              </div>
              <Notice tone={inv.registry?.loaded_into_trusted_library ? 'bad' : 'ok'}>
                <strong>Registry boundary.</strong> {String(inv.registry?.note || 'Registered in the ACIE catalog only; never loaded into the trusted API process.')}
              </Notice>
            </div>
            <div className="v3-stack" style={{ gap: 8 }}>
              <div className="v3-label">Typed component specification</div>
              <CodeBlock value={inv.component_spec || {}} maxHeight={250} />
              {source && (
                <Fold summary={`Generated source (${source.split('\n').length} lines, digest ${String(inv.source_digest || '').slice(0, 12)}…)`}>
                  <p className="v3-small">
                    This source is shown for audit. It was executed only in the restricted subprocess sandbox and was never imported into
                    the API process.
                  </p>
                  <CodeBlock value={source} maxHeight={300} />
                </Fold>
              )}
            </div>
          </div>

          {Array.isArray(inv.trace) && inv.trace.length > 0 && (
            <Fold summary={`Invention trace · ${inv.trace.length} events`}>
              <div className="v3-card-list">
                {inv.trace.map((ev, i) => (
                  <div key={i} className="v3-item">
                    <div className="v3-item__head">
                      <span className="v3-item__title">
                        {ev.stage} · {ev.message}
                      </span>
                      <Badge tone={ev.status === 'done' || ev.status === 'passed' ? 'ok' : ev.status === 'failed' || ev.status === 'rejected' ? 'bad' : 'neutral'}>
                        {ev.status}
                      </Badge>
                    </div>
                  </div>
                ))}
              </div>
            </Fold>
          )}

          {inv.sandbox && (
            <Fold summary="Sandbox boundary (not a container)">
              <p className="v3-muted">{inv.sandbox.type} · {inv.sandbox.worker}</p>
              <Bullets items={inv.sandbox.restrictions} />
              <Bullets items={inv.sandbox.not_claimed} />
            </Fold>
          )}
          <Fold summary="Limitations & explicit non-claims">
            <Bullets items={inv.limitations} />
            <Bullets items={inv.explicit_non_claims} />
          </Fold>
          <div className="v3-actions">
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => downloadJSON(`${inv.id}.json`, inv)}>
              <Download size={13} /> Download invention JSON
            </button>
          </div>
        </>
      ) : (
        <Notice tone="bad">
          <strong>Rejected — not registered.</strong>
          {inv.rejection_reasons && inv.rejection_reasons.length > 0 ? (
            <ul className="v3-bullets" style={{ marginTop: 6 }}>
              {inv.rejection_reasons.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          ) : (
            <p>No reason recorded; the proposal cannot be treated as a verified capability.</p>
          )}
          {inv.explicit_non_claims && inv.explicit_non_claims.length > 0 && (
            <Fold summary="Explicit non-claims">
              <Bullets items={inv.explicit_non_claims} />
            </Fold>
          )}
        </Notice>
      )}
    </div>
  );
}
