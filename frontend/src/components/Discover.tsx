import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Check,
  CircleHelp,
  CornerDownLeft,
  History,
  Info,
  LibraryBig,
  Network,
  Play,
  ShieldCheck,
  Sparkles,
  Star,
  Target,
  Waypoints,
  X,
} from 'lucide-react';
import type {
  GoalMatch,
  GoalSummary,
  Health,
  LaunchSpec,
  LogEntry,
  RunRecord,
  RunSummary,
  StageInfo,
} from '../types';
import { getJSON, openDiscoveryStream, postJSON } from '../api';
import { classificationLabel, clockTime, cx, formatMs, prettyLabel, relTime, shortDigest } from '../lib';
import { useUi } from '../ui';
import { AccentDot, ClassificationPill, Eyebrow, Kbd, Spinner } from './Bits';
import StageSection, { mergeStage, pendingStages } from './StageSection';

type Mode = 'landing' | 'interpreting' | 'review' | 'running' | 'unsupported' | 'error';

interface DiscoverProps {
  goals: GoalSummary[];
  health: Health | null;
  bootError: string | null;
  launch: LaunchSpec | null;
  onConsumeLaunch: () => void;
  onRunComplete: (run: RunRecord) => void;
  onOpenRun: (id: string) => void;
  onOpenMap: () => void;
  onOpenBenchmark: () => void;
  onOpenMethod: () => void;
  onOpenAtlas: () => void;
  onOpenConnections: () => void;
  onOpenChallenges: () => void;
}

interface StartOptions {
  prompt?: string;
  goalId?: string;
  exclude?: string[];
  includeLatent?: boolean;
  maxCandidates?: number;
  requestLabel?: string;
}

interface UniversalInterpretation {
  schema: string;
  request: string;
  status: string;
  ready_to_run: boolean;
  requires_clarification?: boolean;
  goal_id: string | null;
  goal_title?: string | null;
  goal_short_title?: string | null;
  message: string;
  confidence: number;
  contract?: {
    goal_id: string;
    title: string;
    family: string;
    formal_objective: string;
    summary: string;
    inputs: { key: string; type: string; qualities?: string[] }[];
    outputs: { key: string; type: string; qualities?: string[] }[];
    constraints: string[];
    assumptions: string[];
    validation_criteria: string[];
  } | null;
  draft?: {
    formal_objective?: string;
    inputs?: string[];
    outputs?: string[];
    constraints?: string[];
    assumptions?: string[];
    validation_criteria?: string[];
    domain_guess?: string | null;
  } | null;
  constraints_extracted?: string[];
  residual_terms?: string[];
  unsupported_requirements?: string[];
  clarification_questions?: string[];
  model_assistance?: {
    requested_mode: string;
    used: boolean;
    attempted: boolean;
    provider?: string | null;
    model?: string | null;
    available: boolean;
    reason?: string | null;
    deterministic_fallback?: boolean;
    verification_authority?: string;
  };
  explicit_non_claims?: string[];
}

