# MORI 3.0 Architecture — Autonomous Capability Discovery Engine

MORI 3.0 is an additive extension of MORI 2.0 (version `3.0.0`). Every MORI 2.0 module, endpoint, route, certificate schema and test still works; the new subsystems sit beside them and share the same typed engine, isolated worker and independent proof lab. No existing behaviour was rewritten or removed.

## 1. Design principles

1. **Deterministic verification is the only authority.** An LLM, an ADI suggestion, an ecosystem manifest or a network record can propose, rank or describe — never verify. Only isolated execution plus a goal's independent validator/oracle produces verification evidence.
2. **Generated code never runs in the API process.** ACIE and ecosystem evaluation always send source to a short-lived subprocess (`mori.acie_worker`) with restricted builtins, a Python audit hook and POSIX rlimits. Declarative planner plans continue to run in `mori.sandbox_worker`.
3. **Failures are retained.** Rejected candidates, counterexamples, failed ACIE stages, failed experiments and rejected hypotheses stay in payloads with reasons.
4. **Unavailable is a first-class answer.** No LLM credentials, no Docker, no cross-platform runs, no perturbation generator for core hand-authored goals — each is reported as unavailable with a reason, never estimated or fabricated.
5. **Backward compatibility.** New run fields, tables, routes and certificate wrappers are additive. The MORI 2.0 certificate artifact (`mori.certificate.v2`) and its verifier semantics are unchanged; Ed25519 signing is a separate envelope (`mori.signed_certificate.v1`).

## 2. Module map (new in 3.0)

| Module | Phase | Responsibility |
|---|---|---|
| `mori/llm_provider.py` | 1, 4 | Optional OpenAI-compatible / Ollama provider. Secret-scrubbed errors and status; no verification authority; offline degradation. |
| `mori/universal.py` | 1 | Natural-language → intent → goal decomposition → typed contract → type validation → oracle check → discovery. Deterministic matcher over 48 goal contracts is authoritative; clarification and unsupported-requirement paths. |
| `mori/acie.py` | 2 | Autonomous Capability Invention Engine. Gap analysis, bounded templates (`affine_clamp`, `normalize_text`, `filter_rank_topk`), code generation, AST audit, lifecycle, independent oracles, adversarial cases, mutation audit, ablation, fresh-worker reproduction. |
| `mori/acie_worker.py` | 2, 7 | Isolated worker for generated components. Restricted builtins, `sys.addaudithook` blocking fs/network/subprocess/ctypes/dynamic code, rlimits, minimal env, timeout. |
| `mori/adi.py` | 3 | Architecture Discovery Intelligence: stored architecture records, retrieval/similarity, duplicate skipping, advisory ranking, guided search and ablation vs the original planner. |
| `mori/benchmark/arena.py` | 4 | Benchmark Arena (`mori.benchmark.arena.v1`): 7 methods, repeated trials, Wilson CIs, per-domain breakdown, failure analysis, raw exports, baseline comparison, LLM adapters and an LLM-assisted planning ablation. |
| `mori/robustness.py` | 5 | Robustness Laboratory: fresh-seed/perturbed cases for parameterised extended goals, isolated execution, Wilson CIs, failure categories, fresh-worker reproducibility, deterministic replay. |
| `mori/signing.py` | 6 | Ed25519 key management under `MORI_KEY_DIR`, signed manifests and envelopes, expiry/revocation. |
| `mori/cert_verify.py` | 6 | Standalone offline verification of signed envelopes and legacy artifacts; classifications; optional revalidation; reproduction bundles. |
| `mori/ecosystem.py` | 7 | Controlled component registry: declarative manifest schema, semver/dependencies, sandboxed local evaluation, trust levels, explicit activation, provenance, export/import, revocation. |
| `mori/missions.py` | 8 | Structured research missions: hypotheses, bounded experiment plans, approval gate, independent experiments, failure analysis, architecture comparison, final evidence report. |
| `mori/network.py` | 9 | Local evidence-first discovery network: publish, inspect, annotate, replicate, failure reports, related discoveries, lineage, exchange bundles. No social metrics. |
| `mori/api_v3.py` | 10 | `/api/v3` FastAPI router with optional API-key auth, per-IP rate limiting, audit log, structured errors, secret-free responses. |
| `mori/cli.py` | — | Added `arena`, `verify-certificate`, `keygen`, `revoke-key`, `expire-key`, `invent`, `universal`. |

