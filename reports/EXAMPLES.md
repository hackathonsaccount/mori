# MORI 3.0 Example Artifacts

All files under `examples/` were produced by real MORI 3.0 pipeline/CLI runs in this workspace on 2026-12-26. They are illustrative outputs, not fabricated samples.

## `examples/universal_discovery/`

- `interpretation.json` — `mori.interpretation.v1` for "Normalize whitespace and lowercase the text": matched `text_normalize` (confidence 0.892), status `matched`, typed contract with inputs/outputs/preconditions/postconditions/constraints/assumptions, independent validation criteria, explicit non-claims, LLM disclosure (deterministic only).
- `run_result.json` — full `REQUEST → … → CERTIFICATE` pipeline output: stage reached `CERTIFICATE`, classification `composed`, verified on declared cases.

## `examples/generated_component/`

- `acie_invention.json` — full ACIE incarnation record: id `inv_20261226125303_962357a0`, kind/template `affine_clamp`, registered component id `gen_affine_clamp_50f33a77`, final status `REGISTERED`, with spec, type check, isolated test results against the independent reference oracle, adversarial results, mutation audit, ablation, reproducibility and limitations. The component is not added to the discovery library's planner registry.
- `component_spec.json` — typed component specification (inputs, outputs, pre/postconditions, permissions, template reference).
- `generated_component.py` — generated bounded source **shown for inspection only**. It is never imported or executed by the MORI API process; execution happens only in `mori.acie_worker` (restricted builtins, audit hook, rlimits, timeout).

## `examples/research_mission/`

- `mission_request.json` — the create request (objective "Clamp 2x+1 between -10 and 10", approval required).
- `mission.json` — completed mission record: created in `awaiting_approval`, explicit approval recorded (`approval` block with approver/note/time), then run; outcome `bounded_component_invented`; competing hypotheses with supported/rejected status and reasons; bounded experiment plan and results; failure analysis, refinements, architecture comparison, unsupported claims, final report, history, replication digest, limitations and explicit non-claims.
- `final_report.md` / `final_report.json` — the mission's evidence report.

## `examples/certificate/`

- `signed_certificate.json` — `mori.signed_certificate.v1` envelope wrapping the `mori.certificate.v2` artifact for a verified `csv_dedupe` run, signed with Ed25519 key `mori-example-key` (365-day expiry). Manifest `mori.signed_manifest.v1` binds artifact/evidence digests, run, goal, registry fingerprint, key id/fingerprint, nonce and timestamps.
- `mori-example-key.pem` — public key PEM for `mori-example-key` (example-only, not a secret) used as an explicit trust anchor.
- `verification_report.json` — standalone verification result: classification `VERIFIED_WITH_LIMITATIONS`, `verified: true`, `signature_valid: true`, `key_source: explicit_trust_store`, `authenticity: ed25519_signature`; checks show all evidence checks pass except `no_advertised_only_composition_survives` (advertised-only composition exists for `csv_dedupe` → composed capability), hence the limitation classification; reasons, derived evidence and non-claims included.
- `reproduction_bundle.json` — `mori.reproduction_bundle.v1` with base reproduction bundle, certificate artifact, signed certificate, verification and limitations.

Verify offline:

```bash
MORI_KEY_DIR="$PWD/examples/certificate" uv run mori verify-certificate \
  examples/certificate/signed_certificate.json \
  --trusted-key examples/certificate/mori-example-key.pem --require-signature --json
```

Expected: exit code 0, classification `VERIFIED_WITH_LIMITATIONS`, `signature_valid: true`.

## Integrity notes

- Example artifacts contain no credentials or private keys (the example key PEM is the public key).
- The example certificate is `VERIFIED_WITH_LIMITATIONS` rather than `VERIFIED` because `csv_dedupe` is a composed capability with an advertised-only composition; only latent goals such as `energy` pass the advertised-only closure check. Do not present it as a latent-emergence certificate.
- Certificates are empirical evidence on declared cases relative to the declared library, not mathematical proofs.
