import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Maximize2, Minus, Plus, Sparkles } from 'lucide-react';
import type { Candidate, GoalSummary } from '../types';
import { cx, familyAccent, prettyLabel } from '../lib';

interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface EdgeSpec {
  id: string;
  fromKind: 'input' | 'node';
  fromKey: string;
  toKind: 'node' | 'output';
  toKey: string;
  latent: boolean;
  fromLabel: string;
  toLabel: string;
}

const PAD_X = 22;
const PAD_Y = 20;
const IN_W = 122;
const OUT_W = 162;
const NW = 144;
const NH = 80;
const CHIP_H = 46;
const GX = 26;
const GY = 12;
const CHIP_GAP = 12;

function buildLayout(candidate: Candidate, goal: GoalSummary) {
  const nodes = candidate.nodes;
  const nodeById = new Map(nodes.map((n) => [n.id, n]));
  const layerOf = new Map<string, number>();
  const preds = new Map<string, string[]>();
  for (const n of nodes) {
    let maxPred = 0;
    const predIds: string[] = [];
    for (const ref of Object.values(n.inputs || {})) {
      if (ref.startsWith('input:')) continue;
      const src = ref.split(':')[0];
      if (layerOf.has(src)) {
        maxPred = Math.max(maxPred, layerOf.get(src)!);
        predIds.push(src);
      }
    }
    layerOf.set(n.id, maxPred + 1);
    preds.set(n.id, predIds);
  }
  const numLayers = Math.max(1, ...Array.from(layerOf.values()));
  const layers: string[][] = Array.from({ length: numLayers + 1 }, () => []);
  for (const n of nodes) layers[layerOf.get(n.id) || 1].push(n.id);

  const maxRows = Math.max(
    1,
    ...layers.map((l) => l.length),
    goal.inputs.length,
    goal.outputs.length,
  );
  const innerH = maxRows * NH + Math.max(0, maxRows - 1) * GY;
  const naturalH = innerH + PAD_Y * 2;
  const nodeStartX = PAD_X + IN_W + GX;
  const outX = nodeStartX + numLayers * (NW + GX) - GX + GX;
  const naturalW = outX + OUT_W + PAD_X;

  const rects = new Map<string, Rect>();
  const ys = new Map<string, number>();
  const centerInner = PAD_Y + innerH / 2;

  // Input chips — vertically centred in their own column.
  const inputH = goal.inputs.length * CHIP_H + Math.max(0, goal.inputs.length - 1) * CHIP_GAP;
  const inputStart = PAD_Y + (innerH - inputH) / 2;
  goal.inputs.forEach((inp, i) => {
    rects.set(`input:${inp.key}`, {
      x: PAD_X,
      y: inputStart + i * (CHIP_H + CHIP_GAP),
      w: IN_W,
      h: CHIP_H,
    });
  });

  // Node layers, ordered by predecessor barycenter to reduce edge crossings.
  const orderIndex = new Map(nodes.map((n, i) => [n.id, i]));
  layers.forEach((layer, li) => {
    if (li === 0 || layer.length === 0) return;
    if (li > 1) {
      layer.sort((a, b) => {
        const bary = (id: string) => {
          const ps = preds.get(id) || [];
          if (ps.length === 0) return centerInner;
          return ps.reduce((acc, p) => acc + (ys.get(p) ?? centerInner), 0) / ps.length;
        };
        const d = bary(a) - bary(b);
        if (Math.abs(d) > 0.5) return d;
        return (orderIndex.get(a) ?? 0) - (orderIndex.get(b) ?? 0);
      });
    }
    const stackH = layer.length * NH + Math.max(0, layer.length - 1) * GY;
    const startY = PAD_Y + (innerH - stackH) / 2;
    const x = nodeStartX + (li - 1) * (NW + GX);
    layer.forEach((id, i) => {
      const y = startY + i * (NH + GY);
      ys.set(id, y + NH / 2);
      rects.set(`node:${id}`, { x, y, w: NW, h: NH });
    });
  });

  // Output chips.
  const outputH = goal.outputs.length * CHIP_H + Math.max(0, goal.outputs.length - 1) * CHIP_GAP;
  const outputStart = PAD_Y + (innerH - outputH) / 2;
  goal.outputs.forEach((outp, i) => {
    rects.set(`output:${outp.key}`, {
      x: outX,
      y: outputStart + i * (CHIP_H + CHIP_GAP),
      w: OUT_W,
      h: CHIP_H,
    });
  });

  const edges: EdgeSpec[] = [];
  for (const n of nodes) {
    for (const [portName, ref] of Object.entries(n.inputs || {})) {
      if (ref.startsWith('input:')) {
        const key = ref.slice(6);
        edges.push({
          id: `e:input:${key}->${n.id}:${portName}`,
          fromKind: 'input',
          fromKey: key,
          toKind: 'node',
          toKey: n.id,
          latent: n.is_latent,
          fromLabel: key,
          toLabel: `${portName}: ${portName}`,
        });
      } else {
        const [srcId, srcPort] = ref.split(':');
        const srcNode = nodeById.get(srcId);
        const target = nodeById.get(n.id);
        if (!srcNode || !target) continue;
        edges.push({
          id: `e:${srcId}:${srcPort}->${n.id}:${portName}`,
          fromKind: 'node',
          fromKey: srcId,
          toKind: 'node',
          toKey: n.id,
          latent: Boolean(srcNode.is_latent || target.is_latent),
          fromLabel: `${srcPort}`,
          toLabel: portName,
        });
      }
    }
  }
  for (const outp of goal.outputs) {
    const ref = candidate.plan.outputs?.[outp.key];
    if (!ref) continue;
    const [srcId, srcPort] = ref.split(':');
    if (!nodeById.has(srcId)) continue;
    edges.push({
      id: `e:${srcId}:${srcPort}->output:${outp.key}`,
      fromKind: 'node',
      fromKey: srcId,
      toKind: 'output',
      toKey: outp.key,
      latent: false,
      fromLabel: srcPort,
      toLabel: outp.key,
    });
  }

  // Spread anchors when several edges leave or enter the same card.
  const outgoing = new Map<string, string[]>();
  const incoming = new Map<string, string[]>();
  for (const e of edges) {
    if (e.fromKind === 'node') {
      if (!outgoing.has(e.fromKey)) outgoing.set(e.fromKey, []);
      outgoing.get(e.fromKey)!.push(e.id);
    }
    if (e.toKind === 'node') {
      if (!incoming.has(e.toKey)) incoming.set(e.toKey, []);
      incoming.get(e.toKey)!.push(e.id);
    }
  }
  const edgeById = new Map(edges.map((e) => [e.id, e]));
  const sourceY = new Map<string, number>();
  const targetY = new Map<string, number>();
  for (const [nodeId, ids] of outgoing) {
    const r = rects.get(`node:${nodeId}`)!;
    ids.sort((a, b) => {
      const ea = edgeById.get(a)!;
      const eb = edgeById.get(b)!;
      const ra = rects.get(`${ea.toKind}:${ea.toKey}`)!;
      const rb = rects.get(`${eb.toKind}:${eb.toKey}`)!;
      return ra.y - rb.y || a.localeCompare(b);
    });
    ids.forEach((id, i) => {
      const t = ids.length === 1 ? 0.5 : 0.2 + (0.6 * i) / (ids.length - 1);
      sourceY.set(id, r.y + r.h * t);
    });
  }
  for (const [nodeId, ids] of incoming) {
    const r = rects.get(`node:${nodeId}`)!;
    ids.sort((a, b) => {
      const ea = edgeById.get(a)!;
      const eb = edgeById.get(b)!;
      const ra = ea.fromKind === 'input' ? rects.get(`input:${ea.fromKey}`)! : rects.get(`node:${ea.fromKey}`)!;
      const rb = eb.fromKind === 'input' ? rects.get(`input:${eb.fromKey}`)! : rects.get(`node:${eb.fromKey}`)!;
      return ra.y - rb.y || a.localeCompare(b);
    });
    ids.forEach((id, i) => {
      const t = ids.length === 1 ? 0.5 : 0.2 + (0.6 * i) / (ids.length - 1);
      targetY.set(id, r.y + r.h * t);
    });
  }

  const drawn = edges.map((e) => {
    const fromRect = e.fromKind === 'input' ? rects.get(`input:${e.fromKey}`)! : rects.get(`node:${e.fromKey}`)!;
    const toRect = e.toKind === 'node' ? rects.get(`node:${e.toKey}`)! : rects.get(`output:${e.toKey}`)!;
    const sx = fromRect.x + fromRect.w;
    const sy = sourceY.get(e.id) ?? fromRect.y + fromRect.h / 2;
    const tx = toRect.x;
    const ty = targetY.get(e.id) ?? toRect.y + toRect.h / 2;
    const dx = Math.max(22, Math.abs(tx - sx) * 0.48);
    const path = `M ${sx} ${sy} C ${sx + dx} ${sy}, ${tx - dx} ${ty}, ${tx - 1} ${ty}`;
    return { ...e, sx, sy, tx, ty, path };
  });

  return { rects, edges: drawn, naturalW, naturalH, numLayers };
}