Modified existing files: `mori/planner.py` (additive ordering hooks used by ADI/LLM-assisted planning), `mori/api.py` (include v3 router before catch-all), `mori/storage.py` (generic `records` namespace table + `audit_log` table), `mori/__init__.py` and `pyproject.toml` (version `3.0.0`, `cryptography` dependency).

## 3. Trust boundaries

```
             ┌──────────────────────────── MORI 3.0 API process ────────────────────────────┐
 request ──▶ │ universal interpreter (deterministic, optional LLM = advisory only)          │
             │ ACIE proposal → template → source → AST audit → spec (no execution here)      │
             │ missions planner · ecosystem manifest validation · network publication       │
             └───────────────────────────────────────────────────────────────────────────────┘
                    │ declarative plans                    │ generated source (ACIE/ecosystem)
                    ▼                                      ▼
       mori.sandbox_worker (fresh subprocess)      mori.acie_worker (fresh subprocess)
       registered callables · sockets off           restricted builtins · audit hook blocks
       writes denied · rlimits · timeout            open/socket/subprocess/ctypes/exec
                    │                                      │ rlimits · timeout · temp cwd
                    ▼                                      ▼
       independent goal validators/oracles   independent ACIE template oracles + adversarial cases
                    │                                      │
                    └─────────────▶ proof lab / certificate / evidence ◀──────┘
```

- The **planner** still never sees expected outputs. ADI and LLM hints only reorder/bias search; candidate plans still bind through the typed planner and are validated by the same proof lab.
- **Universal NL** only maps a request to a declared goal contract and independent validator; it refuses or asks for clarification when it cannot.
- **ACIE** validates generated source with `ast` before execution, then runs it only in `mori.acie_worker`. No promotion without an independent oracle, adversarial tests, mutation audit, ablation and fresh-worker reproduction.
- **Ecosystem** never accepts arbitrary Python through manifests; implementations must reference a bounded ACIE invention (with matching source digest). Imported bundles are re-evaluated locally and any claimed trust/activation is ignored.
- **Certificates** carry a hash-sealed MORI 2.0 artifact plus an Ed25519 signed manifest. Verification checks signature, expiry, revocation, artifact binding, registry/goal/version identity and recomputes evidence.
- **Missions** are deterministic, local and non-destructive; operations flagged as requiring approval block in `awaiting_approval` until explicitly approved.
- **Network** records are local SQLite rows. Credibility is a deterministic evidence-quality score; no likes/views/followers exist.

## 4. Data model

`RunStore` gained two additive tables:

- `records(namespace TEXT, id TEXT, created_at TEXT, updated_at TEXT, payload TEXT, PRIMARY KEY(namespace, id))` with `put_record`, `get_record`, `list_records`, `delete_record`. Namespaces: `acie_inventions`, `adi_architectures`, `robustness_experiments`, `ecosystem_components`, `ecosystem_events`, `research_missions`, `network_records`, `network_reports`, `network_annotations`.
- `audit_log` with `add_audit_event` / `list_audit_events`, read via `GET /api/v3/audit`.

Existing `runs` and `run_notes` tables are untouched.

## 5. API surface (`/api/v3`)

Cross-cutting: optional `MORI_API_KEY` (`X-API-Key` or `Authorization: Bearer`) for mutations; `MORI_REQUIRE_API_KEY=1` also guards reads; `MORI_RATE_LIMIT` per-IP requests/minute (default 240, `0` disables); mutations append secret-free audit events; errors use `{"detail": {"code", "message"}}`; domain rejections return HTTP 200 with `ok: false` or an explicit status.

