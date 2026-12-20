import { useCallback, useEffect, useState } from 'react';
import {
  Blocks,
  CheckCircle2,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Upload,
  XCircle,
} from 'lucide-react';
import { getJSON, postJSON } from '../api';
import { cx } from '../lib';
import { EmptyState, Eyebrow, Spinner, TypeChip } from './Bits';

interface StudioPort {
  name: string;
  type: string;
  description?: string;
  role?: string;
  requires?: string[];
  provides?: string[];
}

interface StudioDefinition {
  id: string;
  name: string;
  family: string;
  stage: string;
  summary: string;
  inputs: StudioPort[];
  outputs: StudioPort[];
  effects: string[];
  contribution: string;
  preconditions?: string[];
  postconditions?: string[];
  constraints?: string[];
  side_effects?: string[];
  permissions?: string[];
  failure_modes?: string[];
  verification?: string[];
  determinism?: string;
  pure?: boolean;
  params?: Record<string, unknown>;
  tags?: string[];
  cost_units?: number;
  latency_ms?: number;
  reliability?: number;
  trusted_callable?: string | null;
  notes?: string;
}

interface RegistrationRecord {
  schema?: string;
  registration_id: string;
  id: string;
  name: string;
  status: string;
  registration_state?: string;
  executable: boolean;
  registered_in_live_registry: boolean;
  status_reason?: string;
  explanation?: string;
  trusted_callable?: string | null;
  trusted_callable_resolved?: boolean;
  worker_sandbox_available?: boolean;
  definition: StudioDefinition;
  preview?: Record<string, unknown>;
  validation?: { ok: boolean; errors: string[]; warnings: string[] };
  created_at?: string;
  updated_at?: string;
  live_registry_components?: number;
}

interface StudioCatalog {
  schema: string;
  declared_library_components: number;
  registration_count: number;
  registrations: RegistrationRecord[];
  trusted_callables_in_process: string[];
  allowed_stages: string[];
  allowed_top_level_fields: string[];
  forbidden_fields: string[];
  rules: string[];
  unavailable_measurements: Record<string, { status: string; reason: string }>;
}

interface ValidationResult {
  ok: boolean;
  errors: string[];
  warnings: string[];
  normalized?: StudioDefinition | null;
}

interface SubmitResult {
  ok: boolean;
  schema?: string;
  errors: string[];
  warnings: string[];
  record: RegistrationRecord | null;
  executable: boolean;
  registered_in_live_registry: boolean;
}

interface ActivateResult {
  ok: boolean;
  activated: boolean;
  reason?: string | null;
  record?: RegistrationRecord;
  executable: boolean;
  registered_in_live_registry: boolean;
}

const TEMPLATE: StudioDefinition = {
  id: 'example_row_counter',
  name: 'Example Row Counter',
  family: 'Data',
  stage: 'shape',
  summary: 'Counts the rows of a supplied table without side effects.',
  inputs: [
    {
      name: 'raw',
      type: 'Table<Row>',
      description: 'Input table of rows.',
      requires: ['tabular'],
    },
  ],
  outputs: [
    {
      name: 'count',
      type: 'Count',
      description: 'Number of rows in the supplied table.',
      provides: ['row_count'],
    },
  ],
  effects: ['produces_row_count'],
  contribution: 'Deterministic row count for tables supplied by earlier stages.',
  permissions: ['read supplied inputs only'],
  side_effects: ['none — pure computation on supplied values'],
  determinism: 'deterministic',
  pure: true,
  trusted_callable: 'example.row_count',
  tags: ['example', 'metadata-only'],
};

