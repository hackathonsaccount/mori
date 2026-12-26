# MORI 3.0 Test Report

Date: 2026-12-26. Workspace: `/Users/ibrahimqazi/Documents/Default Project`, MORI `3.0.0`.

## 1. Backend pytest

Command:

```bash
uv run pytest -o addopts="" -q --disable-warnings
```

Result (final run after all changes and frontend rebuild):

```
159 passed, 1 warning in 44.10s
```

The single warning is the pre-existing `pytest-asyncio` deprecation about the default fixture loop scope; it does not affect results.

Composition: 97 MORI 2.0 tests (unchanged, all passing) + 62 MORI 3.0 tests across 10 files.

### MORI 3.0 test inventory

| File | Count | Tests |
|---|---:|---|
| `tests/test_mori3_universal.py` | 8 | `test_unconfigured_llm_provider_degrades_gracefully`, `test_llm_provider_never_leaks_secret`, `test_parse_json_object_tolerates_fences`, `test_interpret_matches_canonical_goal_locally`, `test_under_specified_request_asks_for_clarification`, `test_unsupported_request_is_refused_without_execution`, `test_goal_pipeline_runs_full_deterministic_chain_without_llm`, `test_goal_catalog_lists_core_and_extended_goals` |
| `tests/test_mori3_acie.py` | 7 | `test_all_three_templates_reach_registered`, `test_unsupported_request_is_rejected_with_retained_reasons`, `test_bad_params_are_rejected_through_type_validation`, `test_invention_persists_and_is_retrievable`, `test_generated_source_audit_rejects_dangerous_constructs`, `test_worker_sandbox_blocks_file_access_and_network`, `test_sandbox_worker_runs_in_separate_process` |
| `tests/test_mori3_adi.py` | 5 | `test_ingest_and_advice_are_advisory_and_separated`, `test_ingest_is_idempotent_per_run`, `test_guided_search_returns_unverified_candidates_and_differs_by_memory`, `test_adi_ablation_does_not_regress_verified_candidates`, `test_adi_ablation_without_evaluation_is_fast_and_honest` |
| `tests/test_mori3_robustness.py` | 5 | `test_generated_cases_cover_all_declared_mutation_families`, `test_robustness_persists_reproducible_experiment_and_replays`, `test_robustness_is_deterministic_for_same_seed`, `test_core_goal_reports_semantic_perturbation_unavailable_honestly`, `test_replay_unknown_experiment_raises_keyerror` |
| `tests/test_mori3_signing.py` | 8 | `test_key_generation_metadata_only`, `test_signed_envelope_verifies_and_tamper_is_rejected`, `test_manifest_expiry_and_version_mismatch`, `test_key_revocation_and_expiry_reject_signatures`, `test_explicit_trust_store_verification`, `test_legacy_artifact_is_hash_sealed_not_authenticated`, `test_reproduction_bundle_contains_signed_certificate`, `test_standalone_verify_cli` |
| `tests/test_mori3_ecosystem.py` | 7 | `test_submit_valid_manifest_and_reject_invalid_or_code_manifests`, `test_evaluate_activate_revoke_lifecycle`, `test_author_expected_values_cannot_override_independent_oracle`, `test_export_import_reevaluates_locally_in_fresh_store_and_tamper_rejected`, `test_import_rejects_arbitrary_code_even_with_valid_bundle_digest`, `test_dependency_resolution_records_and_enforces_semver`, `test_ecosystem_overview_is_honest_about_scope` |
| `tests/test_mori3_arena.py` | 4 | `test_arena_schema_methods_and_honest_unavailability`, `test_arena_rows_raw_exports_and_report`, `test_arena_baseline_comparison_and_per_domain`, `test_arena_rejects_unknown_method` |
| `tests/test_mori3_missions.py` | 4 | `test_approval_gate_and_bounded_invention_mission`, `test_goal_mission_compares_architectures_and_rejects_failed_hypotheses`, `test_unsupported_objective_makes_no_capability_claim`, `test_cancelled_mission_cannot_run` |
| `tests/test_mori3_network.py` | 5 | `test_publish_inspect_annotate_related_and_lineage`, `test_independent_replication_raises_evidence_and_failure_report_lowers_it`, `test_failed_replication_of_uncertified_record_is_never_claimed_as_success`, `test_non_original_record_requires_parent_and_invalid_identity_rejected`, `test_export_import_reverifies_locally_and_rejects_tampering` |
| `tests/test_mori3_api_v3.py` | 9 | `test_v3_status_universal_interpret_and_run`, `test_v3_auth_open_by_default_and_env_gated`, `test_v3_rate_limit_on_all_v3_routes`, `test_v3_certificates_keys_signing_and_bundle`, `test_v3_acie_and_ecosystem_lifecycle_never_executes_code_in_api_process`, `test_v3_robustness_and_adi_routes`, `test_v3_arena_routes_and_baseline_comparison`, `test_v3_missions_routes_with_approval_gate_and_report`, `test_v3_network_routes` |

