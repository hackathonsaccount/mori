# MORI 3.0 API Reference (`/api/v3`)

MORI 2.0 endpoints under `/api/...` are unchanged (see [`STUDIO.md`](STUDIO.md)). MORI 3.0 adds a separate `/api/v3` router in `mori/api_v3.py`, registered before the static catch-all.

## Conventions

- **Content type:** JSON request/response unless noted.
- **Errors:** validation and lookup failures return a non-2xx status with body `{"detail": {"code": "...", "message": "..."}}`. Domain rejections (unsupported request, refused invention, failed verification, etc.) return HTTP 200 with `"ok": false` and a reason/classification — callers must inspect `ok`/`verified`/`status`, not only HTTP status.
- **Auth:** if `MORI_API_KEY` is set, mutation requests (`POST`, `PUT`, `DELETE`, `PATCH`) require `X-API-Key: <key>` or `Authorization: Bearer <key>`. If `MORI_REQUIRE_API_KEY=1` (or `true`/`yes`/`on`), reads also require it. If `MORI_API_KEY` is unset the API stays in open local single-user mode, and `GET /api/v3/status` reports this under `unavailable`.
- **Rate limit:** `MORI_RATE_LIMIT` requests per minute per client IP (default `240`, `0` disables). Exceeding returns HTTP 429 with a structured error.
- **Audit:** mutations append a secret-free event (actor from `X-Mori-Actor` or `"api"`, action, subject, detail) visible via `GET /api/v3/audit`.
- **Secrets:** API keys for LLM providers are read only from environment variables and are never returned; `status`/`environment` report presence flags only.

