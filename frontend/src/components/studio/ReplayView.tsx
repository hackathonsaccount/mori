import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowRight, CircleDot, Pause, Play, RotateCcw, SkipBack, SkipForward, TriangleAlert } from 'lucide-react';
import type { ReplayData } from '../../types';
import { getJSON } from '../../api';
import { cx, formatMs } from '../../lib';
import { EmptyState, Eyebrow, Spinner } from '../Bits';

export default function ReplayView({ runId }: { runId: string }) {
  const [data, setData] = useState<ReplayData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cursor, setCursor] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const listRef = useRef<HTMLOListElement>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(null);
    getJSON<ReplayData>(`/api/runs/${encodeURIComponent(runId)}/replay`)
      .then((d) => {
        if (!alive) return;
        setData(d);
        setCursor(0);
        setPlaying(false);
        setLoading(false);
      })
      .catch((err) => {
        if (!alive) return;
        setError(err instanceof Error ? err.message : String(err));
        setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [runId]);

  const total = useMemo(() => {
    if (!data) return 0;
    return Math.max(data.total_ms || 0, ...data.events.map((e) => e.t_ms), 1);
  }, [data]);

  useEffect(() => {
    if (!playing || !data) return;
    const step = 60;
    const id = window.setInterval(() => {
      setCursor((prev) => {
        const next = prev + step * speed;
        if (next >= total) {
          setPlaying(false);
          return total;
        }
        return next;
      });
    }, 60);
    return () => window.clearInterval(id);
  }, [playing, speed, total, data]);

  const visibleEvents = useMemo(() => (data ? data.events.filter((e) => e.t_ms <= cursor + 0.001) : []), [data, cursor]);
  const currentPhase = useMemo(() => {
    if (!data) return null;
    const sorted = [...data.phases].sort((a, b) => a.start_ms - b.start_ms);
    let current = sorted[0] ?? null;
    for (const p of sorted) if (p.start_ms <= cursor) current = p;
    return current;
  }, [data, cursor]);
  const activeEvent = visibleEvents[visibleEvents.length - 1] ?? null;

  useEffect(() => {
    if (!playing || !listRef.current) return;
    listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [visibleEvents.length, playing]);

  const jumpPhase = useCallback((start: number) => {
    setCursor(start);
    setPlaying(false);
  }, []);

  const step = useCallback(
    (dir: 1 | -1) => {
      if (!data) return;
      const times = data.events.map((e) => e.t_ms);
      if (dir === 1) {
        const next = times.find((t) => t > cursor + 0.001);
        setCursor(next ?? total);
      } else {
        const prev = [...times].reverse().find((t) => t < cursor - 0.001);
        setCursor(prev ?? 0);
      }
      setPlaying(false);
    },
    [cursor, data, total],
  );

  if (loading) {
    return (
      <div className="replay-loading">
        <Spinner size={16} /> Loading recorded replay…
      </div>
    );
  }
  if (error) {
    return (
      <EmptyState title="Replay unavailable">
        <p>{error}</p>
      </EmptyState>
    );
  }
  if (!data) return null;

  return (
    <div className="replay">
      <div className="replay__head">
        <div>
          <Eyebrow>Discovery replay</Eyebrow>
          <h2>Every step, reconstructed from recorded events.</h2>
          <p className="replay__source">{data.source}</p>
        </div>
        <div className="replay__meta">
          <span className="meta-chip">{data.event_count} events</span>
          <span className="meta-chip">{formatMs(data.total_ms)}</span>
        </div>
      </div>

      <div className="replay__stage">
        <div className="replay__controls">
          <button type="button" className="icon-btn" onClick={() => { setCursor(0); setPlaying(false); }} aria-label="Restart replay">
            <RotateCcw size={15} />
          </button>
          <button type="button" className="icon-btn" onClick={() => step(-1)} aria-label="Previous recorded event">
            <SkipBack size={15} />
          </button>
          <button
            type="button"
            className="replay__play"
            onClick={() => {
              if (cursor >= total) setCursor(0);
              setPlaying((p) => !p);
            }}
            aria-label={playing ? 'Pause replay' : 'Play replay'}
          >
            {playing ? <Pause size={16} /> : <Play size={16} />}
            {playing ? 'Pause' : cursor >= total ? 'Replay again' : 'Play replay'}
          </button>
          <button type="button" className="icon-btn" onClick={() => step(1)} aria-label="Next recorded event">
            <SkipForward size={15} />
          </button>
          <label className="replay__speed">
            <span className="sr-only">Replay speed</span>
            <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))} className="select select--sm">
              <option value={0.5}>0.5×</option>
              <option value={1}>1×</option>
              <option value={2}>2×</option>
              <option value={4}>4×</option>
            </select>
          </label>
          <button type="button" className="text-btn replay__full" onClick={() => { setCursor(total); setPlaying(false); }}>
            Show full trace <ArrowRight size={12} />
          </button>
        </div>

        <div className="replay__scrub">
          <input
            type="range"
            min={0}
            max={Math.max(1, total)}
            step={1}
            value={Math.min(cursor, total)}
            onChange={(e) => {
              setCursor(Number(e.target.value));
              setPlaying(false);
            }}
            aria-label="Replay timeline"
          />
          <div className="replay__ticks" aria-hidden>
            {data.phases.map((p) => (
              <span key={p.id} style={{ left: `${Math.min(100, (p.start_ms / total) * 100)}%` }} />
            ))}
          </div>
          <div className="replay__scrub-labels">
            <span>{formatMs(cursor)}</span>
            <span>{currentPhase ? currentPhase.title : 'Before first event'}</span>
            <span>{formatMs(total)}</span>
          </div>
        </div>
      </div>

      <div className="replay__phases" role="tablist" aria-label="Recorded phases">
        {data.phases.map((p) => {
          const active = currentPhase?.id === p.id;
          return (
            <button
              key={p.id}
              type="button"
              role="tab"
              aria-selected={active}
              className={cx('replay__phase', active && 'is-active', p.status === 'done' && 'is-done')}
              onClick={() => jumpPhase(p.start_ms)}
            >
              <span className="replay__phase-dot" />
              <span className="replay__phase-name">{p.title}</span>
              <span className="replay__phase-count">{p.event_count} events</span>
              <span className="replay__phase-time">{formatMs(p.start_ms)}</span>
            </button>
          );
        })}
      </div>

      <div className="replay__body">
        <div className="replay__now">
          <Eyebrow>At this point</Eyebrow>
          {activeEvent ? (
            <>
              <div className="replay__now-phase">
                <CircleDot size={12} /> {activeEvent.phase_title} · +{formatMs(activeEvent.t_ms)}
              </div>
              <h3>{activeEvent.title}</h3>
              <p>{activeEvent.text}</p>
              <span className="replay__source-tag">{activeEvent.source}</span>
            </>
          ) : (
            <>
              <h3>Before the first recorded event</h3>
              <p>Press play to walk through the run, or scrub the timeline to inspect any point. No synthetic events are inserted.</p>
            </>
          )}
          <div className="replay__now-actions">
            <span className="replay__counter">
              {visibleEvents.length}/{data.event_count} events shown
            </span>
            <span className="replay__live-note">
              <TriangleAlert size={11} /> Recorded, not animated
            </span>
          </div>
        </div>

        <div className="replay__events">
          <div className="replay__events-head">
            <span className="mini-label">Recorded event log</span>
            <span className="mono-label">{data.run_id}</span>
          </div>
          <ol className="replay__list" ref={listRef}>
            {visibleEvents.map((ev) => (
              <li
                key={ev.id}
                className={cx('replay__event', ev.id === activeEvent?.id && 'is-current', `is-${ev.kind}`)}
                onClick={() => {
                  setCursor(ev.t_ms);
                  setPlaying(false);
                }}
              >
                <button type="button" className="replay__event-btn" onClick={() => { setCursor(ev.t_ms); setPlaying(false); }}>
                  <span className="replay__event-time">+{formatMs(ev.t_ms)}</span>
                  <span className="replay__event-phase">{ev.phase}</span>
                  <span className="replay__event-text">
                    <strong>{ev.title}</strong>
                    {ev.text}
                  </span>
                  <span className="replay__event-source">{ev.source}</span>
                </button>
              </li>
            ))}
            {visibleEvents.length === 0 && <li className="replay__event-empty">No events recorded before this point.</li>}
          </ol>
        </div>
      </div>
    </div>
  );
}