- Status: `GET /status`
- Universal discovery: `POST /universal/interpret`, `GET /universal/goals`, `POST /universal/run`
- ACIE: `GET /acie/capabilities`, `POST /acie/invent`, `GET /acie/inventions`, `GET /acie/inventions/{id}`, `POST /acie/gap`, `POST /acie/failures`
- ADI: `GET /adi/status`, `POST /adi/ingest`, `POST /adi/advice`, `POST /adi/guided-search`, `POST /adi/ablation`
- Robustness: `POST /robustness/run`, `GET /robustness/experiments`, `GET /robustness/experiments/{id}`, `POST /robustness/experiments/{id}/replay`
- Certificates & keys: `POST /certificates/verify`, `POST /certificates/sign`, `GET /certificates/reproduction-bundle/{run_id}`, `GET /keys`, `POST /keys`, `GET /keys/{id}/public`, `POST /keys/{id}/revoke`, `POST /keys/{id}/expiry`
- Arena: `GET /arena/latest`, `GET /arena/report`, `POST /arena/run`
- Ecosystem: `GET /ecosystem/overview`, `GET /ecosystem/components`, `GET /ecosystem/components/{id}/{version}`, `GET /ecosystem/events`, `POST /ecosystem/components`, `POST /ecosystem/components/{id}/{version}/evaluate|activate|revoke`, `GET /ecosystem/export`, `POST /ecosystem/import`
- Missions: `POST /missions`, `GET /missions`, `GET /missions/{id}`, `POST /missions/{id}/run|approve|cancel`, `GET /missions/{id}/report?format=json|md`
- Network: `GET /network/overview`, `GET /network/records`, `GET /network/records/{id}`, `POST /network/publish`, `POST /network/records/{id}/annotate|replicate|failure-report`, `GET /network/records/{id}/related|lineage`, `POST /network/inspect`, `GET /network/export`, `POST /network/import`
- Audit: `GET /audit`

## 6. Frontend (Phase 10)

The existing MORI 2.0 top navigation and routes are unchanged. A second sticky, horizontally scrollable bar (`.v3bar`) exposes eight new real views backed only by `/api/v3` and existing `/api` endpoints (no mock data):

| Route | Component | Real operations |
|---|---|---|
| `#/discovery-studio` | `components/v3/DiscoveryStudio.tsx` | engine status, request interpretation (typed contract, preconditions/postconditions, clarification/unsupported), full pipeline run and stage trace, ADI status/advice/ingest |
| `#/invention` | `AutonomousInvention.tsx` | ACIE templates and security boundary, invent, retained failures, gap analysis, failure analysis |
| `#/arena` | `BenchmarkArena.tsx` | latest result, configure/run arena (scope, trials, methods, provider), per-domain table, raw rows, baseline regression comparison |
| `#/missions` | `ResearchMissions.tsx` | create mission, list history, approve/run/cancel, hypotheses, experiment plan/results, final report JSON/Markdown |
| `#/ecosystem` | `ComponentEcosystem.tsx` | overview, submit manifest, evaluate, acknowledge activation, revoke, export/import bundles, events |
| `#/certificates` | `CertificateExplorer.tsx` | create key, view public PEM, set expiry, revoke, sign stored run, reproduction bundle, standalone verify |
| `#/robustness` | `RobustnessLab.tsx` | run perturbation experiment, per-category CIs, failure categories, deterministic replay, stored history |
| `#/network` | `DiscoveryNetwork.tsx` | publish with re-verified certificate/signature, inspect, annotate, replicate, failure report, related/lineage, export/import |

Shared primitives and formatters live in `components/v3/shared.tsx`; styles in `styles/v3.css` imported by `styles.css`. The prior `#/run` route keeps the title "Discovery Studio"; the new route is titled "Discovery Studio (MORI 3)".
