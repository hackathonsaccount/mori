# Hypothesis Generation

Implementation: `mori/hypotheses.py`. Tests: `tests/test_mori2_hypotheses_certificates.py`. Pipeline integration: `mori/pipeline.py` (`hypotheses_for_run`, attached as `hypotheses` and `hypothesis_summary`), API: `GET /api/hypotheses`.

## 1. Model

Each hypothesis is a `Hypothesis` dataclass with:

- identity and lifecycle: `id`, `kind`, `title`, `claim`, `status`, `version`, `parent_id`, `created_at`, `updated_at`, `history`;
- provenance: `provenance` with generator version, method, source component, entry callable, implementation and metadata SHA-256 digests, matched signals, evidence entries (`contract_metadata`, `implementation_call_graph`, `archetype_match`) and optional `registered_role_agreement`;
- contract: typed `inputs`/`outputs` ports, `effects`, `assumptions`, `preconditions`, `guarantee`, `input_contract`, `output_contract` (`HypothesisContract` with canonical fingerprint);
- rationale and limitations;
- executable binding: `component_id`, `role_id`, `op_key`, `executable_operator_key` (only set when a registered latent operator with that key exists in the declared library);
- goal compatibility records from static reachability analysis (`checked_by: "static_type_reachability"`), each carrying `requires_empirical_test`;
- empirical evidence: `tests`, `counterexamples`, `evidence_strength`, `evidence_version`;
- confidence: `confidence`, `confidence_basis`, `confidence_calibrated` (always `false` unless explicitly calibrated; generation and observed tests leave it `false`).

### Lifecycle

Statuses: `PROPOSED`, `TYPE_CHECKED`, `TESTING`, `REJECTED`, `VERIFIED`, `NEEDS_MORE_EVIDENCE`.

Allowed transitions (`ALLOWED_TRANSITIONS`):

- `PROPOSED → TYPE_CHECKED | REJECTED | NEEDS_MORE_EVIDENCE`
- `TYPE_CHECKED → TESTING | REJECTED | NEEDS_MORE_EVIDENCE | PROPOSED`
- `TESTING → VERIFIED | REJECTED | NEEDS_MORE_EVIDENCE | TYPE_CHECKED`
- `NEEDS_MORE_EVIDENCE → TYPE_CHECKED | TESTING | REJECTED | PROPOSED`
- `REJECTED` and `VERIFIED` are terminal.

Illegal transitions raise `LifecycleError`. A transition to `VERIFIED` from `TYPE_CHECKED` or `NEEDS_MORE_EVIDENCE` is rejected; empirical context is required in the evidence. Confidence is never treated as verification.

## 2. Generation from component metadata and AST

`generate_hypotheses(registry)` is deterministic over the registry. For every component it:

1. Calls `analyze_component_implementation(comp)`, which parses the component callable's source with `ast` (no execution), walks its call graph to depth 3, and records entry callable, functions/qualnames, calls, referenced names/attributes, string literal tokens, maximum loop depth, source SHA-256 digest and metadata digest. If source cannot be inspected, the fingerprint records the fallback identity digest honestly.
2. Runs seven generic structural archetype matchers over the fingerprint and contract metadata. A match requires non-empty signals; matches are recorded with the matched signals and rule description.
3. Synthesises a typed hypothesis contract for the matched role, and links `executable_operator_key` only if the registry already has a latent operator with key `<component_id>#<role_id>`. Existing registered roles also get a `registered_role_agreement` record comparing inferred and registered input/output types.

There are no per-discovery manual hypothesis declarations. Archetypes are generic code patterns; hypotheses are generated for every matching component on every catalogue/run build.

### Archetypes

| Archetype id | Role id | Intent | Executable in current library |
|---|---|---|---|
| `additive_budget_dp` | `additive_budget_selection` | 0/1 value-under-capacity selection via DP/knapsack | yes (`knapsack_cargo_planner`) |
| `layered_min_cost_dp` | `layered_argmin_path` | min-cost path over layered additive model | yes (`viterbi_decode`) |
| `generic_shortest_path` | `generic_shortest_path` | shortest path over weighted graphs | no registered latent operator |
| `weighted_interval_selection` | `weighted_interval_selection` | weighted interval scheduling | no |
| `generic_equivalence_partition` | `generic_equivalence_partition` | union-find equivalence classes | no |
| `generic_vector_partition` | `generic_vector_partition` | vector clustering/partition | no |
| `generic_surrogate_significance` | `generic_surrogate_significance` | permutation/shift surrogate significance | no |

Non-executable hypotheses stay `TYPE_CHECKED` in the catalogue and are moved to `NEEDS_MORE_EVIDENCE` only when a caller explicitly asks to empirically test them without an executable adapter; they are never fabricated into `VERIFIED`.

