import { useCallback, useEffect, useMemo, useState } from 'react';
import { Ban, Boxes, CheckCircle2, Download, Play, RefreshCw, ShieldCheck, Upload, XCircle } from 'lucide-react';
import { getJSON, postJSON } from '../../api';
import { cx } from '../../lib';
import { Badge, Bullets, CheckRow, CodeBlock, Empty, ErrorBox, Fold, Kv, Loading, Notice, Panel, downloadJSON, parseError, V3Header } from './shared';

interface InventionLite {
  id: string;
  status: string;
  kind?: string | null;
  component_id?: string | null;
  source_digest?: string;
  params?: Record<string, unknown>;
}

interface EcoOverview {
  schema: string;
  version: string;
  components: number;
  status_counts: Record<string, number>;
  trust_levels: string[];
  allowed_permissions: string[];
  trust_model: Record<string, string>;
  workflow: string[];
  sandbox: { type: string; not_claimed: string[]; restrictions: string[] };
  limitations?: string[];
}

interface EcoComponent {
  record_id: string;
  component_id: string;
  version: string;
  name: string;
  description?: string;
  author?: { name?: string };
  contract?: Record<string, unknown>;
  implementation?: Record<string, unknown>;
  permissions?: string[];
  dependencies?: { component_id: string; version_constraint: string }[];
  status: string;
  trust_level: string;
  activated: boolean;
  revoked?: boolean;
  source_digest?: string;
  last_evaluation?: {
    passed?: boolean;
    classification?: string;
    reasons?: string[];
    at?: string;
    checks?: Record<string, unknown>;
    sandbox?: Record<string, unknown>;
    limitations?: string[];
  } | null;
  verification_history?: unknown[];
  revocation_history?: unknown[];
  activation_history?: unknown[];
  dependency_resolution?: Record<string, unknown>;
  origin?: string;
  created_at?: string;
}

interface EcoEvent {
  id?: number;
  ts?: string;
  action?: string;
  event?: string;
  actor?: string;
  subject?: string;
  detail?: Record<string, unknown>;
}

function clamp(v: number, lo: number | null, hi: number | null): number {
  if (lo !== null && v < lo) v = lo;
  if (hi !== null && v > hi) v = hi;
  return v;
}

