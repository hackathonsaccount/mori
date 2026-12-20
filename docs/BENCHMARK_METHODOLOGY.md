# Benchmark Methodology

Implementation: `mori/benchmark/methodology.py`, `mori/benchmark/runner.py`, `mori/benchmark/baselines.py`, `mori/goals/extended*.py`. Recorded run: `benchmark/results/mori2_full/latest.json` (`schema: mori.benchmark.v2`) and `benchmark/results/mori2_full/REPORT.md`, generated `2026-12-19T11:43:48+00:00`.

All numbers in this document and in [`FINAL_EVALUATION.md`](FINAL_EVALUATION.md) come from an actual execution of the harness. Unavailable measurements are reported unavailable, never estimated.

## 1. Coverage and provenance

Counts are recomputed from the real goal objects and deterministic case generators (`coverage_manifest()`); no totals are hand-entered.

- **48 goals** = 4 original core goals (`energy`, `features`, `sensors`, `audit`) + 44 extended goals in `mori/goals/extended.py` (modules `extended_data_stats.py`, `extended_signals.py`, `extended_optimization.py`, `extended_features.py`, `extended_sensors.py`, `extended_graphs.py`, `extended_audit.py`).
- **500 cases** = 43 core cases + 457 extended cases.
- **8 domains** (explicit metadata in `DOMAINS`):

| Domain | Goals | Cases | Development | Public | Held-out | Adversarial |
|---|---:|---:|---:|---:|---:|---:|
| Data & text (`data_and_text`) | 6 | 62 | 12 | 18 | 20 | 12 |
| Statistics (`statistics`) | 6 | 62 | 12 | 18 | 20 | 12 |
| Signals & unsupervised learning (`signals`) | 5 | 52 | 10 | 15 | 17 | 10 |
| Optimisation & control (`optimization`) | 7 | 73 | 12 | 21 | 24 | 16 |
| Feature acquisition (`features`) | 6 | 62 | 10 | 18 | 21 | 13 |
| Sensor diagnosis (`sensors`) | 6 | 63 | 10 | 18 | 21 | 14 |
| Graphs & equivalence (`graphs`) | 5 | 52 | 10 | 15 | 17 | 10 |
| Audit & duplicate payments (`audit`) | 7 | 74 | 12 | 21 | 25 | 16 |
| **Total** | **48** | **500** | **88** | **144** | **165** | **103** |

Core goals keep their legacy suites: `energy` 11 cases (visible 3 / holdout 4 / adversarial 4), `features` 10 (3/4/3), `sensors` 11 (3/4/4), `audit` 11 (3/4/4) — 43 cases. Extended goals have four suites each: development 2, public 3, heldout 3, adversarial 2 = 10 cases, except 17 goal IDs in `EXTRA_HELDOUT_GOAL_IDS` that have one extra held-out scenario (11 cases), giving 457 extended cases.

Split provenance (`SUITE_PROVENANCE`):

- **Development** (88): deterministic development generator scenarios; public context exposed.
- **Public** (144): 12 core visible cases + 132 extended public cases; public context exposed.
- **Held-out** (165): 16 core holdout cases + 149 extended heldout cases; hidden context.
- **Adversarial** (103): deterministic adversarial scenarios; hidden context.

Exposed-context cases = 232; hidden cases = 268. Hidden suites never expose contexts, inputs or expected values to planners or methods; hidden records in generalisation report only pass/fail and failed check names.

## 2. Extended goal construction

Every extended goal is generated from a declarative `GoalSpec` in `mori/goals/extended_base.py`:

1. explicit domain/id/title/question metadata, formal typed input/output ports and provenance;
2. deterministic seeded input generator;
3. an **independent reference oracle** that recomputes expected outputs from raw inputs without importing component implementations;
4. a hand-authored reference plan (manual composition, upper-bound reference only);
5. a recursive validator comparing plan outputs against the oracle with numeric tolerance (`FLOAT_ATOL=1e-6`, `FLOAT_RTOL=1e-7`);
6. a generic mutant suite generated from valid outputs, requiring the validator to reject corruptions while accepting clean controls.

`test_extended_generation_determinism_and_oracle_provenance` checks deterministic generation and provenance; `test_extended_manual_reference_plan_and_validator_mutants` checks the manual reference plan and validator mutation behavior for extended goals. `ExtendedEnergyGoal` (`energy_extended`) subclasses the core energy goal with its own generator/oracle and provenance.

