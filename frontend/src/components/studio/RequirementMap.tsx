import { useEffect, useMemo, useState } from 'react';
import { ArrowRight, Check, CircleDot, Info, Sparkles, X } from 'lucide-react';
import type { Interpretation, Requirement } from '../../types';
import { cx } from '../../lib';
import { useUi } from '../../ui';
import { Eyebrow } from '../Bits';

const OK_STATUSES = new Set(['satisfied', 'consumed', 'produced', 'verified_by_cases']);
const BAD_STATUSES = new Set(['violated', 'not_fully_satisfied']);

function statusTone(status: string): 'ok' | 'bad' | 'partial' {
  if (OK_STATUSES.has(status)) return 'ok';
  if (BAD_STATUSES.has(status)) return 'bad';
  return 'partial';
}

function RequirementCard({
  req,
  index,
  edges,
  onInspectNode,
}: {
  req: Requirement;
  index: number;
  edges: { direction: 'in' | 'out'; label: string; other: string }[];
  onInspectNode: (id: string) => void;
}) {
  const tone = statusTone(req.status);
  const [showTechnical, setShowTechnical] = useState(false);
  return (
    <article className={cx('req-card', `req-card--${tone}`)}>
      <div className="req-card__top">
        <span className="req-card__index">{String(index + 1).padStart(2, '0')}</span>
        <span className={cx('req-card__status', `is-${tone}`)}>
          {tone === 'ok' ? <Check size={11} strokeWidth={2.8} /> : tone === 'bad' ? <X size={11} strokeWidth={2.8} /> : <CircleDot size={11} strokeWidth={2.4} />}
          {req.status_label}
        </span>
        <span className="req-card__kind">{req.kind.replace(/_/g, ' ')}</span>
      </div>
      <h3 className="req-card__title">{req.title}</h3>
      <p className="req-card__plain">{req.plain}</p>
      {edges.length > 0 && (
        <div className="req-card__edges">
          {edges.map((e, i) => (
            <span key={i} className="req-edge">
              <span className="req-edge__dir">{e.direction === 'in' ? 'from' : 'to'}</span>
              <span className="req-edge__other">{e.other}</span>
              <span className="req-edge__label">{e.label}</span>
            </span>
          ))}
        </div>
      )}
      <p className="req-card__evidence">
        <Info size={12} /> {req.evidence}
      </p>
      {req.linked_nodes.length > 0 && (
        <div className="req-card__nodes">
          <span className="mini-label">Plan nodes</span>
          {req.linked_nodes.map((n) => (
            <button key={n} type="button" className="node-chip" onClick={() => onInspectNode(n)} title={`Inspect ${n} in the capability landscape`}>
              {n} <ArrowRight size={10} />
            </button>
          ))}
        </div>
      )}
      {req.checks_seen.length > 0 && (
        <div className="req-card__checks">
          {req.checks_seen.map((c) => {
            const failed = req.failed_checks.some((f: any) => f.check === c);
            return (
              <span key={c} className={cx('req-check', failed ? 'is-fail' : 'is-pass')}>
                {failed ? <X size={9} /> : <Check size={9} />}
                {c}
              </span>
            );
          })}
        </div>
      )}
      <button type="button" className="text-btn req-card__more" onClick={() => setShowTechnical((v) => !v)} aria-expanded={showTechnical}>
        {showTechnical ? 'Hide technical contract' : 'Technical contract'}
      </button>
      {showTechnical && (
        <div className="req-card__technical">
          <code>{req.technical}</code>
          {req.node_hints.length > 0 && <p>Component hints: {req.node_hints.join(', ')}</p>}
        </div>
      )}
    </article>
  );
}