function buildManifest(inv: InventionLite, idx: number) {
  const kind = inv.kind || '';
  const params = inv.params || {};
  const safeId = `eco_${kind || 'component'}_${String(inv.id).slice(-8).replace(/[^a-zA-Z0-9]/g, '').toLowerCase()}_${idx}`;
  let contract: Record<string, unknown>;
  let tests: Record<string, unknown>[];

  if (kind === 'affine_clamp') {
    const a = Number(params.a ?? 2);
    const b = Number(params.b ?? 1);
    const lo = params.lo === null || params.lo === undefined ? null : Number(params.lo);
    const hi = params.hi === null || params.hi === undefined ? null : Number(params.hi);
    contract = {
      inputs: [{ name: 'values', type: 'NumericVector' }],
      outputs: [{ name: 'values', type: 'NumericVector' }],
      preconditions: ['values is a list of finite numbers'],
      postconditions: [`output equals clamp(${a}*x + ${b}, ${lo}, ${hi}) elementwise`],
    };
    tests = [
      { id: 't1', inputs: { values: [0.0, 100.0, -100.0] }, expected: { values: [clamp(b, lo, hi), clamp(a * 100 + b, lo, hi), clamp(a * -100 + b, lo, hi)] } },
      { id: 't2', inputs: { values: ['bad'] }, expect_error: ['TypeError', 'ValueError'] },
    ];
  } else if (kind === 'normalize_text') {
    const strip = Boolean(params.strip ?? true);
    const collapse = Boolean(params.collapse_whitespace ?? true);
    const lower = Boolean(params.lowercase ?? true);
    const sample = '  Hello   WORLD  ';
    let expected = sample;
    if (strip) expected = expected.trim();
    if (lower) expected = expected.toLowerCase();
    if (collapse) expected = expected.replace(/\s+/g, ' ');
    contract = {
      inputs: [{ name: 'text', type: 'RawText' }],
      outputs: [{ name: 'text', type: 'NormalizedText' }],
      preconditions: ['text is a string'],
      postconditions: [`output equals independent normalization with strip=${strip}, collapse=${collapse}, lowercase=${lower}`],
    };
    tests = [
      { id: 't1', inputs: { text: sample }, expected: { text: expected } },
      { id: 't2', inputs: { text: 123 }, expect_error: ['TypeError', 'ValueError'] },
    ];
  } else if (kind === 'filter_rank_topk') {
    const threshold = Number(params.threshold ?? 0);
    const k = Number(params.k ?? 5);
    const items = [
      { id: 'a', score: 1 },
      { id: 'b', score: 3 },
      { id: 'c', score: 0.2 },
      { id: 'd', score: 2 },
    ];
    const expected = {
      items: items
        .filter((x) => x.score >= threshold)
        .sort((x, y) => y.score - x.score || x.id.localeCompare(y.id))
        .slice(0, k),
    };
    contract = {
      inputs: [{ name: 'items', type: 'ScoredItemList' }],
      outputs: [{ name: 'items', type: 'ScoredItemList' }],
      preconditions: ['items is a list of {id: string, score: finite number}'],
      postconditions: [`filter score >= ${threshold}, sort by score desc then id asc, keep top ${k}`],
    };
    tests = [
      { id: 't1', inputs: { items }, expected },
      { id: 't2', inputs: { items: 'not-a-list' }, expect_error: ['TypeError', 'ValueError'] },
    ];
  } else {
    contract = {
      inputs: [{ name: 'values', type: 'NumericVector' }],
      outputs: [{ name: 'values', type: 'NumericVector' }],
      preconditions: ['inputs conform to the referenced invention contract'],
      postconditions: ['outputs equal the independent oracle under the invention params'],
    };
    tests = [{ id: 't1', inputs: { values: [0] }, expected: { values: [0] } }];
  }

  return {
    schema: 'mori.ecosystem.manifest.v1',
    component_id: safeId,
    version: '1.0.0',
    name: `Ecosystem package: ${kind || 'component'}`,
    description: 'Declarative manifest generated in the Component Ecosystem UI from a registered ACIE invention. Evaluation happens locally in a restricted subprocess.',
    author: { name: 'local-operator' },
    contract,
    implementation: { kind: 'acie_invention', invention_id: inv.id, source_digest: inv.source_digest },
    permissions: ['read_supplied_inputs', 'pure_computation'],
    dependencies: [],
    tests,
  };
}

