# Architecture

MORI is a local Python package (`mori/`) with a built React frontend (`frontend/`), a benchmark harness (`mori/benchmark/`), and a scripted demo-film pipeline (`film/`). All verification is deterministic and runs offline after installation.

## Trust boundaries

```
            ┌──────────────────────────── planner ────────────────────────────┐
request ──▶ │ goal contract (types/qualities only)  →  best-first typed search │
            └─────────────────────────────────────────────────────────────────┘
                                   │ declarative plan DAG (JSON, no code)
                                   ▼
            ┌──────────────────── proof lab (parent process) ─────────────────┐
            │  independent validators/oracles · singleton · surface closure   │
            │  ablation · fresh-worker replay · validator mutation audit      │
            └─────────────────────────────────────────────────────────────────┘
                     │ JSON jobs via stdin/stdout        ▲ JSON results
                     ▼                                   │
            ┌──────────── isolated worker (fresh subprocess) ─────────────────┐
            │  registered callables only · sockets disabled · writes denied    │
            │  RLIMIT_CPU/FSIZE/NOFILE · minimal env · wall-clock timeout      │
            └─────────────────────────────────────────────────────────────────┘
```

- The **planner** never executes components and never sees test inputs, hidden expectations or validation code. It reasons over types, qualities, latent roles and cost priors.
- The **proof lab** runs in the parent process. Validators never import component code and never trust certificates emitted by a plan.
- The **worker** receives declarative jobs only: operator keys, bindings, parameters, inputs. Plans are validated before execution (≤ 64 nodes, known ops, valid references, unique `n<digits>` ids). Generated Python never enters MORI's engine.
- The **LLM/coding-agent baselines** are outside this boundary entirely. The coding agent's Python runs in its own restricted subprocess (`mori/benchmark/code_worker.py`) and is judged by the same goal validators.

## Module map

| Module | Role |
|---|---|
| `mori/core.py` | Type terms (`Type`, `T`, `V`), unification/pattern matching, `Port`, `LatentRole`, `ComponentSpec`, `Operator`, `Registry`, `REGISTRY`; exceptions. Operator keys are `component_id` (surface) or `component_id#latent_role_id` (latent). |
| `mori/components/` | 53 components in 7 modules (`algorithms.py`, `data.py`, `energy.py`, `features.py`, `sensors.py`, `audit.py`, `stats.py`) sharing pure implementations in `mori/algorithms.py`. |
| `mori/vocab.py` | Type constants used across components/goals. |
| `mori/planner.py` | `discover(registry, inputs, outputs, *, include_latent=True, excluded_ops=(), allowed_ops=None, ...) -> SearchResult`; `prune_plan()`. |
| `mori/executor.py` | Parent-side sandbox client: spawns a fresh `python -m mori.sandbox_worker`, passes jobs as JSON, enforces a wall-clock timeout (45 s default), returns per-case results, worker metadata and wall time. |
| `mori/sandbox_worker.py` | Isolated worker: disables sockets, denies file writes after imports, sets `RLIMIT_CPU` (20 s default), `RLIMIT_FSIZE=0`, modest `RLIMIT_NOFILE`, minimal environment; canonical JSON output hashing. |
| `mori/goals/base.py` | `TestCase`, `CaseCheck`, `check`, `Goal`, `aggregate_checks`, `suite_counts`, `mix`, `SUITES = ("visible","holdout","adversarial")`. |
| `mori/goals/{energy,features,sensors,audit}.py` | Goal contracts, deterministic scenario generators, independent oracles/validators, reference outputs, mutants, manual reference plans. |
| `mori/goals/__init__.py` | `GOALS`, `GOAL_ORDER = ("energy","features","sensors","audit")`, `goal_summary`, deterministic `match_goal(request)` with confidence, matched terms and suggestions (threshold `MIN_MATCH_SCORE=2`). |
| `mori/adversary.py` | Proof lab: `PlanEvaluation`, `ProofLab`, `evaluate_many`, singleton check, surface closure, ablation, reproducibility, validator audit (`validator_audit`), `counterfactual`, `build_certificate`, `proof_payload`. |
| `mori/pipeline.py` | `run_discovery(goal_id, *, request, exclude_components, on_event, should_cancel, registry, max_candidates)`; emits real stage events; six stages `decompose → search → synthesise → execute → adversarial → certify`; supports mode `counterfactual`. |
| `mori/storage.py` | SQLite `RunStore` (`runs` table, JSON payload per run) at `data/mori.sqlite3`; `list_runs`, `get_run`, `default_store`, `reset_default_store`. |
| `mori/catalog.py` | `build_catalog()`: stats, family/stage orders, components, operators, edges, latent roles; `compute_edges`, `component_detail`. |
| `mori/api.py` | FastAPI app and endpoints; SSE discovery stream; static serving of `frontend/dist` with SPA fallback. |
| `mori/cli.py` | `mori serve`, `discover`, `benchmark`, `catalog`. |
| `mori/benchmark/` | `runner.py` orchestrates methods × goals; `baselines.py` implements manual, surface search, workflow orchestration, LLM tool selection and coding agent; `binding.py` deterministic typed binder for operator sequences; `llm.py` Ollama client; `code_worker.py`/`code_exec.py` restricted code baseline. |

