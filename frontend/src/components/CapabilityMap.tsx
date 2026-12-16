import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowRight,
  ChevronDown,
  CornerDownRight,
  Info,
  Search,
  Sparkles,
  X,
} from 'lucide-react';
import type { Catalog, CatalogEdge, ComponentSpec, GoalSummary, Port } from '../types';
import { getJSON } from '../api';
import { cx, familyAccent, prettyLabel } from '../lib';
import { AccentDot, EmptyState, Eyebrow, FamilyPill, LatentBadge, Spinner, TypeChip } from './Bits';

interface OverlayEdge {
  id: string;
  d: string;
  kind: 'surface' | 'latent';
  active: boolean;
  dim: boolean;
  source: string;
  target: string;
}

function compMatches(c: ComponentSpec, q: string): boolean {
  if (!q) return true;
  const needle = q.toLowerCase();
  const hay = [
    c.id,
    c.name,
    c.family,
    c.stage,
    c.summary,
    c.tags.join(' '),
    ...c.latent_roles.map((r) => `${r.name} ${r.summary} ${r.rationale}`),
  ]
    .join(' ')
    .toLowerCase();
  return needle.split(/\s+/).every((tok) => hay.includes(tok));
}

export default function CapabilityMap({
  initialComponent,
  goals,
  onOpenDiscover,
}: {
  initialComponent?: string;
  goals: GoalSummary[];
  onOpenDiscover: () => void;
}) {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(initialComponent ?? null);
  const [hoverId, setHoverId] = useState<string | null>(null);
  const [family, setFamily] = useState<string>('all');
  const [stage, setStage] = useState<string>('all');
  const [query, setQuery] = useState('');
  const [showAllEdges, setShowAllEdges] = useState(true);
  const canvasRef = useRef<HTMLDivElement>(null);
  const nodeRefs = useRef<Map<string, HTMLButtonElement>>(new Map());
  const [overlay, setOverlay] = useState<{ w: number; h: number; edges: OverlayEdge[] }>({ w: 0, h: 0, edges: [] });
  const inspectorRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    getJSON<Catalog>('/api/catalog')
      .then((c) => {
        if (alive) setCatalog(c);
      })
      .catch((e) => {
        if (alive) setError(e instanceof Error ? e.message : String(e));
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (initialComponent) {
      setSelectedId(initialComponent);
      setFamily('all');
      setStage('all');
      setQuery('');
    }
  }, [initialComponent]);

  const select = useCallback((id: string | null) => {
    setSelectedId(id);
    setHoverId(null);
    const hash = id ? `#/map/${encodeURIComponent(id)}` : '#/map';
    if (window.location.hash !== hash) {
      window.history.replaceState(null, '', hash);
    }
    if (id) {
      // On narrow screens the inspector sits below the map; bring the selection into view politely.
      window.requestAnimationFrame(() => {
        if (window.innerWidth <= 980 && inspectorRef.current) {
          inspectorRef.current.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }
      });
    }
  }, []);

  const visible = useMemo(() => {
    if (!catalog) return [];
    return catalog.components.filter(
      (c) => (family === 'all' || c.family === family) && (stage === 'all' || c.stage === stage) && compMatches(c, query.trim()),
    );
  }, [catalog, family, stage, query]);

  const visibleIds = useMemo(() => new Set(visible.map((c) => c.id)), [visible]);
  const stagesShown = useMemo(() => {
    if (!catalog) return [];
    return catalog.stage_order.filter((s) => stage === 'all' || s === stage);
  }, [catalog, stage]);

  const byStage = useMemo(() => {
    const map = new Map<string, ComponentSpec[]>();
    if (!catalog) return map;
    for (const s of stagesShown) map.set(s, []);
    const famOrder = new Map(catalog.family_order.map((f, i) => [f, i]));
    for (const c of visible) {
      if (!map.has(c.stage)) map.set(c.stage, []);
      map.get(c.stage)!.push(c);
    }
    for (const list of map.values()) {
      list.sort((a, b) => (famOrder.get(a.family) ?? 99) - (famOrder.get(b.family) ?? 99) || a.name.localeCompare(b.name));
    }
    return map;
  }, [catalog, visible, stagesShown]);

  const focusId = hoverId ?? selectedId;
  const neighborInfo = useMemo(() => {
    if (!catalog || !focusId) return { nodes: new Set<string>(), edges: new Set<string>() };
    const nodes = new Set<string>([focusId]);
    const edges = new Set<string>();
    for (const e of catalog.edges) {
      if (!visibleIds.has(e.source) || !visibleIds.has(e.target)) continue;
      if (e.source === focusId || e.target === focusId) {
        edges.add(e.id);
        nodes.add(e.source);
        nodes.add(e.target);
      }
    }
    return { nodes, edges };
  }, [catalog, focusId, visibleIds]);

  const visibleKey = useMemo(() => visible.map((c) => c.id).join('|'), [visible]);
  const [layoutTick, setLayoutTick] = useState(0);

  const recompute = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas || !catalog) return;
    const cRect = canvas.getBoundingClientRect();
    const positions = new Map<string, { x: number; y: number; w: number; h: number }>();
    for (const [id, el] of nodeRefs.current.entries()) {
      if (!visibleIds.has(id)) continue;
      const r = el.getBoundingClientRect();
      positions.set(id, {
        x: r.left - cRect.left + canvas.scrollLeft,
        y: r.top - cRect.top + canvas.scrollTop,
        w: r.width,
        h: r.height,
      });
    }
    const edges: OverlayEdge[] = [];
    for (const e of catalog.edges) {
      if (!visibleIds.has(e.source) || !visibleIds.has(e.target)) continue;
      const a = positions.get(e.source);
      const b = positions.get(e.target);
      if (!a || !b) continue;
      const active = focusId !== null && (e.source === focusId || e.target === focusId);
      const dim = focusId !== null && !active;
      let d: string;
      const sx = a.x + a.w;
      const sy = a.y + a.h / 2;
      const tx = b.x;
      const ty = b.y + b.h / 2;
      if (tx > sx + 10) {
        const dx = Math.max(26, (tx - sx) * 0.46);
        d = `M ${sx} ${sy} C ${sx + dx} ${sy}, ${tx - dx} ${ty}, ${tx - 2} ${ty}`;
      } else if (b.y > a.y) {
        const ax = a.x + a.w / 2;
        const ay = a.y + a.h;
        const bx = b.x + b.w / 2;
        const by = b.y;
        const bulge = Math.max(22, Math.min(46, Math.abs(by - ay) * 0.5 + 18));
        d = `M ${ax} ${ay} C ${ax + bulge} ${ay + 14}, ${bx + bulge} ${by - 14}, ${bx} ${by - 2}`;
      } else {
        const ax = a.x + a.w / 2;
        const ay = a.y;
        const bx = b.x + b.w / 2;
        const by = b.y + b.h;
        d = `M ${ax} ${ay} C ${ax + 30} ${ay - 14}, ${bx + 30} ${by + 14}, ${bx} ${by + 2}`;
      }
      edges.push({ id: e.id, d, kind: e.kind, active, dim, source: e.source, target: e.target });
    }
    setOverlay({ w: canvas.scrollWidth, h: canvas.scrollHeight, edges });
  }, [catalog, focusId, visibleIds]);

  useLayoutEffect(() => {
    recompute();
  }, [recompute, visibleKey, layoutTick]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ro = new ResizeObserver(() => setLayoutTick((t) => t + 1));
    ro.observe(canvas);
    return () => ro.disconnect();
  }, [catalog]);

  // Lazy ref maps need entries removed when nodes unmount or hide.
  useEffect(() => {
    for (const id of Array.from(nodeRefs.current.keys())) {
      if (!visibleIds.has(id)) nodeRefs.current.delete(id);
    }
    setLayoutTick((t) => t + 1);
  }, [visibleIds]);

  const selected: ComponentSpec | null = useMemo(() => {
    if (!catalog || !selectedId) return null;
    return catalog.components.find((c) => c.id === selectedId) ?? null;
  }, [catalog, selectedId]);

  const selectedIncoming: CatalogEdge[] = useMemo(() => (catalog && selectedId ? catalog.edges.filter((e) => e.target === selectedId) : []), [catalog, selectedId]);
  const selectedOutgoing: CatalogEdge[] = useMemo(() => (catalog && selectedId ? catalog.edges.filter((e) => e.source === selectedId) : []), [catalog, selectedId]);

  const setNodeRef = useCallback((id: string) => {
    return (el: HTMLButtonElement | null) => {
      if (el) nodeRefs.current.set(id, el);
      else nodeRefs.current.delete(id);
    };
  }, []);

  // Escape clears selection.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') select(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [select]);

  if (error) {
    return (
      <div className="page-shell page-shell--wide map-page">
        <div className="error-card card">
          <h1>Could not load the capability map.</h1>
          <p>{error}</p>
        </div>
      </div>
    );
  }

  if (!catalog) {
    return (
      <div className="page-shell page-shell--wide map-page">
        <div className="map-loading">
          <Spinner size={18} /> Loading the declared component library…
        </div>
      </div>
    );
  }

  const stats = catalog.stats;
  const linked = new Set<string>();
  for (const e of catalog.edges) {
    linked.add(e.source);
    linked.add(e.target);
  }
  const isolatedCount = catalog.components.filter((c) => !linked.has(c.id)).length;
  const dimming = focusId !== null;

  return (
    <div className="map-page">
      <div className="page-shell page-shell--wide">
        <header className="page-head map-head">
          <div className="page-head__main">
            <Eyebrow>Capability map</Eyebrow>
            <h1>
              A library of {stats.components} components,
              <br />
              <em>{stats.latent_roles} secret lives.</em>
            </h1>
          </div>
          <p className="page-head__lede">
            Every component publishes a surface contract: typed ports, quality preconditions, effects, constraints, cost and failure
            modes. Two of them also declare a sound latent role — a second reading of the same implementation. Select any component
            to trace its real type-compatible connections.
          </p>
        </header>

        <div className="map-stats">
          <div className="map-stat">
            <span className="map-stat__val">{stats.components}</span>
            <span className="map-stat__label">components</span>
          </div>
          <div className="map-stat">
            <span className="map-stat__val">{stats.surface_operators}</span>
            <span className="map-stat__label">advertised operators</span>
          </div>
          <div className="map-stat map-stat--latent">
            <span className="map-stat__val">{stats.latent_operators}</span>
            <span className="map-stat__label">latent operators</span>
          </div>
          <div className="map-stat">
            <span className="map-stat__val">{stats.type_edges}</span>
            <span className="map-stat__label">type-compatible edges</span>
          </div>
          <div className="map-stat">
            <span className="map-stat__val">{stats.latent_edges}</span>
            <span className="map-stat__label">latent edges</span>
          </div>
          <div className="map-stat map-stat--muted">
            <span className="map-stat__val">{isolatedCount}</span>
            <span className="map-stat__label">type-isolated</span>
          </div>
        </div>

        <section className="latent-spotlight" aria-label="Latent affordances">
          {catalog.latent_roles.map((lc) => {
            const comp = catalog.components.find((c) => c.id === lc.component_id);
            return (
              <button
                key={`${lc.component_id}-${lc.role.id}`}
                type="button"
                className={cx('latent-card', selectedId === lc.component_id && 'latent-card--active')}
                onClick={() => select(lc.component_id)}
              >
                <div className="latent-card__top">
                  <LatentBadge label="Latent affordance" />
                  <span className="latent-card__op">{lc.component_id}#{lc.role.id}</span>
                </div>
                <div className="latent-card__title">
                  {comp?.name ?? lc.component_name}
                  <em> as {lc.role.name}</em>
                </div>
                <p className="latent-card__summary">{lc.role.summary}</p>
                <div className="latent-card__foot">
                  <span className="latent-card__guarantee">{lc.role.guarantee}</span>
                  <span className="latent-card__more">
                    Inspect contract <ArrowRight size={14} />
                  </span>
                </div>
              </button>
            );
          })}
        </section>

        <div className={cx('map-layout', selected && 'map-layout--with-inspector')}>
          <section className="card map-card" aria-label="Component map">
            <div className="map-toolbar">
              <div className="map-search">
                <Search size={15} strokeWidth={1.8} />
                <input
                  type="search"
                  placeholder="Search components, tags, latent roles…"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  aria-label="Search components"
                />
                {query && (
                  <button type="button" className="map-search__clear" onClick={() => setQuery('')} aria-label="Clear search">
                    <X size={13} />
                  </button>
                )}
              </div>
              <div className="map-toggles">
                <label className="toggle">
                  <input type="checkbox" checked={showAllEdges} onChange={(e) => setShowAllEdges(e.target.checked)} />
                  <span className="toggle__track" aria-hidden />
                  <span>All connections</span>
                </label>
                {selectedId && (
                  <button type="button" className="text-btn" onClick={() => select(null)}>
                    Clear selection
                  </button>
                )}
              </div>
            </div>

            <div className="map-filters">
              <div className="filter-row">
                <span className="mini-label">Family</span>
                <div className="chip-row">
                  <button type="button" className={cx('chip-btn', family === 'all' && 'chip-btn--active')} onClick={() => setFamily('all')}>
                    All <span className="chip-btn__count">{stats.components}</span>
                  </button>
                  {catalog.family_order.map((f) => (
                    <button
                      key={f}
                      type="button"
                      className={cx('chip-btn', family === f && 'chip-btn--active')}
                      onClick={() => setFamily(f)}
                    >
                      <AccentDot tone={familyAccent(f)} size={6} />
                      {f} <span className="chip-btn__count">{stats.families[f]}</span>
                    </button>
                  ))}
                </div>
              </div>
              <div className="filter-row">
                <span className="mini-label">Stage</span>
                <div className="chip-row">
                  <button type="button" className={cx('chip-btn', stage === 'all' && 'chip-btn--active')} onClick={() => setStage('all')}>
                    All stages
                  </button>
                  {catalog.stage_order.map((s) => (
                    <button key={s} type="button" className={cx('chip-btn', stage === s && 'chip-btn--active')} onClick={() => setStage(s)}>
                      {catalog.stage_labels[s] ?? prettyLabel(s)} <span className="chip-btn__count">{stats.stages[s]}</span>
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <div className="map-scroll">
              <div className="map-canvas" ref={canvasRef}>
                <svg
                  className="map-overlay"
                  width={overlay.w || 1}
                  height={overlay.h || 1}
                  viewBox={`0 0 ${overlay.w || 1} ${overlay.h || 1}`}
                  aria-hidden
                >
                  <defs>
                    <marker id="map-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
                      <path d="M 0 0.6 L 7.6 4 L 0 7.4 z" fill="#b9ae99" />
                    </marker>
                    <marker id="map-arrow-latent" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
                      <path d="M 0 0.6 L 7.6 4 L 0 7.4 z" fill="#8c7aa8" />
                    </marker>
                    <marker id="map-arrow-active" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
                      <path d="M 0 0.6 L 7.6 4 L 0 7.4 z" fill="#22241f" />
                    </marker>
                    <marker id="map-arrow-active-latent" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
                      <path d="M 0 0.6 L 7.6 4 L 0 7.4 z" fill="#65537f" />
                    </marker>
                  </defs>
                  {overlay.edges
                    .filter((e) => showAllEdges || e.active)
                    .map((e) => (
                      <g
                        key={e.id}
                        className={cx(
                          'map-edge',
                          e.kind === 'latent' && 'map-edge--latent',
                          e.active && 'map-edge--active',
                          e.dim && 'map-edge--dim',
                          !e.active && showAllEdges && focusId === null && 'map-edge--ambient',
                        )}
                      >
                        <path
                          d={e.d}
                          fill="none"
                          markerEnd={
                            e.active
                              ? e.kind === 'latent'
                                ? 'url(#map-arrow-active-latent)'
                                : 'url(#map-arrow-active)'
                              : e.kind === 'latent'
                                ? 'url(#map-arrow-latent)'
                                : 'url(#map-arrow)'
                          }
                        />
                      </g>
                    ))}
                </svg>

                <div className="map-cols" style={{ ['--cols' as string]: String(Math.max(1, stagesShown.length)) }}>
                  {stagesShown.map((s) => {
                    const list = byStage.get(s) ?? [];
                    return (
                      <div key={s} className="map-col">
                        <div className="map-col__head">
                          <span className="map-col__title">{catalog.stage_labels[s] ?? prettyLabel(s)}</span>
                          <span className="map-col__count">{list.length}</span>
                        </div>
                        <div className="map-col__nodes">
                          {list.map((c) => {
                            const isSelected = selectedId === c.id;
                            const isFocus = focusId === c.id;
                            const isNeighbor = dimming && neighborInfo.nodes.has(c.id);
                            const dim = dimming && !isNeighbor;
                            return (
                              <button
                                key={c.id}
                                ref={setNodeRef(c.id)}
                                type="button"
                                className={cx(
                                  'map-node',
                                  `tone-edge-${familyAccent(c.family)}`,
                                  c.latent_roles.length > 0 && 'map-node--latent',
                                  isSelected && 'map-node--selected',
                                  isFocus && 'map-node--focus',
                                  isNeighbor && !isFocus && 'map-node--neighbor',
                                  dim && 'map-node--dim',
                                )}
                                onClick={() => select(isSelected ? null : c.id)}
                                onMouseEnter={() => setHoverId(c.id)}
                                onMouseLeave={() => setHoverId((h) => (h === c.id ? null : h))}
                                onFocus={() => setHoverId(c.id)}
                                onBlur={() => setHoverId((h) => (h === c.id ? null : h))}
                                title={`${c.name} — ${c.summary}`}
                              >
                                <span className="map-node__name">{c.name}</span>
                                <span className="map-node__type">
                                  {c.outputs[0]?.type ?? '—'}
                                  {c.latent_roles.length > 0 && <Sparkles size={11} className="map-node__spark" />}
                                </span>
                              </button>
                            );
                          })}
                          {list.length === 0 && <div className="map-col__empty">No components</div>}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>

            {visible.length === 0 && (
              <div className="map-empty">
                <EmptyState title="No components match those filters">
                  <p>
                    Try clearing the search or choosing another family or stage.{' '}
                    <button type="button" className="text-btn" onClick={() => { setFamily('all'); setStage('all'); setQuery(''); }}>
                      Reset filters
                    </button>
                  </p>
                </EmptyState>
              </div>
            )}

            <div className="map-legend">
              <div className="map-legend__items">
                <span className="legend-item">
                  <span className="legend-line legend-line--surface" /> surface type link
                </span>
                <span className="legend-item">
                  <span className="legend-line legend-line--latent" /> latent-role link
                </span>
                <span className="legend-item">
                  <AccentDot tone="lavender" size={7} /> latent role declared
                </span>
                <span className="legend-item legend-item--hint">
                  <Info size={13} /> {stats.type_edges} type-compatible links ({stats.surface_edges} surface + {stats.latent_edges} latent, via
                  latent ports). {isolatedCount} components have no type-compatible partner in this library — an honest limit of its
                  surface contracts.
                </span>
              </div>
            </div>
          </section>

          {selected && (
            <aside className="card inspector" ref={inspectorRef} aria-label={`Component ${selected.name}`}>
              <div className="inspector__head">
                <div className="inspector__pills">
                  <FamilyPill family={selected.family} />
                  <span className="stage-pill">{catalog.stage_labels[selected.stage] ?? selected.stage}</span>
                  {selected.latent_roles.length > 0 && <LatentBadge label="latent role" />}
                </div>
                <button type="button" className="icon-btn" onClick={() => select(null)} aria-label="Close inspector">
                  <X size={16} />
                </button>
              </div>
              <h2 className="inspector__name">{selected.name}</h2>
              <code className="inspector__id">{selected.id}</code>
              <p className="inspector__summary">{selected.summary}</p>

              <div className="inspector__metrics">
                <div>
                  <span className="mini-label">Cost</span>
                  <span>{selected.cost_units.toFixed(1)}u</span>
                </div>
                <div>
                  <span className="mini-label">Latency</span>
                  <span>{selected.latency_ms} ms</span>
                </div>
                <div>
                  <span className="mini-label">Reliability</span>
                  <span>{selected.reliability}</span>
                </div>
                <div>
                  <span className="mini-label">Determinism</span>
                  <span>{selected.determinism}</span>
                </div>
              </div>

              {selected.latent_roles.length > 0 && (
                <div className="inspector__latent">
                  {selected.latent_roles.map((role) => (
                    <div key={role.id} className="role-block">
                      <div className="role-block__top">
                        <Sparkles size={13} />
                        <span>Latent role · {role.id}</span>
                      </div>
                      <div className="role-block__title">as {role.name}</div>
                      <p className="role-block__summary">{role.summary}</p>
                      <div className="role-block__grid">
                        <div>
                          <span className="mini-label">Latent inputs</span>
                          <ul className="port-list">
                            {(role.inputs ?? []).map((p) => (
                              <li key={p.name}>
                                <span className="port-list__name">{p.name}</span>
                                <code className="type-chip type-chip--sm">{p.type}</code>
                              </li>
                            ))}
                          </ul>
                        </div>
                        <div>
                          <span className="mini-label">Latent outputs</span>
                          <ul className="port-list">
                            {(role.outputs ?? []).map((p) => (
                              <li key={p.name}>
                                <span className="port-list__name">{p.name}</span>
                                <code className="type-chip type-chip--sm">{p.type}</code>
                              </li>
                            ))}
                          </ul>
                        </div>
                      </div>
                      <div className="role-block__guarantee">
                        <strong>Guarantee</strong> {role.guarantee}
                      </div>
                      <p className="role-block__rationale">{role.rationale}</p>
                      <div className="role-block__contribution">
                        <strong>Contribution</strong> {role.contribution}
                      </div>
                      {role.assumptions?.length > 0 && (
                        <details className="role-block__assumptions">
                          <summary>{role.assumptions.length} declared assumptions</summary>
                          <ul>
                            {role.assumptions.map((a, i) => (
                              <li key={i}>{a}</li>
                            ))}
                          </ul>
                        </details>
                      )}
                    </div>
                  ))}
                </div>
              )}

              <div className="inspector__section">
                <div className="inspector__section-title">Surface contract</div>
                <PortList title="Inputs" ports={selected.inputs} side="in" />
                <PortList title="Outputs" ports={selected.outputs} side="out" />
              </div>

              <div className="inspector__section">
                <div className="inspector__section-title">Semantics</div>
                <dl className="spec-dl">
                  <SpecRow label="Contribution" values={[selected.contribution]} />
                  <SpecRow label="Effects" values={selected.effects} mono />
                  <SpecRow label="Preconditions" values={selected.preconditions} />
                  <SpecRow label="Postconditions" values={selected.postconditions} />
                  <SpecRow label="Constraints" values={selected.constraints} />
                  <SpecRow label="Side effects" values={selected.side_effects} />
                  <SpecRow label="Failure modes" values={selected.failure_modes} />
                  <SpecRow label="Permissions" values={selected.permissions} />
                  <SpecRow label="Verification" values={selected.verification} />
                </dl>
                {selected.tags.length > 0 && (
                  <div className="tag-row">
                    {selected.tags.map((t) => (
                      <span key={t} className="tag">
                        {t}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div className="inspector__section">
                <div className="inspector__section-title">
                  Typed connections <span className="count-badge">{selectedIncoming.length + selectedOutgoing.length}</span>
                </div>
                <ConnectionList
                  title="Incoming"
                  edges={selectedIncoming}
                  catalog={catalog}
                  side="from"
                  onPick={select}
                  empty="No component output unifies with this component's input ports."
                />
                <ConnectionList
                  title="Outgoing"
                  edges={selectedOutgoing}
                  catalog={catalog}
                  side="to"
                  onPick={select}
                  empty="This component's outputs do not unify with any other component's inputs."
                />
                <p className="inspector__edge-note">
                  Edges come from declared port types using the planner's unification. <em>Satisfied</em> means the input's required
                  qualities are provided by the output; <em>unspecified</em> means the input declares no quality preconditions. Surface
                  columns are semantic stages, not a strict pipeline order.
                </p>
              </div>

              {selected.latent_roles.length === 0 && selectedOutgoing.length === 0 && selectedIncoming.length === 0 && (
                <p className="inspector__isolated">
                  No type-compatible partner exists in the current library. This component can still be called directly, but MORI's
                  planner cannot chain it without a compatible adapter.
                </p>
              )}
            </aside>
          )}
        </div>

        {goals.length > 0 && (
          <div className="map-cta">
            <div>
              <Eyebrow>See it work</Eyebrow>
              <p>Watch the planner search both contract lanes, validate candidates in isolation and certify what survives.</p>
            </div>
            <button type="button" className="btn btn--primary" onClick={onOpenDiscover}>
              Run a discovery <ArrowRight size={15} />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function PortList({ title, ports, side }: { title: string; ports: Port[]; side: 'in' | 'out' }) {
  return (
    <div className="port-group">
      <div className="mini-label">{title}</div>
      <div className="port-cards">
        {ports.map((p) => (
          <div key={p.name} className="port-card">
            <div className="port-card__head">
              <span className="port-card__name">{p.name}</span>
              <TypeChip type={p.type} tone={side === 'in' ? 'blue' : 'sage'} small />
            </div>
            {p.description && <p className="port-card__desc">{p.description}</p>}
            {(p.requires?.length || p.provides?.length) && (
              <div className="port-card__quals">
                {p.requires && p.requires.length > 0 && (
                  <div className="qual-row">
                    <span className="qual-label qual-label--req">requires</span>
                    {p.requires.map((q) => (
                      <code key={q} className="qual-chip qual-chip--req">
                        {q}
                      </code>
                    ))}
                  </div>
                )}
                {p.provides && p.provides.length > 0 && (
                  <div className="qual-row">
                    <span className="qual-label qual-label--prov">provides</span>
                    {p.provides.map((q) => (
                      <code key={q} className="qual-chip qual-chip--prov">
                        {q}
                      </code>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function SpecRow({ label, values, mono = false }: { label: string; values?: string[]; mono?: boolean }) {
  if (!values || values.length === 0) return null;
  return (
    <div className="spec-dl__row">
      <dt>{label}</dt>
      <dd>
        {values.map((v, i) => (
          <span key={i} className={mono ? 'mono-val' : undefined}>
            {v}
          </span>
        ))}
      </dd>
    </div>
  );
}

function ConnectionList({
  title,
  edges,
  catalog,
  side,
  onPick,
  empty,
}: {
  title: string;
  edges: CatalogEdge[];
  catalog: Catalog;
  side: 'from' | 'to';
  onPick: (id: string) => void;
  empty: string;
}) {
  const [expanded, setExpanded] = useState(false);
  const shown = expanded ? edges : edges.slice(0, 5);
  const nameOf = (id: string) => catalog.components.find((c) => c.id === id)?.name ?? id;
  return (
    <div className="conn-group">
      <div className="mini-label">
        {title} <span className="count-badge">{edges.length}</span>
      </div>
      {edges.length === 0 ? (
        <p className="conn-empty">{empty}</p>
      ) : (
        <>
          <ul className="conn-list">
            {shown.map((e) => {
              const otherId = side === 'from' ? e.source : e.target;
              const fromPort = side === 'from' ? e.from_port : e.to_port;
              const toPort = side === 'from' ? e.to_port : e.from_port;
              return (
                <li key={e.id}>
                  <button type="button" className="conn-item" onClick={() => onPick(otherId)}>
                    <div className="conn-item__top">
                      <span className="conn-item__name">{nameOf(otherId)}</span>
                      {e.kind === 'latent' && (
                        <span className="latent-mini">
                          <Sparkles size={9} /> latent
                        </span>
                      )}
                      <span className={cx('conn-item__quality', e.quality === 'satisfied' && 'is-satisfied')}>{e.quality}</span>
                    </div>
                    <div className="conn-item__ports">
                      <CornerDownRight size={11} />
                      <span>
                        {side === 'from' ? 'this' : 'this'}.<code>{fromPort}</code> → <code>{otherId}</code>.<code>{toPort}</code>
                      </span>
                    </div>
                    <code className="conn-item__type">{e.type}</code>
                  </button>
                </li>
              );
            })}
          </ul>
          {edges.length > 5 && (
            <button type="button" className="text-btn" onClick={() => setExpanded((v) => !v)}>
              <ChevronDown size={13} style={{ transform: expanded ? 'rotate(180deg)' : undefined }} />
              {expanded ? 'Show fewer' : `Show all ${edges.length}`}
            </button>
          )}
        </>
      )}
    </div>
  );
}
