import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Check,
  CircleAlert,
  Dna,
  FileCheck2,
  FlaskConical,
  GitBranch,
  GitCompareArrows,
  History,
  Info,
  LayoutDashboard,
  LibraryBig,
  Network,
  Play,
  PlayCircle,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Star,
  X,
} from 'lucide-react';
import type { Candidate, LaunchSpec, RunRecord } from '../types';
import { postJSON } from '../api';
import {
  classificationBlurb,
  classificationLabel,
  clockTime,
  cx,
  familyAccent,
  formatMetricValue,
  formatMs,
  prettyLabel,
  shortDigest,
} from '../lib';
import { useUi } from '../ui';
import { AccentDot, ClassificationPill, EmptyState, Eyebrow, FamilyPill, LatentBadge, Spinner, VerifiedBadge } from './Bits';
import StageSection from './StageSection';
import PlanGraph from './PlanGraph';
import ProofView from './ProofView';
import CertificateCard, { Sequence } from './studio/CertificateCard';
import RequirementMap from './studio/RequirementMap';
import RunLandscape from './studio/RunLandscape';
import EvidenceLadder from './studio/EvidenceLadder';
import EvidencePanel from './studio/EvidencePanel';
import ReplayView from './studio/ReplayView';
import DnaView from './studio/DnaView';
import CounterfactualLab from './studio/CounterfactualLab';
import LineageView from './studio/LineageView';

type StudioTab = 'overview' | 'candidates' | 'experiments' | 'evidence' | 'replay' | 'dna' | 'counterfactual' | 'lineage';

const TABS: { id: StudioTab; label: string; icon: typeof LayoutDashboard }[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'candidates', label: 'Candidates', icon: GitBranch },
  { id: 'experiments', label: 'Experiments', icon: FlaskConical },
  { id: 'evidence', label: 'Evidence', icon: ShieldCheck },
  { id: 'replay', label: 'Replay', icon: History },
  { id: 'dna', label: 'DNA', icon: Dna },
  { id: 'counterfactual', label: 'Counterfactual', icon: SlidersHorizontal },
  { id: 'lineage', label: 'Lineage', icon: Network },
];