### Acceptance evidence in tests

- Existing tests all pass (97/97) → MORI 2.0 behaviour preserved.
- Generated components never execute in the API process: `test_v3_acie_and_ecosystem_lifecycle_never_executes_code_in_api_process`, `test_sandbox_worker_runs_in_separate_process`, `test_worker_sandbox_blocks_file_access_and_network`.
- Invalid certificates rejected: tamper, bad signature, wrong binding/key, expiry, revocation, version/registry/goal mismatch tests in `test_mori3_signing.py`.
- Failed hypotheses never verified: ACIE rejected stages, mission rejected hypotheses, ecosystem oracle mismatch, network failed replication (`test_failed_replication_of_uncertified_record_is_never_claimed_as_success`).
- LLM failure does not break deterministic discovery: `test_unconfigured_llm_provider_degrades_gracefully`, `test_goal_pipeline_runs_full_deterministic_chain_without_llm`.

## 2. Frontend build

Command:

```bash
cd frontend && npm run build
```

Result: `tsc -b && vite build` succeeds. Assets: `dist/assets/index-C9ZLpMzV.js` (735.67 kB, gzip 192.46 kB) and `dist/assets/index-E-0Ph1iJ.css` (235.98 kB, gzip 40.07 kB). Only the pre-existing Vite warning that the main chunk exceeds 500 kB.

## 3. Browser route QA

Server: `uv run mori serve --port 8017` with a temporary `MORI_DB`. Viewport default desktop. Checked in Chromium via the browser tooling:

- **New MORI 3.0 routes (8):** `#/discovery-studio`, `#/invention`, `#/arena`, `#/missions`, `#/ecosystem`, `#/certificates`, `#/robustness`, `#/network`.
- **Existing MORI 2.0 routes (10):** `#/discover`, `#/benchmark`, `#/open-studio`, `#/atlas`, `#/connections`, `#/challenges`, `#/hypotheses`, `#/verification`, `#/map`, `#/method`.
- Each route rendered its expected title/h1 and content; **zero console errors**; zero unexpected `.v3-error`; no horizontal overflow at desktop width.
- Real interactions exercised:
  - Discovery Studio: "Interpret request" → matched `text_normalize` (confidence 0.892) with typed contract; "Run full discovery" → stage reached `CERTIFICATE`, classification `composed`.
  - Certificate Explorer: created Ed25519 key, signed a stored run, signed manifest displayed, server verification classified the non-certified `text_normalize` artifact `INSUFFICIENT_EVIDENCE` with signature valid.
  - Research Missions: created mission from default objective → `awaiting_approval` with competing hypotheses shown as unverified.
  - Benchmark Arena: ran 4-goal core arena from the UI (reference result JSON overwritten by the later CLI full run).
  - Ecosystem / Robustness / Network: refresh loaded live data; ecosystem export/import and network paths covered by tests.
- Screenshots were captured for QA and then removed at the user's request; none are shipped.

## 4. CLI smoke checks

- `uv run mori verify-certificate examples/certificate/signed_certificate.json --trusted-key examples/certificate/mori-example-key.pem --require-signature --json` (with `MORI_KEY_DIR=examples/certificate`) → rc 0, `VERIFIED_WITH_LIMITATIONS`, `verified: true`, `signature_valid: true`, `key_source: explicit_trust_store`, `authenticity: ed25519_signature`.
- `uv run mori benchmark --extended --skip-llm --skip-coding-agent …` → 48 goals, 288 rows, 0 diffs vs baseline.
- `uv run mori arena --extended --skip-llm …` → 48 goals, 7 methods, 336 rows, 0 regressions.
- `uv run mori --version` → `mori 3.0.0` (verified in build/test context).

## 5. Known warnings / gaps

- Vite large-chunk warning (no code splitting added).
- `pytest-asyncio` loop-scope deprecation warning.
- Live LLM provider, coding-agent baseline and Docker isolation were not exercised because credentials/Ollama/Docker were unavailable; availability and graceful degradation paths are tested.
