import { Compass, Network, BarChart3, BookOpen } from 'lucide-react';
import type { Health } from '../types';
import { cx } from '../lib';

export type ViewId = 'discover' | 'map' | 'benchmark' | 'method';

const TABS: { id: ViewId; label: string; icon: typeof Compass }[] = [
  { id: 'discover', label: 'Discover', icon: Compass },
  { id: 'map', label: 'Capability Map', icon: Network },
  { id: 'benchmark', label: 'Benchmark', icon: BarChart3 },
  { id: 'method', label: 'Method', icon: BookOpen },
];

export default function Nav({
  view,
  onNavigate,
  health,
}: {
  view: ViewId;
  onNavigate: (view: ViewId) => void;
  health: Health | null;
}) {
  return (
    <header className="topbar">
      <div className="topbar__inner">
        <button type="button" className="brand" onClick={() => onNavigate('discover')} aria-label="MORI home">
          <span className="brand__mark" aria-hidden>
            <svg viewBox="0 0 28 28" width="26" height="26" fill="none">
              <rect x="3.5" y="3.5" width="14" height="14" rx="4.5" stroke="currentColor" strokeWidth="1.6" />
              <rect x="10.5" y="10.5" width="14" height="14" rx="4.5" stroke="var(--lavender)" strokeWidth="1.6" fill="rgba(140,122,168,0.10)" />
              <circle cx="10.5" cy="10.5" r="2.1" fill="var(--ink)" />
            </svg>
          </span>
          <span className="brand__name">MORI</span>
          <span className="brand__tag">Discover what becomes possible.</span>
        </button>

        <nav className="nav" aria-label="Primary">
          {TABS.map((tab) => {
            const Icon = tab.icon;
            return (
              <button
                key={tab.id}
                type="button"
                className={cx('nav__tab', view === tab.id && 'nav__tab--active')}
                onClick={() => onNavigate(tab.id)}
                aria-current={view === tab.id ? 'page' : undefined}
              >
                <Icon size={15} strokeWidth={1.8} />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="topbar__meta">
          {health ? (
            <span className="engine-chip" title="All computation runs locally; no external services.">
              <span className="engine-chip__dot" />
              <span className="engine-chip__text">{health.components} components</span>
            </span>
          ) : (
            <span className="engine-chip engine-chip--off">
              <span className="engine-chip__dot" />
              <span className="engine-chip__text">connecting…</span>
            </span>
          )}
        </div>
      </div>
    </header>
  );
}
