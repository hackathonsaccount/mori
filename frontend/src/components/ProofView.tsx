import { useEffect, useMemo, useState } from 'react';
import {
  Check,
  ChevronDown,
  Clipboard,
  ClipboardCheck,
  FlaskConical,
  GitBranch,
  Layers,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  TestTube2,
  X,
} from 'lucide-react';
import type { Candidate, CaseDetail, RunRecord } from '../types';
import {
  cx,
  formatMetricValue,
  formatMs,
  prettyLabel,
  safeStringify,
  shortDigest,
  suiteLabel,
} from '../lib';
import { CheckMark, EmptyState } from './Bits';

type TabId = 'cases' | 'adversary' | 'artifacts';

const SUITE_ORDER = ['visible', 'holdout', 'adversarial'];

export function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  useEffect(() => {
    if (!done) return;
    const t = window.setTimeout(() => setDone(false), 1600);
    return () => window.clearTimeout(t);
  }, [done]);
  return (
    <button
      type="button"
      className="copy-btn"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setDone(true);
        } catch {
          /* clipboard unavailable */
        }
      }}
    >
      {done ? <ClipboardCheck size={13} /> : <Clipboard size={13} />}
      {done ? 'Copied' : label}
    </button>
  );
}

export function JsonBlock({ value, className }: { value: unknown; className?: string }) {
  return <pre className={cx('json-block', className)}>{safeStringify(value, 14000)}</pre>;
}

function SuiteTag({ suite }: { suite: string }) {
  return <span className={cx('suite-tag', `suite-tag--${suite}`)}>{suiteLabel(suite)}</span>;
}

