import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowRight,
  BookMarked,
  Check,
  Dna,
  GitCompareArrows,
  LibraryBig,
  NotebookPen,
  RefreshCw,
  Search,
  Star,
  Tag,
  X,
} from 'lucide-react';
import type { AtlasEntry, AtlasResponse, CompareResult, RunAnnotation } from '../types';
import { getJSON, postJSON, putJSON } from '../api';
import { classificationLabel, clockTime, cx, formatMs, relTime, shortDigest } from '../lib';
import { useUi } from '../ui';
import { AccentDot, ClassificationPill, EmptyState, Eyebrow, Spinner } from './Bits';
import { Sequence } from './studio/CertificateCard';

type Filter = 'all' | 'emergent' | 'composed' | 'failed' | 'starred';
type Sort = 'recent' | 'evidence' | 'name';

function evidenceClass(entry: AtlasEntry): string {
  if (entry.classification === 'latent') return 'lavender';
  if (entry.classification === 'composed') return 'sage';
  return 'clay';
}

function AtlasNoteEditor({
  entry,
  onSaved,
}: {
  entry: AtlasEntry;
  onSaved: (patch: Partial<AtlasEntry>) => void;
}) {
  const { notify } = useUi();
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState(entry.note || '');
  const [tags, setTags] = useState((entry.tags || []).join(', '));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setNote(entry.note || '');
    setTags((entry.tags || []).join(', '));
  }, [entry.id, entry.note, entry.tags]);

  const save = async () => {
    const parsed = tags
      .split(',')
      .map((t) => t.trim())
      .filter(Boolean);
    const tooLong = parsed.find((t) => t.length > 40);
    if (tooLong) {
      setError('Tags must be 40 characters or fewer.');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const saved = await putJSON<RunAnnotation>(`/api/runs/${encodeURIComponent(entry.id)}/annotation`, {
        starred: entry.starred,
        note: note.slice(0, 2000),
        tags: parsed,
      });
      onSaved({ note: saved.note || '', tags: saved.tags || [] });
      setEditing(false);
      notify('Note saved to this run');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  if (!editing) {
    return (
      <div className="atlas-note">
        {entry.note ? (
          <p className="atlas-note__text">{entry.note}</p>
        ) : (
          <p className="atlas-note__empty">No research note on this record yet.</p>
        )}
        <div className="atlas-note__row">
          {entry.tags.length > 0 && (
            <span className="atlas-tags">
              {entry.tags.map((t) => (
                <span key={t} className="atlas-tag">
                  <Tag size={10} /> {t}
                </span>
              ))}
            </span>
          )}
          <button type="button" className="text-btn atlas-note__edit" onClick={() => setEditing(true)}>
            <NotebookPen size={12} /> {entry.note || entry.tags.length ? 'Edit note' : 'Add note'}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="atlas-editor">
      <label className="field">
        <span className="mini-label">Research note</span>
        <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={2000} placeholder="What did this run teach you?" />
      </label>
      <label className="field">
        <span className="mini-label">Tags (comma separated)</span>
        <input type="text" value={tags} onChange={(e) => setTags(e.target.value)} placeholder="e.g. budget, latent, demo" />
      </label>
      {error && <p className="atlas-editor__error">{error}</p>}
      <div className="atlas-editor__actions">
        <button type="button" className="text-btn" onClick={() => setEditing(false)}>
          Cancel
        </button>
        <button type="button" className="btn btn--primary btn--sm" onClick={save} disabled={saving}>
          {saving ? <Spinner size={13} /> : <Check size={13} />} Save note
        </button>
      </div>
    </div>
  );
}

export default function Atlas({
  onOpenRun,
  onOpenDiscover,
  onOpenComponent,
}: {
  onOpenRun: (id: string) => void;
  onOpenDiscover: () => void;
  onOpenComponent?: (id: string) => void;
}) {
  const { notify } = useUi();
  const [data, setData] = useState<AtlasResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter>('all');
  const [sort, setSort] = useState<Sort>('recent');
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [comparing, setComparing] = useState(false);
  const [compare, setCompare] = useState<CompareResult | null>(null);
  const [compareError, setCompareError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await getJSON<AtlasResponse>('/api/atlas');
      setData(res);
      setCompare(null);
      setCompareError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const entries = useMemo(() => {
    let list = [...(data?.entries ?? [])];
    const q = query.trim().toLowerCase();
    if (q) {
      list = list.filter((e) =>
        `${e.name} ${e.description} ${e.request} ${e.goal_short_title} ${e.tags.join(' ')} ${e.architecture.component_names.join(' ')} ${e.architecture.sequence.join(' ')} ${e.dna_code}`
          .toLowerCase()
          .includes(q),
      );
    }
    if (filter === 'emergent') list = list.filter((e) => e.emergent);
    if (filter === 'composed') list = list.filter((e) => e.composed);
    if (filter === 'failed') list = list.filter((e) => e.failed);
    if (filter === 'starred') list = list.filter((e) => e.starred);
    if (sort === 'recent') list.sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
    if (sort === 'name') list.sort((a, b) => a.name.localeCompare(b.name));
    if (sort === 'evidence') {
      list.sort((a, b) => Number(b.verified) - Number(a.verified) || b.evidence.cases_passed - a.evidence.cases_passed);
    }
    return list;
  }, [data, filter, query, sort]);

  const patchEntry = useCallback((id: string, patch: Partial<AtlasEntry>) => {
    setData((prev) => {
      if (!prev) return prev;
      const nextEntries = prev.entries.map((e) => (e.id === id ? { ...e, ...patch } : e));
      const stats = { ...prev.stats };
      if (patch.starred !== undefined) {
        stats.starred = nextEntries.filter((e) => e.starred).length;
      }
      return { ...prev, entries: nextEntries, stats };
    });
  }, []);

  const toggleStar = useCallback(
    async (entry: AtlasEntry) => {
      const next = !entry.starred;
      patchEntry(entry.id, { starred: next });
      try {
        await putJSON<RunAnnotation>(`/api/runs/${encodeURIComponent(entry.id)}/annotation`, {
          starred: next,
          note: entry.note || '',
          tags: entry.tags || [],
        });
      } catch (err) {
        patchEntry(entry.id, { starred: entry.starred });
        notify(err instanceof Error ? err.message : String(err), 'warn');
      }
    },
    [notify, patchEntry],
  );

  const toggleCompare = (id: string) => {
    setCompare(null);
    setCompareError(null);
    setCompareIds((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= 2) return [prev[1], id];
      return [...prev, id];
    });
  };

  const runCompare = async () => {
    if (compareIds.length !== 2) return;
    setComparing(true);
    setCompareError(null);
    try {
      const res = await postJSON<CompareResult>('/api/counterfactual/compare', { a_run_id: compareIds[0], b_run_id: compareIds[1] });
      setCompare(res);
    } catch (err) {
      setCompareError(err instanceof Error ? err.message : String(err));
    } finally {
      setComparing(false);
    }
  };

  const stats = data?.stats;

  return (
    <div className="page-shell page-shell--wide atlas-page">
      <header className="page-head">
        <div>
          <Eyebrow>
            <LibraryBig size={12} /> Discovery Atlas
          </Eyebrow>
          <h1>
            Your library of <em>recorded discoveries.</em>
          </h1>
          <p>
            Every entry is a real run stored in this local library — verified, composed, failed, or a counterfactual. Nothing is
            seeded, and nothing is promoted to a stronger claim than the evidence recorded.
          </p>
        </div>
        <div className="page-head__actions">
          <button type="button" className="btn btn--ghost" onClick={load} disabled={loading}>
            {loading ? <Spinner size={14} /> : <RefreshCw size={14} />} Refresh
          </button>
          <button type="button" className="btn btn--primary" onClick={onOpenDiscover}>
            New discovery <ArrowRight size={14} />
          </button>
        </div>
      </header>

      {stats && (
        <div className="atlas-stats" aria-label="Atlas statistics">
          <div className="atlas-stat">
            <span className="atlas-stat__val">{stats.total}</span>
            <span className="atlas-stat__label">recorded runs</span>
          </div>
          <div className="atlas-stat atlas-stat--emergent">
            <span className="atlas-stat__val">{stats.emergent}</span>
            <span className="atlas-stat__label">emergent · verified</span>
          </div>
          <div className="atlas-stat atlas-stat--composed">
            <span className="atlas-stat__val">{stats.composed}</span>
            <span className="atlas-stat__label">composed · verified</span>
          </div>
          <div className="atlas-stat atlas-stat--failed">
            <span className="atlas-stat__val">{stats.failed}</span>
            <span className="atlas-stat__label">failed / negative</span>
          </div>
          <div className="atlas-stat">
            <span className="atlas-stat__val">{stats.starred}</span>
            <span className="atlas-stat__label">starred</span>
          </div>
          <div className="atlas-stat">
            <span className="atlas-stat__val">{stats.goals}</span>
            <span className="atlas-stat__label">goal contracts exercised</span>
          </div>
          <div className="atlas-stat">
            <span className="atlas-stat__val">{stats.components_reused}</span>
            <span className="atlas-stat__label">components in recorded plans</span>
          </div>
        </div>
      )}

      <div className="atlas-toolbar">
        <div className="atlas-search">
          <Search size={14} />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search names, goals, components, operators, tags…"
            aria-label="Search the Discovery Atlas"
          />
          {query && (
            <button type="button" className="icon-btn icon-btn--sm" onClick={() => setQuery('')} aria-label="Clear search">
              <X size={12} />
            </button>
          )}
        </div>
        <div className="atlas-filters" role="group" aria-label="Filter atlas entries">
          {(
            [
              ['all', 'All'],
              ['emergent', 'Emergent'],
              ['composed', 'Composed'],
              ['failed', 'Failed archive'],
              ['starred', 'Starred'],
            ] as [Filter, string][]
          ).map(([id, label]) => (
            <button key={id} type="button" className={cx('chip-btn', filter === id && 'chip-btn--active')} onClick={() => setFilter(id)}>
              {label}
            </button>
          ))}
        </div>
        <label className="atlas-sort">
          <span className="sr-only">Sort atlas entries</span>
          <select className="select select--sm" value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
            <option value="recent">Most recent</option>
            <option value="evidence">Strongest evidence</option>
            <option value="name">Name (A–Z)</option>
          </select>
        </label>
      </div>

      {(compareIds.length > 0 || compare || compareError) && (
        <section className="atlas-compare card" aria-label="Compare runs">
          <div className="atlas-compare__head">
            <div>
              <Eyebrow>Structured comparison</Eyebrow>
              <h2>
                {compareIds.length === 0
                  ? 'Select two runs to compare'
                  : compareIds.length === 1
                    ? 'Select one more run'
                    : `${shortDigest(compareIds[0], 10)} vs ${shortDigest(compareIds[1], 10)}`}
              </h2>
            </div>
            <div className="atlas-compare__actions">
              {compareIds.map((id) => (
                <span key={id} className="compare-chip">
                  {shortDigest(id, 12)}
                  <button
                    type="button"
                    className="icon-btn icon-btn--sm"
                    onClick={() => {
                      setCompare(null);
                      setCompareError(null);
                      setCompareIds((prev) => prev.filter((x) => x !== id));
                    }}
                    aria-label={`Remove ${id} from comparison`}
                  >
                    <X size={11} />
                  </button>
                </span>
              ))}
              <button type="button" className="btn btn--primary btn--sm" onClick={runCompare} disabled={compareIds.length !== 2 || comparing}>
                {comparing ? <Spinner size={13} /> : <GitCompareArrows size={13} />} Compare
              </button>
              <button
                type="button"
                className="text-btn"
                onClick={() => {
                  setCompareIds([]);
                  setCompare(null);
                  setCompareError(null);
                }}
              >
                Clear
              </button>
            </div>
          </div>
          {compareError && <p className="atlas-compare__error">{compareError}</p>}
          {compare && (
            <div className="atlas-compare__body">
              <p className="atlas-compare__verdict">
                <GitCompareArrows size={14} /> <strong>{compare.verdict}</strong>
              </p>
              <table className="compare-table">
                <thead>
                  <tr>
                    <th scope="col">Condition</th>
                    <th scope="col">A · {shortDigest(compare.a.run_id, 8)}</th>
                    <th scope="col">B · {shortDigest(compare.b.run_id, 8)}</th>
                    <th scope="col">Changed</th>
                  </tr>
                </thead>
                <tbody>
                  {compare.rows.map((row) => (
                    <tr key={row.label} className={row.changed ? 'is-changed' : undefined}>
                      <th scope="row">{row.label}</th>
                      <td>{row.a}</td>
                      <td>{row.b}</td>
                      <td>{row.changed ? <span className="result-flag is-warn">changed</span> : <span className="result-flag is-neutral">same</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="atlas-compare__note">{compare.note}</p>
            </div>
          )}
        </section>
      )}

      {loading && !data && (
        <div className="atlas-loading">
          <Spinner size={18} /> Reading the local discovery record…
        </div>
      )}

      {error && (
        <EmptyState title="The Atlas could not be loaded">
          <p>{error}</p>
          <button type="button" className="btn btn--ghost btn--sm" onClick={load}>
            Try again
          </button>
        </EmptyState>
      )}

      {data && entries.length === 0 && (
        <div className="atlas-empty card">
          <div className="atlas-empty__icon">
            <BookMarked size={22} strokeWidth={1.6} />
          </div>
          <h2>{data.total === 0 ? 'No discoveries recorded yet.' : 'No entries match these filters.'}</h2>
          <p>
            {data.total === 0
              ? 'Run a discovery and it will be stored here with its certificate, architecture, evidence level and experiment history.'
              : 'Try clearing the search or switching the filter. Recorded runs are never hidden by the Atlas itself.'}
          </p>
          {data.total === 0 ? (
            <button type="button" className="btn btn--primary" onClick={onOpenDiscover}>
              Start the first discovery <ArrowRight size={14} />
            </button>
          ) : (
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => {
                setQuery('');
                setFilter('all');
              }}
            >
              Clear filters
            </button>
          )}
        </div>
      )}

      {entries.length > 0 && (
        <>
          <p className="atlas-count" aria-live="polite">
            Showing {entries.length} of {data?.total ?? entries.length} recorded run{entries.length === 1 ? '' : 's'}
          </p>
          <div className="atlas-grid">
            {entries.map((entry) => {
              const selected = compareIds.includes(entry.id);
              return (
                <article key={entry.id} className={cx('atlas-card', `tone-edge-${evidenceClass(entry)}`, entry.failed && 'is-failed')}>
                  <div className="atlas-card__top">
                    <div className="atlas-card__badges">
                      <span className="atlas-card__dot">
                        <AccentDot tone={entry.accent} size={7} /> {entry.family}
                      </span>
                      <ClassificationPill classification={entry.classification} />
                    </div>
                    <button
                      type="button"
                      className={cx('star-btn star-btn--sm', entry.starred && 'is-saved')}
                      onClick={() => toggleStar(entry)}
                      aria-pressed={entry.starred}
                      aria-label={entry.starred ? `Unstar ${entry.name}` : `Star ${entry.name}`}
                      title={entry.starred ? 'Starred' : 'Star this run'}
                    >
                      <Star size={15} fill={entry.starred ? 'currentColor' : 'none'} />
                    </button>
                  </div>

                  <h3 className="atlas-card__name">{entry.name}</h3>
                  <p className="atlas-card__desc">{entry.description}</p>

                  <div className="atlas-card__meta">
                    <span className="evidence-chip is-on">{entry.evidence_level}</span>
                    {entry.mode === 'counterfactual' && <span className="evidence-chip is-off">counterfactual</span>}
                    {!entry.include_latent && <span className="evidence-chip is-off">advertised-only</span>}
                    <span className="meta-chip">{relTime(entry.created_at)}</span>
                  </div>

                  {entry.architecture.sequence.length > 0 ? (
                    <div className="atlas-card__arch">
                      <Sequence ops={entry.architecture.sequence} small />
                      <span className="atlas-card__arch-meta">
                        {entry.architecture.node_count} operator{entry.architecture.node_count === 1 ? '' : 's'} ·{' '}
                        {entry.architecture.uses_latent ? 'uses latent role' : 'advertised contracts'}
                      </span>
                    </div>
                  ) : (
                    <p className="atlas-card__noarch">No candidate plan survived for this run — recorded as a negative result.</p>
                  )}

                  <div className="atlas-card__evidence">
                    <div>
                      <span className="mini-label">Cases</span>
                      <strong>
                        {entry.evidence.cases_passed}/{entry.evidence.cases_total}
                      </strong>
                    </div>
                    <div>
                      <span className="mini-label">Certificate</span>
                      <strong>
                        {entry.evidence.certificate_checks_passed}/{entry.evidence.certificate_checks_total}
                      </strong>
                    </div>
                    <div>
                      <span className="mini-label">Essential</span>
                      <strong>{entry.evidence.essential_components}</strong>
                    </div>
                    <div>
                      <span className="mini-label">Mutants rejected</span>
                      <strong>
                        {entry.evidence.mutants_rejected}/{entry.evidence.mutants_tested}
                      </strong>
                    </div>
                    <div>
                      <span className="mini-label">Wall time</span>
                      <strong>{formatMs(entry.experiment_history.total_ms)}</strong>
                    </div>
                    <div>
                      <span className="mini-label">DNA</span>
                      <strong className="atlas-card__dna">
                        <Dna size={12} /> {entry.dna_code}
                      </strong>
                    </div>
                  </div>

                  {entry.architecture.component_names.length > 0 && (
                    <div className="atlas-card__components">
                      {entry.architecture.components.slice(0, 8).map((c) => (
                        <button
                          key={`${entry.id}-${c.op_key}`}
                          type="button"
                          className={cx('atlas-comp', c.is_latent && 'is-latent')}
                          onClick={() => onOpenComponent?.(c.component_id)}
                          title={`Open ${c.name} in the capability map`}
                        >
                          {c.is_latent && <span aria-hidden>✦</span>}
                          {c.name}
                        </button>
                      ))}
                    </div>
                  )}

                  {entry.limitations.length > 0 && (
                    <details className="atlas-card__limits">
                      <summary>Recorded limitations ({entry.limitations.length})</summary>
                      <ul>
                        {entry.limitations.map((l, i) => (
                          <li key={i}>{l}</li>
                        ))}
                      </ul>
                    </details>
                  )}

                  <div className="atlas-card__history">
                    <span>
                      {entry.experiment_history.runs_for_goal} recorded run{entry.experiment_history.runs_for_goal === 1 ? '' : 's'} for this
                      goal · position #{entry.experiment_history.sequence_index}
                    </span>
                    <span title={clockTime(entry.created_at)}>{clockTime(entry.completed_at || entry.created_at)}</span>
                  </div>

                  <AtlasNoteEditor entry={entry} onSaved={(patch) => patchEntry(entry.id, patch)} />

                  <div className="atlas-card__actions">
                    <button type="button" className="btn btn--primary btn--sm" onClick={() => onOpenRun(entry.id)}>
                      Open in studio <ArrowRight size={13} />
                    </button>
                    <label className={cx('atlas-compare-toggle', selected && 'is-selected')}>
                      <input type="checkbox" checked={selected} onChange={() => toggleCompare(entry.id)} />
                      <GitCompareArrows size={13} /> Compare
                    </label>
                  </div>
                </article>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
