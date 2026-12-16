import type { ReactNode } from 'react';
import { Check, ChevronDown, X, Minus, LoaderCircle, Sparkles, CircleDot } from 'lucide-react';
import { cx, classificationLabel, familyAccent } from '../lib';

export function Eyebrow({ children, tone = 'muted' }: { children: ReactNode; tone?: 'muted' | 'accent' | 'light' }) {
  return <div className={cx('eyebrow', tone === 'accent' && 'eyebrow--accent', tone === 'light' && 'eyebrow--light')}>{children}</div>;
}

export function SectionHeading({
  kicker,
  title,
  lede,
  right,
}: {
  kicker?: string;
  title: ReactNode;
  lede?: ReactNode;
  right?: ReactNode;
}) {
  return (
    <div className="section-heading">
      <div className="section-heading__text">
        {kicker && <Eyebrow>{kicker}</Eyebrow>}
        <h2>{title}</h2>
        {lede && <p className="section-heading__lede">{lede}</p>}
      </div>
      {right && <div className="section-heading__right">{right}</div>}
    </div>
  );
}

export function AccentDot({ tone, size = 8 }: { tone: string; size?: number }) {
  return <span className={cx('accent-dot', `tone-${tone}`)} style={{ width: size, height: size }} aria-hidden />;
}

export function FamilyPill({ family, subtle = false }: { family: string; subtle?: boolean }) {
  const tone = familyAccent(family);
  return (
    <span className={cx('family-pill', `tone-bg-${tone}`, subtle && 'family-pill--subtle')}>
      <AccentDot tone={tone} size={6} />
      {family}
    </span>
  );
}

export function TypeChip({ type, tone = 'neutral', small = false }: { type: string; tone?: string; small?: boolean }) {
  return <code className={cx('type-chip', `type-chip--${tone}`, small && 'type-chip--sm')}>{type}</code>;
}

export function LatentBadge({ label = 'Latent', icon = true }: { label?: string; icon?: boolean }) {
  return (
    <span className="latent-badge">
      {icon && <Sparkles size={11} strokeWidth={1.8} />}
      {label}
    </span>
  );
}

export function VerifiedBadge({ verified, label }: { verified: boolean; label?: string }) {
  return (
    <span className={cx('verified-badge', verified ? 'verified-badge--ok' : 'verified-badge--no')}>
      {verified ? <Check size={12} strokeWidth={2.4} /> : <X size={12} strokeWidth={2.4} />}
      {label ?? (verified ? 'Verified' : 'Rejected')}
    </span>
  );
}

export function ClassificationPill({ classification, large = false }: { classification: string | null | undefined; large?: boolean }) {
  const tone =
    classification === 'latent'
      ? 'lavender'
      : classification === 'composed'
        ? 'sage'
        : classification === 'no_viable_capability'
          ? 'clay'
          : 'neutral';
  return (
    <span className={cx('class-pill', `class-pill--${tone}`, large && 'class-pill--lg')}>
      {classification === 'latent' ? (
        <Sparkles size={large ? 15 : 13} strokeWidth={1.8} />
      ) : classification === 'no_viable_capability' ? (
        <X size={large ? 15 : 13} strokeWidth={2} />
      ) : (
        <CircleDot size={large ? 15 : 13} strokeWidth={1.8} />
      )}
      {classificationLabel(classification)}
    </span>
  );
}

export function CheckMark({ ok, size = 14, muted = false }: { ok: boolean; size?: number; muted?: boolean }) {
  if (muted) return <Minus size={size} strokeWidth={2} className="icon-muted" />;
  return ok ? (
    <span className="checkmark checkmark--ok">
      <Check size={size} strokeWidth={2.6} />
    </span>
  ) : (
    <span className="checkmark checkmark--no">
      <X size={size} strokeWidth={2.6} />
    </span>
  );
}

export function Spinner({ size = 14 }: { size?: number }) {
  return <LoaderCircle size={size} className="spin" strokeWidth={2} aria-hidden />;
}

export function Disclosure({
  open,
  onToggle,
  children,
  className,
  summary,
}: {
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
  className?: string;
  summary: ReactNode;
}) {
  return (
    <div className={cx('disclosure', open && 'disclosure--open', className)}>
      <button type="button" className="disclosure__trigger" onClick={onToggle} aria-expanded={open}>
        <ChevronDown size={14} strokeWidth={2} className="disclosure__chev" />
        <span className="disclosure__summary">{summary}</span>
      </button>
      {open && <div className="disclosure__body">{children}</div>}
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty-state">
      <div className="empty-state__title">{title}</div>
      {children && <div className="empty-state__body">{children}</div>}
    </div>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="kbd">{children}</kbd>;
}

export function MonoLabel({ children, tone }: { children: ReactNode; tone?: string }) {
  return <span className={cx('mono-label', tone && `mono-label--${tone}`)}>{children}</span>;
}
