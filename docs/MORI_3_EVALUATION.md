# MORI 3.0 Evaluation

Recorded: 2026-12-26, in this workspace (`/Users/ibrahimqazi/Documents/Default Project`), MORI `3.0.0`. All numbers are from actual executions in this environment. Unavailable measurements are stated as unavailable, never estimated.

## 1. Summary

- **Backend tests:** `uv run pytest -o addopts="" -q --disable-warnings` → **159 passed** (97 existing + 62 new MORI 3.0 tests across 10 files).
- **Frontend build:** `cd frontend && npm run build` → succeeds (`tsc -b && vite build`); only the pre-existing Vite >500 kB chunk warning.
- **Browser route checks:** all 8 new routes and 10 existing MORI 2.0 routes load in Chromium with **zero console errors**, no unexpected `.v3-error`, no horizontal overflow at the default desktop viewport. Key interactions were exercised (interpret/run universal discovery, create key, sign a run, create a mission, run inner arena, refresh ecosystem/robustness/network).
- **MORI 2.0 protocol rerun** (`benchmark/results/mori3_rerun/latest.json`): MORI 48/48 goals, 500/500 cases, 57→57 plans, 0 invalid, 18/48 certified (4 latent, 14 composed); **zero row-level differences** from `benchmark/results/mori2_full/latest.json`. Wall clock 67.49 s vs baseline 77.74 s.
- **Benchmark Arena, full 48 goals** (`benchmark/results/arena/latest.json`): MORI 48/48 (100%, Wilson 95% CI [0.926, 1.000]), 500/500 tests; manual 48/48 500/500; surface graph search 42/48 (87.5%) 438/500; workflow orchestration 34/48 (70.8%) 354/500; LLM tool selection, LLM-assisted planning and coding agent **unavailable** (no provider configured, `--skip-llm`); **0 regressions** vs baseline on overlapping rows.
- **ADI ablation** (all 48 goals, non-empty memory): guided planner produced 49 candidates vs 57 baseline with 28 duplicate candidates skipped; **48/48 goals retained verified candidates, 0 regressions**.
- **Robustness Laboratory** (all 48 goals, seed 20261226, 2 per category): 44 goals with parameterised generators ran **482 perturbation cases, 443 passed, 39 failed** (21 goals had at least one failure); 4 core hand-authored goals report perturbation **unavailable**. All fresh-worker re-runs and deterministic replays were reproducible. Cross-platform reproducibility is **unavailable** (single platform).
- **Examples:** generated component, research mission, signed certificate + verification report, reproduction bundle, universal discovery artifacts under `examples/`; generated component source never executed in the API process.

## 2. Test evidence

Command: `uv run pytest -o addopts="" -q --disable-warnings`. Result: `159 passed, 1 warning in 59.47s` (warning: pytest-asyncio default fixture loop scope). The 62 new test functions:

| File | Tests | Focus |
|---|---:|---|
| `tests/test_mori3_universal.py` | 8 | provider unconfigured/secret scrubbing, JSON parsing, canonical match, clarification, refusal, full offline pipeline, catalog, explicit LLM mode fallback |
| `tests/test_mori3_acie.py` | 7 | all 3 templates reach `REGISTERED`, unsupported refusal, bad params, persistence, AST audit, worker blocking file/network/import, template-specific adversarial/oracle coverage |
| `tests/test_mori3_adi.py` | 5 | advisory separation, idempotent ingest, memory effect on guided search, ablation no-regression and fast mode |
| `tests/test_mori3_robustness.py` | 5 | all mutation families, deterministic seed, persistence/replay, same-seed determinism, honest core-goal unavailability, unknown replay |
| `tests/test_mori3_signing.py` | 8 | Ed25519 keys metadata-only, sign/verify/tamper, revocation/expiry, version/registry/goal binding, legacy artifact distinction, standalone CLI, reproduction bundle |
| `tests/test_mori3_ecosystem.py` | 7 | manifest validation/forbidden keys, lifecycle, tamper rejection, export/import re-evaluation, author-expected vs oracle, dependencies/semver, revocation |
| `tests/test_mori3_arena.py` | 4 | schema/unavailability, rows/raw/report, baseline comparison/per-domain, repeated-trial reproducibility |
| `tests/test_mori3_missions.py` | 4 | approval gate + bounded invention, architecture comparison/counterfactual rejection, unsupported objective, cancel |
| `tests/test_mori3_network.py` | 5 | publish/inspect/annotate/related/lineage, history/duplicate rejection, replication/failure/supersession, exchange import/export tamper, inspection |
| `tests/test_mori3_api_v3.py` | 9 | status, universal, auth open/env-gated/reads, rate limit, keys/sign/verify/revocation/bundle, ACIE/ecosystem lifecycle, robustness+ADI, arena+baseline, missions approval/report, network end-to-end |
| **Total** | **62** | |

