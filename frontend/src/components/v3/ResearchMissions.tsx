import { useCallback, useEffect, useState } from 'react';
import {
  Ban,
  CheckCircle2,
  ClipboardList,
  Download,
  FlaskConical,
  Play,
  Plus,
  ShieldCheck,
  ThumbsUp,
  XCircle,
} from 'lucide-react';
import { getJSON, postJSON } from '../../api';
import { cx } from '../../lib';
import { Badge, Bullets, CodeBlock, Empty, ErrorBox, Fold, Kv, Loading, Notice, Panel, downloadJSON, downloadText, errText, parseError, pct, V3Header } from './shared';

interface Hypothesis {
  id: string;
  name: string;
  statement: string;
  status: string;
  tested_by?: string[];
  verdict?: string | null;
  reason?: string | null;
  evidence_experiments?: string[];
  component_id?: string | null;
  kind?: string | null;
  verification?: Record<string, unknown> | null;
}

interface PlanItem {
  id: string;
  title: string;
  operation: string;
  objective?: string;
  estimated_cost_usd?: number;
  destructive?: boolean;
  requires_approval?: boolean;
  status?: string;
}

interface Experiment {
  experiment_id: string;
  title?: string;
  operation: string;
  ok?: boolean;
  completed?: boolean;
  skipped?: boolean;
  verified?: boolean;
  classification?: string;
  certificate_all_passed?: boolean;
  tests_passed?: number;
  tests_total?: number;
  reproducible?: boolean;
  invention_id?: string;
  invention_status?: string;
  component_id?: string;
  kind?: string;
  source_digest?: string;
  rejection_reasons?: string[];
  verification?: Record<string, unknown>;
  excluded_component?: string;
  necessity_observed?: boolean;
  [key: string]: unknown;
}

interface Mission {
  schema: string;
  id: string;
  created_at: string;
  updated_at?: string;
  objective: string;
  status: string;
  outcome?: string | null;
  interpretation?: {
    status: string;
    goal_id?: string | null;
    goal_title?: string | null;
    confidence?: number;
    matched_by?: string;
    unsupported_requirements?: string[];
    clarification_questions?: string[];
  };
  budget?: { limit_usd: number; estimated_planned_usd: number; spent_usd: number; remaining_usd: number; note?: string };
  approval?: {
    required: boolean;
    reasons?: string[];
    approved: boolean;
    approved_by?: string | null;
    approved_at?: string | null;
    scope?: string | null;
    note?: string | null;
  };
  hypotheses?: Hypothesis[];
  experiment_plan?: PlanItem[];
  experiments?: Experiment[];
  failure_analysis?: unknown;
  refinements?: unknown;
  architecture_comparison?: Record<string, unknown>[];
  unsupported_claims?: string[];
  limitations?: string[];
  explicit_non_claims?: string[];
  progress?: { experiments_completed: number; experiments_planned: number; fraction: number };
  reproducibility?: unknown;
  final_report?: {
    schema: string;
    title: string;
    markdown: string;
    outcome: string;
    hypotheses_supported: string[];
    hypotheses_rejected: string[];
    experiments_completed: number;
    experiments_skipped: number;
    evidence_digest: string;
  } | null;
  history?: { event?: string; at?: string; actor?: string; detail?: unknown }[];
  errors?: string[];
  ok?: boolean;
}

