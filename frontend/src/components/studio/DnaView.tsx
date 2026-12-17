import { useEffect, useMemo, useState } from 'react';
import { Check, Copy, Dna, GitBranch, Layers, ShieldCheck, Sparkles, X } from 'lucide-react';
import type { DiscoveryDNA } from '../../types';
import { getJSON } from '../../api';
import { cx, familyAccent, formatMetricValue, shortDigest } from '../../lib';
import { useUi } from '../../ui';
import { EmptyState, Eyebrow, LatentBadge, Spinner } from '../Bits';

function polar(cx: number, cy: number, r: number, deg: number) {
  const rad = ((deg - 90) * Math.PI) / 180;
  return { x: cx + r * Math.cos(rad), y: cy + r * Math.sin(rad) };
}

function arcPath(cx: number, cy: number, r: number, start: number, sweep: number) {
  const end = start + sweep;
  const a = polar(cx, cy, r, start);
  const b = polar(cx, cy, r, end);
  const large = sweep > 180 ? 1 : 0;
  return `M ${a.x.toFixed(2)} ${a.y.toFixed(2)} A ${r} ${r} 0 ${large} 1 ${b.x.toFixed(2)} ${b.y.toFixed(2)}`;
}

function toneColor(tone: string): string {
  if (tone.includes('latent')) return 'var(--lavender)';
  if (tone.includes('verified') || tone.includes('sage')) return 'var(--sage)';
  if (tone.includes('warn') || tone.includes('clay')) return 'var(--clay)';
  if (tone.includes('blue')) return 'var(--blue)';
  if (tone.includes('gold')) return 'var(--gold)';
  return 'var(--ink-soft)';
}

