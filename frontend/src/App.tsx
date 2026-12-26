import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle } from 'lucide-react';
import Nav, { type ViewId } from './components/Nav';
import Discover from './components/Discover';
import CapabilityMap from './components/CapabilityMap';
import Benchmark from './components/Benchmark';
import Method from './components/Method';
import Hypotheses from './components/Hypotheses';
import Verification from './components/Verification';
import OpenStudio from './components/OpenStudio';
import Atlas from './components/Atlas';
import Connections from './components/Connections';
import Challenges from './components/Challenges';
import RunRoute from './components/RunRoute';
import Onboarding from './components/Onboarding';
import DiscoveryStudioV3 from './components/v3/DiscoveryStudio';
import AutonomousInvention from './components/v3/AutonomousInvention';
import BenchmarkArena from './components/v3/BenchmarkArena';
import ResearchMissions from './components/v3/ResearchMissions';
import ComponentEcosystem from './components/v3/ComponentEcosystem';
import CertificateExplorer from './components/v3/CertificateExplorer';
import RobustnessLab from './components/v3/RobustnessLab';
import DiscoveryNetwork from './components/v3/DiscoveryNetwork';
import { getJSON } from './api';
import type { GoalSummary, Health, LaunchSpec, RunRecord } from './types';

interface Route {
  view: ViewId;
  param?: string;
}

