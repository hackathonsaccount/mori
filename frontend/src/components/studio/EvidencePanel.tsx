import { useCallback, useEffect, useState } from 'react';
import {
  ArrowRight,
  Check,
  ClipboardCheck,
  Download,
  ExternalLink,
  FileCode2,
  FileJson,
  FileText,
  Info,
  NotebookPen,
  RefreshCw,
  ShieldCheck,
  Star,
  X,
} from 'lucide-react';
import type { ReproduceResponse, RunAnnotation, RunRecord } from '../../types';
import { certificateUrl, getJSON, postJSON, putJSON } from '../../api';
import { cx, formatMs, prettyLabel, relTime } from '../../lib';
import { useUi } from '../../ui';
import { Eyebrow, Spinner, VerifiedBadge } from '../Bits';
import { CopyButton, JsonBlock } from '../ProofView';
import EvidenceLadder from './EvidenceLadder';

function EvidenceRow({
  ok,
  label,
  value,
  detail,
}: {
  ok: boolean | null;
  label: string;
  value: string;
  detail?: string;
}) {
  return (
    <li className={cx('evidence-row', ok === true && 'is-ok', ok === false && 'is-no')}>
      <span className="evidence-row__mark">
        {ok === true ? <Check size={12} strokeWidth={2.8} /> : ok === false ? <X size={12} strokeWidth={2.8} /> : <span className="dot" />}
      </span>
      <span className="evidence-row__label">{label}</span>
      <span className="evidence-row__value">{value}</span>
      {detail && <span className="evidence-row__detail">{detail}</span>}
    </li>
  );
}