## 3. Frontend and browser QA

Build output: `tsc -b && vite build` succeeded; assets `frontend/dist/assets/index-C9ZLpMzV.js` and `index-E-0Ph1iJ.css`; pre-existing large-chunk warning only.

Browser QA against `uv run mori serve --port 8017` (temporary `MORI_DB`; the key creation test briefly wrote `data/keys/` which was removed afterward):

- MORI 3.0 routes checked: `#/discovery-studio`, `#/invention`, `#/arena`, `#/missions`, `#/ecosystem`, `#/certificates`, `#/robustness`, `#/network` — every page rendered its expected title/h1, no console errors, no `.v3-error`, no overflow.
- Existing MORI 2.0 routes re-checked: `#/discover`, `#/benchmark`, `#/open-studio`, `#/atlas`, `#/connections`, `#/challenges`, `#/hypotheses`, `#/verification`, `#/map`, `#/method` — all load without console errors.
- Interactions: Discovery Studio interpret ("Normalize whitespace…" → matched `text_normalize`, 89.2% confidence, contract shown) and full run (stage reached `CERTIFICATE`, classification `composed`, ADI memory updated); Certificate Explorer created an Ed25519 key, signed a stored run, and the server verification disputed nothing about signature validity (signature valid, evidence classification `INSUFFICIENT_EVIDENCE` for a non-certified text_normalize run); Research Missions created a mission at `awaiting_approval` from the default objective; Benchmark Arena ran the core 4-goal arena from the UI; Ecosystem/Robustness/Network refresh loaded live data.

Screenshots were captured during QA and then removed at the user's request; no screenshot files are shipped.

## 4. Benchmark evidence

### 4.1 MORI 2.0 protocol regression rerun

`uv run mori benchmark --extended --skip-llm --skip-coding-agent --output-dir benchmark/results/mori3_rerun`. Result (schema `mori.benchmark.v2`):

| Method | Goals | Tests | Proposals → plans | Certified | Search ms |
|---|---|---|---:|---|---:|
| MORI | 48/48 | 500/500 | 57 → 57 | 4 latent + 14 composed | 3.118 |
| Manual | 48/48 | 500/500 | 48 → 48 | — | 0.0 |
| Surface graph search | 42/48 | 438/500 | 51 → 49 | — | 2.931 |
| Workflow orchestration | 34/48 | 354/500 | 48 → 40 | — | 3.481 |

LLM tool selection and coding agent unavailable (skipped by configuration; Ollama not running, no provider credentials). Row-by-row comparison of `(method, goal_id)` verified status, test counts, classification and certification against `mori2_full/latest.json`: **0 differences**. Environment difference: `mori_version` `3.0.0` vs `0.1.0`. Validator mutants 766/766 rejected.

### 4.2 Benchmark Arena (full 48 goals, 1 trial, LLM skipped)

`uv run mori arena --extended --skip-llm --notes "…"` → `benchmark/results/arena/latest.json`, `REPORT.md`, raw logs `raw/arena_*`. Wall clock 56.72 s. 336 rows (7 methods × 48 goals).

