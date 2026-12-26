# MORI 3.0 Benchmark Arena Report

- Generated: 2026-12-26T14:50:41+00:00 · MORI 3.0.0
- Trials per goal: 1 · Goals: 48
- LLM provider requested: auto (configured: unconfigured, model: unconfigured, available: False)

## Aggregate

| Method | Available | Completion (95% CI) | Correctness (95% CI) | Invalid plan rate | Visible-only FP | Reproducibility | Certified latent goals | Mean latency ms | Tokens | Est. cost USD |
|---|---|---|---|---|---|---|---|---|---|---|
| MORI | yes | 48/48 (100.0%) CI [0.926, 1.000] | 500/500 | 0.0% | 0 | — | 4 | 444.962 | — | 0.000000 |
| Manual composition | yes | 48/48 (100.0%) CI [0.926, 1.000] | 500/500 | 0.0% | 0 | — | — | 142.536 | — | 0.000000 |
| Surface graph search | yes | 42/48 (87.5%) CI [0.753, 0.941] | 438/500 | 3.9% | 0 | — | — | 108.239 | — | 0.000000 |
| Workflow orchestration | yes | 34/48 (70.8%) CI [0.568, 0.818] | 354/500 | 16.7% | 0 | — | — | 85.432 | — | 0.000000 |
| LLM tool selection | no | UNAVAILABLE | — | — | — | — | — | — | — | — |
| LLM-assisted planning | no | UNAVAILABLE | — | — | — | — | — | — | — | — |
| Coding agent | no | UNAVAILABLE | — | — | — | — | — | — | — | — |

Unavailable methods/rows are reported with their real reason; no results are fabricated. LLM provider errors are recorded per row.

## Per-domain breakdown

### mori

| Domain | Available | Verified | Completion | Correctness |
|---|---|---|---|---|
| audit | 7/7 | 7 | 100.0% | 100.0% |
| data_and_text | 6/6 | 6 | 100.0% | 100.0% |
| features | 6/6 | 6 | 100.0% | 100.0% |
| graphs | 5/5 | 5 | 100.0% | 100.0% |
| optimization | 7/7 | 7 | 100.0% | 100.0% |
| sensors | 6/6 | 6 | 100.0% | 100.0% |
| signals | 5/5 | 5 | 100.0% | 100.0% |
| statistics | 6/6 | 6 | 100.0% | 100.0% |

### manual_predefined

| Domain | Available | Verified | Completion | Correctness |
|---|---|---|---|---|
| audit | 7/7 | 7 | 100.0% | 100.0% |
| data_and_text | 6/6 | 6 | 100.0% | 100.0% |
| features | 6/6 | 6 | 100.0% | 100.0% |
| graphs | 5/5 | 5 | 100.0% | 100.0% |
| optimization | 7/7 | 7 | 100.0% | 100.0% |
| sensors | 6/6 | 6 | 100.0% | 100.0% |
| signals | 5/5 | 5 | 100.0% | 100.0% |
| statistics | 6/6 | 6 | 100.0% | 100.0% |

### surface_graph_search

| Domain | Available | Verified | Completion | Correctness |
|---|---|---|---|---|
| audit | 7/7 | 7 | 100.0% | 100.0% |
| data_and_text | 6/6 | 6 | 100.0% | 100.0% |
| features | 6/6 | 4 | 66.7% | 67.7% |
| graphs | 5/5 | 5 | 100.0% | 100.0% |
| optimization | 7/7 | 3 | 42.9% | 42.5% |
| sensors | 6/6 | 6 | 100.0% | 100.0% |
| signals | 5/5 | 5 | 100.0% | 100.0% |
| statistics | 6/6 | 6 | 100.0% | 100.0% |

### workflow_orchestration