export default function DiscoveryStudio({
  run,
  fromHistory = false,
  onReset,
  onOpenRun,
  onOpenComponent,
  onOpenAtlas,
  onLaunch,
}: {
  run: RunRecord;
  fromHistory?: boolean;
  onReset: () => void;
  onOpenRun: (id: string) => void;
  onOpenComponent: (id: string) => void;
  onOpenAtlas?: () => void;
  onLaunch?: (spec: Omit<LaunchSpec, 'nonce'>) => void;
}) {
  const { notify, mode } = useUi();
  const [tab, setTab] = useState<StudioTab>('overview');
  const [selectedDigest, setSelectedDigest] = useState<string | null>(run.verified_candidate ?? run.candidates?.[0]?.digest ?? null);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [restoring, setRestoring] = useState(false);
  const [excludeBusy, setExcludeBusy] = useState(false);
  const [excludeId, setExcludeId] = useState<string | null>(null);
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  useEffect(() => {
    setSelectedDigest(run.verified_candidate ?? run.candidates?.[0]?.digest ?? null);
    setSelectedNodeId(null);
    setTab('overview');
  }, [run.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const candidate = useMemo<Candidate | null>(() => {
    if (!run.candidates?.length) return null;
    return run.candidates.find((c) => c.digest === selectedDigest) ?? run.candidates[0];
  }, [run.candidates, selectedDigest]);

  const isCF = run.mode === 'counterfactual';
  const primary = run.candidates[0] ?? null;
  const tone = run.classification === 'latent' ? 'lavender' : run.classification === 'composed' ? 'sage' : 'clay';

  const selectCandidate = useCallback((digest: string) => {
    setSelectedDigest(digest);
    setSelectedNodeId(null);
  }, []);

  const inspectNode = useCallback(
    (nodeId: string) => {
      if (primary) setSelectedDigest(primary.digest);
      setSelectedNodeId(nodeId);
      setTab('candidates');
      window.setTimeout(() => document.getElementById('studio-plan-graph')?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 80);
    },
    [primary],
  );

  const restoreLibrary = useCallback(async () => {
    setRestoring(true);
    try {
      const res = await postJSON<{ status: string; run: RunRecord }>('/api/discover', {
        goal_id: run.goal_id,
        prompt: run.request,
        include_latent: true,
        exclude_components: [],
      });
      if (res.run?.id) {
        notify('Full library restored — fresh verified pipeline recorded');
        onOpenRun(res.run.id);
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), 'warn');
    } finally {
      setRestoring(false);
    }
  }, [notify, onOpenRun, run.goal_id, run.request]);

  const runCounterfactualExclusion = useCallback(
    async (componentId: string) => {
      setExcludeBusy(true);
      setExcludeId(componentId);
      try {
        const res = await postJSON<{ status: string; run: RunRecord }>('/api/counterfactual', {
          base_run_id: run.id,
          exclude_components: [componentId],
          include_latent: run.include_latent !== false,
        });
        notify(`Fresh counterfactual without ${componentId} recorded`);
        onOpenRun(res.run.id);
      } catch (err) {
        notify(err instanceof Error ? err.message : String(err), 'warn');
      } finally {
        setExcludeBusy(false);
        setExcludeId(null);
      }
    },
    [notify, onOpenRun, run.id, run.include_latent],
  );

  const onTabKeyDown = (e: React.KeyboardEvent, index: number) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft' && e.key !== 'Home' && e.key !== 'End') return;
    e.preventDefault();
    let next = index;
    if (e.key === 'ArrowRight') next = (index + 1) % TABS.length;
    if (e.key === 'ArrowLeft') next = (index - 1 + TABS.length) % TABS.length;
    if (e.key === 'Home') next = 0;
    if (e.key === 'End') next = TABS.length - 1;
    const target = TABS[next];
    setTab(target.id);
    tabRefs.current[target.id]?.focus();
  };

  return (
    <div className={cx('studio', `ws-tone-${tone}`, `tone-edge-${tone}`)}>
      <div className="page-shell page-shell--wide studio__shell">
        <div className="ws-topbar studio__topbar">
          <button type="button" className="back-btn" onClick={onReset}>
            <ArrowLeft size={15} /> New discovery
          </button>
          <div className="ws-topbar__meta">
            {fromHistory && <span className="meta-chip">Loaded from record</span>}
            {isCF && (
              <span className="cf-chip">
                <X size={12} /> counterfactual ·{' '}
                {run.excluded_components.length > 0 ? `without ${run.excluded_components.join(', ')}` : 'advertised-only'}
              </span>
            )}
            <span className="meta-chip meta-chip--mono">{run.id}</span>
            <span className="meta-chip">{clockTime(run.created_at)}</span>
          </div>
        </div>

        <header className="ws-request studio__header">
          <div className="ws-request__main">
            <Eyebrow tone="accent">
              <AccentDot tone={run.accent} size={7} /> {run.family} · {run.goal_short_title}
            </Eyebrow>
            <h1>{run.request}</h1>
            <div className="studio__header-badges">
              <ClassificationPill classification={run.classification} />
              {run.evidence_profile && <span className="evidence-chip is-on">{run.evidence_profile.summary}</span>}
              {run.include_latent === false && <span className="evidence-chip is-off">advertised-only</span>}
              {mode === 'beginner' && <span className="studio__plain-note">{classificationBlurb(run.classification)}</span>}
            </div>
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

        <div className="studio-tabs" role="tablist" aria-label="Discovery Studio sections">
          {TABS.map((t, i) => {
            const Icon = t.icon;
            const active = tab === t.id;
            const count =
              t.id === 'candidates' && run.candidates.length > 0
                ? run.candidates.length
                : t.id === 'experiments' && primary
                  ? primary.total
                  : null;
            return (
              <button
                key={t.id}
                ref={(el) => {
                  tabRefs.current[t.id] = el;
                }}
                type="button"
                role="tab"
                id={`studio-tab-${t.id}`}
                aria-selected={active}
                aria-controls={`studio-panel-${t.id}`}
                tabIndex={active ? 0 : -1}
                className={cx('studio-tab', active && 'is-active')}
                onClick={() => setTab(t.id)}
                onKeyDown={(e) => onTabKeyDown(e, i)}
              >
                <Icon size={14} strokeWidth={1.8} />
                <span>{t.label}</span>
                {count !== null && <span className="studio-tab__count">{count}</span>}
              </button>
            );
          })}
        </div>

        <div
          className="studio-panel"
          role="tabpanel"
          id={`studio-panel-${tab}`}
          aria-labelledby={`studio-tab-${tab}`}
          key={`${run.id}-${tab}`}
        >
          {tab === 'overview' && (
            <div className="studio-overview">
              <CertificateCard
                run={run}
                tone={tone}
                onRestore={isCF ? restoreLibrary : undefined}
                onOpenCounterfactual={() => setTab('counterfactual')}
              />
              {restoring && (
                <div className="studio__busy">
                  <Spinner size={14} /> Restoring the full library and executing a fresh verification run…
                </div>
              )}

              {mode === 'beginner' && (
                <div className="studio-why">
                  <div className="studio-why__icon"><Info size={17} /></div>
                  <div>
                    <strong>What does this result mean?</strong>
                    <p>
                      {run.classification === 'latent'
                        ? 'MORI found a working chain of existing tools that does something none of them was advertised to do on its own. It ran the chain on hidden tests, tried to break it, and removed each tool one at a time to check that every piece is necessary.'
                        : run.classification === 'composed'
                          ? 'MORI found a working chain of tools using only their advertised abilities. It passed the tests, but MORI does not claim a hidden or emergent role for this result.'
                          : 'MORI could not find a working chain under these conditions. The rejected attempts and the exact reasons they failed are preserved below — a negative result is still evidence.'}
                    </p>
                  </div>
                </div>
              )}

              {run.evidence_profile && (
                <section className="card studio-block">
                  <div className="card__head">
                    <div>
                      <Eyebrow>Claim ladder</Eyebrow>
                      <h2>What this run does and does not claim</h2>
                    </div>
                    <button type="button" className="text-btn" onClick={() => setTab('evidence')}>
                      Open evidence view <ArrowRight size={12} />
                    </button>
                  </div>
                  <EvidenceLadder profile={run.evidence_profile} compact />
                </section>
              )}

              {run.interpretation ? (
                <section className="card studio-block studio-block--reqmap">
                  <RequirementMap interpretation={run.interpretation} onInspectNode={inspectNode} />
                </section>
              ) : (
                <EmptyState title="No interpretation recorded">
                  <p>This run predates deterministic goal interpretation; the certificate and evidence below are still complete.</p>
                </EmptyState>
              )}

              <div className="studio-overview__cols">
                <section className="card studio-block">
                  <div className="card__head">
                    <div>
                      <Eyebrow>Pipeline</Eyebrow>
                      <h2>Recorded execution stages</h2>
                    </div>
                    <button type="button" className="text-btn" onClick={() => setTab('replay')}>
                      Replay events <PlayCircle size={13} />
                    </button>
                  </div>
                  <StageSection stages={run.stages} logs={run.logs} running={false} accent={run.accent} />
                </section>

                <section className="card studio-block studio-next">
                  <div className="card__head">
                    <div>
                      <Eyebrow>Keep exploring</Eyebrow>
                      <h2>Next questions</h2>
                    </div>
                  </div>
                  <div className="studio-next__list">
                    <button type="button" className="studio-next__item" onClick={() => setTab('candidates')}>
                      <span className="studio-next__icon"><GitBranch size={16} /></span>
                      <span>
                        <strong>Inspect candidate science</strong>
                        <small>Hypothesis, predictions, assumptions, failure modes and the interactive landscape.</small>
                      </span>
                      <ArrowRight size={14} />
                    </button>
                    <button type="button" className="studio-next__item" onClick={() => setTab('counterfactual')}>
                      <span className="studio-next__icon"><SlidersHorizontal size={16} /></span>
                      <span>
                        <strong>Test a counterfactual</strong>
                        <small>Predict from recorded evidence, then re-execute the full pipeline for real.</small>
                      </span>
                      <ArrowRight size={14} />
                    </button>
                    <button type="button" className="studio-next__item" onClick={() => setTab('evidence')}>
                      <span className="studio-next__icon"><FileCheck2 size={16} /></span>
                      <span>
                        <strong>Export and re-verify</strong>
                        <small>Proof certificate in three formats, reproducibility bundle, fresh re-run, research notes.</small>
                      </span>
                      <ArrowRight size={14} />
                    </button>
                    <button type="button" className="studio-next__item" onClick={() => setTab('dna')}>
                      <span className="studio-next__icon"><Dna size={16} /></span>
                      <span>
                        <strong>See this discovery's DNA</strong>
                        <small>Deterministic fingerprint, construction decisions, dependency map.</small>
                      </span>
                      <ArrowRight size={14} />
                    </button>
                  </div>
                  <div className="studio-next__links">
                    {onOpenAtlas && (
                      <button type="button" className="text-btn" onClick={onOpenAtlas}>
                        <LibraryBig size={13} /> Open Discovery Atlas
                      </button>
                    )}
                    <button type="button" className="text-btn" onClick={() => setTab('lineage')}>
                      <Network size={13} /> Structural lineage
                    </button>
                  </div>
                </section>
              </div>

              <div className="scope-note">
                <Info size={14} />
                <p>
                  <strong>Scope of the claim.</strong>{' '}
                  {run.certificate.scope_note ||
                    'Emergence and necessity are certified relative to the declared component library and this goal contract — not as a claim of world-first novelty.'}
                </p>
              </div>
            </div>
          )}

          {tab === 'candidates' && (
            <div className="studio-candidates">
              {run.candidates.length === 0 ? (
                <div className="card studio-empty">
                  <EmptyState title="No candidate architecture was proposed">
                    <p>
                      The planner exhausted the relevant typed operators without binding the goal inputs to all required outputs
                      under these conditions. Try a counterfactual with fewer exclusions or inspect the failed archive.
                    </p>
                  </EmptyState>
                  <div className="studio-empty__actions">
                    <button type="button" className="btn btn--primary btn--sm" onClick={() => setTab('counterfactual')}>
                      <SlidersHorizontal size={13} /> Change the condition
                    </button>
                    <button type="button" className="btn btn--ghost btn--sm" onClick={() => setTab('evidence')}>
                      <ShieldCheck size={13} /> See recorded evidence
                    </button>
                  </div>
                </div>
              ) : (
                <>
                  <section className="card studio-block studio-landscape-card">
                    <div className="card__head">
                      <div>
                        <Eyebrow>Capability landscape</Eyebrow>
                        <h2>Every component considered, and how candidates connect them</h2>
                      </div>
                      <div className="studio-landscape-legend">
                        <span><i className="is-plan" /> selected plan</span>
                        <span><i className="is-verified" /> verified</span>
                        <span><i className="is-rejected" /> rejected only</span>
                        <span><i className="is-latent" /> latent role</span>
                      </div>
                    </div>
                    <RunLandscape run={run} selectedDigest={candidate?.digest ?? null} onSelectCandidate={selectCandidate} onOpenComponent={onOpenComponent} />
                  </section>

                  <div className="studio-cands-grid">
                    <section className="card studio-block studio-cands">
                      <div className="card__head">
                        <div>
                          <Eyebrow>Proposed architectures</Eyebrow>
                          <h2>{run.candidates.length} candidate{run.candidates.length === 1 ? '' : 's'} · ranked after execution</h2>
                        </div>
                        <span className="mono-label">verified first</span>
                      </div>
                      <div className="studio-cands__list">
                        {run.candidates.map((c) => {
                          const active = candidate?.digest === c.digest;
                          return (
                            <button
                              key={c.digest}
                              type="button"
                              className={cx('studio-cand', active && 'is-active', c.verified ? 'is-ok' : 'is-no')}
                              onClick={() => selectCandidate(c.digest)}
                              aria-pressed={active}
                            >
                              <div className="studio-cand__top">
                                <span className="studio-cand__rank">#{c.rank ?? '-'}</span>
                                <span className="studio-cand__label">{c.label}</span>
                                <VerifiedBadge verified={c.verified} />
                              </div>
                              <p className="studio-cand__hyp">
                                {c.science?.hypothesis ? c.science.hypothesis : `${c.node_count}-node plan: ${c.sequence.join(' → ')}`}
                              </p>
                              <div className="cand__bar" aria-hidden>
                                <span className="cand__bar-fill" style={{ width: `${Math.round((c.passed / Math.max(1, c.total)) * 100)}%` }} />
                              </div>
                              <div className="cand__stats">
                                <span><strong>{c.passed}</strong>/{c.total} cases</span>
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
                      {run.surface_closure && run.certificate.classification === 'latent' && (
                        <div className="cand-footnote">
                          <div className="mini-label">Advertised-only alternative</div>
                          {run.surface_closure.evaluated && run.surface_closure.evaluated.length > 0 ? (
                            run.surface_closure.evaluated.map((e) => (
                              <div key={e.digest} className="surface-mini-row">
                                <span className="cand__label">{e.label}</span>
                                <span>{e.passed}/{e.total} cases</span>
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

                    <section className="card studio-block studio-plan" id="studio-plan-graph">
                      <div className="card__head">
                        <div>
                          <Eyebrow>Selected architecture</Eyebrow>
                          <h2>{candidate ? candidate.label : 'No candidate'}</h2>
                        </div>
                        {candidate && (
                          <div className="arch-card__meta">
                            <VerifiedBadge verified={candidate.verified} />
                            {candidate.uses_latent && (
                              <LatentBadge label={`${candidate.latent_ops.length} latent operator${candidate.latent_ops.length === 1 ? '' : 's'}`} />
                            )}
                            <span className="mono-label">{candidate.node_count} nodes</span>
                          </div>
                        )}
                      </div>
                      {candidate ? (
                        <>
                          <p className="arch-card__sequence">
                            <Sequence ops={candidate.sequence} />
                          </p>
                          <PlanGraph candidate={candidate} goal={run.goal} selectedNodeId={selectedNodeId} onSelectNode={setSelectedNodeId} />
                        </>
                      ) : (
                        <EmptyState title="No architecture to show">
                          <p>The search found no type-valid plan over the available operators.</p>
                        </EmptyState>
                      )}
                    </section>
                  </div>

                  {candidate && <CandidateScience candidate={candidate} run={run} onOpenComponent={onOpenComponent} />}
                </>
              )}
            </div>
          )}

          {tab === 'experiments' && (
            <div className="studio-experiments">
              <div className="studio-section-head">
                <div>
                  <Eyebrow>Experiment workspace</Eyebrow>
                  <h2>Test cases, adversarial proof and artifacts</h2>
                  <p>
                    Every candidate was executed in an isolated worker and judged by independent goal oracles on visible, held-out and
                    adversarial suites. Select a candidate to inspect its recorded experiments.
                  </p>
                </div>
                <div className="studio-experiments__settings">
                  <span className="meta-chip">
                    <span className={cx('mono-dot', run.include_latent === false ? 'is-warn' : 'is-ok')} />
                    {run.include_latent === false ? 'latent roles disabled' : 'latent roles enabled'}
                  </span>
                  <span className="meta-chip">{run.excluded_components.length > 0 ? `without ${run.excluded_components.join(', ')}` : 'full library'}</span>
                  <span className="meta-chip">{formatMs(run.timings?.total_ms)} wall</span>
                </div>
              </div>

              {run.candidates.length > 0 && (
                <div className="studio-cand-switch" role="group" aria-label="Candidate shown in experiments">
                  {run.candidates.map((c) => (
                    <button
                      key={c.digest}
                      type="button"
                      className={cx('chip-btn', candidate?.digest === c.digest && 'chip-btn--active')}
                      onClick={() => selectCandidate(c.digest)}
                    >
                      {c.label}
                      <span className="chip-btn__count">{c.passed}/{c.total}</span>
                    </button>
                  ))}
                </div>
              )}
              {excludeBusy && (
                <div className="studio__busy">
                  <Spinner size={14} /> Running a fresh counterfactual without {excludeId} — the full pipeline is executing…
                </div>
              )}
              <ProofView run={run} candidate={candidate} onExclude={runCounterfactualExclusion} excludeBusy={excludeBusy} />
              <div className="studio-experiments__foot">
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => setTab('counterfactual')}>
                  <SlidersHorizontal size={13} /> Open Counterfactual Laboratory
                </button>
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => setTab('evidence')}>
                  <ShieldCheck size={13} /> Open Evidence view
                </button>
              </div>
            </div>
          )}

          {tab === 'evidence' && <EvidencePanel run={run} onOpenRun={onOpenRun} />}

          {tab === 'replay' && <ReplayView runId={run.id} />}

          {tab === 'dna' && <DnaView runId={run.id} />}

          {tab === 'counterfactual' && <CounterfactualLab run={run} onOpenRun={onOpenRun} onRestore={restoreLibrary} />}

          {tab === 'lineage' && <LineageView runId={run.id} onOpenRun={onOpenRun} />}
        </div>

        {onLaunch && (
          <div className="studio__quick-actions">
            <span className="mini-label">Try another goal</span>
            <button type="button" className="text-btn" onClick={() => onLaunch({ goalId: run.goal_id, prompt: run.request, includeLatent: true, exclude: [], autoStart: true, requestLabel: run.request })}>
              <RotateCcw size={13} /> Re-run this goal fresh
            </button>
            <button type="button" className="text-btn" onClick={() => setTab('counterfactual')}>
              <SlidersHorizontal size={13} /> Change a condition
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------------------
   Candidate science panel
   --------------------------------------------------------------------------- */

function MetricBar({ label, passed, total, tone }: { label: string; passed: number; total: number; tone?: string }) {
  const pct = total > 0 ? Math.round((passed / total) * 100) : 0;
  return (
    <div className="sci-suite">
      <div className="sci-suite__head">
        <span>{label}</span>
        <strong>{passed}/{total}</strong>
      </div>
      <div className="sci-suite__bar" aria-hidden>
        <span className={cx(tone)} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function CandidateScience({
  candidate,
  run,
  onOpenComponent,
}: {
  candidate: Candidate;
  run: RunRecord;
  onOpenComponent: (id: string) => void;
}) {
  const { mode } = useUi();
  const sci = candidate.science;
  const [showAllAssumptions, setShowAllAssumptions] = useState(false);
  if (!sci) {
    return (
      <section className="card studio-block">
        <EmptyState title="No candidate science recorded">
          <p>This run was recorded before candidate science profiles were embedded. The plan, cases and evidence remain available.</p>
        </EmptyState>
      </section>
    );
  }
  const assumptions = showAllAssumptions ? sci.required_assumptions : sci.required_assumptions.slice(0, 5);
  const labels =
    mode === 'beginner'
      ? {
          title: 'Candidate science',
          hyp: 'What this candidate claims',
          expected: 'What we expected to happen',
          predicted: 'Predicted before execution',
          actual: 'Observed after execution',
          coverage: 'How thoroughly it was tested',
          assumptions: 'Assumptions it depends on',
          failures: 'What could go wrong',
          limits: 'What this does not prove',
        }
      : {
          title: 'Candidate science',
          hyp: 'Hypothesis',
          expected: 'Expected behaviour',
          predicted: 'Predicted (planner, pre-execution)',
          actual: 'Actual (executed)',
          coverage: 'Test coverage',
          assumptions: 'Required assumptions',
          failures: 'Known failure modes',
          limits: 'Limitations',
        };

  return (
    <section className="card studio-block studio-science" aria-label="Candidate science">
      <div className="card__head">
        <div>
          <Eyebrow>{labels.title}</Eyebrow>
          <h2>{candidate.label} · hypothesis and recorded outcome</h2>
        </div>
        <div className="studio-science__badges">
          <VerifiedBadge verified={candidate.verified} />
          {candidate.uses_latent && <LatentBadge />}
          <span className="mono-label">{shortDigest(candidate.digest, 12)}</span>
        </div>
      </div>

      <div className="sci-grid">
        <div className="sci-main">
          <div className="sci-block sci-block--hyp">
            <span className="mini-label">{labels.hyp}</span>
            <p>{sci.hypothesis}</p>
          </div>
          <div className="sci-block">
            <span className="mini-label">{labels.expected}</span>
            <p>{sci.expected_behavior}</p>
          </div>

          <div className="sci-compare">
            <div className="sci-compare__col">
              <div className="sci-compare__head">
                <span className="mini-label">{labels.predicted}</span>
                <span className="sci-compare__tag is-proposed">proposed</span>
              </div>
              <dl className="sci-kv">
                <div><dt>uses latent</dt><dd>{sci.predicted.uses_latent ? 'yes' : 'no'}</dd></div>
                <div><dt>latent operators</dt><dd>{sci.predicted.latent_ops.length ? sci.predicted.latent_ops.join(', ') : 'none'}</dd></div>
                <div><dt>planner pre-score</dt><dd>{formatMetricValue(sci.predicted.planner_pre_score)}</dd></div>
                <div><dt>estimated cost</dt><dd>{sci.predicted.estimated_cost_units !== undefined ? `${sci.predicted.estimated_cost_units} units` : '—'}</dd></div>
                <div><dt>estimated latency</dt><dd>{sci.predicted.estimated_latency_ms !== undefined ? formatMs(sci.predicted.estimated_latency_ms) : '—'}</dd></div>
              </dl>
              <p className="sci-note">{sci.predicted.expected_outcome}</p>
            </div>
            <div className="sci-compare__col sci-compare__col--actual">
              <div className="sci-compare__head">
                <span className="mini-label">{labels.actual}</span>
                <span className={cx('sci-compare__tag', candidate.verified ? 'is-ok' : 'is-no')}>{candidate.verified ? 'verified' : 'rejected'}</span>
              </div>
              <dl className="sci-kv">
                <div><dt>cases passed</dt><dd><strong>{sci.actual.passed}/{sci.actual.total}</strong> ({Math.round(sci.actual.pass_rate * 100)}%)</dd></div>
                <div><dt>execution wall time</dt><dd>{formatMs(sci.actual.wall_ms)}</dd></div>
                <div><dt>checks passed</dt><dd>{sci.test_coverage.checks_passed}/{sci.test_coverage.checks_total}</dd></div>
                <div><dt>counterexamples</dt><dd>{sci.test_coverage.counterexamples}</dd></div>
                <div><dt>node count</dt><dd>{candidate.node_count} · cost {candidate.cost_units.toFixed(1)}u</dd></div>
              </dl>
              <div className="sci-suites">
                {(['visible', 'holdout', 'adversarial'] as const).map((s) => (
                  <MetricBar
                    key={s}
                    label={s === 'holdout' ? 'Held-out' : s === 'adversarial' ? 'Adversarial' : 'Visible'}
                    passed={sci.actual.suites[s]?.passed ?? 0}
                    total={sci.actual.suites[s]?.total ?? 0}
                    tone={sci.actual.suites[s]?.fully_passed ? 'is-ok' : 'is-no'}
                  />
                ))}
              </div>
              {!candidate.verified && candidate.first_failure?.counterexamples?.[0] && (
                <div className="sci-counterexample">
                  <CircleAlert size={13} />
                  <p>{candidate.first_failure.counterexamples[0]}</p>
                </div>
              )}
            </div>
          </div>

          <div className="sci-block">
            <span className="mini-label">{labels.failures}</span>
            <ul className="sci-list">
              {sci.known_failure_modes.slice(0, 6).map((f, i) => (
                <li key={i}>{f}</li>
              ))}
              {sci.known_failure_modes.length === 0 && <li>No failure modes were declared for these operators.</li>}
            </ul>
          </div>
        </div>

        <aside className="sci-side">
          <div className="sci-block">
            <div className="sci-side__head">
              <span className="mini-label">{labels.assumptions} ({sci.required_assumptions.length})</span>
            </div>
            <ul className="sci-assumptions">
              {assumptions.map((a, i) => (
                <li key={i}>
                  <code>{a.node_id}</code>
                  <div>
                    <span className="sci-assumption__kind">{a.kind}</span>
                    <span>{a.text}</span>
                  </div>
                </li>
              ))}
            </ul>
            {sci.required_assumptions.length > 5 && (
              <button type="button" className="text-btn" onClick={() => setShowAllAssumptions((v) => !v)}>
                {showAllAssumptions ? 'Show fewer' : `Show all ${sci.required_assumptions.length} assumptions`}
              </button>
            )}
          </div>

          <div className="sci-block">
            <span className="mini-label">{labels.limits}</span>
            <ul className="sci-limits">
              {sci.limitations.map((l, i) => (
                <li key={i}>{l}</li>
              ))}
            </ul>
          </div>

          <div className="sci-scope">
            <ShieldCheck size={14} />
            <p>
              Predicted values come from the planner before execution and are stored separately from actual results. Science
              profiles describe this run; they never replace the certificate.
            </p>
          </div>

          <div className="sci-components">
            <span className="mini-label">Components in this plan</span>
            <div className="sci-components__chips">
              {candidate.nodes.map((n) => (
                <button
                  key={n.id}
                  type="button"
                  className={cx('sci-comp-chip', n.is_latent && 'is-latent')}
                  onClick={() => onOpenComponent(n.component_id)}
                  title={`Open ${n.title} in the capability map`}
                >
                  {n.is_latent && <Sparkles size={10} />}
                  {n.title}
                </button>
              ))}
            </div>
          </div>
        </aside>
      </div>
    </section>
  );
}
