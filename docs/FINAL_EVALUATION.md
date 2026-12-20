# MORI 2.0 Final Evaluation

Recorded: 2026-12-19. Repository: `/Users/ibrahimqazi/Documents/Default Project`, branch `main`, HEAD `a229af7` with uncommitted MORI 2.0 work (no commit/push performed). All results below are from actual executions in this workspace.

## 1. Summary

MORI 2.0 phases 0–6 are implemented: autonomous hypothesis generation, counterexample-guided refinement, independent certificate verification, 48-goal/500-case extended benchmark with generalisation, declarative Open Discovery Studio, search/execution observability, new frontend pages/routes, and required documentation.

- Backend test suite: **97 tests pass** (`uv run pytest -q`), including 30 new MORI 2.0 test functions in three test modules.
- Frontend build: **succeeds** (`cd frontend && npm run build`, 4.30 s, Vite chunk-size warning only).
- Browser route checks: all 10 routes load with **zero console errors**; key interactions on Hypotheses, Verification and Open Studio work.
- Full extended deterministic benchmark: **48/48 goals verified, 500/500 cases passed** for MORI; **18/48 goals fully certified** (4 latent + 14 composed), 30 verified but not fully certified (28 single-operator composed + 2 `verified_uncertified`); full details in [`BENCHMARK_METHODOLOGY.md`](BENCHMARK_METHODOLOGY.md).
- Unavailable and not fabricated: live Ollama LLM/coding-agent baselines, frontier LLM baselines, Docker isolation, coding-agent specifications for extended goals, Open Studio worker plugin loading, remote component marketplace.

## 2. Verification evidence

### 2.1 Backend tests

Command: `uv run pytest -q`. Result: 97 passed (72 + 25 test progress dots, 100%), no failures. Only deprecation warning shown: Starlette test client recommends `httpx2` instead of `httpx`. New MORI 2.0 coverage:

- `tests/test_mori2_hypotheses_certificates.py` (13 test functions): deterministic generic hypothesis generation, real AST/call-graph evidence, lifecycle legality, type compatibility ≠ verification, empirical evidence vs non-executable roles, failure classification/amendments, pipeline refinement with real splits, bounded/empty refinement behavior, certificate verification for latent/composed, tampering/resealed contradictions, missing evidence, version/registry/goal/expiry mismatches, optional fresh-worker revalidation, API hypotheses/artifact/verify/refinement endpoints.
- `tests/test_mori2_extended_benchmark.py` (9 test functions): 48 goals/8 domains/500 cases/split invariants, deterministic generation and oracle provenance, manual reference plans and validator mutants for extended goals, generalisation splits/perturbation/transfer with hidden boundary, honest unavailable extension rows, benchmark runner smoke on 2 extended goals, methodology/generalisation API, CLI `--extended`/`--goals` parser test.
- `tests/test_mori2_studio_observability.py` (8 test functions): Open Studio type parser/validation rules, persistence as `unregistered_not_executable`, activation requires trusted in-process callable, API rejects code and never activates without trusted path, deterministic order-preserving search diagnostics, sanitized execution observability, pipeline attachment without hidden leakage, diagnostics/observability API and legacy `available: false`.

Existing tests (core library/planner/executor/goals/proof lab/studio/API) continue to pass, preserving 53 components, 55 operators, 2 latent roles, 4 `GOALS`/`GOAL_ORDER` entries, 43 core cases and 4 `match_goal` suggestions.

### 2.2 Frontend

- `npm run build` succeeded: `tsc -b && vite build` in 4.30 s; assets `dist/assets/index-D2_tcw6G.js` (584.63 kB, gzip 157.87 kB) and `dist/assets/index-umWPtTTr.css` (225.29 kB, gzip 38.43 kB). Vite warns the main JS chunk is larger than 500 kB.
- Routes verified in the in-app Chromium browser against `uv run mori serve --port 8000` with a temporary `MORI_DB` in the temp directory: `#/discover`, `#/atlas`, `#/connections`, `#/challenges`, `#/hypotheses`, `#/verification`, `#/open-studio`, `#/map`, `#/benchmark`, `#/method`.
  - All pages rendered their expected titles/content with no console errors.
  - `#/hypotheses`: rendered the 7 generated hypotheses all `TYPE CHECKED`, with provenance/contracts and status filters.
  - `#/verification`: selected the stored energy run, displayed `mori.certificate.v2` artifact, "Verify certificate" returned `VERIFIED` with recomputed checks and why-verified text; "Revalidate in fresh worker" returned fresh-worker revalidated = yes; "Evaluate generalisation" populated declared split provenance.
  - `#/open-studio`: showed 53 declared library components and 0 trusted callables in process; template definition validated ("Validation passed"), submitted and stored as `unregistered_not_executable` with "Not activated" on attempted trusted activation.
  - The local server was stopped after checks; no persistent user database was modified.
