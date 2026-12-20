import { useEffect, useMemo, useState } from 'react';
import { Lightbulb, RefreshCw, Search } from 'lucide-react';
import { getJSON } from '../api';
import { cx, shortDigest } from '../lib';
import { Disclosure, EmptyState, Eyebrow, Spinner, TypeChip } from './Bits';

interface HypPort {
  name: string;
  type: string;
  description?: string;
  role?: string;
  requires?: string[];
  provides?: string[];
}

interface HypContract {
  inputs: HypPort[];
  outputs: HypPort[];
  effects: string[];
  assumptions: string[];
  preconditions?: string[];
  postconditions?: string[];
  guarantee?: string;
  input_contract?: string;
  output_contract?: string;
}

interface HypProvenance {
  generated_by?: string;
  method?: string;
  source_component_id?: string;
  source_component_name?: string;
  entry_callable?: string;
  implementation_digest?: string;
  metadata_digest?: string;
  archetype?: string;
  matched_signals?: string[];
  evidence_rule?: string;
  evidence?: Record<string, unknown>[];
}

interface Hypothesis {
  id: string;
  kind: string;
  title: string;
  claim: string;
  status: string;
  component_id: string;
  component_name: string;
  role_id: string;
  role_name: string;
  op_key: string;
  contract: HypContract;
  rationale: string;
  assumptions: string[];
  limitations: string[];
  provenance: HypProvenance;
  tests: unknown[];
  counterexamples: unknown[];
  evidence_strength: string;
  evidence_version?: number;
  confidence: number;
  confidence_basis?: string;
  confidence_calibrated: boolean;
  version?: number;
  parent_id?: string | null;
  goal_compatibility?: unknown;
  executable_operator_key?: string | null;
  history?: unknown[];
  created_at?: string;
  updated_at?: string;
}

interface HypothesisCatalog {
  count: number;
  statuses: string[];
  status_counts: Record<string, number>;
  method: string;
  hypotheses: Hypothesis[];
}

function confidenceText(h: Hypothesis): string {
  if (h.confidence_calibrated) return `${Math.round(h.confidence * 100)}% calibrated`;
  return 'uncalibrated';
}

function statusClass(status: string): string {
  switch (status) {
    case 'VERIFIED':
      return 'm2-status--verified';
    case 'REJECTED':
      return 'm2-status--rejected';
    case 'NEEDS_MORE_EVIDENCE':
      return 'm2-status--needs';
    case 'TESTING':
      return 'm2-status--testing';
    case 'TYPE_CHECKED':
      return 'm2-status--checked';
    default:
      return 'm2-status--proposed';
  }
}

function PortList({ ports, label }: { ports: HypPort[]; label: string }) {
  if (!ports?.length) return null;
  return (
    <div className="m2-port-list">
      <div className="m2-mini-label">{label}</div>
      {ports.map((p) => (
        <div key={p.name} className="m2-port-row">
          <code className="m2-port-name">{p.name}</code>
          <TypeChip type={p.type} small />
          {(p.requires?.length ?? 0) > 0 && <span className="m2-port-req">requires {p.requires?.join(', ')}</span>}
          {(p.provides?.length ?? 0) > 0 && <span className="m2-port-req">provides {p.provides?.join(', ')}</span>}
        </div>
      ))}
    </div>
  );
}

