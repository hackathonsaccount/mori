import { Check, CircleDot, Info } from 'lucide-react';
import type { EvidenceProfile } from '../../types';
import { cx } from '../../lib';

export default function EvidenceLadder({ profile, compact = false }: { profile: EvidenceProfile; compact?: boolean }) {
  return (
    <div className={cx('evidence-ladder', compact && 'evidence-ladder--compact')}>
      <div className="evidence-ladder__head">
        <div>
          <span className="mini-label">Evidence profile</span>
          <strong className="evidence-ladder__summary">{profile.summary}</strong>
        </div>
        {!compact && <span className="evidence-ladder__note">These are separate claims, not a ladder.</span>}
      </div>
      <div className="evidence-ladder__levels">
        {profile.levels.map((level) => (
          <div key={level.id} className={cx('evidence-level', level.active ? 'is-active' : 'is-inactive')}>
            <div className="evidence-level__top">
              <span className={cx('evidence-level__mark', level.active ? 'is-on' : 'is-off')}>
                {level.active ? <Check size={11} strokeWidth={3} /> : <CircleDot size={11} strokeWidth={2} />}
              </span>
              <strong>{level.label}</strong>
              <span className="evidence-level__state">{level.active ? 'active' : 'not claimed'}</span>
            </div>
            <p className="evidence-level__definition">{level.definition}</p>
            <p className="evidence-level__evidence">{level.evidence}</p>
          </div>
        ))}
      </div>
      {compact ? (
        <details className="evidence-ladder__details">
          <summary><Info size={12} /> What these labels mean</summary>
          <p>{profile.note}</p>
          <ul>
            {profile.levels.map((l) => (
              <li key={l.id}>
                <strong>{l.label}</strong> — {l.definition}
              </li>
            ))}
          </ul>
        </details>
      ) : (
        <p className="evidence-ladder__footnote"><Info size={12} /> {profile.note}</p>
      )}
    </div>
  );
}
