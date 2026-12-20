# MORI 2.0 Implementation Plan

Status: Phase 0 baseline plan written before any MORI 2.0 code changes. This plan is based on an inspection of the existing typed engine (`mori/core.py`, `mori/planner.py`), proof lab (`mori/adversary.py`), pipeline (`mori/pipeline.py`), API/storage (`mori/api.py`, `mori/storage.py`), goals (`mori/goals/`), benchmark harness (`mori/benchmark/`), sandbox (`mori/executor.py`, `mori/sandbox_worker.py`) and frontend (`frontend/src/`).

Implementation status (2026-12-20): Phases 0–6 are implemented and verified in this workspace. See [`FINAL_EVALUATION.md`](FINAL_EVALUATION.md) for the final test/build/browser/benchmark evidence and [`MORI_2_LIMITATIONS.md`](MORI_2_LIMITATIONS.md) for explicit boundaries and unavailable measurements.

## 1. Starting point (verified baseline)

- Git: branch `main`, HEAD `a229af7` ("Transform MORI into an evidence-first Discovery Studio").
- Tests: `uv run pytest -q` passes 64 tests.
- Library: 53 components, 55 operators (53 surface + 2 manually declared latent roles), 4 goals, 43 deterministic cases:
  - `energy` 11 cases (3 visible / 4 holdout / 4 adversarial)
  - `features` 10 cases (3 / 4 / 3)
  - `sensors` 11 cases (3 / 4 / 4)
  - `audit` 11 cases (3 / 4 / 4)
- Verified certificates are scoped to the declared library. Type compatibility never produces verification; only sandbox execution plus independent validation does.
- Known environment constraints: Docker daemon unavailable; Ollama unavailable, so live LLM/coding-agent baselines stay honestly unavailable.

## 2. MORI 2.0 target architecture

MORI 2.0 extends the existing engine instead of replacing it. The trust boundary stays the same: planner proposes declarative plans, sandbox executes them, proof lab validates independently.

```
component contracts/code ─► HypothesisEngine (generic, from component information)
                                   │ hypotheses + inferred contracts
                                   ▼
                           type-check / lifecycle
                                   │ PROPOSED → TYPE_CHECKED → TESTING
                                   ▼
request ─► typed planner ─► isolated sandbox ─► independent validators
              ▲                                     │
              │                              counterexamples
              │                                     ▼
              └──── refined contract ◄── CounterexampleRefiner
                                   │
                              CertificateBuilder ─► untrusted artifact
                                                        │
                                                        ▼
                                             IndependentVerifier
                                             (does not import/trust planner)
```

### New modules

| Module | Responsibility |
|---|---|
| `mori/hypotheses.py` | Hypothesis dataclass/model, lifecycle state machine, provenance, contract inference from component metadata + AST implementation analysis, deterministic generation, type-checking against goals, evidence attachment, registry/persistence view. |
| `mori/refinement.py` | Counterexample classification, contract-narrowing proposals, bounded refinement loop, verification of refinements on old/new/adversarial splits, refinement log. |
| `mori/certificates.py` | Versioned certificate artifact builder, canonical hashing/signing (registry/version/identity), independent verification returning `VERIFIED`, `VERIFIED_WITH_LIMITATIONS`, `INSUFFICIENT_EVIDENCE`, `REJECTED`, `EXPIRED_OR_VERSION_MISMATCH`; optional fresh-worker revalidation. |
| `mori/generalisation.py` | Generalisation/transfer evaluation helpers with explicit split provenance; tests on held-out/adversarial/perturbed cases without fabricating coverage. |
| `mori/benchmark/methodology.py` | Benchmark split metadata, domain taxonomy, counts derived from real generators, honest availability rules. |
| `mori/studio_open.py` | Open Discovery Studio component registration: validated declarative component specs loaded from configured JSON, permission/effect declarations, no code execution in API process; explicit "unavailable without trusted code load" boundary. |
| `mori/observability.py` | Search diagnostics, diversity metrics, sandbox/execution observability helpers. |

### Modified existing modules