- No frontend source changes were made after these checks; the final build after checks produced the same asset hashes.

### 2.3 Recorded benchmark

Artifacts: `benchmark/results/mori2_full/latest.json` (schema `mori.benchmark.v2`, generated `2026-12-19T11:43:48+00:00`) and `benchmark/results/mori2_full/REPORT.md`; raw logs under `benchmark/results/mori2_full/raw/20261219T114230Z/`. Runner wall clock 77.74 s.

| Method | Goals verified | Certified latent / composed | Tests passed | Bound plans | Visible-only successes |
|---|---:|---:|---:|---:|---:|
| MORI | 48/48 | 4 / 14 | 500/500 (100.0%) | 57/57 | 0 |
| Manual composition (upper-bound reference) | 48/48 | — | 500/500 (100.0%) | 48/48 | 0 |
| Surface graph search (latent hidden) | 42/48 | — | 438/500 (87.6%) | 49/51 | 0 |
| LLM tool selection | unavailable | — | — | — | — |
| Workflow orchestration | 34/48 | — | 354/500 (70.8%) | 40/48 | 0 |
| Coding agent | unavailable | — | — | — | — |

MORI extra recorded facts: 0 invalid plans, 0 false positives; 243 search states expanded; avg search 2.475 ms; total wall time 38.45 s; peak RSS 91,701,248 bytes; validator mutants 766/766 rejected, 188/188 clean controls accepted; 48/48 reproducible; 48/48 all-components-essential; 30 goals have single-component solutions; 4 goals certified latent.

Certification breakdown (48 MORI rows): `latent` 4 (`energy`, `features`, `energy_extended`, `selection_realize` — all certified), `composed` 42 (14 certified with all checks passing; 28 are single-operator/simple compositions where singleton-necessity fails), `verified_uncertified` 2 (`cargo_latent_selection`, `viterbi_latent` — validation passes, full emergence certificate incomplete). The independent verifier returns `INSUFFICIENT_EVIDENCE` for these 30 non-fully-certified goals, `VERIFIED` for the 4 latent certified, and `VERIFIED_WITH_LIMITATIONS` for composed certified artifacts.

Note: during final QA the aggregate fields `certified_latent`/`certified_composed` were corrected to count only rows with `certified == true` (all certificate checks passing), matching `certified_goals`; the benchmark was rerun to regenerate the recorded artifacts above. The earlier capture's counts (4/42) were the same rows' classification counts, not full-certificate counts.

## 3. Per-phase deliverables