## 3. Methods compared

All available methods run on the same cases and are judged by the same independent validators in the isolated worker.

| Method | Role | What it does | Boundary |
|---|---|---|---|
| **MORI** | proposed | Best-first typed search over surface + latent contracts; executes/validates every candidate; necessity certificate (singleton, surface closure, ablation, replay, validator audit, sandbox). | Uses declared contracts and latent roles; never sees expected outputs. |
| **Manual composition** | reference | Hand-written valid plan per goal, validated on the same cases; search time zero. | Upper bound that encodes answers; not automated discovery and carries no certificate. |
| **Surface graph search** | baseline | Same typed planner restricted to advertised surface contracts (latent roles hidden), same worker/validators. | Cannot use latent roles. |
| **LLM tool selection** | baseline | Local Ollama model (`qwen3.5:4b`, `num_ctx=4096`) selects operator keys from the full 55-operator catalogue in up to three attempts; deterministic binder wires sequence; same validators. | Small local model, not frontier; unavailable in this capture (Ollama unreachable). |
| **Workflow orchestration** | baseline | Scores advertised tools (latent hidden) by keyword/type overlap, greedily chains type-compatible tools, binds and validates. | Non-backtracking greedy matcher; transparent ablation, not all orchestrators. |
| **Coding agent** | baseline | Local Ollama model writes standalone `solve(inputs)` Python in up to two attempts, executed in a separate restricted subprocess and judged by same validators. | Small local model; specs exist only for core four goals; unavailable in this capture. |

Unavailable measurement declarations (`mori/benchmark/methodology.py::UNAVAILABLE_MEASUREMENTS`):

- `frontier_llm_baselines`: no frontier API credentials/network configured;
- `docker_isolation`: Docker daemon unavailable; process-level sandbox is the verified boundary;
- `coding_agent_extended_goals`: code-generation specs authored only for core goals; extended rows stay unavailable.

Recorded environment: MORI 0.1.0, Python 3.12.16, macOS-27.0-arm64-arm-64bit, 6 CPUs, numpy 2.5.5, scipy 1.18.1, fastapi 0.168.1, pydantic 2.14.4. Registry: 53 components, 55 operators. Ollama at `http://127.0.0.1:11434` unreachable (`Connection refused`) → both LLM baselines unavailable.

## 4. Recorded results (full extended run)

Command:

```
uv run mori benchmark --extended --skip-llm \
  --output-dir benchmark/results/mori2_full \
  --notes "MORI 2.0 full extended deterministic benchmark; ..."
```

Runner wall clock: 77.74 s. Report and raw logs: `benchmark/results/mori2_full/REPORT.md`, `latest.json` (`mori.benchmark.v2`), `raw/20261219T114230Z/`.

### Headline

| Method | Goals verified | Certified latent / composed | Tests passed | Proposals → bound plans | Visible-only successes | Avg. search / generation | Total wall time |
|---|---:|---:|---:|---:|---:|---:|---:|
| MORI | 48/48 | 4 / 14 | 500/500 (100.0%) | 57 → 57 | 0 | 2.475 ms | 38.45 s |
| Manual composition | 48/48 | — | 500/500 (100.0%) | 48 → 48 | 0 | 0.0 ms | 10.93 s |
| Surface graph search | 42/48 | — | 438/500 (87.6%) | 51 → 49 | 0 | 2.352 ms | 9.01 s |
| LLM tool selection | unavailable | — | — | — | — | — | — |
| Workflow orchestration | 34/48 | — | 354/500 (70.8%) | 48 → 40 | 0 | 3.882 ms | 14.68 s |
| Coding agent | unavailable | — | — | — | — | — | — |

Additional MORI totals from `latest.json`:

- 57 candidates proposed, 57 bound executable plans, 0 invalid, 48 verified plans, 0 visible-only successes, 0 false-positive declarations;
- 243 search states expanded; search sum 118.78 ms; execution sum 22.03 s; total sum 38.45 s; peak worker RSS 91,701,248 bytes (~87.5 MiB);
- validator mutation audit: 766/766 mutants rejected, 188/188 clean controls accepted (detection rate 1.0);
- reproducibility: 48/48 goals reproducible in a fresh worker; 48/48 goals all components essential under leave-one-out ablation;
- 30 goals have a single-component solution (28 composed single-operator + 2 latent single-operator); 4 goals classified latent (all certified).