export default function RequirementMap({
  interpretation,
  onInspectNode,
}: {
  interpretation: Interpretation;
  onInspectNode: (nodeId: string) => void;
}) {
  const { mode } = useUi();
  const [showFormal, setShowFormal] = useState(mode === 'researcher');

  useEffect(() => {
    setShowFormal(mode === 'researcher');
  }, [mode]);

  const edgesByReq = useMemo(() => {
    const map = new Map<string, { direction: 'in' | 'out'; label: string; other: string }[]>();
    const titleById = new Map(interpretation.requirements.map((r) => [r.id, r.title]));
    for (const edge of interpretation.requirement_edges) {
      map.set(edge.from, [...(map.get(edge.from) ?? []), { direction: 'out', label: edge.label, other: titleById.get(edge.to) ?? edge.to }]);
      map.set(edge.to, [...(map.get(edge.to) ?? []), { direction: 'in', label: edge.label, other: titleById.get(edge.from) ?? edge.from }]);
    }
    return map;
  }, [interpretation]);

  const summary = interpretation.evidence_summary;
  const satisfied = summary?.satisfied_requirements ?? 0;
  const total = summary?.total_requirements ?? interpretation.requirements.length;
  const pct = total > 0 ? Math.round((satisfied / total) * 100) : 0;

  return (
    <div className="reqmap">
      <div className="reqmap__goal">
        <div className="reqmap__goal-main">
          <Eyebrow>Goal space</Eyebrow>
          <p className="reqmap__quote">“{interpretation.original_goal}”</p>
          <div className="reqmap__contract">
            <span className="contract-chip">
              <Sparkles size={12} /> {interpretation.matched_contract.title}
            </span>
            <span className="contract-chip contract-chip--muted">{interpretation.matched_contract.expected_class} target</span>
            {interpretation.matched_contract.confidence !== null && (
              <span className="contract-chip contract-chip--muted">{Math.round((interpretation.matched_contract.confidence ?? 0) * 100)}% match</span>
            )}
          </div>
        </div>
        <div className="reqmap__bound">
          <div className="reqmap__meter" aria-hidden>
            <span style={{ width: `${pct}%` }} />
          </div>
          <div className="reqmap__bound-row">
            <span>
              <strong>{satisfied}</strong>/{total} requirements bound
            </span>
            {summary?.candidate_label && <code>{summary.candidate_label}</code>}
          </div>
          <p>
            {summary?.verified
              ? `Verified on ${summary.passed}/${summary.total} recorded cases.`
              : 'No verified candidate is bound to these requirements.'}
          </p>
        </div>
      </div>

      <div className="reqmap__io" aria-label="Goal inputs and outputs">
        <div className="reqmap__io-side">
          <span className="mini-label">Inputs</span>
          {interpretation.inputs.map((i) => (
            <div key={i.key} className="io-chip">
              <strong>{i.title}</strong>
              <code>{i.type}</code>
            </div>
          ))}
        </div>
        <div className="reqmap__io-arrow" aria-hidden>
          <span />
          <ArrowRight size={15} />
          <span />
        </div>
        <div className="reqmap__io-side reqmap__io-side--right">
          <span className="mini-label">Outputs</span>
          {interpretation.outputs.map((o) => (
            <div key={o.key} className="io-chip">
              <strong>{o.title}</strong>
              <code>{o.type}</code>
            </div>
          ))}
        </div>
      </div>

      <div className="reqmap__explain">
        <div className="reqmap__explain-text">
          <Eyebrow>What MORI understood</Eyebrow>
          <p className="reqmap__plain">{interpretation.interpretation.plain}</p>
          <div className="reqmap__success">
            <span className="mini-label">What counts as success</span>
            <p>{interpretation.interpretation.success_means}</p>
          </div>
        </div>
        <div className="reqmap__formal">
          <button type="button" className="text-btn" onClick={() => setShowFormal((v) => !v)} aria-expanded={showFormal}>
            {showFormal ? 'Hide formal contract' : 'Show formal contract'}
          </button>
          {showFormal && <pre className="formal-block">{interpretation.interpretation.technical}</pre>}
        </div>
      </div>

      <div className="reqmap__list-head">
        <div>
          <Eyebrow>Requirement map</Eyebrow>
          <h3>{interpretation.requirements.length} requirements, bound to recorded evidence</h3>
        </div>
        <span className="reqmap__legend">
          <span className="reqmap__legend-dot is-ok" /> satisfied <span className="reqmap__legend-dot is-partial" /> open{' '}
          <span className="reqmap__legend-dot is-bad" /> violated
        </span>
      </div>

      <div className="reqmap__grid">
        {interpretation.requirements.map((req, i) => (
          <RequirementCard key={req.id} req={req} index={i} edges={edgesByReq.get(req.id) ?? []} onInspectNode={onInspectNode} />
        ))}
      </div>

      <div className="reqmap__notes">
        <details>
          <summary>How this interpretation was produced</summary>
          <p className="reqmap__provider">{interpretation.disclaimer}</p>
          <ol className="reasoning-steps">
            {interpretation.reasoning_steps.map((s, i) => (
              <li key={i}>
                <span className="reasoning-step__num">{i + 1}</span>
                <span>
                  <strong>{s.step}</strong> {s.text}
                </span>
              </li>
            ))}
          </ol>
          {interpretation.assumptions.length > 0 && (
            <>
              <div className="mini-label">Assumptions</div>
              <ul className="assumption-plain">
                {interpretation.assumptions.map((a, i) => (
                  <li key={i}>{a}</li>
                ))}
              </ul>
            </>
          )}
        </details>
        <details>
          <summary>What this contract does not assume</summary>
          <ul className="assumption-plain">
            {interpretation.interpretation.boundaries.map((b, i) => (
              <li key={i}>{b}</li>
            ))}
          </ul>
        </details>
      </div>
    </div>
  );
}