| Phase | Implemented | Key files | Verification |
|---|---|---|---|
| 0 — Plan | Baseline inspection, architecture, compatibility risks, phase plan | `docs/MORI_2_IMPLEMENTATION_PLAN.md` | Reviewed; baseline counts preserved |
| 1 — Autonomous hypotheses | Lifecycle/state machine, structured model, metadata + AST analysis, 7 archetypes, type-checking, empirical evidence, catalogue, pipeline/API | `mori/hypotheses.py`, `mori/pipeline.py`, `mori/api.py`, `docs/HYPOTHESIS_GENERATION.md` | Hypothesis tests; 7 generated, 2 executable, 2 verified on energy/features runs |
| 2 — Counterexample refinement | Failure classes, contract amendments, bounded rerun, old/new/adversarial verification, child lineage | `mori/refinement.py`, `mori/pipeline.py`, `docs/COUNTEREXAMPLE_GUIDED_REFINEMENT.md` | Real rejected candidates refined to verified children on core goals; bounded/empty tests |
| 3 — Independent certificate verifier | v2 artifact builder, digest/version/registry/goal checks, independent recomputation, five classification outcomes, optional fresh-worker replay, API | `mori/certificates.py`, `mori/api.py`, `docs/CERTIFICATE_VERIFICATION.md` | Tamper/missing/mismatch/revalidation tests pass; browser verification interaction passes |
| 4 — Extended benchmark & generalisation | 44 extended goals/457 cases (8 domains, 500 total), deterministic generators + independent oracles + mutants + manual plans, methodology manifest, split/perturbation/transfer evaluation, benchmark v2, honest unavailable rows | `mori/goals/extended*.py`, `mori/goals/__init__.py`, `mori/benchmark/{methodology,runner,baselines}.py`, `mori/generalisation.py`, `docs/{BENCHMARK_METHODOLOGY,GENERALISATION}.md` | Invariant tests; full benchmark run; generalisation tests and real evaluations |
| 5 — Open Studio, diagnostics, observability | Declarative validation, forbidden keys/permissions, SQLite registrations, trusted-callable-only activation, search branch/diversity/type-graph metrics, sanitized execution observability, API endpoints | `mori/studio_open.py`, `mori/observability.py`, `mori/storage.py`, `mori/planner.py`, `mori/api.py`, `docs/SECURITY_MODEL.md` | 8 tests pass; API and browser interactions verified |
| 6 — Frontend & docs | Hypotheses, Verification & Generalisation, Open Studio pages; nav/routes/titles; shared MORI 2.0 CSS; API type/error updates; 10 required docs; build and browser QA | `frontend/src/components/{Hypotheses,Verification,OpenStudio}.tsx`, `frontend/src/App.tsx`, `Nav.tsx`, `styles/mori2.css`, `api.ts`, `types.ts`; `docs/*.md` | Build succeeds; all routes/interactions checked; 97 tests pass |

## 4. Changed surface (uncommitted)

New modules/tests/docs include `mori/{hypotheses,refinement,certificates,generalisation,observability,studio_open}.py`, `mori/benchmark/methodology.py`, `mori/goals/extended*.py`, `tests/test_mori2_*.py`, `frontend/src/components/{Hypotheses,Verification,OpenStudio}.tsx`, `frontend/src/styles/mori2.css`, the ten `docs/MORI_2_*`/required docs, and `benchmark/results/mori2_full/`.

Modified existing files include `mori/{api,pipeline,planner,storage,adversary,reasoning,cli}.py`, `mori/goals/{__init__,base}.py`, `mori/benchmark/{baselines,runner}.py`, `frontend/src/{App.tsx,api.ts,styles.css,types.ts,components/Nav.tsx}`, updated `frontend/dist` assets, and tests (`test_mori2_*.py`). No commit or push was performed; no core counts or existing public endpoints were removed.

## 5. Known issues, unavailable items and remaining work

- **Unavailable** (honestly reported, not estimated): live Ollama LLM tool-selection baseline, coding-agent baseline, frontier LLM baselines, Docker isolation verification, coding-agent specs for extended goals, Open Studio worker-side plugin loading, remote component marketplace.
- **Remaining work if pursued later**:
  - run live LLM/coding-agent baselines once a local Ollama runtime (or an explicitly configured frontier model) is available;
  - verify container/Docker isolation in an environment with a working daemon;
  - implement trusted worker-side plugin installation if Open Studio components should ever execute in the sandbox (requires explicit trusted code distribution, currently out of scope);
  - optionally extend `mori discover --goal` choices/natural-language matching beyond the core four goals;
  - address the Vite >500 kB chunk warning (code splitting) and Starlette test-client deprecation warning;
  - cross-browser/mobile accessibility audit of the three new frontend pages;
  - independent external replication and larger/real-world datasets beyond the deterministic synthetic suites.
- **Known measurement caveats**: benchmark timings vary between runs (~55 s vs ~78 s runner wall time for the same deterministic suite); only 18/48 MORI goals have all certificate checks passing (4 latent, 14 composed); 28 composed goals are single-operator solutions without a full necessity certificate; 2 latent-role goals are `verified_uncertified`; core goals lack perturbation evaluation; `features`/`sensors` plans had no typed transfer target among the other 47 goals.
- **Warnings**: backend test output includes a Starlette/httpx deprecation warning; frontend build warns about chunk size. Neither blocks functionality.