## The library

Catalog statistics (from `GET /api/catalog`):

- **53 components**, **55 operators** (53 surface + 2 latent roles), **50 type edges** (48 surface + 2 latent).
- Families: Optimize 4, Graph 1, Audit 7, Data 4, Text 2, Energy 10, Features 6, Sensors 8, Stats 9, Signal 2.
- Stages: infer 21, ingest 6, shape 17, report 5, verify 4.
- Latent roles:
  - `viterbi_decode#layered_argmin_path` — "layered min-cost path solver": solve any finite-horizon additive-cost decision problem whose states and transitions form a layered acyclic graph; guarantee: global optimum on the compiled finite-state model (backpointer proof).
  - `knapsack_cargo_planner#additive_budget_selection` — "additive budget selector": choose a subset of indivisible items maximising additive value under one additive capacity constraint; guarantee: global optimum for the additive 0/1 model (DP induction over capacity).

Surface contracts carry typed ports, quality tags (e.g. `tabular`, `uniform_grid`, `layered_acyclic`), preconditions, guarantees/effects and constraints. Qualities are used by the planner to separate data compatibility from semantic/operational compatibility.

## Planner

`mori/planner.py` implements best-first search over states of bound typed artifacts and operators:

- **Backward relevance closure** computes the operators/types that can reach the goal outputs, pruning irrelevant branches before binding.
- **Operator binding** unifies output port type patterns against available artifacts while respecting quality requirements; a binding cap prevents combinatorial blow-up.
- **Relaxed additive heuristic** estimates remaining cost/steps to the goal, with tie-breaking on node count and operator order; operator sort keys prefer cheaper, deterministic orderings.
- **Capability-dominance pruning** discards a new state when another state already offers every goal-relevant type/quality at no higher cost.
- **Structural deduplication** of recipes and plans; `prune_plan()` removes dead nodes and renumbers ids canonically.
- Limits: `max_expansions=2400`, `max_candidates=10`, `max_depth=20`; `excluded_ops` removes an operator (and excluding a component id removes its surface and latent operators); `allowed_ops` restricts the operator set (used for surface-only closure).
- `SearchResult` includes `candidates`, `stats` (states generated/expanded/pruned, operators available, literal steps) and `literal_steps_explored`.

Discovery is fast because the space is typed and small: energy search is ~15 ms with 53 states generated, 48 expanded, 54 pruned, 14 available operators (13 surface + 1 latent), 470 literal steps, and 2 candidates. Correctness is never inferred from search; every candidate goes to the proof lab.

