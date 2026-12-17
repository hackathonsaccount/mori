import { useEffect, useState } from 'react';
import {
  ArrowRight,
  Check,
  ChevronDown,
  Circle,
  Clock,
  Eye,
  EyeOff,
  Lightbulb,
  Play,
  Target,
  Trophy,
  X,
} from 'lucide-react';
import type { Challenge, ChallengesResponse, LaunchSpec } from '../types';
import { getJSON } from '../api';
import { cx } from '../lib';
import { AccentDot, EmptyState, Eyebrow, Spinner } from './Bits';

function ChallengeCard({
  challenge,
  index,
  onLaunch,
  onOpenRun,
}: {
  challenge: Challenge;
  index: number;
  onLaunch: (spec: Omit<LaunchSpec, 'nonce'>) => void;
  onOpenRun: (id: string) => void;
}) {
  const [showHint, setShowHint] = useState(false);
  const [showSolution, setShowSolution] = useState(false);
  const c = challenge;
  const done = c.progress.done;
  const total = c.progress.total;
  const pct = total > 0 ? Math.round((done / total) * 100) : 0;
  const nextStep = c.steps.find((s) => !s.done);

  return (
    <article className={cx('ch-card', c.progress.completed && 'is-complete')}>
      <div className="ch-card__head">
        <span className="ch-card__num">{String(index + 1).padStart(2, '0')}</span>
        <span className={cx('ch-diff', `is-${c.difficulty.toLowerCase()}`)}>{c.difficulty}</span>
        <span className="ch-card__minutes">
          <Clock size={12} /> ~{c.estimated_minutes} min
        </span>
        <span className="ch-card__goal">
          <AccentDot tone={c.id === 'hidden-affordance' ? 'lavender' : c.id === 'disable-latent' ? 'clay' : 'sage'} size={7} />
          {c.goal_short_title}
        </span>
      </div>

      <h2 className="ch-card__title">{c.title}</h2>
      <p className="ch-card__question">{c.question}</p>

      <div className="ch-card__progress">
        <div className="ch-card__progress-top">
          <span className="mini-label">
            {c.progress.completed ? (
              <>
                <Trophy size={12} /> Challenge completed
              </>
            ) : (
              `Recorded progress · ${done}/${total}`
            )}
          </span>
          <span className="ch-card__pct">{pct}%</span>
        </div>
        <div className="ch-bar" aria-hidden>
          <span style={{ width: `${pct}%` }} />
        </div>
      </div>

      <ol className="ch-steps">
        {c.steps.map((step, i) => (
          <li key={i} className={cx('ch-step', step.done && 'is-done')}>
            <span className="ch-step__mark">{step.done ? <Check size={12} strokeWidth={2.8} /> : <Circle size={10} />}</span>
            <div className="ch-step__main">
              <strong>{step.label}</strong>
              <span>{step.hint}</span>
              {step.done && step.run_id && (
                <button type="button" className="text-btn ch-step__run" onClick={() => onOpenRun(step.run_id!)}>
                  Open matching run <ArrowRight size={11} />
                </button>
              )}
            </div>
          </li>
        ))}
      </ol>

      <div className="ch-card__learn">
        <Lightbulb size={14} />
        <p>{c.learn}</p>
      </div>

      {c.constraints.length > 0 && (
        <div className="ch-card__constraints">
          <span className="mini-label">Rules of this challenge</span>
          <ul>
            {c.constraints.map((rule, i) => (
              <li key={i}>{rule}</li>
            ))}
          </ul>
        </div>
      )}

      <details className="ch-card__details">
        <summary>
          <ChevronDown size={13} /> Available library under these rules ({c.available_components.components} components ·{' '}
          {c.available_components.operators} operators)
        </summary>
        <p>{c.available_components.note}</p>
      </details>

      {showHint && (
        <div className="ch-card__hint">
          <Lightbulb size={14} />
          <p>{c.solution_hint}</p>
        </div>
      )}
      {showSolution && (
        <div className="ch-card__solution">
          <span className="mini-label">One possible route (not the only one)</span>
          <p>{c.possible_solution.summary}</p>
          <ul>
            {c.possible_solution.verification_steps.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="ch-card__actions">
        {c.progress.completed && c.best_run_id ? (
          <button type="button" className="btn btn--primary btn--sm" onClick={() => onOpenRun(c.best_run_id!)}>
            <Trophy size={13} /> Open your best run <ArrowRight size={12} />
          </button>
        ) : (
          <button
            type="button"
            className="btn btn--primary btn--sm"
            onClick={() =>
              onLaunch({
                goalId: c.start.goal_id,
                prompt: c.prompt,
                exclude: c.start.exclude_components,
                includeLatent: c.start.include_latent,
                requestLabel: c.prompt,
                autoStart: true,
                challengeId: c.id,
              })
            }
          >
            <Play size={13} /> {done > 0 ? 'Continue challenge' : 'Start challenge'} <ArrowRight size={12} />
          </button>
        )}
        <button type="button" className="btn btn--ghost btn--sm" onClick={() => setShowHint((v) => !v)} aria-expanded={showHint}>
          {showHint ? <EyeOff size={13} /> : <Eye size={13} />} {showHint ? 'Hide hint' : 'Show hint'}
        </button>
        <button type="button" className="text-btn" onClick={() => setShowSolution((v) => !v)} aria-expanded={showSolution}>
          {showSolution ? 'Hide one possible route' : 'One possible route'}
        </button>
      </div>

      {!c.progress.completed && nextStep && (
        <p className="ch-card__next">
          <Target size={12} /> Next: {nextStep.label}
        </p>
      )}
    </article>
  );
}

export default function Challenges({
  onLaunch,
  onOpenRun,
  onOpenAtlas,
}: {
  onLaunch: (spec: Omit<LaunchSpec, 'nonce'>) => void;
  onOpenRun: (id: string) => void;
  onOpenAtlas: () => void;
}) {
  const [data, setData] = useState<ChallengesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getJSON<ChallengesResponse>('/api/challenges')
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

  return (
    <div className="page-shell page-shell--wide ch-page">
      <header className="page-head">
        <div>
          <Eyebrow>
            <Target size={12} /> Challenges
          </Eyebrow>
          <h1>
            Learn the method by <em>changing the conditions.</em>
          </h1>
          <p>
            Four guided experiments on the real engine. Progress is computed from the runs actually stored in this library — the
            steps below flip to done when a matching run exists, not when you click a checkbox.
          </p>
        </div>
        <div className="page-head__actions">
          {data && (
            <div className="ch-overall" aria-label="Overall challenge progress">
              <Trophy size={16} />
              <div>
                <strong>
                  {data.completed_count}/{data.total} completed
                </strong>
                <span>from recorded runs</span>
              </div>
            </div>
          )}
          <button type="button" className="btn btn--ghost" onClick={onOpenAtlas}>
            Open the Atlas
          </button>
        </div>
      </header>

      {loading && (
        <div className="atlas-loading">
          <Spinner size={18} /> Checking your recorded runs against the challenge steps…
        </div>
      )}

      {error && (
        <EmptyState title="Challenges could not be loaded">
          <p>{error}</p>
        </EmptyState>
      )}

      {data && (
        <>
          <div className="ch-note">
            <X size={13} />
            <p>{data.note}</p>
          </div>
          <div className="ch-grid">
            {data.challenges.map((c, i) => (
              <ChallengeCard key={c.id} challenge={c} index={i} onLaunch={onLaunch} onOpenRun={onOpenRun} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
