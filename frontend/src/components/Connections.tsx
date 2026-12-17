import { useEffect, useMemo, useState } from 'react';
import { ArrowRight, FlaskConical, Info, Search, Sparkles, TriangleAlert, Waypoints, X } from 'lucide-react';
import type { ConnectionsResponse, ConnectionHypothesis } from '../types';
import { getJSON } from '../api';
import { cx, familyAccent } from '../lib';
import { EmptyState, Eyebrow, FamilyPill, Spinner } from './Bits';

const KIND_LABEL: Record<string, string> = {
  hidden_reuse: 'Latent reuse',
  complementarity: 'Contract complementarity',
  shared_structure: 'Shared mathematical structure',
  latent_to_surface: 'Latent role → surface gap',
};

type KindFilter = 'all' | string;

function HypothesisCard({
  h,
  onOpenComponent,
}: {
  h: ConnectionHypothesis;
  onOpenComponent: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <article className={cx('conn-card', `tone-edge-${familyAccent(h.source.family)}`)}>
      <div className="conn-card__top">
        <span className="hyp-badge">
          <TriangleAlert size={11} /> HYPOTHESIS ONLY
        </span>
        <span className="meta-chip">{KIND_LABEL[h.kind] ?? h.kind.replace(/_/g, ' ')}</span>
      </div>
      <h3>{h.title}</h3>
      <p className="conn-card__label">{h.label}</p>

      <div className="conn-diagram" aria-label={`Hypothesis from ${h.source.name} to ${h.target.name}`}>
        <button type="button" className="conn-node" onClick={() => onOpenComponent(h.source.id)}>
          <span className="conn-node__role">Source</span>
          <strong>{h.source.name}</strong>
          <FamilyPill family={h.source.family} subtle />
          <code>{h.source.id}</code>
        </button>
        <div className="conn-arrow" aria-hidden>
          <span className="conn-arrow__line" />
          {h.intermediate && (
            <span className="conn-arrow__mid">
              <Sparkles size={11} /> {h.intermediate.name}
            </span>
          )}
          <ArrowRight size={15} />
        </div>
        <button type="button" className="conn-node conn-node--target" onClick={() => onOpenComponent(h.target.id)}>
          <span className="conn-node__role">Target</span>
          <strong>{h.target.name}</strong>
          <FamilyPill family={h.target.family} subtle />
          <code>{h.target.id}</code>
        </button>
      </div>

      <div className="conn-card__why">
        <span className="mini-label">Why these two were paired</span>
        <p>{h.why}</p>
        <p className="conn-card__comp">{h.complementarity}</p>
      </div>

      {open && (
        <div className="conn-card__details">
          <div>
            <span className="mini-label">Imagined intermediate transformation</span>
            <p>{h.intermediate_transformation}</p>
          </div>
          {h.intermediate && (
            <div>
              <span className="mini-label">Declared latent role involved</span>
              <p>
                <strong>{h.intermediate.name}</strong> — {h.intermediate.kind === 'latent_role' ? 'latent role' : 'contract property'} on{' '}
                {h.intermediate.component.name}.
              </p>
            </div>
          )}
          <div>
            <span className="mini-label">Conditions that would have to hold</span>
            <ul className="conn-conditions">
              {h.conditions.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          </div>
          <div>
            <span className="mini-label">How someone could test it</span>
            <p>{h.test_suggestion}</p>
          </div>
          <div className="conn-card__evidence">
            <strong>Evidence status</strong>
            <p>{h.evidence}</p>
          </div>
        </div>
      )}

      <div className="conn-card__foot">
        <button type="button" className="text-btn" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
          {open ? 'Hide hypothesis detail' : 'Read the hypothesis in full'}
        </button>
        <span className="conn-card__status">Not executed, not validated, not in any certificate</span>
      </div>
    </article>
  );
}

export default function Connections({
  onOpenComponent,
  onOpenDiscover,
}: {
  onOpenComponent: (id: string) => void;
  onOpenDiscover: () => void;
}) {
  const [data, setData] = useState<ConnectionsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [kind, setKind] = useState<KindFilter>('all');
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(24);

  useEffect(() => {
    let alive = true;
    getJSON<ConnectionsResponse>('/api/connections')
      .then((d) => {
        if (!alive) return;
        setData(d);
        setLoading(false);
      })
      .catch((err) => {
        if (!alive) return;
        setError(err instanceof Error ? err.message : String(err));
        setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, []);

  const kinds = useMemo(() => {
    const map = new Map<string, number>();
    for (const h of data?.hypotheses ?? []) map.set(h.kind, (map.get(h.kind) ?? 0) + 1);
    return [...map.entries()].sort((a, b) => b[1] - a[1]);
  }, [data]);

  const filtered = useMemo(() => {
    let list = data?.hypotheses ?? [];
    if (kind !== 'all') list = list.filter((h) => h.kind === kind);
    const q = query.trim().toLowerCase();
    if (q) {
      list = list.filter((h) =>
        `${h.title} ${h.why} ${h.complementarity} ${h.source.name} ${h.source.id} ${h.target.name} ${h.target.id} ${h.intermediate?.name ?? ''} ${h.intermediate?.component.name ?? ''}`
          .toLowerCase()
          .includes(q),
      );
    }
    return list;
  }, [data, kind, query]);

  return (
    <div className="page-shell page-shell--wide conn-page">
      <header className="page-head">
        <div>
          <Eyebrow>
            <Waypoints size={12} /> Unexpected connections
          </Eyebrow>
          <h1>
            Pairs worth <em>testing.</em>
          </h1>
          <p>
            MORI compares the declared contracts of all {data?.catalog_stats.components ?? 53} components — their latent roles, typed
            inputs and outputs, preconditions and guarantees — and proposes pairs whose combination is not currently exercised.
          </p>
        </div>
        <div className="page-head__actions">
          <button type="button" className="btn btn--ghost" onClick={onOpenDiscover}>
            Test a goal in the studio <ArrowRight size={14} />
          </button>
        </div>
      </header>

      <div className="conn-disclaimer">
        <TriangleAlert size={17} />
        <div>
          <strong>These are hypotheses, not discoveries.</strong>
          <p>
            {data?.disclaimer ||
              'Nothing on this page has been executed or validated. Connections are computed from static component contracts, never from execution evidence, and no connection appears in a Proof Certificate unless someone runs a real experiment that certifies it.'}
          </p>
        </div>
      </div>

      <div className="conn-method">
        <Info size={14} />
        <p>{data?.method || 'Loading the connection method…'}</p>
      </div>

      {loading && (
        <div className="atlas-loading">
          <Spinner size={18} /> Comparing declared component contracts…
        </div>
      )}

      {error && (
        <EmptyState title="Connections could not be generated">
          <p>{error}</p>
        </EmptyState>
      )}

      {data && (
        <>
          <div className="atlas-toolbar">
            <div className="atlas-search">
              <Search size={14} />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search components, families or reasons…"
                aria-label="Search connection hypotheses"
              />
              {query && (
                <button type="button" className="icon-btn icon-btn--sm" onClick={() => setQuery('')} aria-label="Clear search">
                  <X size={12} />
                </button>
              )}
            </div>
            <div className="atlas-filters" role="group" aria-label="Filter hypotheses by kind">
              <button type="button" className={cx('chip-btn', kind === 'all' && 'chip-btn--active')} onClick={() => setKind('all')}>
                All ({data.total})
              </button>
              {kinds.map(([k, count]) => (
                <button key={k} type="button" className={cx('chip-btn', kind === k && 'chip-btn--active')} onClick={() => setKind(k)}>
                  {KIND_LABEL[k] ?? k.replace(/_/g, ' ')} ({count})
                </button>
              ))}
            </div>
          </div>

          <p className="atlas-count" aria-live="polite">
            {filtered.length} hypothesis{filtered.length === 1 ? '' : 'es'} · none validated by execution
          </p>

          {filtered.length === 0 ? (
            <EmptyState title="No hypotheses match these filters">
              <p>Try a different kind or clear the search. The hypothesis set is derived deterministically from the current catalog.</p>
            </EmptyState>
          ) : (
            <>
              <div className="conn-grid">
                {filtered.slice(0, limit).map((h) => (
                  <HypothesisCard key={h.id} h={h} onOpenComponent={onOpenComponent} />
                ))}
              </div>
              {filtered.length > limit && (
                <div className="conn-more">
                  <button type="button" className="btn btn--ghost" onClick={() => setLimit((n) => n + 24)}>
                    Show more hypotheses ({filtered.length - limit} remaining)
                  </button>
                </div>
              )}
            </>
          )}

          <div className="conn-footer">
            <FlaskConical size={15} />
            <p>
              To turn any hypothesis into evidence, it has to pass the same pipeline as every other claim: typed planning, isolated
              execution, independent oracles, adversarial checks and a certificate. Until then it stays a hypothesis.
            </p>
          </div>
        </>
      )}
    </div>
  );
}