- `mori/pipeline.py`: attach generated hypotheses, failure/refinement report, certificate verification result and observability fields to run payloads; keep existing keys and stage order stable.
- `mori/api.py`: additive endpoints for `/api/hypotheses`, `/api/runs/{id}/verify-certificate`, `/api/open-studio/...`, `/api/generalisation/...`, `/api/search-diagnostics`; existing endpoints unchanged.
- `mori/storage.py`: additive migration-safe tables if needed (`hypotheses` snapshot index, `component_registrations`); existing `runs`/`run_notes` schema unchanged.
- `mori/planner.py`: additive search diagnostics/diversity reporting fields on `SearchResult`/`SearchStats` without changing candidate ordering.
- `frontend/src/`: new routes/pages for Hypotheses, Verification & Generalisation, Open Studio; navigation additions; keep existing routes intact.

## 3. Phase plan and acceptance criteria

### Phase 0 — Plan (this document)
- Document baseline, exact modules, compatibility risks, technical debt, phase order, realistic scope.
- No production behavior changes.

### Phase 1 — Autonomous hypotheses
Deliverables:
- Hypothesis data model with fields: id, kind, title, claim, status, provenance, contracts, rationale, assumptions, limitations, tests, counterexamples, evidence strength/version, confidence + `confidence_calibrated=false` unless empirically calibrated, parent/version, timestamps.
- Lifecycle transitions: `PROPOSED → TYPE_CHECKED → TESTING → VERIFIED | REJECTED | NEEDS_MORE_EVIDENCE`, with illegal transitions rejected.
- Generic generation from component metadata and implementation source AST (no per-discovery manual declarations). Provenance records the component id, callable qualname, metadata fields and hashed source evidence used to create each hypothesis.
- Type-checking produces at most `TYPE_CHECKED`; it must never produce `VERIFIED`.
- Empirical verification attaches real test evidence from ProofLab/plan evaluation only; hypotheses lacking executable contracts/evidence stay `TYPE_CHECKED` or `NEEDS_MORE_EVIDENCE`.
- Pipeline run includes `hypotheses`; API exposes hypothesis catalog and per-run hypotheses.
- Tests: deterministic generation, provenance completeness, lifecycle transitions, type compatibility ≠ verification, empirical verification updates, API schema.

### Phase 2 — Counterexample-guided refinement
Deliverables:
- Failure classifier covering contract/precondition violations, optimality gaps, statistical significance errors, missing capability, sandbox failures and evidence mismatch.
- Bounded refinement loop with iteration/resource limits, counterexample retention, contract narrowing (preconditions/assumptions/qualities/scope) and tests on old (visible), new (holdout) and adversarial splits.
- Refinements have explicit parent/child lineage and cannot self-verify without re-execution/validation evidence.
- Pipeline attaches refinement report for rejected candidates; tests cover a real rejected candidate (e.g. greedy energy/features) refined to a validated contract or marked `NEEDS_MORE_EVIDENCE` honestly.

### Phase 3 — Independent certificate verifier
Deliverables:
- Certificate artifact includes schema version, MORI version, registry fingerprint, goal identity, plan digest/payload, raw check evidence, digests and expiration optional.
- Independent verifier does not trust `all_passed` or certificate claims. It verifies content digest, identity/version/registry hash, plan structure, evidence completeness, recomputes checks from evidence, cross-checks declared counts, detects missing evidence/tampering/mismatches; optional fresh replay via sandbox + independent validators.
- Exact classifications: `VERIFIED`, `VERIFIED_WITH_LIMITATIONS`, `INSUFFICIENT_EVIDENCE`, `REJECTED`, `EXPIRED_OR_VERSION_MISMATCH`.
- Tests: valid artifact, tampered check/evidence/plan, missing evidence, version mismatch, registry fingerprint mismatch, goal identity mismatch, optional replay verification.
- API endpoint to verify a stored run's certificate; persistence of verification result alongside run (additive field).

### Phase 4 — Benchmark, generalisation, baselines
Deliverables:
- Expand benchmark suite honestly using real generators/oracles: target 8 domains, 40–60 goals, ~500 cases across development/public/visible/holdout/adversarial separation, derived counts only from executed/generated cases.
- New goals must have deterministic generators, independent validators, reference/manual plans where available, and explicit domain metadata. Do not copy cases or fabricate counts.
- Generalisation/transfer module: evaluate verified plans across split provenance (dev/public/heldout/adversarial) and perturbation/transfer scenarios; report what was actually run and unavailable measurements honestly.
- Baselines: meaningful adapters kept fair (same cases/validators/worker); expert manual composition labelled upper bound; unavailable LLM/coding-agent rows stay unavailable.
- Benchmark schema bumped additively (`mori.benchmark.v2` with backward-compatible fields) and docs updated from real run output only.
- Tests cover goal count/domain/case separation invariants and honest unavailability.

