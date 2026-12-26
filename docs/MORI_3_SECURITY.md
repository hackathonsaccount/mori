# MORI 3.0 Security Model

This document states the security boundary implemented in MORI 3.0, what is tested, and what is not claimed. It extends [`SECURITY_MODEL.md`](SECURITY_MODEL.md) for MORI 2.0 and [`LIMITATIONS.md`](LIMITATIONS.md).

## 1. Assets and trust boundaries

| Asset | Boundary / control |
|---|---|
| Declared component library and planner | Trusted code; plans are declarative JSON (≤64 nodes, validated operator keys/refs), executed in `mori.sandbox_worker` (sockets disabled, writes denied, rlimits, timeout). |
| Generated component source (ACIE / ecosystem) | **Never compiled or executed in the API/parent process.** Sent over stdin to `mori.acie_worker` subprocess. |
| Certificate evidence and envelopes | Recomputed from raw evidence by independent verifier; Ed25519 signature over a signed manifest; registry/goal/version binding; expiry/revocation checked. |
| Signing private keys | Local files under `MORI_KEY_DIR` (`data/keys/`, gitignored), restrictive permissions; never returned by API, logs, artifacts or errors. |
| API surfaces | Optional API key on mutations; optional on reads; per-IP rate limit; audit log; structured errors; bounded input validation. |
| Stored records | Local SQLite (`MORI_DB`, default `data/mori.sqlite3`); additive `records` and `audit_log` tables. |
| LLM provider secrets | Read only from environment variables; scrubbed from errors and never present in status/benchmark payloads. |

## 2. Generated-component worker (`mori.acie_worker`)

Defence in depth, in order:

1. **Parent-side AST audit** (`archive_source`/`audit_generated_source`): rejects imports, classes, `open`, `eval`, `exec`, `compile`, `__import__`, `os`/`sys`/`subprocess`/`socket`/`ctypes` access and non-whitelisted attribute/call shapes.
2. **Fresh subprocess** per batch with wall-clock timeout (`GENERATED_TIMEOUT_S = 8.0`) and a temporary working directory and minimal environment.
3. **Restricted builtins** (`SAFE_BUILTINS`): no `open`, `eval`, `exec`, `compile`, `__import__` except a restricted import of `math`.
4. **`sys.addaudithook`** active during execution, blocking `open`, `os.system`, `os.exec`, `os.fork`, `os.posix_spawn`, `os.spawn`, `subprocess.Popen`, `socket.*`, `ctypes.*`, `dlopen`, `compile`, `exec`, `cpython.run_*` and non-`math` imports.
5. **POSIX rlimits**: `RLIMIT_CPU` (3 s), `RLIMIT_AS` (512 MiB), `RLIMIT_FSIZE` (1 MiB), `RLIMIT_NOFILE` (32), `RLIMIT_NPROC` (0) where supported.
6. **No in-process loading**: neither ACIE nor the ecosystem ever imports generated source into `mori`/FastAPI. Tests assert file-write and network attempts fail and that worker PIDs differ from the parent and between runs.

**What is NOT claimed:** this is *process-level isolation with Python-level guards and rlimits*, **not** a container, VM, seccomp, namespace or OS-level syscall sandbox. Same-user interpreter/kernel vulnerabilities, resource-limit bypasses or platform gaps are out of scope; hostile multi-tenant isolation is not provided. Docker/container isolation was unavailable in this environment (`docker info` fails) and is reported unavailable, never claimed. See the `sandbox.not_claimed` field in `GET /api/v3/acie/capabilities` and `/api/v3/status`.

## 3. Declarative worker (`mori.sandbox_worker`)

Unchanged from MORI 2.0: registered callables only, sockets disabled, writes denied after imports, `RLIMIT_CPU`/`RLIMIT_FSIZE`/`RLIMIT_NOFILE`, minimal env, wall timeout, canonical output hashing. Plan validation rejects unknown operator keys, invalid references, duplicate node ids, >64 nodes and parameter type mismatches. Hidden test contexts never enter plan payloads or public observability.