export default function ResearchMissions() {
  const [list, setList] = useState<{ id: string; objective: string; status: string; outcome?: string | null; created_at: string }[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [mission, setMission] = useState<Mission | null>(null);
  const [bootError, setBootError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNote, setActionNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [objective, setObjective] = useState('Clamp 2x+1 between -10 and 10');
  const [budgetUsd, setBudgetUsd] = useState(0);
  const [maxExperiments, setMaxExperiments] = useState(6);
  const [requireApproval, setRequireApproval] = useState(true);
  const [approver, setApprover] = useState('local-operator');
  const [approvalNote, setApprovalNote] = useState('');
  const [cancelReason, setCancelReason] = useState('No longer needed');

  const refreshList = useCallback(async () => {
    const res = await getJSON<{ missions: typeof list }>('/api/v3/missions');
    setList(res.missions || []);
    return res.missions || [];
  }, []);

  const loadMission = useCallback(async (id: string) => {
    setSelectedId(id);
    setActionError(null);
    setActionNote(null);
    try {
      setMission(await getJSON<Mission>(`/api/v3/missions/${encodeURIComponent(id)}`));
    } catch (err) {
      setActionError(parseError(err));
    }
  }, []);

  const boot = useCallback(async () => {
    try {
      const ms = await refreshList();
      setBootError(null);
      if (ms.length > 0 && !selectedId) {
        await loadMission(ms[0].id);
      }
    } catch (err) {
      setBootError(parseError(err));
    }
  }, [loadMission, refreshList, selectedId]);

  useEffect(() => {
    void boot();
  }, [boot]);

  const create = async () => {
    setBusy('create');
    setActionError(null);
    setActionNote(null);
    try {
      const created = await postJSON<Mission>('/api/v3/missions', {
        objective,
        budget_usd: budgetUsd,
        max_experiments: maxExperiments,
        require_approval: requireApproval,
      });
      setMission(created);
      setSelectedId(created.id);
      await refreshList();
      setActionNote(`Mission ${created.id} created with status ${created.status}.`);
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const run = async () => {
    if (!selectedId) return;
    setBusy('run');
    setActionError(null);
    setActionNote(null);
    try {
      const res = await postJSON<Mission & { errors?: string[] }>(`/api/v3/missions/${encodeURIComponent(selectedId)}/run`, {});
      if (res.ok === false) {
        setActionError(`Mission did not run: ${(res.errors || []).join('; ') || res.status}`);
      } else {
        setActionNote(`Mission finished with status ${res.status}${res.outcome ? ` (${res.outcome})` : ''}.`);
      }
      await loadMission(selectedId);
      await refreshList();
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const approve = async () => {
    if (!selectedId) return;
    setBusy('approve');
    setActionError(null);
    setActionNote(null);
    try {
      const res = await postJSON<{ ok: boolean; errors?: string[] }>(`/api/v3/missions/${encodeURIComponent(selectedId)}/approve`, {
        approver,
        note: approvalNote,
      });
      if (!res.ok) setActionError(`Approval failed: ${(res.errors || []).join('; ')}`);
      else setActionNote(`Approved by ${approver}.`);
      await loadMission(selectedId);
      await refreshList();
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const cancel = async () => {
    if (!selectedId) return;
    setBusy('cancel');
    setActionError(null);
    setActionNote(null);
    try {
      const res = await postJSON<{ ok: boolean; errors?: string[] }>(`/api/v3/missions/${encodeURIComponent(selectedId)}/cancel`, {
        reason: cancelReason,
      });
      if (!res.ok) setActionError(`Cancel failed: ${(res.errors || []).join('; ')}`);
      else setActionNote('Mission cancelled.');
      await loadMission(selectedId);
      await refreshList();
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const supported = mission?.hypotheses?.filter((h) => h.status === 'supported') || [];
  const rejectedHyps = mission?.hypotheses?.filter((h) => h.status === 'rejected') || [];
  const untested = mission?.hypotheses?.filter((h) => h.status === 'untested') || [];

  return (
    <div className="page-shell v3-page">
      <V3Header
        kicker="MORI 3.0 · Research Missions"
        title={
          <>
            A structured research loop:
            <br />
            <em>hypotheses, experiments, counterevidence, report.</em>
          </>
        }
        lede="Missions state competing hypotheses up front, plan experiments against them, test each one with the same deterministic validators, and write an evidence report that separates supported claims from rejected hypotheses."
      />

      {bootError && <ErrorBox message={bootError} onRetry={() => void boot()} />}

      <div className="v3-stack">
        <Panel title="Start a research mission" subtitle="Expensive or destructive plans require explicit approval before anything executes.">
          <div className="v3-form">
            <div className="v3-field">
              <label htmlFor="v3-mission-objective">Objective</label>
              <textarea
                id="v3-mission-objective"
                className="v3-textarea"
                rows={2}
                value={objective}
                onChange={(e) => setObjective(e.target.value)}
              />
            </div>
            <div className="v3-form-row">
              <div className="v3-field v3-field--narrow">
                <label htmlFor="v3-mission-budget">Budget (USD)</label>
                <input
                  id="v3-mission-budget"
                  type="number"
                  min={0}
                  className="v3-input"
                  value={budgetUsd}
                  onChange={(e) => setBudgetUsd(Number(e.target.value))}
                />
              </div>
              <div className="v3-field v3-field--narrow">
                <label htmlFor="v3-mission-max">Max experiments</label>
                <select
                  id="v3-mission-max"
                  className="v3-select"
                  value={maxExperiments}
                  onChange={(e) => setMaxExperiments(Number(e.target.value))}
                >
                  {[1, 2, 3, 4, 6, 8, 12].map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              </div>
              <label className="v3-checkbox">
                <input type="checkbox" checked={requireApproval} onChange={(e) => setRequireApproval(e.target.checked)} />
                Require approval before running
              </label>
              <button type="button" className="btn btn--primary btn--sm" onClick={() => void create()} disabled={busy !== null || !objective.trim()}>
                {busy === 'create' ? <Loading label="Planning…" /> : <><Plus size={14} /> Create mission</>}
              </button>
            </div>
          </div>
        </Panel>

        {actionError && <ErrorBox message={actionError} />}
        {actionNote && <Notice tone="ok">{actionNote}</Notice>}

        <div className="v3-grid v3-grid--2" style={{ alignItems: 'start' }}>
          <Panel title="Missions" subtitle="Stored mission history">
            {list.length === 0 ? (
              <Empty title="No research missions yet.">Create one above to see its hypotheses and experiment plan.</Empty>
            ) : (
              <div className="v3-card-list">
                {list.map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    className={cx('v3-item v3-item--selectable', selectedId === m.id && 'v3-item--active')}
                    onClick={() => void loadMission(m.id)}
                  >
                    <div className="v3-item__head">
                      <span className="v3-item__title">{m.objective}</span>
                      <Badge tone={m.status === 'completed' ? 'ok' : m.status === 'cancelled' || m.status === 'failed' ? 'bad' : 'warn'}>
                        {m.status}
                      </Badge>
                    </div>
                    <div className="v3-item__meta">
                      <span className="v3-mono">{m.id}</span>
                      {m.outcome && <Badge tone="accent">{m.outcome}</Badge>}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </Panel>

          {mission ? (
            <div className="v3-stack">
              <Panel
                title="Mission control"
                subtitle={`${mission.id} · updated ${mission.updated_at || mission.created_at}`}
                actions={
                  <>
                    <Badge tone={mission.status === 'completed' ? 'ok' : mission.status === 'cancelled' || mission.status === 'failed' ? 'bad' : 'warn'}>
                      {mission.status}
                    </Badge>
                    {mission.outcome && <Badge tone="accent">{mission.outcome}</Badge>}
                  </>
                }
              >
                <p>{mission.objective}</p>
                <Kv
                  items={[
                    { label: 'Interpretation', value: mission.interpretation?.goal_id ? `${mission.interpretation.goal_title} (${mission.interpretation.goal_id})` : mission.interpretation?.status || '—' },
                    { label: 'Matched by', value: mission.interpretation?.matched_by || '—' },
                    { label: 'Budget limit', value: `$${(mission.budget?.limit_usd ?? 0).toFixed(2)}` },
                    { label: 'Spent', value: `$${(mission.budget?.spent_usd ?? 0).toFixed(2)}` },
                    { label: 'Budget note', value: mission.budget?.note || '—' },
                    { label: 'Approval required', value: mission.approval?.required ? 'yes' : 'no' },
                    { label: 'Approved', value: mission.approval?.approved ? `yes by ${mission.approval.approved_by} (${mission.approval.scope})` : 'no' },
                    { label: 'Progress', value: `${mission.progress?.experiments_completed ?? 0}/${mission.progress?.experiments_planned ?? (mission.experiment_plan?.length || 0)} experiments` },
                  ]}
                />
                {mission.progress && (
                  <div className="ch-bar" aria-hidden>
                    <span style={{ width: `${Math.round((mission.progress.fraction || 0) * 100)}%` }} />
                  </div>
                )}

                {mission.approval?.required && !mission.approval.approved && mission.status !== 'cancelled' && (
                  <Notice tone="warn">
                    <strong>Approval gate.</strong> Planned experiments: {mission.experiment_plan?.map((p) => p.title).join(' · ') || '—'}
                    {mission.approval.reasons && mission.approval.reasons.length > 0 && (
                      <ul className="v3-bullets" style={{ marginTop: 6 }}>
                        {mission.approval.reasons.map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    )}
                    <div className="v3-form-row" style={{ marginTop: 10 }}>
                      <div className="v3-field v3-field--narrow">
                        <label htmlFor="v3-mission-approver">Approver</label>
                        <input id="v3-mission-approver" className="v3-input" value={approver} onChange={(e) => setApprover(e.target.value)} />
                      </div>
                      <div className="v3-field">
                        <label htmlFor="v3-mission-approval-note">Note</label>
                        <input
                          id="v3-mission-approval-note"
                          className="v3-input"
                          value={approvalNote}
                          onChange={(e) => setApprovalNote(e.target.value)}
                          placeholder="Scope or reason for approval"
                        />
                      </div>
                      <button type="button" className="btn btn--primary btn--sm" onClick={() => void approve()} disabled={busy !== null || !approver.trim()}>
                        {busy === 'approve' ? <Loading label="Approving…" /> : <><ThumbsUp size={14} /> Approve experiments</>}
                      </button>
                    </div>
                  </Notice>
                )}

                <div className="v3-actions">
                  <button type="button" className="btn btn--primary btn--sm" onClick={() => void run()} disabled={busy !== null}>
                    {busy === 'run' ? <><FlaskConical size={14} className="spin" /> Running experiments…</> : <><Play size={14} /> Run mission</>}
                  </button>
                  {mission.status !== 'cancelled' && mission.status !== 'completed' && (
                    <>
                      <input
                        className="v3-input"
                        style={{ maxWidth: 230 }}
                        value={cancelReason}
                        onChange={(e) => setCancelReason(e.target.value)}
                        aria-label="Cancellation reason"
                      />
                      <button type="button" className="btn btn--ghost btn--sm" onClick={() => void cancel()} disabled={busy !== null}>
                        {busy === 'cancel' ? <Loading label="Cancelling…" /> : <><Ban size={14} /> Cancel</>}
                      </button>
                    </>
                  )}
                </div>
              </Panel>

              <Panel
                title={
                  <span>
                    Competing hypotheses <Badge tone="warn">hypotheses, not verified discoveries</Badge>
                  </span>
                }
                subtitle="Every hypothesis starts untested. Experiments may support or reject it; rejected hypotheses are retained with reasons."
              >
                <div className="v3-card-list">
                  {(mission.hypotheses || []).map((h) => (
                    <div
                      key={h.id}
                      className={cx(
                        'v3-evidence',
                        h.status === 'supported' ? 'v3-evidence--verified' : h.status === 'rejected' ? 'v3-evidence--failed' : 'v3-evidence--hypothesis',
                      )}
                    >
                      <div className="v3-item__head">
                        <span className="v3-item__title">
                          {h.id} · {h.name}
                        </span>
                        <Badge tone={h.status === 'supported' ? 'ok' : h.status === 'rejected' ? 'bad' : 'warn'}>{h.status}</Badge>
                      </div>
                      <p className="v3-muted">{h.statement}</p>
                      {h.verdict && <p className="v3-small">Verdict: {h.verdict}</p>}
                      {h.reason && <p className="v3-small">Reason: {h.reason}</p>}
                      {h.component_id && (
                        <p className="v3-small">
                          Component: <span className="v3-mono">{h.component_id}</span> {h.kind ? `(${h.kind})` : ''}
                        </p>
                      )}
                      {h.tested_by && h.tested_by.length > 0 && <p className="v3-small">Tested by: {h.tested_by.join(', ')}</p>}
                    </div>
                  ))}
                </div>
                <Kv
                  items={[
                    { label: 'Supported hypotheses', value: supported.length ? supported.map((h) => h.name).join(', ') : 'none' },
                    { label: 'Rejected hypotheses', value: rejectedHyps.length ? rejectedHyps.map((h) => h.name).join(', ') : 'none' },
                    { label: 'Still untested', value: untested.length ? untested.map((h) => h.name).join(', ') : 'none' },
                  ]}
                />
              </Panel>

              <Panel title="Experiment plan & results" subtitle="Skipped conditional experiments are marked skipped, never invented.">
                <div className="v3-table-wrap">
                  <table className="v3-table">
                    <thead>
                      <tr>
                        <th>ID</th>
                        <th>Operation / title</th>
                        <th>Plan status</th>
                        <th>Result</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(mission.experiment_plan || []).map((p) => {
                        const ex = (mission.experiments || []).find((e) => e.experiment_id === p.id);
                        return (
                          <tr key={p.id}>
                            <td className="v3-mono">{p.id}</td>
                            <td>
                              <strong>{p.title}</strong>
                              <div className="v3-small">{p.operation}</div>
                            </td>
                            <td>
                              <Badge tone={p.status === 'completed' ? 'ok' : p.status === 'skipped' ? 'neutral' : 'warn'}>{p.status || 'planned'}</Badge>
                            </td>
                            <td>
                              {!ex ? (
                                <span className="v3-small">not run</span>
                              ) : ex.skipped ? (
                                <Badge tone="neutral">skipped</Badge>
                              ) : (
                                <div className="v3-stack" style={{ gap: 4 }}>
                                  <div className="v3-inline-list">
                                    {typeof ex.verified === 'boolean' && (
                                      <Badge tone={ex.verified ? 'ok' : 'bad'}>{ex.verified ? 'verified' : 'not verified'}</Badge>
                                    )}
                                    {ex.classification && <Badge tone="info">{ex.classification}</Badge>}
                                    {ex.invention_status && <Badge tone="accent">{ex.invention_status}</Badge>}
                                    {ex.tests_passed != null && (
                                      <Badge tone="neutral">
                                        {String(ex.tests_passed)}/{String(ex.tests_total)} tests
                                      </Badge>
                                    )}
                                  </div>
                                  {ex.component_id && <span className="v3-mono">{ex.component_id}</span>}
                                  {ex.excluded_component && <span className="v3-small">excluded: {String(ex.excluded_component)}</span>}
                                  {ex.rejection_reasons && ex.rejection_reasons.length > 0 && <span className="v3-small">{ex.rejection_reasons.join('; ')}</span>}
                                </div>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                {mission.experiments && mission.experiments.length > 0 && (
                  <Fold summary="Raw experiment records">
                    <CodeBlock value={mission.experiments} maxHeight={300} />
                  </Fold>
                )}
              </Panel>

              <Panel title="Architecture comparison & failure analysis">
                {mission.architecture_comparison && mission.architecture_comparison.length > 0 ? (
                  <div className="v3-card-list">
                    {mission.architecture_comparison.map((a, i) => (
                      <div key={i} className="v3-item">
                        <div className="v3-item__head">
                          <span className="v3-item__title">{String(a.architecture ?? a.name ?? `Architecture ${i + 1}`)}</span>
                          {typeof a.verified === 'boolean' && <Badge tone={a.verified ? 'ok' : 'bad'}>{a.verified ? 'verified' : 'not verified'}</Badge>}
                        </div>
                        <Kv
                          items={[
                            { label: 'Kind', value: String(a.kind ?? '—') },
                            { label: 'Component', value: String(a.component_id ?? '—') },
                            { label: 'Note', value: String(a.note ?? '—') },
                          ]}
                        />
                        {Boolean(a.verification) && typeof a.verification === 'object' && (
                          <p className="v3-small v3-mono">{JSON.stringify(a.verification).slice(0, 260)}</p>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="v3-muted">No architecture comparison recorded yet.</p>
                )}
                <Fold summary="Failure analysis">
                  <CodeBlock value={mission.failure_analysis ?? []} maxHeight={220} />
                </Fold>
                <Fold summary="Refinements">
                  <CodeBlock value={mission.refinements ?? []} maxHeight={220} />
                </Fold>
              </Panel>

              {(mission.unsupported_claims?.length || mission.limitations?.length || mission.explicit_non_claims?.length) && (
                <Panel title="Claims, limitations & scope">
                  {mission.unsupported_claims && mission.unsupported_claims.length > 0 && (
                    <Notice tone="warn">
                      <strong>Unsupported claims explicitly excluded</strong>
                      <Bullets items={mission.unsupported_claims} />
                    </Notice>
                  )}
                  <div className="v3-label">Limitations</div>
                  <Bullets items={mission.limitations} />
                  <div className="v3-label">Explicit non-claims</div>
                  <Bullets items={mission.explicit_non_claims} />
                </Panel>
              )}

              {mission.final_report ? (
                <Panel
                  title="Final evidence report"
                  subtitle={`${mission.final_report.schema} · digest ${mission.final_report.evidence_digest}`}
                  actions={
                    <>
                      <button
                        type="button"
                        className="btn btn--ghost btn--sm"
                        onClick={() => downloadText(`mission-${mission.id}-report.md`, mission.final_report!.markdown, 'text/markdown')}
                      >
                        <Download size={13} /> Markdown
                      </button>
                      <button type="button" className="btn btn--ghost btn--sm" onClick={() => downloadJSON(`mission-${mission.id}-report.json`, mission.final_report)}>
                        <Download size={13} /> JSON
                      </button>
                    </>
                  }
                >
                  <Kv
                    items={[
                      { label: 'Outcome', value: mission.final_report.outcome },
                      { label: 'Experiments completed', value: String(mission.final_report.experiments_completed) },
                      { label: 'Experiments skipped', value: String(mission.final_report.experiments_skipped) },
                      { label: 'Hypotheses supported', value: mission.final_report.hypotheses_supported.join(', ') || 'none' },
                      { label: 'Hypotheses rejected', value: mission.final_report.hypotheses_rejected.join(', ') || 'none' },
                    ]}
                  />
                  <pre className="v3-markdown">{mission.final_report.markdown}</pre>
                </Panel>
              ) : (
                <Panel title="Final evidence report">
                  <Empty title="No final report yet.">
                    Run the mission (and approve it first if required) to generate its evidence report.
                  </Empty>
                </Panel>
              )}
            </div>
          ) : (
            <Panel title="Mission detail">
              <Empty title="Select or create a mission.">Its hypotheses, experiment plan and report will appear here.</Empty>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