## Goals and independent validation

All suites are deterministic (seeded generators in code; no fixture files with hidden expectations exposed to methods). Suites are `visible`, `holdout` and `adversarial`; holdout and adversarial contexts are not exposed in run payloads (`case_detail` sets `context: None` there).

| Goal | Inputs → outputs | Cases (V/H/A) | Independent oracle/validator | Mutants |
|---|---|---|---|---|
| **Energy** (`energy`) | `RawCSV<LoadRow>` load, `RawCSV<TariffRow>` tariff, `RawJSON<BatterySpecRaw>` battery, `RawJSON<SitePolicyRaw>` policy → `Schedule<Battery>`, `ScheduleCertificate<Battery>` | 3/4/4 = 11 | `scipy.optimize.milp` optimum for the 24-hour battery problem; validator independently parses inputs, physically replays the hourly schedule, checks import cap, power/SoC bounds, terminal reserve (`terminal SoC ≥ initial`), bill accounting vs MILP optimum within policy tolerance, and certificate consistency. | 3 cases × (unmodified clean control + 5 corruptions: import cap breach, terminal reserve shortfall, grid export violation, forged certificate numbers, no battery action) = 15 mutants + 3 controls |
| **Features** (`features`) | `RawCSV<FeatureRow>` features, `RawJSON<BudgetPolicyRaw>` policy → `FeatureSet<Churn>`, `SelectionCertificate<Churn>` | 3/4/3 = 10 | Brute-force exact enumeration optimum (independent of component code); validator checks feasibility, exact optimal gain, and certificate fields. | 15 mutants + 3 controls across 3 cases |
| **Sensors** (`sensors`) | `RawCSV<SensorRow>` → `CouplingDiagnosis<Sensor>` | 3/4/4 = 11 | Reference preprocessing (resample `dt=1.0`, `max_gap_s=8.0`, linear detrend, z-score), lag scan ±10, circular-shift surrogate test (249 permutations, seed 1729, guard `n//8`, α=0.004, min effect 0.2); validator rejects effect-size-only claims that lack calibrated p-values. | 13 mutants + 3 controls across 3 cases |
| **Audit** (`audit`) | `RawCSV<LedgerRow>` ledger, `RawJSON<AuditPolicyRaw>` policy → `AuditReport<Payments>` | 3/4/4 = 11 | Independent parsing/replay of the ledger policy (10-day window, vendor similarity ≥ 0.84, amount tolerance 0.5%, missing-invoice rules, currency match), union-find recoverable totals per group, report consistency. | 15 mutants + 3 controls across 3 cases |

Every goal exposes `manual_plan()` (used only by the manual upper-bound baseline), `mutants(case, valid_outputs)` (validator audit) and a `manual_predefined` reference plan. In the validator audit, clean unmodified controls must be accepted and corrupted mutants must be rejected.

## Proof lab and necessity certificate

`mori/adversary.py` evaluates every proposed candidate through the isolated worker and independent validators, then builds the certificate outside the planner:

- **passes_all_suites** — all visible, holdout, adversarial cases pass.
- **no_single_component_solves_it** — singleton check: 0 single-operator plans bind raw inputs to required outputs (tested across the whole registry, including latent roles).
- **no_advertised_only_composition_survives** — surface-closure check: run the planner with latent roles disabled, execute and validate through the same pipeline; require no verified plan. Included for `latent` classification; omitted for `composed`.
- **every_component_is_essential** — leave-one-out ablation: for each component used by the verified plan, rerun discovery with that component excluded and require no verified plan. Reports each ablation result.
- **reproducible_in_fresh_worker** — run the verified plan in a second fresh worker; compare canonical SHA-256 output hashes for every case and report both worker PIDs.
- **validator_catches_corruptions** — reject all mutants and accept all clean controls.
- **sandboxed_execution** — every case ran in the isolated worker with resource guards.

