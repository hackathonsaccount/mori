import { useCallback, useEffect, useState } from 'react';
import {
  ArrowRight,
  BrainCircuit,
  CheckCircle2,
  CircleAlert,
  Download,
  Play,
  Search,
  ShieldQuestion,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { getJSON, postJSON } from '../../api';
import { cx } from '../../lib';
import { Badge, Bullets, CodeBlock, Empty, ErrorBox, Fold, Kv, Loading, Notice, Panel, parseError, pct, V3Header, downloadJSON } from './shared';

interface GoalCatalogItem {
  goal_id: string;
  title: string;
  short_title: string;
  family: string;
  summary: string;
  is_core: boolean;
}

interface V3Status {
  mori_version: string;
  registry_components: number;
  registry_operators: number;
  llm: {
    provider: string;
    model: string | null;
    api_key_present: boolean;
    available: boolean;
    reason: string;
    verification_authority: string;
  };
  unavailable: string[];
  explicit_non_claims: string[];
  isolation: Record<string, string>;
}

interface Interpretation {
  schema: string;
  request: string;
  status: string;
  ready_to_run: boolean;
  requires_clarification: boolean;
  goal_id: string | null;
  goal_title?: string | null;
  goal_short_title?: string | null;
  message: string;
  confidence: number;
  contract?: {
    goal_id: string;
    title: string;
    family: string;
    formal_objective: string;
    summary: string;
    inputs: { key: string; type: string; qualities?: string[] }[];
    outputs: { key: string; type: string; qualities?: string[] }[];
    constraints: string[];
    preconditions: string[];
    postconditions: string[];
    assumptions: string[];
    validation_criteria: string[];
    provenance?: Record<string, unknown>;
    suite_counts?: Record<string, number>;
  } | null;
  constraints_extracted: string[];
  residual_terms: string[];
  unsupported_requirements: string[];
  clarification_questions: string[];
  resolution?: Record<string, unknown>;
  model_assistance: {
    requested_mode: string;
    used: boolean;
    attempted: boolean;
    provider: string;
    model: string | null;
    available: boolean;
    reason: string;
    deterministic_fallback: boolean;
    verification_authority: string;
  };
  explicit_non_claims: string[];
}

interface CertificateCheck {
  name: string;
  passed: boolean;
  detail: string;
}

interface UniversalRunResult {
  schema: string;
  request: string;
  executed: boolean;
  status: string;
  stage_reached: string;
  stages: string[];
  goal_id: string | null;
  classification?: string | null;
  interpretation: Interpretation;
  run: null | {
    id: string;
    goal_id: string;
    classification: string;
    status: string;
    certificate?: { claim?: string; classification?: string; checks?: CertificateCheck[] };
    [key: string]: unknown;
  };
  certificate?: { claim?: string; classification?: string; checks?: CertificateCheck[] } | null;
  persisted?: boolean;
  adi_ingested?: boolean;
  adi_error?: string;
  explicit_non_claims: string[];
}

const STAGES = ['REQUEST', 'INTENT', 'DECOMPOSITION', 'CONTRACT', 'TYPE_VALIDATION', 'ORACLE', 'DISCOVERY', 'EXPERIMENTATION', 'CERTIFICATE'];

const EXAMPLES = [
  'Normalize whitespace and lowercase the text',
  'Remove exact duplicate rows from this CSV while preserving first-seen order.',
  'Write a poem and email it to my boss',
];

export default function DiscoveryStudio({ onOpenRun }: { onOpenRun?: (id: string) => void }) {
  const [status, setStatus] = useState<V3Status | null>(null);
  const [goals, setGoals] = useState<GoalCatalogItem[]>([]);
  const [bootError, setBootError] = useState<string | null>(null);
  const [request, setRequest] = useState(EXAMPLES[0]);
  const [mode, setMode] = useState<'local' | 'auto'>('local');
  const [interp, setInterp] = useState<Interpretation | null>(null);
  const [interpError, setInterpError] = useState<string | null>(null);
  const [result, setResult] = useState<UniversalRunResult | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  const [busy, setBusy] = useState<'interpret' | 'run' | null>(null);

  const [adiStatus, setAdiStatus] = useState<Record<string, unknown> | null>(null);
  const [adiAdvice, setAdiAdvice] = useState<Record<string, unknown> | null>(null);
  const [adiGoal, setAdiGoal] = useState('text_normalize');
  const [adiBusy, setAdiBusy] = useState(false);
  const [adiError, setAdiError] = useState<string | null>(null);

  const loadBoot = useCallback(async () => {
    try {
      const [s, g] = await Promise.all([
        getJSON<V3Status>('/api/v3/status'),
        getJSON<{ goals: GoalCatalogItem[] }>('/api/v3/universal/goals'),
      ]);
      setStatus(s);
      setGoals(g.goals);
      setBootError(null);
    } catch (err) {
      setBootError(parseError(err));
    }
  }, []);

  const loadAdi = useCallback(async () => {
    try {
      setAdiStatus(await getJSON<Record<string, unknown>>('/api/v3/adi/status'));
    } catch {
      /* ADI status is informational */
    }
  }, []);

  useEffect(() => {
    void loadBoot();
    void loadAdi();
  }, [loadBoot, loadAdi]);

  const interpret = async () => {
    setBusy('interpret');
    setInterpError(null);
    setRunError(null);
    try {
      const out = await postJSON<Interpretation>('/api/v3/universal/interpret', { request, mode });
      setInterp(out);
      if (out.goal_id) setAdiGoal(out.goal_id);
      setResult(null);
    } catch (err) {
      setInterpError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const run = async () => {
    setBusy('run');
    setRunError(null);
    try {
      const out = await postJSON<UniversalRunResult>('/api/v3/universal/run', { request, mode });
      setResult(out);
      setInterp(out.interpretation);
      if (out.goal_id) setAdiGoal(out.goal_id);
      if (out.executed && out.adi_ingested) void loadAdi();
    } catch (err) {
      setRunError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const fetchAdvice = async () => {
    setAdiBusy(true);
    setAdiError(null);
    try {
      setAdiAdvice(
        await postJSON<Record<string, unknown>>('/api/v3/adi/advice', {
          goal_id: adiGoal,
        }),
      );
    } catch (err) {
      setAdiError(parseError(err));
    } finally {
      setAdiBusy(false);
    }
  };

  const ingestRuns = async () => {
    setAdiBusy(true);
    setAdiError(null);
    try {
      const res = await postJSON<Record<string, unknown>>('/api/v3/adi/ingest', {});
      setAdiAdvice(null);
      setAdiStatus({ ...(adiStatus || {}), last_ingest: res });
    } catch (err) {
      setAdiError(parseError(err));
    } finally {
      setAdiBusy(false);
    }
  };

  const reachedIndex = result ? STAGES.indexOf(result.stage_reached) : -1;

  return (
    <div className="page-shell v3-page">
      <V3Header
        kicker="MORI 3.0 · Discovery Studio"
        title={
          <>
            State the goal in plain language.
            <br />
            <em>MORI shows every step before it claims anything.</em>
          </>
        }
        lede="A natural-language request moves through a typed contract, deterministic validation, independent oracle checks and discovery. Optional LLM support is disclosed and never owns verification."
      />

      {bootError && <ErrorBox message={bootError} onRetry={() => void loadBoot()} />}

      {status && (
        <div className="v3-panel card v3-stack" style={{ marginBottom: 18 }}>
          <div className="v3-panel__head" style={{ marginBottom: 0 }}>
            <div>
              <h2 className="v3-panel__title">Engine status</h2>
              <p className="v3-panel__sub">
                v{status.mori_version} · {status.registry_components} registry components · {status.registry_operators} operators ·{' '}
                {goals.length} goal contracts
              </p>
            </div>
            <div className="v3-panel__actions">
              <Badge tone={status.llm.available ? 'ok' : 'neutral'}>
                LLM: {status.llm.available ? `${status.llm.provider} / ${status.llm.model || 'default'}` : 'unavailable'}
              </Badge>
              <Badge tone="info">deterministic mode active</Badge>
            </div>
          </div>
          <p className="v3-small">{status.llm.reason}</p>
          <Fold summary="Security boundary, unavailable features & explicit non-claims">
            <Bullets items={status.unavailable} />
            <Bullets items={status.explicit_non_claims} />
            <Kv
              items={[
                { label: 'Planner execution', value: status.isolation.plan_execution },
                { label: 'Generated component execution', value: status.isolation.generated_component_execution },
                { label: 'Container isolation', value: status.isolation.container_isolation },
                { label: 'Verification authority', value: status.llm.verification_authority },
              ]}
            />
          </Fold>
        </div>
      )}

      <div className="v3-stack">
        <Panel
          title="Describe the capability you need"
          subtitle="MORI matches your request against 48 explicit goal contracts. Under-specified requests ask clarifying questions; unsupported requests are refused."
        >
          <div className="v3-form">
            <div className="v3-field">
              <label htmlFor="v3-universal-request">Request</label>
              <textarea
                id="v3-universal-request"
                className="v3-textarea"
                rows={3}
                value={request}
                onChange={(e) => setRequest(e.target.value)}
                placeholder="Describe the task in plain language…"
              />
            </div>
            <div className="v3-chip-row" aria-label="Example requests">
              {EXAMPLES.map((ex) => (
                <button key={ex} type="button" className="v3-chip" onClick={() => setRequest(ex)}>
                  {ex.length > 58 ? `${ex.slice(0, 55)}…` : ex}
                </button>
              ))}
            </div>
            <div className="v3-form-row">
              <div className="v3-field v3-field--narrow">
                <label htmlFor="v3-universal-mode">Interpretation mode</label>
                <select
                  id="v3-universal-mode"
                  className="v3-select"
                  value={mode}
                  onChange={(e) => setMode(e.target.value as 'local' | 'auto')}
                >
                  <option value="local">Local deterministic</option>
                  <option value="auto">Auto (use LLM if configured)</option>
                </select>
              </div>
              <div className="v3-actions">
                <button type="button" className="btn btn--ghost" onClick={() => void interpret()} disabled={busy !== null || !request.trim()}>
                  {busy === 'interpret' ? <Loading label="Interpreting…" /> : <><Search size={15} /> Interpret request</>}
                </button>
                <button type="button" className="btn btn--primary" onClick={() => void run()} disabled={busy !== null || !request.trim()}>
                  {busy === 'run' ? <><Sparkles size={15} className="spin" /> Running discovery…</> : <><Play size={15} /> Run full discovery</>}
                </button>
              </div>
            </div>
            {interpError && <ErrorBox message={interpError} />}
            {runError && <ErrorBox message={runError} />}
          </div>
        </Panel>

        {interp && <InterpretationView interp={interp} />}

        {result && (
          <Panel
            title="Pipeline result"
            subtitle={`${result.schema} · stage reached: ${result.stage_reached}`}
            actions={
              result.run && onOpenRun ? (
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => onOpenRun(result.run!.id)}>
                  Open run record <ArrowRight size={13} />
                </button>
              ) : undefined
            }
          >
            <div className="v3-pipeline" aria-label="Pipeline stages">
              {STAGES.map((s, i) => (
                <span
                  key={s}
                  className={cx(
                    'v3-pipeline__step',
                    reachedIndex >= i && 'is-done',
                    result.stage_reached === s && 'is-current',
                  )}
                >
                  {s}
                </span>
              ))}
            </div>

            {!result.executed ? (
              <Notice tone="warn">
                <strong>No capability was executed.</strong> {result.interpretation?.message || 'The request is outside the declared goal contracts.'}
                {result.interpretation?.unsupported_requirements?.length ? (
                  <ul className="v3-bullets" style={{ marginTop: 6 }}>
                    {result.interpretation.unsupported_requirements.map((u, i) => (
                      <li key={i}>{u}</li>
                    ))}
                  </ul>
                ) : null}
              </Notice>
            ) : (
              <>
                <div className="v3-statusline">
                  <Badge tone={result.status === 'completed' ? 'ok' : 'warn'}>{result.status}</Badge>
                  <Badge tone="accent">classification: {result.classification || result.run?.classification || 'unknown'}</Badge>
                  <Badge tone="info">goal: {result.goal_id}</Badge>
                  {result.persisted && <Badge tone="neutral">saved to run store</Badge>}
                  {result.adi_ingested && <Badge tone="neutral">ADI memory updated</Badge>}
                </div>
                {result.certificate?.checks && (
                  <div className="v3-stack" style={{ gap: 2 }}>
                    {result.certificate.checks.map((c) => (
                      <div key={c.name} className="v3-check">
                        {c.passed ? (
                          <span className="v3-check__mark v3-check__mark--ok"><CheckCircle2 size={12} /></span>
                        ) : (
                          <span className="v3-check__mark v3-check__mark--no"><XCircle size={12} /></span>
                        )}
                        <div>
                          <strong>{c.name}</strong> — <span className="v3-muted">{c.detail}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
                {result.certificate?.claim && <p className="v3-muted">{result.certificate.claim}</p>}
                <div className="v3-actions">
                  {result.run && (
                    <button
                      type="button"
                      className="btn btn--ghost btn--sm"
                      onClick={() => downloadJSON(`mori-run-${result.run!.id}.json`, result.run)}
                    >
                      <Download size={13} /> Download run JSON
                    </button>
                  )}
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => downloadJSON('mori-universal-result.json', result)}>
                    <Download size={13} /> Download pipeline result
                  </button>
                </div>
              </>
            )}
            <Fold summary="Explicit non-claims for this pipeline result">
              <Bullets items={result.explicit_non_claims} />
            </Fold>
          </Panel>
        )}

        <Panel
          title="Architecture memory (ADI)"
          subtitle="Suggestions from past search trajectories are separated from verification: ADI ranks and proposes, the deterministic proof lab decides."
        >
          <div className="v3-form-row">
            <div className="v3-field">
              <label htmlFor="v3-adi-goal">Goal id</label>
              <input
                id="v3-adi-goal"
                className="v3-input"
                value={adiGoal}
                onChange={(e) => setAdiGoal(e.target.value)}
                list="v3-adi-goal-list"
              />
              <datalist id="v3-adi-goal-list">
                {goals.map((g) => (
                  <option key={g.goal_id} value={g.goal_id} />
                ))}
              </datalist>
            </div>
            <div className="v3-actions">
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => void fetchAdvice()} disabled={adiBusy || !adiGoal.trim()}>
                {adiBusy ? <Loading label="Reading memory…" /> : <><BrainCircuit size={14} /> Get advisory ranking</>}
              </button>
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => void ingestRuns()} disabled={adiBusy}>
                Ingest stored runs
              </button>
            </div>
          </div>
          {adiError && <ErrorBox message={adiError} />}
          {adiStatus && (
            <p className="v3-small">
              Memory records: <strong>{String(adiStatus.architecture_records ?? 0)}</strong> · {String(adiStatus.separation ?? '')}
            </p>
          )}
          {adiAdvice && (
            <div className="v3-stack" style={{ gap: 8 }}>
              <div className="v3-statusline">
                <Badge tone="warn">advisory only · verification authority: {String((adiAdvice.separation as Record<string, unknown> | undefined)?.verification_authority ?? 'none')}</Badge>
                <span className="v3-small">{String(adiAdvice.history_records_considered ?? 0)} historical records considered</span>
              </div>
              {Array.isArray(adiAdvice.recommendations) && (adiAdvice.recommendations as Record<string, unknown>[]).length > 0 ? (
                <div className="v3-card-list">
                  {(adiAdvice.recommendations as Record<string, unknown>[]).map((rec, i) => (
                    <div key={i} className="v3-item">
                      <div className="v3-item__head">
                        <span className="v3-item__title">{String(rec.component_id ?? rec.sequence ?? `Candidate ${i + 1}`)}</span>
                        <Badge tone="warn">{String(rec.verification_status ?? 'suggestion_only')}</Badge>
                      </div>
                      <Kv
                        items={[
                          { label: 'Rank score', value: String(rec.score ?? rec.rank_score ?? '—') },
                          { label: 'Reasons', value: Array.isArray(rec.reasons) ? (rec.reasons as string[]).join('; ') : '—' },
                        ]}
                      />
                    </div>
                  ))}
                </div>
              ) : (
                <Empty title="No advisory ranking available for this goal yet.">
                  Ingest a completed discovery run from the Runs page first.
                </Empty>
              )}
              {Array.isArray(adiAdvice.selection_reasons) && (adiAdvice.selection_reasons as string[]).length > 0 && (
                <Fold summary="Selection reasons">
                  <Bullets items={adiAdvice.selection_reasons as string[]} />
                </Fold>
              )}
            </div>
          )}
          {goals.length === 0 && <Empty title="Goal catalog unavailable." />}
        </Panel>
      </div>
    </div>
  );
}

function InterpretationView({ interp }: { interp: Interpretation }) {
  const matched = interp.status === 'matched' && interp.goal_id;
  return (
    <Panel
      title="Request interpretation"
      subtitle={interp.schema}
      actions={
        <Badge tone={matched ? 'ok' : interp.status === 'unsupported' ? 'bad' : 'warn'}>
          {interp.status.replace(/_/g, ' ')}
        </Badge>
      }
    >
      <div className="v3-statusline">
        {matched && (
          <Badge tone="accent">
            {interp.goal_title} · {interp.goal_id}
          </Badge>
        )}
        <Badge tone="info">confidence {pct(interp.confidence)}</Badge>
        {interp.requires_clarification && <Badge tone="warn">clarification needed</Badge>}
        <Badge tone={interp.ready_to_run ? 'ok' : 'neutral'}>{interp.ready_to_run ? 'ready to run' : 'not runnable yet'}</Badge>
      </div>
      <p>{interp.message}</p>

      {interp.clarification_questions.length > 0 && (
        <Notice tone="warn">
          <strong>Clarifying questions</strong>
          <ul className="v3-bullets" style={{ marginTop: 5 }}>
            {interp.clarification_questions.map((q, i) => (
              <li key={i}>{q}</li>
            ))}
          </ul>
        </Notice>
      )}

      {interp.unsupported_requirements.length > 0 && (
        <Notice tone="bad">
          <strong>Unsupported requirement(s)</strong>
          <ul className="v3-bullets" style={{ marginTop: 5 }}>
            {interp.unsupported_requirements.map((u, i) => (
              <li key={i}>{u}</li>
            ))}
          </ul>
        </Notice>
      )}

      {interp.residual_terms.length > 0 && (
        <p className="v3-small">
          <strong>Residual terms:</strong> {interp.residual_terms.join(', ')}
        </p>
      )}

      {interp.contract && (
        <>
          <hr className="v3-divider" />
          <div className="v3-grid v3-grid--2">
            <div className="v3-stack" style={{ gap: 8 }}>
              <div className="v3-label">Typed contract</div>
              <p className="v3-muted">{interp.contract.summary}</p>
              <p className="v3-mono">{interp.contract.formal_objective}</p>
              <div className="v3-label">Inputs</div>
              <div className="v3-inline-list">
                {interp.contract.inputs.map((p) => (
                  <span key={p.key} className="v3-key-pill">
                    {p.key}: {p.type}
                  </span>
                ))}
              </div>
              <div className="v3-label">Outputs</div>
              <div className="v3-inline-list">
                {interp.contract.outputs.map((p) => (
                  <span key={p.key} className="v3-key-pill">
                    {p.key}: {p.type}
                  </span>
                ))}
              </div>
              <Kv
                items={[
                  { label: 'Family', value: interp.contract.family },
                  { label: 'Suite counts', value: interp.contract.suite_counts ? Object.entries(interp.contract.suite_counts).map(([k, v]) => `${k} ${v}`).join(' · ') : '—' },
                ]}
              />
            </div>
            <div className="v3-stack" style={{ gap: 8 }}>
              <div className="v3-label">Preconditions</div>
              <Bullets items={interp.contract.preconditions} />
              <div className="v3-label">Postconditions</div>
              <Bullets items={interp.contract.postconditions} />
              <div className="v3-label">Constraints</div>
              <Bullets items={interp.contract.constraints} />
              <div className="v3-label">Assumptions</div>
              <Bullets items={interp.contract.assumptions} />
              <div className="v3-label">Independent validation criteria</div>
              <Bullets items={interp.contract.validation_criteria} />
            </div>
          </div>
        </>
      )}

      <Fold summary={`Model assistance disclosure · ${interp.model_assistance.used ? 'LLM used' : 'deterministic only'}`} defaultOpen={interp.model_assistance.used}>
        <Kv
          items={[
            { label: 'Requested mode', value: interp.model_assistance.requested_mode },
            { label: 'Attempted', value: interp.model_assistance.attempted ? 'yes' : 'no' },
            { label: 'Used for final match', value: interp.model_assistance.used ? 'yes (assisted phrasing)' : 'no' },
            { label: 'Provider', value: `${interp.model_assistance.provider}${interp.model_assistance.model ? ` / ${interp.model_assistance.model}` : ''}` },
            { label: 'Available', value: interp.model_assistance.available ? 'yes' : 'no' },
            { label: 'Deterministic fallback', value: interp.model_assistance.deterministic_fallback ? 'yes' : 'no' },
            { label: 'Reason', value: interp.model_assistance.reason || '—' },
            { label: 'Verification authority', value: interp.model_assistance.verification_authority },
          ]}
        />
        <Bullets items={interp.explicit_non_claims} />
      </Fold>

      {interp.status === 'unsupported' && (
        <div className="v3-actions">
          <Badge tone="bad"><CircleAlert size={12} /> No capability is claimed for unsupported requests</Badge>
          <Badge tone="neutral"><ShieldQuestion size={12} /> Deterministic matching is authoritative</Badge>
        </div>
      )}
    </Panel>
  );
}