export default function EvidencePanel({
  run,
  onOpenRun,
}: {
  run: RunRecord;
  onOpenRun: (id: string) => void;
}) {
  const { notify, mode } = useUi();
  const [annotation, setAnnotation] = useState<RunAnnotation | null>(null);
  const [starred, setStarred] = useState(false);
  const [note, setNote] = useState('');
  const [tagsInput, setTagsInput] = useState('');
  const [saving, setSaving] = useState(false);
  const [savedFlash, setSavedFlash] = useState(false);
  const [annError, setAnnError] = useState<string | null>(null);
  const [reproducing, setReproducing] = useState(false);
  const [reproduce, setReproduce] = useState<ReproduceResponse | null>(null);
  const [reproduceError, setReproduceError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setAnnotation(null);
    setReproduce(null);
    setReproduceError(null);
    setAnnError(null);
    getJSON<RunAnnotation>(`/api/runs/${encodeURIComponent(run.id)}/annotation`)
      .then((a) => {
        if (!alive) return;
        setAnnotation(a);
        setStarred(!!a.starred);
        setNote(a.note || '');
        setTagsInput((a.tags || []).join(', '));
      })
      .catch(() => {
        /* annotation is optional */
      });
    return () => {
      alive = false;
    };
  }, [run.id]);

  const saveAnnotation = useCallback(
    async (override?: { starred?: boolean; note?: string; tagsInput?: string }) => {
      const nextStarred = override?.starred ?? starred;
      const nextNote = override?.note ?? note;
      const nextTagsRaw = override?.tagsInput ?? tagsInput;
      const tags = nextTagsRaw
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean);
      const tooLong = tags.find((t) => t.length > 40);
      if (tooLong) {
        setAnnError(`Tag “${tooLong.slice(0, 20)}…” is longer than 40 characters.`);
        return;
      }
      setSaving(true);
      setAnnError(null);
      try {
        const saved = await putJSON<RunAnnotation>(`/api/runs/${encodeURIComponent(run.id)}/annotation`, {
          starred: nextStarred,
          note: nextNote.slice(0, 2000),
          tags,
        });
        setAnnotation(saved);
        setStarred(!!saved.starred);
        setNote(saved.note || '');
        setTagsInput((saved.tags || []).join(', '));
        setSavedFlash(true);
        notify('Annotation saved locally');
        window.setTimeout(() => setSavedFlash(false), 1600);
      } catch (err) {
        setAnnError(err instanceof Error ? err.message : String(err));
      } finally {
        setSaving(false);
      }
    },
    [note, notify, run.id, starred, tagsInput],
  );

  const runReproduce = useCallback(async () => {
    setReproducing(true);
    setReproduceError(null);
    try {
      const data = await postJSON<ReproduceResponse>(`/api/runs/${encodeURIComponent(run.id)}/reproduce`, {});
      setReproduce(data);
      notify(data.comparison.identical ? 'Re-verification matched the original' : 'Re-verification found differences', data.comparison.identical ? 'ok' : 'warn');
    } catch (err) {
      setReproduceError(err instanceof Error ? err.message : String(err));
    } finally {
      setReproducing(false);
    }
  }, [notify, run.id]);

  const repro = reproduce?.comparison ?? null;
  const primary = run.candidates[0] ?? null;
  const cert = run.certificate;
  const proof = run.proof;
  const casesPassed = primary?.passed ?? 0;
  const casesTotal = primary?.total ?? 0;
  const checksPassed = cert.checks.filter((c) => c.passed).length;

  return (
    <div className="evidence">
      <div className="evidence__head">
        <div>
          <Eyebrow>Evidence view</Eyebrow>
          <h2>What was actually executed, and what it supports.</h2>
          <p>
            Every row below comes from this recorded run. Proposed plans, executed outcomes and the claims they support are kept
            separate.
          </p>
        </div>
        <div className="evidence__head-badges">
          <span className="meta-chip"><span className="mono-dot is-ok" /> executed</span>
          <span className="meta-chip"><span className="mono-dot is-warn" /> failed</span>
          <span className="meta-chip"><span className="mono-dot is-neutral" /> proposed</span>
        </div>
      </div>

      {run.evidence_profile && (
        <section className="evidence__section card">
          <div className="card__head">
            <div>
              <Eyebrow>Claim level</Eyebrow>
              <h2>Known, composed, emergent, verified</h2>
            </div>
            <span className="mono-label">{run.evidence_profile.classification}</span>
          </div>
          <EvidenceLadder profile={run.evidence_profile} />
        </section>
      )}

      <div className="evidence__grid">
        <section className="card evidence__ledger">
          <div className="card__head">
            <div>
              <Eyebrow>Evidence ledger</Eyebrow>
              <h2>Independent checks on this run</h2>
            </div>
            <VerifiedBadge verified={cert.all_passed} label={cert.all_passed ? 'Certificate passed' : 'Not certified'} />
          </div>
          <ul className="evidence-ledger">
            <EvidenceRow
              ok={proof ? proof.verified : false}
              label="Executed test cases"
              value={primary ? `${casesPassed}/${casesTotal} cases` : 'no candidate plan proposed'}
              detail={primary ? `visible ${primary.suites.visible?.passed ?? 0}/${primary.suites.visible?.total ?? 0} · held-out ${primary.suites.holdout?.passed ?? 0}/${primary.suites.holdout?.total ?? 0} · adversarial ${primary.suites.adversarial?.passed ?? 0}/${primary.suites.adversarial?.total ?? 0}` : undefined}
            />
            <EvidenceRow
              ok={cert.all_passed}
              label="Certificate checks"
              value={`${checksPassed}/${cert.checks.length} passed`}
              detail={cert.all_passed ? 'all recorded necessity and scope checks passed' : 'one or more checks did not pass — see below'}
            />
            <EvidenceRow
              ok={run.singleton ? run.singleton.pass : null}
              label="KNOWN — no single operator solves it"
              value={run.singleton ? `${run.singleton.verified} verified of ${run.singleton.candidates_found} singleton plan(s)` : 'not run'}
              detail={run.singleton ? `${run.singleton.operators_indexed} operators checked` : undefined}
            />
            <EvidenceRow
              ok={run.surface_closure ? run.surface_closure.pass : null}
              label="Advertised-only closure"
              value={run.surface_closure ? (run.surface_closure.include_latent ? `${run.surface_closure.verified}/${run.surface_closure.candidates_evaluated} surface plans verified` : 'latent roles disabled for this run') : 'not run'}
            />
            <EvidenceRow
              ok={run.ablation ? run.ablation.all_essential : null}
              label="Leave-one-out ablation"
              value={run.ablation ? `${run.ablation.essential_components.length}/${run.ablation.components_tested} components essential` : 'not run'}
              detail={run.ablation?.redundant_components.length ? `redundant: ${run.ablation.redundant_components.join(', ')}` : undefined}
            />
            <EvidenceRow
              ok={run.reproducibility ? run.reproducibility.reproducible : null}
              label="Fresh-worker reproducibility"
              value={run.reproducibility ? `${run.reproducibility.cases_compared} case hash map(s) compared` : 'not run'}
              detail={run.reproducibility ? `worker pid ${run.reproducibility.original_worker_pid} → ${run.reproducibility.rerun_worker_pid} · ${run.reproducibility.mismatches.length} mismatch(es)` : undefined}
            />
            <EvidenceRow
              ok={run.validator_audit ? run.validator_audit.all_correct : null}
              label="Validator mutation audit"
              value={run.validator_audit ? `${run.validator_audit.mutants_rejected}/${run.validator_audit.mutants_tested} corrupted outputs rejected` : 'not run'}
              detail={run.validator_audit ? `${run.validator_audit.clean_controls_passed}/${run.validator_audit.clean_controls} clean controls passed` : undefined}
            />
          </ul>
          <div className="evidence__cert-checks">
            <div className="mini-label">Certificate checks in full</div>
            <ul>
              {cert.checks.map((chk) => (
                <li key={chk.name} className={chk.passed ? 'is-ok' : 'is-no'}>
                  <span className="cert-check__mark">
                    {chk.passed ? <Check size={11} strokeWidth={2.8} /> : <X size={11} strokeWidth={2.8} />}
                  </span>
                  <div>
                    <span className="cert-check__name">{prettyLabel(chk.name)}</span>
                    <span className="cert-check__detail">{chk.detail}</span>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <div className="evidence__side">
          <section className="card evidence__exports">
            <div className="card__head">
              <div>
                <Eyebrow>Proof certificate</Eyebrow>
                <h2>Export the evidence</h2>
              </div>
            </div>
            <p className="evidence__export-note">
              Reports include the identifier, goal, architecture, methodology, checks, failures, timings, reproducibility and
              limitations. They are MORI-generated evidence reports, not independent scientific certification.
            </p>
            <div className="export-grid">
              <a className="export-card" href={certificateUrl(run.id, 'json', true)} download={`mori-certificate-${run.id}.json`}>
                <FileJson size={17} />
                <span>
                  <strong>JSON</strong>
                  <small>Structured certificate</small>
                </span>
              </a>
              <a className="export-card" href={certificateUrl(run.id, 'markdown', true)} download={`mori-certificate-${run.id}.md`}>
                <FileText size={17} />
                <span>
                  <strong>Markdown</strong>
                  <small>Readable report</small>
                </span>
              </a>
              <a className="export-card" href={certificateUrl(run.id, 'html')} target="_blank" rel="noreferrer">
                <FileCode2 size={17} />
                <span>
                  <strong>HTML report</strong>
                  <small>Printable, new tab</small>
                </span>
              </a>
              <a className="export-card" href={`/api/runs/${encodeURIComponent(run.id)}/bundle`} download={`mori-bundle-${run.id}.json`}>
                <Download size={17} />
                <span>
                  <strong>Reproducibility bundle</strong>
                  <small>Request, certificate, hashes, replay</small>
                </span>
              </a>
            </div>
            <div className="evidence__cert-meta">
              <span><ShieldCheck size={13} /> {cert.claim ? 'Claim recorded with scope note' : 'No claim recorded'}</span>
              <span className="meta-chip meta-chip--mono">{run.id}</span>
            </div>
          </section>

          <section className="card evidence__reproduce">
            <div className="card__head">
              <div>
                <Eyebrow>Reproducibility</Eyebrow>
                <h2>Re-run and compare</h2>
              </div>
            </div>
            <p className="evidence__export-note">
              Executes the same goal contract and counterfactual settings in a fresh run, then compares classification,
              architecture, case outcomes, output hashes and certificate checks.
            </p>
            <button type="button" className="btn btn--primary btn--full" onClick={runReproduce} disabled={reproducing}>
              {reproducing ? <Spinner size={14} /> : <RefreshCw size={14} />}
              {reproducing ? 'Re-executing in a fresh run…' : reprocessLabel(reproduce)}
            </button>
            {reproduceError && (
              <div className="cflab__error">
                <X size={14} /> {reproduceError}
              </div>
            )}
            {repro && (
              <div className="repro-result">
                <div className={cx('repro-result__verdict', repro.identical ? 'is-ok' : 'is-no')}>
                  {repro.identical ? <Check size={15} strokeWidth={2.6} /> : <X size={15} strokeWidth={2.6} />}
                  <div>
                    <strong>{repro.identical ? 'Identical outcome recorded' : 'Outcome differed'}</strong>
                    <span>{repro.checks.length} comparison checks against fresh run <code>{repro.fresh_run_id}</code></span>
                  </div>
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => onOpenRun(repro.fresh_run_id)}>
                    Open fresh run <ArrowRight size={12} />
                  </button>
                </div>
                <ul className="repro-checks">
                  {repro.checks.map((c) => (
                    <li key={c.name} className={c.passed ? 'is-ok' : 'is-no'}>
                      <span className="cert-check__mark">{c.passed ? <Check size={11} strokeWidth={2.8} /> : <X size={11} strokeWidth={2.8} />}</span>
                      <div>
                        <span className="cert-check__name">{prettyLabel(c.name)}</span>
                        <span className="cert-check__detail">{c.detail}</span>
                      </div>
                    </li>
                  ))}
                </ul>
                <p className="cflab__note">{repro.note}</p>
              </div>
            )}
          </section>

          <section className="card evidence__notes">
            <div className="card__head">
              <div>
                <Eyebrow>Research notes</Eyebrow>
                <h2>Annotate this run</h2>
              </div>
              <button
                type="button"
                className={cx('star-btn', starred && 'is-saved')}
                onClick={() => {
                  const next = !starred;
                  setStarred(next);
                  void saveAnnotation({ starred: next });
                }}
                aria-pressed={starred}
                aria-label={starred ? 'Remove star from run' : 'Star this run'}
              >
                <Star size={16} fill={starred ? 'currentColor' : 'none'} />
              </button>
            </div>
            <label className="field">
              <span className="mini-label">Note</span>
              <textarea
                value={note}
                onChange={(e) => setNote(e.target.value)}
                rows={3}
                maxLength={2000}
                placeholder="Why does this run matter? What should you try next?"
              />
            </label>
            <label className="field">
              <span className="mini-label">Tags (comma separated)</span>
              <input
                type="text"
                value={tagsInput}
                onChange={(e) => setTagsInput(e.target.value)}
                placeholder="e.g. budget, latent, demo"
              />
            </label>
            {annError && (
              <div className="cflab__error">
                <X size={14} /> {annError}
              </div>
            )}
            <div className="evidence__notes-actions">
              <span className="evidence__saved-meta">
                {annotation?.updated_at ? `Last saved ${relTime(annotation.updated_at)}` : 'Not annotated yet'}
                {savedFlash && <span className="saved-flash"><Check size={11} /> saved</span>}
              </span>
              <button type="button" className="btn btn--primary btn--sm" onClick={() => saveAnnotation()} disabled={saving}>
                {saving ? <Spinner size={13} /> : <NotebookPen size={13} />}
                {saving ? 'Saving…' : 'Save annotation'}
              </button>
            </div>
          </section>
        </div>
      </div>

      <section className="card evidence__provenance">
        <div className="card__head">
          <div>
            <Eyebrow>Provenance</Eyebrow>
            <h2>Exact execution record</h2>
          </div>
          <CopyButton text={`${window.location.origin}/#/run/${run.id}`} label="Copy link" />
        </div>
        <div className="prov-grid">
          <div><span className="mini-label">Run id</span><code>{run.id}</code></div>
          <div><span className="mini-label">Created</span><span>{new Date(run.created_at).toLocaleString()}</span></div>
          <div><span className="mini-label">Total wall time</span><span>{formatMs(run.timings?.total_ms)}</span></div>
          <div><span className="mini-label">Search time</span><span>{formatMs(run.timings?.search_ms)}</span></div>
          <div><span className="mini-label">States expanded</span><span>{String(run.search?.states_expanded ?? '—')}</span></div>
          <div><span className="mini-label">Isolation</span><span>{run.sandbox.isolation}</span></div>
          <div><span className="mini-label">Input boundary</span><span>{run.sandbox.input_boundary}</span></div>
          <div><span className="mini-label">Python</span><span>{run.sandbox.python}</span></div>
        </div>
        <details className="prov-details" open={mode === 'researcher'}>
          <summary>Search statistics, sandbox limits and environment</summary>
          <div className="prov-json-grid">
            <div>
              <div className="mini-label">Search</div>
              <JsonBlock value={run.search} />
            </div>
            <div>
              <div className="mini-label">Sandbox</div>
              <JsonBlock value={run.sandbox} />
            </div>
            <div>
              <div className="mini-label">Environment</div>
              <JsonBlock value={run.environment} />
            </div>
          </div>
        </details>
      </section>

      <div className="evidence__footnote">
        <Info size={13} />
        <p>
          MORI is a local discovery and validation engine. A Proof Certificate documents what this instance executed and recorded; it
          is not an independent scientific certification, peer review, or a claim of world-first novelty.
        </p>
      </div>
    </div>
  );
}

function reprocessLabel(result: ReproduceResponse | null): string {
  if (!result) return 'Re-verify in a fresh run';
  return result.comparison.identical ? 'Re-verify again' : 'Run re-verification again';
}
