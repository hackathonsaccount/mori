export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ');
}

export function formatMs(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  if (v >= 10000) return `${(v / 1000).toFixed(1)} s`;
  if (v >= 1000) return `${(v / 1000).toFixed(2)} s`;
  if (v >= 100) return `${v.toFixed(0)} ms`;
  if (v >= 10) return `${v.toFixed(1)} ms`;
  return `${v.toFixed(2)} ms`;
}

export function formatCompactNumber(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—';
  if (v >= 1_000_000_000) return `${(v / 1_000_000_000).toFixed(1)}B`;
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 1_000) return `${(v / 1_000).toFixed(1)}k`;
  return String(Math.round(v));
}

export function formatBytes(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  if (v >= 1024 ** 3) return `${(v / 1024 ** 3).toFixed(2)} GB`;
  if (v >= 1024 ** 2) return `${(v / 1024 ** 2).toFixed(1)} MB`;
  if (v >= 1024) return `${(v / 1024).toFixed(0)} KB`;
  return `${v} B`;
}

export function shortDigest(d: string | null | undefined, n = 8): string {
  if (!d) return '—';
  const clean = d.replace(/^sha256:/, '');
  return clean.slice(0, n);
}

export function prettyLabel(s: string | null | undefined): string {
  if (!s) return '';
  return s.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export function familyAccent(family: string): string {
  switch (family) {
    case 'Energy':
      return 'lavender';
    case 'Features':
    case 'Signal':
      return 'sage';
    case 'Sensors':
    case 'Stats':
      return 'blue';
    case 'Audit':
    case 'Text':
      return 'clay';
    case 'Optimize':
    case 'Data':
      return 'gold';
    case 'Graph':
      return 'lavender';
    default:
      return 'neutral';
  }
}

export function classificationLabel(c: string | null | undefined): string {
  switch (c) {
    case 'latent':
      return 'Latent capability';
    case 'composed':
      return 'Composed capability';
    case 'no_viable_capability':
      return 'No viable capability';
    default:
      return c || 'Unknown';
  }
}

export function classificationBlurb(c: string | null | undefined): string {
  switch (c) {
    case 'latent':
      return 'Verified plan uses a latent affordance. No advertised-only composition or single component survives; every component is essential.';
    case 'composed':
      return 'Verified plan uses advertised contracts. It is a new composition, but no latent-necessity claim is made.';
    case 'no_viable_capability':
      return 'No candidate plan survived independent validation. Rejections are reported with concrete counterexamples.';
    default:
      return '';
  }
}

export function suiteLabel(s: string): string {
  switch (s) {
    case 'visible':
      return 'Visible';
    case 'holdout':
      return 'Held-out';
    case 'adversarial':
      return 'Adversarial';
    default:
      return s;
  }
}

export function formatMetricValue(v: unknown): string {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'number') {
    if (Number.isInteger(v)) return String(v);
    if (Math.abs(v) >= 1000) return v.toFixed(1);
    return Number(v.toFixed(4)).toString();
  }
  if (typeof v === 'boolean') return v ? 'true' : 'false';
  if (Array.isArray(v)) return v.length > 4 ? `[${v.length} items]` : JSON.stringify(v);
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}

export function relTime(iso: string | null | undefined): string {
  if (!iso) return '';
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return iso;
  const diff = Date.now() - t;
  if (diff < 45_000) return 'just now';
  if (diff < 3_600_000) return `${Math.round(diff / 60_000)} min ago`;
  if (diff < 86_400_000) return `${Math.round(diff / 3_600_000)} h ago`;
  return new Date(t).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

export function clockTime(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export function safeStringify(v: unknown, max = 6000): string {
  let s: string;
  try {
    s = JSON.stringify(v, null, 2);
  } catch {
    s = String(v);
  }
  if (s.length > max) return `${s.slice(0, max)}\n… (${s.length - max} more characters)`;
  return s;
}
