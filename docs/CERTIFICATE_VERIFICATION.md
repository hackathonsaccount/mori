# Certificate Verification

Implementation: `mori/certificates.py` (artifact builder + independent verifier). Proof-lab certificate assembly: `mori/adversary.py::build_certificate`. API: `GET /api/runs/{run_id}/certificate-artifact`, `POST /api/runs/{run_id}/verify-certificate?revalidate=false`. Tests: `tests/test_mori2_hypotheses_certificates.py`. Frontend: `#/verification`.

## 1. What the certificate claims — and what it does not

A MORI certificate is executable/empirical evidence **relative to the declared component library and deterministic test suites**. It is not a mathematical proof, not a formal verification of component implementations, not a cryptographic signature by an external authority, and not external replication.

- `latent` classification claims: the verified plan passes all declared suites, no single operator solves it, no advertised-only composition survives, every component in the plan is essential under leave-one-out ablation, the plan reproduces in a fresh worker, the validator rejects corruptions and accepts clean controls, and execution occurred in the sandboxed worker. Latent operators are essential and the claim is scoped to the declared library's advertised contracts.
- `composed` classification means a verified plan exists using advertised contracts (or an advertised-only plan also survives); no latent-emergence claim is made. Multi-component composed plans can pass the necessity checks and verify as `VERIFIED_WITH_LIMITATIONS`; single-operator composed goals fail the singleton check and are not fully certified.
- `verified_uncertified` means validation passed but the full necessity/emergence certificate was not achieved (e.g. a single latent operator solves the goal).
- `no_viable_capability` means no candidate survived; no capability claim is issued (the artifact's claim type is not a verified capability and is rejected as a verified claim).

## 2. Artifact format (`mori.certificate.v2`)

`build_certificate_artifact(run, goal=None, registry=None, expires_at=None)` produces a standalone JSON artifact:

| Field | Content |
|---|---|
| `schema` | `mori.certificate.v2` |
| `claim_type` | `verified_capability` when a verified primary candidate exists, else `no_viable_capability` |
| `created_at`, `expires_at` | UTC timestamps; default expiry is 365 days after creation |
| `mori_version` | package version (`0.1.0` in this capture) |
| `registry` | fingerprint, component count, operator count |
| `goal` | goal id, `identity_digest` (goal contract + deterministic case digest), case count |
| `classification`, `claim`, `all_passed` | declared classification, human claim, declared check conjunction |
| `verified_plan`, `plan` | verified plan summary and full declarative plan DAG |
| `checks` | declared check list (name, passed, detail) |
| `evidence` | raw evidence: normalised case records, suite counts, execution/sandbox metadata, singleton evidence, surface-closure evidence, leave-one-out ablation tests, reproducibility evidence, validator mutation audit records, plan/search metadata |
| `limitations`, `scope` | declared scope limitations and flags (`library_scoped: true`, `mathematical_proof: false`, `external_replication: false`) |
| `run_id` | source run id |
| `evidence_digest`, `artifact_digest` | SHA-256 of canonical JSON for evidence and artifact body |

Digests are tamper-evidence seals, not secret-key signatures: anyone who modifies evidence and recomputes both seals still faces the verifier's recomputation and identity checks. If an attacker cannot produce consistent raw evidence, the verifier rejects it.

### Known checks

- `passes_all_suites` — all cases in the primary candidate's suites passed.
- `no_single_component_solves_it` — singleton check found no verified single-operator plan.
- `no_advertised_only_composition_survives` — surface-closure evidence shows no verified advertised-only plan (required for `latent`; not required for `composed`).
- `every_component_is_essential` — leave-one-out ablation: removing any component used by the plan leaves no verified plan.
- `reproducible_in_fresh_worker` — second fresh worker produced identical canonical output hashes for every case.
- `validator_catches_corruptions` — all generated mutants rejected and all clean controls accepted.
- `sandboxed_execution` — every case executed in the isolated worker with sandbox metadata.

## 3. Independent verifier (`mori.certificate_verification.v1`)

`verify_certificate(artifact, goal=None, *, goals=None, registry=None, now=None, current_version=None, expected_goal_id=None, revalidate=False)` does **not** import or trust the planner or declared certificate booleans. Steps:

1. **Schema/version/expiry**: require `schema == mori.certificate.v2`, matching MORI version, and unexpired timestamp. Mismatch → `EXPIRED_OR_VERSION_MISMATCH`.
2. **Digest seals**: recompute artifact digest (excluding `artifact_digest`) and evidence digest; mismatch or missing evidence → `REJECTED`.
3. **Registry identity**: recompute registry fingerprint from the trusted registry (includes component contracts and callable source digests); mismatch → `EXPIRED_OR_VERSION_MISMATCH`.
4. **Goal identity**: resolve the goal; reject unknown goal; recompute `goal_identity_digest` over contract and deterministic cases; mismatch or expected-goal-id mismatch → `EXPIRED_OR_VERSION_MISMATCH` (unknown goal → `REJECTED`).
5. **Claim type**: require `claim_type == "verified_capability"`, otherwise `REJECTED`.
6. **Plan structure**: validate the declarative plan against the registry (known operators, valid node ids/refs/bindings, no duplicate ids). Invalid plan → `REJECTED`.
7. **Recompute checks from raw evidence**: rebuild case results, suite outcomes, singleton evidence, surface closure, ablation, reproducibility, validator audit, sandbox flags and derived classification assumptions from the evidence section; compare each recomputed check to the declared check. Contradictions → `REJECTED`; missing required checks/evidence → `INSUFFICIENT_EVIDENCE`.
8. **Classification consistency**: `latent` requires latent operators, present surface evidence and `surface_verified == 0`; `composed` and `verified_uncertified` require all case evidence to pass; unsupported classification → `REJECTED`. Declared `all_passed` must agree with declared checks.
9. **Recomputed outcome**: if `latent` and all required checks pass with no limitations → `VERIFIED`; if `composed` and all required checks pass → `VERIFIED_WITH_LIMITATIONS` (adds composed limitation); if required checks fail or `verified_uncertified` → `INSUFFICIENT_EVIDENCE`.
10. **Optional fresh-worker revalidation** (`revalidate=True`): re-execute the plan in a fresh isolated worker via the executor, re-judge every case with the goal's independent validator, and compare output hashes against artifact evidence. Disagreement/failure → `REJECTED` (or `INSUFFICIENT_EVIDENCE` if no tamper/failure evidence); mismatch cases are reported.

### Return classifications

| Classification | Meaning |
|---|---|
| `VERIFIED` | Full latent-capability evidence present, recomputed checks pass, version/registry/goal identity match; no limitations. |
| `VERIFIED_WITH_LIMITATIONS` | Evidence and checks pass, but scope limitations exist (e.g. composed capability with no latent-emergence claim). |
| `INSUFFICIENT_EVIDENCE` | Evidence/checks missing, failed recomputed necessity checks, `verified_uncertified`, or revalidation could not confirm. |
| `REJECTED` | Digest tampering, invalid plan, contradictory evidence/checks, or certificate has no verified capability claim. |
| `EXPIRED_OR_VERSION_MISMATCH` | Wrong schema/MORI version, expired artifact, registry fingerprint mismatch, or goal identity mismatch. |

The result contains schema `mori.certificate_verification.v1`, `verified`, `reasons`, recomputed `checks`, `revalidated`, artifact/goal metadata, timestamps and `does_not_trust_planner: true`.

## 4. Observed outcomes

| Source | Artifact classification | `all_passed` | Verifier result |
|---|---|---|---|
| core `energy` | `latent` | true (7 checks) | `VERIFIED` |
| core `features` | `latent` | true (7 checks) | `VERIFIED` |
| core `sensors` | `composed` | true (6 checks) | `VERIFIED_WITH_LIMITATIONS` (composed limitation) |
| core `audit` | `composed` | true (6 checks) | `VERIFIED_WITH_LIMITATIONS` (composed limitation) |
| `csv_parse` (single operator) | `composed` | false (singleton check fails) | `INSUFFICIENT_EVIDENCE` |
| `cargo_latent_selection` (single latent operator) | `verified_uncertified` | false | `INSUFFICIENT_EVIDENCE` |

The browser Verification page verified the stored `energy` run and returned `VERIFIED`; clicking "Revalidate in fresh worker" returned fresh-worker revalidated = yes with no console errors. Note that the verifier re-validates against the **current** registry; if the library or goal definitions change, the artifact identity becomes `EXPIRED_OR_VERSION_MISMATCH` rather than silently verifying old claims.

## 5. Tests

`tests/test_mori2_hypotheses_certificates.py` covers:

- latent artifact → `VERIFIED`; composed artifact → `VERIFIED_WITH_LIMITATIONS`;
- tampering with evidence, plan operator, seal, case pass flag, singleton evidence and reproducibility evidence (including re-sealed contradictions) → `REJECTED`;
- missing evidence → `INSUFFICIENT_EVIDENCE`;
- wrong schema/version, expired timestamp, registry fingerprint mismatch, goal identity mismatch, goal id mismatch, unknown goal → expected mismatch/rejection classifications;
- optional fresh-worker revalidation accepts consistent evidence and detects mismatch;
- API endpoints for hypotheses/certificate artifact/verify; stored run gains `certificate_verification` and `certificate_artifact_digest`.

## 6. Boundaries

- Verification is scoped to the declared library, current version, goal contract and deterministic suites.
- Validator strength is empirical: a mutation audit with a fixed mutant suite cannot cover every possible corruption.
- Digests are not signatures; there is no external timestamp authority or key distribution.
- `EXPIRED_OR_VERSION_MISMATCH` on registry/goal change is intentional: library-scoped evidence is version-bound.
- Revalidation runs the same trusted plan code and validators; it checks reproducibility, not implementation correctness beyond the independent oracles.