The certificate payload also contains: `classification`, `claim`, `all_passed`, `verified_plan` (digest, sequence, node_count, latent_ops, uses_latent, signature), `latent_contributions`, `emergence`, `counts`, `scope_note`. Counterfactual certificates have `all_passed: false`, a single check `candidates_survive_validation`, `reason`, and `rejected_candidates`; no capability is claimed.

Counterfactual mode is a real pipeline re-run with components excluded: e.g. `exclude_components=["viterbi_decode"]` on energy produces 1 candidate (10 nodes, 0/11) and `no_viable_capability`; excluding `knapsack_cargo_planner` on features produces 1 candidate (5 nodes, 0/10) and `no_viable_capability`.

### Energy run in detail (canonical demo)

- **Question:** "Keep a factory under its 46 kW grid cap and cut its power bill using a 40 kWh battery."
- **Search:** 53 states generated, 48 expanded, 54 pruned, 14 operators available (13 surface + 1 latent), 470 literal steps, 2 candidates.
- **Candidate 1 (rejected, greedy):** 10 nodes including `greedy_threshold_controller`; 0/11 (visible 0/3, holdout 0/4, adversarial 0/4); first failure visible-1: sandbox `PreconditionError` — "schedule failed physical replay: terminal SoC 16.274 kWh below required 20.0 kWh".
- **Candidate 2 (verified, latent):** 12 nodes, 11 distinct components (`csv_parse` twice): `csv_parse → load_profile_normalizer → battery_spec_loader → site_policy_loader → csv_parse → tariff_normalizer → battery_control_model → compile_objective_lattice → viterbi_decode#layered_argmin_path (n8) → realize_battery_schedule → simulate_battery → certify_battery_schedule`. 11/11 (visible 3/3, holdout 4/4, adversarial 4/4). Visible-1: cost 154.100146, peak 44.5/44.5 kW (limit 44.5 kW in that case), terminal SoC 20.0 kWh. All 11 components essential; 7/7 certificate checks; fresh-worker PIDs 1777 and 1778 with 11 identical hashes; validator 15/15 mutants rejected, 3/3 controls accepted.

The other verified plans:

- **Features (latent, 7 nodes):** `csv_parse → feature_catalog_builder → budget_policy_loader → selection_problem_builder → knapsack_cargo_planner#additive_budget_selection (n4) → realize_feature_selection → evaluate_feature_selection`; 10/10; 7/7 essential; 15/15 mutants, 3/3 controls. First candidate (greedy) rejected 0/10; on visible-1 it is feasible at $49/$55 but gains 143 vs optimum 149 (exact panel costs $53: `sig_01, sig_03, sig_06, sig_07, sig_08, sig_09, sig_10`).
- **Sensors (composed, 7 nodes):** `sensor_log_parser → sensor_resampler → sensor_linear_detrend → sensor_zscore → cross_correlate_sensors → circular_shift_coupling_test → compose_coupling_report`; 11/11; 7/7 essential; 13/13 mutants, 3/3 controls; 6 certificate checks; advertised-only plan also verified.
- **Audit (composed, 8 nodes):** `csv_parse → ledger_normalizer → audit_policy_loader → payment_pair_generator → payment_pair_scorer → duplicate_policy_classifier → union_find_components → compose_audit_report`; 11/11; 8/8 essential; 15/15 mutants, 3/3 controls; 6 certificate checks; advertised-only plan also verified.

## Pipeline, API, storage, CLI

`run_discovery` returns a complete serialisable run object with keys including: `id, created_at, completed_at, request, goal_id, goal_title, goal_short_title, family, accent, mode, excluded_components, status, classification, goal, stages, logs, search, candidates, verified_candidate` (digest string), `proof, validator_audit, reproducibility, ablation, singleton, surface_closure, certificate, counterfactual, artifact_preview, sandbox, environment, timings, error`.

