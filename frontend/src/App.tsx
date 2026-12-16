import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle } from 'lucide-react';
import Nav, { type ViewId } from './components/Nav';
import Discover from './components/Discover';
import CapabilityMap from './components/CapabilityMap';
import Benchmark from './components/Benchmark';
import Method from './components/Method';
import { getJSON } from './api';
import type { GoalSummary, Health } from './types';

interface Route {
  view: ViewId;
  param?: string;
}

function parseHash(): Route {
  const raw = window.location.hash.replace(/^#\/?/, '');
  const [pathPart] = raw.split('?');
  const parts = pathPart.split('/').filter(Boolean).map((p) => decodeURIComponent(p));
  if (parts[0] === 'map') return { view: 'map', param: parts[1] };
  if (parts[0] === 'benchmark') return { view: 'benchmark' };
  if (parts[0] === 'method') return { view: 'method' };
  return { view: 'discover' };
}

export default function App() {
  const [route, setRoute] = useState<Route>(() => parseHash());
  const [health, setHealth] = useState<Health | null>(null);
  const [goals, setGoals] = useState<GoalSummary[]>([]);
  const [bootError, setBootError] = useState<string | null>(null);

  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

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

  return (
    <div className="app">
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

      <main className="app__main">
        {route.view === 'discover' && (
          <Discover
            goals={goals}
            health={health}
            bootError={bootError}
            onOpenComponent={openComponent}
            onOpenMap={() => navigate('map')}
            onOpenBenchmark={() => navigate('benchmark')}
            onOpenMethod={() => navigate('method')}
          />
        )}
        {route.view === 'map' && <CapabilityMap initialComponent={route.param} goals={goals} onOpenDiscover={() => navigate('discover')} />}
        {route.view === 'benchmark' && <Benchmark onOpenMethod={() => navigate('method')} />}
        {route.view === 'method' && (
          <Method onOpenDiscover={() => navigate('discover')} onOpenMap={() => navigate('map')} onOpenBenchmark={() => navigate('benchmark')} />
        )}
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
    </div>
  );
}
