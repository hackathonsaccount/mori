import {
  Activity,
  BadgeCheck,
  BarChart3,
  Blocks,
  BookOpen,
  Boxes,
  CircleHelp,
  Compass,
  FlaskConical,
  LibraryBig,
  Lightbulb,
  Network,
  ShieldCheck,
  Sparkles,
  Target,
  Waypoints,
  Wrench,
} from 'lucide-react';
import type { Health } from '../types';
import { cx } from '../lib';
import { useUi } from '../ui';

export type ViewId =
  | 'discover'
  | 'run'
  | 'atlas'
  | 'connections'
  | 'challenges'
  | 'hypotheses'
  | 'verification'
  | 'open-studio'
  | 'map'
  | 'benchmark'
  | 'method'
  | 'discovery-studio'
  | 'invention'
  | 'arena'
  | 'missions'
  | 'ecosystem'
  | 'certificates'
  | 'robustness'
  | 'network';

const TABS: { id: ViewId; label: string; short: string; icon: typeof Compass }[] = [
  { id: 'discover', label: 'Discover', short: 'Discover', icon: Compass },
  { id: 'atlas', label: 'Atlas', short: 'Atlas', icon: LibraryBig },
  { id: 'connections', label: 'Connections', short: 'Links', icon: Waypoints },
  { id: 'challenges', label: 'Challenges', short: 'Challenges', icon: Target },
  { id: 'hypotheses', label: 'Hypotheses', short: 'Hypotheses', icon: Lightbulb },
  { id: 'verification', label: 'Verification', short: 'Verify', icon: ShieldCheck },
  { id: 'open-studio', label: 'Open Studio', short: 'Studio', icon: Blocks },
  { id: 'map', label: 'Capability Map', short: 'Map', icon: Network },
  { id: 'benchmark', label: 'Benchmark', short: 'Benchmark', icon: BarChart3 },
  { id: 'method', label: 'Method', short: 'Method', icon: BookOpen },
];

const V3_TABS: { id: ViewId; label: string; short: string; icon: typeof Sparkles }[] = [
  { id: 'discovery-studio', label: 'Discovery Studio', short: 'Studio', icon: Sparkles },
  { id: 'invention', label: 'Autonomous Invention', short: 'Invention', icon: Wrench },
  { id: 'arena', label: 'Benchmark Arena', short: 'Arena', icon: BarChart3 },
  { id: 'missions', label: 'Research Missions', short: 'Missions', icon: FlaskConical },
  { id: 'ecosystem', label: 'Component Ecosystem', short: 'Ecosystem', icon: Boxes },
  { id: 'certificates', label: 'Certificate Explorer', short: 'Certs', icon: BadgeCheck },
  { id: 'robustness', label: 'Robustness Laboratory', short: 'Robustness', icon: Activity },
  { id: 'network', label: 'Discovery Network', short: 'Network', icon: Network },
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
  const { mode, setMode, openOnboarding } = useUi();
  const activeTab = view === 'run' ? 'discover' : view;

  return (
    <>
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
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                className={cx('nav__tab', active && 'nav__tab--active')}
                onClick={() => onNavigate(tab.id)}
                aria-current={active ? 'page' : undefined}
                title={tab.label}
              >
                <Icon size={14} strokeWidth={1.8} />
                <span className="nav__label-full">{tab.label}</span>
                <span className="nav__label-short">{tab.short}</span>
              </button>
            );
          })}
        </nav>

        <div className="topbar__meta">
          <div className="mode-switch" role="group" aria-label="Explanation mode">
            <button
              type="button"
              className={cx('mode-switch__btn', mode === 'beginner' && 'is-active')}
              onClick={() => setMode('beginner')}
              aria-pressed={mode === 'beginner'}
              title="Beginner: plain-language explanations first"
            >
              Beginner
            </button>
            <button
              type="button"
              className={cx('mode-switch__btn', mode === 'researcher' && 'is-active')}
              onClick={() => setMode('researcher')}
              aria-pressed={mode === 'researcher'}
              title="Researcher: dense evidence visible by default"
            >
              Researcher
            </button>
          </div>
          <button type="button" className="icon-btn topbar__help" onClick={openOnboarding} aria-label="Open tour and help" title="Tour & help">
            <CircleHelp size={17} strokeWidth={1.8} />
          </button>
          {health ? (
            <span className="engine-chip" title={`${health.components} components · ${health.operators} operators · all computation runs locally`}>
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
    <nav className="v3bar" aria-label="MORI 3 workspaces">
      <div className="v3bar__inner">
        <span className="v3bar__label">MORI 3.0</span>
        <div className="v3bar__tabs">
          {V3_TABS.map((tab) => {
            const Icon = tab.icon;
            const active = view === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                className={cx('v3bar__tab', active && 'v3bar__tab--active')}
                onClick={() => onNavigate(tab.id)}
                aria-current={active ? 'page' : undefined}
                title={tab.label}
              >
                <Icon size={13} strokeWidth={1.9} aria-hidden />
                {tab.label}
              </button>
            );
          })}
        </div>
      </div>
    </nav>
    </>
  );
}
