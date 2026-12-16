import { useEffect, useState } from 'react';
import { ArrowRight, ArrowUpRight, BookOpen, Check, ExternalLink, Sparkles, X } from 'lucide-react';
import type { MethodPayload } from '../types';
import { getJSON } from '../api';
import { cx } from '../lib';
import { Eyebrow, Spinner } from './Bits';

const FALLBACK: MethodPayload = {
  tagline: 'Discover what becomes possible.',
  definition:
    'A capability is certified as emergent relative to the declared component library when a synthesised composition passes visible, held-out and adversarial validation; no single operator binds the raw inputs to the goal outputs; no advertised-only composition survives validation; every component used by the verified plan is necessary under leave-one-out ablation; and the result reproduces bit-for-bit in a fresh isolated worker, while the validator rejects deliberately corrupted outputs.',
  not_claimed: [
    'Not world-first novelty: emergence is always relative to the declared library.',
    'Not general natural-language understanding: the entry point matches four formal goal contracts.',
    'Not neural program synthesis: the engine searches a typed operator space; any LLM baseline is measured separately.',
    'Not unrestricted code execution: plans are declarative DAGs of registered operators run in a guarded worker.',
  ],
  pipeline: [],
  classification: {},
  references: [],
};

export default function Method({
  onOpenDiscover,
  onOpenMap,
  onOpenBenchmark,
}: {
  onOpenDiscover: () => void;
  onOpenMap: () => void;
  onOpenBenchmark: () => void;
}) {
  const [payload, setPayload] = useState<MethodPayload | null>(null);

  useEffect(() => {
    let alive = true;
    getJSON<MethodPayload>('/api/method')
      .then((p) => {
        if (alive) setPayload(p);
      })
      .catch(() => {
        if (alive) setPayload(FALLBACK);
      });
    return () => {
      alive = false;
    };
  }, []);

  const p = payload ?? FALLBACK;

  return (
    <article className="method-page">
      <header className="method-hero">
        <div className="page-shell">
          <div className="hero__eyebrow">
            <span className="hero__rule" />
            <Eyebrow>The method</Eyebrow>
            <span className="hero__rule" />
          </div>
          <h1 className="method-hero__title">
            Certifying what a library can do
            <br />
            <em>that none of its parts can.</em>
          </h1>
          <p className="method-hero__lede">
            Tool-composition systems usually check whether a workflow works. MORI asks a stricter question: is this outcome
            unavailable to any single component and to any composition of advertised contracts — and is every stage actually
            necessary? Here is the definition, the mechanism, and the limits, stated plainly.
          </p>
          <div className="method-hero__toc">
            <a href="#gap">01 The gap</a>
            <a href="#definition">02 Definition</a>
            <a href="#lanes">03 Two lanes</a>
            <a href="#pipeline">04 Pipeline</a>
            <a href="#classification">05 Classification</a>
            <a href="#limits">06 Not claimed</a>
            <a href="#references">07 References</a>
          </div>
        </div>
      </header>

      <div className="page-shell method-body">
        {/* 01 GAP */}
        <section id="gap" className="method-section">
          <div className="method-section__side">
            <span className="method-num">01</span>
            <Eyebrow>The gap</Eyebrow>
          </div>
          <div className="method-section__main">
            <h2>Composition is not the same as emergence.</h2>
            <p className="method-lede">
              There is a rich literature on assembling services, tools and agents. What it rarely does is prove that the assembled
              result is something <em>new</em> relative to the parts.
            </p>
            <div className="method-prose">
              <p>
                Classical web-service composition plans over typed inputs and outputs, preconditions and effects — from OWL-S and
                PDDL planners to SEMAPLAN's semantic matching and the broader survey work of Rao and Su. Modern agent systems
                extend the idea to thousands of real APIs: ToolLLM / ToolBench trains and evaluates tool use over 16,000+ APIs,
                workflow search methods such as AFlow and ADAS optimise agentic pipelines, and program-search methods such as
                FunSearch discover genuinely new constructions. LLM+P even hands planning to a formal solver. The Model Context
                Protocol standardises how tools are advertised to models.
              </p>
              <p>
                Almost all of these systems share one success criterion: <em>the workflow runs and produces the right answer</em>.
                That leaves three questions unasked. First, could one component have done it alone? Second, could a conventional
                composition of the tools as they are <em>advertised</em> have done it? Third, if the plan works, is every stage
                doing necessary work — or is part of the chain decorative?
              </p>
              <p>
                Synthesis-by-examples and syntax-guided synthesis give us the vocabulary for the missing standard: a candidate is
                only a capability claim if it is backed by a machine-checked obligation. MORI brings that discipline to component
                libraries. It treats every component as a pair of contracts: what it advertises, and — when the implementation
                genuinely soundly supports it — a latent role it was not advertised for.
              </p>
            </div>
          </div>
        </section>

        {/* 02 DEFINITION */}
        <section id="definition" className="method-section">
          <div className="method-section__side">
            <span className="method-num">02</span>
            <Eyebrow>Operational definition</Eyebrow>
          </div>
          <div className="method-section__main">
            <h2>What “emergent” means here, precisely.</h2>
            <blockquote className="method-quote">{p.definition}</blockquote>
            <div className="def-grid">
              <div className="def-card">
                <span className="def-card__num">1</span>
                <h4>Passes what it cannot see</h4>
                <p>
                  Every candidate is executed in a fresh worker over visible, held-out and adversarial cases and judged by an
                  independent oracle. Passing the visible examples is never enough.
                </p>
              </div>
              <div className="def-card">
                <span className="def-card__num">2</span>
                <h4>Not a single component</h4>
                <p>The proof lab indexes every operator against the raw inputs and goal outputs. If any singleton binds, the composition is not emergent.</p>
              </div>
              <div className="def-card">
                <span className="def-card__num">3</span>
                <h4>Not advertised-only</h4>
                <p>
                  The same planner runs with latent roles disabled. If any advertised-only plan survives validation, the result is
                  classified <code>composed</code>, not latent.
                </p>
              </div>
              <div className="def-card">
                <span className="def-card__num">4</span>
                <h4>Every part necessary</h4>
                <p>
                  Leave-one-out ablation removes each component in turn and re-runs the live search. If a verified replacement
                  exists without it, the component is redundant — and the certificate says so.
                </p>
              </div>
              <div className="def-card">
                <span className="def-card__num">5</span>
                <h4>Reproducible and audited</h4>
                <p>
                  The verified plan is replayed from scratch in a second worker and hashes must match case by case. Separately, the
                  validator is fed deliberately corrupted outputs to confirm it rejects them.
                </p>
              </div>
              <div className="def-card def-card--note">
                <span className="def-card__num">*</span>
                <h4>Relative to the library</h4>
                <p>
                  “Emergent” is a relation between a goal and a declared library. A bigger library may contain a simpler route.
                  MORI never claims world-first novelty.
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* 03 LANES */}
        <section id="lanes" className="method-section">
          <div className="method-section__side">
            <span className="method-num">03</span>
            <Eyebrow>Mechanism</Eyebrow>
          </div>
          <div className="method-section__main">
            <h2>Two lanes over the same implementation.</h2>
            <p className="method-lede">
              The novel ingredient is small and auditable: a component may declare a second, off-label role for the algorithm it
              already implements — with its own typed ports, guarantee, rationale and assumptions.
            </p>
            <div className="lanes">
              <div className="lane-card lane-card--surface">
                <div className="lane-card__tag">Surface contract</div>
                <h3>What the component is for.</h3>
                <p>
                  Typed inputs and outputs, quality preconditions and effects, constraints, cost, latency, reliability, permissions
                  and known failure modes. This is everything a conventional tool registry would publish.
                </p>
                <ul className="lane-list">
                  <li>
                    <Check size={13} /> <code>viterbi_decode: Sequence[Observation] → Sequence[State]</code>
                  </li>
                  <li>
                    <Check size={13} /> <code>knapsack_cargo_planner: CargoManifest → PackingPlan</code>
                  </li>
                  <li>
                    <Check size={13} /> Used by every advertised-only baseline
                  </li>
                </ul>
              </div>
              <div className="lane-card lane-card--latent">
                <div className="lane-card__tag">
                  <Sparkles size={12} /> Latent role
                </div>
                <h3>What the same algorithm also soundly does.</h3>
                <p>
                  A second contract with its own typed ports and a stated guarantee. Morphing the input is the synthesised plan's
                  job; the operator itself is unchanged, registered code.
                </p>
                <ul className="lane-list">
                  <li>
                    <Sparkles size={13} /> <code>viterbi_decode#layered_argmin_path: ObjectiveLattice&lt;S&gt; → OptimalPath&lt;S&gt;</code>
                  </li>
                  <li>
                    <Sparkles size={13} /> <code>knapsack_cargo_planner#additive_budget_selection: SelectionProblem → Selection</code>
                  </li>
                  <li>
                    <Sparkles size={13} /> Only proposed when its declared guarantee and assumptions hold
                  </li>
                </ul>
              </div>
            </div>
            <p className="method-caption">
              Example: Viterbi's recurrence is dynamic programming over a layered DAG. A battery scheduler whose feasibility and
              cost decompose by time step has exactly that structure. A plan that compiles the battery problem into a layered
              lattice, calls the decoder, and maps the path back to a schedule is using the implementation's real guarantees —
              not a metaphor.
            </p>
          </div>
        </section>

        {/* 04 PIPELINE */}
        <section id="pipeline" className="method-section">
          <div className="method-section__side">
            <span className="method-num">04</span>
            <Eyebrow>Pipeline</Eyebrow>
          </div>
          <div className="method-section__main">
            <h2>Six stages. Every one produces evidence.</h2>
            <ol className="pipeline-list">
              {(p.pipeline.length > 0
                ? p.pipeline
                : [
                    { id: 'decompose', title: 'Decompose', text: 'Match the request to a formal goal contract.' },
                    { id: 'search', title: 'Search', text: 'Best-first typed search over surface and latent operators.' },
                    { id: 'synthesise', title: 'Synthesise', text: 'Bind operators into a declarative dataflow DAG.' },
                    { id: 'execute', title: 'Execute & validate', text: 'Run every candidate in a fresh sandboxed worker.' },
                    { id: 'adversarial', title: 'Adversarial proof', text: 'Singletons, surface closure, replay, validator audit.' },
                    { id: 'certify', title: 'Certify', text: 'Ablation and classification; issue the certificate.' },
                  ]
              ).map((stage, i) => (
                <li key={stage.id} className="pipeline-step">
                  <span className="pipeline-step__num">{String(i + 1).padStart(2, '0')}</span>
                  <div>
                    <h3>{stage.title}</h3>
                    <p>{stage.text}</p>
                  </div>
                </li>
              ))}
            </ol>
            <div className="method-callout">
              <BookOpen size={16} />
              <p>
                <strong>Deterministic core, LLM outside the loop.</strong> Planning, execution, validation and certification are
                deterministic Python. The only large language model in the project is an optional local baseline used to compare
                against — it never touches verification. Every run is replayable offline, and the engine is allowed to conclude
                that nothing viable exists.
              </p>
            </div>
          </div>
        </section>

        {/* 05 CLASSIFICATION */}
        <section id="classification" className="method-section">
          <div className="method-section__side">
            <span className="method-num">05</span>
            <Eyebrow>Classification</Eyebrow>
          </div>
          <div className="method-section__main">
            <h2>Three honest outcomes.</h2>
            <div className="class-grid">
              <div className="class-card class-card--latent">
                <div className="class-card__head">
                  <Sparkles size={16} />
                  <code>latent</code>
                </div>
                <p>
                  {p.classification.latent ??
                    'A verified plan exists, uses a latent affordance, no surface-only plan or singleton survives, every component is essential, and the run reproduces.'}
                </p>
              </div>
              <div className="class-card class-card--composed">
                <div className="class-card__head">
                  <Check size={16} />
                  <code>composed</code>
                </div>
                <p>
                  {p.classification.composed ??
                    'A verified plan exists that uses only advertised contracts (or a surface-only verified plan exists). No necessity-of-latent claim is made.'}
                </p>
              </div>
              <div className="class-card class-card--none">
                <div className="class-card__head">
                  <X size={16} />
                  <code>no_viable_capability</code>
                </div>
                <p>
                  {p.classification.no_viable_capability ??
                    'No candidate plan survived validation. Rejections are reported with concrete counterexamples.'}
                </p>
              </div>
            </div>
            <p className="method-caption">
              The third outcome is not an error state. Remove the one component that carries a latent role and re-run the full
              pipeline: the capability should disappear, and the rejected candidates should tell you why. That counterfactual is the
              strongest evidence that the mechanism is doing real work.
            </p>
          </div>
        </section>

        {/* 06 NOT CLAIMED */}
        <section id="limits" className="method-section">
          <div className="method-section__side">
            <span className="method-num">06</span>
            <Eyebrow>Scope &amp; limits</Eyebrow>
          </div>
          <div className="method-section__main">
            <h2>What MORI does not claim.</h2>
            <ul className="notclaimed">
              {p.not_claimed.map((n, i) => (
                <li key={i}>
                  <span className="notclaimed__mark">
                    <X size={13} strokeWidth={2.4} />
                  </span>
                  <span>{n}</span>
                </li>
              ))}
              <li>
                <span className="notclaimed__mark">
                  <X size={13} strokeWidth={2.4} />
                </span>
                <span>
                  Not a proof of correctness for arbitrary code: a verified plan is evidence over the declared test suites and
                  oracles, not a formal theorem about every possible input.
                </span>
              </li>
              <li>
                <span className="notclaimed__mark">
                  <X size={13} strokeWidth={2.4} />
                </span>
                <span>
                  Not a production scheduler or auditor: the four goal contracts are real, self-contained problems with independent
                  oracles, built to make the discovery claim measurable.
                </span>
              </li>
            </ul>
          </div>
        </section>

        {/* 07 REFERENCES */}
        <section id="references" className="method-section">
          <div className="method-section__side">
            <span className="method-num">07</span>
            <Eyebrow>Prior art</Eyebrow>
          </div>
          <div className="method-section__main">
            <h2>Standing on a broad literature.</h2>
            <p className="method-lede">
              MORI does not invent typed composition, planning or synthesis. It combines them with an adversarial necessity standard.
            </p>
            <ol className="ref-list">
              {p.references.map((ref, i) => (
                <li key={i}>
                  <span className="ref-list__num">{String(i + 1).padStart(2, '0')}</span>
                  <div className="ref-list__body">
                    <a href={ref.url} target="_blank" rel="noreferrer" className="ref-list__title">
                      {ref.title} <ExternalLink size={12} />
                    </a>
                    <span className="ref-list__venue">{ref.venue}</span>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* CTA */}
        <section className="method-cta">
          <div>
            <Eyebrow>See it run</Eyebrow>
            <h2>Don’t take the definition on faith.</h2>
            <p>Run a challenge, inspect the certificate, then remove a component and watch the capability disappear.</p>
          </div>
          <div className="method-cta__actions">
            <button type="button" className="btn btn--primary" onClick={onOpenDiscover}>
              Discover a capability <ArrowRight size={15} />
            </button>
            <button type="button" className="btn btn--ghost" onClick={onOpenBenchmark}>
              Benchmark <ArrowUpRight size={14} />
            </button>
            <button type="button" className="btn btn--ghost" onClick={onOpenMap}>
              Capability map <ArrowUpRight size={14} />
            </button>
          </div>
        </section>
      </div>
    </article>
  );
}
