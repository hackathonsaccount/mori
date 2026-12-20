import { useCallback, useEffect, useState } from 'react';
import {
  ArrowRight,
  BadgeCheck,
  FlaskConical,
  Gauge,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
} from 'lucide-react';
import { getJSON, postJSON } from '../api';
import { cx, formatBytes, formatMs, shortDigest } from '../lib';
import type { RunRecord, RunSummary } from '../types';
import { CheckMark, EmptyState, Eyebrow, Spinner } from './Bits';

interface CertArtifact {
  schema: string;
  claim_type: string;
  created_at?: string;
  expires_at?: string | null;
  mori_version?: string;
  registry?: { fingerprint?: string; components?: number; operators?: number };
  goal?: { id?: string; identity_digest?: string; case_count?: number };
  classification?: string | null;
  claim?: string;
  all_passed?: boolean;
  verified_plan?: {
    digest?: string;
    sequence?: string[];
    node_count?: number;
    latent_ops?: string[];
    uses_latent?: boolean;
    signature?: string;
  } | null;
  checks?: { name: string; passed: boolean; detail?: string }[];
  limitations?: string[];
  scope?: {
    library_scoped?: boolean;
    mathematical_proof?: boolean;
    external_replication?: boolean;
    scope_note?: string;
  };
  artifact_digest?: string;
  evidence_digest?: string;
  run_id?: string;
}

interface VerificationResult {
  schema: string;
  classification: string;
  verified: boolean;
  reasons: string[];
  checks: { name: string; passed: boolean; detail: string }[];
  revalidated: boolean;
  artifact_digest?: string;
  artifact_schema?: string;
  goal_id?: string;
  verified_at?: string;
  verifier?: string;
  does_not_trust_planner?: boolean;
  derived?: {
    all_cases_ok?: boolean;
    suite_counts?: Record<string, { passed: number; total: number }>;
    case_failures?: unknown[];
    latent_ops?: string[];
    surface_verified?: number;
    distinct_components?: string[];
  };
  limitations?: string[];
}

interface SuiteResult {
  split?: string;
  exposed_context?: boolean;
  origin?: string;
  cases_total: number;
  passed: number;
  failed: number;
  pass_rate?: number | null;
  fully_passed?: boolean;
  failure_case_ids?: string[];
}

interface DeclaredSplits {
  schema?: string;
  evaluated?: boolean;
  suites?: Record<string, SuiteResult>;
  unavailable?: { component: string; status: string; reason: string }[];
  limitations?: string[];
  sandbox?: Record<string, unknown>;
}

interface PerturbationResult {
  schema?: string;
  available?: boolean;
  evaluated?: boolean;
  method?: string | null;
  cases_total?: number;
  passed?: number;
  failed?: number;
  pass_rate?: number | null;
  fully_passed?: boolean;
  unavailable?: { component: string; status: string; reason: string }[];
  limitations?: string[];
}

interface TransferTarget {
  goal_id: string;
  goal_title: string;
  domain?: string;
  transferred: boolean;
  summary?: Record<string, unknown>;
  suites?: Record<string, SuiteResult>;
  unavailable?: { component: string; status: string; reason: string }[];
}

interface TransferResult {
  schema?: string;
  evaluated_at?: string;
  candidates_considered?: number;
  compatible_target_ids?: string[];
  verified_transfer_target_ids?: string[];
  targets?: TransferTarget[];
  incompatible_sample?: { goal_id: string; reason: string }[];
  unavailable?: { component: string; status: string; reason: string }[];
}

interface GeneralisationResult {
  schema?: string;
  evaluated_at?: string;
  goal_id?: string;
  goal_title?: string;
  domain?: string;
  evaluated?: boolean;
  plan_digest?: string;
  plan_sequence?: string[];
  declared_splits?: DeclaredSplits;
  perturbation?: PerturbationResult;
  transfer?: TransferResult;
  unavailable?: { section?: string; component: string; status: string; reason: string }[];
  unavailable_measurements?: Record<string, { status: string; reason: string }>;
  limitations?: string[];
}

interface SearchDiagnostics {
  schema?: string;
  branch?: {
    states_generated?: number;
    states_expanded?: number;
    states_pruned?: number;
    prune_reasons?: Record<string, number>;
    total_branch_rejections?: number;
    literal_steps_explored?: number;
    exhausted?: boolean;
    branching_factor?: number;
    candidates_found?: number;
  };
  diversity?: {
    candidates?: number;
    unique_sequences?: number;
    unique_recipes?: number;
    unique_sequence_ratio?: number;
    unique_recipe_ratio?: number;
    latent_candidates?: number;
    latent_candidate_fraction?: number;
    surface_operators_used?: string[];
    latent_operators_used?: string[];
    surface_operator_coverage?: number;
    latent_operator_coverage?: number;
    surface_operators_available?: number;
    latent_operators_available?: number;
    mean_nodes?: number;
  };
  type_graph?: {
    unique_type_transitions?: number;
    reused_type_transitions?: number;
    type_graph_reuse_ratio?: number;
    operators_indexed?: number;
    operators_available?: number;
    operators_used?: number;
    components_used?: number;
    reused_type_transition_list?: string[];
  };
}