`artifact_preview` carries one visible case's real outputs and execution time. Stage events and logs are emitted only after the work they describe has completed; an SSE client can disconnect and the pipeline cancels cleanly (`should_cancel`).

**FastAPI endpoints** (`mori/api.py`):

- `GET /api/health` — component/operator/latent counts, goals, stored runs, benchmark availability, frontend build status.
- `GET /api/goals`, `GET /api/goals/{goal_id}`, `POST /api/match` — goal summaries and deterministic request matching.
- `GET /api/catalog`, `GET /api/components/{component_id}` — typed library inspection and edges.
- `POST /api/discover` → `{status, match, run}`; `GET /api/discover/stream` — SSE stage/log/progress events and final run.
- `GET /api/runs`, `GET /api/runs/{run_id}` — persisted runs from SQLite (`data/mori.sqlite3`).
- `GET /api/runs/{run_id}/interpretation|dna|replay|lineage` — deterministic interpretation, Discovery DNA, recorded-event replay, structural-overlap lineage.
- `GET /api/runs/{run_id}/certificate?format=json|markdown|html` and `/bundle` — proof certificate exports and a reproduction bundle.
- `POST /api/runs/{run_id}/reproduce` — fresh-worker re-execution of the verified plan with a comparison report.
- `GET|PUT /api/runs/{run_id}/annotation` — persisted star, research note and tags (`run_notes` table).
- `GET /api/atlas`, `/api/archive/failed`, `/api/connections`, `/api/challenges` — recorded-run atlas, failed-run archive, hypothesis-only contract connections and challenge progress computed from stored runs.
- `POST /api/counterfactual/predict`, `POST /api/counterfactual/compare`, `POST /api/counterfactual` — evidence-based prediction, comparison of two recorded runs, and a real fresh counterfactual discovery run. Requests validate ids and require at least one component exclusion or `include_latent: false`.
- `GET /api/benchmark`, `/api/benchmark/report`, `/api/benchmark/raw` — latest benchmark JSON (flat), Markdown report, raw logs.
- `GET /api/method` — tagline, definition, `not_claimed`, six pipeline stages, classifications, nine references.
- Catch-all serves `frontend/dist`, so one process serves the whole product.

The studio logic lives in `mori/reasoning.py` (non-certifying deterministic interpretation), `mori/studio_core.py` (evidence profile, candidate science, DNA, replay, compare, counterfactual prediction, reproduce, annotations), `mori/studio_exports.py` (JSON/Markdown/HTML certificate and bundle) and `mori/studio_library.py` (atlas, lineage, connections, failed archive, challenges), exposed through the `mori/studio.py` façade.

**CLI:** `mori serve [--host --port --reload]`, `mori discover --goal <id> | --prompt "..." [--exclude COMPONENT ...] [--json] [--verbose]`, `mori benchmark [--skip-llm] [--skip-coding-agent] [--output-dir DIR] [--notes TEXT]`, `mori catalog`.

## Frontend

React 19 + Vite 6 + strict TypeScript, custom CSS and Fontsource variable fonts (Fraunces, Instrument Sans, JetBrains Mono). Hash routes:

- `#/discover` — one-box request ("What would you like to make possible?") with debounced deterministic matcher preview, refusal with suggestions, pinned goals, recent runs, goal cards, optional guided tour and persisted Beginner/Researcher mode. Submitting streams a live discovery run via SSE.
- `#/run/:id` — Discovery Studio with tabs: Overview (interpretation, requirement map, capability landscape, plan graph, certificate/proof), Candidates (plain-language exploration + candidate science), Experiments (validator audit, ablation, singleton/surface closure, reproducibility), Evidence (evidence ladder/ledger, exports, reproduce, annotation), Replay, DNA, Counterfactual Laboratory, Lineage. Deep links survive reload and show "Loaded from record".
- `#/atlas` — Discovery Atlas: search/filter recorded runs, star/annotate, compare two runs.
- `#/connections` — hypothesis-only Unexpected Connections with expandable detail and kind filters.
- `#/challenges` — four guided experiments with hints, one possible route, launch and progress/best run derived from stored runs.
- `#/map` / `#/map/:componentId` — capability map: typed edges between components, family/stage filters, component inspector showing surface contract and latent role (e.g. `viterbi_decode`).
- `#/benchmark` — headline cards, method scoreboard, per-goal rows, failure notes, provenance; states unavailable LLM/coding-agent rows honestly.
- `#/method` — definition, what is not claimed, six-stage pipeline, classifications, references.