export default function Discover({
  goals,
  health,
  bootError,
  launch,
  onConsumeLaunch,
  onRunComplete,
  onOpenRun,
  onOpenMap,
  onOpenBenchmark,
  onOpenMethod,
  onOpenAtlas,
  onOpenConnections,
  onOpenChallenges,
}: DiscoverProps) {
  const { mode: uiMode, savedGoals, toggleSavedGoal, openOnboarding } = useUi();
  const [mode, setMode] = useState<Mode>('landing');
  const [prompt, setPrompt] = useState('');
  const [preview, setPreview] = useState<GoalMatch | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [interpretation, setInterpretation] = useState<UniversalInterpretation | null>(null);
  const [interpretationNotice, setInterpretationNotice] = useState<string | null>(null);
  const [liveStages, setLiveStages] = useState<StageInfo[]>([]);
  const [liveLogs, setLiveLogs] = useState<LogEntry[]>([]);
  const [match, setMatch] = useState<GoalMatch | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [runningExclude, setRunningExclude] = useState<string[]>([]);
  const [runningRequest, setRunningRequest] = useState('');
  const [runningTweaks, setRunningTweaks] = useState<{ includeLatent?: boolean; maxCandidates?: number }>({});
  const [recent, setRecent] = useState<RunSummary[]>([]);
  const [loadingRunId, setLoadingRunId] = useState<string | null>(null);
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

  // Global "/" shortcut to focus the goal box on the landing screen.
  useEffect(() => {
    if (mode !== 'landing') return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return;
      const el = document.activeElement as HTMLElement | null;
      const tag = el?.tagName?.toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select' || el?.isContentEditable) return;
      const dialog = document.querySelector('[role="dialog"]');
      if (dialog) return;
      e.preventDefault();
      textareaRef.current?.focus();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [mode]);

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
    (opts: StartOptions) => {
      closeStream();
      setLiveStages(pendingStages());
      setLiveLogs([]);
      setErrorMsg(null);
      setMatch(null);
      setRunningExclude(opts.exclude ?? []);
      setRunningRequest(opts.requestLabel ?? opts.prompt ?? '');
      setRunningTweaks({ includeLatent: opts.includeLatent, maxCandidates: opts.maxCandidates });
      setMode('running');
      window.scrollTo({ top: 0, behavior: 'auto' });
      const dispose = openDiscoveryStream(
        {
          prompt: opts.prompt,
          goalId: opts.goalId,
          exclude: opts.exclude,
          includeLatent: opts.includeLatent,
          maxCandidates: opts.maxCandidates,
        },
        {
          onStage: (stage: StageInfo) => setLiveStages((prev) => mergeStage(prev, stage)),
          onLog: (log: LogEntry) => setLiveLogs((prev) => [...prev, log]),
          onResult: (payload) => {
            const r = payload.run as RunRecord;
            streamRef.current = null;
            onRunComplete(r);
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
    [closeStream, onRunComplete],
  );

  // Pre-launched discoveries from onboarding, challenges and saved goals.
  useEffect(() => {
    if (!launch) return;
    const spec = launch;
    if (spec.goalId || spec.prompt) {
      setPrompt(spec.prompt || '');
      startDiscovery({
        goalId: spec.goalId,
        prompt: spec.prompt,
        exclude: spec.exclude,
        includeLatent: spec.includeLatent,
        maxCandidates: spec.maxCandidates,
        requestLabel: spec.requestLabel ?? spec.prompt,
      });
    }
    onConsumeLaunch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [launch?.nonce]);

  const submitPrompt = useCallback(async () => {
    const text = prompt.trim();
    if (!text) {
      textareaRef.current?.focus();
      return;
    }

    closeStream();
    setInterpretation(null);
    setInterpretationNotice(null);
    setErrorMsg(null);
    setMode('interpreting');
    window.scrollTo({ top: 0, behavior: 'auto' });

    try {
      let interpreted: UniversalInterpretation;
      try {
        interpreted = await postJSON<UniversalInterpretation>('/api/v3/universal/interpret', {
          request: text,
          mode: 'llm',
        });
      } catch (llmError) {
        // Keep the Discover flow usable if the configured model/provider is unavailable.
        interpreted = await postJSON<UniversalInterpretation>('/api/v3/universal/interpret', {
          request: text,
          mode: 'local',
        });
        setInterpretationNotice(
          `Kado could not complete this interpretation. MORI is showing its deterministic interpretation instead. ${llmError instanceof Error ? llmError.message : String(llmError)}`,
        );
      }
      setInterpretation(interpreted);
      setMode('review');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
      setMode('error');
    }
  }, [prompt, closeStream]);

  const resetToLanding = useCallback(() => {
    closeStream();
    setMode('landing');
    setMatch(null);
    setErrorMsg(null);
    setPreview(null);
    setInterpretation(null);
    setInterpretationNotice(null);
    window.scrollTo({ top: 0, behavior: 'auto' });
  }, [closeStream]);

  const loadRun = useCallback(
    async (id: string) => {
      setLoadingRunId(id);
      try {
        const r = await getJSON<RunRecord>(`/api/runs/${encodeURIComponent(id)}`);
        onRunComplete(r);
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : String(err));
        setMode('error');
      } finally {
        setLoadingRunId(null);
      }
    },
    [onRunComplete],
  );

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
          onOpenAtlas={onOpenAtlas}
          onOpenConnections={onOpenConnections}
          onOpenChallenges={onOpenChallenges}
          onOpenOnboarding={openOnboarding}
          savedGoals={savedGoals}
          toggleSavedGoal={toggleSavedGoal}
          uiMode={uiMode}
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
              ) : runningTweaks.includeLatent === false ? (
                <>
                  <span className="cf-chip">advertised-only</span>
                  <span>Searching advertised contracts only — no latent roles</span>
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
              held-out and adversarial cases. Nothing is reported until it actually runs. Keep this tab open while the run
              executes — closing the stream cancels it before it is recorded.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (mode === 'interpreting') {
    return (
      <div className="discover discover--workspace">
        <div className="page-shell">
          <div className="ws-topbar">
            <button type="button" className="back-btn" onClick={resetToLanding}>
              <ArrowLeft size={15} /> Cancel
            </button>
          </div>
          <div className="card" style={{ padding: 28, maxWidth: 760, margin: '36px auto' }}>
            <Eyebrow tone="accent">MORI · Intent interpretation</Eyebrow>
            <h1>Understanding your request…</h1>
            <p className="unsupported__msg">
              Kado is helping translate your description into a candidate objective. MORI will check it against registered
              contracts before anything is run.
            </p>
            <div className="composer__preview composer__preview--loading">
              <Spinner size={13} /> Interpreting request · checking declared capabilities
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (mode === 'review' && interpretation) {
    const canRun =
      interpretation.status === 'matched' &&
      interpretation.ready_to_run === true &&
      Boolean(interpretation.goal_id);

    const lists = [
      { title: 'Inputs', items: interpretation.contract?.inputs.map((item) => `${item.key}: ${item.type}`) ?? interpretation.draft?.inputs ?? [] },
      { title: 'Outputs', items: interpretation.contract?.outputs.map((item) => `${item.key}: ${item.type}`) ?? interpretation.draft?.outputs ?? [] },
      { title: 'Constraints', items: interpretation.contract?.constraints ?? interpretation.draft?.constraints ?? [] },
      { title: 'Assumptions', items: interpretation.contract?.assumptions ?? interpretation.draft?.assumptions ?? [] },
      { title: 'Validation criteria', items: interpretation.contract?.validation_criteria ?? interpretation.draft?.validation_criteria ?? [] },
    ];

    return (
      <div className="discover discover--workspace">
        <div className="page-shell">
          <div className="ws-topbar">
            <button type="button" className="back-btn" onClick={resetToLanding}>
              <ArrowLeft size={15} /> Edit request
            </button>
          </div>
          <div className="card" style={{ padding: 28, maxWidth: 900, margin: '24px auto' }}>
            <Eyebrow tone="accent">MORI · Request interpretation</Eyebrow>
            <div className="v3-statusline" style={{ marginTop: 12 }}>
              <span className="term-chip">{interpretation.status.replace(/_/g, ' ')}</span>
              {interpretation.goal_id && <span className="term-chip">contract: {interpretation.goal_id}</span>}
              <span className="term-chip">{Math.round((interpretation.confidence || 0) * 100)}% confidence</span>
            </div>
            <h1 style={{ marginTop: 18 }}>Here's how MORI understood your request.</h1>
            <p className="unsupported__msg">{interpretation.message}</p>

            {interpretationNotice && (
              <div className="unsupported__ruled" role="status">
                <strong>Deterministic fallback</strong>
                <p>{interpretationNotice}</p>
              </div>
            )}

            {interpretation.contract && (
              <section className="unsupported__ruled">
                <div className="mini-label">Registered contract</div>
                <h2>{interpretation.contract.title}</h2>
                <p>{interpretation.contract.summary}</p>
                <p><strong>Formal objective:</strong> {interpretation.contract.formal_objective}</p>
              </section>
            )}

            {interpretation.draft && (
              <section className="unsupported__ruled">
                <div className="mini-label">Draft objective · not executable</div>
                <p>{interpretation.draft.formal_objective}</p>
                {interpretation.draft.domain_guess && (
                  <p><strong>Possible domain:</strong> {interpretation.draft.domain_guess}</p>
                )}
              </section>
            )}

            <div className="unsupported__goals" style={{ marginTop: 22 }}>
              <div className="mini-label">Interpretation details</div>
              <div className="v3-grid v3-grid--2">
                {lists.filter((group) => group.items.length > 0).map((group) => (
                  <div key={group.title} className="unsupported__ruled">
                    <strong>{group.title}</strong>
                    <ul className="v3-bullets">
                      {group.items.map((item, index) => <li key={index}>{item}</li>)}
                    </ul>
                  </div>
                ))}
              </div>
            </div>

            {!!interpretation.clarification_questions?.length && (
              <section className="unsupported__ruled">
                <div className="mini-label">What MORI needs clarified</div>
                <ol className="v3-bullets">
                  {interpretation.clarification_questions.map((question, index) => <li key={index}>{question}</li>)}
                </ol>
              </section>
            )}

            {!!interpretation.unsupported_requirements?.length && (
              <section className="unsupported__ruled">
                <div className="mini-label">Unsupported requirements</div>
                <ul className="v3-bullets">
                  {interpretation.unsupported_requirements.map((item, index) => <li key={index}>{item}</li>)}
                </ul>
              </section>
            )}

            <details className="unsupported__ruled">
              <summary>Model assistance &amp; verification boundary</summary>
              <p>
                {interpretation.model_assistance?.used
                  ? `Interpretation assisted by ${interpretation.model_assistance.provider || 'configured LLM'} / ${interpretation.model_assistance.model || 'model'}.`
                  : 'No language-model assistance was used for this interpretation.'}
              </p>
              <p>{interpretation.model_assistance?.verification_authority || 'The model has no verification authority.'}</p>
              <ul className="v3-bullets">
                {(interpretation.explicit_non_claims || []).map((item, index) => <li key={index}>{item}</li>)}
              </ul>
            </details>

            <div className="error-card__actions" style={{ marginTop: 24 }}>
              {canRun ? (
                <button
                  type="button"
                  className="btn btn--primary"
                  onClick={() => startDiscovery({
                    goalId: interpretation.goal_id!,
                    prompt: interpretation.request,
                    requestLabel: interpretation.request,
                  })}
                >
                  Run discovery &amp; prove <ArrowRight size={16} />
                </button>
              ) : (
                <span className="composer__preview composer__preview--no">
                  <Info size={13} /> No registered executable contract is ready. Nothing has been run.
                </span>
              )}
              <button type="button" className="btn btn--ghost" onClick={resetToLanding}>
                Revise request
              </button>
            </div>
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
  onOpenAtlas,
  onOpenConnections,
  onOpenChallenges,
  onOpenOnboarding,
  savedGoals,
  toggleSavedGoal,
  uiMode,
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
  onOpenAtlas: () => void;
  onOpenConnections: () => void;
  onOpenChallenges: () => void;
  onOpenOnboarding: () => void;
  savedGoals: string[];
  toggleSavedGoal: (id: string) => void;
  uiMode: 'beginner' | 'researcher';
  health: Health | null;
  bootError: string | null;
}) {
  const saved = useMemo(() => goals.filter((g) => savedGoals.includes(g.id)), [goals, savedGoals]);
  const ordered = useMemo(() => [...goals].sort((a, b) => Number(savedGoals.includes(b.id)) - Number(savedGoals.includes(a.id))), [goals, savedGoals]);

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
            {uiMode === 'beginner'
              ? 'Describe what you want to make possible in plain words. MORI searches a library of computational components — including uses they were never advertised for — then runs and proves the result. If nothing survives, it says so.'
              : 'MORI searches 53 typed components across advertised and latent contracts, executes candidate DAGs in an isolated worker against independent oracles, and certifies necessity relative to the declared library — or records a negative result.'}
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
                      <Info size={13} /> No direct contract match yet — MORI will interpret and ask for clarification if needed
                    </span>
                  )
                ) : (
                  <span className="composer__preview composer__preview--idle">
                    <CornerDownLeft size={13} /> Kado-assisted interpretation · press <Kbd>/</Kbd> to focus, <Kbd>Enter</Kbd> to interpret
                  </span>
                )}
              </div>
              <button type="button" className="btn btn--primary composer__submit" onClick={onSubmit} disabled={!prompt.trim()}>
                Interpret request
                <ArrowRight size={16} />
              </button>
            </div>
          </div>
          {bootError && (
            <p className="hero__boot-error">
              The API is not reachable yet ({bootError}). Start it with <code>uv run mori serve</code>.
            </p>
          )}
          <div className="hero__helpers">
            <button type="button" className="text-btn hero__tour-link" onClick={onOpenOnboarding}>
              <CircleHelp size={14} /> Not sure where to start? Take the 3-step tour
            </button>
            {health && (
              <span className="hero__engine-note">
                {health.components} components · {health.operators} operators · {health.latent_roles} latent roles · runs locally
              </span>
            )}
          </div>
        </div>
      </section>

      {saved.length > 0 && (
        <section className="saved-goals page-shell">
          <div className="saved-goals__head">
            <Eyebrow>
              <Star size={12} /> Pinned goals
            </Eyebrow>
            <p>Starred goals stay at the top of the list and are remembered on this device.</p>
          </div>
          <div className="saved-goals__row">
            {saved.map((g) => (
              <div key={g.id} className={cx('saved-goal', `tone-edge-${g.accent}`)}>
                <button type="button" className="saved-goal__main" onClick={() => onPickGoal(g)}>
                  <AccentDot tone={g.accent} size={7} />
                  <span>
                    <strong>{g.question}</strong>
                    <small>{g.family} · {g.expected_class === 'latent' ? 'latent target' : 'composed target'}</small>
                  </span>
                  <ArrowRight size={14} />
                </button>
                <button
                  type="button"
                  className="star-btn star-btn--sm is-saved"
                  onClick={() => toggleSavedGoal(g.id)}
                  aria-label={`Unpin ${g.short_title}`}
                  title="Unpin goal"
                >
                  <Star size={14} fill="currentColor" />
                </button>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="challenges page-shell" id="goal-contracts">
        <div className="challenges__head">
          <div>
            <Eyebrow>{saved.length > 0 ? 'Goal contracts' : 'Four working challenges'}</Eyebrow>
            <h2 className="challenges__title">Pick a capability to discover.</h2>
          </div>
          <p className="challenges__note">
            Each one runs the same live pipeline: typed search, isolated execution, adversarial proof and a necessity certificate.
            Star a goal to pin it above.
          </p>
        </div>
        {goals.length === 0 ? (
          <div className="challenges__empty">
            {bootError ? 'Waiting for the MORI API…' : 'Loading goal contracts…'}
          </div>
        ) : (
          <div className="challenge-grid">
            {ordered.map((g, i) => {
              const counts = g.suite_counts || {};
              const total = Object.values(counts).reduce((a, b) => a + b, 0);
              const isSaved = savedGoals.includes(g.id);
              return (
                <article key={g.id} className={cx('challenge', `tone-edge-${g.accent}`)}>
                  <button type="button" className="challenge__main" onClick={() => onPickGoal(g)}>
                    <span className="challenge__top">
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
                    </span>
                    <span className="challenge__question" role="heading" aria-level={3}>
                      {g.question}
                    </span>
                    <span className="challenge__summary">{g.summary}</span>
                    <span className="challenge__foot">
                      <span className="challenge__meta">
                        {counts.visible ?? 0} visible · {counts.holdout ?? 0} held-out · {counts.adversarial ?? 0} adversarial
                        {total ? ` · ${total} cases` : ''}
                      </span>
                      <span className="challenge__go">
                        Run discovery <ArrowUpRight size={15} />
                      </span>
                    </span>
                  </button>
                  <button
                    type="button"
                    className={cx('challenge__star', isSaved && 'is-saved')}
                    onClick={() => toggleSavedGoal(g.id)}
                    aria-pressed={isSaved}
                    aria-label={isSaved ? `Unpin ${g.short_title} from saved goals` : `Save ${g.short_title} to pinned goals`}
                    title={isSaved ? 'Pinned goal' : 'Pin this goal'}
                  >
                    <Star size={16} fill={isSaved ? 'currentColor' : 'none'} />
                  </button>
                </article>
              );
            })}
          </div>
        )}
      </section>

      <section className="explore-strip page-shell" aria-label="Explore MORI">
        <div className="explore-strip__head">
          <Eyebrow>The studio around the search</Eyebrow>
          <h2>More than a one-shot answer.</h2>
        </div>
        <div className="explore-grid">
          <button type="button" className="explore-card explore-card--atlas" onClick={onOpenAtlas}>
            <span className="explore-card__icon"><LibraryBig size={17} /></span>
            <strong>Discovery Atlas</strong>
            <span>Every recorded run: verified, composed, failed or counterfactual. Star, annotate and compare.</span>
            <span className="explore-card__go">Open Atlas <ArrowRight size={13} /></span>
          </button>
          <button type="button" className="explore-card explore-card--connections" onClick={onOpenConnections}>
            <span className="explore-card__icon"><Waypoints size={17} /></span>
            <strong>Unexpected Connections</strong>
            <span>Pairings derived from declared contracts — always labelled hypothesis, never shown as validated.</span>
            <span className="explore-card__go">Browse hypotheses <ArrowRight size={13} /></span>
          </button>
          <button type="button" className="explore-card explore-card--challenges" onClick={onOpenChallenges}>
            <span className="explore-card__icon"><Target size={17} /></span>
            <strong>Challenges</strong>
            <span>Four guided experiments. Progress is computed from real runs in your library.</span>
            <span className="explore-card__go">Take a challenge <ArrowRight size={13} /></span>
          </button>
        </div>
      </section>

      <section className="how page-shell">
        <div className="how__steps">
          <div className="how__step">
            <span className="how__num">01</span>
            <h4>Interpret the goal</h4>
            <p>A deterministic reading maps your request to a formal contract and the requirements that must be bound to real evidence.</p>
          </div>
          <div className="how__step">
            <span className="how__num">02</span>
            <h4>Search two contracts</h4>
            <p>Every component declares what it is advertised to do — and, where sound, the latent role its algorithm already satisfies.</p>
          </div>
          <div className="how__step">
            <span className="how__num">03</span>
            <h4>Validate and certify</h4>
            <p>Candidates run in a fresh guarded worker, judged by independent oracles on hidden suites, then tested for necessity.</p>
          </div>
        </div>
        <div className="how__links">
          <button type="button" className="link-card" onClick={onOpenMap}>
            <span className="link-card__icon"><Network size={16} /></span>
            <span>
              <strong>Explore the capability map</strong>
              <span>{health ? `${health.components} components · ${health.operators} operators · ${health.latent_roles} latent roles` : 'Browse components and their typed contracts'}</span>
            </span>
            <ArrowUpRight size={16} />
          </button>
          <button type="button" className="link-card" onClick={onOpenBenchmark}>
            <span className="link-card__icon"><ShieldCheck size={16} /></span>
            <span>
              <strong>Read the measured benchmark</strong>
              <span>Six methods, the same hidden cases, real numbers and honest boundaries</span>
            </span>
            <ArrowUpRight size={16} />
          </button>
          <button type="button" className="link-card" onClick={onOpenMethod}>
            <span className="link-card__icon"><BookOpen size={16} /></span>
            <span>
              <strong>Read the method</strong>
              <span>Operational definition, evidence levels, reasoning separation and limitations</span>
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
            <button type="button" className="text-btn" onClick={onOpenAtlas}>
              View all in Atlas <ArrowRight size={12} />
            </button>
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
