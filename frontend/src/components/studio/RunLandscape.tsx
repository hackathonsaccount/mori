import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowRight, Crosshair, ExternalLink, Focus, Maximize2, Minus, Plus, RotateCcw, Search, Sparkles, X } from 'lucide-react';
import type { Candidate, RunRecord } from '../../types';
import { cx, familyAccent, prettyLabel, shortDigest } from '../../lib';
import { useUi } from '../../ui';
import { Eyebrow, LatentBadge, VerifiedBadge } from '../Bits';

const NODE_W = 158;
const NODE_H = 58;
const IO_W = 142;
const IO_H = 46;
const COL_GAP = 204;
const STAGE_ORDER = ['ingest', 'shape', 'infer', 'report', 'verify'];
const STAGE_LABEL: Record<string, string> = {
  ingest: 'Ingest',
  shape: 'Shape',
  infer: 'Infer',
  report: 'Report',
  verify: 'Verify',
};

interface LandscapeNode {
  key: string;
  label: string;
  componentId: string;
  opKey: string;
  family: string;
  stage: string;
  summary: string;
  guarantee: string;
  latent: boolean;
  candidates: { digest: string; label: string; verified: boolean; passed: number; total: number; selected: boolean }[];
  selected: boolean;
  verifiedUse: boolean;
  rejectedOnly: boolean;
}

interface LandscapeEdge {
  key: string;
  from: string;
  to: string;
  latent: boolean;
  candidateDigests: string[];
  verifiedUse: boolean;
  selected: boolean;
  count: number;
}

interface Position {
  x: number;
  y: number;
}

type DragState =
  | { kind: 'pan'; startX: number; startY: number; panX: number; panY: number }
  | { kind: 'node'; key: string; startX: number; startY: number; nodeX: number; nodeY: number; moved: boolean }
  | null;

type Filter = 'all' | 'selected' | 'verified' | 'latent' | 'rejected';

function stageIndex(stage: string): number {
  const i = STAGE_ORDER.indexOf(stage);
  return i >= 0 ? i : STAGE_ORDER.length;
}

function toneFor(family: string): string {
  return `var(--${familyAccent(family)})`;
}

