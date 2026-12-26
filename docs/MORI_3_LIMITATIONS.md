# MORI 3.0 Limitations

What MORI 3.0 does **not** establish. This complements [`LIMITATIONS.md`](LIMITATIONS.md), [`MORI_2_LIMITATIONS.md`](MORI_2_LIMITATIONS.md) and [`MORI_3_SECURITY.md`](MORI_3_SECURITY.md).

## 1. Scope of verification and claims

- Passing declared tests is deterministic empirical evidence on the declared cases and distributions, **not a mathematical proof**, formal verification or external scientific certification.
- Novelty and emergence remain relative to the declared 53-component library and its contracts.
- 30 of 48 verified goals are not fully certified: 28 composed goals are single-operator solutions that fail the singleton-necessity check, and 2 latent-role goals (`cargo_latent_selection`, `viterbi_latent`) are `verified_uncertified`. Only 18 goals (4 latent, 14 composed) have all certificate checks pass. "48/48 verified" must not be read as "48/48 certified".
- Robustness results are scoped to the tested mutation families, generators and seed (20261226). A pass does not generalise beyond them; failures in the tested distributions are real and listed in `reports/robustness_summary.json`.

## 2. Universal natural-language discovery

- Interpretation is a deterministic matcher over 48 explicit goal contracts (domain hints, keyword overlap, residual terms, out-of-scope detection). It is not open-ended natural-language understanding.
- Requests that are not one of the declared goal contracts are refused or sent to clarification; unsupported request classes (media, network, filesystem, arbitrary code, summarisation, training, live data) are detected by keyword patterns and can be missed or over-triggered.
- The optional LLM (DeepSeek / OpenAI-compatible / Ollama) only assists phrasing and is schema-restricted to registered goals; when no provider is configured, deterministic mode remains and is disclosed.
- A pipeline run persists the underlying MORI 2.0 run and ingests it into ADI; refusal and clarification paths do not execute anything.

## 3. ACIE and generated components

- Synthesis is **bounded to three reviewed templates**: `affine_clamp`, `normalize_text`, `filter_rank_topk`. There is no general-purpose code synthesis; anything else is rejected with reasons.
- Validation is against template-specific independent reference oracles, a small visible/adversarial case set, a fixed mutation audit, single-component ablation and fresh-worker reproduction. This is empirical evidence on those cases, not proof over all inputs.
- Generated source is checked statically and then executed in `mori.acie_worker` (restricted builtins, Python audit hook, POSIX rlimits, timeout, temp cwd). This is process-level isolation with Python guards — **not a container, VM, seccomp or hardened multi-tenant sandbox** (Docker unavailable in this environment). A same-user hostile process could still exploit interpreter/kernel-level gaps; do not run untrusted generated code as a security boundary.
- ACIE components are not added to the declared discovery library (`REGISTRY`); they live in a separate invention namespace and are not dynamically loaded as planner operators.

## 4. ADI

- ADI is advisory. Recommendations are labelled `suggestion_only` and carry no verification authority.
- Similarity/retrieval is heuristic over goal profiles and recorded architecture signatures; it can miss relevant history or prefer a locally suboptimal candidate. Verification is unchanged and still required.
- The ablation measures candidate discovery/validation efficiency (proof lab excluded), and memory was populated from one deterministic run per goal. It is not a claim of general speedup.

## 5. Benchmark Arena

- LLM tool selection, LLM-assisted planning and coding agent were **unavailable** in the recorded arena run: no provider credentials were configured and local Ollama was not running (`--skip-llm`). Their rows are unavailable with reasons, never estimated. No claim is made about frontier LLM or coding-agent performance.
- The recorded arena used one trial per goal and social/statistical comparisons rely on Wilson intervals over 48 goals. Repeated trials measure stability of the same configuration, not cross-platform replication.
- Manual composition encodes answers and is an upper-bound reference without a certificate. Surface graph search and workflow orchestration are transparent ablations, not all possible orchestrators.
- Costs are list-price estimates when an external provider is used; local deterministic methods cost 0 by construction.

## 6. Robustness

- Only 44 extended goals with parameterised generators and independent oracles support semantic perturbations; the 4 core hand-authored goals explicitly report perturbation unavailable. Missing-data/distribution-shift mutations can produce inputs outside a plan's preconditions; failures are recorded, not hidden.
- Cross-platform reproducibility is unavailable (tested on one macOS arm64 machine).
- Replay re-runs the stored plan, seed, parameters and plan digest in a fresh worker; it does not re-run discovery.

## 7. Certificates and signing

- The legacy `mori.certificate.v2` artifact remains hash-sealed only: digests detect corruption, not forgery. Authenticity comes from the optional Ed25519 signed envelope and a trusted public key supplied out of band.
- Key management is local files under `MORI_KEY_DIR` (default `data/keys`, gitignored) with no HSM, external timestamp authority or distributed revocation list. Revocation/expiry are checked from the local key index at verification time.
- Python's `cryptography` and Ed25519 are used; key loss means envelopes cannot be re-signed, and trust in a key is a human out-of-band decision.

## 8. Component ecosystem

- This is a local controlled registry, not a public marketplace. Manifests cannot carry code; implementations must reference ACIE inventions (verified source digest) and are re-evaluated locally.
- Activated components are a reviewed local catalog and exportable artifacts. **Worker-side plugin loading is unavailable**: the discovery worker does not load ecosystem components as operators.
- Author-provided tests are checked against the independent template oracle; they are supplementary, not the trust source. Trust levels are assigned by the registry.

## 9. Research missions

- Bounded, deterministic, local, non-destructive experiments only; no arbitrary-code agent and no paid external calls (budget is local-only). Expensive/destructive-style plans are gated by explicit approval.
- Hypotheses are simple competing statements scored only by recorded mission evidence; a supported hypothesis is scoped to those experiments.
- Unsupported objectives produce no capability claim and retain rejected attempts.

## 10. Discovery network

- Local single-node store with explicit JSON export/import; not a federated network, blockchain or distributed consensus.
- Evidence quality is a deterministic weighted score from locally re-verified certificates, signature validity, declared tests, reproducibility, replications and failure reports. No likes/views/followers exist. Replication re-executes the plan locally in fresh workers.
- Records whose goals or registry version are incompatible are rejected or flagged per verification.

## 11. Security and UI

- The local API remains open by default (single-user local mode) unless `MORI_API_KEY` is set; `MORI_REQUIRE_API_KEY=1` protects reads. Rate limiting is per-process in-memory. Suitable for local use, not exposed multi-tenant deployment.
- The frontend was browser-checked in Chromium at one desktop viewport; cross-browser, mobile/tablet layout and full accessibility audits of the new MORI 3.0 views were not separately run. Screenshots from QA were removed on request.
- No code-splitting was added; the main JS chunk remains over Vite's 500 kB warning threshold.