## 3. Actual catalogue over the 48 registered goals

Running `hypothesis_catalog(REGISTRY, all_48_goals)` produces 7 hypotheses, all `TYPE_CHECKED`:

| Component | Role | Executable key | Statically compatible goals |
|---|---|---|---|
| `viterbi_decode` | `layered_argmin_path` | `viterbi_decode#layered_argmin_path` | `energy`, `viterbi_latent`, `energy_extended` |
| `knapsack_cargo_planner` | `additive_budget_selection` | `knapsack_cargo_planner#additive_budget_selection` | `features`, `cargo_latent_selection`, `selection_problem_build`, `selection_realize`, `evaluate_feature_selection` |
| `kmeans_cluster` | `generic_vector_partition` | none | `zscore_standardize`, `kmeans_cluster` |
| `circular_shift_coupling_test` | `generic_surrogate_significance` | none | none |
| `dijkstra_shortest_path` | `generic_shortest_path` | none | none |
| `interval_scheduler` | `weighted_interval_selection` | none | none |
| `union_find_components` | `generic_equivalence_partition` | none | none |

Static compatibility means a typed reachability path exists under the hypothesis's inferred contract; it is explicitly labelled `requires_empirical_test`.

## 4. Type checking vs empirical verification

- `generate_type_checked_hypotheses(registry, goals)` runs `PROPOSED → TYPE_CHECKED` after static type reachability checks. Static type checking can never produce `VERIFIED`.
- `hypotheses_for_run(run, goal, registry)` generates the catalogue for a run and matches each hypothesis's operator key against the actual executed candidates:
  - if a passing verified candidate uses the operator key, an `empirical_run_evidence` record is appended with the run id, plan digest/sequence, passed/total counts, suites, certificate classification/all-passed flag and sandbox status; the hypothesis transitions `TYPE_CHECKED → TESTING → VERIFIED` only from that evidence; `evidence_version` increments and `confidence` records the deterministic pass rate with `confidence_calibrated: false`;
  - if candidates use the key but none is verified, the hypothesis records a failed test and the first failure as a counterexample and transitions to `REJECTED`;
  - hypotheses compatible with the goal that were not executed remain `TYPE_CHECKED` with an explicit limitation, or `NEEDS_MORE_EVIDENCE` if no executable adapter exists and testing was requested.
- `empirical_test_hypothesis(hyp, goal, registry)` is an explicit helper that runs a sandboxed plan for the operator key when an executable adapter exists; without one it records `NEEDS_MORE_EVIDENCE` and no test evidence.

Observed core runs:

- `energy`: 7 generated hypotheses; `viterbi_decode#layered_argmin_path` `VERIFIED` with one empirical test (11/11, sandbox ok); 6 `TYPE_CHECKED`; one refined child hypothesis appended as `VERIFIED`.
- `features`: 7 generated; `knapsack_cargo_planner#additive_budget_selection` `VERIFIED` (10/10); 6 `TYPE_CHECKED`; one refined child `VERIFIED`.
- `sensors` and `audit`: 7 generated hypotheses all stay `TYPE_CHECKED` (no latent operator in the verified plans); one refined child per run is `VERIFIED` from the rejected-candidate refinement (11/11).

Every observed hypothesis keeps `confidence_calibrated: false`.

## 5. Tests and API

Relevant tests in `tests/test_mori2_hypotheses_certificates.py`:

- deterministic generation, provenance structure and evidence kinds;
- real AST/call-graph evidence (calls such as `default_rng`, `roll`, names such as `permutations`, `p_value`);
- lifecycle legality and the rule that type compatibility never verifies;
- empirical verification requires real execution; non-executable role stays unverified;
- pipeline attaches hypotheses and real empirical evidence;
- API `GET /api/hypotheses` returns catalogue data alongside run payloads.

`GET /api/hypotheses` returns `{"hypotheses": [...], "count": 7, "status_counts": {"TYPE_CHECKED": 7}, "statuses": [...], "method": ...}` on the current library. The Hypotheses frontend page consumes this endpoint and displays filters by status, provenance and contract details.

## 6. Boundaries

- The hypothesis engine identifies matches for seven generic structural archetypes; it does not invent arbitrary new contracts or operational semantics.
- Only registered latent roles are executable in the worker. An inferred role without a registered trusted operator stays a typed hypothesis.
- Provenance digests bind hypotheses to inspected source/metadata, but they are not proof of semantic correctness; only sandbox execution and independent validators produce verification.
- Confidence is an uncalibrated deterministic pass rate over the observed cases, not a probability.
