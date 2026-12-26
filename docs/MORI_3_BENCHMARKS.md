# MORI 3.0 Benchmarks

All numbers below come from runs executed in this workspace on 2026-12-26 with MORI `3.0.0`. Raw artifacts are committed under `benchmark/results/arena/` and `benchmark/results/mori3_rerun/`; reports extracted from them live under `reports/`. Unavailable baselines are reported as unavailable and never estimated. Passing declared tests is deterministic empirical evidence on the declared cases, not a mathematical correctness proof.

## 1. Artifacts

| Artifact | Command | Path |
|---|---|---|
| MORI 2.0 protocol rerun | `uv run mori benchmark --extended --skip-llm --skip-coding-agent --output-dir benchmark/results/mori3_rerun --notes "…"` | `benchmark/results/mori3_rerun/{latest.json,REPORT.md,raw/20261226T130513Z/}` |
| Benchmark Arena, full 48 goals | `uv run mori arena --extended --skip-llm --notes "…"` | `benchmark/results/arena/{latest.json,REPORT.md,raw/arena_20261226T145001Z/}` |
| MORI 2.0 baseline (pre-3.0 reference) | recorded 2026-12-19 | `benchmark/results/mori2_full/latest.json` |
| ADI ablation | script in `reports/REPRODUCTION_REPORT.md` | `reports/adi_ablation.json` |
| Robustness Laboratory (48 goals) | script in `reports/REPRODUCTION_REPORT.md` | `reports/robustness_summary.json` |
| Baseline comparison extracts | derived from arena + rerun | `reports/baseline_comparison.json`, `reports/benchmark_rerun_comparison.json` |

Arena run: schema `mori.benchmark.arena.v1`, generated `2026-12-26T14:50:41+00:00`, runner wall clock **40.15 s**, 48 goals, 7 methods, 1 trial per goal, **336 goal-trial rows**, 336 raw per-row JSON files. Environment: `mori 3.0.0`, Python 3.12.16, macOS arm64 (6 CPUs), 53 components / 55 operators, LLM provider unconfigured (`--skip-llm`), process-level worker isolation (Docker unavailable).

Note: an earlier full arena run (`arena_20261226T125241Z`, wall 56.72 s) produced identical verified/test/certification counts; latency figures differ because wall-clock timing varies between runs. Numbers in this document use the latest run.

## 2. Benchmark Arena — full 48-goal results

Methods are scored on the same goal contracts, same 500 declared cases (232 visible/context, 165 public/hidden, 103 adversarial) and same independent goal validators. Hidden/adversarial cases are never shown to LLM prompts or planners.

| Method | Kind | Available | Verified goals (Wilson 95% CI) | Tests passed | Invalid plan rate | False positives | Certified unique (latent/composed) | Mean total latency |
|---|---|---|---:|---:|---:|---:|---:|---:|
| **MORI** | proposed | yes | **48/48, 100% [0.9259, 1.000]** | **500/500** | 0/57 = 0.0% | 0 | **18** (4 / 14) | 444.96 ms |
| Manual reference | reference | yes | 48/48, 100% [0.9259, 1.000] | 500/500 | 0/48 = 0.0% | 0 | 0 | 142.54 ms |
| Surface graph search | baseline | yes | 42/48, 87.5% [0.7530, 0.9414] | 438/500 | 2/51 = 3.9% | 0 | 0 | 108.24 ms |
| Workflow orchestration | baseline | yes | 34/48, 70.8% [0.5682, 0.8176] | 354/500 | 8/48 = 16.7% | 0 | 0 | 85.43 ms |
| LLM tool selection | baseline | **no** | unavailable | — | — | — | — | — |
| LLM-assisted planning | baseline | **no** | unavailable | — | — | — | — | — |
| Coding agent | baseline | **no** | unavailable | — | — | — | — | — |

