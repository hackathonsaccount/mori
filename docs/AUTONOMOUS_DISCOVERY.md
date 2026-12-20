# Autonomous Discovery in MORI 2.0

Status: implemented and covered by the MORI 2.0 test suite. This document describes what runs today in the repository, not a future roadmap. Measurements quoted here come from the real executions recorded in [`benchmark/results/mori2_full/latest.json`](../benchmark/results/mori2_full/latest.json) and the test suite; see [`BENCHMARK_METHODOLOGY.md`](BENCHMARK_METHODOLOGY.md) and [`FINAL_EVALUATION.md`](FINAL_EVALUATION.md).

## 1. What "autonomous" means here

MORI 2.0 extends the original discovery loop with four autonomous, deterministic stages:

1. **Hypothesis generation** (`mori/hypotheses.py`) analyses declared component metadata and implementation source (AST) to propose latent roles and contracts without per-discovery manual declarations.
2. **Counterexample-guided refinement** (`mori/refinement.py`) classifies real validation failures, narrows the contract, excludes attributed operators, reruns search, and revalidates on old/new/adversarial splits.
3. **Independent certificate verification** (`mori/certificates.py`) treats the certificate artifact as untrusted input, recomputes every check from raw evidence, and checks version, registry and goal identity.
4. **Generalisation evaluation** (`mori/generalisation.py`) runs a verified plan on declared splits, fresh-seed perturbation probes when a goal exposes a parameterised generator/oracle, and typed sibling goals.

None of these stages generates executable code. The planner still proposes declarative DAGs of registered operator keys; the isolated worker still executes only trusted registered callables; the proof lab and independent validators still decide correctness. Hypotheses and refinements can propose contracts, exclusions and capability requirements, but they cannot execute arbitrary Python or mark themselves verified.

The two hand-authored latent roles in the declared library (`viterbi_decode#layered_argmin_path` and `knapsack_cargo_planner#additive_budget_selection`) remain the only executable latent operators. The hypothesis engine infers seven hypotheses across the library, of which two agree with registered latent roles and are executable; the other five stay `TYPE_CHECKED` (or `NEEDS_MORE_EVIDENCE` if tested without an executable adapter) and are never fabricated into verification.

## 2. End-to-end flow

```
request/goal
   │
   ├─► typed planner (mori/planner.py)
   │      best-first typed search over surface + latent operator contracts
   │      additive diagnostics attached; candidate ordering unchanged
   │
   ├─► isolated worker (mori/executor.py → mori/sandbox_worker.py)
   │      declarative plan only; fresh subprocess; resource guards
   │
   ├─► independent validators/oracles (mori/goals/*, mori/adversary.py)
   │      visible/holdout/adversarial cases; singleton; surface closure;
   │      leave-one-out ablation; fresh-worker replay; validator mutation audit
   │
   ├─► autonomous hypotheses (mori/hypotheses.py)
   │      generated from component metadata + AST for the run; empirical
   │      evidence attached from executed plans only
   │
   ├─► refinement report (mori/refinement.py)
   │      classify rejected candidates → amend/narrow → rerun → revalidate
   │      child hypothesis with parent lineage
   │
   ├─► certificate artifact (mori/certificates.py)
   │      hash-sealed evidence + checks + version/registry/goal identity
   │
   └─► independent verifier (mori/certificates.py)
          recomputes all checks from raw evidence; optional fresh-worker replay
```

The original six pipeline stages (`decompose → search → synthesise → execute → adversarial → certify`) and existing run payload keys are preserved. MORI 2.0 adds additive fields to the run payload (`hypotheses`, `hypothesis_summary`, `refinement`, `observability`, plus the existing certificate payload) and additive API endpoints.

## 3. What each stage contributes

### 3.1 Autonomous hypotheses

`generate_hypotheses(registry)` deterministically produces seven latent-role hypotheses from the 53 declared components. Each hypothesis carries its contract, provenance digests, AST/call-graph evidence, assumptions, limitations and lifecycle history. Type checking against the 48 registered goals produces at most `TYPE_CHECKED`; it never produces `VERIFIED`.

Empirical verification only happens when a real executed, independently validated candidate uses the hypothesis's registered operator key. On the core `energy` run, `viterbi_decode#layered_argmin_path` becomes `VERIFIED` from the plan's 11/11 test evidence; on `features`, `knapsack_cargo_planner#additive_budget_selection` becomes `VERIFIED` from 10/10. The other six hypotheses remain `TYPE_CHECKED` on those runs. Confidence is recorded as a deterministic pass rate with `confidence_calibrated: false` and an explicit basis string. See [`HYPOTHESIS_GENERATION.md`](HYPOTHESIS_GENERATION.md).

### 3.2 Counterexample-guided refinement

Every run that contains a rejected candidate produces a bounded refinement report. For the four core goals the rejected candidate and refinement are:

| Goal | Rejected candidate (failure class) | Attributed exclusion | Child outcome |
|---|---|---|---|
| `energy` | greedy plan, 0/11 (`constraint_violation`: terminal SoC 16.274 < 20.0 kWh) | `greedy_threshold_controller` | verified 11/11 (visible 3/3, holdout 4/4, adversarial 4/4) |
| `features` | greedy plan, 0/10 (`optimality_gap`: gain 143 vs optimum 149) | `greedy_density_selector` | verified 10/10 (3/3, 4/4, 3/3) |
| `sensors` | threshold report, 0/11 (`statistical_significance_error`: missing calibrated p-value) | `threshold_coupling_report` | verified 11/11 (3/3, 4/4, 4/4) |
| `audit` | exact-duplicate plan, 0/11 (`semantic_mismatch`: missed duplicate group) | `exact_duplicate_checker` | verified 11/11 (3/3, 4/4, 4/4) |

A child hypothesis is marked `VERIFIED` only after real execution and independent validation on `old_visible`, `new_holdout` and `adversarial` splits. If a limit is reached or no candidate survives, the child stays `NEEDS_MORE_EVIDENCE` or `REJECTED` with its real counterexamples. See [`COUNTEREXAMPLE_GUIDED_REFINEMENT.md`](COUNTEREXAMPLE_GUIDED_REFINEMENT.md).

### 3.3 Independent certificate verification

`build_certificate_artifact(run)` seals raw evidence with SHA-256 digests (schema `mori.certificate.v2`). `verify_certificate(artifact)` does not import the planner or trust declared booleans: it checks schema/version/expiry, recomputes artifact and evidence digests, verifies registry fingerprint and goal identity digest, validates plan structure against the registry, recomputes all known checks from raw evidence, cross-checks declared checks and `all_passed`, and optionally replays the plan in a fresh worker.

Observed results on the core runs:

- `energy` and `features`: full artifacts (`all_passed: true`, seven checks) verify as `VERIFIED`.
- `sensors` and `audit`: composed artifacts (`all_passed: true`, six checks) verify as `VERIFIED_WITH_LIMITATIONS` because they are composed capabilities with no latent-emergence claim.
- Composed artifacts from single-operator goals such as `csv_parse` have `all_passed: false`; the verifier returns `INSUFFICIENT_EVIDENCE` (the singleton-necessity check fails).
- `verified_uncertified` artifacts (`cargo_latent_selection`, `viterbi_latent`) return `INSUFFICIENT_EVIDENCE` because required emergence checks are missing/failed.

See [`CERTIFICATE_VERIFICATION.md`](CERTIFICATE_VERIFICATION.md).

### 3.4 Generalisation evaluation

The generalisation API runs an existing verified plan on:

- **Declared splits** — all goal suites, preserving split provenance, with hidden cases exposing only pass/fail and failed check names.
- **Perturbation** — fresh deterministic seeds through the goal's generator/oracle when it exposes `build_case` and an oracle. Available for extended goals; reported `unavailable` for the four fixed-scenario core goals.
- **Transfer** — static typed binding against every other goal in the library, followed by execution and independent validation on every compatible target. Transfer is claimed only when all target cases pass.

Observed examples: the core `energy` plan transfers to `energy_extended` (10/10); `audit` transfers to `compose_audit_report` (11/11); `features` and `sensors` have no compatible target among the other 47 goals; `dijkstra_city` transfers to `dijkstra_station` and `dijkstra_task` (both 10/10) and passes 4/4 fresh perturbation probes. See [`GENERALISATION.md`](GENERALISATION.md).

## 4. Measured outcome of the full autonomous run

The recorded MORI 2.0 full extended deterministic benchmark (`benchmark/results/mori2_full/latest.json`, 2026-12-19) runs 48 goals, 500 deterministic cases, 8 domains. MORI verified 48/48 goals and passed 500/500 cases with 57/57 bound plans, 0 visible-only successes and 0 false-positive declarations. Full per-method and per-domain results are in [`BENCHMARK_METHODOLOGY.md`](BENCHMARK_METHODOLOGY.md) and [`FINAL_EVALUATION.md`](FINAL_EVALUATION.md).

Interpretation constraints:

- A verified plan is not automatically a full certificate. 18/48 MORI goals have certificates whose declared checks all pass: 4 `latent` (energy, features, energy_extended, selection_realize) and 14 multi-component `composed` goals. 28 composed goals are single-operator or simple compositions whose singleton-necessity check fails, and 2 latent-role goals are `verified_uncertified` because a single latent operator solves them. The benchmark rows distinguish these; see the methodology document.
- Novelty is relative to the declared 53-component library and the tested deterministic suites.
- LLM tool-selection and coding-agent baselines were unavailable in this environment; they are reported unavailable, never estimated.

## 5. Entry points

| Surface | Endpoint / command |
|---|---|
| Discover (API) | `POST /api/discover` |
| Hypothesis catalogue | `GET /api/hypotheses` |
| Certificate artifact | `GET /api/runs/{run_id}/certificate-artifact` |
| Independent verification | `POST /api/runs/{run_id}/verify-certificate?revalidate=false` |
| Generalisation | `POST /api/runs/{run_id}/generalisation`, `POST /api/generalisation/evaluate` |
| Benchmark CLI | `uv run mori benchmark --extended --skip-llm --output-dir benchmark/results/mori2_full` |
| Frontend | `#/hypotheses`, `#/verification`, `#/open-studio` (plus original routes) |

No external service is required. `--skip-llm` keeps the run fully offline; without it the run attempts the local Ollama path and records it unavailable if unreachable.