function parseHash(): Route {
  const raw = window.location.hash.replace(/^#\/?/, '');
  const [pathPart] = raw.split('?');
  const parts = pathPart.split('/').filter(Boolean).map((p) => decodeURIComponent(p));
  if (parts[0] === 'run' && parts[1]) return { view: 'run', param: parts[1] };
  if (parts[0] === 'atlas') return { view: 'atlas' };
  if (parts[0] === 'connections') return { view: 'connections' };
  if (parts[0] === 'challenges') return { view: 'challenges' };
  if (parts[0] === 'hypotheses') return { view: 'hypotheses' };
  if (parts[0] === 'verification') return { view: 'verification' };
  if (parts[0] === 'open-studio') return { view: 'open-studio' };
  if (parts[0] === 'map') return { view: 'map', param: parts[1] };
  if (parts[0] === 'benchmark') return { view: 'benchmark' };
  if (parts[0] === 'method') return { view: 'method' };
  if (parts[0] === 'discovery-studio') return { view: 'discovery-studio' };
  if (parts[0] === 'invention') return { view: 'invention' };
  if (parts[0] === 'arena') return { view: 'arena' };
  if (parts[0] === 'missions') return { view: 'missions' };
  if (parts[0] === 'ecosystem') return { view: 'ecosystem' };
  if (parts[0] === 'certificates') return { view: 'certificates' };
  if (parts[0] === 'robustness') return { view: 'robustness' };
  if (parts[0] === 'network') return { view: 'network' };
  return { view: 'discover' };
}

const TITLES: Record<ViewId, string> = {
  discover: 'Discover',
  run: 'Discovery Studio',
  atlas: 'Discovery Atlas',
  connections: 'Unexpected Connections',
  challenges: 'Challenges',
  hypotheses: 'Hypotheses',
  verification: 'Verification',
  'open-studio': 'Open Studio',
  map: 'Capability Map',
  benchmark: 'Benchmark',
  method: 'Method',
  'discovery-studio': 'Discovery Studio (MORI 3)',
  invention: 'Autonomous Invention',
  arena: 'Benchmark Arena',
  missions: 'Research Missions',
  ecosystem: 'Component Ecosystem',
  certificates: 'Certificate Explorer',
  robustness: 'Robustness Laboratory',
  network: 'Discovery Network',
};

export default function App() {
  const [route, setRoute] = useState<Route>(() => parseHash());
  const [health, setHealth] = useState<Health | null>(null);
  const [goals, setGoals] = useState<GoalSummary[]>([]);
  const [bootError, setBootError] = useState<string | null>(null);
  const [runCache, setRunCache] = useState<Record<string, RunRecord>>({});
  const [freshRunId, setFreshRunId] = useState<string | null>(null);
  const [launch, setLaunch] = useState<LaunchSpec | null>(null);
  const mainRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const onHash = () => {
      const next = parseHash();
      setRoute(next);
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  useEffect(() => {
    document.title = `${TITLES[route.view]} · MORI`;
    mainRef.current?.focus({ preventScroll: true });
  }, [route]);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [h, g] = await Promise.all([
          getJSON<Health>('/api/health'),
          getJSON<{ goals: GoalSummary[] }>('/api/goals'),
        ]);
        if (!alive) return;
        setHealth(h);
        setGoals(g.goals);
        setBootError(null);
      } catch (err) {
        if (!alive) return;
        setBootError(err instanceof Error ? err.message : String(err));
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  const navigate = useCallback((view: ViewId, param?: string) => {
    const hash = param ? `#/${view}/${encodeURIComponent(param)}` : `#/${view}`;
    if (window.location.hash !== hash) {
      window.location.hash = hash;
    } else {
      setRoute(parseHash());
    }
    window.scrollTo({ top: 0, behavior: 'auto' });
  }, []);

  const openComponent = useCallback(
    (id: string) => {
      navigate('map', id);
    },
    [navigate],
  );

  const openRun = useCallback(
    (id: string) => {
      navigate('run', id);
    },
    [navigate],
  );

  const cacheRun = useCallback((run: RunRecord) => {
    setRunCache((prev) => ({ ...prev, [run.id]: run }));
  }, []);

  const onRunComplete = useCallback(
    (run: RunRecord) => {
      setRunCache((prev) => ({ ...prev, [run.id]: run }));
      setFreshRunId(run.id);
      navigate('run', run.id);
    },
    [navigate],
  );

  const launchDiscovery = useCallback(
    (spec: Omit<LaunchSpec, 'nonce'>) => {
      setLaunch({ ...spec, nonce: Date.now() });
      navigate('discover');
    },
    [navigate],
  );

  const startGoalFromOnboarding = useCallback(
    (goalId: string, prompt?: string) => {
      const goal = goals.find((g) => g.id === goalId);
      launchDiscovery({
        goalId,
        prompt: prompt || goal?.question,
        requestLabel: goal?.question,
        autoStart: true,
      });
    },
    [goals, launchDiscovery],
  );

  return (
    <div className="app">
      <a href="#main" className="skip-link">
        Skip to main content
      </a>
      <Nav view={route.view} onNavigate={(v) => navigate(v)} health={health} />

      {bootError && route.view !== 'discover' && (
        <div className="boot-error page-shell">
          <AlertTriangle size={16} />
          <div>
            <strong>Cannot reach the MORI API.</strong> Start the server with <code>uv run mori serve</code> and reload.
            <span className="boot-error__detail">{bootError}</span>
          </div>
        </div>
      )}

      <main className="app__main" id="main" tabIndex={-1} ref={mainRef}>
        {route.view === 'discover' && (
          <Discover
            goals={goals}
            health={health}
            bootError={bootError}
            launch={launch}
            onConsumeLaunch={() => setLaunch(null)}
            onRunComplete={onRunComplete}
            onOpenRun={openRun}
            onOpenMap={() => navigate('map')}
            onOpenBenchmark={() => navigate('benchmark')}
            onOpenMethod={() => navigate('method')}
            onOpenAtlas={() => navigate('atlas')}
            onOpenConnections={() => navigate('connections')}
            onOpenChallenges={() => navigate('challenges')}
          />
        )}
        {route.view === 'run' && route.param && (
          <RunRoute
            runId={route.param}
            cached={runCache[route.param] ?? null}
            fresh={freshRunId === route.param}
            onLoaded={cacheRun}
            onOpenRun={openRun}
            onOpenComponent={openComponent}
            onOpenAtlas={() => navigate('atlas')}
            onReset={() => navigate('discover')}
          />
        )}
        {route.view === 'atlas' && <Atlas onOpenRun={openRun} onOpenDiscover={() => navigate('discover')} onOpenComponent={openComponent} />}
        {route.view === 'connections' && (
          <Connections onOpenComponent={openComponent} onOpenDiscover={() => navigate('discover')} />
        )}
        {route.view === 'challenges' && (
          <Challenges onLaunch={launchDiscovery} onOpenRun={openRun} onOpenAtlas={() => navigate('atlas')} />
        )}
        {route.view === 'hypotheses' && <Hypotheses onOpenDiscover={() => navigate('discover')} />}
        {route.view === 'verification' && <Verification onOpenDiscover={() => navigate('discover')} />}
        {route.view === 'open-studio' && <OpenStudio />}
        {route.view === 'map' && <CapabilityMap initialComponent={route.param} goals={goals} onOpenDiscover={() => navigate('discover')} />}
        {route.view === 'benchmark' && <Benchmark onOpenMethod={() => navigate('method')} />}
        {route.view === 'method' && (
          <Method onOpenDiscover={() => navigate('discover')} onOpenMap={() => navigate('map')} onOpenBenchmark={() => navigate('benchmark')} />
        )}
        {route.view === 'discovery-studio' && <DiscoveryStudioV3 onOpenRun={openRun} />}
        {route.view === 'invention' && <AutonomousInvention />}
        {route.view === 'arena' && <BenchmarkArena />}
        {route.view === 'missions' && <ResearchMissions />}
        {route.view === 'ecosystem' && <ComponentEcosystem />}
        {route.view === 'certificates' && <CertificateExplorer />}
        {route.view === 'robustness' && <RobustnessLab />}
        {route.view === 'network' && <DiscoveryNetwork />}
      </main>

      <footer className="footer">
        <div className="footer__inner">
          <div className="footer__brand">
            <span className="footer__name">MORI</span>
            <span className="footer__tag">Discover what becomes possible.</span>
          </div>
          <div className="footer__meta">
            <span>Local · deterministic · no external services</span>
            <span className="footer__sep">/</span>
            <a href="/docs" target="_blank" rel="noreferrer">
              API
            </a>
            <span className="footer__sep">/</span>
            <button type="button" className="footer__link" onClick={() => navigate('method')}>
              Method
            </button>
          </div>
        </div>
      </footer>

      <Onboarding goals={goals} onStartGoal={startGoalFromOnboarding} />
    </div>
  );
}