export default function OpenStudio() {
  const [catalog, setCatalog] = useState<StudioCatalog | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [draft, setDraft] = useState(() => JSON.stringify(TEMPLATE, null, 2));
  const [parseError, setParseError] = useState<string | null>(null);
  const [validation, setValidation] = useState<ValidationResult | null>(null);
  const [submitResult, setSubmitResult] = useState<SubmitResult | null>(null);
  const [busy, setBusy] = useState<'validate' | 'submit' | 'activate' | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [activation, setActivation] = useState<Record<string, ActivateResult>>({});

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const data = await getJSON<StudioCatalog>('/api/open-studio');
      setCatalog(data);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const parseDraft = (): unknown | null => {
    try {
      const parsed = JSON.parse(draft);
      setParseError(null);
      return parsed;
    } catch (err) {
      setParseError(err instanceof Error ? err.message : String(err));
      setValidation(null);
      setSubmitResult(null);
      return null;
    }
  };

  const validate = async () => {
    const parsed = parseDraft();
    if (parsed === null) return;
    setBusy('validate');
    setActionError(null);
    setSubmitResult(null);
    try {
      const res = await postJSON<ValidationResult>('/api/open-studio/validate', { definition: parsed });
      setValidation(res);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const submit = async () => {
    const parsed = parseDraft();
    if (parsed === null) return;
    setBusy('submit');
    setActionError(null);
    try {
      const res = await postJSON<SubmitResult>('/api/open-studio/registrations', { definition: parsed });
      setSubmitResult(res);
      setValidation({ ok: res.ok, errors: res.errors, warnings: res.warnings });
      await load();
    } catch (err) {
      setSubmitResult(null);
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const activate = async (id: string) => {
    setBusy('activate');
    setActionError(null);
    try {
      const res = await postJSON<ActivateResult>(
        `/api/open-studio/registrations/${encodeURIComponent(id)}/activate`,
        {},
      );
      setActivation((prev) => ({ ...prev, [id]: res }));
      await load();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const resetTemplate = () => {
    setDraft(JSON.stringify(TEMPLATE, null, 2));
    setValidation(null);
    setSubmitResult(null);
    setParseError(null);
    setActionError(null);
  };

  return (
    <div className="page-shell page-shell--wide m2-page">
      <header className="page-head m2-head">
        <div>
          <Eyebrow>
            <Blocks size={12} /> Open Discovery Studio
          </Eyebrow>
          <h1>
            Declare a component. <em>Never</em> upload its code.
          </h1>
          <p>
            Open Studio accepts declarative JSON definitions with typed ports, contracts, effects and permissions. A valid
            definition is persisted as <code>unregistered_not_executable</code>. Nothing becomes executable from JSON alone:
            activation requires a trusted Python callable supplied in process by an explicit allowlist, and the isolated worker
            imports only the declared library.
          </p>
        </div>
        <div className="page-head__actions">
          <button type="button" className="btn btn--ghost btn--sm" onClick={load} disabled={loading || busy !== null}>
            {loading ? <Spinner size={14} /> : <RefreshCw size={14} />} Refresh
          </button>
        </div>
      </header>

      {loadError && (
        <div className="m2-error card">
          <ShieldAlert size={16} />
          <div>
            <strong>Open Studio catalogue unavailable.</strong>
            <span>{loadError}</span>
          </div>
        </div>
      )}

      {catalog && (
        <div className="m2-stat-grid" aria-label="Open Studio summary">
          <div className="m2-stat">
            <span className="m2-stat__val">{catalog.declared_library_components}</span>
            <span className="m2-stat__label">declared library components</span>
          </div>
          <div className="m2-stat">
            <span className="m2-stat__val">{catalog.registration_count}</span>
            <span className="m2-stat__label">open studio registrations</span>
          </div>
          <div className="m2-stat">
            <span className="m2-stat__val">{catalog.trusted_callables_in_process.length}</span>
            <span className="m2-stat__label">trusted callables in process</span>
          </div>
          <div className="m2-stat">
            <span className="m2-stat__val">{catalog.forbidden_fields.length}</span>
            <span className="m2-stat__label">forbidden code/callable fields</span>
          </div>
        </div>
      )}

      <div className="m2-studio-grid">
        <section className="card m2-section m2-studio-form">
          <div className="m2-section-head">
            <div>
              <Eyebrow>
                <Upload size={12} /> Declarative definition
              </Eyebrow>
              <h2>Submit or validate a JSON component</h2>
            </div>
            <button type="button" className="text-btn" onClick={resetTemplate}>
              Reset example
            </button>
          </div>
          <p className="m2-small m2-muted">
            Ids must be lowercase snake_case and cannot collide with the declared library or an existing registration. Ports are
            ground type expressions such as <code>Table&lt;Row&gt;</code>. Fields like <code>code</code>, <code>source</code>,{' '}
            <code>module</code>, <code>command</code> and <code>callable</code> are rejected structurally.
          </p>
          <label className="m2-field-label" htmlFor="open-studio-json">
            Component definition (JSON)
          </label>
          <textarea
            id="open-studio-json"
            className="m2-json"
            spellCheck={false}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            rows={22}
          />
          {parseError && (
            <div className="m2-inline-error">
              <XCircle size={14} /> JSON parse error: {parseError}
            </div>
          )}
          <div className="m2-form-actions">
            <button type="button" className="btn btn--ghost btn--sm" onClick={validate} disabled={busy !== null}>
              {busy === 'validate' ? <Spinner size={14} /> : <ShieldCheck size={14} />} Validate definition
            </button>
            <button type="button" className="btn btn--primary btn--sm" onClick={submit} disabled={busy !== null}>
              {busy === 'submit' ? <Spinner size={14} /> : <Upload size={14} />} Submit as unregistered
            </button>
          </div>
          {actionError && (
            <div className="m2-inline-error">
              <XCircle size={14} /> {actionError}
            </div>
          )}
          {validation && (
            <div className={cx('m2-result-box', validation.ok ? 'is-ok' : 'is-bad')}>
              <div className="m2-result-box__head">
                {validation.ok ? <CheckCircle2 size={15} /> : <XCircle size={15} />}
                <strong>{validation.ok ? 'Validation passed' : 'Validation rejected'}</strong>
              </div>
              {validation.errors.length > 0 && (
                <ul className="m2-bullets">
                  {validation.errors.map((e, i) => (
                    <li key={i}>{e}</li>
                  ))}
                </ul>
              )}
              {validation.warnings.length > 0 && (
                <ul className="m2-bullets m2-warn-list">
                  {validation.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {submitResult?.record && (
            <div className="m2-result-box is-ok">
              <div className="m2-result-box__head">
                <CheckCircle2 size={15} />
                <strong>
                  Stored as {submitResult.record.registration_id} · {submitResult.record.status.replace(/_/g, ' ')}
                </strong>
              </div>
              <p className="m2-small">
                executable: <strong>{submitResult.record.executable ? 'yes' : 'no'}</strong> · registered in live registry:{' '}
                <strong>{submitResult.record.registered_in_live_registry ? 'yes' : 'no'}</strong> · reason:{' '}
                <code>{submitResult.record.status_reason ?? '—'}</code>
              </p>
            </div>
          )}
        </section>

        <aside className="m2-studio-side">
          <section className="card m2-section">
            <Eyebrow>Trust boundary</Eyebrow>
            <h2 className="m2-side-title">What the boundary guarantees</h2>
            <ul className="m2-rule-list">
              {(catalog?.rules ?? []).map((rule, i) => (
                <li key={i}>{rule}</li>
              ))}
            </ul>
          </section>

          {catalog && (
            <section className="card m2-section">
              <Eyebrow>Contract surface</Eyebrow>
              <div className="m2-side-group">
                <span className="m2-mini-label">Allowed stages</span>
                <div className="m2-tag-row">
                  {catalog.allowed_stages.map((s) => (
                    <span key={s} className="meta-chip meta-chip--mono">
                      {s}
                    </span>
                  ))}
                </div>
              </div>
              <div className="m2-side-group">
                <span className="m2-mini-label">Allowed top-level fields</span>
                <div className="m2-tag-row">
                  {catalog.allowed_top_level_fields.map((f) => (
                    <code key={f} className="m2-small-code">
                      {f}
                    </code>
                  ))}
                </div>
              </div>
              <div className="m2-side-group">
                <span className="m2-mini-label">Rejected code / callable keys</span>
                <div className="m2-tag-row">
                  {catalog.forbidden_fields.map((f) => (
                    <code key={f} className="m2-small-code m2-small-code--bad">
                      {f}
                    </code>
                  ))}
                </div>
              </div>
              <div className="m2-side-group">
                <span className="m2-mini-label">Unavailable by design</span>
                {Object.entries(catalog.unavailable_measurements).map(([k, v]) => (
                  <div key={k} className="m2-unavailable">
                    <strong>{k}</strong> · {v.status}: {v.reason}
                  </div>
                ))}
              </div>
            </section>
          )}
        </aside>
      </div>

      <section className="m2-section m2-registrations-section">
        <div className="m2-section-head">
          <div>
            <Eyebrow>Registrations</Eyebrow>
            <h2>Validated definitions stored in this library</h2>
          </div>
          {catalog && (
            <span className="m2-mini-label">
              trusted callables in process:{' '}
              {catalog.trusted_callables_in_process.length ? catalog.trusted_callables_in_process.join(', ') : 'none'}
            </span>
          )}
        </div>
        {loading && !catalog && (
          <div className="m2-loading">
            <Spinner size={16} /> Loading registrations…
          </div>
        )}
        {catalog && catalog.registrations.length === 0 && !loading && (
          <EmptyState title="No Open Studio registrations yet.">
            Submit a declarative definition from the editor above. It will be validated, stored as unregistered and not executable
            until trusted code attaches a callable.
          </EmptyState>
        )}
        {catalog && catalog.registrations.length > 0 && (
          <div className="m2-reg-grid">
            {catalog.registrations.map((rec) => {
              const act = activation[rec.registration_id] ?? (rec.executable ? null : undefined);
              return (
                <article key={rec.registration_id} className="card m2-reg-card">
                  <div className="m2-card-top">
                    <div className="m2-card-top__main">
                      <span className="m2-kicker">{rec.definition?.family} · {rec.definition?.stage}</span>
                      <span className="m2-component">{rec.name}</span>
                    </div>
                    <span className={cx('m2-status', rec.executable ? 'm2-status--verified' : 'm2-status--checked')}>
                      {rec.status.replace(/_/g, ' ')}
                    </span>
                  </div>
                  <div className="m2-op-key">
                    <span className="m2-mini-label">Registration id</span>
                    <code>{rec.registration_id}</code>
                  </div>
                  <p className="m2-small">{rec.definition?.summary}</p>
                  <div className="m2-contract-grid">
                    <div>
                      <div className="m2-mini-label">Inputs</div>
                      {(rec.definition?.inputs ?? []).map((p) => (
                        <div key={p.name} className="m2-port-row">
                          <code className="m2-port-name">{p.name}</code>
                          <TypeChip type={p.type} small />
                        </div>
                      ))}
                    </div>
                    <div>
                      <div className="m2-mini-label">Outputs</div>
                      {(rec.definition?.outputs ?? []).map((p) => (
                        <div key={p.name} className="m2-port-row">
                          <code className="m2-port-name">{p.name}</code>
                          <TypeChip type={p.type} small />
                        </div>
                      ))}
                    </div>
                  </div>
                  <div className="m2-facts">
                    <div>
                      <span className="m2-mini-label">Executable</span>
                      <strong>{rec.executable ? 'yes' : 'no'}</strong>
                    </div>
                    <div>
                      <span className="m2-mini-label">Live registry</span>
                      <strong>{rec.registered_in_live_registry ? 'yes' : 'no'}</strong>
                    </div>
                    <div>
                      <span className="m2-mini-label">Trusted callable</span>
                      <code>{rec.trusted_callable ?? 'none declared'}</code>
                    </div>
                    <div>
                      <span className="m2-mini-label">Worker sandbox</span>
                      <strong>{rec.worker_sandbox_available ? 'available' : 'not available'}</strong>
                    </div>
                  </div>
                  <div className="m2-reg-reason">
                    <span className="m2-mini-label">Status reason</span>
                    <code>{rec.status_reason ?? '—'}</code>
                    {rec.explanation && <p className="m2-small m2-muted">{rec.explanation}</p>}
                  </div>
                  <div className="m2-form-actions">
                    <button
                      type="button"
                      className="btn btn--ghost btn--sm"
                      onClick={() => activate(rec.registration_id)}
                      disabled={busy !== null}
                      title="Attempt the trusted in-process activation path; JSON cannot supply a callable"
                    >
                      {busy === 'activate' ? <Spinner size={14} /> : <Play size={14} />} Attempt trusted activation
                    </button>
                  </div>
                  {act && (
                    <div className={cx('m2-result-box', act.ok ? 'is-ok' : 'is-bad')}>
                      <div className="m2-result-box__head">
                        {act.ok ? <CheckCircle2 size={15} /> : <ShieldAlert size={15} />}
                        <strong>{act.ok ? 'Activated in process' : 'Not activated'}</strong>
                      </div>
                      <p className="m2-small">{act.reason ?? act.record?.explanation ?? 'No trusted callable was resolved.'}</p>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
