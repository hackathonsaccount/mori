import { useState } from 'react';
import { Check, RotateCcw, Sparkles, X } from 'lucide-react';
import type { RunRecord } from '../../types';
import { cx, shortDigest } from '../../lib';
import { Eyebrow, LatentBadge } from '../Bits';

export function Sequence({ ops, small = false }: { ops: string[]; small?: boolean }) {
  return (
    <div className={cx('seq-inline', small && 'seq-inline--sm')}>
      {ops.map((op, i) => (
        <span key={`${op}-${i}`}>
          {i > 0 && <span className="seq-arrow">→</span>}
          <code className={op.includes('#') ? 'is-latent' : undefined}>{op}</code>
        </span>
      ))}
    </div>
  );
}

export default function CertificateCard({
  run,
  tone,
  onRestore,
  onOpenCounterfactual,
}: {
  run: RunRecord;
  tone: string;
  onRestore?: () => void;
  onOpenCounterfactual?: () => void;
}) {
  const cert = run.certificate;
  const isNoViable = run.classification === 'no_viable_capability';
  const isCF = run.mode === 'counterfactual';
  const [showAllChecks, setShowAllChecks] = useState(false);
  const evidenceSummary = run.evidence_profile?.summary || (cert.all_passed ? (run.classification === 'latent' ? 'EMERGENT · VERIFIED' : 'COMPOSED · VERIFIED') : 'NOT VERIFIED');

  return (
    <section className={cx('cert', `cert--${tone}`, `tone-edge-${tone}`)} aria-label="Necessity certificate">
      <div className="cert__badge">
        {run.classification === 'latent' ? (
          <Sparkles size={18} strokeWidth={1.7} />
        ) : run.classification === 'composed' ? (
          <Check size={18} strokeWidth={2} />
        ) : (
          <X size={18} strokeWidth={2} />
        )}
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
        <div className="cert__levels">
          <span className={cx('evidence-chip', cert.all_passed ? 'is-on' : 'is-off')}>{evidenceSummary}</span>
          {run.include_latent === false && <span className="evidence-chip is-off">advertised-only search</span>}
          {isCF && run.excluded_components.length > 0 && (
            <span className="evidence-chip is-off">without {run.excluded_components.join(', ')}</span>
          )}
        </div>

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
                {run.include_latent === false && run.excluded_components.length === 0 && <code className="exclude-chip">latent roles disabled</code>}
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
                    {c.failures && c.failures[0] && (
                      <p className="cf-rejected__msg">{c.failures[0].counterexamples?.[0] || c.failures[0].failed_checks?.join(', ')}</p>
                    )}
                  </div>
                ))}
              </div>
            )}
            <div className="cert__cf-actions">
              {onRestore && (
                <button type="button" className="btn btn--primary btn--sm" onClick={onRestore}>
                  <RotateCcw size={14} /> Restore full library &amp; re-run
                </button>
              )}
              {onOpenCounterfactual && (
                <button type="button" className="btn btn--ghost btn--sm" onClick={onOpenCounterfactual}>
                  Try another counterfactual
                </button>
              )}
              <span className="cert__cf-note">A clear negative is a result. The removed condition was necessary for this capability.</span>
            </div>
          </div>
        )}

        {!isNoViable && cert.verified_plan && (
          <div className="cert__verified">
            <div className="cert__sig">
              <span className="mini-label">Verified plan · {cert.verified_plan.node_count} operators</span>
              <Sequence ops={cert.verified_plan.sequence} />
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
        <p className="cert__scope-line">
          Scope: certified relative to the declared {String(run.environment?.components ?? 53)}-component library and this goal contract.
        </p>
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
                <span className="cert-check__name">{prettyCheckName(chk.name)}</span>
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

export function prettyCheckName(name: string): string {
  return name.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}