export default function PlanGraph({
  candidate,
  goal,
  selectedNodeId,
  onSelectNode,
}: {
  candidate: Candidate;
  goal: GoalSummary;
  selectedNodeId: string | null;
  onSelectNode: (id: string | null) => void;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const [containerW, setContainerW] = useState(1000);
  const [zoomMode, setZoomMode] = useState<'fit' | number>('fit');
  const layout = useMemo(() => buildLayout(candidate, goal), [candidate, goal]);

  useLayoutEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const measure = () => setContainerW(el.clientWidth || 1000);
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Reset zoom when the candidate changes.
  useEffect(() => {
    setZoomMode('fit');
  }, [candidate.digest]);

  const fitScale = Math.min(1, Math.max(0.5, containerW / layout.naturalW));
  const scale = zoomMode === 'fit' ? fitScale : zoomMode;
  const isFit = zoomMode === 'fit';

  const zoomBy = useCallback(
    (delta: number) => {
      setZoomMode((prev) => {
        const cur = prev === 'fit' ? fitScale : prev;
        return Math.min(1.3, Math.max(0.45, Number((cur + delta).toFixed(2))));
      });
    },
    [fitScale],
  );

  const nodeById = useMemo(() => new Map(candidate.nodes.map((n) => [n.id, n])), [candidate.nodes]);
  const neighbors = useMemo(() => {
    const set = new Set<string>();
    if (!selectedNodeId) return set;
    for (const e of layout.edges) {
      if (e.fromKind === 'node' && (e.fromKey === selectedNodeId || e.toKey === selectedNodeId)) {
        if (e.fromKind === 'node') set.add(e.fromKey);
        if (e.toKind === 'node') set.add(e.toKey);
      }
    }
    return set;
  }, [layout.edges, selectedNodeId]);

  const onNodeKey = (e: React.KeyboardEvent, id: string) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      onSelectNode(selectedNodeId === id ? null : id);
    }
  };

  return (
    <div className="plan-graph">
      <div className="plan-graph__toolbar">
        <div className="plan-graph__legend">
          <span className="legend-item">
            <span className="legend-swatch legend-swatch--input" /> Typed input
          </span>
          <span className="legend-item">
            <span className="legend-swatch legend-swatch--op" /> Advertised operator
          </span>
          {candidate.uses_latent && (
            <span className="legend-item">
              <span className="legend-swatch legend-swatch--latent" /> Latent affordance
            </span>
          )}
          <span className="plan-graph__hint">Click a node to inspect its contract</span>
        </div>
        <div className="zoom-controls" role="group" aria-label="Graph zoom">
          <button type="button" onClick={() => zoomBy(-0.1)} aria-label="Zoom out" title="Zoom out">
            <Minus size={14} />
          </button>
          <button type="button" className={cx('zoom-controls__value', isFit && 'is-fit')} onClick={() => setZoomMode('fit')} title="Fit to width">
            {Math.round(scale * 100)}%
          </button>
          <button type="button" onClick={() => zoomBy(0.1)} aria-label="Zoom in" title="Zoom in">
            <Plus size={14} />
          </button>
          <button type="button" onClick={() => setZoomMode('fit')} aria-label="Fit to width" title="Fit to width" className={cx(isFit && 'is-active')}>
            <Maximize2 size={13} />
          </button>
        </div>
      </div>

      <div className="graph-scroll" ref={wrapRef}>
        <svg
          className="graph-svg"
          viewBox={`0 0 ${layout.naturalW} ${layout.naturalH}`}
          width={Math.round(layout.naturalW * scale)}
          height={Math.round(layout.naturalH * scale)}
          role="img"
          aria-label={`Architecture graph with ${candidate.nodes.length} operators`}
        >
          <defs>
            <marker id="arrow-default" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 0.6 L 7.6 4 L 0 7.4 z" fill="#B7AD9A" />
            </marker>
            <marker id="arrow-latent" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 0.6 L 7.6 4 L 0 7.4 z" fill="#8C7AA8" />
            </marker>
            <marker id="arrow-active" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 0.6 L 7.6 4 L 0 7.4 z" fill="#22241F" />
            </marker>
          </defs>

          {/* Edges */}
          <g className="edges">
            {layout.edges.map((e) => {
              const touches =
                selectedNodeId !== null &&
                ((e.fromKind === 'node' && e.fromKey === selectedNodeId) || (e.toKind === 'node' && e.toKey === selectedNodeId));
              const dim = selectedNodeId !== null && !touches;
              const active = selectedNodeId !== null && touches;
              const marker = active ? 'url(#arrow-active)' : e.latent ? 'url(#arrow-latent)' : 'url(#arrow-default)';
              return (
                <g key={e.id} className={cx('edge', e.latent && 'edge--latent', active && 'edge--active', dim && 'edge--dim')}>
                  <path d={e.path} fill="none" strokeWidth={active ? 1.9 : 1.35} markerEnd={marker} />
                  <circle cx={e.sx} cy={e.sy} r={active ? 2.8 : 2.2} stroke="none" />
                </g>
              );
            })}
          </g>

          {/* Raw inputs */}
          {goal.inputs.map((inp) => {
            const r = layout.rects.get(`input:${inp.key}`)!;
            const acc = familyAccent(goal.family);
            const involved =
              selectedNodeId !== null &&
              layout.edges.some((e) => e.fromKind === 'input' && e.fromKey === inp.key && e.toKind === 'node' && e.toKey === selectedNodeId);
            const dim = selectedNodeId !== null && !involved;
            return (
              <foreignObject key={inp.key} x={r.x} y={r.y} width={r.w} height={r.h}>
                <div className={cx('gnode gchip gchip--input', `tone-edge-${acc}`, dim && 'gnode--dim')}>
                  <span className="gchip__label">Input</span>
                  <span className="gchip__key">{inp.key}</span>
                  <span className="gchip__type" title={inp.type}>
                    {inp.type}
                  </span>
                </div>
              </foreignObject>
            );
          })}

          {/* Operator nodes */}
          {candidate.nodes.map((n) => {
            const r = layout.rects.get(`node:${n.id}`)!;
            const acc = familyAccent(n.family);
            const selected = selectedNodeId === n.id;
            const dim = selectedNodeId !== null && !selected && !neighbors.has(n.id);
            return (
              <foreignObject key={n.id} x={r.x} y={r.y} width={r.w} height={r.h}>
                <div
                  role="button"
                  tabIndex={0}
                  aria-label={`${n.title}: ${n.summary}`}
                  aria-pressed={selected}
                  className={cx(
                    'gnode gnode--op',
                    `tone-edge-${acc}`,
                    n.is_latent && 'gnode--latent',
                    selected && 'gnode--selected',
                    dim && 'gnode--dim',
                  )}
                  onClick={() => onSelectNode(selected ? null : n.id)}
                  onKeyDown={(e) => onNodeKey(e, n.id)}
                >
                  <div className="gnode__top">
                    <span className="gnode__stage">{prettyLabel(n.stage)}</span>
                    {n.is_latent ? (
                      <span className="gnode__latent-tag">
                        <Sparkles size={9} strokeWidth={2} /> latent
                      </span>
                    ) : (
                      <span className="gnode__id">{n.id}</span>
                    )}
                  </div>
                  <div className="gnode__title">{n.title}</div>
                  <div className="gnode__bottom">{n.is_latent ? n.latent_role_name : n.op_key}</div>
                </div>
              </foreignObject>
            );
          })}

          {/* Goal outputs */}
          {goal.outputs.map((outp) => {
            const r = layout.rects.get(`output:${outp.key}`)!;
            const acc = familyAccent(goal.family);
            const involved =
              selectedNodeId !== null &&
              layout.edges.some((e) => e.toKind === 'output' && e.toKey === outp.key && e.fromKind === 'node' && e.fromKey === selectedNodeId);
            const dim = selectedNodeId !== null && !involved;
            return (
              <foreignObject key={outp.key} x={r.x} y={r.y} width={r.w} height={r.h}>
                <div className={cx('gnode gchip gchip--output', `tone-edge-${acc}`, dim && 'gnode--dim')}>
                  <span className="gchip__label">Output</span>
                  <span className="gchip__key">{outp.key}</span>
                  <span className="gchip__type" title={outp.type}>
                    {outp.type}
                  </span>
                </div>
              </foreignObject>
            );
          })}
        </svg>
      </div>

      {selectedNodeId && nodeById.get(selectedNodeId) && (
        <NodeInspector node={nodeById.get(selectedNodeId)!} onClose={() => onSelectNode(null)} />
      )}
    </div>
  );
}

