import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Check,
  CornerDownLeft,
  History,
  Info,
  Play,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react';
import type {
  Candidate,
  GoalMatch,
  GoalSummary,
  Health,
  LogEntry,
  RunRecord,
  RunSummary,
  StageInfo,
} from '../types';
import { getJSON, openDiscoveryStream, postJSON } from '../api';
import {
  classificationBlurb,
  classificationLabel,
  clockTime,
  cx,
  familyAccent,
  formatMs,
  prettyLabel,
  relTime,
  shortDigest,
} from '../lib';
import { AccentDot, ClassificationPill, EmptyState, Eyebrow, FamilyPill, LatentBadge, Spinner, TypeChip, VerifiedBadge } from './Bits';
import StageSection, { mergeStage, pendingStages } from './StageSection';
import PlanGraph from './PlanGraph';
import ProofView from './ProofView';

type Mode = 'landing' | 'running' | 'result' | 'unsupported' | 'error';

interface DiscoverProps {
  goals: GoalSummary[];
  health: Health | null;
  bootError: string | null;
  onOpenComponent: (id: string) => void;
  onOpenMap: () => void;
  onOpenBenchmark: () => void;
  onOpenMethod: () => void;
}

export default function Discover({ goals, health, bootError, onOpenComponent, onOpenMap, onOpenBenchmark, onOpenMethod }: DiscoverProps) {
  const [mode, setMode] = useState<Mode>('landing');
  const [prompt, setPrompt] = useState('');
  const [preview, setPreview] = useState<GoalMatch | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [liveStages, setLiveStages] = useState<StageInfo[]>([]);
  const [liveLogs, setLiveLogs] = useState<LogEntry[]>([]);
  const [run, setRun] = useState<RunRecord | null>(null);
  const [fromHistory, setFromHistory] = useState(false);
  const [match, setMatch] = useState<GoalMatch | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [runningExclude, setRunningExclude] = useState<string[]>([]);
  const [runningRequest, setRunningRequest] = useState('');
  const [selectedDigest, setSelectedDigest] = useState<string | null>(null);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [recent, setRecent] = useState<RunSummary[]>([]);
  const [loadingRunId, setLoadingRunId] = useState<string | null>(null);
  const [cfChoice, setCfChoice] = useState<string>('');
  const streamRef = useRef<(() => void) | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const closeStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current();
      streamRef.current = null;
    }
  }, []);

  useEffect(() => () => closeStream(), [closeStream]);

  const refreshRecent = useCallback(async () => {
    try {
      const data = await getJSON<{ runs: RunSummary[] }>('/api/runs?limit=6');
      setRecent(data.runs || []);
    } catch {
      /* history is optional */
    }
  }, []);

  useEffect(() => {
    if (mode === 'landing') void refreshRecent();
  }, [mode, refreshRecent]);

  // Debounced deterministic matcher preview on the landing page.
  useEffect(() => {
    if (mode !== 'landing') return;
    const text = prompt.trim();
    if (text.length < 4) {
      setPreview(null);
      setPreviewLoading(false);
      return;
    }
    const ctrl = new AbortController();
    setPreviewLoading(true);
    const t = window.setTimeout(async () => {
      try {
        const m = await postJSON<GoalMatch>('/api/match', { prompt: text }, ctrl.signal);
        if (!ctrl.signal.aborted) {
          setPreview(m);
          setPreviewLoading(false);
        }
      } catch {
        if (!ctrl.signal.aborted) setPreviewLoading(false);
      }
    }, 240);
    return () => {
      window.clearTimeout(t);
      ctrl.abort();
    };
  }, [prompt, mode]);

  const startDiscovery = useCallback(
    (opts: { prompt?: string; goalId?: string; exclude?: string[]; requestLabel?: string }) => {
      closeStream();
      setLiveStages(pendingStages());
      setLiveLogs([]);
      setErrorMsg(null);
      setRunningExclude(opts.exclude ?? []);
      setRunningRequest(opts.requestLabel ?? opts.prompt ?? '');
      setSelectedNodeId(null);
      setFromHistory(false);
      setMode('running');
      window.scrollTo({ top: 0, behavior: 'smooth' });
      const dispose = openDiscoveryStream(
        { prompt: opts.prompt, goalId: opts.goalId, exclude: opts.exclude },
        {
          onStage: (stage: StageInfo) => setLiveStages((prev) => mergeStage(prev, stage)),
          onLog: (log: LogEntry) => setLiveLogs((prev) => [...prev, log]),
          onResult: (payload) => {
            const r = payload.run as RunRecord;
            setRun(r);
            setSelectedDigest(r.verified_candidate ?? r.candidates?.[0]?.digest ?? null);
            setSelectedNodeId(null);
            setMatch(payload.match ?? null);
            setMode('result');
            streamRef.current = null;
            void refreshRecent();
          },
          onUnsupported: ({ match: m }) => {
            setMatch(m);
            setMode('unsupported');
            streamRef.current = null;
          },
          onError: (msg) => {
            setErrorMsg(msg);
            setMode('error');
            streamRef.current = null;
          },
          onClose: () => {
            streamRef.current = null;
          },
        },
      );
      streamRef.current = dispose;
    },
    [closeStream, refreshRecent],
  );

  const submitPrompt = useCallback(() => {
    const text = prompt.trim();
    if (!text) {
      textareaRef.current?.focus();
      return;
    }
    startDiscovery({ prompt: text });
  }, [prompt, startDiscovery]);

  const resetToLanding = useCallback(() => {
    closeStream();
    setMode('landing');
    setRun(null);
    setMatch(null);
    setErrorMsg(null);
    setPreview(null);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, [closeStream]);

  const loadRun = useCallback(async (id: string) => {
    setLoadingRunId(id);
    try {
      const r = await getJSON<RunRecord>(`/api/runs/${id}`);
      setRun(r);
      setSelectedDigest(r.verified_candidate ?? r.candidates?.[0]?.digest ?? null);
      setSelectedNodeId(null);
      setFromHistory(true);
      setMode('result');
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
      setMode('error');
    } finally {
      setLoadingRunId(null);
    }
  }, []);

  const counterfactual = useCallback(
    (componentId: string) => {
      if (!run) return;
      startDiscovery({
        goalId: run.goal_id,
        prompt: run.request,
        exclude: [componentId],
        requestLabel: run.request,
      });
    },
    [run, startDiscovery],
  );

  const restoreLibrary = useCallback(() => {
    if (!run) return;
    startDiscovery({ goalId: run.goal_id, prompt: run.request, requestLabel: run.request });
  }, [run, startDiscovery]);

  const candidate: Candidate | null = useMemo(() => {
    if (!run) return null;
    if (!run.candidates?.length) return null;
    return run.candidates.find((c) => c.digest === selectedDigest) ?? run.candidates[0];
  }, [run, selectedDigest]);

  const essential = run?.ablation?.essential_components ?? [];
  useEffect(() => {
    if (essential.length > 0 && !essential.includes(cfChoice)) {
      setCfChoice(essential[0]);
    }
  }, [essential, cfChoice]);

  if (mode === 'landing') {
    return (
      <div className="discover">
        <Landing
          goals={goals}
          prompt={prompt}
          setPrompt={setPrompt}
          preview={preview}
          previewLoading={previewLoading}
          textareaRef={textareaRef}
          onSubmit={submitPrompt}
          onPickGoal={(g) => startDiscovery({ goalId: g.id, prompt: g.question, requestLabel: g.question })}
          recent={recent}
          loadingRunId={loadingRunId}
          onOpenRun={loadRun}
          onOpenMap={onOpenMap}
          onOpenBenchmark={onOpenBenchmark}
          onOpenMethod={onOpenMethod}
          health={health}
          bootError={bootError}
        />
      </div>
    );
  }

  if (mode === 'running') {
    return (
      <div className="discover discover--workspace">
        <div className="page-shell page-shell--wide">
          <div className="ws-topbar">
            <button type="button" className="back-btn" onClick={resetToLanding}>
              <ArrowLeft size={15} /> Cancel
            </button>
            <div className="ws-running-label">
              {runningExclude.length > 0 ? (
                <>
                  <span className="cf-chip">
                    <X size={12} /> without {runningExclude.join(', ')}
                  </span>
                  <span>Counterfactual: re-running the full proof pipeline</span>
                </>
              ) : (
                <>
                  <Spinner size={14} />
                  <span>Running discovery, validation and adversarial proof…</span>
                </>
              )}
            </div>
          </div>
          <div className="ws-request">
            <Eyebrow tone="accent">Request</Eyebrow>
            <h1>{runningRequest || 'Discovering a capability'}</h1>
          </div>
          <StageSection stages={liveStages} logs={liveLogs} running accent="lavender" />
          <div className="running-note">
            <Info size={15} />
            <p>
              Every candidate plan is executed in a fresh isolated worker and judged by independent validators on visible,
              held-out and adversarial cases. Nothing is reported until it actually runs.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (mode === 'unsupported') {
    return (
      <div className="discover discover--workspace">
        <div className="page-shell">
          <div className="ws-topbar">
            <button type="button" className="back-btn" onClick={resetToLanding}>
              <ArrowLeft size={15} /> Back
            </button>
          </div>
          <div className="unsupported card">
            <div className="unsupported__mark">
              <X size={22} strokeWidth={1.8} />
            </div>
            <Eyebrow tone="accent">Outside the declared contracts</Eyebrow>
            <h1>That request is not something MORI can certify.</h1>
            <p className="unsupported__msg">{match?.message}</p>
            {match && match.matched_terms.length > 0 && (
              <div className="matched-terms">
                <span className="mini-label">Closest signals</span>
                {match.matched_terms.map((t) => (
                  <span key={t} className="term-chip">
                    {t}
                  </span>
                ))}
              </div>
            )}
            {match && match.runner_up && (
              <p className="unsupported__runner">
                Closest contract: <strong>{prettyLabel(match.runner_up)}</strong> — still below the acceptance threshold.
              </p>
            )}
            <div className="unsupported__ruled">
              <div className="mini-label">Why decline?</div>
              <p>
                MORI only runs discovery against formal goal contracts with independent oracles. For anything else it would have to
                guess at success criteria, so it returns a clear no instead of a fabricated plan or a staged output.
              </p>
            </div>
            <div className="unsupported__goals">
              <div className="mini-label">Four contracts are available today</div>
              <div className="unsupported__grid">
                {(match?.suggestions || []).map((s) => (
                  <button
                    key={s.goal_id}
                    type="button"
                    className={cx('mini-goal', `tone-edge-${s.accent}`)}
                    onClick={() => startDiscovery({ goalId: s.goal_id, prompt: s.question, requestLabel: s.question })}
                  >
                    <AccentDot tone={s.accent} />
                    <span className="mini-goal__text">
                      <strong>{s.short_title}</strong>
                      <span>{s.question}</span>
                    </span>
                    <ArrowRight size={15} />
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (mode === 'error' || !run) {
    return (
      <div className="discover discover--workspace">
        <div className="page-shell">
          <div className="ws-topbar">
            <button type="button" className="back-btn" onClick={resetToLanding}>
              <ArrowLeft size={15} /> Back
            </button>
          </div>
          <div className="error-card card">
            <Eyebrow tone="accent">Run failed</Eyebrow>
            <h1>The discovery run could not complete.</h1>
            <p>{errorMsg || 'An unknown error occurred.'}</p>
            <div className="error-card__actions">
              <button type="button" className="btn btn--primary" onClick={resetToLanding}>
                Start again
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <Workspace
      run={run}
      candidate={candidate}
      selectedDigest={selectedDigest}
      onSelectDigest={(d) => {
        setSelectedDigest(d);
        setSelectedNodeId(null);
      }}
      selectedNodeId={selectedNodeId}
      onSelectNode={setSelectedNodeId}
      fromHistory={fromHistory}
      cfChoice={cfChoice}
      setCfChoice={setCfChoice}
      onCounterfactual={counterfactual}
      onRestore={restoreLibrary}
      onReset={resetToLanding}
      onOpenComponent={onOpenComponent}
    />
  );
}

// ---------------------------------------------------------------------------
// Landing
// ---------------------------------------------------------------------------

function Landing({
  goals,
  prompt,
  setPrompt,
  preview,
  previewLoading,
  textareaRef,
  onSubmit,
  onPickGoal,
  recent,
  loadingRunId,
  onOpenRun,
  onOpenMap,
  onOpenBenchmark,
  onOpenMethod,
  health,
  bootError,
}: {
  goals: GoalSummary[];
  prompt: string;
  setPrompt: (v: string) => void;
  preview: GoalMatch | null;
  previewLoading: boolean;
  textareaRef: React.RefObject<HTMLTextAreaElement | null>;
  onSubmit: () => void;
  onPickGoal: (g: GoalSummary) => void;
  recent: RunSummary[];
  loadingRunId: string | null;
  onOpenRun: (id: string) => void;
  onOpenMap: () => void;
  onOpenBenchmark: () => void;
  onOpenMethod: () => void;
  health: Health | null;
  bootError: string | null;
}) {
  return (
    <div className="landing">
      <section className="hero">
        <div className="hero__decor" aria-hidden>
          <svg viewBox="0 0 420 420" fill="none">
            <rect x="58" y="58" width="230" height="230" rx="76" stroke="var(--line-strong)" strokeWidth="1.2" />
            <rect x="128" y="128" width="230" height="230" rx="76" stroke="var(--lavender)" strokeOpacity="0.5" strokeWidth="1.2" />
            <circle cx="188" cy="188" r="7" fill="var(--lavender)" fillOpacity="0.55" />
            <path d="M 58 288 C 150 288, 200 380, 358 380" stroke="var(--line-strong)" strokeWidth="1.2" strokeDasharray="2 6" />
            <circle cx="358" cy="380" r="4" fill="var(--ink)" fillOpacity="0.35" />
          </svg>
        </div>
        <div className="hero__inner">
          <div className="hero__eyebrow">
            <span className="hero__rule" />
            <Eyebrow>Capability discovery &amp; synthesis</Eyebrow>
            <span className="hero__rule" />
          </div>
          <h1 className="hero__title">
            Discover what becomes <em>possible.</em>
          </h1>
          <p className="hero__lede">
            MORI searches a library of typed computational components — including the uses they were never advertised for — then
            proves the result is a real, necessary capability. If nothing survives, it says so.
          </p>

          <div className="composer">
            <label htmlFor="mori-prompt" className="sr-only">
              What would you like to make possible?
            </label>
            <textarea
              id="mori-prompt"
              ref={textareaRef}
              className="composer__input"
              placeholder="What would you like to make possible?"
              rows={2}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  onSubmit();
                }
              }}
              spellCheck={false}
            />
            <div className="composer__bar">
              <div className="composer__hint">
                {previewLoading ? (
                  <span className="composer__preview composer__preview--loading">
                    <Spinner size={12} /> Reading request…
                  </span>
                ) : preview ? (
                  preview.status === 'matched' && preview.goal_id ? (
                    <span className="composer__preview">
                      <Check size={13} strokeWidth={2.4} />
                      Matches <strong>{prettyLabel(preview.goal_id)}</strong> contract
                      <span className="composer__conf">{Math.round(preview.confidence * 100)}% confidence</span>
                    </span>
                  ) : (
                    <span className="composer__preview composer__preview--no">
                      <Info size={13} /> Outside the four declared contracts — MORI will decline rather than invent a plan
                    </span>
                  )
                ) : (
                  <span className="composer__preview composer__preview--idle">
                    <CornerDownLeft size={13} /> Deterministic matcher · any unsupported request gets a clear no
                  </span>
                )}
              </div>
              <button type="button" className="btn btn--primary composer__submit" onClick={onSubmit} disabled={!prompt.trim()}>
                Discover capabilities
                <ArrowRight size={16} />
              </button>
            </div>
          </div>
          {bootError && (
            <p className="hero__boot-error">
              The API is not reachable yet ({bootError}). Start it with <code>uv run mori serve</code>.
            </p>
          )}
        </div>
      </section>

      <section className="challenges page-shell">
        <div className="challenges__head">
          <div>
            <Eyebrow>Four working challenges</Eyebrow>
            <h2 className="challenges__title">Pick a capability to discover.</h2>
          </div>
          <p className="challenges__note">
            Each challenge runs the same live pipeline: typed search, isolated execution, adversarial proof, and a necessity
            certificate.
          </p>
        </div>
        <div className="challenge-grid">
          {goals.map((g, i) => {
            const counts = g.suite_counts || {};
            const total = Object.values(counts).reduce((a, b) => a + b, 0);
            return (
              <button
                key={g.id}
                type="button"
                className={cx('challenge', `tone-edge-${g.accent}`)}
                onClick={() => onPickGoal(g)}
              >
                <div className="challenge__top">
                  <span className="challenge__num">{String(i + 1).padStart(2, '0')}</span>
                  <span className="challenge__family">
                    <AccentDot tone={g.accent} size={7} /> {g.family}
                  </span>
                  <span className={cx('challenge__class', g.expected_class === 'latent' ? 'is-latent' : 'is-composed')}>
                    {g.expected_class === 'latent' ? (
                      <>
                        <Sparkles size={11} /> latent target
                      </>
                    ) : (
                      'composed target'
                    )}
                  </span>
                </div>
                <h3 className="challenge__question">{g.question}</h3>
                <p className="challenge__summary">{g.summary}</p>
                <div className="challenge__foot">
                  <span className="challenge__meta">
                    {counts.visible ?? 0} visible · {counts.holdout ?? 0} held-out · {counts.adversarial ?? 0} adversarial
                    {total ? ` · ${total} cases` : ''}
                  </span>
                  <span className="challenge__go">
                    Run discovery <ArrowUpRight size={15} />
                  </span>
                </div>
              </button>
            );
          })}
        </div>
        {goals.length === 0 && (
          <div className="challenges__empty">
            {bootError ? 'Waiting for the MORI API…' : 'Loading goal contracts…'}
          </div>
        )}
      </section>

      <section className="how page-shell">
        <div className="how__steps">
          <div className="how__step">
            <span className="how__num">01</span>
            <h4>Search two contracts</h4>
            <p>Every component declares what it is advertised to do — and, where sound, the latent role its algorithm already satisfies.</p>
          </div>
          <div className="how__step">
            <span className="how__num">02</span>
            <h4>Validate in isolation</h4>
            <p>Candidates become declarative DAGs, executed in a fresh guarded worker and judged by independent oracles on hidden suites.</p>
          </div>
          <div className="how__step">
            <span className="how__num">03</span>
            <h4>Certify necessity</h4>
            <p>No singleton, no advertised-only plan, every component essential under ablation, bit-identical replay, tested validator.</p>
          </div>
        </div>
        <div className="how__links">
          <button type="button" className="link-card" onClick={onOpenMap}>
            <span className="link-card__icon">
              <Sparkles size={16} />
            </span>
            <span>
              <strong>Explore the capability map</strong>
              <span>{health ? `${health.components} components · ${health.operators} operators · ${health.latent_roles} latent roles` : 'Browse components and their typed contracts'}</span>
            </span>
            <ArrowUpRight size={16} />
          </button>
          <button type="button" className="link-card" onClick={onOpenBenchmark}>
            <span className="link-card__icon">
              <ShieldCheck size={16} />
            </span>
            <span>
              <strong>Read the measured benchmark</strong>
              <span>Six methods, the same hidden cases, real numbers and honest boundaries</span>
            </span>
            <ArrowUpRight size={16} />
          </button>
          <button type="button" className="link-card" onClick={onOpenMethod}>
            <span className="link-card__icon">
              <Info size={16} />
            </span>
            <span>
              <strong>Read the method</strong>
              <span>Operational definition, formal contract, limitations and references</span>
            </span>
            <ArrowUpRight size={16} />
          </button>
        </div>
      </section>

      {recent.length > 0 && (
        <section className="recent page-shell">
          <div className="recent__head">
            <Eyebrow>
              <History size={12} /> Recent runs · persisted locally
            </Eyebrow>
          </div>
          <div className="recent__list">
            {recent.map((r) => (
              <button
                key={r.id}
                type="button"
                className="recent-row"
                onClick={() => onOpenRun(r.id)}
                disabled={loadingRunId === r.id}
              >
                <ClassificationPill classification={r.classification} />
                <span className="recent-row__title">{r.goal_short_title}</span>
                <span className="recent-row__request">{r.request}</span>
                {r.mode === 'counterfactual' && <span className="recent-row__mode">without {r.excluded_components.join(', ')}</span>}
                <span className="recent-row__time">{relTime(r.created_at)}</span>
                <span className="recent-row__ms">{formatMs(r.total_ms)}</span>
                {loadingRunId === r.id ? <Spinner size={13} /> : <ArrowRight size={14} />}
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Workspace
// ---------------------------------------------------------------------------

function Workspace({
  run,
  candidate,
  selectedDigest,
  onSelectDigest,
  selectedNodeId,
  onSelectNode,
  fromHistory,
  cfChoice,
  setCfChoice,
  onCounterfactual,
  onRestore,
  onReset,
  onOpenComponent,
}: {
  run: RunRecord;
  candidate: Candidate | null;
  selectedDigest: string | null;
  onSelectDigest: (d: string) => void;
  selectedNodeId: string | null;
  onSelectNode: (id: string | null) => void;
  fromHistory: boolean;
  cfChoice: string;
  setCfChoice: (v: string) => void;
  onCounterfactual: (id: string) => void;
  onRestore: () => void;
  onReset: () => void;
  onOpenComponent: (id: string) => void;
}) {
  const isCF = run.mode === 'counterfactual';
  const tone = run.classification === 'latent' ? 'lavender' : run.classification === 'composed' ? 'sage' : 'clay';
  const cert = run.certificate;
  const essential = run.ablation?.essential_components ?? [];
  const staleChoice = !essential.includes(cfChoice);
  const cfId = staleChoice ? essential[0] ?? '' : cfChoice;

  return (
    <div className={cx('discover discover--workspace', `ws-tone-${tone}`)}>
      <div className="page-shell page-shell--wide">
        <div className="ws-topbar">
          <button type="button" className="back-btn" onClick={onReset}>
            <ArrowLeft size={15} /> New discovery
          </button>
          <div className="ws-topbar__meta">
            {fromHistory && <span className="meta-chip">Loaded from history</span>}
            {isCF && (
              <span className="cf-chip">
                <X size={12} /> counterfactual · without {run.excluded_components.join(', ')}
              </span>
            )}
            <span className="meta-chip meta-chip--mono">{run.id}</span>
            <span className="meta-chip">{clockTime(run.created_at)}</span>
          </div>
        </div>

        <header className="ws-request">
          <div className="ws-request__main">
            <Eyebrow tone="accent">
              <AccentDot tone={run.accent} size={7} /> {run.family} · {run.goal_short_title}
            </Eyebrow>
            <h1>{run.request}</h1>
          </div>
          <div className="ws-request__stats">
            <div className="stat">
              <span className="stat__val">{formatMs(run.timings?.total_ms)}</span>
              <span className="stat__label">total wall time</span>
            </div>
            <div className="stat">
              <span className="stat__val">{formatMs(run.timings?.search_ms)}</span>
              <span className="stat__label">typed search</span>
            </div>
            <div className="stat">
              <span className="stat__val">{String(run.search?.states_expanded ?? '—')}</span>
              <span className="stat__label">states expanded</span>
            </div>
            <div className="stat">
              <span className="stat__val">{run.candidates.length}</span>
              <span className="stat__label">candidate{run.candidates.length === 1 ? '' : 's'}</span>
            </div>
          </div>
        </header>

        <CertificateCard run={run} tone={tone} onRestore={onRestore} />

        <StageSection stages={run.stages} logs={run.logs} running={false} accent={run.accent} />

        <div className="ws-grid">
          <div className="ws-col ws-col--main">
            <section className="card arch-card" aria-label="Synthesised architecture">
              <div className="card__head">
                <div>
                  <Eyebrow>Synthesised architecture</Eyebrow>
                  <h2>{candidate ? candidate.label : 'No candidate'}</h2>
                </div>
                {candidate && (
                  <div className="arch-card__meta">
                    <VerifiedBadge verified={candidate.verified} />
                    {candidate.uses_latent && <LatentBadge label={`${candidate.latent_ops.length} latent operator${candidate.latent_ops.length === 1 ? '' : 's'}`} />}
                    <span className="mono-label">{candidate.node_count} nodes</span>
                  </div>
                )}
              </div>
              {candidate ? (
                <>
                  <p className="arch-card__sequence">
                    {candidate.sequence.map((op, i) => (
                      <span key={`${op}-${i}`}>
                        {i > 0 && <span className="seq-arrow">→</span>}
                        <code className={op.includes('#') ? 'is-latent' : undefined}>{op}</code>
                      </span>
                    ))}
                  </p>
                  <PlanGraph candidate={candidate} goal={run.goal} selectedNodeId={selectedNodeId} onSelectNode={onSelectNode} />
                </>
              ) : (
                <EmptyState title="No architecture to show">
                  <p>The search found no type-valid plan over the available operators.</p>
                </EmptyState>
              )}
            </section>

            <div className="ws-col-row">
              <section className="card candidates-card" aria-label="Candidates">
                <div className="card__head">
                  <div>
                    <Eyebrow>Candidates</Eyebrow>
                    <h2>{run.candidates.length} proposed</h2>
                  </div>
                  <span className="mono-label">post-ranked</span>
                </div>
                {run.candidates.length === 0 ? (
                  <EmptyState title="No candidates">
                    <p>Search exhausted the relevant operators without binding the inputs to every required output.</p>
                  </EmptyState>
                ) : (
                  <div className="cand-list">
                    {run.candidates.map((c) => {
                      const active = candidate?.digest === c.digest;
                      return (
                        <button
                          key={c.digest}
                          type="button"
                          className={cx('cand', active && 'cand--active', c.verified ? 'cand--ok' : 'cand--no')}
                          onClick={() => onSelectDigest(c.digest)}
                          aria-pressed={active}
                        >
                          <div className="cand__top">
                            <span className="cand__label">{c.label}</span>
                            <VerifiedBadge verified={c.verified} />
                          </div>
                          <div className="cand__bar" aria-hidden>
                            <span className="cand__bar-fill" style={{ width: `${Math.round((c.passed / Math.max(1, c.total)) * 100)}%` }} />
                          </div>
                          <div className="cand__stats">
                            <span>
                              <strong>{c.passed}</strong>/{c.total} cases
                            </span>
                            <span>{c.node_count} nodes</span>
                            <span>cost {c.cost_units.toFixed(1)}u</span>
                            {c.uses_latent && <span className="cand__latent">latent</span>}
                          </div>
                          <div className="cand__suites">
                            {(['visible', 'holdout', 'adversarial'] as const).map((s) => (
                              <span key={s} className={cx('cand__suite', `suite-tag--${s}`, c.suites?.[s]?.fully_passed && 'is-full')}>
                                {s === 'visible' ? 'vis' : s === 'holdout' ? 'hold' : 'adv'} {c.suites?.[s]?.passed ?? 0}/{c.suites?.[s]?.total ?? 0}
                              </span>
                            ))}
                          </div>
                          {!c.verified && c.first_failure?.counterexamples?.[0] && (
                            <div className="cand__failure">{c.first_failure.counterexamples[0]}</div>
                          )}
                          <div className="cand__digest">
                            <code>{shortDigest(c.digest, 16)}</code>
                            <span>{c.wall_ms ? formatMs(c.wall_ms) : ''}</span>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}
                {run.surface_closure && run.certificate.classification === 'latent' && (
                  <div className="cand-footnote">
                    <div className="mini-label">Advertised-only alternative</div>
                    {run.surface_closure.evaluated && run.surface_closure.evaluated.length > 0 ? (
                      run.surface_closure.evaluated.map((e) => (
                        <div key={e.digest} className="surface-mini-row">
                          <span className="cand__label">{e.label}</span>
                          <span>
                            {e.passed}/{e.total} cases
                          </span>
                          <VerifiedBadge verified={e.verified} label={e.verified ? 'Verified' : 'Rejected'} />
                        </div>
                      ))
                    ) : (
                      <p>No type-valid advertised-only composition exists.</p>
                    )}
                    <p className="cand-footnote__text">
                      The same planner with latent roles disabled cannot solve the goal; the rejection is real, not assumed.
                    </p>
                  </div>
                )}
              </section>

              <NecessityCard
                run={run}
                essential={essential}
                cfId={cfId}
                setCfChoice={setCfChoice}
                onCounterfactual={onCounterfactual}
                onRestore={onRestore}
              />
            </div>
          </div>

          <div className="ws-col ws-col--proof">
            <ProofView run={run} candidate={candidate} onExclude={onCounterfactual} excludeBusy={false} />
            {candidate && candidate.verified && (
              <div className="next-step card">
                <div>
                  <Eyebrow>Keep going</Eyebrow>
                  <p>Inspect the components behind this capability, or see how the six methods compare on the same hidden cases.</p>
                </div>
                <div className="next-step__actions">
                  <button type="button" className="btn btn--ghost" onClick={() => onOpenComponent(candidate.nodes.find((n) => n.is_latent)?.component_id ?? candidate.nodes[0].component_id)}>
                    Inspect a component <ArrowUpRight size={15} />
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="scope-note">
          <Info size={14} />
          <p>
            <strong>Scope of the claim.</strong> {cert.scope_note || 'Emergence and necessity are certified relative to the declared 53-component library and this goal contract — not as a claim of world-first novelty.'}
          </p>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Certificate banner
// ---------------------------------------------------------------------------

function CertificateCard({ run, tone, onRestore }: { run: RunRecord; tone: string; onRestore: () => void }) {
  const cert = run.certificate;
  const isNoViable = run.classification === 'no_viable_capability';
  const isCF = run.mode === 'counterfactual';
  const [showAllChecks, setShowAllChecks] = useState(false);

  return (
    <section className={cx('cert', `cert--${tone}`, `tone-edge-${tone}`)} aria-label="Necessity certificate">
      <div className="cert__badge">
        {run.classification === 'latent' ? <Sparkles size={18} strokeWidth={1.7} /> : run.classification === 'composed' ? <Check size={18} strokeWidth={2} /> : <X size={18} strokeWidth={2} />}
      </div>
      <div className="cert__main">
        <div className="cert__eyebrow-row">
          <Eyebrow>{isCF ? 'Counterfactual result' : 'Necessity certificate'}</Eyebrow>
          <span className={cx('cert__stamp', cert.all_passed ? 'is-ok' : 'is-no')}>
            {cert.all_passed ? (
              <>
                <Check size={11} strokeWidth={2.8} /> {cert.checks.length}/{cert.checks.length} checks passed
              </>
            ) : (
              <>
                <X size={11} strokeWidth={2.8} /> not certified
              </>
            )}
          </span>
        </div>
        <h2 className="cert__headline">
          {isNoViable ? (
            <>
              No viable capability <em>discovered.</em>
            </>
          ) : run.classification === 'latent' ? (
            <>
              A latent capability, <em>certified.</em>
            </>
          ) : (
            <>
              A composed capability, <em>verified.</em>
            </>
          )}
        </h2>
        <p className="cert__claim">{isCF && run.counterfactual ? run.counterfactual.reason : cert.claim}</p>

        {isNoViable && isCF && (
          <div className="cert__cf">
            <div className="cert__cf-row">
              <span className="mini-label">Removed from library</span>
              <div className="cert__chips">
                {run.excluded_components.map((c) => (
                  <code key={c} className="exclude-chip">
                    {c}
                  </code>
                ))}
              </div>
            </div>
            <div className="cert__cf-row">
              <span className="mini-label">What survived validation</span>
              <span className="cert__cf-value">
                {run.counterfactual?.candidates_found ?? 0} proposed · {run.counterfactual?.verified ?? 0} verified
              </span>
            </div>
            {run.counterfactual?.candidates && run.counterfactual.candidates.length > 0 && (
              <div className="cert__cf-row cert__cf-row--col">
                <span className="mini-label">Why each candidate was rejected</span>
                {run.counterfactual.candidates.map((c) => (
                  <div key={c.digest} className="cf-rejected">
                    <div className="cf-rejected__head">
                      <span className="cand__label">{c.label}</span>
                      <span>
                        {c.passed}/{c.total} cases
                      </span>
                      <span className="mono-label">{shortDigest(c.digest)}</span>
                    </div>
                    {c.failures && c.failures[0] && <p className="cf-rejected__msg">{c.failures[0].counterexamples?.[0] || c.failures[0].failed_checks?.join(', ')}</p>}
                  </div>
                ))}
              </div>
            )}
            <div className="cert__cf-actions">
              <button type="button" className="btn btn--primary" onClick={onRestore}>
                <RotateCcw size={14} /> Restore full library &amp; re-run
              </button>
              <span className="cert__cf-note">
                A clear negative is a result. The excluded operator was necessary for this capability.
              </span>
            </div>
          </div>
        )}

        {!isNoViable && cert.verified_plan && (
          <div className="cert__verified">
            <div className="cert__sig">
              <span className="mini-label">Verified plan · {cert.verified_plan.node_count} operators</span>
              <div className="seq-inline">
                {cert.verified_plan.sequence.map((op, i) => (
                  <span key={`${op}-${i}`}>
                    {i > 0 && <span className="seq-arrow">→</span>}
                    <code className={op.includes('#') ? 'is-latent' : undefined}>{op}</code>
                  </span>
                ))}
              </div>
            </div>
            {cert.latent_contributions && cert.latent_contributions.length > 0 && (
              <div className="cert__latent">
                {cert.latent_contributions.map((lc) => (
                  <div key={lc.node_id} className="latent-callout">
                    <div className="latent-callout__head">
                      <LatentBadge label="Latent contribution" />
                      <span className="latent-callout__node">{lc.node_id}</span>
                    </div>
                    <div className="latent-callout__title">{lc.title}</div>
                    <p className="latent-callout__summary">{lc.contribution}.</p>
                    {lc.guarantee && (
                      <p className="latent-callout__guarantee">
                        <strong>Guarantee:</strong> {lc.guarantee}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {!isNoViable && cert.latent_contributions && cert.latent_contributions.length > 0 && (
          <details className="cert__rationale">
            <summary>Why the latent reuse is sound</summary>
            {cert.latent_contributions.map((lc) => (
              <div key={lc.node_id} className="cert__rationale-body">
                <p>{lc.rationale}</p>
                {lc.assumptions?.length > 0 && (
                  <ul>
                    {lc.assumptions.map((a, i) => (
                      <li key={i}>{a}</li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </details>
        )}
      </div>

      <div className="cert__checks">
        <div className="mini-label">Certificate checks</div>
        <ul className="cert-check-list">
          {(showAllChecks || isNoViable ? cert.checks : cert.checks.slice(0, 5)).map((chk) => (
            <li key={chk.name}>
              <span className={cx('cert-check__mark', chk.passed ? 'is-ok' : 'is-no')}>
                {chk.passed ? <Check size={11} strokeWidth={2.8} /> : <X size={11} strokeWidth={2.8} />}
              </span>
              <div>
                <span className="cert-check__name">{prettyLabel(chk.name)}</span>
                <span className="cert-check__detail">{chk.detail}</span>
              </div>
            </li>
          ))}
        </ul>
        {!isNoViable && cert.checks.length > 5 && (
          <button type="button" className="text-btn" onClick={() => setShowAllChecks((v) => !v)}>
            {showAllChecks ? 'Show fewer checks' : `Show all ${cert.checks.length} checks`}
          </button>
        )}
      </div>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Necessity / counterfactual card
// ---------------------------------------------------------------------------

function NecessityCard({
  run,
  essential,
  cfId,
  setCfChoice,
  onCounterfactual,
  onRestore,
}: {
  run: RunRecord;
  essential: string[];
  cfId: string;
  setCfChoice: (v: string) => void;
  onCounterfactual: (id: string) => void;
  onRestore: () => void;
}) {
  const isNoViable = run.classification === 'no_viable_capability';
  const sing = run.singleton;
  const surf = run.surface_closure;
  const abl = run.ablation;
  const repro = run.reproducibility;
  const audit = run.validator_audit;

  return (
    <section className="card necessity-card" aria-label="Necessity and counterfactual">
      <div className="card__head">
        <div>
          <Eyebrow>Necessity</Eyebrow>
          <h2>{isNoViable ? 'Counterfactual' : 'Why it is emergent'}</h2>
        </div>
      </div>

      {isNoViable ? (
        <>
          <p className="necessity__lede">
            With <code>{run.excluded_components.join(', ')}</code> removed from the library, the planner proposed{' '}
            {run.counterfactual?.candidates_found ?? 0} candidate{(run.counterfactual?.candidates_found ?? 0) === 1 ? '' : 's'} and{' '}
            <strong>none survived validation</strong>. That is what necessity looks like from the other side.
          </p>
          <ul className="necessity-facts">
            <li className="is-fail">
              <X size={13} strokeWidth={2.4} />
              <span>Verified capability without the removed component</span>
            </li>
            <li className="is-fail">
              <X size={13} strokeWidth={2.4} />
              <span>Surface or latent substitute found</span>
            </li>
            <li className="is-ok">
              <Check size={13} strokeWidth={2.4} />
              <span>Rejected candidates carry concrete counterexamples</span>
            </li>
          </ul>
          <button type="button" className="btn btn--ghost btn--full" onClick={onRestore}>
            <RotateCcw size={14} /> Restore the full library
          </button>
        </>
      ) : (
        <>
          <ul className="necessity-facts">
            <li className={sing?.pass ? 'is-ok' : 'is-fail'}>
              {sing?.pass ? <Check size={13} /> : <X size={13} />}
              <span>
                <strong>No singleton</strong> — {sing?.candidates_found ?? 0} single-operator plans bind inputs to outputs
              </span>
            </li>
            <li className={surf?.pass ? 'is-ok' : 'is-fail'}>
              {surf?.pass ? <Check size={13} /> : <X size={13} />}
              <span>
                <strong>No advertised-only plan</strong> — {surf ? `${surf.verified}/${surf.candidates_evaluated} surface candidates verified` : 'not run'}
              </span>
            </li>
            <li className={abl?.all_essential ? 'is-ok' : 'is-fail'}>
              {abl?.all_essential ? <Check size={13} /> : <X size={13} />}
              <span>
                <strong>{abl ? `${abl.essential_components.length}/${abl.components_tested}` : '—'} essential</strong> — every component
                needed under leave-one-out ablation
              </span>
            </li>
            <li className={repro?.reproducible ? 'is-ok' : 'is-fail'}>
              {repro?.reproducible ? <Check size={13} /> : <X size={13} />}
              <span>
                <strong>Reproducible</strong> — identical hashes in fresh worker {repro?.rerun_worker_pid ?? '—'}
              </span>
            </li>
            <li className={audit?.all_correct ? 'is-ok' : 'is-fail'}>
              {audit?.all_correct ? <Check size={13} /> : <X size={13} />}
              <span>
                <strong>Validator tested</strong> — {audit?.mutants_rejected ?? 0}/{audit?.mutants_tested ?? 0} corrupted outputs rejected
              </span>
            </li>
          </ul>

          {essential.length > 0 && (
            <div className="cf-box">
              <div className="mini-label">Counterfactual lab</div>
              <p className="cf-box__text">Remove a component and watch the capability disappear — run the full pipeline for real.</p>
              <div className="cf-box__controls">
                <select
                  aria-label="Component to remove"
                  value={cfId}
                  onChange={(e) => setCfChoice(e.target.value)}
                  className="select"
                >
                  {essential.map((id) => (
                    <option key={id} value={id}>
                      {id}
                    </option>
                  ))}
                </select>
                <button type="button" className="btn btn--primary btn--sm" onClick={() => cfId && onCounterfactual(cfId)} disabled={!cfId}>
                  <Play size={13} /> Re-run without it
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
