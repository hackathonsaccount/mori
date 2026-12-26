import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Download,
  Eye,
  Flag,
  GitBranch,
  Link2,
  MessageSquare,
  Network,
  RefreshCw,
  Repeat,
  Search,
  ShieldCheck,
  Upload,
} from 'lucide-react';
import { getJSON, postJSON } from '../../api';
import { cx } from '../../lib';
import { Badge, Bullets, CheckRow, CodeBlock, Empty, ErrorBox, Fold, Kv, Loading, Notice, Panel, downloadJSON, parseError, pct, V3Header } from './shared';

interface NetworkOverview {
  schema: string;
  mori_version?: string;
  records_total: number;
  identity_counts: Record<string, number>;
  identity_types: string[];
  reproduction_failure_reports: number;
  annotations: number;
  evidence_first_ranking: {
    record_id: string;
    title?: string;
    identity_type?: string;
    goal_id?: string;
    evidence_quality?: number;
    label?: string;
    replications_succeeded?: number;
    replications_failed?: number;
  }[];
  ranking_rule?: string;
  limitations?: string[];
}

interface EvidenceQuality {
  score: number;
  label?: string;
  factors?: { factor: string; weight: number; detail: string }[];
  no_social_metrics_used?: boolean;
  note?: string;
}

interface CertVerification {
  classification?: string;
  verified?: boolean;
  signature_valid?: boolean;
  signature_checked?: boolean;
  document_type?: string;
  reasons?: string[];
  artifact_digest?: string;
  key_source?: string;
  signature_metadata?: { key_id?: string; key_fingerprint?: string; algorithm?: string; issued_at?: string; expires_at?: string | null };
  non_claims?: string[];
  limitations?: string[];
}

interface NetworkAnnotation {
  id: string;
  note: string;
  author?: string;
  tags?: string[];
  created_at?: string;
  note_on_credibility?: string;
}

interface NetworkRecord {
  schema: string;
  id: string;
  created_at?: string;
  updated_at?: string;
  mori_version?: string;
  title?: string;
  description?: string;
  publisher?: string;
  identity_type: string;
  status?: string;
  parent_record_id?: string | null;
  supersedes?: string | null;
  tags?: string[];
  run_id?: string | null;
  goal_id?: string | null;
  certificate_envelope?: Record<string, unknown> | null;
  certificate_artifact?: Record<string, unknown> | null;
  certificate_verification?: CertVerification;
  evidence?: {
    classification?: string;
    claim_type?: string;
    verified?: boolean;
    sequence?: string[];
    uses_latent?: boolean;
    tests_passed?: number;
    tests_total?: number;
    reproducible?: boolean;
    registry_fingerprint?: string;
    mori_version?: string;
    artifact_digest?: string;
    goal_id?: string;
  };
  bundle?: Record<string, unknown>;
  bundle_digest?: string;
  evidence_quality?: EvidenceQuality;
  annotations?: NetworkAnnotation[];
  replication_events?: unknown[];
  replication_summary?: {
    total_events?: number;
    succeeded_independent?: number;
    failed_independent?: number;
    distinct_replicators?: string[];
    outcome?: string;
  };
  risk_flags?: Record<string, unknown>;
  replication?: Record<string, unknown> | null;
  identity_history?: unknown[];
}

interface RecordLite {
  id: string;
  title?: string;
  goal_id?: string | null;
  identity_type: string;
  status?: string;
  publisher?: string;
  evidence_quality?: EvidenceQuality;
  tags?: string[];
  created_at?: string;
}

interface RunLite {
  id: string;
  goal_id: string;
  goal_short_title?: string;
  classification?: string;
}

interface PublishResponse {
  ok: boolean;
  status: string;
  errors?: string[];
  record?: NetworkRecord;
}

interface ReplicateResponse {
  ok: boolean;
  status: string;
  errors?: string[];
  reasons?: string[];
  replication_record?: NetworkRecord;
  comparison?: {
    outcome?: string;
    checks?: Record<string, boolean>;
    fresh_run_id?: string;
    [key: string]: unknown;
  };
}

const IDENTITY_TYPES = ['original', 'independent_replication', 'modified', 'failed_replication', 'superseded'];

function identityTone(t: string): 'ok' | 'warn' | 'bad' | 'info' | 'accent' | 'neutral' {
  switch (t) {
    case 'original':
      return 'ok';
    case 'independent_replication':
      return 'accent';
    case 'modified':
      return 'info';
    case 'failed_replication':
      return 'bad';
    case 'superseded':
      return 'warn';
    default:
      return 'neutral';
  }
}

