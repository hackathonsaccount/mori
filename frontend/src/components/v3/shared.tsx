import type { ReactNode } from 'react';
import { AlertTriangle, Check, ChevronDown, Copy, LoaderCircle, X } from 'lucide-react';
import { useState } from 'react';
import { cx } from '../../lib';

export function V3Header({
  kicker,
  title,
  lede,
  right,
}: {
  kicker: string;
  title: ReactNode;
  lede: ReactNode;
  right?: ReactNode;
}) {
  return (
    <header className="page-head v3-head">
      <div className="page-head__main">
        <div className="eyebrow">{kicker}</div>
        <h1>{title}</h1>
      </div>
      <div className="v3-head__side">
        <p className="page-head__lede">{lede}</p>
        {right}
      </div>
    </header>
  );
}

export function Panel({
  title,
  subtitle,
  actions,
  children,
  className,
  id,
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  id?: string;
}) {
  return (
    <section id={id} className={cx('v3-panel card', className)}>
      {(title || actions) && (
        <div className="v3-panel__head">
          <div>
            {title && <h2 className="v3-panel__title">{title}</h2>}
            {subtitle && <p className="v3-panel__sub">{subtitle}</p>}
          </div>
          {actions && <div className="v3-panel__actions">{actions}</div>}
        </div>
      )}
      <div className="v3-panel__body">{children}</div>
    </section>
  );
}

export function Badge({
  children,
  tone = 'neutral',
  title,
}: {
  children: ReactNode;
  tone?: 'neutral' | 'ok' | 'warn' | 'bad' | 'info' | 'accent';
  title?: string;
}) {
  return (
    <span className={cx('v3-badge', `v3-badge--${tone}`)} title={title}>
      {children}
    </span>
  );
}

export function Loading({ label = 'Working…' }: { label?: string }) {
  return (
    <div className="v3-loading" role="status" aria-live="polite">
      <LoaderCircle size={16} className="spin" aria-hidden /> {label}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="v3-error" role="alert">
      <AlertTriangle size={15} aria-hidden />
      <div>
        <strong>Request failed.</strong> {message}
      </div>
      {onRetry && (
        <button type="button" className="btn btn--ghost btn--sm" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function Notice({ children, tone = 'info' }: { children: ReactNode; tone?: 'info' | 'warn' | 'ok' | 'bad' }) {
  return (
    <div className={cx('v3-notice', `v3-notice--${tone}`)}>
      {tone === 'ok' ? <Check size={15} aria-hidden /> : tone === 'warn' || tone === 'bad' ? <AlertTriangle size={15} aria-hidden /> : null}
      <div>{children}</div>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty-state">
      <div className="empty-state__title">{title}</div>
      {children && <div className="empty-state__body">{children}</div>}
    </div>
  );
}

export function Kv({ items }: { items: { label: string; value: ReactNode }[] }) {
  return (
    <dl className="v3-kv">
      {items.map((item, i) => (
        <div key={i} className="v3-kv__row">
          <dt>{item.label}</dt>
          <dd>{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function CheckRow({ ok, children, muted = false }: { ok: boolean; children: ReactNode; muted?: boolean }) {
  return (
    <div className={cx('v3-check', muted && 'is-muted')}>
      {ok ? (
        <span className="v3-check__mark v3-check__mark--ok">
          <Check size={12} strokeWidth={2.6} />
        </span>
      ) : (
        <span className="v3-check__mark v3-check__mark--no">
          <X size={12} strokeWidth={2.6} />
        </span>
      )}
      <div>{children}</div>
    </div>
  );
}

export function CodeBlock({ value, maxHeight = 360 }: { value: unknown; maxHeight?: number }) {
  const text = typeof value === 'string' ? value : JSON.stringify(value, null, 2);
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1400);
    } catch {
      /* clipboard unavailable */
    }
  };
  return (
    <div className="v3-code">
      <button type="button" className="v3-code__copy" onClick={copy} aria-label="Copy to clipboard">
        {copied ? <Check size={12} /> : <Copy size={12} />} {copied ? 'Copied' : 'Copy'}
      </button>
      <pre style={{ maxHeight }}>{text}</pre>
    </div>
  );
}

export function Fold({
  summary,
  children,
  defaultOpen = false,
}: {
  summary: ReactNode;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className={cx('v3-fold', open && 'is-open')}>
      <button type="button" className="v3-fold__trigger" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        <ChevronDown size={14} className="v3-fold__chev" aria-hidden /> {summary}
      </button>
      {open && <div className="v3-fold__body">{children}</div>}
    </div>
  );
}

export function Bullets({ items, empty = 'None.' }: { items: unknown[] | null | undefined; empty?: string }) {
  const list = (items || []).map((x) => (typeof x === 'string' ? x : JSON.stringify(x)));
  if (!list.length) return <p className="v3-muted">{empty}</p>;
  return (
    <ul className="v3-bullets">
      {list.map((x, i) => (
        <li key={i}>{x}</li>
      ))}
    </ul>
  );
}

export function pct(value: unknown): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(1)}%`;
}

export function num(value: unknown, digits = 0): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '—';
  return value.toFixed(digits);
}

export function ci(value: unknown): string {
  if (!Array.isArray(value) || value.length !== 2) return '—';
  const [lo, hi] = value;
  if (typeof lo !== 'number' || typeof hi !== 'number') return '—';
  return `[${(lo * 100).toFixed(1)}%, ${(hi * 100).toFixed(1)}%]`;
}

export function errText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

export function downloadJSON(filename: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  triggerDownload(filename, blob);
}

export function downloadText(filename: string, text: string, type = 'text/plain') {
  triggerDownload(filename, new Blob([text], { type }));
}

function triggerDownload(filename: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Convert an API error message that may be a JSON detail object into readable text. */
export function parseError(err: unknown): string {
  const raw = errText(err);
  try {
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed === 'object') {
      const code = parsed.code ? `${parsed.code}: ` : '';
      if (parsed.message) return `${code}${parsed.message}`;
    }
  } catch {
    /* not JSON */
  }
  return raw;
}

export function StatusLine({
  ok,
  okLabel,
  badLabel,
  children,
}: {
  ok: boolean;
  okLabel: string;
  badLabel: string;
  children?: ReactNode;
}) {
  return (
    <div className={cx('v3-statusline', ok ? 'is-ok' : 'is-bad')}>
      <Badge tone={ok ? 'ok' : 'bad'}>{ok ? okLabel : badLabel}</Badge>
      {children}
    </div>
  );
}
