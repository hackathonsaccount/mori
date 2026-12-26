# MORI 3.0 Implementation Plan

Status: Phases 0–10 implemented in this workspace (2026-12-26) on top of MORI 2.0, version `3.0.0`. This document records the Phase 0 inspection, the phase plan, and what was actually delivered versus limited or unavailable.

## 0. Phase 0 baseline (recorded before MORI 3.0 changes)

- Repository: MORI 2.0 at `a229af7` with uncommitted MORI 2.0 work; package version `0.1.0`.
- Tests: **97 passing** (`uv run pytest -q`); frontend `npm run build` succeeded (Vite >500 kB chunk warning only).
- Library: 53 components, 55 operators (53 surface + 2 latent roles: `viterbi_decode#layered_argmin_path`, `knapsack_cargo_planner#additive_budget_selection`), 4 core goals (43 cases) + 44 extended goals = 48 goals / 500 cases / 8 domains.
- Baseline benchmark (`benchmark/results/mori2_full/latest.json`, `mori.benchmark.v2`, 2026-12-19): MORI 48/48 goals and 500/500 cases verified, 57 candidates → 57 plans, 0 false positives, 18/48 fully certified (4 latent, 14 composed), 30 verified but not fully certified (`verified_uncertified` 2, single-operator composed 28); manual 48/48 500/500; surface graph search 42/48 438/500; workflow orchestration 34/48 354/500; LLM tool selection and coding agent unavailable (Ollama unreachable, no frontier credentials); Docker unavailable. Runner wall clock 77.74 s.
- Existing capabilities: typed planner, isolated declarative worker, proof lab and necessity certificate (`mori.certificate.v2`), 5 classification outcomes and hash-sealed verifier, hypothesis generation, counterexample refinement, generalisation, Open Studio (declarative only, no code loading), observability, full Studio frontend.
- Unavailable at baseline: Ollama/live LLM baselines, coding-agent specs for extended goals, Docker/container isolation verification, Open Studio worker plugin loading, remote component marketplace; core goals lack semantic perturbation.

Compatibility risks identified and preserved:
- Keep 53 components / 55 operators / 2 latent roles, 4 `GOALS`, 43 core cases and `match_goal` unchanged → all new goals are exposed through the extended registry and the universal interpreter only.
- Keep existing run payload keys and `/api` shapes; add `/api/v3` router before the static catch-all.
- Keep `mori.certificate.v2` artifacts and `verify_certificate` semantics; add signing as a separate envelope schema.
- Keep planner ordering unchanged by default; ADI/LLM hints are additive hooks exercised only in their subsystems.
- Never execute generated code in-process; keep worker process isolation and report honestly that it is not a container.

## 1. Phase plan and delivered status

| Phase | Scope | Delivered | Verification |
|---|---|---|---|
| 0 | Inspect repo, baseline tests/build/benchmark, plan | This document, baseline numbers above | `pytest` 97→159, baseline JSON retained |
| 1 | Universal NL discovery + optional LLM provider | `mori/universal.py`, `mori/llm_provider.py`, `/api/v3/universal/*`, `mori universal` CLI, #/discovery-studio | `tests/test_mori3_universal.py` (8 tests) + API tests |
| 2 | ACIE (highest priority) | `mori/acie.py`, `mori/acie_worker.py`, `/api/v3/acie/*`, `mori invent` CLI, #/invention | `tests/test_mori3_acie.py` (7 tests) + API tests |
| 3 | ADI history/memory + ablation | `mori/adi.py`, `/api/v3/adi/*`, `reports/adi_ablation.json` | `tests/test_mori3_adi.py` (5 tests) + 48-goal ablation |
| 4 | Benchmark Arena | `mori/benchmark/arena.py`, `/api/v3/arena/*`, `mori arena` CLI, #/arena | `tests/test_mori3_arena.py` (4 tests) + full 48-goal run |
| 5 | Robustness Lab | `mori/robustness.py`, `/api/v3/robustness/*`, #/robustness, `reports/robustness_summary.json` | `tests/test_mori3_robustness.py` (5 tests) + 48-goal evidence run |
| 6 | Independent certificates, signing, verification CLI | `mori/signing.py`, `mori/cert_verify.py`, `/api/v3/keys/*`, `/api/v3/certificates/*`, `mori verify-certificate|keygen|revoke-key|expire-key`, #/certificates | `tests/test_mori3_signing.py` (8 tests) + API tests + example certificate |
| 7 | Controlled component ecosystem | `mori/ecosystem.py`, `/api/v3/ecosystem/*`, #/ecosystem | `tests/test_mori3_ecosystem.py` (7 tests) + API tests |
| 8 | Structured research missions | `mori/missions.py`, `/api/v3/missions/*`, #/missions, `examples/research_mission/` | `tests/test_mori3_missions.py` (4 tests) + API tests |
| 9 | Evidence-first discovery network | `mori/network.py`, `/api/v3/network/*`, #/network | `tests/test_mori3_network.py` (5 tests) + API tests |
| 10 | Product/UI, docs, examples, reports | 8 new routes in `frontend/src/components/v3/`, nav/styles, six `docs/MORI_3_*` documents, updated README/env/API docs, examples, reports, CHANGELOG | `npm run build`, browser route/console checks, full tests |