export default function ComponentEcosystem() {
  const [overview, setOverview] = useState<EcoOverview | null>(null);
  const [components, setComponents] = useState<EcoComponent[]>([]);
  const [events, setEvents] = useState<EcoEvent[]>([]);
  const [inventions, setInventions] = useState<InventionLite[]>([]);
  const [bootError, setBootError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [draft, setDraft] = useState('');
  const [selectedInvention, setSelectedInvention] = useState('');
  const [submitResult, setSubmitResult] = useState<Record<string, unknown> | null>(null);
  const [selectedRecord, setSelectedRecord] = useState<EcoComponent | null>(null);
  const [lastEvaluation, setLastEvaluation] = useState<Record<string, unknown> | null>(null);
  const [ack, setAck] = useState<Record<string, boolean>>({});
  const [importDraft, setImportDraft] = useState('');
  const [importResult, setImportResult] = useState<Record<string, unknown> | null>(null);
  const [exportedBundle, setExportedBundle] = useState<Record<string, unknown> | null>(null);

  const registered = useMemo(() => inventions.filter((i) => i.status === 'REGISTERED'), [inventions]);

  const load = useCallback(async () => {
    try {
      const [ov, comps, evs, invs] = await Promise.all([
        getJSON<EcoOverview>('/api/v3/ecosystem/overview'),
        getJSON<{ components: EcoComponent[] }>('/api/v3/ecosystem/components'),
        getJSON<{ events: EcoEvent[] }>('/api/v3/ecosystem/events'),
        getJSON<{ inventions: InventionLite[] }>('/api/v3/acie/inventions'),
      ]);
      setOverview(ov);
      setComponents(comps.components || []);
      setEvents(evs.events || []);
      setInventions(invs.inventions || []);
      setBootError(null);
    } catch (err) {
      setBootError(parseError(err));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!selectedInvention && registered.length > 0) {
      setSelectedInvention(registered[0].id);
      setDraft(JSON.stringify(buildManifest(registered[0], 1), null, 2));
    }
  }, [registered, selectedInvention]);

  const generateDraft = () => {
    const inv = registered.find((i) => i.id === selectedInvention);
    if (!inv) return;
    setDraft(JSON.stringify(buildManifest(inv, components.length + 1), null, 2));
    setSubmitResult(null);
    setActionError(null);
  };

  const submit = async () => {
    setActionError(null);
    setSubmitResult(null);
    let parsed: unknown;
    try {
      parsed = JSON.parse(draft);
    } catch (err) {
      setActionError(`JSON parse error: ${parseError(err)}`);
      return;
    }
    setBusy('submit');
    try {
      const res = await postJSON<Record<string, unknown>>('/api/v3/ecosystem/components', parsed);
      setSubmitResult(res);
      if (res.ok) {
        setNote(`Submitted ${String((res.record as EcoComponent | undefined)?.component_id)} as unverified. Evaluate it before activation.`);
      }
      await load();
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const evaluate = async (c: EcoComponent) => {
    setBusy(`eval:${c.record_id}`);
    setActionError(null);
    setLastEvaluation(null);
    try {
      const res = await postJSON<Record<string, unknown>>(
        `/api/v3/ecosystem/components/${encodeURIComponent(c.component_id)}/${encodeURIComponent(c.version)}/evaluate`,
        {},
      );
      setLastEvaluation(res);
      setSelectedRecord((res.record as EcoComponent | undefined) || c);
      setNote(`${c.component_id}@${c.version}: ${String(res.status)}`);
      await load();
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const activate = async (c: EcoComponent) => {
    setBusy(`act:${c.record_id}`);
    setActionError(null);
    try {
      const res = await postJSON<Record<string, unknown>>(
        `/api/v3/ecosystem/components/${encodeURIComponent(c.component_id)}/${encodeURIComponent(c.version)}/activate`,
        { acknowledge_local_scope: true },
      );
      setNote(`${c.component_id}@${c.version}: ${String(res.status)}`);
      if (!res.ok) setActionError(String((res.errors as string[] | undefined)?.join('; ') || `Activation refused: ${String(res.status)}`));
      await load();
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const revoke = async (c: EcoComponent) => {
    const reason = window.prompt(`Revocation reason for ${c.component_id}@${c.version}:`, 'Local test revocation');
    if (!reason) return;
    setBusy(`rev:${c.record_id}`);
    setActionError(null);
    try {
      const res = await postJSON<Record<string, unknown>>(
        `/api/v3/ecosystem/components/${encodeURIComponent(c.component_id)}/${encodeURIComponent(c.version)}/revoke`,
        { reason },
      );
      setNote(`${c.component_id}@${c.version}: ${String(res.status)}`);
      await load();
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const openDetail = async (c: EcoComponent) => {
    setBusy(`detail:${c.record_id}`);
    setActionError(null);
    try {
      const rec = await getJSON<EcoComponent>(
        `/api/v3/ecosystem/components/${encodeURIComponent(c.component_id)}/${encodeURIComponent(c.version)}`,
      );
      setSelectedRecord(rec);
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const exportBundle = async () => {
    setBusy('export');
    setActionError(null);
    try {
      const bundle = await getJSON<Record<string, unknown>>('/api/v3/ecosystem/export');
      setExportedBundle(bundle);
      setImportDraft(JSON.stringify(bundle, null, 2));
      downloadJSON('mori-ecosystem-bundle.json', bundle);
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  const importBundle = async () => {
    setActionError(null);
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
      const res = await postJSON<Record<string, unknown>>('/api/v3/ecosystem/import', parsed);
      setImportResult(res);
      await load();
    } catch (err) {
      setActionError(parseError(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="page-shell v3-page">
      <V3Header
        kicker="MORI 3.0 · Component Ecosystem"
        title={
          <>
            A controlled registry with
            <br />
            <em>declarative manifests and no code loading.</em>
          </>
        }
        lede="Components are submitted as declarative JSON referencing a verified bounded ACIE invention. Evaluation runs in a restricted subprocess; activation is explicit, local-scope only, and never injects code into the trusted API process."
      />

      {bootError && <ErrorBox message={bootError} onRetry={() => void load()} />}
      {actionError && <ErrorBox message={actionError} />}
      {note && <Notice tone="ok">{note}</Notice>}

      {overview && (
        <Panel
          title="Registry overview"
          subtitle={`${overview.schema} · v${overview.version} · ${overview.components} component record(s)`}
          actions={
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => void load()}>
              <RefreshCw size={13} /> Refresh
            </button>
          }
        >
          <div className="v3-stat-grid">
            <div className="v3-stat">
              <div className="v3-stat__label">Components</div>
              <div className="v3-stat__value">{overview.components}</div>
            </div>
            {overview.trust_levels.map((t) => (
              <div key={t} className="v3-stat">
                <div className="v3-stat__label">{t}</div>
                <div className="v3-stat__value">
                  {Object.values(overview.status_counts).reduce((acc, v) => acc + v, 0) >= 0
                    ? components.filter((c) => c.trust_level === t).length
                    : 0}
                </div>
                <div className="v3-stat__sub">{overview.trust_model[t]?.slice(0, 78)}</div>
              </div>
            ))}
          </div>
          <Notice tone="warn">
            <strong>Sandbox boundary.</strong> {overview.sandbox.type}. Not claimed:{' '}
            {overview.sandbox.not_claimed.join(' · ')}
          </Notice>
          <Fold summary="Workflow, allowed permissions & limitations">
            <Bullets items={overview.workflow} />
            <Kv items={[{ label: 'Allowed permissions', value: overview.allowed_permissions.join(', ') }]} />
            <Bullets items={overview.limitations || []} />
          </Fold>
        </Panel>
      )}

      <div className="v3-stack" style={{ marginTop: 18 }}>
        <div className="v3-grid v3-grid--2">
          <Panel
            title="Package a verified bounded invention"
            subtitle="Manifests may not contain source code, trust flags or arbitrary Python. Only reviewed ACIE templates are supported."
          >
            {registered.length === 0 ? (
              <Empty title="No registered ACIE invention available.">
                Create one in <a href="#/invention" style={{ textDecoration: 'underline' }}>Autonomous Invention</a> first, then return to package it here.
              </Empty>
            ) : (
              <>
                <div className="v3-form-row">
                  <div className="v3-field">
                    <label htmlFor="v3-eco-invention">Source invention</label>
                    <select
                      id="v3-eco-invention"
                      className="v3-select"
                      value={selectedInvention}
                      onChange={(e) => setSelectedInvention(e.target.value)}
                    >
                      {registered.map((inv) => (
                        <option key={inv.id} value={inv.id}>
                          {inv.id} · {inv.kind} · {inv.component_id}
                        </option>
                      ))}
                    </select>
                  </div>
                  <button type="button" className="btn btn--ghost btn--sm" onClick={generateDraft}>
                    Generate manifest draft
                  </button>
                </div>
                <div className="v3-field">
                  <label htmlFor="v3-eco-manifest">Manifest JSON</label>
                  <textarea
                    id="v3-eco-manifest"
                    className="v3-textarea v3-textarea--code"
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    spellCheck={false}
                    rows={18}
                  />
                </div>
                <div className="v3-actions">
                  <button type="button" className="btn btn--primary btn--sm" onClick={() => void submit()} disabled={busy !== null || !draft.trim()}>
                    {busy === 'submit' ? <Loading label="Submitting manifest…" /> : <><Upload size={14} /> Submit declarative manifest</>}
                  </button>
                </div>
              </>
            )}
            {submitResult && (
              <div className="v3-stack" style={{ gap: 8 }}>
                {submitResult.ok ? (
                  <Notice tone="ok">
                    <strong>Accepted as {String(submitResult.status)}</strong> — unverified until evaluated locally.
                    {Boolean((submitResult.record as EcoComponent | undefined)?.record_id) && (
                      <div className="v3-mono">{(submitResult.record as EcoComponent).record_id}</div>
                    )}
                  </Notice>
                ) : (
                  <Notice tone="bad">
                    <strong>Manifest rejected.</strong>
                    <ul className="v3-bullets" style={{ marginTop: 5 }}>
                      {(Array.isArray(submitResult.errors) ? (submitResult.errors as string[]) : []).map((e, i) => (
                        <li key={i}>{e}</li>
                      ))}
                    </ul>
                  </Notice>
                )}
              </div>
            )}
          </Panel>

          <Panel title="Transport: export & import" subtitle="Imported evidence is ignored and re-evaluated locally. Digests protect bundle integrity, not trust.">
            <div className="v3-actions">
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => void exportBundle()} disabled={busy !== null}>
                {busy === 'export' ? <Loading label="Exporting…" /> : <><Download size={14} /> Export bundle</>}
              </button>
              {exportedBundle && (
                <Badge tone="info">
                  {Array.isArray(exportedBundle.components) ? (exportedBundle.components as unknown[]).length : 0} component(s) · digest{' '}
                  {String(exportedBundle.bundle_digest || '').slice(0, 12)}…
                </Badge>
              )}
            </div>
            <div className="v3-field">
              <label htmlFor="v3-eco-import">Import bundle JSON</label>
              <textarea
                id="v3-eco-import"
                className="v3-textarea v3-textarea--code"
                value={importDraft}
                onChange={(e) => setImportDraft(e.target.value)}
                spellCheck={false}
                rows={8}
                placeholder="Paste an exported ecosystem bundle…"
              />
            </div>
            <div className="v3-actions">
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => void importBundle()} disabled={busy !== null || !importDraft.trim()}>
                {busy === 'import' ? <Loading label="Importing…" /> : <><Upload size={14} /> Import bundle</>}
              </button>
            </div>
            {importResult && (
              <Notice tone={importResult.ok ? 'ok' : 'bad'}>
                <strong>{importResult.ok ? 'Bundle processed.' : 'Bundle rejected.'}</strong>
                {Array.isArray(importResult.errors) && (importResult.errors as string[]).length > 0 && (
                  <Bullets items={importResult.errors as string[]} />
                )}
                {Boolean(importResult.ok) && (
                  <p className="v3-small">
                    Imported: {Array.isArray(importResult.imported) ? (importResult.imported as unknown[]).length : 0} · skipped:{' '}
                    {Array.isArray(importResult.skipped) ? (importResult.skipped as unknown[]).length : 0}. Imported records require local
                    evaluation before activation.
                  </p>
                )}
              </Notice>
            )}
          </Panel>
        </div>

        <Panel title="Registered components" subtitle={`${components.length} record(s)`}>
          {components.length === 0 ? (
            <Empty title="No components in the ecosystem yet.">
              Generate and submit a declarative manifest from a registered ACIE invention.
            </Empty>
          ) : (
            <div className="v3-card-list">
              {components.map((c) => {
                const key = c.record_id;
                return (
                  <div key={key} className={cx('v3-item', selectedRecord?.record_id === key && 'v3-item--active')}>
                    <div className="v3-item__head">
                      <div>
                        <div className="v3-item__title">
                          {c.name} <span className="v3-mono">{c.component_id}@{c.version}</span>
                        </div>
                        <div className="v3-item__meta" style={{ marginTop: 4 }}>
                          <Badge tone={c.status === 'active' ? 'ok' : c.status === 'revoked' || c.status === 'evaluation_failed' ? 'bad' : c.status === 'evaluated_verified' ? 'info' : 'warn'}>
                            {c.status}
                          </Badge>
                          <Badge tone={c.trust_level === 'verified_local' ? 'ok' : c.trust_level === 'revoked' ? 'bad' : 'neutral'}>
                            trust: {c.trust_level}
                          </Badge>
                          {c.activated && <Badge tone="accent">activated (local scope)</Badge>}
                          {c.author?.name && <span className="v3-small">by {c.author.name}</span>}
                        </div>
                      </div>
                      <div className="v3-actions">
                        <button type="button" className="btn btn--ghost btn--sm" onClick={() => void openDetail(c)} disabled={busy !== null}>
                          {busy === `detail:${key}` ? <Loading label="Loading…" /> : 'Details'}
                        </button>
                        <button
                          type="button"
                          className="btn btn--ghost btn--sm"
                          onClick={() => void evaluate(c)}
                          disabled={busy !== null || c.status === 'revoked'}
                        >
                          {busy === `eval:${key}` ? <Loading label="Evaluating…" /> : <><ShieldCheck size={13} /> Evaluate</>}
                        </button>
                      </div>
                    </div>
                    {c.description && <p className="v3-muted">{c.description}</p>}
                    <Kv
                      items={[
                        { label: 'Implementation', value: `${String(c.implementation?.kind)} · ${String(c.implementation?.template_kind ?? '')} · ${String(c.implementation?.invention_id ?? '')}` },
                        { label: 'Permissions', value: (c.permissions || []).join(', ') || '—' },
                        { label: 'Dependencies', value: c.dependencies?.length ? c.dependencies.map((d) => `${d.component_id} ${d.version_constraint}`).join(', ') : 'none' },
                        { label: 'Source digest', value: <span className="v3-mono">{c.source_digest}</span> },
                      ]}
                    />
                    {c.last_evaluation && (
                      <div className="v3-statusline">
                        <Badge tone={c.last_evaluation.passed ? 'ok' : 'bad'}>
                          last evaluation: {c.last_evaluation.passed ? 'passed' : 'failed'}
                        </Badge>
                        <span className="v3-small">{c.last_evaluation.classification}</span>
                        {c.last_evaluation.at && <span className="v3-small">{c.last_evaluation.at}</span>}
                      </div>
                    )}
                    {c.last_evaluation?.reasons && c.last_evaluation.reasons.length > 0 && <Bullets items={c.last_evaluation.reasons} />}
                    <div className="v3-actions">
                      {c.status === 'evaluated_verified' && (
                        <>
                          <label className="v3-checkbox">
                            <input
                              type="checkbox"
                              checked={Boolean(ack[key])}
                              onChange={(e) => setAck((prev) => ({ ...prev, [key]: e.target.checked }))}
                            />
                            I acknowledge this activation is local-scope only and does not load code into the trusted API process.
                          </label>
                          <button
                            type="button"
                            className="btn btn--primary btn--sm"
                            onClick={() => void activate(c)}
                            disabled={busy !== null || !ack[key]}
                          >
                            {busy === `act:${key}` ? <Loading label="Activating…" /> : <><CheckCircle2 size={13} /> Activate</>}
                          </button>
                        </>
                      )}
                      {!c.revoked && c.status !== 'revoked' && (
                        <button type="button" className="btn btn--ghost btn--sm" onClick={() => void revoke(c)} disabled={busy !== null}>
                          <Ban size={13} /> Revoke
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Panel>

        {lastEvaluation && (
          <Panel title="Latest evaluation result" subtitle={`${String(lastEvaluation.status)} · trust ${String(lastEvaluation.trust_level ?? '—')}`}>
            <EvaluationDetail res={lastEvaluation} />
          </Panel>
        )}

        {selectedRecord && (
          <Panel
            title={`Component detail · ${selectedRecord.component_id}@${selectedRecord.version}`}
            subtitle={selectedRecord.record_id}
            actions={
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => setSelectedRecord(null)}>
                Close
              </button>
            }
          >
            <Fold summary="Full record, contract, dependency resolution & history" defaultOpen>
              <CodeBlock value={selectedRecord} maxHeight={420} />
            </Fold>
          </Panel>
        )}

        <Panel title="Ecosystem events" subtitle="Every registry action is recorded in the audit trail.">
          {events.length === 0 ? (
            <Empty title="No ecosystem events yet." />
          ) : (
            <div className="v3-card-list">
              {events.map((e, i) => (
                <div key={e.id ?? i} className="v3-item">
                  <div className="v3-item__head">
                    <span className="v3-item__title">
                      {e.event || e.action} <span className="v3-mono">{e.subject}</span>
                    </span>
                    <span className="v3-small">{e.actor} · {String((e as EcoEvent & { created_at?: string }).created_at || e.ts || '')}</span>
                  </div>
                  {e.detail && typeof e.detail === 'object' && Object.keys(e.detail).length > 0 && (
                    <p className="v3-small v3-mono">{JSON.stringify(e.detail)}</p>
                  )}
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}

function EvaluationDetail({ res }: { res: Record<string, unknown> }) {
  const ev = (res.evaluation || {}) as Record<string, unknown>;
  const checks = (ev.checks || {}) as Record<string, unknown>;
  const sandbox = (ev.sandbox || {}) as Record<string, unknown>;
  const counts = (checks.case_counts || {}) as Record<string, unknown>;
  return (
    <div className="v3-stack">
      <div className="v3-statusline">
        <Badge tone={ev.passed ? 'ok' : 'bad'}>{ev.passed ? 'Evaluation passed' : 'Evaluation failed'}</Badge>
        <Badge tone="accent">{String(ev.classification ?? '—')}</Badge>
        <Badge tone="info">status: {String(res.status ?? '—')}</Badge>
        <Badge tone="neutral">trust: {String(res.trust_level ?? '—')}</Badge>
      </div>
      {Array.isArray(ev.reasons) && (ev.reasons as string[]).length > 0 && <Bullets items={ev.reasons as string[]} />}
      <div>
        <CheckRow ok={Boolean(checks.static_audit)}>Static audit of bounded template source</CheckRow>
        <CheckRow ok={Boolean(checks.oracle_independent)}>
          Independent reference oracle (never the generated source)
          {counts.independent_oracle_cases != null && ` · ${String(counts.independent_oracle_cases)} oracle cases`}
          {counts.author_manifest_cases != null && ` + ${String(counts.author_manifest_cases)} author test vectors`}
        </CheckRow>
        <CheckRow ok={Boolean(checks.worker)}>
          Executed in isolated worker subprocess (PID {String((checks.worker as Record<string, unknown> | undefined)?.pid ?? '—')})
        </CheckRow>
        <CheckRow ok={Boolean((checks.reproducibility as Record<string, unknown> | undefined)?.reproducible)}>
          Fresh-worker reproducibility (
          {String((checks.reproducibility as Record<string, unknown> | undefined)?.original_worker_pid ?? '—')} →{' '}
          {String((checks.reproducibility as Record<string, unknown> | undefined)?.rerun_worker_pid ?? '—')})
        </CheckRow>
        <CheckRow ok={Boolean(checks.dependency_resolution)}>Dependency resolution</CheckRow>
      </div>
      <Notice tone={sandbox.not_a_container ? 'warn' : 'info'}>
        <strong>Sandbox honesty:</strong> {String(sandbox.type ?? '—')} · not a container: {String(sandbox.not_a_container)} · API
        process executed source: {String(sandbox.api_process_executed_source)}
      </Notice>
      <Fold summary="Evaluation limitations">
        <Bullets items={(ev.limitations as string[]) || []} />
      </Fold>
      <Fold summary="Raw evaluation JSON">
        <CodeBlock value={res} maxHeight={320} />
      </Fold>
    </div>
  );
}