### Phase 5 — Open Discovery Studio, search diagnostics, observability
Deliverables:
- Open component registration: declarative JSON component specs with typed ports/contracts and a trusted callable registration path; runtime accepts specs only when validation passes, clearly marks components without trusted callable as unregistered/not executable; never executes arbitrary source from API.
- Search diagnostics: branch/diversity metrics (unique recipes, latent vs surface coverage, type-graph reuse, dead-end/prune reasons) without changing existing candidate ordering.
- Execution observability: sandbox metadata (limits, guards, timing, output hashes, memory) surfaced in runs without leaking hidden inputs/expected values.
- Tests for registration validation/rejection, diagnostics determinism, observability fields.

### Phase 6 — Frontend and documentation
Deliverables:
- New working pages/routes: `#/hypotheses`, `#/verification` (certificate verification + generalisation/observability), `#/open-studio` (component registration), added to nav; existing pages preserved.
- Required docs:
  - `docs/MORI_2_IMPLEMENTATION_PLAN.md`
  - `docs/AUTONOMOUS_DISCOVERY.md`
  - `docs/HYPOTHESIS_GENERATION.md`
  - `docs/COUNTEREXAMPLE_GUIDED_REFINEMENT.md`
  - `docs/CERTIFICATE_VERIFICATION.md`
  - `docs/BENCHMARK_METHODOLOGY.md`
  - `docs/GENERALISATION.md`
  - `docs/SECURITY_MODEL.md`
  - `docs/MORI_2_LIMITATIONS.md`
  - `docs/FINAL_EVALUATION.md`
- Full QA: backend tests, frontend build, browser route checks, document actual results/limitations.

## 4. Compatibility risks and mitigations

- **Hard-coded tests/counts**: existing tests assert 53 components, 55 operators, 2 latent roles, 4 UI goals and 43 cases. Keep the existing declared library and UI goal set intact by default; add extended benchmark goals through a separate registry/suite unless an explicit, tested migration is done. Preserve all existing run payload keys and endpoint shapes.
- **Planner ordering**: any new diagnostics must be additive; candidate ordering and deterministic tests must not change.
- **Latent role duplication**: existing manual latent roles remain for planner compatibility; hypothesis generation derives hypotheses from component information and links existing roles as evidence rather than introducing duplicates that change search results.
- **Performance**: hypothesis AST analysis is cached per registry/process; pipeline generation is bounded.
- **Certificates**: existing certificate payload stays; verification artifact/result added under new keys and endpoints.
- **Sandbox/security**: generated hypotheses never execute generated Python; only registered callables run in the existing isolated worker. Open Studio never imports/evals user code in the API process.
- **Benchmark time**: extended benchmark runs can be expensive; default test suite checks invariants on generated cases without running full LLM baselines. Deterministic expanded runs can be invoked explicitly.

## 5. Technical debt observed

- `mori/adversary.py::build_certificate` currently mixes evidence collection and claim assembly in the planner process. Phase 3 adds an independent verifier; later refactoring can move artifact construction out of `ProofLab` entirely.
- Goal contracts are hand-authored per goal; the expanded benchmark needs a reusable family/generator base to avoid duplicated boilerplate.
- Manual latent roles are embedded in component specs; Phase 1 exposes generic inference but safely retains the two declared roles until inferred equivalents are proven and tests migrated.
- Existing `test_core.py` hard-codes library counts; keep counts stable or update intentionally when adding real components.
- Docker isolation cannot be exercised in this environment; document the subprocess sandbox boundary honestly.

## 6. Realistic scope statement

This implementation delivers working, tested MORI 2.0 subsystems for hypothesis generation/lifecycle, counterexample-guided refinement, independent certificate verification, generalisation evaluation, honest benchmark expansion, declarative Open Studio registration, diagnostics/observability, frontend pages and required documentation. Targets such as 40–60 goals and ~500 cases are pursued with real generators/oracles and split separation; any goal/task that cannot be genuinely supported is reported as partial or unavailable rather than padded. LLM/coding-agent baselines remain unavailable in this environment and are never estimated.
