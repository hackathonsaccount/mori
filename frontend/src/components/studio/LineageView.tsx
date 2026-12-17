import { useEffect, useState } from 'react';
import { ArrowRight, GitBranch, GitCompareArrows, Network, TriangleAlert } from 'lucide-react';
import type { LineageData } from '../../types';
import { getJSON } from '../../api';
import { classificationLabel, cx, relTime, shortDigest } from '../../lib';
import { EmptyState, Eyebrow, Spinner } from '../Bits';

const KIND_LABEL: Record<string, string> = {
  same_architecture: 'Identical sequence',
  same_goal: 'Same goal',
  shared_components: 'Shared components',
  shared_operators: 'Shared operators',
  counterfactual_of_this: 'Counterfactual of this',
  this_is_counterfactual_of: 'This is a counterfactual',
  same_counterfactual: 'Same counterfactual',
  later_record: 'Later record',
  earlier_record: 'Earlier record',
};

export default function LineageView({ runId, onOpenRun }: { runId: string; onOpenRun: (id: string) => void }) {
  const [data, setData] = useState<LineageData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(null);
    getJSON<LineageData>(`/api/runs/${encodeURIComponent(runId)}/lineage`)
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
  }, [runId]);

  if (loading) {
    return (
      <div className="replay-loading">
        <Spinner size={16} /> Comparing recorded structures…
      </div>
    );
  }
  if (error || !data) {
    return (
      <EmptyState title="Lineage unavailable">
        <p>{error || 'No recorded run.'}</p>
      </EmptyState>
    );
  }

  return (
    <div className="lineage">
      <div className="lineage__head">
        <div>
          <Eyebrow>Discovery lineage</Eyebrow>
          <h2>How this run sits among the experiments you have recorded.</h2>
          <p>{data.disclaimer}</p>
        </div>
        <div className="lineage__legend">
          {data.legend.map((l) => (
            <span key={l.kind} className="lineage__legend-item">
              <i className={cx('lineage__kind-dot', `is-${l.kind}`)} />
              {l.label}
            </span>
          ))}
        </div>
      </div>

      <div className="lineage__root">
        <div className="lineage__root-mark">
          <GitBranch size={17} />
        </div>
        <div>
          <span className="mini-label">This run</span>
          <h3>{data.run_name}</h3>
          <code>{data.run_id}</code>
        </div>
        <span className="lineage__root-count">{data.total} structural match{data.total === 1 ? '' : 'es'}</span>
      </div>

      {data.matches.length === 0 ? (
        <div className="lineage__empty card">
          <Network size={22} strokeWidth={1.6} />
          <h3>No other recorded run shares structure yet.</h3>
          <p>
            Lineage is computed only from experiments that actually exist in this local library. Run a counterfactual, or repeat this
            goal with a different condition, to create a comparable record.
          </p>
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => onOpenRun(runId)}>
            Return to the studio <ArrowRight size={13} />
          </button>
        </div>
      ) : (
        <div className="lineage__matches">
          {data.matches.map((m) => (
            <article key={m.run_id} className={cx('lineage__match', `tone-edge-${m.accent}`)}>
              <div className="lineage__match-head">
                <span className="lineage__strength" aria-label={`Structural strength ${Math.round(m.strength * 100)} percent`}>
                  <span style={{ width: `${Math.round(m.strength * 100)}%` }} />
                </span>
                <span className="meta-chip">{m.relation.replace(/_/g, ' ')}</span>
                <span className="lineage__match-time">{relTime(m.created_at)}</span>
              </div>
              <h3>{m.name}</h3>
              <div className="lineage__match-meta">
                <span className={cx('class-pill', `class-pill--${m.classification === 'latent' ? 'lavender' : m.classification === 'composed' ? 'sage' : 'clay'}`)}>
                  {classificationLabel(m.classification)}
                </span>
                <span>{m.goal_short_title}</span>
                <code>{shortDigest(m.run_id, 10)}</code>
              </div>
              <ul className="lineage__reasons">
                {m.reasons.map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ul>
              <div className="lineage__kinds">
                {m.kinds.map((k) => (
                  <span key={k} className="lineage__kind">
                    {KIND_LABEL[k] ?? k.replace(/_/g, ' ')}
                  </span>
                ))}
              </div>
              {m.shared_operators.length > 0 && (
                <div className="lineage__shared">
                  <span className="mini-label">Shared operators ({m.shared_count})</span>
                  <div className="lineage__shared-chips">
                    {m.shared_operators.slice(0, 6).map((op) => (
                      <code key={op} className={op.includes('#') ? 'is-latent' : undefined}>{op}</code>
                    ))}
                    {m.shared_operators.length > 6 && <span className="lineage__more">+{m.shared_operators.length - 6}</span>}
                  </div>
                </div>
              )}
              <button type="button" className="btn btn--ghost btn--sm lineage__open" onClick={() => onOpenRun(m.run_id)}>
                <GitCompareArrows size={13} /> Open related run
              </button>
            </article>
          ))}
        </div>
      )}

      <div className="lineage__foot">
        <TriangleAlert size={13} />
        <p>
          Structural overlap is not intellectual lineage. These are recorded experimental relationships computed from shared
          components, operators, goal contracts and counterfactual conditions. No citation or priority claim is implied.
        </p>
      </div>
    </div>
  );
}
