import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, LoaderCircle, Terminal } from 'lucide-react';
import type { LogEntry, StageInfo } from '../types';
import { cx, formatMs } from '../lib';

const STAGE_DEFS: { id: string; title: string }[] = [
  { id: 'decompose', title: 'Decompose' },
  { id: 'search', title: 'Search' },
  { id: 'synthesise', title: 'Synthesise' },
  { id: 'execute', title: 'Execute & validate' },
  { id: 'adversarial', title: 'Adversarial proof' },
  { id: 'certify', title: 'Certify' },
];

export function pendingStages(): StageInfo[] {
  return STAGE_DEFS.map((s) => ({ ...s, status: 'pending', message: '', duration_ms: 0 }));
}

function mergeStage(stages: StageInfo[], update: StageInfo): StageInfo[] {
  const exists = stages.some((s) => s.id === update.id);
  if (!exists) return [...stages, update];
  return stages.map((s) => (s.id === update.id ? { ...s, ...update } : s));
}

export default function StageSection({
  stages,
  logs,
  running,
  accent = 'lavender',
}: {
  stages: StageInfo[];
  logs: LogEntry[];
  running: boolean;
  accent?: string;
}) {
  const [traceOpen, setTraceOpen] = useState(running);
  const [stageFilter, setStageFilter] = useState<string>('all');
  const scrollRef = useRef<HTMLDivElement>(null);

  // Auto-open the trace while a run is in flight and close it when it settles.
  useEffect(() => {
    setTraceOpen(running);
    if (running) setStageFilter('all');
  }, [running]);

  useEffect(() => {
    if (running && traceOpen && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [logs.length, running, traceOpen]);

  const merged = useMemo(() => {
    const out = pendingStages();
    for (const s of stages) {
      const i = out.findIndex((d) => d.id === s.id);
      if (i >= 0) out[i] = { ...out[i], ...s };
      else out.push(s);
    }
    return out;
  }, [stages]);

  const stagesWithLogs = useMemo(() => Array.from(new Set(logs.map((l) => l.stage))), [logs]);
  const filteredLogs = stageFilter === 'all' ? logs : logs.filter((l) => l.stage === stageFilter);

  const doneCount = merged.filter((s) => s.status === 'done').length;

  return (
    <section className="stage-section" aria-label="Discovery pipeline">
      <div className="stage-rail">
        {merged.map((stage, i) => {
          const state = stage.status;
          return (
            <div
              key={stage.id}
              className={cx('stage-card', `stage-card--${state}`, state === 'running' && `stage-card--accent-${accent}`)}
              aria-current={state === 'running' ? 'step' : undefined}
            >
              <div className="stage-card__top">
                <span className="stage-card__num">{String(i + 1).padStart(2, '0')}</span>
                <span className="stage-card__status-icon">
                  {state === 'done' ? (
                    <Check size={13} strokeWidth={2.6} />
                  ) : state === 'running' ? (
                    <LoaderCircle size={13} strokeWidth={2.2} className="spin" />
                  ) : state === 'error' ? (
                    '!'
                  ) : (
                    <span className="stage-dot" />
                  )}
                </span>
                {state === 'done' && stage.duration_ms > 0 && (
                  <span className="stage-card__time">{formatMs(stage.duration_ms)}</span>
                )}
              </div>
              <div className="stage-card__title">{stage.title}</div>
              <div className="stage-card__msg">
                {state === 'pending' ? 'Waiting' : stage.message || (state === 'running' ? 'Working…' : '')}
              </div>
            </div>
          );
        })}
      </div>

      <div className={cx('trace', traceOpen && 'trace--open')}>
        <button type="button" className="trace__toggle" onClick={() => setTraceOpen((v) => !v)} aria-expanded={traceOpen}>
          <Terminal size={14} strokeWidth={1.8} />
          <span className="trace__toggle-label">
            {running ? 'Live trace' : 'Trace'}
            <span className="trace__count">
              {logs.length} event{logs.length === 1 ? '' : 's'}
              {!running && doneCount > 0 ? ` · ${doneCount}/${merged.length} stages complete` : ''}
            </span>
          </span>
          {running && (
            <span className="trace__live">
              <span className="trace__live-dot" /> streaming
            </span>
          )}
          <ChevronDown size={15} className={cx('trace__chev', traceOpen && 'trace__chev--open')} />
        </button>
        {traceOpen && (
          <div className="trace__panel">
            {!running && stagesWithLogs.length > 1 && (
              <div className="trace__filters" role="tablist" aria-label="Filter trace by stage">
                <button type="button" className={cx('chip-btn', stageFilter === 'all' && 'chip-btn--active')} onClick={() => setStageFilter('all')}>
                  All
                </button>
                {stagesWithLogs.map((s) => (
                  <button
                    key={s}
                    type="button"
                    className={cx('chip-btn', stageFilter === s && 'chip-btn--active')}
                    onClick={() => setStageFilter(s)}
                  >
                    {s}
                  </button>
                ))}
              </div>
            )}
            <div className="trace__scroll" ref={scrollRef}>
              {filteredLogs.length === 0 ? (
                <div className="trace__empty">{running ? 'Waiting for the first event…' : 'No events recorded.'}</div>
              ) : (
                <ol className="trace__list">
                  {filteredLogs.map((log) => (
                    <li key={log.seq} className={cx('trace__line', `trace__line--${log.kind}`)}>
                      <span className="trace__time">+{(log.t_ms / 1000).toFixed(2)}s</span>
                      <span className="trace__stage">{log.stage}</span>
                      <span className="trace__text">{log.text}</span>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

export { mergeStage };