### Certification nuance (important)

The report's "Certified latent / composed" column counts **certificates whose checks all passed** (`row.certified == cert.all_passed`):

- 18/48 MORI goals have full certificates with all checks passing: **4 latent** (`energy`, `features`, `energy_extended`, `selection_realize`) and **14 composed** (multi-component composed goals such as `sensors`, `audit`, `dijkstra_city`... — note multi-component composed goals with singleton/ablation checks passing).
- 30/48 goals are verified but not fully certified: **28** classified `composed` where a single operator solves the goal (singleton-necessity check fails) and **2** classified `verified_uncertified` (`cargo_latent_selection`, `viterbi_latent`) where a single latent operator solves the goal.
- Classification counts across the 48 rows are: `latent` 4, `composed` 42, `verified_uncertified` 2.

`aggregate.certified_goals` = 18, `certified_latent` = 4, `certified_composed` = 14. The 28 single-operator composed goals are honestly reported as `certified: false` / `all_passed: false`; the independent verifier returns `INSUFFICIENT_EVIDENCE` for them (singleton check fails).

### Per-domain MORI results

| Domain | Goals | Cases passed | Latent | Composed | Verified uncertified | Certified (all checks) |
|---|---:|---:|---:|---:|---:|---:|
| data_and_text | 6 | 62/62 | 0 | 6 | 0 | 2 |
| statistics | 6 | 62/62 | 0 | 6 | 0 | 0 |
| signals | 5 | 52/52 | 0 | 5 | 0 | 0 |
| optimization | 7 | 73/73 | 2 | 3 | 2 | 2 |
| features | 6 | 62/62 | 2 | 4 | 0 | 3 |
| sensors | 6 | 63/63 | 0 | 6 | 0 | 5 |
| graphs | 5 | 52/52 | 0 | 5 | 0 | 0 |
| audit | 7 | 74/74 | 0 | 7 | 0 | 6 |
| **Total** | **48** | **500/500** | **4** | **42** | **2** | **18** |

### Baseline failures (observed, not hidden)

- Surface graph search (latent disabled) failed 6 goals with 0 cases: core `energy`, core `features`, `cargo_latent_selection`, `viterbi_latent`, `energy_extended`, `selection_realize`. Notes for latent single-op goals: `Surface-only search produced no type-valid plan.` It still found plans for 42 goals (49/51 bound; 438/500 cases).
- Workflow orchestration verified 34/48; failures with 0 cases include core `energy`, core `features`, core `sensors`, `csv_dedupe`, `csv_sort`, `top_k_select`, `moving_average`, `zscore_standardize`, `cargo_latent_selection`, `viterbi_latent`, `energy_extended`, `selection_realize`, `sensor_coupling_evidence`, `duplicate_policy_classifier` (354/500 cases). Many are non-backtracking greedy failures.
- Manual composition passed 48/48 and 500/500 with no certificate; this is the upper-bound reference, not automated discovery.

## 5. Honesty rules enforced

1. Counts derive from actual deterministic generators and case objects; no fabricated cases/goals/measurements.
2. Unavailable methods/interfaces are reported unavailable with real errors/reasons and zero/null totals.
3. Manual composition is labelled reference/upper bound and carries no certificate.
4. Per-goal rows include suite counts, classifications, failures and timings; report schema includes `mori.benchmark.v2` and methodology metadata (`schema: mori.methodology.v1`).
5. Visible-only successes are tracked; no available method produced one in this capture.
6. Timing figures are empirical and not a controlled micro-benchmark; search time and total wall time are reported separately.

## 6. Reproducing

```
uv run mori benchmark --extended --skip-llm --output-dir benchmark/results/mori2_full
# explicit subset:
uv run mori benchmark --extended --skip-llm --goals csv_parse dijkstra_city --output-dir /tmp/mori-bench
```

Without `--skip-llm` the harness attempts the local Ollama path (and coding agent) and records availability honestly. `--goals`, `--extended` and `--output-dir` are covered by `test_benchmark_cli_accepts_extended_and_explicit_goals`.