export default function DiscoveryNetwork() {
  const [overview, setOverview] = useState<NetworkOverview | null>(null);
  const [records, setRecords] = useState<RecordLite[]>([]);
  const [runs, setRuns] = useState<RunLite[]>([]);
  const [bootError, setBootError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [filterIdentity, setFilterIdentity] = useState('');
  const [filterGoal, setFilterGoal] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<NetworkRecord | null>(null);

  const [runId, setRunId] = useState('');
  const [identityType, setIdentityType] = useState('original');
  const [parentRecordId, setParentRecordId] = useState('');
  const [publisher, setPublisher] = useState('local-user');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [tags, setTags] = useState('');
  const [sign, setSign] = useState(true);
  const [publishResult, setPublishResult] = useState<PublishResponse | null>(null);

  const [annNote, setAnnNote] = useState('');
  const [annAuthor, setAnnAuthor] = useState('local-reviewer');
  const [annResult, setAnnResult] = useState<Record<string, unknown> | null>(null);
  const [replicator, setReplicator] = useState('independent-replicator');
  const [replicateNote, setReplicateNote] = useState('');
  const [replicateResult, setReplicateResult] = useState<ReplicateResponse | null>(null);
  const [failReason, setFailReason] = useState('');
  const [failReporter, setFailReporter] = useState('local-reviewer');
  const [failResult, setFailResult] = useState<Record<string, unknown> | null>(null);

  const [inspectResult, setInspectResult] = useState<Record<string, unknown> | null>(null);
  const [related, setRelated] = useState<Record<string, unknown> | null>(null);
  const [lineage, setLineage] = useState<Record<string, unknown> | null>(null);

  const [importDraft, setImportDraft] = useState('');
  const [importResult, setImportResult] = useState<Record<string, unknown> | null>(null);

  const loadOverview = useCallback(async () => {
    setOverview(await getJSON<NetworkOverview>('/api/v3/network/overview'));
  }, []);

  const loadRecords = useCallback(async () => {
    const params = new URLSearchParams({ limit: '100' });
    if (filterIdentity) params.set('identity_type', filterIdentity);
    if (filterGoal.trim()) params.set('goal_id', filterGoal.trim());
    const res = await getJSON<{ records: RecordLite[] }>(`/api/v3/network/records?${params.toString()}`);
    setRecords(res.records || []);
  }, [filterIdentity, filterGoal]);

  const loadRecord = useCallback(async (id: string) => {
    setSelectedId(id);
    setInspectResult(null);
    setRelated(null);
    setLineage(null);
    setReplicateResult(null);
    setFailResult(null);
    setAnnResult(null);
    try {
      setSelected(await getJSON<NetworkRecord>(`/api/v3/network/records/${encodeURIComponent(id)}`));
    } catch (err) {
      setActionError(parseError(err));
    }
  }, []);

  const loadAll = useCallback(async () => {
    try {
      const [r] = await Promise.all([
        getJSON<{ runs: RunLite[] }>('/api/runs?limit=30'),
        loadOverview(),
        loadRecords(),
      ]);
      setRuns(r.runs || []);
      setRunId((prev) => prev || r.runs?.[0]?.id || '');
      setBootError(null);
    } catch (err) {
      setBootError(parseError(err));
    }
  }, [loadOverview, loadRecords]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const refreshAfterChange = async (id?: string) => {
    await Promise.all([loadOverview(), loadRecords()]);
    if (id) await loadRecord(id);
  };

  const doPublish = async () => {
    setActionError(null);
    setNote(null);
    setPublishResult(null);
    if (!runId) {
      setActionError('Select a stored run to publish.');
      return;
    }
    if (identityType !== 'original' && !parentRecordId.trim()) {
      setActionError('Non-original records must reference a parent record id (parent_record_id).');
      return;
    }
    setBusy('publish');
    try {
      const body: Record<string, unknown> = {
        run_id: runId,
        identity_type: identityType,
        publisher,
        description,
        sign,
        tags: tags
          .split(',')
          .map((t) => t.trim())
          .filter(Boolean)
          .slice(0, 12),
      };
      if (title.trim()) body.title = title.trim();
      if (parentRecordId.trim()) body.parent_record_id = parentRecordId.trim();
      const res = await postJSON<PublishResponse>('/api/v3/network/publish', body);
      setPublishResult(res);
      if (res.ok && res.record) {
        setNote(`Published record ${res.record.id} (${res.record.identity_type}).`);
        await refreshAfterChange(res.record.id);
      } else {
        setActionError(`Publication rejected: ${(res.errors || []).join('; ') || res.status}`);
      }
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const doAnnotate = async () => {
    if (!selected) return;
    setActionError(null);
    setNote(null);
    setAnnResult(null);
    setBusy('annotate');
    try {
      const res = await postJSON<Record<string, unknown>>(`/api/v3/network/records/${encodeURIComponent(selected.id)}/annotate`, {
        note: annNote,
        author: annAuthor,
        tags: [],
      });
      setAnnResult(res);
      if (res.ok) {
        setNote('Annotation recorded. Annotations never modify evidence quality scores.');
        setAnnNote('');
        await refreshAfterChange(selected.id);
      } else {
        setActionError(`Annotation failed: ${((res.errors as string[] | undefined) || [String(res.status)]).join('; ')}`);
      }
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const doReplicate = async () => {
    if (!selected) return;
    setActionError(null);
    setNote(null);
    setReplicateResult(null);
    setBusy('replicate');
    try {
      const res = await postJSON<ReplicateResponse>(`/api/v3/network/records/${encodeURIComponent(selected.id)}/replicate`, {
        replicator,
        note: replicateNote,
      });
      setReplicateResult(res);
      if (res.ok) {
        setNote(`Independent replication completed: ${res.comparison?.outcome || res.status}.`);
        if (res.replication_record?.id) await refreshAfterChange(res.replication_record.id);
        else await refreshAfterChange(selected.id);
      } else {
        setActionError(`Replication failed: ${(res.reasons || res.errors || [res.status]).join('; ')}`);
        await refreshAfterChange(selected.id);
      }
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const doFailureReport = async () => {
    if (!selected) return;
    setActionError(null);
    setNote(null);
    setFailResult(null);
    setBusy('failure');
    try {
      const res = await postJSON<Record<string, unknown>>(`/api/v3/network/records/${encodeURIComponent(selected.id)}/failure-report`, {
        reason: failReason,
        reporter: failReporter,
      });
      setFailResult(res);
      if (res.ok) {
        setNote('Reproduction failure report stored and attached to the record.');
        setFailReason('');
        await refreshAfterChange(selected.id);
      } else {
        setActionError(`Failure report rejected: ${((res.errors as string[] | undefined) || [String(res.status)]).join('; ')}`);
      }
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const doInspect = async () => {
    if (!selected) return;
    setActionError(null);
    setInspectResult(null);
    setBusy('inspect');
    try {
      setInspectResult(await postJSON<Record<string, unknown>>('/api/v3/network/inspect', { record_id: selected.id }));
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const doRelated = async () => {
    if (!selected) return;
    setActionError(null);
    setRelated(null);
    setBusy('related');
    try {
      setRelated(await getJSON<Record<string, unknown>>(`/api/v3/network/records/${encodeURIComponent(selected.id)}/related`));
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const doLineage = async () => {
    if (!selected) return;
    setActionError(null);
    setLineage(null);
    setBusy('lineage');
    try {
      setLineage(await getJSON<Record<string, unknown>>(`/api/v3/network/records/${encodeURIComponent(selected.id)}/lineage`));
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const doExport = async () => {
    setActionError(null);
    setNote(null);
    setBusy('export');
    try {
      const bundle = await getJSON<Record<string, unknown>>('/api/v3/network/export');
      downloadJSON('mori-network-exchange-bundle.json', bundle);
      setImportDraft(JSON.stringify(bundle, null, 2));
      setNote('Exchange bundle exported. Imported records are marked imported_unverified_lineage and their evidence is re-verified locally.');
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const doImport = async () => {
    setActionError(null);
    setNote(null);
    setImportResult(null);
    let parsed: unknown;
    try {
      parsed = JSON.parse(importDraft);
    } catch (err) {
      setActionError(`JSON parse error: ${parseError(err)}`);
      return;
    }
    setBusy('import');
    try {
      const res = await postJSON<Record<string, unknown>>('/api/v3/network/import', parsed);
      setImportResult(res);
      if (res.ok) {
        setNote('Import bundle verified and processed.');
        await refreshAfterChange();
      } else {
        setActionError(`Import rejected: ${((res.errors as string[] | undefined) || ['invalid bundle']).join('; ')}`);
      }
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const clearMessages = () => {
    setActionError(null);
    setNote(null);
  };

  return (
    <div className="page-shell v3-page">
      <V3Header
        kicker="MORI 3.0 · Discovery Network"
        title={
          <>
            Share evidence, not popularity.
            <br />
            <em>Replicate locally — credibility comes from verification.</em>
          </>
        }
        lede="Records carry signed certificates and reproduction bundles. Identity distinguishes originals, independent replications, modifications and failed replications. Ranking uses locally re-computed evidence quality — there are no likes, views or follower metrics."
      />

      {bootError && <ErrorBox message={bootError} onRetry={() => void loadAll()} />}
      {actionError && <ErrorBox message={actionError} />}
      {note && <Notice tone="ok">{note}</Notice>}

      <div className="v3-stack" style={{ marginTop: 14 }}>
        {overview && (
          <Panel
            title="Network overview"
            subtitle={`${overview.schema} · ${overview.records_total} record(s) · ${overview.annotations} annotation(s) · ${overview.reproduction_failure_reports} failure report(s)`}
            actions={
              <>
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => void loadAll()} disabled={busy !== null}>
                  <RefreshCw size={13} /> Refresh
                </button>
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => void doExport()} disabled={busy !== null}>
                  {busy === 'export' ? <Loading label="Exporting…" /> : <><Download size={13} /> Export exchange bundle</>}
                </button>
              </>
            }
          >
            <div className="v3-stat-grid">
              <div className="v3-stat">
                <div className="v3-stat__label">Records</div>
                <div className="v3-stat__value">{overview.records_total}</div>
              </div>
              {IDENTITY_TYPES.map((t) => (
                <div key={t} className="v3-stat">
                  <div className="v3-stat__label">{t.replace(/_/g, ' ')}</div>
                  <div className="v3-stat__value">{overview.identity_counts?.[t] ?? 0}</div>
                </div>
              ))}
            </div>
            <Notice tone="warn">
              <strong>Ranking rule.</strong> {overview.ranking_rule || 'Ordered by locally computed evidence quality. No social metrics are used.'}
            </Notice>
            {overview.evidence_first_ranking && overview.evidence_first_ranking.length > 0 && (
              <div className="v3-table-wrap">
                <table className="v3-table">
                  <thead>
                    <tr>
                      <th>Record</th>
                      <th>Identity</th>
                      <th>Goal</th>
                      <th>Evidence quality</th>
                      <th>Replications</th>
                    </tr>
                  </thead>
                  <tbody>
                    {overview.evidence_first_ranking.map((r) => (
                      <tr key={r.record_id} onClick={() => void loadRecord(r.record_id)} style={{ cursor: 'pointer', background: selectedId === r.record_id ? 'var(--lavender-wash)' : undefined }}>
                        <td>
                          <strong>{r.title || r.record_id}</strong>
                          <div className="v3-small v3-mono">{r.record_id}</div>
                        </td>
                        <td>
                          <Badge tone={identityTone(r.identity_type || '')}>{r.identity_type || '—'}</Badge>
                        </td>
                        <td>{r.goal_id || '—'}</td>
                        <td className="is-num">
                          {r.evidence_quality != null ? r.evidence_quality.toFixed(2) : '—'}
                          <div className="v3-small">{r.label || ''}</div>
                        </td>
                        <td className="is-num">
                          {r.replications_succeeded ?? 0} ok / {r.replications_failed ?? 0} failed
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <Fold summary="Network limitations & governance">
              <Bullets items={overview.limitations || []} />
            </Fold>
          </Panel>
        )}

        <div className="v3-grid v3-grid--2" style={{ alignItems: 'start' }}>
          <Panel
            title="Publish a record"
            subtitle="Publish a stored run with its certificate. The certificate is re-verified locally before publication; signed envelopes are checked for authenticity."
          >
            {runs.length === 0 ? (
              <Empty title="No stored runs available.">
                Run discovery first in <a href="#/discovery-studio" style={{ textDecoration: 'underline' }}>Discovery Studio</a>.
              </Empty>
            ) : (
              <div className="v3-form">
                <div className="v3-field">
                  <label htmlFor="v3-net-run">Stored run</label>
                  <select id="v3-net-run" className="v3-select" value={runId} onChange={(e) => setRunId(e.target.value)}>
                    {runs.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.id} · {r.goal_id} · {r.classification || '—'}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="v3-form-row">
                  <div className="v3-field">
                    <label htmlFor="v3-net-identity">Identity type</label>
                    <select id="v3-net-identity" className="v3-select" value={identityType} onChange={(e) => setIdentityType(e.target.value)}>
                      {IDENTITY_TYPES.filter((t) => t !== 'independent_replication' && t !== 'failed_replication').map((t) => (
                        <option key={t} value={t}>
                          {t}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="v3-field">
                    <label htmlFor="v3-net-publisher">Publisher</label>
                    <input id="v3-net-publisher" className="v3-input" value={publisher} onChange={(e) => setPublisher(e.target.value)} />
                  </div>
                </div>
                {identityType !== 'original' && (
                  <div className="v3-field">
                    <label htmlFor="v3-net-parent">Parent record id (required for non-original records)</label>
                    <input
                      id="v3-net-parent"
                      className="v3-input"
                      value={parentRecordId}
                      onChange={(e) => setParentRecordId(e.target.value)}
                      placeholder="net_…"
                      list="v3-net-parent-list"
                    />
                    <datalist id="v3-net-parent-list">
                      {records.map((r) => (
                        <option key={r.id} value={r.id} />
                      ))}
                    </datalist>
                  </div>
                )}
                <div className="v3-field">
                  <label htmlFor="v3-net-title">Title (optional)</label>
                  <input id="v3-net-title" className="v3-input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Derived from certificate if blank" />
                </div>
                <div className="v3-field">
                  <label htmlFor="v3-net-desc">Description</label>
                  <textarea id="v3-net-desc" className="v3-textarea" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
                </div>
                <div className="v3-form-row">
                  <div className="v3-field">
                    <label htmlFor="v3-net-tags">Tags (comma separated)</label>
                    <input id="v3-net-tags" className="v3-input" value={tags} onChange={(e) => setTags(e.target.value)} placeholder="demo, csv" />
                  </div>
                  <label className="v3-checkbox">
                    <input type="checkbox" checked={sign} onChange={(e) => setSign(e.target.checked)} />
                    Sign certificate envelope (Ed25519)
                  </label>
                </div>
                <div className="v3-actions">
                  <button type="button" className="btn btn--primary btn--sm" onClick={() => void doPublish()} disabled={busy !== null || !runId}>
                    {busy === 'publish' ? <Loading label="Publishing…" /> : <><Upload size={14} /> Publish record</>}
                  </button>
                </div>
                {publishResult && !publishResult.ok && (
                  <Notice tone="bad">
                    <strong>Publication refused ({publishResult.status}).</strong>
                    <Bullets items={publishResult.errors || []} />
                  </Notice>
                )}
                {publishResult?.ok && publishResult.record && (
                  <Notice tone="ok">
                    <strong>Published {publishResult.record.id}</strong> as {publishResult.record.identity_type}. Evidence quality{' '}
                    {publishResult.record.evidence_quality?.score?.toFixed?.(2) ?? '—'}.
                  </Notice>
                )}
              </div>
            )}
          </Panel>

          <Panel
            title="Exchange import"
            subtitle="Bundles are integrity-checked with a digest. Imported records are not trusted: their evidence is locally re-verified and lineage is marked imported."
          >
            <div className="v3-field">
              <label htmlFor="v3-net-import">Exchange bundle JSON</label>
              <textarea
                id="v3-net-import"
                className="v3-textarea v3-textarea--code"
                rows={8}
                value={importDraft}
                onChange={(e) => setImportDraft(e.target.value)}
                spellCheck={false}
                placeholder="Paste a mori.network.exchange_bundle.v1 JSON document, or click Export above to fill it…"
              />
            </div>
            <div className="v3-actions">
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => void doImport()} disabled={busy !== null || !importDraft.trim()}>
                {busy === 'import' ? <Loading label="Importing…" /> : <><Upload size={14} /> Import exchange bundle</>}
              </button>
            </div>
            {importResult && (
              <Notice tone={importResult.ok ? 'ok' : 'bad'}>
                <strong>{importResult.ok ? 'Bundle processed.' : 'Bundle rejected.'}</strong>
                {Array.isArray(importResult.errors) && (importResult.errors as string[]).length > 0 && <Bullets items={importResult.errors as string[]} />}
                <pre className="v3-markdown" style={{ marginTop: 8, maxHeight: 200 }}>
                  {JSON.stringify(importResult, null, 2)}
                </pre>
              </Notice>
            )}
            <Fold summary="What import and export do not claim">
              <Bullets
                items={[
                  'A bundle digest proves integrity of bundle contents only; it does not prove who created the bundle.',
                  'Imported records are labelled imported_unverified_lineage and their claimed evidence is ignored until verified locally.',
                  'There is no federated transport, peer identity PKI or Sybil resistance in this local single-node implementation.',
                ]}
              />
            </Fold>
          </Panel>
        </div>

        <Panel
          title="Records"
          subtitle={`${records.length} matching record(s) · select a record to inspect, annotate, replicate or report a reproduction failure`}
          actions={
            <>
              <select className="v3-select" value={filterIdentity} onChange={(e) => setFilterIdentity(e.target.value)} aria-label="Filter by identity type">
                <option value="">All identity types</option>
                {IDENTITY_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
              <input
                className="v3-input"
                style={{ width: 170 }}
                value={filterGoal}
                onChange={(e) => setFilterGoal(e.target.value)}
                placeholder="Filter goal id"
                aria-label="Filter by goal id"
              />
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => void loadRecords()} disabled={busy !== null}>
                <Search size={13} /> Apply filters
              </button>
            </>
          }
        >
          {records.length === 0 ? (
            <Empty title="No network records match.">
              Publish a stored run above, or clear the filters. Independent replications created from a record will also appear here.
            </Empty>
          ) : (
            <div className="v3-card-list">
              {records.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  className={cx('v3-item v3-item--selectable', selectedId === r.id && 'v3-item--active')}
                  onClick={() => void loadRecord(r.id)}
                >
                  <div className="v3-item__head">
                    <span className="v3-item__title">{r.title || r.id}</span>
                    <div className="v3-item__meta">
                      <Badge tone={identityTone(r.identity_type)}>{r.identity_type}</Badge>
                      {r.evidence_quality && <Badge tone="info">evidence {r.evidence_quality.score?.toFixed?.(2) ?? '—'}</Badge>}
                    </div>
                  </div>
                  <div className="v3-item__meta">
                    <span className="v3-mono">{r.id}</span>
                    {r.goal_id && <Badge tone="neutral">{r.goal_id}</Badge>}
                    {r.publisher && <span className="v3-small">by {r.publisher}</span>}
                    {r.tags && r.tags.length > 0 && <span className="v3-small">tags: {r.tags.join(', ')}</span>}
                  </div>
                </button>
              ))}
            </div>
          )}
        </Panel>

        {selected && (
          <>
            <Panel
              title={`Record detail · ${selected.title || selected.id}`}
              subtitle={`${selected.schema} · ${selected.id}`}
              actions={
                <>
                  <Badge tone={identityTone(selected.identity_type)}>{selected.identity_type}</Badge>
                  {selected.status && <Badge tone="info">{selected.status}</Badge>}
                  {selected.certificate_envelope && <Badge tone="ok">signed envelope</Badge>}
                  <button
                    type="button"
                    className="btn btn--ghost btn--sm"
                    onClick={() => downloadJSON(`${selected.id}.json`, selected)}
                  >
                    <Download size={13} /> Record JSON
                  </button>
                </>
              }
            >
              {selected.description && <p>{selected.description}</p>}
              <Kv
                items={[
                  { label: 'Publisher', value: selected.publisher || '—' },
                  { label: 'Goal', value: selected.goal_id || '—' },
                  { label: 'Created', value: selected.created_at || '—' },
                  { label: 'Run id', value: selected.run_id || '—' },
                  { label: 'Parent record', value: selected.parent_record_id || '—' },
                  { label: 'Supersedes', value: selected.supersedes || '—' },
                  { label: 'Tags', value: (selected.tags || []).join(', ') || '—' },
                  { label: 'Bundle digest', value: <span className="v3-mono">{selected.bundle_digest || '—'}</span> },
                ]}
              />

              {selected.certificate_verification && (
                <div className="v3-stack" style={{ gap: 6 }}>
                  <div className="v3-label">Certificate verification at publication</div>
                  <div className="v3-statusline">
                    <Badge tone={selected.certificate_verification.verified ? 'ok' : 'bad'}>
                      {selected.certificate_verification.verified ? 'verified' : 'not verified'}
                    </Badge>
                    <Badge tone="accent">{selected.certificate_verification.classification || '—'}</Badge>
                    <Badge tone={selected.certificate_verification.signature_valid ? 'ok' : selected.certificate_verification.signature_checked ? 'bad' : 'neutral'}>
                      signature {selected.certificate_verification.signature_valid ? 'valid' : selected.certificate_verification.signature_checked ? 'invalid' : 'not checked'}
                    </Badge>
                    {selected.certificate_verification.signature_metadata?.key_id && (
                      <span className="v3-small">
                        key {selected.certificate_verification.signature_metadata.key_id} ·{' '}
                        {selected.certificate_verification.signature_metadata.algorithm || '—'}
                      </span>
                    )}
                  </div>
                  {selected.certificate_verification.reasons && selected.certificate_verification.reasons.length > 0 && (
                    <Bullets items={selected.certificate_verification.reasons} />
                  )}
                </div>
              )}

              {selected.evidence && (
                <Fold summary="Evidence summary" defaultOpen>
                  <Kv
                    items={[
                      { label: 'Classification', value: selected.evidence.classification || '—' },
                      { label: 'Claim type', value: selected.evidence.claim_type || '—' },
                      { label: 'Verified', value: String(selected.evidence.verified ?? '—') },
                      { label: 'Sequence', value: (selected.evidence.sequence || []).join(' → ') || '—' },
                      { label: 'Uses latent', value: String(selected.evidence.uses_latent ?? '—') },
                      { label: 'Tests', value: `${selected.evidence.tests_passed ?? '—'}/${selected.evidence.tests_total ?? '—'}` },
                      { label: 'Reproducible', value: String(selected.evidence.reproducible ?? '—') },
                      { label: 'Artifact digest', value: <span className="v3-mono">{selected.evidence.artifact_digest || '—'}</span> },
                    ]}
                  />
                </Fold>
              )}

              {selected.evidence_quality && (
                <div className="v3-stack" style={{ gap: 6 }}>
                  <div className="v3-label">
                    Evidence quality {selected.evidence_quality.score?.toFixed?.(2)} · {selected.evidence_quality.label || ''}
                  </div>
                  <div className="v3-table-wrap">
                    <table className="v3-table">
                      <thead>
                        <tr>
                          <th>Factor</th>
                          <th>Weight</th>
                          <th>Detail</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(selected.evidence_quality.factors || []).map((f) => (
                          <tr key={f.factor}>
                            <td>{f.factor}</td>
                            <td className="is-num">{f.weight}</td>
                            <td>{f.detail}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className="v3-small">
                    Social metrics used: {selected.evidence_quality.no_social_metrics_used ? 'none' : 'unknown'} ·{' '}
                    {selected.evidence_quality.note ||
                      'Evidence quality is derived only from locally re-verifiable evidence; likes, views and follower counts are never used.'}
                  </p>
                </div>
              )}

              {selected.replication_summary && (
                <Kv
                  items={[
                    { label: 'Replication events', value: String(selected.replication_summary.total_events ?? 0) },
                    { label: 'Succeeded independent', value: String(selected.replication_summary.succeeded_independent ?? 0) },
                    { label: 'Failed independent', value: String(selected.replication_summary.failed_independent ?? 0) },
                    { label: 'Distinct replicators', value: (selected.replication_summary.distinct_replicators || []).join(', ') || '—' },
                  ]}
                />
              )}

              {selected.annotations && selected.annotations.length > 0 && (
                <div className="v3-stack" style={{ gap: 6 }}>
                  <div className="v3-label">Annotations ({selected.annotations.length})</div>
                  <div className="v3-card-list">
                    {selected.annotations.map((a) => (
                      <div key={a.id} className="v3-item">
                        <div className="v3-item__head">
                          <span className="v3-item__title">{a.author || 'anonymous'}</span>
                          <span className="v3-small">{a.created_at || ''}</span>
                        </div>
                        <p className="v3-muted">{a.note}</p>
                        {a.note_on_credibility && <p className="v3-small">{a.note_on_credibility}</p>}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {selected.risk_flags && Object.keys(selected.risk_flags).length > 0 && (
                <Fold summary="Risk flags">
                  <CodeBlock value={selected.risk_flags} maxHeight={200} />
                </Fold>
              )}

              <div className="v3-actions">
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => void doInspect()} disabled={busy !== null}>
                  {busy === 'inspect' ? <Loading label="Verifying…" /> : <><ShieldCheck size={13} /> Inspect certificate live</>}
                </button>
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => void doRelated()} disabled={busy !== null}>
                  {busy === 'related' ? <Loading label="Searching…" /> : <><Link2 size={13} /> Related discoveries</>}
                </button>
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => void doLineage()} disabled={busy !== null}>
                  {busy === 'lineage' ? <Loading label="Tracing…" /> : <><GitBranch size={13} /> Component lineage</>}
                </button>
                {selected.bundle && (
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => downloadJSON(`${selected.id}-bundle.json`, selected.bundle)}>
                    <Download size={13} /> Download bundle
                  </button>
                )}
              </div>

              {inspectResult && (
                <Fold summary="Live certificate inspection result" defaultOpen>
                  <CodeBlock value={inspectResult} maxHeight={280} />
                </Fold>
              )}
              {related && (
                <Fold summary="Related discoveries" defaultOpen>
                  {Array.isArray(related.related) && related.related.length > 0 ? (
                    <div className="v3-card-list">
                      {(related.related as Record<string, unknown>[]).map((rel) => (
                        <button
                          key={String(rel.record_id)}
                          type="button"
                          className="v3-item v3-item--selectable"
                          onClick={() => void loadRecord(String(rel.record_id))}
                        >
                          <div className="v3-item__head">
                            <span className="v3-item__title">{String(rel.title || rel.record_id)}</span>
                            <Badge tone={identityTone(String(rel.identity_type || ''))}>{String(rel.identity_type || '—')}</Badge>
                          </div>
                          <p className="v3-small">
                            score {String(rel.relationship_score ?? '—')} · {Array.isArray(rel.reasons) ? (rel.reasons as string[]).join('; ') : ''}
                          </p>
                        </button>
                      ))}
                    </div>
                  ) : (
                    <CodeBlock value={related} maxHeight={200} />
                  )}
                </Fold>
              )}
              {lineage && (
                <Fold summary="Component lineage" defaultOpen>
                  <CodeBlock value={lineage} maxHeight={280} />
                </Fold>
              )}
            </Panel>

            <div className="v3-grid v3-grid--2" style={{ alignItems: 'start' }}>
              <Panel title="Annotate record" subtitle="Add context or a review note. Annotations are labelled as commentary and never boost evidence quality.">
                <div className="v3-field">
                  <label htmlFor="v3-net-ann-note">Note</label>
                  <textarea id="v3-net-ann-note" className="v3-textarea" rows={3} value={annNote} onChange={(e) => setAnnNote(e.target.value)} placeholder="e.g. Re-ran on a second machine; matched" />
                </div>
                <div className="v3-field">
                  <label htmlFor="v3-net-ann-author">Author</label>
                  <input id="v3-net-ann-author" className="v3-input" value={annAuthor} onChange={(e) => setAnnAuthor(e.target.value)} />
                </div>
                <div className="v3-actions">
                  <button type="button" className="btn btn--primary btn--sm" onClick={() => void doAnnotate()} disabled={busy !== null || !annNote.trim()}>
                    {busy === 'annotate' ? <Loading label="Saving…" /> : <><MessageSquare size={14} /> Add annotation</>}
                  </button>
                </div>
                {annResult && (
                  <Fold summary="Annotation result">
                    <CodeBlock value={annResult} maxHeight={200} />
                  </Fold>
                )}
              </Panel>

              <Panel
                title="Independent replication"
                subtitle="Re-executes the recorded goal from scratch in a fresh worker, builds a new certificate and compares evidence. Success creates an independent_replication record; failure creates a failed_replication record."
              >
                <div className="v3-field">
                  <label htmlFor="v3-net-replicator">Replicator identity</label>
                  <input id="v3-net-replicator" className="v3-input" value={replicator} onChange={(e) => setReplicator(e.target.value)} />
                </div>
                <div className="v3-field">
                  <label htmlFor="v3-net-repnote">Replication note (optional)</label>
                  <input id="v3-net-repnote" className="v3-input" value={replicateNote} onChange={(e) => setReplicateNote(e.target.value)} />
                </div>
                <div className="v3-actions">
                  <button type="button" className="btn btn--primary btn--sm" onClick={() => void doReplicate()} disabled={busy !== null || !replicator.trim()}>
                    {busy === 'replicate' ? <Loading label="Replicating in fresh worker…" /> : <><Repeat size={14} /> Run independent replication</>}
                  </button>
                </div>
                {replicateResult && (
                  <Notice tone={replicateResult.ok ? 'ok' : 'bad'}>
                    <strong>
                      {replicateResult.ok ? 'Replication succeeded' : 'Replication failed'} ({replicateResult.status})
                    </strong>
                    {replicateResult.comparison?.outcome && <div>Comparison outcome: {replicateResult.comparison.outcome}</div>}
                    {replicateResult.comparison?.checks && (
                      <div style={{ marginTop: 6 }}>
                        {Object.entries(replicateResult.comparison.checks).map(([k, v]) => (
                          <CheckRow key={k} ok={Boolean(v)}>
                            {k}
                          </CheckRow>
                        ))}
                      </div>
                    )}
                    {(replicateResult.reasons || replicateResult.errors || []).length > 0 && (
                      <Bullets items={[...(replicateResult.reasons || []), ...(replicateResult.errors || [])]} />
                    )}
                    {replicateResult.replication_record?.id && (
                      <p className="v3-small">
                        New record: <span className="v3-mono">{replicateResult.replication_record.id}</span> (
                        {replicateResult.replication_record.identity_type})
                      </p>
                    )}
                  </Notice>
                )}
              </Panel>
            </div>

            <Panel
              title="Report a reproduction failure"
              subtitle="If this discovery does not reproduce, record the failure with a reason. Failure reports lower evidence quality and are attached to the record; they are distinct from a failed independent replication."
            >
              <div className="v3-form-row">
                <div className="v3-field">
                  <label htmlFor="v3-net-fail-reason">Reason</label>
                  <input id="v3-net-fail-reason" className="v3-input" value={failReason} onChange={(e) => setFailReason(e.target.value)} placeholder="What failed to reproduce?" />
                </div>
                <div className="v3-field v3-field--narrow">
                  <label htmlFor="v3-net-fail-reporter">Reporter</label>
                  <input id="v3-net-fail-reporter" className="v3-input" value={failReporter} onChange={(e) => setFailReporter(e.target.value)} />
                </div>
                <div className="v3-actions">
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => void doFailureReport()} disabled={busy !== null || !failReason.trim()}>
                    {busy === 'failure' ? <Loading label="Reporting…" /> : <><Flag size={14} /> Report failure</>}
                  </button>
                </div>
              </div>
              {failResult && (
                <Fold summary="Failure report result" defaultOpen>
                  <CodeBlock value={failResult} maxHeight={220} />
                </Fold>
              )}
            </Panel>
          </>
        )}

        {!selected && (
          <Panel title="Record actions">
            <Empty title="Select a network record.">
              Choose a record above to inspect its certificate, lineage, related discoveries, annotations and replication controls.
              <div className="v3-actions" style={{ marginTop: 8 }}>
                <span className="v3-small">
                  <Activity size={12} style={{ verticalAlign: -2, marginRight: 4 }} />
                  Evidence-first: no likes, views or follower counts exist anywhere in this system.
                </span>
                <span className="v3-small">
                  <Eye size={12} style={{ verticalAlign: -2, marginRight: 4 }} />
                  Local single-node store; cross-platform trust requires independent verification.
                </span>
                <span className="v3-small">
                  <Network size={12} style={{ verticalAlign: -2, marginRight: 4 }} />
                  {overview ? `${overview.records_total} records` : 'loading…'}
                </span>
              </div>
            </Empty>
          </Panel>
        )}
      </div>
    </div>
  );
}