function buildGraph(run: RunRecord, selectedDigest: string | null) {
  const nodes = new Map<string, LandscapeNode>();
  const edges = new Map<string, LandscapeEdge>();
  const inputKeys = new Set<string>();
  const outputKeys = new Set<string>();

  for (const candidate of run.candidates) {
    const nodeKeyByCandidateId = new Map<string, string>();
    for (const n of candidate.nodes) nodeKeyByCandidateId.set(n.id, n.op_key);
    for (const n of candidate.nodes) {
      const key = n.op_key;
      const existing = nodes.get(key);
      const used = {
        digest: candidate.digest,
        label: candidate.label,
        verified: candidate.verified,
        passed: candidate.passed,
        total: candidate.total,
        selected: candidate.digest === selectedDigest,
      };
      if (existing) {
        if (!existing.candidates.some((c) => c.digest === candidate.digest)) existing.candidates.push(used);
        existing.selected = existing.selected || used.selected;
        existing.verifiedUse = existing.verifiedUse || candidate.verified;
      } else {
        nodes.set(key, {
          key,
          label: n.title,
          componentId: n.component_id,
          opKey: n.op_key,
          family: n.family,
          stage: n.stage,
          summary: n.summary,
          guarantee: n.guarantee || '',
          latent: n.is_latent,
          candidates: [used],
          selected: used.selected,
          verifiedUse: candidate.verified,
          rejectedOnly: false,
        });
      }
    }
    for (const n of candidate.nodes) {
      const toKey = n.op_key;
      for (const [port, ref] of Object.entries(n.inputs || {})) {
        if (typeof ref !== 'string') continue;
        let fromKey: string | null = null;
        let latent = false;
        if (ref.startsWith('input:')) {
          fromKey = `in:${ref.slice(6)}`;
          inputKeys.add(ref.slice(6));
        } else if (ref.includes(':')) {
          const src = ref.split(':', 1)[0];
          const srcKey = nodeKeyByCandidateId.get(src);
          if (srcKey) {
            fromKey = srcKey;
            latent = (nodes.get(srcKey)?.latent ?? false) || n.is_latent;
          }
        }
        if (!fromKey || fromKey === toKey) continue;
        const key = `${fromKey}->${toKey}`;
        const edge = edges.get(key);
        if (edge) {
          if (!edge.candidateDigests.includes(candidate.digest)) edge.candidateDigests.push(candidate.digest);
          edge.verifiedUse = edge.verifiedUse || candidate.verified;
          edge.selected = edge.selected || candidate.digest === selectedDigest;
          edge.count += 1;
          edge.latent = edge.latent || latent;
        } else {
          edges.set(key, {
            key,
            from: fromKey,
            to: toKey,
            latent,
            candidateDigests: [candidate.digest],
            verifiedUse: candidate.verified,
            selected: candidate.digest === selectedDigest,
            count: 1,
          });
        }
      }
    }
    for (const [outKey, ref] of Object.entries(candidate.plan?.outputs || {})) {
      if (typeof ref !== 'string' || !ref.includes(':')) continue;
      const src = ref.split(':', 1)[0];
      const fromKey = nodeKeyByCandidateId.get(src);
      if (!fromKey) continue;
      outputKeys.add(outKey);
      const toKey = `out:${outKey}`;
      const key = `${fromKey}->${toKey}`;
      const edge = edges.get(key);
      if (edge) {
        if (!edge.candidateDigests.includes(candidate.digest)) edge.candidateDigests.push(candidate.digest);
        edge.verifiedUse = edge.verifiedUse || candidate.verified;
        edge.selected = edge.selected || candidate.digest === selectedDigest;
        edge.count += 1;
      } else {
        edges.set(key, {
          key,
          from: fromKey,
          to: toKey,
          latent: nodes.get(fromKey)?.latent ?? false,
          candidateDigests: [candidate.digest],
          verifiedUse: candidate.verified,
          selected: candidate.digest === selectedDigest,
          count: 1,
        });
      }
    }
  }

  for (const node of nodes.values()) {
    node.rejectedOnly = !node.verifiedUse;
  }
  return { nodes, edges, inputKeys, outputKeys };
}

function buildLayout(run: RunRecord, graph: ReturnType<typeof buildGraph>) {
  const byStage = new Map<string, LandscapeNode[]>();
  for (const node of graph.nodes.values()) {
    const s = stageIndex(node.stage) === STAGE_ORDER.length ? 'other' : node.stage;
    byStage.set(s, [...(byStage.get(s) ?? []), node]);
  }
  const stages = [...STAGE_ORDER.filter((s) => byStage.has(s)), ...(byStage.has('other') ? ['other'] : [])];
  const positions = new Map<string, Position>();
  const inputs = (run.goal.inputs || []).map((i) => i.key);
  const outputs = (run.goal.outputs || []).map((o) => o.key);
  const inX = 24;
  const stageX = inX + IO_W + 56;
  const outX = stageX + Math.max(1, stages.length) * COL_GAP + 24;
  const maxStage = Math.max(1, ...stages.map((s) => (byStage.get(s) ?? []).length));
  const maxIO = Math.max(1, inputs.length, outputs.length);
  const height = Math.max(360, maxStage * (NODE_H + 34) + 150, maxIO * (IO_H + 26) + 150);

  inputs.forEach((key, i) => {
    positions.set(`in:${key}`, { x: inX, y: 94 + i * (IO_H + 26) });
  });
  stages.forEach((stage, si) => {
    const list = (byStage.get(stage) ?? []).sort((a, b) => a.label.localeCompare(b.label));
    list.forEach((node, ni) => {
      positions.set(node.key, { x: stageX + si * COL_GAP, y: 96 + ni * (NODE_H + 34) });
    });
  });
  outputs.forEach((key, i) => {
    positions.set(`out:${key}`, { x: outX, y: 94 + i * (IO_H + 26) });
  });

  const stageHeads = stages.map((stage, si) => ({
    stage,
    label: STAGE_LABEL[stage] ?? prettyLabel(stage),
    x: stageX + si * COL_GAP,
  }));

  return {
    positions,
    stages,
    stageHeads,
    width: outX + IO_W + 32,
    height,
    stageX,
    outX,
    inX,
  };
}