Additional MORI metrics: correctness rate 100% (Wilson [0.9925, 1.0]); search 1.866 ms mean, 5.062 states expanded mean; validator mutation audit 766/766 rejected (detection 100%); generalisation context 232/232, hidden 268/268, adversarial 103/103, `context − hidden` pass rate 0.0; visible-only false positives 0; estimated cost $0.00 (local deterministic). Manual reference encodes the answer by hand and has no certificate; it is an upper bound, not automated discovery.

Unavailable baselines: `llm_tool_selection`, `llm_assisted_planning`, `coding_agent` each have 48 `unavailable` goal-trials with reason `"skipped by configuration"`. No DeepSeek/OpenAI credentials were configured and local Ollama was not running. Their adapters exist in `mori/benchmark/arena.py` and `mori/llm_provider.py`; tokens/cost/latency are `null`.

### 2.1 Per-domain completion

| Domain (goal-trials) | MORI | Manual | Surface graph search | Workflow orchestration |
|---|---:|---:|---:|---:|
| audit (7) | 7/7 100% | 7/7 100% | 7/7 100% | 6/7 85.7% |
| data_and_text (6) | 6/6 100% | 6/6 100% | 6/6 100% | 3/6 50.0% |
| features (6) | 6/6 100% | 6/6 100% | 4/6 66.7% | 4/6 66.7% |
| graphs (5) | 5/5 100% | 5/5 100% | 5/5 100% | 5/5 100% |
| optimization (7) | 7/7 100% | 7/7 100% | 3/7 42.9% | 3/7 42.9% |
| sensors (6) | 6/6 100% | 6/6 100% | 6/6 100% | 4/6 66.7% |
| signals (5) | 5/5 100% | 5/5 100% | 5/5 100% | 3/5 60.0% |
| statistics (6) | 6/6 100% | 6/6 100% | 6/6 100% | 6/6 100% |

### 2.2 Generalisation and adversarial robustness

| Method | Context (visible) | Hidden | Adversarial | Context − hidden |
|---|---:|---:|---:|---:|
| MORI | 232/232 100% | 268/268 100% | 103/103 100% | 0.000 |
| Manual | 232/232 100% | 268/268 100% | 103/103 100% | 0.000 |
| Surface graph search | 206/232 88.8% | 232/268 86.6% | 88/103 85.4% | +2.2 pp |
| Workflow orchestration | 168/232 72.4% | 186/268 69.4% | 70/103 68.0% | +3.0 pp |

### 2.3 Failure analysis

- **Surface graph search:** 6 failed goal-trials — `invalid_plan` 2, `validation_failed` 4. Sample counterexamples include `energy` (terminal SoC 16.274 kWh below required 20.0) and `features` (panel costs $49/$55 but gains 143 vs available 149).
- **Workflow orchestration:** 14 failed goal-trials — `invalid_plan` 8, `validation_failed` 6 (e.g. `energy` binding failed: no bindable advertised operator).
- **LLM tool selection / LLM-assisted planning / coding agent:** 48 `unavailable` goal-trials each (configuration skip).
- **MORI / manual:** 0 failures.

Rejected candidates and their counterexamples remain in `benchmark/results/arena/latest.json` (`rows[].failures` / aggregate `sample_counterexamples`).

## 3. Baseline regression comparison

`benchmark/results/arena/latest.json → baseline_comparison` compares this arena run with the MORI 2.0 baseline `benchmark/results/mori2_full/latest.json` (`mori.benchmark.v2`, 48 goals, 288 rows, generated 2026-12-19, MORI 0.1.0):

- `total_regressions: 0` across overlapping `(goal_id, method)` rows.
- `mori`, `manual_predefined`, `surface_graph_search`, `workflow_orchestration`, `llm_tool_selection`, `coding_agent`: 48 matched goal-trials each, 0 regressions, 0 improvements, 48 unchanged.
- `llm_assisted_planning`: 0 matched rows (did not exist in the baseline schema).
- Regressions are computed and reported honestly; none were hidden or reclassified.

