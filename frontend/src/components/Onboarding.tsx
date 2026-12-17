import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  Compass,
  FlaskConical,
  LibraryBig,
  Sparkles,
  Star,
  Waypoints,
  X,
} from 'lucide-react';
import type { GoalSummary } from '../types';
import { cx } from '../lib';
import { useUi, type UiMode } from '../ui';
import { AccentDot, Eyebrow, Kbd } from './Bits';

const STEPS = ['Welcome', 'Pick a starting point', 'Your studio'];

export default function Onboarding({
  goals,
  onStartGoal,
}: {
  goals: GoalSummary[];
  onStartGoal: (goalId: string, prompt?: string) => void;
}) {
  const { onboardingOpen, closeOnboarding, completeOnboarding, mode, setMode, savedGoals, toggleSavedGoal } = useUi();
  const [step, setStep] = useState(0);
  const [picked, setPicked] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const restoreRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!onboardingOpen) return;
    restoreRef.current = document.activeElement as HTMLElement | null;
    setStep(0);
    setPicked(null);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const t = window.setTimeout(() => dialogRef.current?.focus(), 30);
    return () => {
      window.clearTimeout(t);
      document.body.style.overflow = prevOverflow;
      restoreRef.current?.focus?.();
    };
  }, [onboardingOpen]);

  const dismiss = useCallback(() => {
    completeOnboarding(mode);
    closeOnboarding();
  }, [completeOnboarding, closeOnboarding, mode]);

  const finishWithGoal = useCallback(
    (goalId: string) => {
      completeOnboarding(mode);
      closeOnboarding();
      onStartGoal(goalId);
    },
    [completeOnboarding, closeOnboarding, mode, onStartGoal],
  );

  const onKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        dismiss();
        return;
      }
      if (e.key === 'Tab' && dialogRef.current) {
        const nodes = dialogRef.current.querySelectorAll<HTMLElement>(
          'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), [tabindex]:not([tabindex="-1"])',
        );
        if (nodes.length === 0) return;
        const first = nodes[0];
        const last = nodes[nodes.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    },
    [dismiss],
  );

  const pickedGoal = useMemo(() => goals.find((g) => g.id === picked) ?? null, [goals, picked]);

  if (!onboardingOpen) return null;

  const modeOptions: { id: UiMode; title: string; blurb: string; icon: typeof Compass }[] = [
    {
      id: 'beginner',
      title: 'Guide me',
      blurb: 'Plain-language explanations first, with every technical detail one click away.',
      icon: Compass,
    },
    {
      id: 'researcher',
      title: 'Show me everything',
      blurb: 'Dense evidence, hashes, checks and raw data visible by default. Same real engine.',
      icon: FlaskConical,
    },
  ];

  return (
    <div className="onboard-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && dismiss()}>
      <div
        className="onboard"
        role="dialog"
        aria-modal="true"
        aria-labelledby="onboard-title"
        ref={dialogRef}
        tabIndex={-1}
        onKeyDown={onKeyDown}
      >
        <div className="onboard__top">
          <div className="onboard__brand">
            <span className="onboard__mark" aria-hidden>
              <svg viewBox="0 0 28 28" width="24" height="24" fill="none">
                <rect x="3.5" y="3.5" width="14" height="14" rx="4.5" stroke="currentColor" strokeWidth="1.6" />
                <rect x="10.5" y="10.5" width="14" height="14" rx="4.5" stroke="var(--lavender)" strokeWidth="1.6" fill="rgba(140,122,168,0.10)" />
                <circle cx="10.5" cy="10.5" r="2.1" fill="var(--ink)" />
              </svg>
            </span>
            <span className="onboard__brand-name">MORI</span>
            <span className="onboard__brand-sub">Discovery Studio tour · optional</span>
          </div>
          <button type="button" className="icon-btn" onClick={dismiss} aria-label="Skip tour and close">
            <X size={16} />
          </button>
        </div>

        <div className="onboard__progress" aria-label={`Step ${step + 1} of ${STEPS.length}`}>
          {STEPS.map((label, i) => (
            <div key={label} className={cx('onboard__step-dot', i === step && 'is-current', i < step && 'is-done')}>
              <span className="onboard__step-num">{i < step ? <Check size={11} strokeWidth={2.8} /> : i + 1}</span>
              <span className="onboard__step-label">{label}</span>
            </div>
          ))}
        </div>

        <div className="onboard__body">
          {step === 0 && (
            <div className="onboard__pane">
              <Eyebrow tone="accent">Welcome</Eyebrow>
              <h2 id="onboard-title" className="onboard__title">
                Discover what becomes <em>possible.</em>
              </h2>
              <p className="onboard__lede">
                MORI searches a library of typed computational components — including the uses they were never advertised for —
                then executes and proves the result. You stay in control of how much detail you see.
              </p>
              <div className="onboard__modes" role="radiogroup" aria-label="Explanation mode">
                {modeOptions.map((opt) => {
                  const Icon = opt.icon;
                  const active = mode === opt.id;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      className={cx('onboard__mode', active && 'is-active')}
                      onClick={() => setMode(opt.id)}
                    >
                      <span className="onboard__mode-icon">
                        <Icon size={18} strokeWidth={1.8} />
                      </span>
                      <span className="onboard__mode-text">
                        <strong>{opt.title}</strong>
                        <span>{opt.blurb}</span>
                      </span>
                      <span className="onboard__radio" aria-hidden>
                        {active && <span className="onboard__radio-dot" />}
                      </span>
                    </button>
                  );
                })}
              </div>
              <p className="onboard__footnote">
                Switch modes any time from the top bar. Nothing you are working on is lost.
              </p>
            </div>
          )}

          {step === 1 && (
            <div className="onboard__pane">
              <Eyebrow tone="accent">Starting point</Eyebrow>
              <h2 id="onboard-title" className="onboard__title">
                What would you like to <em>make possible?</em>
              </h2>
              <p className="onboard__lede">
                Four formal goal contracts are available today. Star one to keep it on your landing page, or start it right away.
              </p>
              <div className="onboard__goals">
                {goals.map((g) => {
                  const active = picked === g.id;
                  const saved = savedGoals.includes(g.id);
                  return (
                    <div key={g.id} className={cx('onboard__goal', `tone-edge-${g.accent}`, active && 'is-picked')}>
                      <button
                        type="button"
                        className="onboard__goal-main"
                        onClick={() => setPicked(g.id)}
                        aria-pressed={active}
                      >
                        <span className="onboard__goal-top">
                          <AccentDot tone={g.accent} size={7} />
                          <span>{g.family}</span>
                          <span className={cx('onboard__goal-class', g.expected_class === 'latent' && 'is-latent')}>
                            {g.expected_class === 'latent' ? 'latent target' : 'composed target'}
                          </span>
                        </span>
                        <strong>{g.question}</strong>
                      </button>
                      <button
                        type="button"
                        className={cx('onboard__star', saved && 'is-saved')}
                        onClick={() => toggleSavedGoal(g.id)}
                        aria-pressed={saved}
                        aria-label={saved ? `Remove ${g.short_title} from saved goals` : `Save ${g.short_title}`}
                        title={saved ? 'Saved goal' : 'Save goal'}
                      >
                        <Star size={15} strokeWidth={1.9} fill={saved ? 'currentColor' : 'none'} />
                      </button>
                    </div>
                  );
                })}
              </div>
              {goals.length === 0 && <p className="onboard__footnote">Waiting for goal contracts from the local API…</p>}
            </div>
          )}

          {step === 2 && (
            <div className="onboard__pane">
              <Eyebrow tone="accent">The studio</Eyebrow>
              <h2 id="onboard-title" className="onboard__title">
                Everything is <em>evidence-first.</em>
              </h2>
              <p className="onboard__lede">
                Every run opens in a Discovery Studio with eight workspaces. Here is what you will find, and where claims stop.
              </p>
              <div className="onboard__features">
                <div className="onboard__feature">
                  <Sparkles size={17} strokeWidth={1.8} />
                  <div>
                    <strong>Discovery Studio</strong>
                    <span>Plain-language interpretation, requirement map, capability landscape, candidate science and replay.</span>
                  </div>
                </div>
                <div className="onboard__feature">
                  <FlaskConical size={17} strokeWidth={1.8} />
                  <div>
                    <strong>Counterfactual Laboratory</strong>
                    <span>Predictions from recorded evidence are labelled; real re-runs execute the full pipeline fresh.</span>
                  </div>
                </div>
                <div className="onboard__feature">
                  <LibraryBig size={17} strokeWidth={1.8} />
                  <div>
                    <strong>Atlas &amp; Lineage</strong>
                    <span>Your local library of runs, with notes, stars, structural lineage and no fabricated history.</span>
                  </div>
                </div>
                <div className="onboard__feature">
                  <Waypoints size={17} strokeWidth={1.8} />
                  <div>
                    <strong>Unexpected Connections</strong>
                    <span>Hypotheses derived from declared contracts only — never presented as verified discoveries.</span>
                  </div>
                </div>
              </div>
              <div className="onboard__keys">
                <span>
                  <Kbd>/</Kbd> focus the goal box
                </span>
                <span>
                  <Kbd>Enter</Kbd> run discovery
                </span>
                <span>
                  <Kbd>Esc</Kbd> close panels
                </span>
                <span>
                  <BookOpen size={12} /> Method explains every claim
                </span>
              </div>
            </div>
          )}
        </div>

        <div className="onboard__actions">
          <button type="button" className="text-btn" onClick={dismiss}>
            Skip tour
          </button>
          <div className="onboard__actions-right">
            {step > 0 && (
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => setStep((s) => s - 1)}>
                <ArrowLeft size={14} /> Back
              </button>
            )}
            {step < STEPS.length - 1 ? (
              <button type="button" className="btn btn--primary btn--sm" onClick={() => setStep((s) => s + 1)}>
                Continue <ArrowRight size={14} />
              </button>
            ) : pickedGoal ? (
              <button type="button" className="btn btn--primary btn--sm" onClick={() => finishWithGoal(pickedGoal.id)}>
                Start with {pickedGoal.family} <ArrowRight size={14} />
              </button>
            ) : (
              <button type="button" className="btn btn--primary btn--sm" onClick={dismiss}>
                Enter the studio <ArrowRight size={14} />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