function CaseRow({
  c,
  open,
  onToggle,
}: {
  c: CaseDetail;
  open: boolean;
  onToggle: () => void;
}) {
  const metricKeys = Object.keys(c.metrics || {});
  const checkCount = c.checks.filter((x) => x.passed).length;
  return (
    <div className={cx('case-row', c.passed ? 'case-row--pass' : 'case-row--fail', open && 'case-row--open')}>
      <button type="button" className="case-row__head" onClick={onToggle} aria-expanded={open}>
        <span className="case-row__mark">
          {c.passed ? (
            <span className="checkmark checkmark--ok">
              <Check size={12} strokeWidth={2.8} />
            </span>
          ) : (
            <span className="checkmark checkmark--no">
              <X size={12} strokeWidth={2.8} />
            </span>
          )}
        </span>
        <span className="case-row__id">{c.case_id}</span>
        <span className="case-row__title">{c.title}</span>
        <SuiteTag suite={c.suite} />
        <span className="case-row__checks">
          {checkCount}/{c.checks.length} checks
        </span>
        <ChevronDown size={15} className={cx('case-row__chev', open && 'case-row__chev--open')} />
      </button>
      {open && (
        <div className="case-row__body">
          {c.counterexamples.length > 0 && (
            <div className="counterexample-box">
              <div className="counterexample-box__title">Counterexample</div>
              {c.counterexamples.map((ce, i) => (
                <p key={i}>{ce}</p>
              ))}
            </div>
          )}
          {c.checks.length > 0 && (
            <ul className="check-list">
              {c.checks.map((chk, i) => (
                <li key={`${chk.name}-${i}`} className={cx('check-list__item', !chk.passed && 'check-list__item--fail')}>
                  <CheckMark ok={chk.passed} size={12} />
                  <div className="check-list__text">
                    <span className="check-list__name">{chk.name}</span>
                    <span className="check-list__detail">{chk.detail}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
          {metricKeys.length > 0 && (
            <div className="metric-grid">
              {metricKeys.map((k) => (
                <div key={k} className="metric-cell">
                  <span className="metric-cell__key">{k}</span>
                  <span className="metric-cell__val">{formatMetricValue(c.metrics[k])}</span>
                </div>
              ))}
            </div>
          )}
          {c.context && (
            <details className="context-details">
              <summary>Visible scenario context (public example)</summary>
              <JsonBlock value={c.context} />
            </details>
          )}
          {!c.context && c.suite !== 'visible' && (
            <p className="hidden-note">
              {c.note || 'Held-out scenario: inputs and expected values are not exposed. Only pass/fail and aggregated metrics leave the worker.'}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function AdversaryPanel({
  run,
  onExclude,
  excludeBusy,
}: {
  run: RunRecord;
  onExclude: (id: string) => void;
  excludeBusy: boolean;
}) {
  const sing = run.singleton;
  const surf = run.surface_closure;
  const repro = run.reproducibility;
  const audit = run.validator_audit;
  const abl = run.ablation;
  const [openAudit, setOpenAudit] = useState(false);
  const [openHashes, setOpenHashes] = useState(false);

  if (!sing && !surf && !repro && !audit && !abl) {
    return (
      <EmptyState title="No verified plan to certify">
        <p>
          The adversary checks — singleton exclusion, advertised-only closure, fresh-worker reproducibility, validator mutation
          audit and leave-one-out ablation — only run on a candidate that survives validation. No candidate did in this run, so
          there is nothing to certify.
        </p>
      </EmptyState>
    );
  }

  const checks = [
    {
      key: 'singleton',
      icon: <Layers size={17} strokeWidth={1.7} />,
      title: 'No single component solves it',
      pass: Boolean(sing?.pass),
      available: Boolean(sing),
      detail: sing
        ? `${sing.candidates_found} single-operator plan${sing.candidates_found === 1 ? '' : 's'} bind the raw inputs to the goal outputs (${sing.operators_indexed} operators indexed).`
        : '',
      line: sing ? 'A capability must require a composition, not one advertised tool.' : '',
      extra: sing && sing.verified_sequences.length > 0 ? (
        <div className="adv-extra">
          <span className="mini-label">Verified singletons</span>
          {sing.verified_sequences.map((seq, i) => (
            <code key={i} className="code-line">
              {seq.join(' → ')}
            </code>
          ))}
        </div>
      ) : null,
    },
    {
      key: 'surface',
      icon: <GitBranch size={17} strokeWidth={1.7} />,
      title: 'Advertised-only compositions fail',
      pass: Boolean(surf?.pass),
      available: Boolean(surf),
      detail: surf
        ? surf.candidates_found === 0
          ? 'Searching only advertised surface contracts produces no type-valid plan.'
          : `The surface-only planner proposed ${surf.candidates_found} candidate${surf.candidates_found === 1 ? '' : 's'}; ${surf.verified}/${surf.candidates_evaluated} verified.`
        : '',
      line: surf ? 'Latent roles are disabled; the same isolated executor and validators judge every surface candidate.' : '',
      extra:
        surf && surf.evaluated && surf.evaluated.length > 0 ? (
          <div className="adv-extra">
            {surf.evaluated.map((e) => (
              <div key={e.digest} className="surface-cand">
                <div className="surface-cand__head">
                  <span className="mono-label">{e.label}</span>
                  <span className="surface-cand__score">
                    {e.passed}/{e.total} cases
                  </span>
                </div>
                <div className="seq-inline">
                  {e.sequence.map((s, i) => (
                    <span key={i}>
                      {i > 0 && <span className="seq-arrow">→</span>}
                      <code>{s}</code>
                    </span>
                  ))}
                </div>
                {e.first_failure && e.first_failure.counterexamples?.[0] && (
                  <p className="adv-counter">{e.first_failure.counterexamples[0]}</p>
                )}
              </div>
            ))}
          </div>
        ) : null,
    },
    {
      key: 'repro',
      icon: <RefreshCw size={17} strokeWidth={1.7} />,
      title: 'Reproduces in a fresh worker',
      pass: Boolean(repro?.reproducible),
      available: Boolean(repro),
      detail: repro
        ? `Identical output hashes on ${repro.cases_compared} cases in two independent worker processes (PID ${repro.original_worker_pid} → ${repro.rerun_worker_pid}), ${formatMs(repro.wall_ms)}.`
        : '',
      line: repro ? 'Plans are deterministic declarative DAGs; hidden cases are re-executed from scratch, not replayed from cache.' : '',
      extra: repro ? (
        <div className="adv-extra">
          <button type="button" className="text-btn" onClick={() => setOpenHashes((v) => !v)}>
            {openHashes ? 'Hide case hashes' : `Show ${repro.case_hashes.length} case hashes`}
          </button>
          {openHashes && (
            <div className="hash-table">
              {repro.case_hashes.map((h) => (
                <div key={h.case_id} className="hash-row">
                  <span className="hash-row__case">{h.case_id}</span>
                  <span className="hash-row__suite">{suiteLabel(h.suite)}</span>
                  <code>{shortDigest(Object.values(h.first)[0], 12)}</code>
                  <span className="hash-row__eq">=</span>
                  <code>{shortDigest(Object.values(h.rerun)[0], 12)}</code>
                  {h.identical ? <Check size={12} /> : <X size={12} />}
                </div>
              ))}
            </div>
          )}
        </div>
      ) : null,
    },
    {
      key: 'audit',
      icon: <TestTube2 size={17} strokeWidth={1.7} />,
      title: 'Validator catches corrupted outputs',
      pass: Boolean(audit?.all_correct),
      available: Boolean(audit),
      detail: audit
        ? `${audit.mutants_rejected}/${audit.mutants_tested} deliberately mutated outputs rejected; ${audit.clean_controls_passed}/${audit.clean_controls} clean controls accepted (detection ${Math.round((audit.detection_rate || 0) * 100)}%).`
        : '',
      line: audit ? 'If the validator accepted a broken answer, honest-looking pass rates would mean nothing. It is tested against real corruptions.' : '',
      extra: audit ? (
        <div className="adv-extra">
          <button type="button" className="text-btn" onClick={() => setOpenAudit((v) => !v)}>
            {openAudit ? 'Hide mutation records' : `Show ${audit.mutants_tested} mutation records`}
          </button>
          {openAudit && (
            <div className="audit-records">
              {audit.records.map((rec) => (
                <div key={`${rec.case_id}-${rec.suite}`} className="audit-record">
                  <div className="audit-record__head">
                    <span className="mono-label">{rec.case_id}</span>
                    <SuiteTag suite={rec.suite} />
                  </div>
                  {rec.mutants.map((m, i) => (
                    <div key={i} className="mutant-row">
                      <CheckMark ok={m.agreement} size={12} />
                      <span className="mutant-row__name">{m.name}</span>
                      <span className="mutant-row__expect">
                        expected {m.expected_pass ? 'accept' : 'reject'} · got {m.actual_pass ? 'accept' : 'reject'}
                      </span>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          )}
        </div>
      ) : null,
    },
  ];

  return (
    <div className="adversary">
      <div className="adv-grid">
        {checks.map((c) => (
          <div key={c.key} className={cx('adv-card', !c.available && 'adv-card--na', c.available && !c.pass && 'adv-card--fail')}>
            <div className="adv-card__top">
              <span className="adv-card__icon">{c.icon}</span>
              <span className="adv-card__title">{c.title}</span>
              {c.available ? (
                c.pass ? (
                  <span className="adv-card__verdict adv-card__verdict--ok">
                    <Check size={12} strokeWidth={2.6} /> pass
                  </span>
                ) : (
                  <span className="adv-card__verdict adv-card__verdict--no">
                    <X size={12} strokeWidth={2.6} /> fail
                  </span>
                )
              ) : (
                <span className="adv-card__verdict">not run</span>
              )}
            </div>
            {c.available && (
              <>
                <p className="adv-card__detail">{c.detail}</p>
                <p className="adv-card__line">{c.line}</p>
                {c.extra}
              </>
            )}
          </div>
        ))}
      </div>

      {abl && (
        <div className="ablation">
          <div className="ablation__head">
            <div>
              <div className="mini-label">
                <FlaskConical size={12} /> Leave-one-out ablation
              </div>
              <h3 className="ablation__title">
                {abl.all_essential
                  ? `Every one of the ${abl.components_tested} components is essential`
                  : `${abl.essential_components.length} of ${abl.components_tested} components are essential`}
              </h3>
              <p className="ablation__lede">
                Remove each component from the library and re-run the full discovery search. If a verified replacement plan exists
                without it, the component is redundant. Press <em>Remove &amp; re-run</em> to run that counterfactual in the live
                workspace.
              </p>
            </div>
          </div>
          <div className="ablation__list">
            {abl.tests.map((t) => (
              <div key={t.component_id} className={cx('ablation-row', t.essential ? 'ablation-row--essential' : 'ablation-row--redundant')}>
                <div className="ablation-row__main">
                  <div className="ablation-row__name">
                    <code>{t.component_id}</code>
                    {t.used_as === 'latent' ? (
                      <span className="latent-mini">
                        <Sparkles size={10} /> latent
                      </span>
                    ) : (
                      <span className="surface-mini">surface</span>
                    )}
                  </div>
                  <div className="ablation-row__outcome">{t.outcome}</div>
                </div>
                <div className="ablation-row__side">
                  <span className={cx('ablation-verdict', t.essential ? 'ablation-verdict--essential' : 'ablation-verdict--redundant')}>
                    {t.essential ? 'essential' : 'redundant'}
                  </span>
                  <button
                    type="button"
                    className="remove-btn"
                    disabled={excludeBusy}
                    onClick={() => onExclude(t.component_id)}
                    title={`Re-run discovery with ${t.component_id} removed`}
                  >
                    Remove &amp; re-run
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export default function ProofView({
  run,
  candidate,
  onExclude,
  excludeBusy,
}: {
  run: RunRecord;
  candidate: Candidate | null;
  onExclude: (id: string) => void;
  excludeBusy: boolean;
}) {
  const [tab, setTab] = useState<TabId>('cases');
  const [suite, setSuite] = useState<string>('all');
  const [open, setOpen] = useState<Set<string>>(new Set());

  useEffect(() => {
    setTab('cases');
    setSuite('all');
  }, [run.id]);

  useEffect(() => {
    const failing = candidate?.cases.find((c) => !c.passed);
    setOpen(new Set(failing ? [failing.case_id] : []));
  }, [candidate?.digest]);

  const cases = candidate?.cases ?? [];
  const suitesPresent = useMemo(() => {
    const present = SUITE_ORDER.filter((s) => cases.some((c) => c.suite === s));
    return ['all', ...present];
  }, [cases]);
  const filtered = suite === 'all' ? cases : cases.filter((c) => c.suite === suite);

  const toggle = (id: string) => {
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const assumptions = candidate?.assumptions ?? [];

  return (
    <section className="proof card" aria-label="Proof and validation">
      <div className="proof__tabs" role="tablist" aria-label="Proof views">
        {(
          [
            ['cases', `Test cases`, <ShieldCheck size={15} key="i" />],
            ['adversary', 'Adversary', <FlaskConical size={15} key="i" />],
            ['artifacts', 'Artifacts', <Layers size={15} key="i" />],
          ] as [TabId, string, React.ReactNode][]
        ).map(([id, label, icon]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            className={cx('proof__tab', tab === id && 'proof__tab--active')}
            onClick={() => setTab(id)}
          >
            {icon}
            {label}
            {id === 'cases' && candidate && (
              <span className={cx('proof__tab-count', candidate.passed === candidate.total ? 'is-ok' : 'is-no')}>
                {candidate.passed}/{candidate.total}
              </span>
            )}
          </button>
        ))}
      </div>

      {!candidate ? (
        <EmptyState title="No candidate plan was proposed">
          <p>Search exhausted the relevant typed operators without finding a plan that binds the inputs to all required outputs.</p>
        </EmptyState>
      ) : tab === 'cases' ? (
        <div className="proof__panel">
          <div className="proof__toolbar">
            <div className="seg">
              {suitesPresent.map((s) => {
                const subset = s === 'all' ? cases : cases.filter((c) => c.suite === s);
                const passed = subset.filter((c) => c.passed).length;
                return (
                  <button
                    key={s}
                    type="button"
                    className={cx('seg__btn', suite === s && 'seg__btn--active')}
                    onClick={() => setSuite(s)}
                  >
                    {s === 'all' ? 'All suites' : suiteLabel(s)}
                    <span className={cx('seg__count', passed === subset.length ? 'is-ok' : 'is-no')}>
                      {passed}/{subset.length}
                    </span>
                  </button>
                );
              })}
            </div>
            <div className="proof__toolbar-right">
              <span className="mono-label">
                {candidate.label} · {candidate.node_count} operators · {shortDigest(candidate.digest)}
              </span>
              <button
                type="button"
                className="text-btn"
                onClick={() =>
                  setOpen((prev) => (prev.size === filtered.length ? new Set() : new Set(filtered.map((c) => c.case_id))))
                }
              >
                {open.size === filtered.length ? 'Collapse all' : 'Expand all'}
              </button>
            </div>
          </div>
          <div className="case-list">
            {filtered.map((c) => (
              <CaseRow key={c.case_id} c={c} open={open.has(c.case_id)} onToggle={() => toggle(c.case_id)} />
            ))}
          </div>
          <p className="proof__footnote">
            Independent validators check every candidate. Hidden inputs and expected values stay outside this view; only verdicts,
            aggregate metrics and counterexamples are reported.
          </p>
        </div>
      ) : tab === 'adversary' ? (
        <div className="proof__panel">
          <AdversaryPanel run={run} onExclude={onExclude} excludeBusy={excludeBusy} />
        </div>
      ) : (
        <div className="proof__panel artifacts">
          {run.artifact_preview ? (
            <div className="artifact-block">
              <div className="artifact-block__head">
                <div>
                  <div className="mini-label">Verified output · {run.artifact_preview.case_id}</div>
                  <h3>{run.artifact_preview.title}</h3>
                </div>
                <CopyButton text={safeStringify(run.artifact_preview.outputs, 100000)} label="Copy JSON" />
              </div>
              <JsonBlock value={run.artifact_preview.outputs} />
            </div>
          ) : (
            <EmptyState title="No verified artifact">
              <p>No candidate survived validation in this run, so there is no certified output to preview. Rejected candidates and their counterexamples are shown under Test cases.</p>
            </EmptyState>
          )}

          {candidate && (
            <div className="artifact-cols">
              <div className="artifact-block">
                <div className="artifact-block__head">
                  <div>
                    <div className="mini-label">Declarative plan</div>
                    <h3>{candidate.label} · {candidate.nodes.length} nodes</h3>
                  </div>
                  <CopyButton text={safeStringify(candidate.plan, 100000)} label="Copy plan" />
                </div>
                <JsonBlock value={candidate.plan} />
              </div>
              <div className="artifact-side">
                <div className="artifact-meta">
                  <div className="mini-label">Execution sandbox</div>
                  <ul className="kv-list">
                    <li>
                      <span>Isolation</span>
                      <strong>{run.sandbox.isolation}</strong>
                    </li>
                    <li>
                      <span>Input boundary</span>
                      <strong>{run.sandbox.input_boundary}</strong>
                    </li>
                    <li>
                      <span>Guards</span>
                      <strong>{run.sandbox.guards.join(' · ')}</strong>
                    </li>
                    <li>
                      <span>Wall-clock limit</span>
                      <strong>{String(run.sandbox.limits?.wall_clock_timeout_s ?? '—')} s</strong>
                    </li>
                    <li>
                      <span>Peak worker RSS</span>
                      <strong>{candidate.worker_peak_rss_bytes ? `${(candidate.worker_peak_rss_bytes / (1024 * 1024)).toFixed(1)} MB` : '—'}</strong>
                    </li>
                  </ul>
                </div>
                {assumptions.length > 0 && (
                  <details className="assumptions">
                    <summary>
                      Declared assumptions &amp; constraints <span className="count-badge">{assumptions.length}</span>
                    </summary>
                    <ul className="assumption-list">
                      {assumptions.map((a, i) => (
                        <li key={i}>
                          <span className={cx('assumption-kind', `assumption-kind--${a.kind.replace(/\s+/g, '-')}`)}>
                            {prettyLabel(a.kind)}
                          </span>
                          <span className="assumption-text">{a.text}</span>
                          <code className="assumption-node">{a.node_id}</code>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
