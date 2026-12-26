# MORI 3.0 Security & Integrity Report

Date: 2026-12-26. Companion to [`docs/MORI_3_SECURITY.md`](../docs/MORI_3_SECURITY.md) and [`docs/MORI_3_LIMITATIONS.md`](../docs/MORI_3_LIMITATIONS.md).

## 1. Controls implemented and verified

| Control | Implementation | Evidence |
|---|---|---|
| Generated code never runs in API/parent process | ACIE and ecosystem send source to `mori.acie_worker` via stdin subprocess; no in-process import/exec anywhere | `tests/test_mori3_acie.py::test_sandbox_worker_runs_in_separate_process`, `tests/test_mori3_api_v3.py::test_v3_acie_and_ecosystem_lifecycle_never_executes_code_in_api_process`; worker PID differs from parent and between runs |
| Static audit before execution | AST audit rejects imports, classes, `open`, `eval`, `exec`, `compile`, `__import__`, `os`/`sys`/`subprocess`/`socket`/`ctypes` and non-whitelisted call/attribute shapes | `tests/test_mori3_acie.py::test_generated_source_audit_rejects_dangerous_constructs` |
| Worker runtime guards | Restricted builtins, `sys.addaudithook` blocking file/network/subprocess/ctypes/dynamic code, POSIX rlimits (CPU, AS, FSIZE, NOFILE, NPROC), temp cwd, minimal env, 8 s timeout | `tests/test_mori3_acie.py::test_worker_sandbox_blocks_file_access_and_network`; `/api/v3/acie/capabilities` and `/api/v3/status` disclose `container_isolation: unavailable` |
| Declarative worker unchanged | Registered callables only, sockets disabled, writes denied, rlimits, timeout; plan validation rejects invalid operator keys/refs/params/duplicate ids/>64 nodes | existing MORI 2.0 executor tests (97 unchanged, all passing) |
| Signed certificates | Ed25519 signature over `mori.signed_manifest.v1` binding artifact/evidence digests, run, goal, registry fingerprint, key fingerprint, nonce, issue/expiry | `tests/test_mori3_signing.py` (8 tests); `examples/certificate/` |
| Tamper/binding/expiry/revocation/version checks | Verification recomputes checks and refuses bad signature, substituted artifact, wrong run/goal/registry/version, expired envelope/key, revoked key | `test_signed_envelope_verifies_and_tamper_is_rejected`, `test_manifest_expiry_and_version_mismatch`, `test_key_revocation_and_expiry_reject_signatures` |
| Legacy artifact distinction | Unsigned `mori.certificate.v2` is reported as hash-sealed only, not authenticated; `--require-signature` rejects it | `test_legacy_artifact_is_hash_sealed_not_authenticated` |
| Private key handling | Keys stored under `MORI_KEY_DIR` (default `data/keys`, gitignored) with restrictive permissions; API returns public metadata/PEM only; signing requires an existing key (404 otherwise) | `test_key_generation_metadata_only`; `data/keys/` removed from working tree after QA |
| LLM secret scrubbing | Keys read from env only; error strings scrub key material; status exposes presence/availability flags only; LLM has no verification authority | `tests/test_mori3_universal.py::test_llm_provider_never_leaks_secret`, `test_unconfigured_llm_provider_degrades_gracefully` |
| API authentication | Optional `MORI_API_KEY` (constant-time compare) on mutations; `MORI_REQUIRE_API_KEY=1` guards reads; open local mode disclosed by `/api/v3/status` when unset | `tests/test_mori3_api_v3.py::test_v3_auth_open_by_default_and_env_gated` |
| Rate limiting | Per-IP sliding window `MORI_RATE_LIMIT` per minute (default 240, 0 disables), 429 with structured error | `tests/test_mori3_api_v3.py::test_v3_rate_limit_on_all_v3_routes` |
| Audit logging | Secret-free mutations + ecosystem events written to `audit_log`, exposed via `GET /api/v3/audit` | API v3 tests; `mori/storage.py` |
| Input validation / structured errors | Bounded strings, enums, list caps, goal existence; validation/lookup errors use `{"detail":{"code","message"}}`; domain rejections return `ok:false` | API v3 tests |
| Untrusted external evidence ignored | Ecosystem import discards claimed trust/activation/verification and re-evaluates; network import re-verifies certificates and recomputes evidence quality; certificate verify recomputes declared checks | `test_export_import_reevaluates_locally_in_fresh_store_and_tamper_rejected`, `test_import_rejects_arbitrary_code_even_with_valid_bundle_digest`, `test_export_import_reverifies_locally_and_rejects_tampering` |
| No social metrics | Network records score evidence deterministically; annotations do not affect evidence score; no likes/views/followers | `mori/network.py`, `tests/test_mori3_network.py` |
| Approval gates | Missions requiring approval remain `awaiting_approval` until explicit approve; cancelled missions cannot run | `tests/test_mori3_missions.py` |
| Dependencies | `cryptography>=51.0.1` added; `uv.lock` updated; no other new runtime dependencies | `pyproject.toml` |

## 2. Explicit non-claims and unavailable security features

- **No container/VM/OS sandbox:** `docker info` failed in this environment; generated-code isolation is process-level with Python guards and rlimits. Same-user interpreter/kernel-level attacks are out of scope. Not suitable for hostile multi-tenant execution.
- **No HSM / external timestamp authority / distributed revocation list:** signing keys and revocation are local files under `MORI_KEY_DIR`.
- **No encryption at rest:** SQLite `data/mori.sqlite3` and key files rely on filesystem permissions.
- **Open local API by default:** suitable for `127.0.0.1` single-user use only; set `MORI_API_KEY` and `MORI_REQUIRE_API_KEY=1` before exposure. Rate limiting is per-process in-memory.
- **No proof of correctness:** passing tests is empirical evidence on declared cases. Ed25519 proves authenticity relative to a trusted key, not correctness or absence of bias.
- **Worker-side ecosystem plugin loading is unavailable:** activated components are a reviewed local catalog; no dynamic operator loading into the discovery worker.

## 3. Git hygiene

- `data/keys/` is in `.gitignore`; the QA keys created under `data/keys/` were deleted before finalizing.
- Example certificate key is a non-secret example public key PEM (`examples/certificate/mori-example-key.pem`) intended for offline verification only; it is explicitly trusted via `--trusted-key` / `trusted_public_keys`.
- No credentials were committed or captured in reports; environment exports report provider presence flags only.
