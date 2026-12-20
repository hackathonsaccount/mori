# Security Model

This document covers the MORI 2.0 execution, certificate, observability and Open Studio boundaries. It describes what is implemented and tested, and what is explicitly not claimed. Related: [`LIMITATIONS.md`](LIMITATIONS.md), [`MORI_2_LIMITATIONS.md`](MORI_2_LIMITATIONS.md).

## 1. Trust boundaries

```
request ─► planner (no test inputs/expected values; declarative DAGs only)
              │  JSON plan jobs (no code)
              ▼
         executor (parent process)
              │  stdin/stdout JSON
              ▼
         fresh sandbox worker subprocess
           trusted registered callables only
           sockets disabled; file writes denied after imports
           RLIMIT_CPU / RLIMIT_FSIZE / RLIMIT_NOFILE; minimal env; wall timeout
              │  JSON results + canonical output hashes
              ▼
         proof lab + independent validators/oracles (parent)
```

- The **planner** reasons over types, qualities, latent roles and costs. It never imports components for execution and never receives test inputs, hidden expectations or validator code. Candidate ordering is unchanged by MORI 2.0 diagnostics.
- The **executor** (`mori/executor.py`) spawns a fresh `python -m mori.sandbox_worker` subprocess per batch, passes JSON jobs, enforces a wall-clock timeout (45 s default), and returns per-case results and worker metadata.
- The **worker** (`mori/sandbox_worker.py`) imports only the declared `mori.components` library and registered callables. Plan validation enforces declarative JSON plans (≤ 64 nodes, known operator keys, valid references/bindings, unique `n<digits>` ids). It disables sockets, denies file writes after imports, sets `RLIMIT_CPU` (20 s default), `RLIMIT_FSIZE=0`, a modest `RLIMIT_NOFILE`, minimal environment and deterministic hash seed, and emits canonical output hashes. `stderr_tail` is kept out of public observability fields.
- **No generated code enters MORI's engine.** Hypothesis generation analyses source statically with `ast` (no execution). Refinement narrows contracts/excludes operators; it never emits code. Certificates and observability are pure reporting.

### Sandbox limitations

The worker is a fresh restricted subprocess, **not** a container or VM boundary. Resource-limit semantics are platform-dependent, and there is no seccomp/namespace isolation. Docker isolation could not be verified because the Docker daemon was unavailable in this environment. This defence-in-depth is appropriate to the trusted-operator model, not to executing hostile arbitrary code.

## 2. Open Discovery Studio boundary

Implementation: `mori/studio_open.py`. Tests: `tests/test_mori2_studio_observability.py`.

Open Studio accepts **declarative JSON metadata only**:

- Allowed top-level keys are an explicit allowlist (id, name, family, stage, summary, inputs, outputs, effects, contribution, preconditions, postconditions, constraints, side_effects, permissions, failure_modes, verification, determinism, pure, params, tags, cost_units, latency_ms, reliability, trusted_callable, notes).
- Forbidden keys anywhere in the payload include `code`, `source`, `source_code`, `python`, `py`, `script`, `command`, `cmd`, `shell`, `exec`, `eval`, `callable`, `callable_path`, `module`, `module_path`, `import`, `imports`, `implementation`, `function`, `fn`, `path`, `url`, `endpoint`. Unknown top-level keys are rejected.
- IDs must match `^[a-z][a-z0-9_]{2,63}$` and must not collide with the declared library or an existing registration.
- Types are parsed as ground type expressions (`Table<Row>`, etc.) with bounded port counts; port names must be lowercase snake_case; stages are limited to `ingest`, `shape`, `infer`, `verify`, `report`.
- Permissions default to `("read supplied inputs only",)`; permissions matching unsafe capabilities (network, socket, http, write, filesystem, shell, subprocess, exec, install, delete, eval, etc.) are rejected.
- `params` must be finite JSON values. Text/lists are length-bounded.
- `trusted_callable` is only a symbolic reference string matching `^[A-Za-z_][A-Za-z0-9_.]{2,120}$`; it is never resolved from JSON or a module path.

Lifecycle and enforcement:

1. `POST /api/open-studio/validate` validates without storing or executing; errors return as data.
2. `POST /api/open-studio/registrations` requires validation; invalid payloads return HTTP 422 with `{errors, warnings}`. Valid definitions are persisted in SQLite table `component_registrations` with status `unregistered_not_executable`, `executable: false`, `trusted_callable_resolved: false` and `status_reason: "no_trusted_callable_attached"`. The live declared library is untouched (health still reports 53 components).
3. `POST /api/open-studio/registrations/{id}/activate` only succeeds if the symbolic reference resolves through the explicit in-process allowlist (`register_trusted_callable(ref, fn)`); the API has no trusted callables registered, so API activation returns `{ok: false, activated: false, reason: "trusted callable ... is not present in the trusted in-process allowlist", executable: false, registered_in_live_registry: false}` and leaves the record unregistered. Unknown registration ids return 404.
4. Even when an in-process caller registers a trusted callable (test-only path) and activates into an explicit `Registry`, the record reports `status: registered_executable` **and** `worker_sandbox_available: false`: the fresh worker imports only `mori.components`, so Open Studio registrations never inject code into the worker. `worker_side_plugin_loading` and `remote_component_marketplace` are reported `unavailable`.

The API process never imports, `eval`s or executes submitted source. Open Studio is a registration/validation surface, not a code-loading mechanism.

## 3. Certificate integrity boundary

`mori/certificates.py`:

- Artifact and evidence are hash-sealed with SHA-256 over canonical JSON (`artifact_digest`, `evidence_digest`). Tampering without resealing is detected.
- Re-sealing modified evidence does not bypass verification: the verifier does not trust declared checks; it independently recomputes checks from raw case/singleton/closure/ablation/reproducibility/audit/sandbox evidence, compares with declared checks, validates plan structure against the trusted registry, and enforces classification consistency.
- Schema/version/expiry, registry fingerprint (component contracts + callable source digests) and goal identity digest (contract + deterministic cases) bind an artifact to a specific library and goal version; mismatches return `EXPIRED_OR_VERSION_MISMATCH`.
- Optional `revalidate=true` replays the plan in a fresh worker and compares hashes; disagreement/failure returns `REJECTED` (or `INSUFFICIENT_EVIDENCE`).
- Digests are **not** cryptographic signatures: there is no private key, signer identity or external timestamp. Anyone can compute a valid seal; the protection is independent evidence recomputation and identity binding, not signer authenticity. Certificates remain library-scoped empirical evidence, not mathematical or external certification.

Tests cover tampered evidence/plan/seals, resealed contradictions, missing evidence, version/registry/goal mismatch, unknown goal, unsafe claim types, and optional fresh-worker revalidation.

## 4. Observability and data exposure

`mori/observability.py`:

- **Search diagnostics** are derived from the actual search result: states generated/expanded/pruned, prune reasons, literal steps, branching factor, unique sequences/recipes, latent/surface operator coverage, type-graph transitions/reuse. Pure reporting; candidate ordering is not modified (covered by a determinism/order-preserving test).
- **Execution observability** whitelists sandbox metadata keys (`sandbox_ok`, wall time, peak RSS, limits, guards, python, pid, returncode, stdout bytes, error) and reports worker/case counts, output-hash counts and plan-level guarded timings. It explicitly reports `contains_inputs: false`, `contains_expected_values: false`; input values, expected outputs, raw outputs and `stderr_tail` are excluded. Tests assert forbidden hidden keys (`optimum_gain`, `true_groups`, `milp_optimum_cost`, `greedy_gain`) never appear in run observability.
- Legacy runs without observability return `available: false` with a message; nothing is fabricated.
- Hidden suites do not leak context anywhere: `case_detail` sets `context: None` for hidden suites, and generalisation hidden records expose only pass/fail and failed check names.

## 5. Local API and storage

- The FastAPI app is designed for local single-user use on `127.0.0.1`. There is **no authentication, authorization, rate limiting or multi-user isolation**. Do not expose the API to untrusted networks.
- Run records and Open Studio registrations are stored in local SQLite (`data/mori.sqlite3` or `MORI_DB` path). Requests submitted to a local run may be stored there. Clearing the database resets local state.
- CORS/static serving is local. The frontend build is served by the backend; no external services are used for discovery, verification, observability or Open Studio.

## 6. Benchmark baselines

LLM tool selection and coding-agent baselines run **outside** MORI's engine. The coding-agent baseline executes generated Python in a separate restricted subprocess (`mori/benchmark/code_worker.py`), judged by independent goal validators; this is benchmark containment, not a production sandbox for untrusted code. Those baselines were unavailable in the recorded capture (Ollama unreachable) and their rows remain unavailable.