function NodeInspector({ node, onClose }: { node: Candidate['nodes'][number]; onClose: () => void }) {
  return (
    <div className={cx('node-inspector', node.is_latent && 'node-inspector--latent')}>
      <div className="node-inspector__head">
        <div>
          <div className="node-inspector__eyebrow">
            <span>{node.id}</span>
            <span className="dot-sep">·</span>
            <span>{prettyLabel(node.stage)}</span>
            <span className="dot-sep">·</span>
            <span>{node.family}</span>
            {node.is_latent && (
              <>
                <span className="dot-sep">·</span>
                <span className="node-inspector__latent">
                  <Sparkles size={11} /> Latent role
                </span>
              </>
            )}
          </div>
          <h3 className="node-inspector__title">{node.title}</h3>
          <p className="node-inspector__summary">{node.summary}</p>
        </div>
        <button type="button" className="text-btn" onClick={onClose}>
          Close
        </button>
      </div>

      <div className="node-inspector__grid">
        <div>
          <div className="mini-label">Operator key</div>
          <code className="code-line">{node.op_key}</code>
          {node.is_latent && (
            <>
              <div className="mini-label mini-label--spaced">Why this reuse is sound</div>
              <p className="node-inspector__small">{node.rationale}</p>
              {node.guarantee && (
                <>
                  <div className="mini-label mini-label--spaced">Guarantee</div>
                  <p className="node-inspector__small">{node.guarantee}</p>
                </>
              )}
            </>
          )}
        </div>
        <div>
          <div className="mini-label">Inputs in this plan</div>
          <ul className="port-list">
            {node.input_ports.map((p) => (
              <li key={p.name}>
                <span className="port-list__name">{p.name}</span>
                <code className="type-chip type-chip--sm">{p.type}</code>
                <span className="port-list__ref">← {node.inputs[p.name] ?? 'unbound'}</span>
              </li>
            ))}
          </ul>
          <div className="mini-label mini-label--spaced">Outputs</div>
          <ul className="port-list">
            {node.output_ports.map((p) => (
              <li key={p.name}>
                <span className="port-list__name">{p.name}</span>
                <code className="type-chip type-chip--sm">{p.type}</code>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