interface ExecPlan {
  digest?: string;
  sequence?: string[];
  node_count?: number;
  verified?: boolean;
  wall_ms?: number | null;
  cases_total?: number;
  cases_executed?: number;
  output_hash_count?: number;
  sandbox?: Record<string, unknown>;
}

interface ExecutionObservability {
  schema?: string;
  contains_inputs?: boolean;
  contains_expected_values?: boolean;
  contains_raw_outputs?: boolean;
  plans_evaluated?: number;
  cases_total?: number;
  cases_executed?: number;
  sandbox_ok?: boolean | null;
  workers_observed?: number;
  worker_pids?: number[];
  worker_python?: string[];
  peak_rss_bytes?: number | null;
  limits?: Record<string, unknown>;
  guards?: string[];
  worker_wall_ms?: number | null;
  plan_walls_ms?: { count?: number; sum?: number; max?: number | null };
  case_wall_ms?: { count?: number; sum?: number; max?: number | null };
  output_hashes_total?: number;
  errors?: string[];
  plans?: ExecPlan[];
}

interface ObservabilityBlock {
  schema?: string;
  goal_id?: string;
  search?: SearchDiagnostics;
  execution?: ExecutionObservability;
}

interface ObservabilityResponse extends ObservabilityBlock {
  available?: boolean;
  message?: string;
  run_id?: string;
}

interface VerificationRun extends Omit<RunRecord, 'certificate_verification' | 'generalisation' | 'observability'> {
  certificate_verification?: VerificationResult | null;
  generalisation?: GeneralisationResult | null;
  observability?: ObservabilityBlock | null;
}

function classificationTone(value: string | null | undefined): string {
  switch (value) {
    case 'VERIFIED':
      return 'm2-verdict--verified';
    case 'VERIFIED_WITH_LIMITATIONS':
      return 'm2-verdict--limited';
    case 'INSUFFICIENT_EVIDENCE':
      return 'm2-verdict--insufficient';
    case 'REJECTED':
    case 'EXPIRED_OR_VERSION_MISMATCH':
      return 'm2-verdict--rejected';
    default:
      return 'm2-verdict--neutral';
  }
}

function pct(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return `${Math.round(v * 100)}%`;
}