export default function Hypotheses({ onOpenDiscover }: { onOpenDiscover?: () => void }) {
  const [data, setData] = useState<HypothesisCatalog | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [query, setQuery] = useState('');
  const [openIds, setOpenIds] = useState<Record<string, boolean>>({});

  const load = () => {
    setLoading(true);
    setError(null);
    getJSON<HypothesisCatalog>('/api/hypotheses')
      .then((d) => {
        setData(d);
        setLoading(false);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : String(err));
        setLoading(false);
      });
  };

  useEffect(() => {
    load();
  }, []);

  const hypotheses = data?.hypotheses ?? [];
  const statuses = useMemo(() => {
    const order = ['PROPOSED', 'TYPE_CHECKED', 'TESTING', 'VERIFIED', 'NEEDS_MORE_EVIDENCE', 'REJECTED'];
    const seen = new Set<string>(order);
    for (const s of data?.statuses ?? []) seen.add(s);
    for (const h of hypotheses) seen.add(h.status);
    return Array.from(seen);
  }, [data?.statuses, hypotheses]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return hypotheses.filter((h) => {
      if (statusFilter !== 'ALL' && h.status !== statusFilter) return false;
      if (!q) return true;
      const hay = [
        h.title,
        h.claim,
        h.component_id,
        h.component_name,
        h.role_name,
        h.op_key,
        h.kind,
        h.rationale,
      ]
        .join(' ')
        .toLowerCase();
      return hay.includes(q);
    });
  }, [hypotheses, statusFilter, query]);

  return (
    <div className="page-shell page-shell--wide m2-page">
      <header className="page-head m2-head">
        <div>
          <Eyebrow>
            <Lightbulb size={12} /> Hypothesis catalogue
          </Eyebrow>
          <h1>
            Capabilities the library <em>implies</em> but does not advertise.
          </h1>
          <p>
            {data?.method ??
              'Hypotheses are generated from component metadata and implementation call-graph analysis; they are not manual per-discovery declarations.'}{' '}
            Type compatibility alone never produces <code>VERIFIED</code>: only executed, independently validated evidence can attach
            empirical verification, and confidence stays uncalibrated unless explicitly measured.
          </p>
        </div>
        <div className="page-head__actions">
          <button type="button" className="btn btn--ghost" onClick={load} disabled={loading}>
            {loading ? <Spinner size={14} /> : <RefreshCw size={14} />} Refresh
          </button>
          {onOpenDiscover && (
            <button type="button" className="btn btn--primary" onClick={onOpenDiscover}>
              New discovery
            </button>
          )}
        </div>
      </header>

      {error && (
        <div className="m2-error card">
          <strong>Hypotheses could not be loaded.</strong>
          <span>{error}</span>
        </div>
      )}

      {loading && !data && (
        <div className="m2-loading">
          <Spinner size={18} />
          <span>Generating hypotheses from component metadata and AST analysis…</span>
        </div>
      )}

      {data && (
        <>
          <div className="m2-stat-grid" aria-label="Hypothesis summary">
            <div className="m2-stat">
              <span className="m2-stat__val">{data.count}</span>
              <span className="m2-stat__label">generated hypotheses</span>
            </div>
            {statuses.map((s) => (
              <div key={s} className="m2-stat">
                <span className="m2-stat__val">{data.status_counts[s] ?? 0}</span>
                <span className="m2-stat__label">{s.replace(/_/g, ' ').toLowerCase()}</span>
              </div>
            ))}
          </div>

          <div className="m2-toolbar">
            <div className="m2-filter-row" role="group" aria-label="Filter hypotheses by lifecycle status">
              <button
                type="button"
                className={cx('chip-btn', statusFilter === 'ALL' && 'chip-btn--active')}
                onClick={() => setStatusFilter('ALL')}
              >
                All <span className="chip-btn__count">{hypotheses.length}</span>
              </button>
              {statuses.map((s) => (
                <button
                  key={s}
                  type="button"
                  className={cx('chip-btn', statusFilter === s && 'chip-btn--active')}
                  onClick={() => setStatusFilter(s)}
                >
                  {s.replace(/_/g, ' ')} <span className="chip-btn__count">{data.status_counts[s] ?? 0}</span>
                </button>
              ))}
            </div>
            <label className="m2-search">
              <Search size={14} />
              <span className="sr-only">Search hypotheses</span>
              <input
                type="search"
                placeholder="Filter by component, role, claim…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
          </div>

          {filtered.length === 0 ? (
            <EmptyState title={hypotheses.length === 0 ? 'No hypotheses were generated.' : 'No hypotheses match this filter.'}>
              {hypotheses.length === 0
                ? 'The generator only emits hypotheses when metadata and implementation analysis match an evidence rule; an empty catalogue is reported honestly rather than padded.'
                : 'Clear the status filter or search query to see the rest of the generated catalogue.'}
            </EmptyState>
          ) : (
            <div className="m2-hyp-grid">
              {filtered.map((h) => (
                <article key={h.id} className="card m2-hyp-card">
                  <div className="m2-card-top">
                    <div className="m2-card-top__main">
                      <span className="m2-kicker">{h.kind.replace(/_/g, ' ')}</span>
                      <span className="m2-component">{h.component_name}</span>
                    </div>
                    <span className={cx('m2-status', statusClass(h.status))}>{h.status.replace(/_/g, ' ')}</span>
                  </div>
                  <h2 className="m2-card-title">{h.title}</h2>
                  <p className="m2-claim">{h.claim}</p>
                  <div className="m2-op-key">
                    <span className="m2-mini-label">Operator</span>
                    <code>{h.op_key}</code>
                  </div>

                  <div className="m2-contract-grid">
                    <PortList ports={h.contract?.inputs ?? []} label="Inputs" />
                    <PortList ports={h.contract?.outputs ?? []} label="Outputs" />
                  </div>
                  {(h.contract?.effects?.length ?? 0) > 0 && (
                    <div className="m2-effects">
                      {h.contract.effects.map((e) => (
                        <span key={e} className="meta-chip">
                          {e}
                        </span>
                      ))}
                    </div>
                  )}

                  <div className="m2-facts">
                    <div>
                      <span className="m2-mini-label">Evidence strength</span>
                      <strong>{h.evidence_strength}</strong>
                    </div>
                    <div>
                      <span className="m2-mini-label">Confidence</span>
                      <strong>
                        {confidenceText(h)}{' '}
                        {!h.confidence_calibrated && <span className="m2-warn-chip">not calibrated</span>}
                      </strong>
                    </div>
                    <div>
                      <span className="m2-mini-label">Empirical tests</span>
                      <strong>{h.tests?.length ?? 0}</strong>
                    </div>
                    <div>
                      <span className="m2-mini-label">Counterexamples</span>
                      <strong>{h.counterexamples?.length ?? 0}</strong>
                    </div>
                  </div>

                  <div className="m2-two-col">
                    <div>
                      <div className="m2-mini-label">Rationale</div>
                      <p className="m2-small">{h.rationale}</p>
                    </div>
                    <div>
                      <div className="m2-mini-label">Limitations</div>
                      {h.limitations?.length ? (
                        <ul className="m2-bullets">
                          {h.limitations.slice(0, 3).map((l, i) => (
                            <li key={i}>{l}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="m2-small m2-muted">None recorded.</p>
                      )}
                    </div>
                  </div>

                  {(h.assumptions?.length ?? 0) > 0 && (
                    <div className="m2-assumptions">
                      <span className="m2-mini-label">Assumptions</span>
                      <ul className="m2-bullets">
                        {h.assumptions.map((a, i) => (
                          <li key={i}>{a}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <Disclosure
                    open={Boolean(openIds[h.id])}
                    onToggle={() => setOpenIds((prev) => ({ ...prev, [h.id]: !prev[h.id] }))}
                    summary="Provenance, lineage & evidence"
                  >
                    <div className="m2-prov">
                      <div>
                        <span className="m2-mini-label">Generated by</span>
                        <code>{h.provenance?.generated_by ?? '—'}</code>
                      </div>
                      <div>
                        <span className="m2-mini-label">Method</span>
                        <span>{h.provenance?.method ?? '—'}</span>
                      </div>
                      <div>
                        <span className="m2-mini-label">Archetype / rule</span>
                        <span>
                          {h.provenance?.archetype ?? '—'} · {h.provenance?.evidence_rule ?? '—'}
                        </span>
                      </div>
                      <div>
                        <span className="m2-mini-label">Entry callable</span>
                        <code>{h.provenance?.entry_callable ?? '—'}</code>
                      </div>
                      <div>
                        <span className="m2-mini-label">Implementation digest</span>
                        <code title={h.provenance?.implementation_digest}>{shortDigest(h.provenance?.implementation_digest, 16)}</code>
                      </div>
                      <div>
                        <span className="m2-mini-label">Metadata digest</span>
                        <code title={h.provenance?.metadata_digest}>{shortDigest(h.provenance?.metadata_digest, 16)}</code>
                      </div>
                    </div>
                    {(h.provenance?.matched_signals?.length ?? 0) > 0 && (
                      <div className="m2-signals">
                        {h.provenance.matched_signals?.map((s) => (
                          <span key={s} className="meta-chip meta-chip--mono">
                            {s}
                          </span>
                        ))}
                      </div>
                    )}
                    <div className="m2-small m2-muted">
                      {h.provenance?.evidence?.length ?? 0} provenance evidence record(s) · hypothesis id <code>{h.id}</code> · version{' '}
                      {h.version ?? 1}
                      {h.parent_id ? (
                        <>
                          {' '}
                          · parent <code>{h.parent_id}</code>
                        </>
                      ) : null}
                      {h.confidence_basis ? ` · confidence basis: ${h.confidence_basis}` : ''}
                    </div>
                    {(h.tests?.length ?? 0) > 0 && (
                      <div className="m2-small">
                        <div className="m2-mini-label">Attached tests</div>
                        <pre className="m2-pre">{JSON.stringify(h.tests.slice(0, 3), null, 2)}</pre>
                      </div>
                    )}
                    {(h.counterexamples?.length ?? 0) > 0 && (
                      <div className="m2-small">
                        <div className="m2-mini-label">Counterexamples</div>
                        <pre className="m2-pre">{JSON.stringify(h.counterexamples.slice(0, 3), null, 2)}</pre>
                      </div>
                    )}
                  </Disclosure>
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
