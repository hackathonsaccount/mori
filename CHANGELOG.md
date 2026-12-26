# Changelog

## 3.0.0 — 2026-12-26

MORI 3.0 — Autonomous Capability Discovery Engine. Additive on top of MORI 2.0; all MORI 2.0 routes, schemas, certificates and tests are preserved.

### Added

- **Universal natural-language discovery (Phase 1):** deterministic goal-contract matching with typed contracts, clarification and unsupported-requirement refusal; optional advisory LLM provider (`mori/llm_provider.py`, DeepSeek / OpenAI-compatible / Ollama via env, offline fallback, secret-scrubbed status); full stage pipeline `REQUEST → … → CERTIFICATE`.
- **Autonomous Capability Invention Engine (Phase 2):** gap analysis, bounded templates (`affine_clamp`, `normalize_text`, `filter_rank_topk`), spec/generation, AST audit, independent reference oracles, adversarial tests, mutation audit, ablation, fresh-worker reproduction, full lifecycle with retained rejection reasons; isolated `mori.acie_worker` (restricted builtins, audit hook, rlimits, timeout; process-level isolation only, not a container).
- **Architecture Discovery Intelligence (Phase 3):** persistent architecture/failure/counterexample memory, retrieval and duplicate skipping, advisory recommendations, guided search and 48-goal ablation.
- **Benchmark Arena (Phase 4):** `mori.benchmark.arena.v1`, 7 methods (MORI, manual reference, surface graph search, workflow orchestration, LLM tool selection, LLM-assisted planning, coding agent), repeated trials, Wilson CIs, per-domain breakdowns, generalisation/adversarial metrics, failure analysis, raw exports, baseline regression comparison.
- **Robustness Laboratory (Phase 5):** fresh-seed/noise/outlier/boundary/missing-data/distribution-shift perturbations for parameterised goals, Wilson CIs, failure categories, fresh-worker reproducibility, deterministic replay, honest unavailability for core hand-authored goals.
- **Signed certificates and standalone verification (Phase 6):** Ed25519 key management under `MORI_KEY_DIR`, signed manifest envelope (`mori.signed_certificate.v1`), expiry/revocation, binding to artifact/evidence/goal/registry/version, classes `VERIFIED`, `VERIFIED_WITH_LIMITATIONS`, `INSUFFICIENT_EVIDENCE`, `REJECTED`, `EXPIRED_OR_VERSION_MISMATCH`, reproduction bundles, `mori verify-certificate|keygen|revoke-key|expire-key` CLI.
- **Controlled component ecosystem (Phase 7):** declarative manifest schema with forbidden keys, semver/dependencies, sandboxed local evaluation, registry-assigned trust, explicit activation acknowledgement, revocation, export/import with local re-evaluation; no arbitrary Python or worker-side plugin loading.
- **Structured research missions (Phase 8):** objective interpretation, competing hypotheses, bounded experiment plan, approval gate, independent experiments, failure analysis, refinement, architecture comparison, final evidence report; local/deterministic/non-destructive.
- **Evidence-first discovery network (Phase 9):** publish with re-verified certificate, inspect, annotate, independent replication, reproduction-failure reports, related discoveries, lineage, supersession, exchange import/export; deterministic evidence-quality score, no social metrics.
- **Product UI (Phase 10):** new horizontally scrollable MORI 3.0 nav bar with eight real views — Discovery Studio, Autonomous Invention, Benchmark Arena, Research Missions, Component Ecosystem, Certificate Explorer, Robustness Laboratory, Discovery Network — calling `/api/v3` with loading/error/empty states and explicit non-claims; existing MORI 2.0 UI preserved.
- **API v3 (`/api/v3`):** all endpoints in `docs/MORI_3_API.md`; optional `MORI_API_KEY` auth, `MORI_REQUIRE_API_KEY`, per-IP `MORI_RATE_LIMIT`, audit log, structured errors.
- **Storage:** additive `records` namespace table and `audit_log` table in `RunStore`; existing tables untouched.
- **Dependencies:** `cryptography>=51.0.1`.
- **Docs and reports:** `docs/MORI_3_ARCHITECTURE.md`, `docs/MORI_3_IMPLEMENTATION_PLAN.md`, `docs/MORI_3_EVALUATION.md`, `docs/MORI_3_LIMITATIONS.md`, `docs/MORI_3_SECURITY.md`, `docs/MORI_3_BENCHMARKS.md`, `docs/MORI_3_API.md`, `.env.example`, `reports/`, `examples/`.
- **Tests:** 62 new tests across 10 `tests/test_mori3_*.py` files; total suite 159 passing.

### Changed

- Package version `0.1.0` → `3.0.0` (`pyproject.toml`, `mori/__init__.py`).
- `mori/api.py` includes the v3 router before the static catch-all.
- `mori/planner.py` gained additive ordering hooks for ADI / LLM-assisted planning (default behaviour unchanged).
- README updated for MORI 3.0.

### Unavailable / not claimed

- Live LLM and coding-agent baselines were not measured (no DeepSeek/OpenAI credentials, Ollama not running); adapters + env configuration exist.
- No Docker/container isolation; generated-code containment is process-level Python guards + rlimits.
- Cross-platform reproducibility unavailable (single macOS arm64 machine).
- 30/48 verified MORI goals are not fully certified (28 single-operator composed, 2 `verified_uncertified`); certificates are empirical evidence, not mathematical proof.
- Worker-side plugin loading for ecosystem components is not supported; activated components are a reviewed local catalog.