export default function Verification({ onOpenDiscover }: { onOpenDiscover?: () => void }) {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [runsLoading, setRunsLoading] = useState(true);
  const [run, setRun] = useState<VerificationRun | null>(null);
  const [artifact, setArtifact] = useState<CertArtifact | null>(null);
  const [verification, setVerification] = useState<VerificationResult | null>(null);
  const [generalisation, setGeneralisation] = useState<GeneralisationResult | null>(null);
  const [observability, setObservability] = useState<ObservabilityResponse | null>(null);
  const [loadingRun, setLoadingRun] = useState(false);
  const [busy, setBusy] = useState<'verify' | 'revalidate' | 'generalisation' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [obsMessage, setObsMessage] = useState<string | null>(null);

  const loadRuns = useCallback(async (preferred?: string) => {
    setRunsLoading(true);
    setError(null);
    try {
      const data = await getJSON<{ runs: RunSummary[] }>('/api/runs?limit=50');
      const list = data.runs ?? [];
      setRuns(list);
      setSelectedId((prev) => {
        if (preferred && list.some((r) => r.id === preferred)) return preferred;
        if (prev && list.some((r) => r.id === prev)) return prev;
        return list[0]?.id ?? '';
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRuns();
  }, [loadRuns]);

  useEffect(() => {
    if (!selectedId) {
      setRun(null);
      setArtifact(null);
      setVerification(null);
      setGeneralisation(null);
      setObservability(null);
      return;
    }
    let alive = true;
    setLoadingRun(true);
    setActionError(null);
    setObsMessage(null);
    (async () => {
      try {
        const [r, a] = await Promise.all([
          getJSON<VerificationRun>(`/api/runs/${encodeURIComponent(selectedId)}`),
          getJSON<CertArtifact>(`/api/runs/${encodeURIComponent(selectedId)}/certificate-artifact`).catch(() => null),
        ]);
        if (!alive) return;
        setRun(r);
        setArtifact(a);
        setVerification(r.certificate_verification ?? null);
        setGeneralisation(r.generalisation ?? null);
        if (r.observability) {
          setObservability({ ...r.observability, available: true, run_id: r.id });
        } else {
          const obs = await getJSON<ObservabilityResponse>(`/api/runs/${encodeURIComponent(selectedId)}/observability`).catch(
            (err) => ({ available: false, message: err instanceof Error ? err.message : String(err) }) as ObservabilityResponse,
          );
          if (!alive) return;
          setObservability(obs);
          if (obs.available === false) setObsMessage(obs.message ?? 'Observability is unavailable for this stored run.');
        }
      } catch (err) {
        if (!alive) return;
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (alive) setLoadingRun(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [selectedId]);

  const verify = async (revalidate: boolean) => {
    if (!selectedId) return;
    setBusy(revalidate ? 'revalidate' : 'verify');
    setActionError(null);
    try {
      const res = await postJSON<{ run_id: string; artifact: CertArtifact; verification: VerificationResult }>(
        `/api/runs/${encodeURIComponent(selectedId)}/verify-certificate?revalidate=${revalidate ? 'true' : 'false'}`,
        {},
      );
      setArtifact(res.artifact);
      setVerification(res.verification);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const evaluateGeneralisation = async () => {
    if (!selectedId) return;
    setBusy('generalisation');
    setActionError(null);
    try {
      const res = await postJSON<GeneralisationResult>(
        `/api/runs/${encodeURIComponent(selectedId)}/generalisation`,
        {},
      );
      setGeneralisation(res);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const refreshRun = async () => {
    if (!selectedId) {
      loadRuns();
      return;
    }
    setLoadingRun(true);
    setActionError(null);
    try {
      const r = await getJSON<VerificationRun>(`/api/runs/${encodeURIComponent(selectedId)}`);
      setRun(r);
      setVerification(r.certificate_verification ?? verification);
      setGeneralisation(r.generalisation ?? generalisation);
      const a = await getJSON<CertArtifact>(`/api/runs/${encodeURIComponent(selectedId)}/certificate-artifact`).catch(() => artifact);
      setArtifact(a);
      await loadRuns(selectedId);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingRun(false);
    }
  };

  const art = artifact;
  const search = observability?.search;
  const execution = observability?.execution;
  const splits = generalisation?.declared_splits;
  const perturbation = generalisation?.perturbation;
  const transfer = generalisation?.transfer;

  return (
    <div className="page-shell page-shell--wide m2-page">
      <header className="page-head m2-head">
        <div>
          <Eyebrow>
            <ShieldCheck size={12} /> Verification &amp; generalisation
          </Eyebrow>
          <h1>
            Check the certificate. Then check it <em>again.</em>
          </h1>
          <p>
            The independent verifier receives a sealed artifact, recomputes every check from raw evidence and never trusts the
            planner's claims. Generalisation evaluates the same plan on declared splits, fresh-seed perturbations where a
            generator exists, and typed sibling goals. Unavailable measurements stay unavailable.
          </p>
        </div>
        <div className="page-head__actions m2-run-picker">
          <label>
            <span className="m2-mini-label">Stored run</span>
            <select
              className="m2-select"
              value={selectedId}
              onChange={(e) => setSelectedId(e.target.value)}
              disabled={runsLoading || runs.length === 0}
              aria-label="Select a stored run to verify"
            >
              {runs.length === 0 && <option value="">No recorded runs</option>}
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.goal_short_title || r.goal_id} · {r.classification || r.mode} · {shortDigest(r.id, 8)}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className="btn btn--ghost btn--sm" onClick={refreshRun} disabled={loadingRun}>
            {loadingRun ? <Spinner size={14} /> : <RefreshCw size={14} />} Refresh
          </button>
        </div>
      </header>

      {error && (
        <div className="m2-error card">
          <TriangleAlert size={16} />
          <div>
            <strong>Something went wrong.</strong>
            <span>{error}</span>
          </div>
        </div>
      )}

      {!runsLoading && runs.length === 0 && !error && (
        <EmptyState title="No recorded runs yet.">
          <p>A certificate verification needs a stored discovery run. Record one first, then return to verify it independently.</p>
          {onOpenDiscover && (
            <div className="m2-empty-actions">
              <button type="button" className="btn btn--primary btn--sm" onClick={onOpenDiscover}>
                Open Discover <ArrowRight size={14} />
              </button>
            </div>
          )}
        </EmptyState>
      )}

      {(runsLoading || loadingRun) && !run && runs.length > 0 && (
        <div className="m2-loading">
          <Spinner size={18} />
          <span>Loading the recorded run, certificate artifact and evidence…</span>
        </div>
      )}

      {run && (
        <>
          <section className="card m2-section">
            <div className="m2-section-head">
              <div>
                <Eyebrow>
                  <BadgeCheck size={12} /> Certificate artifact · {shortDigest(art?.artifact_digest, 12)}
                </Eyebrow>
                <h2>{run.goal_title || run.goal_id}</h2>
              </div>
              <div className="m2-section-actions">
                <button
                  type="button"
                  className="btn btn--primary btn--sm"
                  onClick={() => verify(false)}
                  disabled={busy !== null}
                >
                  {busy === 'verify' ? <Spinner size={14} /> : <ShieldCheck size={14} />} Verify certificate
                </button>
                <button
                  type="button"
                  className="btn btn--ghost btn--sm"
                  onClick={() => verify(true)}
                  disabled={busy !== null}
                  title="Re-execute the plan in a fresh isolated worker and re-judge every case with the independent validator"
                >
                  {busy === 'revalidate' ? <Spinner size={14} /> : <FlaskConical size={14} />} Revalidate in fresh worker
                </button>
              </div>
            </div>
            <p className="m2-art-claim">{art?.claim ?? run.certificate?.claim ?? 'Certificate artifact unavailable for this run.'}</p>
            <div className="m2-kv-grid">
              <div>
                <span className="m2-mini-label">Artifact schema</span>
                <code>{art?.schema ?? '—'}</code>
              </div>
              <div>
                <span className="m2-mini-label">Claim type / classification</span>
                <span>
                  {art?.claim_type ?? '—'} · {art?.classification ?? '—'}
                </span>
              </div>
              <div>
                <span className="m2-mini-label">Artifact digest</span>
                <code title={art?.artifact_digest}>{shortDigest(art?.artifact_digest, 16)}</code>
              </div>
              <div>
                <span className="m2-mini-label">Evidence digest</span>
                <code title={art?.evidence_digest}>{shortDigest(art?.evidence_digest, 16)}</code>
              </div>
              <div>
                <span className="m2-mini-label">Registry fingerprint</span>
                <code title={art?.registry?.fingerprint}>{shortDigest(art?.registry?.fingerprint, 16)}</code>
              </div>
              <div>
                <span className="m2-mini-label">Declared library</span>
                <span>
                  {art?.registry?.components ?? '—'} components · {art?.registry?.operators ?? '—'} operators
                </span>
              </div>
              <div>
                <span className="m2-mini-label">Goal identity</span>
                <code title={art?.goal?.identity_digest}>{art?.goal?.id ?? run.goal_id}</code>
              </div>
              <div>
                <span className="m2-mini-label">Goal identity digest</span>
                <code title={art?.goal?.identity_digest}>{shortDigest(art?.goal?.identity_digest, 16)}</code>
              </div>
              <div>
                <span className="m2-mini-label">MORI version</span>
                <code>{art?.mori_version ?? '—'}</code>
              </div>
              <div>
                <span className="m2-mini-label">Created / expires</span>
                <span>
                  {art?.created_at ? new Date(art.created_at).toLocaleString() : '—'} ·{' '}
                  {art?.expires_at ? new Date(art.expires_at).toLocaleString() : 'none'}
                </span>
              </div>
            </div>

            {art?.verified_plan && (
              <div className="m2-plan-block">
                <div className="m2-mini-label">
                  Plan under certificate · {art.verified_plan.node_count ?? art.verified_plan.sequence?.length ?? 0} nodes ·{' '}
                  {art.verified_plan.uses_latent ? 'uses latent affordance' : 'advertised-only'}
                </div>
                <div className="m2-seq">
                  {(art.verified_plan.sequence ?? []).map((op, i) => (
                    <span key={`${op}-${i}`} className={cx('m2-op-chip', op.includes('#') && 'm2-op-chip--latent')}>
                      {op}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {(art?.scope?.scope_note || (art?.limitations?.length ?? 0) > 0) && (
              <div className="m2-scope-note">
                {art?.scope?.scope_note && <p>{art.scope.scope_note}</p>}
                <div className="m2-tag-row">
                  <span className={cx('m2-flag', art?.scope?.library_scoped ? 'is-on' : 'is-off')}>
                    library-scoped: {art?.scope?.library_scoped ? 'yes' : 'no'}
                  </span>
                  <span className={cx('m2-flag', art?.scope?.mathematical_proof ? 'is-on' : 'is-off')}>
                    mathematical proof: {art?.scope?.mathematical_proof ? 'yes' : 'no'}
                  </span>
                  <span className={cx('m2-flag', art?.scope?.external_replication ? 'is-on' : 'is-off')}>
                    external replication: {art?.scope?.external_replication ? 'yes' : 'no'}
                  </span>
                </div>
                {(art?.limitations?.length ?? 0) > 0 && (
                  <ul className="m2-bullets">
                    {art?.limitations?.map((l, i) => (
                      <li key={i}>{l}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}
            {actionError && (
              <div className="m2-inline-error">
                <TriangleAlert size={14} /> {actionError}
              </div>
            )}
          </section>

          <section className="card m2-section">
            <div className="m2-section-head">
              <div>
                <Eyebrow>
                  <ShieldCheck size={12} /> Independent verifier
                </Eyebrow>
                <h2>Recomputed result</h2>
              </div>
              {verification && (
                <span className={cx('m2-verdict', classificationTone(verification.classification))}>
                  {verification.classification.replace(/_/g, ' ')}
                </span>
              )}
            </div>
            {!verification ? (
              <div className="m2-callout">
                <p>
                  <strong>Not yet verified.</strong> The stored certificate records claims made at discovery time. Run the
                  independent verifier to recompute the checks from raw evidence against the current registry, goal identity and
                  version.
                </p>
              </div>
            ) : (
              <>
                <ul className="m2-reasons">
                  {verification.reasons.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
                <div className="m2-facts m2-facts--wide">
                  <div>
                    <span className="m2-mini-label">Verifier</span>
                    <code>{verification.verifier ?? '—'}</code>
                  </div>
                  <div>
                    <span className="m2-mini-label">Verified at</span>
                    <span>{verification.verified_at ? new Date(verification.verified_at).toLocaleString() : '—'}</span>
                  </div>
                  <div>
                    <span className="m2-mini-label">Fresh-worker revalidated</span>
                    <strong>{verification.revalidated ? 'yes' : 'no'}</strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Trusts planner claims</span>
                    <strong>{verification.does_not_trust_planner ? 'no' : 'unknown'}</strong>
                  </div>
                </div>
                <div className="m2-check-table">
                  {verification.checks.map((c) => (
                    <div key={c.name} className="m2-check-row">
                      <CheckMark ok={c.passed} />
                      <div>
                        <code>{c.name}</code>
                        <p>{c.detail}</p>
                      </div>
                    </div>
                  ))}
                </div>
                {verification.derived?.suite_counts && (
                  <div className="m2-suite-grid">
                    {Object.entries(verification.derived.suite_counts).map(([suite, counts]) => (
                      <div key={suite} className="m2-suite">
                        <span className="m2-mini-label">{suite}</span>
                        <strong>
                          {counts.passed}/{counts.total}
                        </strong>
                        <span className="m2-small m2-muted">passed</span>
                      </div>
                    ))}
                    <div className="m2-suite">
                      <span className="m2-mini-label">distinct components</span>
                      <strong>{verification.derived.distinct_components?.length ?? 0}</strong>
                      <span className="m2-small m2-muted">essential in plan</span>
                    </div>
                  </div>
                )}
                {(verification.limitations?.length ?? 0) > 0 && (
                  <div className="m2-scope-note">
                    <div className="m2-mini-label">Verifier limitations</div>
                    <ul className="m2-bullets">
                      {verification.limitations?.map((l, i) => (
                        <li key={i}>{l}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}
          </section>

          <section className="card m2-section">
            <div className="m2-section-head">
              <div>
                <Eyebrow>
                  <Sparkles size={12} /> Generalisation &amp; transfer
                </Eyebrow>
                <h2>What else does the verified plan survive?</h2>
              </div>
              <div className="m2-section-actions">
                <button
                  type="button"
                  className="btn btn--ghost btn--sm"
                  onClick={evaluateGeneralisation}
                  disabled={busy !== null}
                  title="Execute the verified plan on declared splits, fresh-seed perturbations and compatible sibling goals"
                >
                  {busy === 'generalisation' ? <Spinner size={14} /> : <Gauge size={14} />}{' '}
                  {generalisation ? 'Re-evaluate generalisation' : 'Evaluate generalisation'}
                </button>
              </div>
            </div>
            {!generalisation ? (
              <div className="m2-callout">
                <p>
                  No generalisation evaluation is stored with this run yet. Evaluating it executes the verified plan on the goal's
                  declared visible/hold-out/adversarial (and development/public where present) splits, fresh-seed perturbation
                  scenarios if the goal exposes a parameterised generator, and typed sibling goals whose contracts bind.
                </p>
              </div>
            ) : (
              <>
                <div className="m2-facts m2-facts--wide">
                  <div>
                    <span className="m2-mini-label">Goal / domain</span>
                    <strong>
                      {generalisation.goal_id} · {generalisation.domain ?? '—'}
                    </strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Evaluated at</span>
                    <span>{generalisation.evaluated_at ? new Date(generalisation.evaluated_at).toLocaleString() : '—'}</span>
                  </div>
                  <div>
                    <span className="m2-mini-label">Plan digest</span>
                    <code title={generalisation.plan_digest}>{shortDigest(generalisation.plan_digest, 16)}</code>
                  </div>
                  <div>
                    <span className="m2-mini-label">Plan latent ops</span>
                    <span>{(generalisation.plan_sequence ?? []).filter((s) => s.includes('#')).join(', ') || 'none'}</span>
                  </div>
                </div>

                <h3 className="m2-subhead">Declared split provenance</h3>
                {splits?.evaluated ? (
                  <div className="m2-split-grid">
                    {Object.entries(splits.suites ?? {}).map(([name, s]) => (
                      <div key={name} className={cx('m2-split', s.fully_passed ? 'is-pass' : 'is-fail')}>
                        <div className="m2-split__top">
                          <strong>{name}</strong>
                          <span className="m2-mini-label">{s.split ?? '—'}</span>
                        </div>
                        <div className="m2-split__score">
                          {s.passed}/{s.cases_total} <span>{pct(s.pass_rate)}</span>
                        </div>
                        <div className="m2-split__meta">
                          <span>{s.exposed_context ? 'context exposed' : 'hidden context'}</span>
                          <span>{s.origin ?? '—'}</span>
                        </div>
                        {(s.failure_case_ids?.length ?? 0) > 0 && (
                          <div className="m2-split__fail">failed: {s.failure_case_ids?.join(', ')}</div>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="m2-small m2-muted">Declared split evaluation did not report executed suites.</p>
                )}
                {(splits?.unavailable?.length ?? 0) > 0 && (
                  <div className="m2-unavailable">
                    {splits?.unavailable?.map((u, i) => (
                      <div key={i}>
                        <strong>{u.component}</strong> · {u.status}: {u.reason}
                      </div>
                    ))}
                  </div>
                )}

                <h3 className="m2-subhead">Fresh-seed perturbation</h3>
                {perturbation?.evaluated ? (
                  <div className="m2-pert-block">
                    <div className="m2-split is-pass m2-split--inline">
                      <div className="m2-split__top">
                        <strong>{perturbation.passed}/{perturbation.cases_total} new cases passed</strong>
                        <span className="m2-mini-label">{pct(perturbation.pass_rate)}</span>
                      </div>
                      <div className="m2-split__meta">
                        <span>method: {perturbation.method ?? '—'}</span>
                        <span>fresh deterministic seeds, independently validated</span>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="m2-unavailable">
                    <div>
                      <strong>Unavailable.</strong>{' '}
                      {perturbation?.unavailable?.[0]?.reason ??
                        'This goal does not expose a parameterised generator + oracle for fresh perturbation probes; no perturbation coverage is claimed.'}
                    </div>
                  </div>
                )}

                <h3 className="m2-subhead">Typed transfer to sibling goals</h3>
                {transfer ? (
                  <>
                    <div className="m2-facts m2-facts--wide">
                      <div>
                        <span className="m2-mini-label">Sibling goals considered</span>
                        <strong>{transfer.candidates_considered ?? 0}</strong>
                      </div>
                      <div>
                        <span className="m2-mini-label">Contract-compatible</span>
                        <strong>{transfer.compatible_target_ids?.length ?? 0}</strong>
                      </div>
                      <div>
                        <span className="m2-mini-label">Transferred &amp; verified</span>
                        <strong>{transfer.verified_transfer_target_ids?.length ?? 0}</strong>
                      </div>
                    </div>
                    {(transfer.targets?.length ?? 0) > 0 ? (
                      <div className="m2-transfer-list">
                        {transfer.targets?.map((t) => (
                          <div key={t.goal_id} className={cx('m2-transfer', t.transferred ? 'is-pass' : 'is-fail')}>
                            <div className="m2-split__top">
                              <strong>{t.goal_title}</strong>
                              <span className={cx('m2-flag', t.transferred ? 'is-on' : 'is-off')}>
                                {t.transferred ? 'transfer verified' : 'transfer failed'}
                              </span>
                            </div>
                            <div className="m2-split__meta">
                              <span>{t.goal_id}</span>
                              <span>{t.domain ?? '—'}</span>
                              {t.summary && (
                                <span>
                                  {String(t.summary.passed ?? '—')}/{String(t.summary.cases_total ?? '—')} cases · hidden{' '}
                                  {String(t.summary.hidden_passed ?? '—')}/{String(t.summary.hidden_cases ?? '—')}
                                </span>
                              )}
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="m2-small m2-muted">
                        No typed sibling goal accepted this plan's input bindings. That is a binding result, not a failure of the
                        source plan.
                      </p>
                    )}
                  </>
                ) : (
                  <div className="m2-unavailable">Transfer evaluation was not requested for this run.</div>
                )}

                {(generalisation.unavailable?.length ?? 0) > 0 && (
                  <div className="m2-unavailable">
                    {generalisation.unavailable?.map((u, i) => (
                      <div key={i}>
                        <strong>{u.section ?? u.component}</strong> · {u.status}: {u.reason}
                      </div>
                    ))}
                  </div>
                )}

                {generalisation.unavailable_measurements && (
                  <>
                    <h3 className="m2-subhead">Unavailable environment measurements</h3>
                    <div className="m2-unavailable">
                      {Object.entries(generalisation.unavailable_measurements).map(([key, value]) => (
                        <div key={key}>
                          <strong>{key}</strong> · {value.status}: {value.reason}
                        </div>
                      ))}
                    </div>
                  </>
                )}

                {(generalisation.limitations?.length ?? 0) > 0 && (
                  <ul className="m2-bullets m2-limitations">
                    {generalisation.limitations?.map((l, i) => (
                      <li key={i}>{l}</li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </section>

          <section className="card m2-section">
            <div className="m2-section-head">
              <div>
                <Eyebrow>
                  <Gauge size={12} /> Search &amp; execution observability
                </Eyebrow>
                <h2>What the search and sandbox actually did</h2>
              </div>
            </div>
            {(!observability || observability.available === false) && (
              <div className="m2-callout">
                <p>
                  <strong>Observability unavailable.</strong>{' '}
                  {obsMessage ?? observability?.message ?? 'This stored run predates observability recording or has no trace.'}{' '}
                  Missing fields are reported as unavailable rather than reconstructed from guesses.
                </p>
              </div>
            )}
            {observability?.available !== false && search && (
              <>
                <h3 className="m2-subhead">Branch &amp; prune diagnostics</h3>
                <div className="m2-facts m2-facts--wide">
                  <div>
                    <span className="m2-mini-label">States generated / expanded</span>
                    <strong>
                      {search.branch?.states_generated ?? 0} / {search.branch?.states_expanded ?? 0}
                    </strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">States pruned</span>
                    <strong>{search.branch?.states_pruned ?? 0}</strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Branch rejections</span>
                    <strong>{search.branch?.total_branch_rejections ?? 0}</strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Candidate recipes</span>
                    <strong>{search.branch?.candidates_found ?? 0}</strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Literal steps explored</span>
                    <strong>{search.branch?.literal_steps_explored ?? 0}</strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Search exhausted</span>
                    <strong>{search.branch?.exhausted ? 'yes' : 'no'}</strong>
                  </div>
                </div>
                {search.branch?.prune_reasons && Object.keys(search.branch.prune_reasons).length > 0 && (
                  <div className="m2-prune-list">
                    {Object.entries(search.branch.prune_reasons).map(([reason, count]) => (
                      <div key={reason} className="m2-prune-row">
                        <code>{reason}</code>
                        <div className="m2-prune-bar">
                          <span style={{ width: `${Math.max(4, Math.round((count / Math.max(1, search.branch?.total_branch_rejections ?? 1)) * 100))}%` }} />
                        </div>
                        <strong>{count}</strong>
                      </div>
                    ))}
                  </div>
                )}

                <h3 className="m2-subhead">Diversity &amp; type-graph reuse</h3>
                <div className="m2-facts m2-facts--wide">
                  <div>
                    <span className="m2-mini-label">Unique recipes</span>
                    <strong>
                      {search.diversity?.unique_recipes ?? 0}{' '}
                      <span className="m2-muted">({pct(search.diversity?.unique_recipe_ratio)})</span>
                    </strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Unique sequences</span>
                    <strong>
                      {search.diversity?.unique_sequences ?? 0}{' '}
                      <span className="m2-muted">({pct(search.diversity?.unique_sequence_ratio)})</span>
                    </strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Latent candidates</span>
                    <strong>
                      {search.diversity?.latent_candidates ?? 0}{' '}
                      <span className="m2-muted">({pct(search.diversity?.latent_candidate_fraction)})</span>
                    </strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Surface operator coverage</span>
                    <strong>
                      {pct(search.diversity?.surface_operator_coverage)} · {search.diversity?.surface_operators_used?.length ?? 0}/
                      {search.diversity?.surface_operators_available ?? 0}
                    </strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Latent operator coverage</span>
                    <strong>
                      {pct(search.diversity?.latent_operator_coverage)} · {search.diversity?.latent_operators_used?.length ?? 0}/
                      {search.diversity?.latent_operators_available ?? 0}
                    </strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Type-graph reuse</span>
                    <strong>
                      {search.type_graph?.reused_type_transitions ?? 0}/{search.type_graph?.unique_type_transitions ?? 0}{' '}
                      <span className="m2-muted">({pct(search.type_graph?.type_graph_reuse_ratio)})</span>
                    </strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Operators indexed / used</span>
                    <strong>
                      {search.type_graph?.operators_indexed ?? 0} / {search.type_graph?.operators_used ?? 0}
                    </strong>
                  </div>
                </div>
                {(search.diversity?.latent_operators_used?.length ?? 0) > 0 && (
                  <div className="m2-tag-row">
                    {search.diversity?.latent_operators_used?.map((op) => (
                      <span key={op} className="m2-op-chip m2-op-chip--latent">
                        {op}
                      </span>
                    ))}
                  </div>
                )}
              </>
            )}

            {observability?.available !== false && execution && (
              <>
                <h3 className="m2-subhead">Sandbox execution facts</h3>
                <div className="m2-facts m2-facts--wide">
                  <div>
                    <span className="m2-mini-label">Sandbox OK</span>
                    <strong>{execution.sandbox_ok === null || execution.sandbox_ok === undefined ? '—' : execution.sandbox_ok ? 'yes' : 'no'}</strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Plans evaluated</span>
                    <strong>{execution.plans_evaluated ?? 0}</strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Cases executed / total</span>
                    <strong>
                      {execution.cases_executed ?? 0}/{execution.cases_total ?? 0}
                    </strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Workers observed</span>
                    <strong>{execution.workers_observed ?? 0}</strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Peak worker RSS</span>
                    <strong>{formatBytes(execution.peak_rss_bytes)}</strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Worker wall (max)</span>
                    <strong>{formatMs(execution.worker_wall_ms)}</strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Plan wall total</span>
                    <strong>{formatMs(execution.plan_walls_ms?.sum)}</strong>
                  </div>
                  <div>
                    <span className="m2-mini-label">Output hashes recorded</span>
                    <strong>{execution.output_hashes_total ?? 0}</strong>
                  </div>
                </div>
                <div className="m2-tag-row">
                  {(execution.guards ?? []).map((g) => (
                    <span key={g} className="m2-flag is-on">
                      {g}
                    </span>
                  ))}
                  {Object.entries(execution.limits ?? {}).map(([k, v]) => (
                    <span key={k} className="m2-flag is-off">
                      limit · {k}: {String(v)}
                    </span>
                  ))}
                </div>
                <div className="m2-privacy-note">
                  <ShieldCheck size={13} /> Public observability carries limits, guards, timing, memory and output hashes only —
                  inputs: {execution.contains_inputs ? 'present' : 'not included'}, expected values:{' '}
                  {execution.contains_expected_values ? 'present' : 'not included'}, raw outputs:{' '}
                  {execution.contains_raw_outputs ? 'present' : 'not included'}.
                </div>
                {(execution.plans?.length ?? 0) > 0 && (
                  <div className="m2-exec-plans">
                    {execution.plans?.map((p, i) => (
                      <div key={p.digest ?? i} className="m2-exec-plan">
                        <div className="m2-split__top">
                          <strong>
                            {p.verified ? 'verified plan' : 'rejected candidate'} · {p.node_count ?? 0} nodes
                          </strong>
                          <code title={p.digest}>{shortDigest(p.digest, 10)}</code>
                        </div>
                        <div className="m2-seq">
                          {(p.sequence ?? []).map((op, j) => (
                            <span key={`${op}-${j}`} className={cx('m2-op-chip', op.includes('#') && 'm2-op-chip--latent')}>
                              {op}
                            </span>
                          ))}
                        </div>
                        <div className="m2-split__meta">
                          <span>cases {p.cases_executed ?? 0}/{p.cases_total ?? 0}</span>
                          <span>wall {formatMs(p.wall_ms)}</span>
                          <span>output hashes {p.output_hash_count ?? 0}</span>
                          <span>worker PID {String(p.sandbox?.pid ?? '—')}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
                {(execution.errors?.length ?? 0) > 0 && (
                  <div className="m2-unavailable">
                    {execution.errors?.map((e, i) => (
                      <div key={i}>worker note: {e}</div>
                    ))}
                  </div>
                )}
              </>
            )}
          </section>
        </>
      )}
    </div>
  );
}