function edgePath(a: Position, b: Position, aIsNode: boolean, bIsNode: boolean): string {
  const ax = a.x + (aIsNode ? NODE_W : IO_W);
  const ay = a.y + (aIsNode ? NODE_H / 2 : IO_H / 2);
  const bx = b.x;
  const by = b.y + (bIsNode ? NODE_H / 2 : IO_H / 2);
  const mid = Math.max(30, (bx - ax) / 2);
  return `M ${ax} ${ay} C ${ax + mid} ${ay}, ${bx - mid} ${by}, ${bx} ${by}`;
}

export default function RunLandscape({
  run,
  selectedDigest,
  onSelectCandidate,
  onOpenComponent,
}: {
  run: RunRecord;
  selectedDigest: string | null;
  onSelectCandidate: (digest: string) => void;
  onOpenComponent: (id: string) => void;
}) {
  const { mode } = useUi();
  const graph = useMemo(() => buildGraph(run, selectedDigest), [run, selectedDigest]);
  const layout = useMemo(() => buildLayout(run, graph), [run, graph]);
  const [positions, setPositions] = useState<Map<string, Position>>(new Map(layout.positions));
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [selected, setSelected] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter>('all');
  const [drag, setDrag] = useState<DragState>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const movedRef = useRef(false);

  useEffect(() => {
    setPositions(new Map(layout.positions));
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setSelected(null);
    setQuery('');
    setFilter('all');
  }, [run.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const resetView = useCallback(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }, []);
  const resetLayout = useCallback(() => {
    setPositions(new Map(layout.positions));
    resetView();
  }, [layout.positions, resetView]);

  const matchIds = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return new Set<string>();
    const out = new Set<string>();
    for (const node of graph.nodes.values()) {
      if (`${node.label} ${node.componentId} ${node.opKey} ${node.family} ${node.stage} ${node.summary}`.toLowerCase().includes(q)) out.add(node.key);
    }
    return out;
  }, [graph.nodes, query]);

  const visibleIds = useMemo(() => {
    const out = new Set<string>();
    for (const node of graph.nodes.values()) {
      if (filter === 'selected' && !node.selected) continue;
      if (filter === 'verified' && !node.verifiedUse) continue;
      if (filter === 'latent' && !node.latent) continue;
      if (filter === 'rejected' && !node.rejectedOnly) continue;
      out.add(node.key);
    }
    return out;
  }, [graph.nodes, filter]);

  const nodeVisible = (key: string) => {
    if (key.startsWith('in:') || key.startsWith('out:')) return true;
    return visibleIds.has(key);
  };

  const selectedNode = selected ? graph.nodes.get(selected) ?? null : null;
  const selectedCandidates = selectedNode?.candidates ?? [];

  const pointerToSvgFactor = useCallback(() => {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return 1;
    return layout.width / rect.width;
  }, [layout.width]);

  const onPointerDown = useCallback(
    (e: React.PointerEvent, nodeKey?: string) => {
      if (e.button !== 0) return;
      const factor = pointerToSvgFactor();
      movedRef.current = false;
      if (nodeKey) {
        e.stopPropagation();
        const pos = positions.get(nodeKey);
        if (!pos) return;
        (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
        setDrag({ kind: 'node', key: nodeKey, startX: e.clientX, startY: e.clientY, nodeX: pos.x, nodeY: pos.y, moved: false });
        setSelected(nodeKey);
      } else {
        setDrag({ kind: 'pan', startX: e.clientX, startY: e.clientY, panX: pan.x, panY: pan.y });
        setSelected(null);
      }
      void factor;
    },
    [pan.x, pan.y, pointerToSvgFactor, positions],
  );

  const onPointerMove = useCallback(
    (e: React.PointerEvent) => {
      if (!drag) return;
      const factor = pointerToSvgFactor();
      const dx = (e.clientX - drag.startX) * factor;
      const dy = (e.clientY - drag.startY) * factor;
      if (Math.abs(dx) + Math.abs(dy) > 2) {
        movedRef.current = true;
        if (drag.kind === 'node') drag.moved = true;
      }
      if (drag.kind === 'pan') {
        setPan({ x: drag.panX + dx, y: drag.panY + dy });
      } else {
        setPositions((prev) => {
          const next = new Map(prev);
          next.set(drag.key, { x: drag.nodeX + dx / zoom, y: drag.nodeY + dy / zoom });
          return next;
        });
      }
    },
    [drag, pointerToSvgFactor, zoom],
  );

  const onPointerUp = useCallback(() => {
    setDrag(null);
  }, []);

  const onWheel = useCallback((e: React.WheelEvent) => {
    e.preventDefault();
    const factor = e.deltaY > 0 ? 0.9 : 1.1;
    setZoom((z) => Math.min(2.4, Math.max(0.4, z * factor)));
  }, []);

  const onKeyDownNode = (e: React.KeyboardEvent, key: string) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      setSelected(key);
    }
  };

  const zoomBy = (factor: number) => setZoom((z) => Math.min(2.4, Math.max(0.4, z * factor)));

  const edgeVisible = (e: LandscapeEdge) => nodeVisible(e.from) && nodeVisible(e.to);
  const nodeList = [...graph.nodes.values()].sort((a, b) => stageIndex(a.stage) - stageIndex(b.stage) || a.label.localeCompare(b.label));

  return (
    <div className="landscape">
      <div className="landscape__toolbar">
        <div className="landscape__search">
          <Search size={14} />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search components, families, stages…"
            aria-label="Search the capability landscape"
          />
          {query && (
            <button type="button" className="landscape__clear" onClick={() => setQuery('')} aria-label="Clear search">
              <X size={12} />
            </button>
          )}
          {query && <span className="landscape__hits">{matchIds.size} match{matchIds.size === 1 ? '' : 'es'}</span>}
        </div>
        <div className="landscape__filters" role="group" aria-label="Filter capability landscape">
          {(
            [
              ['all', 'All nodes'],
              ['selected', 'Selected plan'],
              ['verified', 'Verified path'],
              ['latent', 'Latent'],
              ['rejected', 'Rejected only'],
            ] as [Filter, string][]
          ).map(([id, label]) => (
            <button key={id} type="button" className={cx('chip-btn', filter === id && 'chip-btn--active')} onClick={() => setFilter(id)}>
              {label}
            </button>
          ))}
        </div>
        <div className="landscape__view">
          <button type="button" className="icon-btn" onClick={() => zoomBy(0.88)} aria-label="Zoom out">
            <Minus size={14} />
          </button>
          <span className="landscape__zoom" aria-live="polite">{Math.round(zoom * 100)}%</span>
          <button type="button" className="icon-btn" onClick={() => zoomBy(1.14)} aria-label="Zoom in">
            <Plus size={14} />
          </button>
          <button type="button" className="icon-btn" onClick={resetView} aria-label="Reset pan and zoom" title="Reset view">
            <Crosshair size={14} />
          </button>
          <button type="button" className="icon-btn" onClick={resetLayout} aria-label="Reset node layout" title="Reset layout">
            <RotateCcw size={14} />
          </button>
        </div>
      </div>

      <div className="landscape__body">
        <div className="landscape__canvas-wrap">
          <svg
            ref={svgRef}
            className={cx('landscape__svg', drag?.kind === 'pan' && 'is-panning', drag?.kind === 'node' && 'is-dragging')}
            viewBox={`0 0 ${layout.width} ${layout.height}`}
            role="group"
            aria-label="Interactive capability landscape. Nodes can be selected, dragged, searched and filtered. An accessible list follows."
            onPointerDown={(e) => onPointerDown(e)}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerLeave={onPointerUp}
            onWheel={onWheel}
          >
            <defs>
              <marker id="landscape-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
                <path d="M 0 0 L 8 4 L 0 8 z" fill="var(--line-strong)" />
              </marker>
              <marker id="landscape-arrow-accent" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
                <path d="M 0 0 L 8 4 L 0 8 z" fill="var(--lavender-deep)" />
              </marker>
            </defs>
            <g transform={`translate(${pan.x} ${pan.y}) scale(${zoom})`}>
              {layout.stageHeads.map((head) => (
                <g key={head.stage}>
                  <text x={head.x} y={52} className="landscape__stage-label">
                    {head.label.toUpperCase()}
                  </text>
                  <line x1={head.x} x2={head.x + NODE_W} y1={66} y2={66} className="landscape__stage-rule" />
                </g>
              ))}
              <text x={layout.inX} y={52} className="landscape__stage-label">
                GOAL INPUTS
              </text>
              <line x1={layout.inX} x2={layout.inX + IO_W} y1={66} y2={66} className="landscape__stage-rule" />
              <text x={layout.outX} y={52} className="landscape__stage-label">
                GOAL OUTPUTS
              </text>
              <line x1={layout.outX} x2={layout.outX + IO_W} y1={66} y2={66} className="landscape__stage-rule" />

              {[...graph.edges.values()].filter(edgeVisible).map((edge) => {
                const a = positions.get(edge.from);
                const b = positions.get(edge.to);
                if (!a || !b) return null;
                const aIsNode = !edge.from.startsWith('in:');
                const bIsNode = !edge.to.startsWith('out:');
                const active = edge.selected;
                return (
                  <path
                    key={edge.key}
                    d={edgePath(a, b, aIsNode, bIsNode)}
                    className={cx(
                      'landscape__edge',
                      active && 'is-selected',
                      edge.latent && 'is-latent',
                      !active && edge.verifiedUse && 'is-verified',
                      edge.count > 1 && 'is-shared',
                    )}
                    markerEnd={active ? 'url(#landscape-arrow-accent)' : 'url(#landscape-arrow)'}
                  />
                );
              })}

              {(run.goal.inputs || []).map((input) => {
                const pos = positions.get(`in:${input.key}`);
                if (!pos) return null;
                return (
                  <g key={`in:${input.key}`} transform={`translate(${pos.x} ${pos.y})`} className="landscape__io">
                    <rect width={IO_W} height={IO_H} rx={10} />
                    <text x={12} y={19} className="landscape__io-label">
                      {input.key}
                    </text>
                    <text x={12} y={34} className="landscape__io-type">
                      {String(input.type).slice(0, 20)}
                    </text>
                  </g>
                );
              })}
              {(run.goal.outputs || []).map((output) => {
                const pos = positions.get(`out:${output.key}`);
                if (!pos) return null;
                return (
                  <g key={`out:${output.key}`} transform={`translate(${pos.x} ${pos.y})`} className="landscape__io landscape__io--out">
                    <rect width={IO_W} height={IO_H} rx={10} />
                    <text x={12} y={19} className="landscape__io-label">
                      {output.key}
                    </text>
                    <text x={12} y={34} className="landscape__io-type">
                      {String(output.type).slice(0, 20)}
                    </text>
                  </g>
                );
              })}

              {[...graph.nodes.values()].filter((n) => nodeVisible(n.key)).map((node) => {
                const pos = positions.get(node.key);
                if (!pos) return null;
                const isSelected = selected === node.key;
                const dimmed = query.trim().length > 0 && !matchIds.has(node.key);
                return (
                  <g
                    key={node.key}
                    transform={`translate(${pos.x} ${pos.y})`}
                    className={cx(
                      'landscape__node',
                      node.latent && 'is-latent',
                      isSelected && 'is-selected',
                      node.selected && 'is-plan',
                      node.verifiedUse && 'is-verified',
                      !node.verifiedUse && 'is-rejected',
                      dimmed && 'is-dimmed',
                      matchIds.has(node.key) && 'is-match',
                    )}
                    role="button"
                    tabIndex={0}
                    aria-label={`${node.label}, ${node.stage}${node.latent ? ', latent' : ''}${node.verifiedUse ? ', in a verified plan' : ''}`}
                    aria-pressed={isSelected}
                    onPointerDown={(e) => onPointerDown(e, node.key)}
                    onKeyDown={(e) => onKeyDownNode(e, node.key)}
                    style={{ cursor: 'grab' }}
                  >
                    <rect width={NODE_W} height={NODE_H} rx={12} className="landscape__node-box" style={{ stroke: toneFor(node.family) }} />
                    <rect width={4} height={NODE_H} rx={2} className="landscape__node-tone" style={{ fill: toneFor(node.family) }} />
                    <text x={16} y={21} className="landscape__node-title">
                      {node.label.length > 23 ? `${node.label.slice(0, 22)}…` : node.label}
                    </text>
                    <text x={16} y={37} className="landscape__node-meta">
                      {node.latent ? '✦ latent role' : node.family} · {node.stage}
                    </text>
                    <text x={16} y={49} className="landscape__node-meta landscape__node-meta--faint">
                      {node.candidates.length} candidate{node.candidates.length === 1 ? '' : 's'}
                      {node.selected ? ' · selected' : ''}
                    </text>
                    {node.latent && <circle cx={NODE_W - 15} cy={15} r={3.5} className="landscape__latent-dot" />}
                  </g>
                );
              })}
            </g>
          </svg>
          <div className="landscape__hint">
            <span>Drag to pan · scroll to zoom · drag a node to rearrange</span>
            <span className="landscape__count">
              {visibleIds.size} of {graph.nodes.size} components
            </span>
          </div>
        </div>

        <aside className="landscape__inspector" aria-live="polite">
          {selectedNode ? (
            <>
              <div className="landscape__inspector-head">
                <Eyebrow>Selected capability</Eyebrow>
                <button type="button" className="icon-btn" onClick={() => setSelected(null)} aria-label="Close node inspector">
                  <X size={14} />
                </button>
              </div>
              <h3>{selectedNode.label}</h3>
              <div className="landscape__inspector-tags">
                <span className="family-pill tone-bg-neutral">{selectedNode.family}</span>
                <span className="meta-chip">{selectedNode.stage}</span>
                {selectedNode.latent && <LatentBadge />}
                <VerifiedBadge verified={selectedNode.verifiedUse} label={selectedNode.verifiedUse ? 'In verified plan' : 'Rejected only'} />
              </div>
              <code className="landscape__component-id">{selectedNode.componentId}</code>
              <p className="landscape__summary">{selectedNode.summary}</p>
              {selectedNode.guarantee && (
                <div className="landscape__guarantee">
                  <span className="mini-label">Contract guarantee</span>
                  <p>{selectedNode.guarantee}</p>
                </div>
              )}
              <div className="landscape__used">
                <span className="mini-label">Used by</span>
                {selectedCandidates.map((c) => (
                  <button key={c.digest} type="button" className={cx('landscape__cand', c.selected && 'is-active')} onClick={() => onSelectCandidate(c.digest)}>
                    <span>{c.label}</span>
                    <span>
                      {c.passed}/{c.total} · {shortDigest(c.digest, 6)}
                    </span>
                    <ArrowRight size={12} />
                  </button>
                ))}
              </div>
              <button type="button" className="btn btn--ghost btn--sm btn--full" onClick={() => onOpenComponent(selectedNode.componentId)}>
                Open component contract <ExternalLink size={13} />
              </button>
            </>
          ) : (
            <div className="landscape__inspector-empty">
              <Focus size={20} strokeWidth={1.6} />
              <h3>Explore the landscape</h3>
              <p>
                Every node is a real component used by at least one candidate. Select one to inspect its contract, or drag the canvas
                to find alternative paths through the library.
              </p>
              <div className="landscape__legend">
                <span><i className="is-verified" /> verified path</span>
                <span><i className="is-latent" /> latent role</span>
                <span><i className="is-rejected" /> rejected only</span>
              </div>
              {mode === 'researcher' && (
                <p className="landscape__researcher-note">
                  Edge thickness encodes how many candidates share a dependency. Dashed edges cross a latent role boundary.
                </p>
              )}
            </div>
          )}
        </aside>
      </div>

      <details className="landscape__alt">
        <summary>
          <Maximize2 size={13} /> Accessible component list ({nodeList.length})
        </summary>
        <div className="landscape__alt-list">
          {nodeList.map((node) => (
            <button
              key={node.key}
              type="button"
              className={cx('landscape__alt-row', selected === node.key && 'is-active')}
              onClick={() => setSelected(node.key)}
            >
              <span className="landscape__alt-name">
                {node.latent && <Sparkles size={11} />}
                {node.label}
              </span>
              <span>{node.stage}</span>
              <span>{node.latent ? 'latent' : 'surface'}</span>
              <span>{node.verifiedUse ? 'verified' : 'rejected'}</span>
              <span>{node.candidates.length} candidate{node.candidates.length === 1 ? '' : 's'}</span>
            </button>
          ))}
        </div>
      </details>
    </div>
  );
}
