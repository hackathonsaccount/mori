import { useCallback, useMemo, useState } from 'react';
import {
  ArrowRight,
  Beaker,
  Check,
  CircleAlert,
  FlaskConical,
  GitCompareArrows,
  Info,
  Play,
  RotateCcw,
  Sparkles,
  TriangleAlert,
  X,
} from 'lucide-react';
import type { CounterfactualPrediction, CounterfactualRunResponse, RunRecord } from '../../types';
import { postJSON } from '../../api';
import { cx, formatMetricValue, shortDigest } from '../../lib';
import { useUi } from '../../ui';
import { EmptyState, Eyebrow, Spinner, VerifiedBadge } from '../Bits';

export default function CounterfactualLab({
  run,
  onOpenRun,
  onRestore,
}: {
  run: RunRecord;
  onOpenRun: (runId: string) => void;
  onRestore: () => void;
}) {
  const { notify } = useUi();
  const primary = run.candidates[0] ?? null;
  const essential = run.ablation?.essential_components ?? [];
  const components = useMemo(() => {
    const map = new Map<string, { id: string; name: string; family: string; latent: boolean; essential: boolean; used: number }>();
    for (const c of run.candidates) {
      for (const n of c.nodes) {
        const existing = map.get(n.component_id);
        if (existing) {
          existing.used += 1;
          existing.essential = existing.essential || essential.includes(n.component_id);
          continue;
        }
        map.set(n.component_id, {
          id: n.component_id,
          name: n.title,
          family: n.family,
          latent: n.is_latent,
          essential: essential.includes(n.component_id),
          used: 1,
        });
      }
    }
    return [...map.values()].sort((a, b) => Number(b.essential) - Number(a.essential) || a.name.localeCompare(b.name));
  }, [essential, run.candidates]);

  const [excluded, setExcluded] = useState<string[]>([]);
  const [includeLatent, setIncludeLatent] = useState(run.include_latent !== false);
  const [predicting, setPredicting] = useState(false);
  const [prediction, setPrediction] = useState<CounterfactualPrediction | null>(null);
  const [predictError, setPredictError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [result, setResult] = useState<CounterfactualRunResponse | null>(null);

  const toggle = (id: string) => {
    setExcluded((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : prev.length >= 20 ? prev : [...prev, id]));
    setPrediction(null);
    setResult(null);
  };

  const predict = useCallback(async () => {
    setPredicting(true);
    setPredictError(null);
    try {
      const data = await postJSON<CounterfactualPrediction>('/api/counterfactual/predict', {
        run_id: run.id,
        exclude_components: excluded,
        include_latent: includeLatent,
      });
      setPrediction(data);
    } catch (err) {
      setPredictError(err instanceof Error ? err.message : String(err));
    } finally {
      setPredicting(false);
    }
  }, [excluded, includeLatent, run.id]);

  const runReal = useCallback(async () => {
    setRunning(true);
    setRunError(null);
    setResult(null);
    try {
      const data = await postJSON<CounterfactualRunResponse>('/api/counterfactual', {
        base_run_id: run.id,
        exclude_components: excluded,
        include_latent: includeLatent,
      });
      setResult(data);
      notify('Fresh counterfactual run recorded');
    } catch (err) {
      setRunError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  }, [excluded, includeLatent, notify, run.id]);

  const noChange = excluded.length === 0 && includeLatent;
  const essentialSelected = excluded.filter((x) => essential.includes(x));

  return (
    <div className="cflab">
      <div className="cflab__head">
        <div>
          <Eyebrow>Counterfactual laboratory</Eyebrow>
          <h2>Change one condition. See what survives.</h2>
          <p>
            A prediction cites evidence already recorded in this run. A real experiment re-executes the whole pipeline — planner,
            isolated worker, oracles and adversarial proof — with the changed library.
          </p>
        </div>
        <div className="cflab__source">
          <span className="mini-label">Base run</span>
          <code>{run.id}</code>
          <span>{run.candidates.length} candidate(s) · {run.classification}</span>
        </div>
      </div>

      <div className="cflab__grid">
        <section className="cflab__panel">
          <div className="cflab__panel-head">
            <FlaskConical size={16} />
            <div>
              <h3>Experiment condition</h3>
              <p>Remove one or more components, or disable latent roles for an advertised-only search.</p>
            </div>
          </div>

          <div className="cflab__latent-row">
            <label className="switch-row">
              <input type="checkbox" checked={includeLatent} onChange={(e) => { setIncludeLatent(e.target.checked); setPrediction(null); setResult(null); }} />
              <span className="switch" aria-hidden />
              <span>
                <strong>Allow latent roles</strong>
                <span>When off, the planner only searches advertised contracts.</span>
              </span>
            </label>
            {!includeLatent && <span className="cflab__mode-chip">advertised-only</span>}
          </div>

          <div className="cflab__select-head">
            <span className="mini-label">Remove components ({excluded.length}/20)</span>
            <div className="cflab__select-actions">
              <button type="button" className="text-btn" onClick={() => setExcluded(essential.slice(0, 20))}>
                Select all essential
              </button>
              <button type="button" className="text-btn" onClick={() => setExcluded([])} disabled={excluded.length === 0}>
                Clear
              </button>
            </div>
          </div>

          <div className="cflab__components">
            {components.map((c) => {
              const checked = excluded.includes(c.id);
              return (
                <label key={c.id} className={cx('cflab__component', checked && 'is-checked', c.essential && 'is-essential')}>
                  <input type="checkbox" checked={checked} onChange={() => toggle(c.id)} />
                  <span className="cflab__check" aria-hidden>{checked && <Check size={11} strokeWidth={3} />}</span>
                  <span className="cflab__component-main">
                    <strong>{c.name}</strong>
                    <code>{c.id}</code>
                  </span>
                  {c.latent && <span className="cflab__tag is-latent"><Sparkles size={10} /> latent</span>}
                  {c.essential && <span className="cflab__tag is-essential">essential</span>}
                  <span className="cflab__tag">{c.family}</span>
                </label>
              );
            })}
            {components.length === 0 && <p className="cflab__empty">No candidate components were recorded.</p>}
          </div>

          <div className="cflab__condition-summary">
            <Info size={13} />
            <p>
              {noChange
                ? 'Choose at least one component to remove, or turn off latent roles. A counterfactual needs a changed condition.'
                : includeLatent
                  ? `Fresh run will remove ${excluded.length} component${excluded.length === 1 ? '' : 's'}${essentialSelected.length ? ` (${essentialSelected.length} essential)` : ''}.`
                  : `Fresh run will search advertised contracts only${excluded.length ? ` and remove ${excluded.length} component(s)` : ''}.`}
            </p>
          </div>

          <div className="cflab__actions">
            <button type="button" className="btn btn--ghost" onClick={predict} disabled={predicting || noChange}>
              {predicting ? <Spinner size={14} /> : <Beaker size={14} />}
              Predict from recorded evidence
            </button>
            <button type="button" className="btn btn--primary" onClick={runReal} disabled={running || noChange}>
              {running ? <Spinner size={14} /> : <Play size={14} />}
              {running ? 'Executing fresh run…' : 'Run experiment for real'}
            </button>
          </div>
          <p className="cflab__honesty">
            Predictions never execute code. Real experiments persist a new run in the Atlas and may take a few seconds.
          </p>
        </section>

        <section className="cflab__results">
          <div className={cx('cflab__result-block', prediction && 'has-result')}>
            <div className="cflab__result-head">
              <span className={cx('result-badge', 'is-prediction')}>
                <Beaker size={12} /> Prediction · no new execution
              </span>
              {prediction && (
                <span className={cx('cflab__confidence', prediction.prediction.confidence === 'recorded_test' ? 'is-tested' : 'is-supported')}>
                  {prediction.prediction.confidence.replace(/_/g, ' ')}
                </span>
              )}
            </div>
            {predictError && (
              <div className="cflab__error">
                <TriangleAlert size={14} /> {predictError}
              </div>
            )}
            {prediction ? (
              <div className="cflab__prediction">
                <div className="cflab__pred-class">
                  <span className="mini-label">Predicted classification</span>
                  <strong>{prediction.prediction.classification.replace(/_/g, ' ')}</strong>
                </div>
                <p className="cflab__basis">{prediction.prediction.basis}</p>
                <div className="cflab__pred-flags">
                  <span className={cx('result-flag', prediction.tested ? 'is-ok' : 'is-warn')}>
                    {prediction.tested ? <Check size={11} /> : <CircleAlert size={11} />}
                    {prediction.tested ? 'Backed by a recorded test' : 'Not directly tested'}
                  </span>
                  <span className={cx('result-flag', prediction.fresh_experiment ? 'is-ok' : 'is-neutral')}>
                    {prediction.fresh_experiment ? 'fresh execution' : 'recorded evidence only'}
                  </span>
                </div>
                {prediction.recorded_evidence && (
                  <div className="cflab__evidence">
                    <span className="mini-label">Recorded evidence</span>
                    <dl>
                      {Object.entries(prediction.recorded_evidence).map(([k, v]) => (
                        <div key={k}>
                          <dt>{k.replace(/_/g, ' ')}</dt>
                          <dd>{formatMetricValue(v)}</dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                )}
              </div>
            ) : (
              <p className="cflab__placeholder">
                Choose a condition, then ask for a prediction. MORI will tell you whether it rests on an actual recorded ablation or is
                only supported by the advertised-only closure check.
              </p>
            )}
          </div>

          <div className={cx('cflab__result-block', result && 'has-result')}>
            <div className="cflab__result-head">
              <span className={cx('result-badge', 'is-experiment')}>
                <Play size={12} /> Real experiment · fresh execution
              </span>
              {result && <span className="result-flag is-ok"><Check size={11} /> recorded</span>}
            </div>
            {runError && (
              <div className="cflab__error">
                <TriangleAlert size={14} /> {runError}
              </div>
            )}
            {result ? (
              <div className="cflab__real-result">
                <div className="cflab__new-run">
                  <div>
                    <span className="mini-label">Fresh run</span>
                    <code>{result.run.id}</code>
                  </div>
                  <VerifiedBadge verified={result.run.classification !== 'no_viable_capability'} label={result.run.classification.replace(/_/g, ' ')} />
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => onOpenRun(result.run.id)}>
                    Open studio <ArrowRight size={13} />
                  </button>
                </div>
                {result.comparison && (
                  <div className="cflab__comparison">
                    <div className="cflab__verdict">
                      <GitCompareArrows size={15} />
                      <strong>{result.comparison.verdict}</strong>
                    </div>
                    <table className="compare-table">
                      <thead>
                        <tr>
                          <th scope="col">Condition</th>
                          <th scope="col">Base</th>
                          <th scope="col">Counterfactual</th>
                          <th scope="col">Changed</th>
                        </tr>
                      </thead>
                      <tbody>
                        {result.comparison.rows.map((row) => (
                          <tr key={row.label} className={row.changed ? 'is-changed' : undefined}>
                            <th scope="row">{row.label}</th>
                            <td>{row.a}</td>
                            <td>{row.b}</td>
                            <td>{row.changed ? <span className="result-flag is-warn">changed</span> : <span className="result-flag is-neutral">same</span>}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    <p className="cflab__note">{result.comparison.note}</p>
                  </div>
                )}
              </div>
            ) : running ? (
              <div className="cflab__running">
                <Spinner size={18} />
                <div>
                  <strong>Running the full pipeline again</strong>
                  <span>Planning, isolated execution, adversarial checks and certification. This is a real new run.</span>
                </div>
              </div>
            ) : (
              <p className="cflab__placeholder">
                A real experiment creates a new persisted run. The base run is never modified; the comparison is computed from both
                recorded outcomes.
              </p>
            )}
          </div>

          {run.classification === 'no_viable_capability' && (
            <div className="cflab__restore">
              <RotateCcw size={15} />
              <div>
                <strong>This run is already a negative result.</strong>
                <p>Restore the full library to re-test the original capability, or choose a different exclusion to isolate another component.</p>
              </div>
              <button type="button" className="btn btn--ghost btn--sm" onClick={onRestore}>
                Restore &amp; re-run
              </button>
            </div>
          )}
        </section>
      </div>

      <div className="cflab__scope">
        <X size={13} />
        <p>
          Counterfactual outcomes are only meaningful relative to this goal contract and the declared component library. Removing an
          unused component may change nothing; that is a real result too.
        </p>
      </div>
    </div>
  );
}