| Method | Available | Completion (Wilson 95% CI) | Tests | Invalid plan rate | Certified unique | Mean latency ms |
|---|---|---|---:|---:|---:|---:|
| MORI | yes | 48/48 100% [0.926, 1.000] | 500/500 | 0.0% | 18 | 633.9 |
| Manual reference | yes | 48/48 100% [0.926, 1.000] | 500/500 | 0.0% | 0 | 193.1 |
| Surface graph search | yes | 42/48 87.5% [0.753, 0.941] | 438/500 | 3.9% | 0 | 162.7 |
| Workflow orchestration | yes | 34/48 70.8% [0.568, 0.818] | 354/500 | 16.7% | 0 | 128.7 |
| LLM tool selection | no | unavailable | — | — | — | — |
| LLM-assisted planning | no | unavailable | — | — | — | — |
| Coding agent | no | unavailable | — | — | — | — |

Per-domain breakdown, failure analysis and the ROWS are in the report. Baseline comparison: 0 regressions across overlapping rows (`mori`, `manual_predefined`, `surface_graph_search`, `workflow_orchestration` all matched 48/48 with no regressions). Failure analysis: surface graph search 2 invalid_plan + 4 validation_failed; workflow 8 invalid_plan + 6 validation_failed; LLM/coding-agent methods 48 unavailable each.

### 4.3 ADI ablation

`reports/adi_ablation.json` — 48 goals, memory populated by ingesting one fresh run per goal, each arm validated in isolated workers by independent goal oracles (not the full certificate proof lab). Baseline 57 candidates; guided 49 candidates with 28 historical-rejection duplicates skipped; 48/48 goals retained at least one verified candidate in both arms; 0 regressions; search wall time 237.4 ms vs 197.56 ms (noisy microbenchmark).

### 4.4 Robustness Laboratory

`reports/robustness_summary.json` — 48 goals, seed 20261226, 2 cases per category. 44 extended goals generated 482 cases across `fresh_seed`, `noise`, `outlier`, `boundary`, `missing_data`, `distribution_shift`; 443 passed, 39 failed. Failure categories were `precondition_violation` and `execution_error` (e.g. `selection_problem_build` 8/12, `interval_scheduler` 9/11, `csv_parse` 10/12). The 4 core hand-authored goals reported semantic perturbation unavailable; their declared suites (500 cases total across 48 goals) replayed reproducibly in fresh workers. All fresh-worker and deterministic replays reported `reproducible: true`; `cross_platform_reproducibility` unavailable. These figures are scoped to the tested generators, mutation families and seed — not a general robustness proof.

### 4.5 Examples generated

- `examples/generated_component/`: `acie_invention.json` (REGISTERED `gen_affine_clamp_50f33a77`), `component_spec.json`, `generated_component.py` (shown for inspection only; never imported).
- `examples/research_mission/`: `mission_request.json`, `mission.json` (approval gate blocked then completed with `bounded_component_invented`), `final_report.json`, `final_report.md`.
- `examples/certificate/`: `signed_certificate.json` (Ed25519, `csv_dedupe`), `mori-example-key.pem`, `verification_report.json` (`VERIFIED_WITH_LIMITATIONS`, signature valid, explicit trust store), `reproduction_bundle.json`. Standalone CLI verification with `--trusted-key` and `--require-signature` returned rc 0 and the same classification.
- `examples/universal_discovery/`: `interpretation.json`, `run_result.json`.

## 5. Known issues and remaining work

- LLM baselines (tool selection, LLM-assisted planning, coding agent) were not measured because no DeepSeek/OpenAI credentials were configured and local Ollama was unavailable. The adapters and env configuration exist and are tested for graceful unavailability and secret scrubbing; live numbers remain to be collected in an environment with credentials.
- Docker/container isolation is unavailable; generated code containment is process-level with Python guards and rlimits.
- Cross-platform reproducibility is unavailable (single macOS arm64 machine).
- Core hand-authored goals have no semantic perturbation generator, so robustness for them covers only declared-suite replay.
- 30/48 verified MORI goals are not fully certified (28 single-operator composed and 2 `verified_uncertified` latent-role goals) due to the existing singleton-necessity rule; the certificate verifier correctly returns `INSUFFICIENT_EVIDENCE` for them.
- The Vite chunk-size warning and pytest-asyncio warning remain.
- Benchmark timings vary run to run; use recorded JSON, not wall clock as a constant.