export default function DnaView({ runId }: { runId: string }) {
  const { mode } = useUi();
  const [dna, setDna] = useState<DiscoveryDNA | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeNode, setActiveNode] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(null);
    getJSON<DiscoveryDNA>(`/api/runs/${encodeURIComponent(runId)}/dna`)
      .then((d) => {
        if (!alive) return;
        setDna(d);
        setActiveNode(d.components[0]?.node_id ?? null);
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
  }, [runId]);

  const active = useMemo(() => dna?.components.find((c) => c.node_id === activeNode) ?? null, [dna, activeNode]);

  const copy = async (text: string, label: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(label);
      window.setTimeout(() => setCopied(null), 1600);
    } catch {
      /* clipboard unavailable */
    }
  };

  if (loading) {
    return (
      <div className="replay-loading">
        <Spinner size={16} /> Computing discovery DNA…
      </div>
    );
  }
  if (error || !dna) {
    return (
      <EmptyState title="DNA unavailable">
        <p>{error || 'No recorded run.'}</p>
      </EmptyState>
    );
  }

  return (
    <div className="dna">
      <div className="dna__head">
        <div>
          <Eyebrow>Discovery DNA</Eyebrow>
          <h2>A deterministic fingerprint of this discovery.</h2>
          <p>
            Computed from the recorded plan, dependencies and evidence — not an illustration. Two runs with the same construction
            history share a fingerprint.
          </p>
        </div>
        <div className="dna__head-meta">
          <span className="dna__code">{dna.code}</span>
          <span className="meta-chip">{dna.evidence_summary}</span>
        </div>
      </div>

      <div className="dna__hero">
        <div className="dna__visual">
          <svg viewBox="0 0 280 280" role="img" aria-label={`DNA fingerprint ${dna.code} with ${dna.components.length} components and ${dna.arcs.length} construction arcs`}>
            <circle cx="140" cy="140" r="112" className="dna__ring dna__ring--outer" />
            <circle cx="140" cy="140" r="58" className="dna__ring" />
            {dna.arcs.map((arc, i) => (
              <path
                key={i}
                d={arcPath(140, 140, arc.radius, arc.start_deg, arc.sweep_deg)}
                stroke={toneColor(arc.tone)}
                strokeWidth={arc.width}
                strokeOpacity={arc.opacity}
                fill="none"
                strokeLinecap="round"
              />
            ))}
            {dna.glyphs.map((g) => {
              const p = polar(140, 140, g.radius, g.angle_deg);
              const comp = dna.components.find((c) => c.node_id === g.node_id);
              const isActive = activeNode === g.node_id;
              return (
                <circle
                  key={g.node_id}
                  cx={p.x}
                  cy={p.y}
                  r={isActive ? g.size + 2.5 : g.size}
                  fill={toneColor(g.tone)}
                  className={cx('dna__glyph', isActive && 'is-active')}
                  onClick={() => setActiveNode(g.node_id)}
                  aria-label={comp ? `Component ${comp.name}` : g.node_id}
                />
              );
            })}
            <text x="140" y="132" textAnchor="middle" className="dna__center-code">
              {dna.code.replace('DNA-', '')}
            </text>
            <text x="140" y="151" textAnchor="middle" className="dna__center-label">
              {dna.components.length} components
            </text>
            <text x="140" y="166" textAnchor="middle" className="dna__center-label">
              {dna.arcs.length} arcs
            </text>
          </svg>
          <div className="dna__palette" aria-label="Palette">
            {dna.palette.map((p, i) => (
              <span key={`${p}-${i}`} className={`tone-${p}`} title={p} />
            ))}
          </div>
        </div>

        <div className="dna__summary">
          <div className="dna__request">“{dna.request}”</div>
          <div className="dna__active">
            {active ? (
              <>
                <div className="dna__active-head">
                  <span className="mini-label">Component {active.node_id}</span>
                  {active.is_latent && <LatentBadge />}
                </div>
                <h3>{active.name}</h3>
                <code>{active.component_id}</code>
                <p>{active.summary}</p>
                <div className="dna__active-meta">
                  <span>{active.family}</span>
                  <span>{active.stage}</span>
                  <span>{active.guarantee}</span>
                </div>
                {active.role && <p className="dna__role">Latent role: {active.role}</p>}
              </>
            ) : (
              <p>Select a glyph to inspect a component.</p>
            )}
          </div>
          <div className="dna__verify-grid">
            <div>
              <span className="mini-label">Certificate</span>
              <strong className={dna.verification.all_passed ? 'is-ok' : 'is-no'}>
                {dna.verification.checks_passed}/{dna.verification.checks_total} checks
              </strong>
            </div>
            <div>
              <span className="mini-label">Cases</span>
              <strong>
                {dna.verification.cases_passed}/{dna.verification.cases_total}
              </strong>
            </div>
            <div>
              <span className="mini-label">Reproducible</span>
              <strong className={dna.verification.reproducible ? 'is-ok' : 'is-no'}>
                {dna.verification.reproducible ? 'yes' : 'no'}
              </strong>
            </div>
            <div>
              <span className="mini-label">Validator mutants</span>
              <strong>
                {dna.verification.mutants_rejected}/{dna.verification.mutants_tested}
              </strong>
            </div>
          </div>
          <div className="dna__copy-row">
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => copy(dna.fingerprint, 'fingerprint')}>
              {copied === 'fingerprint' ? <Check size={13} /> : <Copy size={13} />}
              {copied === 'fingerprint' ? 'Fingerprint copied' : 'Copy fingerprint'}
            </button>
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => copy(dna.code, 'code')}>
              {copied === 'code' ? <Check size={13} /> : <Copy size={13} />}
              {copied === 'code' ? 'Code copied' : 'Copy DNA code'}
            </button>
          </div>
          <p className="dna__fingerprint">
            <span className="mini-label">SHA-256</span>
            <code>{dna.fingerprint}</code>
          </p>
        </div>
      </div>

      <div className="dna__section-head">
        <div>
          <Eyebrow>Construction</Eyebrow>
          <h3>Components and intermediate transformations</h3>
        </div>
        <span className="meta-chip">{dna.sequence.length} operators</span>
      </div>

      <div className="dna__components">
        {dna.components.map((c) => (
          <button
            key={c.node_id}
            type="button"
            className={cx('dna__component', activeNode === c.node_id && 'is-active')}
            onClick={() => setActiveNode(c.node_id)}
          >
            <span className="dna__component-node">{c.node_id}</span>
            <span className="dna__component-main">
              <strong>{c.name}</strong>
              <span>{c.component_id}</span>
            </span>
            <span className={cx('dna__component-family', `tone-bg-${familyAccent(c.family)}`)}>{c.family}</span>
            {c.is_latent ? <LatentBadge label="latent" /> : <span className="meta-chip">surface</span>}
            <span className="dna__component-op">{c.op_key.includes('#') ? c.op_key.split('#')[1] : c.op_key}</span>
          </button>
        ))}
      </div>

      <div className="dna__cols">
        <section className="dna__panel">
          <div className="dna__panel-head">
            <Layers size={15} />
            <h3>Dependency map</h3>
          </div>
          <details className="dna__deps" open={mode === 'researcher'}>
            <summary>{dna.dependencies.length} recorded dependencies</summary>
            <ul>
              {dna.dependencies.map((d, i) => (
                <li key={i}>
                  <code>{d.from}</code>
                  <span className="dna__dep-arrow">→</span>
                  <code>{d.to}</code>
                  <span className="dna__dep-port">{d.port}</span>
                  <span className="dna__dep-kind">{d.from_kind} → {d.to_kind}</span>
                </li>
              ))}
            </ul>
          </details>
          <div className="dna__sequence">
            <span className="mini-label">Verified sequence</span>
            <div className="seq-inline seq-inline--sm">
              {dna.sequence.map((op, i) => (
                <span key={`${op}-${i}`}>
                  {i > 0 && <span className="seq-arrow">→</span>}
                  <code className={op.includes('#') ? 'is-latent' : undefined}>{op}</code>
                </span>
              ))}
            </div>
          </div>
        </section>

        <section className="dna__panel">
          <div className="dna__panel-head">
            <GitBranch size={15} />
            <h3>Construction decisions</h3>
          </div>
          <ol className="dna__decisions">
            {dna.decisions.map((d, i) => (
              <li key={i}>
                <span className="dna__decision-num">{String(i + 1).padStart(2, '0')}</span>
                <div>
                  <strong>{d.title}</strong>
                  <p>{d.text}</p>
                  <span className="dna__decision-source">{d.source}</span>
                </div>
              </li>
            ))}
          </ol>
        </section>
      </div>

      <div className="dna__foot">
        <ShieldCheck size={14} />
        <p>{dna.note}</p>
        <span className="dna__seed">seed {shortDigest(dna.seed, 12)}</span>
      </div>
    </div>
  );
}
