import { useEffect, useState } from 'react';
import { AlertTriangle, ArrowLeft, Compass } from 'lucide-react';
import type { RunRecord } from '../types';
import { getJSON } from '../api';
import DiscoveryStudio from './DiscoveryStudio';
import { Spinner } from './Bits';

export default function RunRoute({
  runId,
  cached,
  fresh = false,
  onLoaded,
  onOpenRun,
  onOpenComponent,
  onOpenAtlas,
  onReset,
}: {
  runId: string;
  cached: RunRecord | null;
  fresh?: boolean;
  onLoaded: (run: RunRecord) => void;
  onOpenRun: (id: string) => void;
  onOpenComponent: (id: string) => void;
  onOpenAtlas: () => void;
  onReset: () => void;
}) {
  const [run, setRun] = useState<RunRecord | null>(cached);
  const [loading, setLoading] = useState(!cached);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (cached) {
      setRun(cached);
      setLoading(false);
      setError(null);
      return;
    }
    let alive = true;
    setLoading(true);
    setError(null);
    getJSON<RunRecord>(`/api/runs/${encodeURIComponent(runId)}`)
      .then((r) => {
        if (!alive) return;
        setRun(r);
        setLoading(false);
        onLoaded(r);
      })
      .catch((err) => {
        if (!alive) return;
        setError(err instanceof Error ? err.message : String(err));
        setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [cached, onLoaded, runId]);

  if (loading) {
    return (
      <div className="run-route">
        <div className="page-shell">
          <div className="run-route__loading">
            <Spinner size={18} />
            <div>
              <strong>Opening the recorded run</strong>
              <span>Loading the certificate, candidate science and evidence exactly as stored.</span>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (error || !run) {
    return (
      <div className="run-route">
        <div className="page-shell">
          <div className="run-route__error card">
            <AlertTriangle size={22} strokeWidth={1.7} />
            <h1>That run could not be opened.</h1>
            <p>{error || 'The run does not exist in this local library.'}</p>
            <div className="run-route__error-actions">
              <button type="button" className="btn btn--primary" onClick={onReset}>
                <Compass size={14} /> Start a new discovery
              </button>
              <button type="button" className="btn btn--ghost" onClick={onOpenAtlas}>
                <ArrowLeft size={14} /> Back to the Atlas
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <DiscoveryStudio
      run={run}
      fromHistory={!fresh}
      onReset={onReset}
      onOpenRun={onOpenRun}
      onOpenComponent={onOpenComponent}
      onOpenAtlas={onOpenAtlas}
    />
  );
}
