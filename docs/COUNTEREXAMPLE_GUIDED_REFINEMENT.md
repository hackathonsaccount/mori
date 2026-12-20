# Counterexample-Guided Refinement

Implementation: `mori/refinement.py`. Integration: `mori/pipeline.py` attaches `run["refinement"]` (`schema: mori.refinement.v1`). Tests: `tests/test_mori2_hypotheses_certificates.py` and the full pipeline smoke tests.

## 1. Purpose and guardrails

Refinement turns a real rejected candidate into a narrower, testable child hypothesis without generating code and without trusting types:

1. Classify the failure from real independent-validation counterexamples.
2. Propose contract narrowing (preconditions, assumptions, capability terms, limitations) and attribute likely offending operator(s) for exclusion.
3. Rerun the existing typed planner under the narrowed exclusion/capability constraints.
4. Execute and validate refined candidates in the isolated worker through the proof lab on old (visible), new (holdout) and adversarial splits.
5. Record a child `Hypothesis` with parent lineage. Only real empirical evidence covering all splits can mark it `VERIFIED`.

No failure is hidden. A run with no rejected candidates produces empty `proposals` and `child_hypotheses` (not padded entries). If limits are reached or no candidate survives, the child is marked `NEEDS_MORE_EVIDENCE` or `REJECTED` with its counterexamples and limitations.

## 2. Failure classification

`classify_failure(failure)` maps a failure record (error type, failed checks, counterexamples, metrics) into one of nine classes:

`contract_violation`, `constraint_violation`, `optimality_gap`, `statistical_significance_error`, `missing_capability`, `execution_failure`, `evidence_mismatch`, `semantic_mismatch`, `unknown`.

Classification uses keyword/error-type evidence from the real failure, records description, obligations and evidence, and returns `unknown` when no failure record exists.

`propose_amendments(classification)` returns one or more `ContractAmendment` entries (`field`, `action`, `value`, `rationale`). Examples:

- `constraint_violation`: adds a precondition that every declared feasibility constraint must hold across the horizon and states; adds an assumption that the selected operator enforces hard constraints; requires capability terms matching `optimal|exact|feasible|lattice|control problem|dynamic programming|global`; records refinement-scope limitation.
- `optimality_gap`: requires an optimal/exact search operator and excludes myopic greedy heuristics.
- `statistical_significance_error`: requires calibrated inference (`surrogate|permutation|calibrat|significance|p-value|significan`) and excludes effect-size-only reporters.
- `semantic_mismatch`: excludes the attributed operator and records scope limitations when no narrower capability term applies.
- `execution_failure`: records sandbox/resource limits.
- `evidence_mismatch`: requires reproducibility and evidence consistency.

## 3. Bounded loop

`RefinementLimits` defaults:

- `max_iterations = 2`
- `max_children = 2`
- `max_candidates = 10`
- `max_excluded_ops = 6`

`refine_evaluations(goal, registry, ...)` iterates over rejected evaluations in a bounded loop, classifies each failure, builds a parent candidate hypothesis (`hyp_<prefix>`) and a child candidate hypothesis. Attributed operators are selected by matching operator contracts/capability terms and are excluded via `planner.discover(..., excluded_ops=...)` (capped by `max_excluded_ops`). The search runs under the narrowed constraints; candidates are evaluated with the proof lab (`old_visible`, `new_holdout`, `adversarial` splits) and only candidates passing all splits are accepted. Each proposal records:

- `parent_hypothesis_id`, `child_hypothesis_id`, `iteration`, `iterations_used`;
- `failure_classification`, `amendments`, `attributed_operators_excluded`, `required_capability_terms`;
- `limits`, `search`, `candidates` with per-split pass counts, `status`, `verified_plan`, and the child hypothesis.

The child retains parent lineage in `parent_id` and provenance (`parent_hypothesis_id`, `parent_plan_digest`, failure classification, amendments, iteration). Its test record (`empirical_refinement_execution`) contains `old_visible`, `new_holdout` and `adversarial` results, `all_splits_passed`, plan digest/sequence and sandbox status. The pipeline also exposes child hypotheses in `run["hypotheses"]` and `hypothesis_summary.refined_children`.

## 4. Observed refinements on the core goals

| Goal | Rejected sequence endpoint | Real counterexample | Failure class | Exclusion / requirement | Child result |
|---|---|---|---|---|---|
| `energy` | `certify_battery_schedule` (greedy plan) | 0/11; terminal SoC 16.274 kWh < required 20.0 kWh | `constraint_violation` | exclude `greedy_threshold_controller`; require optimal/exact capability terms | `VERIFIED` 11/11 (old visible 3/3, new holdout 4/4, adversarial 4/4) |
| `features` | `evaluate_feature_selection` (greedy density plan) | 0/10; feasible $49/$55 but gain 143 vs available 149 | `optimality_gap` | exclude `greedy_density_selector`; require optimal/exact DP/knapsack terms | `VERIFIED` 10/10 (3/3, 4/4, 3/3) |
| `sensors` | `threshold_coupling_report` | 0/11; missing calibrated p-value; alpha None vs declared 0.004 | `statistical_significance_error` | exclude `threshold_coupling_report`; require surrogate/permutation/significance terms | `VERIFIED` 11/11 (3/3, 4/4, 4/4) |
| `audit` | `compose_audit_report` (exact duplicate plan) | 0/11; missed duplicate group `{PMT-1001, PMT-1003}` with $2887.97 recoverable | `semantic_mismatch` | exclude `exact_duplicate_checker` | `VERIFIED` 11/11 (3/3, 4/4, 4/4) |

Each child received `evidence_strength: empirical_all_suites`, `confidence: 1.0` with `confidence_calibrated: false`, and its test splits are real execution results in the run payload. The refinement never claims generalization beyond the declared deterministic suites.

## 5. Limits and honest behavior

- Refinement narrows contracts and excludes attributed operators; it does not synthesise new operators or code.
- It depends on the existing typed planner and declared library. On a library without an alternative operator, search under narrowed constraints yields no candidate and the child becomes `NEEDS_MORE_EVIDENCE` with an explicit limitation; it is not marked verified.
- The excluded-operator attribution is heuristic (contract/capability matching plus bounded fallback) and is recorded explicitly.
- Split names in refinement evidence are `old_visible`, `new_holdout` and `adversarial`; these correspond to the goal's existing visible/holdout/adversarial cases (or, for extended goals, the declared split aggregates used by the refinement helper).
- All refinement effects are scoped to the run record; no global library mutation occurs.

## 6. Tests

- failure classification and amendment generation for constraint, optimality, significance, evidence and execution failures;
- pipeline attaches real refinement for `energy` and `features`, including child lineage and all three split results;
- bounded/empty behavior: zero rejected evaluations yields no proposals/children; limits are declared on every report;
- full suite exercises refinement inside `run_discovery` for the core goals.
