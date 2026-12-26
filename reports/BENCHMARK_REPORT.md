# MORI 3.0 Benchmark Report

Date: 2026-12-26. Summary of `benchmark/results/arena/` (latest full run) and `benchmark/results/mori3_rerun/` compared to `benchmark/results/mori2_full/latest.json`. Full tables and methodology: [`docs/MORI_3_BENCHMARKS.md`](../docs/MORI_3_BENCHMARKS.md). Machine-readable extracts: `reports/baseline_comparison.json`, `reports/benchmark_rerun_comparison.json`, `reports/adi_ablation.json`, `reports/robustness_summary.json`.

## 1. Headline

- Full Benchmark Arena (`mori.benchmark.arena.v1`), 48 goals × 7 methods, 1 trial, LLM skipped: runner wall 40.15 s, generated `2026-12-26T14:50:41+00:00`.
- MORI: **48/48 goals verified (100%, Wilson 95% CI [0.9259, 1.000])**, 500/500 cases, 0 invalid plans, 0 false positives, 18 certified unique goals (4 latent, 14 composed), 766/766 validator mutants rejected, mean latency 444.96 ms.
- Baselines available: manual 48/48 (reference), surface graph search 42/48 (87.5%), workflow orchestration 34/48 (70.8%).
- Baselines unavailable: LLM tool selection, LLM-assisted planning, coding agent — skipped by configuration (no provider credentials; Ollama not running). Tokens/cost/latency `null`, never estimated.
- **Baseline comparison vs MORI 2.0:** 0 regressions across overlapping `(goal, method)` rows; 6 of 7 methods matched 48/48 rows unchanged; `llm_assisted_planning` 0 matched (new method).
- **MORI 2.0 protocol rerun:** 288/288 rows matched with **0 field differences** (verified, tests, classification, certified); aggregate method numbers identical; only environment `mori_version` differs (3.0.0 vs 0.1.0). Wall 67.49 s vs 77.74 s baseline.
- **ADI ablation:** 57 → 49 candidates, 28 duplicates skipped, 48/48 goals retained verified candidates, 0 regressions, 237.4 ms → 197.56 ms.
- **Robustness Laboratory:** 44 goals with generators, 482 perturbation cases, 443 passed / 39 failed (21 goals with ≥1 failure); 4 core goals report perturbation unavailable; all fresh-worker and deterministic replays reproducible; cross-platform unavailable.

## 2. Per-method table

| Method | Available | Completion | Tests | Invalid plan rate | Certified | Mean latency |
|---|---|---:|---:|---:|---:|---:|
| mori | yes | 48/48 100% [0.926, 1.000] | 500/500 | 0.0% | 18 | 444.96 ms |
| manual_predefined | yes | 48/48 100% [0.926, 1.000] | 500/500 | 0.0% | 0 | 142.54 ms |
| surface_graph_search | yes | 42/48 87.5% [0.753, 0.941] | 438/500 | 3.9% | 0 | 108.24 ms |
| workflow_orchestration | yes | 34/48 70.8% [0.568, 0.818] | 354/500 | 16.7% | 0 | 85.43 ms |
| llm_tool_selection | no | unavailable | — | — | — | — |
| llm_assisted_planning | no | unavailable | — | — | — | — |
| coding_agent | no | unavailable | — | — | — | — |

## 3. Failures reported honestly

- Surface graph search: `invalid_plan` 2, `validation_failed` 4 (6 failed goal-trials). Counterexamples retained (e.g. energy terminal SoC, features gain 143 vs 149).
- Workflow orchestration: `invalid_plan` 8, `validation_failed` 6 (14 failed goal-trials).
- Unavailable LLM/coding-agent methods: 48 `unavailable` goal-trials each.
- MORI: 0 failures in declared arena.
- Robustness: 39/482 perturbation failures across 21 goals, categories `precondition_violation` (dominant) and `execution_error`; all retained in `reports/robustness_summary.json`.

## 4. Reproducibility

- Arena raw logs: `benchmark/results/arena/raw/arena_20261226T145001Z/` (336 files).
- Rerun raw logs: `benchmark/results/mori3_rerun/raw/20261226T130513Z/`.
- Deterministic results (verified/tests/certification) were identical across two full arena runs and identical row-by-row vs the MORI 2.0 baseline; latency numbers vary by run.

## 5. Unmeasured / unavailable

DeepSeek/OpenAI/Ollama LLM baselines, coding agent, Docker isolation, cross-platform reproducibility. Configure `.env` (see `.env.example`) and rerun `uv run mori arena --extended` without `--skip-llm` in an environment with credentials to collect live LLM rows.