State: `UiProvider` persists `mori.mode`, `mori.onboarded` and pinned `mori.savedGoals` in `localStorage`. Onboarding is optional and skippable, traps focus, closes on Escape, and can launch a goal directly. DiscoveryStudio contains reusable `components/studio/*` modules (requirement map, run landscape, evidence ladder, DNA, replay, counterfactual lab, lineage, candidate science); graph views include textual/alternative representations.

Design language: warm ivory paper, soft charcoal ink, muted lavender / pale blue / sage / clay accents, serif display with italic emphasis, mono micro-labels, hairline rules, calm motion with `prefers-reduced-motion` support. The product was browser-QA'd in Chromium across all routes, live runs, replay, annotations, exports, compare, counterfactual fresh runs, onboarding, keyboard `/` focus, mode switching and responsive widths (390, 768, 1024, 1440 px) with zero console/page errors and no horizontal overflow.

## Benchmark harness

`mori/benchmark/runner.py` runs `METHOD_ORDER = ("mori","manual_predefined","surface_graph_search","llm_tool_selection","workflow_orchestration","coding_agent")` on the four goals and writes `benchmark/results/latest.json` (`schema: mori.benchmark.v1`), `REPORT.md`, and raw logs. Every plan-based method's plan is executed in the same isolated worker and judged by the same validators on all 43 cases. LLM tool selection (local Ollama, 3 attempts, temperature 0, seed 0, think false, num_ctx 4096) and coding agent (2 attempts, num_predict 2400, early stop when verified) are recorded per-goal as unavailable if the Ollama endpoint is unreachable — never estimated. See [`BENCHMARK.md`](BENCHMARK.md).

## Demo-film pipeline

The film is a code-rendered motion-graphics film synchronized to narration and real captured data:

1. `film/script.json` — eight narration segments (2:36 of speech). `film/tts.py` synthesises 48 kHz mono WAVs via `edge-tts` (`en-US-AndrewNeural`, rate `+5%`) and saves word-boundary JSON.
2. `film/build_timeline.py` — derives scene spans, VO offsets and `film/timeline.json` (172.276 s, 5169 frames @ 30 fps, 1920×1080).
3. `film/collect_data.py` — captures real API payloads (`film/assets/data/all.json`) from a running server: catalog, goals, method, four runs, two counterfactuals, unsupported response, benchmark. `film/capture_app.py` captures real app screenshots with Playwright.
4. `film/js/{core,scenes1,scenes2,scenes3}.js` — canvas stage (`film/stage.html`) with helpers for timed text/shapes/images, count-ups, plan-chip flows, charts and scene transitions. Every on-screen number is read from the captured payloads; timing uses the narration word boundaries.
5. `film/mix_audio.py` — places narration at `vo_start_global`, synthesises an original ambient bed (pads, felt-piano motif, air) with numpy, ducks it under narration (`music_gain 0.30`, `narration_gain 0.94`), writes 48 kHz stereo `mix.wav`.
6. `film/render.py` — serves `film/`, renders frames in parallel headless-Chromium workers via `frameDataURL(t, quality)` piped to H.264 encoders, concatenates stream copies and muxes AAC audio into `film/MORI-demo.mp4`.
7. `film/make_srt.py` — builds `film/MORI-demo.srt` from word timings.

Details, timings and the full script are in [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md).