The MORI 2.0 protocol rerun (`benchmark/results/mori3_rerun/latest.json`, schema `mori.benchmark.v2`) independently confirms **zero row-level differences** against `mori2_full/latest.json` on verified status, tests passed/total, classification and certification for all 288 rows (environment difference: `mori_version` 3.0.0 vs 0.1.0). Runner wall 67.49 s vs baseline 77.74 s.

| Method | Goals | Tests | Candidates → plans | Certified |
|---|---|---|---:|---|
| MORI | 48/48 | 500/500 | 57 → 57 | 4 latent + 14 composed |
| Manual | 48/48 | 500/500 | 48 → 48 | — |
| Surface graph search | 42/48 | 438/500 | 51 → 49 | — |
| Workflow orchestration | 34/48 | 354/500 | 48 → 40 | — |

## 4. ADI ablation

`reports/adi_ablation.json` — all 48 goals, ADI memory populated by ingesting one fresh run per goal before the ablation, each arm validated in fresh isolated workers by independent goal oracles (not the full certificate proof lab):

| Metric | Baseline planner | ADI-guided planner |
|---|---:|---:|
| Candidates proposed | 57 | 49 |
| Historical-rejection duplicates skipped | 0 | 28 |
| Goals with a verified candidate | 48/48 | 48/48 |
| Regressions | — | 0 |
| Search + validation wall time | 237.4 ms | 197.56 ms (noisy microbenchmark) |

ADI suggestions remain `suggestion_only`; verification is unchanged.

## 5. Robustness Laboratory

`reports/robustness_summary.json` — all 48 goals, seed `20261226`, 2 cases per mutation category, fresh isolated workers.

- 44 extended goals with parameterised generators and independent oracles: **482 perturbation cases, 443 passed, 39 failed** across 21 goals. Categories: `fresh_seed`, `noise`, `outlier`, `boundary`, `missing_data`, `distribution_shift`.
- Failure categories: `precondition_violation` (e.g. `selection_problem_build` 8/12, `interval_scheduler` 9/11, `audit_policy_parse` 9/12) and `execution_error` (`csv_parse`/`csv_dedupe`/`csv_sort` 10/12 each). Every failure is kept with category, seed, parameters and Wilson CI in the JSON.
- 4 core hand-authored goals (`energy`, `features`, `sensors`, `audit`) report semantic perturbation **unavailable** (no parameterised generator + independent oracle recomputation); their declared test suites replay reproducibly.
- Fresh-worker reproducibility and deterministic replay: **true for all available goals** (`cross_platform_reproducibility` unavailable: single macOS arm64 machine).

These figures are scoped to the tested generators, mutation families and seed — not a general robustness proof.

## 6. Reproducing

See `reports/REPRODUCTION_REPORT.md` for exact commands. In short:

```bash
uv run mori arena --extended --skip-llm --notes "…"
uv run mori benchmark --extended --skip-llm --skip-coding-agent --output-dir benchmark/results/mori3_rerun --notes "…"
MORI_KEY_DIR="$PWD/examples/certificate" uv run mori verify-certificate examples/certificate/signed_certificate.json \
  --trusted-key examples/certificate/mori-example-key.pem --require-signature --json
```

To measure the LLM baselines, configure `DEEPSEEK_API_KEY` (or `MORI_LLM_PROVIDER=deepseek|openai_compatible|ollama` with the matching env vars — see `.env.example`) and rerun without `--skip-llm`. A real provider will add token/cost/latency rows for those methods; this environment had none.

## 7. Honest caveats

- One trial per goal in the recorded arena run; repeated trials measure stability of the same configuration, not cross-platform replication.
- LLM/coding-agent rows are unavailable and unmeasured; no claim is made about frontier LLM performance.
- Manual composition encodes answers and is not an automated method.
- Latency is wall-clock time on one machine and varies run to run (the two full arena runs differed, with identical verified/test counts).
- Benchmark scope is the declared 48 goals, 500 cases and 53-component library.