## 2. Key design decisions

- **Universal interpretation** is deterministic match over the 48 declared goal contracts with keyword/domain hints, residual-term and out-of-scope detection, clarification questions for under-specified requests and refusal for unsupported requirements. The optional LLM (DeepSeek, OpenAI-compatible, Ollama via env vars) is schema-validated, restricted to registered goals and never overrides the deterministic match, never verifies and never runs code. Its status is disclosed with secret-free fields.
- **ACIE** detects gaps against the goal library, then accepts only three reviewed bounded templates (`affine_clamp`, `normalize_text`, `filter_rank_topk`) with parameter type validation. Generation produces template source; AST audit rejects imports, file/network/subprocess/ctypes/dynamic-code constructs and classes. Evaluation runs in `mori.acie_worker` with independent reference oracles, visible/adversarial cases, mutation audit, ablation (remove component → no verified plan), and fresh-worker reproduction. Promotions require every check; failures stop at the failing stage with retained reasons and counterexamples. State: `PROPOSED → SPECIFIED → GENERATED → TYPE_CHECKED → TESTED → ADVERSARIAL_TESTED → REPRODUCIBLE → VERIFIED → REGISTERED` or `REJECTED`.
- **ADI** stores architecture records per run (idempotent), computes similarity to a goal's contract/profile, skips known-rejected signatures, and emits advisory recommendations (`verification_status: suggestion_only`). `guided_search` only reorders/bias-prunes the typed search; the proof lab is unchanged. `adi_ablation` compares unmodified vs guided candidate sets with fresh-worker validation.
- **Arena** reuses MORI 2.0 goal validators and workers for all methods. `llm_tool_selection` and `llm_assisted_planning` and `coding_agent` use `LLMClient`; `llm_assisted_planning` is an additive hint path (`planner.py` ordering bias) while deterministic search still binds and validates. LLM rows are unavailable when no provider is configured or `--skip-llm` is passed.
- **Robustness** only generates semantic perturbations for extended goals with parameterised generators and independent oracles; core hand-authored goals report perturbation unavailable and still run declared-suite fresh-worker replay. Replay uses the stored plan, seed, per-category count and plan digest.
- **Signing** uses Ed25519 (`cryptography`), private key files under `MORI_KEY_DIR` (default `data/keys`, gitignored) with restrictive permissions, never returned by API/logs. The signed manifest binds artifact/evidence digests, run, goal, registry fingerprint, key fingerprint, nonce, issue/expiry timestamps. Verification enforces signature, binding, expiry, revocation, version/schema/registry/goal identity and recomputes evidence.
- **Ecosystem** is a controlled registry: manifests are declarative, strict schema, forbidden keys include any inline code/source/trust/activation/URL/path; implementation references an ACIE invention id + source digest; evaluation is local sandboxed with independent oracles and the author's tests checked against the oracle; trust is assigned by the registry; activation requires `acknowledge_local_scope`; revocation blocks evaluation/activation; export/import re-evaluates locally and ignores imported verification claims. It does not load plugins into the discovery worker (unavailable, stated).
- **Missions** interpret the objective, form competing hypotheses, plan bounded experiments (`discovery_surface`, `discovery_full`, `counterfactual`, conditional `invention`), gate on approval, run real experiments, compare architectures, reject unsupported hypotheses with reasons and write a final report. No arbitrary-code agent is invoked; no paid calls are made (`budget_usd` limit is local-only).
- **Network** publishes a stored run with its re-verified certificate (signed envelope optional but verified), computes evidence quality from certificate re-verification, signature validity, declared tests, reproducibility, independent replications and failure reports; identity types original/independent replication/modified/failed replication/superseded; annotations are commentary and do not move score; related/lineage use goal/components; local export/import.
- **API v3 security controls**: optional API key for mutations, `MORI_REQUIRE_API_KEY=1` for reads, per-IP rate limit, audit events, structured errors, secret-free payloads. Defaults preserve MORI 2.0 open local mode.
- **UI** keeps the MORI 2.0 identity and top nav; a second sticky nav bar exposes the eight MORI 3.0 views, every action calls a real endpoint, with loading/error/empty states and explicit non-claims/limitations. The new discovery route is separate from the existing `#/run` detail view.

## 3. Acceptance checks

- Existing tests keep passing: 159 total (97 prior + 62 new) pass.
- Existing discovery/certificate compatibility: `mori.certificate.v2` artifacts verify unchanged; signed envelopes wrap rather than alter them.
- Generated components never execute in the API process: asserted in ACIE/ecosystem tests and reported by `GET /api/v3/status`.
- Invalid certificates are rejected: tampering, bad signatures, wrong binding, revoked/expired keys, wrong version/registry/goal.
- Failed hypotheses are never verified: ACIE rejected-stage tests, mission rejected-hypothesis tests, ecosystem failed-evaluation tests.
- LLM failure does not break deterministic discovery: unconfigured provider tests and full offline run.
- Benchmarks reproducible: arena full rerun matched the MORI 2.0 baseline on every overlapping `(goal, method)` row; protocol rerun `benchmark/results/mori3_rerun` matched row-by-row.
- Every new UI route loads without console errors (checked in Chromium).
- Regressions reported honestly: zero regressions vs the MORI 2.0 baseline; limitations documented.