## 4. Certificates and signing

- **Digests vs signatures:** MORI 2.0 `mori.certificate.v2` artifacts remain SHA-256 sealed for tamper/corruption evidence. This alone does not establish who created a certificate. `mori.signed_certificate.v1` wraps the artifact with a `mori.signed_manifest.v1` (purpose, issue/expiry, MORI version, certificate schema, artifact/evidence digests, run id, goal id, registry fingerprint, key id, key fingerprint, nonce) signed with Ed25519.
- **Verification** checks: signature validity over the canonical manifest; manifest binding to the artifact/goal/run/registry; key existence/revocation/expiry; envelope expiry; MORI version/schema; registry fingerprint and goal identity digest; independent recomputation of certificate checks (does not trust declared `all_passed`). Classifications: `VERIFIED`, `VERIFIED_WITH_LIMITATIONS`, `INSUFFICIENT_EVIDENCE`, `REJECTED`, `EXPIRED_OR_VERSION_MISMATCH`.
- **Keys** are created only explicitly (`POST /api/v3/keys`, `mori keygen`); signing an unknown key id returns 404 `key_not_found` rather than auto-creating. `GET /keys/{id}/public` returns PEM only. Private keys are 0600 files; the key index omits private material.
- **Rewriting a manifest** invalidates the signature. **Replacing the artifact** breaks manifest digest binding. **Tampering evidence without resealing** is rejected by evidence recomputation; resealed contradictions are rejected by re-derived checks.
- **Revocation** is local: a revoked key causes envelope verification to report `REJECTED` with a revocation reason. Trusting a public key is an out-of-band human decision (`trusted_public_keys` / `--trusted-key`).

## 5. API v3 controls (`mori/api_v3.py`)

- **Authentication:** if `MORI_API_KEY` is set, mutation endpoints require `X-API-Key: <key>` or `Authorization: Bearer <key>` (constant-time comparison). Reads remain open unless `MORI_REQUIRE_API_KEY=1`. If unset, the API stays in MORI 2.0 open local single-user mode and `/api/v3/status` says so.
- **Rate limiting:** in-memory sliding window per client IP, `MORI_RATE_LIMIT` requests per minute (default 240, `0` disables); exceeded requests return HTTP 429 with a structured error.
- **Audit log:** mutations call `_write_actor` and append secret-free events (actor, action, subject, detail) to `audit_log`; `GET /api/v3/audit` lists them. Evidence trust decisions are also recorded where relevant (e.g. ecosystem events).
- **Input validation:** bounded string lengths, allowed enums, integer ranges, goal-id existence, list size caps; invalid input returns HTTP 400/404/422 with `{"detail":{"code","message"}}`. Domain rejections return a structured `ok:false` or status.
- **Secret handling:** no request body accepts an API key for storage; LLM keys are read from env only; `provider_status` and arena environment expose only presence/availability flags. `LLMClient` scrubs the key from error strings.
- **Generated code:** `/api/v3/acie/invent` and ecosystem evaluation never execute source in the process; they call the isolated worker. Tests assert this and worker PIDs.
- **Trust of external inputs:** ecosystem imports ignore claimed trust/activation/verification and re-evaluate locally; network imports re-verify certificates and ignore claimed evidence quality (recomputed); certificate verification ignores declared check results and recomputes.

## 6. Threat notes and residual risks

- A local open API (default) is unsafe on untrusted networks. Set `MORI_API_KEY` and `MORI_REQUIRE_API_KEY=1`, or keep it bound to `127.0.0.1`.
- Rate limiting is per-process memory and resets on restart; it is not a distributed limiter.
- The generated-component sandbox is not equivalent to a container; run untrusted workflows in an external VM/container if hostile code is a real threat.
- SQLite and local key files are not encrypted at rest; protect the filesystem account.
- Ed25519 provides authenticity relative to a trusted key, not a proof that the key owner is unbiased or correct.
- Reports and benchmark artifacts contain model/provider configuration flags only, never credentials.