| Domain | Available | Verified | Completion | Correctness |
|---|---|---|---|---|
| audit | 7/7 | 6 | 85.7% | 86.5% |
| data_and_text | 6/6 | 3 | 50.0% | 50.0% |
| features | 6/6 | 4 | 66.7% | 67.7% |
| graphs | 5/5 | 5 | 100.0% | 100.0% |
| optimization | 7/7 | 3 | 42.9% | 42.5% |
| sensors | 6/6 | 4 | 66.7% | 65.1% |
| signals | 5/5 | 3 | 60.0% | 59.6% |
| statistics | 6/6 | 6 | 100.0% | 100.0% |

### llm_tool_selection

| Domain | Available | Verified | Completion | Correctness |
|---|---|---|---|---|
| audit | 0/7 | 0 | — | — |
| data_and_text | 0/6 | 0 | — | — |
| features | 0/6 | 0 | — | — |
| graphs | 0/5 | 0 | — | — |
| optimization | 0/7 | 0 | — | — |
| sensors | 0/6 | 0 | — | — |
| signals | 0/5 | 0 | — | — |
| statistics | 0/6 | 0 | — | — |

### llm_assisted_planning

| Domain | Available | Verified | Completion | Correctness |
|---|---|---|---|---|
| audit | 0/7 | 0 | — | — |
| data_and_text | 0/6 | 0 | — | — |
| features | 0/6 | 0 | — | — |
| graphs | 0/5 | 0 | — | — |
| optimization | 0/7 | 0 | — | — |
| sensors | 0/6 | 0 | — | — |
| signals | 0/5 | 0 | — | — |
| statistics | 0/6 | 0 | — | — |

### coding_agent

| Domain | Available | Verified | Completion | Correctness |
|---|---|---|---|---|
| audit | 0/7 | 0 | — | — |
| data_and_text | 0/6 | 0 | — | — |
| features | 0/6 | 0 | — | — |
| graphs | 0/5 | 0 | — | — |
| optimization | 0/7 | 0 | — | — |
| sensors | 0/6 | 0 | — | — |
| signals | 0/5 | 0 | — | — |
| statistics | 0/6 | 0 | — | — |

## Failure analysis

- **MORI**: {} (failed goal-trials: 0)
- **Manual composition**: {} (failed goal-trials: 0)
- **Surface graph search**: {'invalid_plan': 2, 'validation_failed': 4} (failed goal-trials: 6)
- **Workflow orchestration**: {'invalid_plan': 8, 'validation_failed': 6} (failed goal-trials: 14)
- **LLM tool selection**: {'unavailable': 48} (failed goal-trials: 48)
- **LLM-assisted planning**: {'unavailable': 48} (failed goal-trials: 48)
- **Coding agent**: {'unavailable': 48} (failed goal-trials: 48)

## Baseline comparison

- Baseline: `/Users/ibrahimqazi/Documents/Default Project/benchmark/results/mori2_full/latest.json` (mori.benchmark.v2, 2026-12-19T11:43:48+00:00)
- Total regressions vs baseline on overlapping rows: **0**
- coding_agent: matched=48, regressions=0, improvements=0
- llm_assisted_planning: matched=0, regressions=0, improvements=0
- llm_tool_selection: matched=48, regressions=0, improvements=0
- manual_predefined: matched=48, regressions=0, improvements=0
- mori: matched=48, regressions=0, improvements=0
- surface_graph_search: matched=48, regressions=0, improvements=0
- workflow_orchestration: matched=48, regressions=0, improvements=0

## Honest limitations

- LLM baselines depend on the configured provider/model; when unavailable, rows are marked unavailable and never replaced by fabricated results.
- Repeated trials measure stability of the same configuration; they are not a substitute for independent replication on another platform.
- Passing tests is empirical evidence on declared cases, not a mathematical correctness proof.
- Docker/container isolation is unavailable in this environment; execution isolation is process-level with Python guards and rlimits (reported honestly).
- Cost figures are estimates from published list prices when an external provider is used; local Ollama has no API charge.