## Status

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v3/status` | Engine/module status, counts, LLM availability, sandbox/isolation truth, unavailable list, explicit non-claims. Secret-free. |

## Phase 1 — Universal natural-language discovery

| Method | Path | Body / notes |
|---|---|---|
| POST | `/api/v3/universal/interpret` | `{request, mode?: "local"\|"auto"}` → `mori.interpretation.v1`: matched goal, confidence, typed contract (inputs/outputs/pre/postconditions/constraints/assumptions), independent validation criteria, unsupported requirements, clarification questions, explicit non-claims, LLM disclosure. Refuses unsupported requests; asks clarification when under-specified. |
| GET | `/api/v3/universal/goals` | `{goals: [...]}` — 48 goal contracts available to the interpreter. |
| POST | `/api/v3/universal/run` | `{goal?: id, request?: str, mode?: "local"\|"auto", exclude_components?: [...], persist?: bool}` → runs `REQUEST → INTENT → DECOMPOSITION → CONTRACT → TYPE_VALIDATION → ORACLE → DISCOVERY → EXPERIMENTATION → CERTIFICATE`; returns run result, stage trace and ADI memory update. Mode `auto` uses the configured LLM if available, with deterministic fallback; `local` never calls a provider. |

## Phase 2 — Autonomous Capability Invention Engine (ACIE)

| Method | Path | Body / notes |
|---|---|---|
| GET | `/api/v3/acie/capabilities` | Lifecycle, bounded templates, independent-oracle description, sandbox boundary and explicit non-claims (not container isolation). |
| POST | `/api/v3/acie/invent` | `{request: str, params?: {...}}` → runs gap analysis, spec, generation, AST audit, isolated testing against independent oracles, adversarial tests, mutation audit, ablation and reproducibility. Returns invention record with final `status` (`REGISTERED` or `REJECTED` at a named stage), retained counterexamples/reasons, component id when registered. |
| GET | `/api/v3/acie/inventions` | List stored inventions. |
| GET | `/api/v3/acie/inventions/{invention_id}` | Full invention record. |
| POST | `/api/v3/acie/gap` | `{goal_id, exclude_components?: [...], include_latent?: bool}` → gap analysis for a goal. |
| POST | `/api/v3/acie/failures` | `{goal_id?, run_id?, invention_id?}` → failure/counterexample analysis over stored rejected candidates and inventions. |

Templates: `affine_clamp`, `normalize_text`, `filter_rank_topk`. Any other request is rejected at the spec stage; arbitrary code synthesis is not offered. Generated source never runs in the API process — only in `mori.acie_worker` (restricted builtins, audit hook, POSIX rlimits, timeout).

## Phase 3 — Architecture Discovery Intelligence (ADI)

| Method | Path | Body / notes |
|---|---|---|
| GET | `/api/v3/adi/status` | Memory size, architecture records, failure/counterexample memory summary. |
| POST | `/api/v3/adi/ingest` | `{run_id?, all_runs?: bool}` → records architecture/rejections from stored run(s) into ADI memory (idempotent). |
| POST | `/api/v3/adi/advice` | `{goal_id, request?, exclude_components?: [...], include_latent?: bool}` → advisory ranking, duplicate warnings, similar-goal transfer. Always `suggestion_only`; no verification authority. |
| POST | `/api/v3/adi/guided-search` | `{goal_id, ..., use_memory?: bool}` → typed search with ADI memory (reorders/bias-prunes candidates only). |
| POST | `/api/v3/adi/ablation` | `{goal_ids?: [...], ..., evaluate?: bool}` → baseline vs ADI-guided candidate discovery/validation comparison, with regressions listed. |

## Phase 4 — Benchmark Arena

| Method | Path | Body / notes |
|---|---|---|
| GET | `/api/v3/arena/latest` | Latest `mori.benchmark.arena.v1` result + `REPORT.md`, or `{ok:false, available:false}` if none. Results directory overridable with `MORI_ARENA_DIR`. |
| GET | `/api/v3/arena/report` | `REPORT.md` as plain text (404 if absent). |
| POST | `/api/v3/arena/run` | `{goals?: [...], methods?: [...], trials?: int, include_extended?: bool, skip_llm?: bool (default true), provider?, model?, notes?}` → runs the arena (blocking local computation), writes results/raw logs, returns result with `aggregate`, `per_domain`, `rows`, `baseline_comparison`, `raw_files`. LLM baselines are marked unavailable when no provider is configured or skipped. |

Methods: `mori`, `manual_predefined`, `surface_graph_search`, `workflow_orchestration`, `llm_tool_selection`, `llm_assisted_planning`, `coding_agent`.

## Phase 5 — Robustness Laboratory

| Method | Path | Body / notes |
|---|---|---|
| POST | `/api/v3/robustness/run` | `{goal_id, run_id?, seed?, per_category?: int}` → generates deterministic perturbations, executes the extracted verified plan in fresh isolated workers, reports per-category pass/fail, failure categories, Wilson CIs, reproducibility, replayability and honest unavailability (core hand-authored goals lack semantic perturbation). Requires a verified run (defaults to latest run for the goal or runs discovery). |
| GET | `/api/v3/robustness/experiments` | List stored robustness experiments. |
| GET | `/api/v3/robustness/experiments/{id}` | Stored experiment detail. |
| POST | `/api/v3/robustness/experiments/{id}/replay` | Deterministic replay of a stored experiment (fresh workers, same seed/plan digest). |

## Phase 6 — Certificates, signing, verification, keys

| Method | Path | Body / notes |
|---|---|---|
| POST | `/api/v3/certificates/verify` | `{document, trusted_public_keys?: [pem...], key_dir?, require_signature?: bool, revalidate?: bool, as_of?}` → classification `VERIFIED`, `VERIFIED_WITH_LIMITATIONS`, `INSUFFICIENT_EVIDENCE`, `REJECTED`, `EXPIRED_OR_VERSION_MISMATCH`; checks, signature validity, key source, reasons, limitations, non-claims. `document` may be a signed envelope (`mori.signed_certificate.v1`) or a legacy artifact. |
| POST | `/api/v3/certificates/sign` | `{run_id, key_id? (default mori-default), expires_in_days?}` → requires an existing key (404 `key_not_found` otherwise; use `POST /keys` first). Returns `{ok, envelope, verification}` where `envelope` is `mori.signed_certificate.v1` with a `mori.signed_manifest.v1` Ed25519 signature. |
| GET | `/api/v3/certificates/reproduction-bundle/{run_id}` | `mori.reproduction_bundle.v1`: certificate artifact, plan/inputs/test provenance, environment, registry fingerprint, signed envelope if available, verification instructions. |
| GET | `/api/v3/keys` | Public key metadata only (id, fingerprint, algorithm, created, expiry, revoked, active). |
| POST | `/api/v3/keys` | `{key_id, expires_in_days?}` → creates an Ed25519 key under `MORI_KEY_DIR` (default `data/keys`, gitignored). Private key never returned. |
| GET | `/api/v3/keys/{key_id}/public` | Public PEM. |
| POST | `/api/v3/keys/{key_id}/revoke` | `{reason}` → revokes key; affected envelopes verify as `REJECTED`. |
| POST | `/api/v3/keys/{key_id}/expiry` | `{not_after: ISO date|null}` → set or clear key expiry. |

Standalone CLI (no server needed): `mori verify-certificate <path> [--require-signature] [--trusted-key PEM]... [--revalidate] [--as-of ISO] [--json]`, plus `mori keygen`, `mori revoke-key`, `mori expire-key`.

## Phase 7 — Component Ecosystem

| Method | Path | Body / notes |
|---|---|---|
| GET | `/api/v3/ecosystem/overview` | Counts, trust levels, schema versions, manifest schema pointer, forbidden manifest keys, export/import status, limitations (no worker-side plugin loading). |
| GET | `/api/v3/ecosystem/components` | List components (filter by status/trust). |
| GET | `/api/v3/ecosystem/components/{component_id}/{version}` | Component detail. |
| GET | `/api/v3/ecosystem/events` | Audit/ecosystem event history. |
| POST | `/api/v3/ecosystem/components` | `{manifest: {...}}` → strict declarative manifest validation (semver, dependencies, author metadata, contracts, permissions, tests). Forbidden keys: inline code/source/url/path/trust/activation/verification claims. Implementation must reference an ACIE invention id + source digest. Stores as proposed; never loads code. |
| POST | `/api/v3/ecosystem/components/{id}/{version}/evaluate` | Sandboxed local evaluation via `mori.acie_worker` against independent template oracle and author tests. Author tests are supplementary; registry assigns trust. |
| POST | `/api/v3/ecosystem/components/{id}/{version}/activate` | `{acknowledge_local_scope: true}` — explicit activation as a reviewed local catalog artifact. Does not load a plugin into the discovery worker. |
| POST | `/api/v3/ecosystem/components/{id}/{version}/revoke` | `{reason}` — revokes; blocks evaluation/activation. |
| GET | `/api/v3/ecosystem/export` | Export bundle (`component_ids?`). |
| POST | `/api/v3/ecosystem/import` | `{bundle}` — re-evaluates locally; claimed trust/activation/verification is ignored. |

## Phase 8 — Research Missions

| Method | Path | Body / notes |
|---|---|---|
| POST | `/api/v3/missions` | `{objective, budget_usd?, max_experiments?, require_approval? (default true)}` → interprets objective, forms competing hypotheses, plans bounded experiments; starts `awaiting_approval` when approval required. |
| GET | `/api/v3/missions` | `{missions: [...]}` history. |
| GET | `/api/v3/missions/{id}` | Mission state: hypotheses (explicitly unverified), experiment plan/results, approval state, budget, progress, counterexamples. |
| POST | `/api/v3/missions/{id}/approve` | `{approver, note}` → records explicit approval. |
| POST | `/api/v3/missions/{id}/run` | Runs approved (or non-gated) experiments in isolated workers, analyses failures, refines, compares architectures, rejects unsupported hypotheses with reasons, writes evidence report. |
| POST | `/api/v3/missions/{id}/cancel` | `{reason?}`. |
| GET | `/api/v3/missions/{id}/report?format=json\|md` | Final evidence report. |

Missions are local, deterministic and non-destructive; no arbitrary-code agent is invoked; paid external calls are not made (`budget_usd` is a local-only accounting limit). Expensive/destructive-style plans require approval.

## Phase 9 — Discovery Network

| Method | Path | Body / notes |
|---|---|---|
| GET | `/api/v3/network/overview` | Record counts, identity-type counts, evidence-quality rules (no social metrics). |
| GET | `/api/v3/network/records?identity_type=&goal_id=&limit=` | List records. |
| GET | `/api/v3/network/records/{id}` | Record detail with re-verified certificate, annotations, replications, failure reports. |
| POST | `/api/v3/network/publish` | `{run_id, identity_type?, ...}` — re-verifies the certificate/signature before publication; rejects unverifiable evidence; computes evidence-quality score deterministically. |
| POST | `/api/v3/network/records/{id}/annotate` | `{text|note, ...}` — commentary only; does not change evidence score. |
| POST | `/api/v3/network/records/{id}/replicate` | `{}` — independent local replication in fresh workers; identity type `independent_replication` or `failed_replication`. |
| POST | `/api/v3/network/records/{id}/failure-report` | `{reason|details, ...}` — reproduction-failure report. |
| GET | `/api/v3/network/records/{id}/related?limit=` | Related discoveries by goal/components. |
| GET | `/api/v3/network/records/{id}/lineage` | Component lineage. |
| POST | `/api/v3/network/inspect` | `{document|record|bundle}` — inspect a certificate or record without importing. |
| GET | `/api/v3/network/export?record_ids=` | Export `mori.network_bundle` (bundle schema). |
| POST | `/api/v3/network/import` | `{bundle}` — validates, re-verifies certificates, ignores claimed evidence quality. |

Identity types: `original`, `independent_replication`, `modified`, `failed_replication`, `superseded`.

## Audit

| Method | Path | Notes |
|---|---|---|
| GET | `/api/v3/audit` | `{events: [...]}` newest audit events (actor, action, subject, detail, timestamp). Secret-free. |

## CLI summary (new in 3.0)

```bash
uv run mori universal "Remove duplicate rows from this CSV" [--local] [--exclude COMP] [--json]
uv run mori invent "Clamp 2x+1 between -10 and 10" [--no-persist] [--json]
uv run mori arena [--extended] [--methods ...] [--trials N] [--skip-llm] [--provider deepseek|openai|ollama|auto] [--baseline PATH] [--json]
uv run mori keygen [--key-id ID] [--list] [--export-public-key FILE] [--json]
uv run mori verify-certificate FILE [--require-signature] [--trusted-key PEM]... [--revalidate] [--as-of ISO] [--json]
uv run mori revoke-key KEY_ID [--reason TEXT]
uv run mori expire-key KEY_ID [NOT_AFTER]
```

Environment variables are listed in `.env.example`.
