# Discovery Studio

The Discovery Studio is the product layer around MORI's deterministic engine. It does not add new certification power; it makes the existing search, proof lab and recorded evidence inspectable, replayable and comparable.

## Layer separation

- **Interpretation (non-certifying).** `mori/reasoning.py` deterministically turns a request into an interpretation: matched contract, plain/technical requirements, explicit assumptions, non-claims and a boundary statement. It is rule-based and local, and it never marks anything verified. If a learned model is added later it sits behind the same boundary.
- **Search and synthesis.** The planner proposes declarative DAGs from typed contracts; the proof lab executes and validates them with independent oracles. The UI labels candidates `KNOWN` (single registered component), `COMPOSED` (advertised contracts), `EMERGENT` (requires a declared latent role) or `VERIFIED` only from actual run results.
- **Evidence.** Every certificate, counterexample, ablation, reproducibility hash and candidate science block is read from the stored run. Nothing on screen is staged or estimated.
- **Hypotheses.** Unexpected Connections (see below) are explicitly labelled *hypothesis only* and are never shown as verified capabilities.

## Signature features

| Feature | What it does | Boundary |
|---|---|---|
| Discovery DNA | Per-run fingerprint: goal contract, classification, verified plan shape, latent bindings, component roles, evidence digest | Describes one recorded run; not a novelty claim |
| Replay | Steps through recorded events/checks in order | Replays the record; it does not re-execute the plan (use Reproduce for that) |
| Counterfactual Laboratory | Predicts an outcome from recorded evidence, then optionally runs a real fresh discovery with components excluded or latent roles hidden | Prediction is clearly separated from the fresh run; the fresh run has its own id and comparison table |
| Reproduce | Re-runs the verified plan through the proof lab in fresh workers and compares the result | Reports identical outcome or differences with concrete checks |
| Proof Certificates | Export certificate as JSON, Markdown, HTML plus a reproduction bundle | Certificate is necessity *relative to the declared library and tested cases*; not independent scientific certification |
| Atlas | Library of recorded runs with search, filters, stars and annotations (persisted in SQLite) | Lists stored runs only |
| Compare | Compares two recorded runs across classification, evidence level, cases, certificate checks and architecture | Structural comparison of records, not a new experiment |
| Lineage | Shows structural overlap between a run's architecture and other recorded runs | Structural overlap only, not causal ancestry |
| Unexpected Connections | Compares declared component contracts (typed ports, preconditions, guarantees, latent roles) and proposes untested pairs | **HYPOTHESIS ONLY**; no pair is certified until it is run through discovery |
| Failed Discovery Archive | Records runs that ended `no_viable_capability` with rejected candidates and counterexamples | Negative evidence within search bounds |
| Challenges | Four guided experiments whose progress and best runs are computed from actually stored runs | No synthetic progress; shows best verified run per challenge |

## Web routes

- `#/discover` — one-box launch page, mode switch, pinned goals, recent runs, goal cards, unsupported-request handling.
- `#/run/:id` — Discovery Studio with tabs: Overview, Candidates, Experiments, Evidence, Replay, DNA, Counterfactual, Lineage.
- `#/atlas` — Discovery Atlas with annotations and two-run comparison.
- `#/connections` — hypothesis-only contract-overlap pairs.
- `#/challenges` — guided challenges tied to stored runs.
- `#/map`, `#/benchmark`, `#/method` — capability map, benchmark and method pages.
- Coach marks/guided tour, keyboard shortcut `/` to focus the request box, persisted Beginner/Researcher mode, locally pinned goals, `Escape` to dismiss onboarding, visible focus styles, reduced-motion support and responsive layouts.

## API additions

All endpoints validate inputs and return 400/404 on bad ids or impossible requests.

- `GET /api/runs/{id}/interpretation`, `/dna`, `/replay`, `/lineage`
- `GET /api/runs/{id}/certificate?format=json|markdown|html`
- `GET /api/runs/{id}/bundle`
- `POST /api/runs/{id}/reproduce`
- `GET|PUT /api/runs/{id}/annotation`
- `GET /api/atlas`, `/api/archive/failed`, `/api/connections`, `/api/challenges`
- `POST /api/counterfactual/predict`, `POST /api/counterfactual/compare`, `POST /api/counterfactual`

`POST /api/discover` and `GET /api/discover/stream` accept optional `include_latent`, `max_candidates` and `match` parameters with server-side validation.

## What this is not

- Unexpected Connections do not discover or certify anything; they are contract-similarity hypotheses.
- Counterfactual predictions are extrapolations from recorded evidence, not results; only the "Run experiment for real" path produces evidence, and it is labelled as a fresh run.
- Export bundles package recorded evidence for inspection and reproduction; they are not an external audit or independent scientific certification.
- Interpretation is deterministic template/knowledge-based decomposition, not open-ended language understanding.
- AI reasoning never certifies its own output. Verification remains in the deterministic search, execution and proof lab.
