# MORI 2.0 Limitations

This document states what the MORI 2.0 implementation and recorded results do **not** establish. It complements [`LIMITATIONS.md`](LIMITATIONS.md) (original MORI 1.0 scope) and the methodology/security documents.

## 1. Scope and novelty

- **Novelty is relative to the declared 53-component library** (55 operators: 53 surface + 2 latent roles), not to external literature, commercial tools or the world. Emergence means unavailable to any singleton operator and to any advertised-only composition within this library under declared contracts.
- Certificates are **empirical, library-scoped and deterministic-case-scoped**, not mathematical proofs, formal verification of component code, external replication or third-party audit.
- The declared library remains small and inspectable. The two executable latent roles (`viterbi_decode#layered_argmin_path`, `knapsack_cargo_planner#additive_budget_selection`) stay hand-authored in the library; MORI 2.0 generates hypotheses about them from component information and links registered-role agreement, but does not invent executable latent roles at runtime.
- The original core goals remain four (`energy`, `features`, `sensors`, `audit`) with 43 cases; `match_goal` still covers only those four. Extended benchmark goals are exposed through the extended registry/API/benchmark, not through natural-language matching or `mori discover --goal` (still restricted to the core four).

## 2. Hypothesis generation

- Only **seven generic structural archetypes** exist; on the current library they generate **7 hypotheses**, all in `TYPE_CHECKED` state in the catalogue. Only **2** have a registered executable operator key; the other 5 cannot be empirically verified in the current library and stay `TYPE_CHECKED` (or `NEEDS_MORE_EVIDENCE` if tested without an adapter).
- AST/call-graph analysis is a deterministic heuristic over source and metadata (`max_depth=3`), not semantic analysis or formal specification inference. Matched signals can miss roles or produce over-broad inferred contracts; every hypothesis requires empirical testing.
- `confidence` is an uncalibrated deterministic case pass rate; `confidence_calibrated` remains `false`. It is not a probability or statistical confidence.
- Static type/reachability compatibility is not verification and never transitions a hypothesis to `VERIFIED`.

## 3. Counterexample-guided refinement

- Refinement narrows contracts, adds/requires capability terms and excludes attributed operators; it does **not** generate new code or new operators. If no alternative exists in the declared library, the child becomes `NEEDS_MORE_EVIDENCE` (or `REJECTED`) rather than being forced to verify.
- Operator attribution is heuristic and bounded (`max_excluded_ops=6`); the loop is bounded (`max_iterations=2`, `max_children=2`, `max_candidates=10`).
- Refinement evidence is limited to the existing deterministic visible/holdout/adversarial cases. It is not a general proof that the narrowed contract holds beyond these cases.
- On the four core runs, each rejected greedy/threshold candidate produced one verified child; this reflects these specific seeded scenarios, not a guarantee for arbitrary inputs.

## 4. Benchmark and baselines

- **48 goals / 500 cases** (4 core goals, 43 cases; 44 extended goals, 457 cases) across 8 domains is the full declared suite. Extended goals are synthetic deterministic generators with independent reference oracles; they are not a random sample of real-world workloads and no real factory/sensor/ledger data is used. The sample sizes are small (10 or 11 cases per extended goal; 10–11 per core goal).
- The single recorded full run is one capture on one machine. No confidence intervals, statistical significance tests or cross-platform determinism claims are made; timing is not a controlled micro-benchmark. Floating-point/BLAS/scipy differences could affect some cases on other builds.
- **LLM tool selection and coding-agent baselines are unavailable** in this environment: local Ollama at `127.0.0.1:11434` was unreachable (connection refused), and no frontier-model API credentials/network were configured. Their rows are reported unavailable with zero/null totals, never estimated. Any future local-model numbers must be read as small-local-model results, not state-of-the-art tool selection.
- Coding-agent specifications exist only for the four core goals; coding-agent rows for the 44 extended goals stay unavailable.
- Manual composition is an answer-encoding upper-bound reference, not an automated discovery method and has no certificate. Surface graph search and workflow orchestration are transparent ablations; they are not claimed to represent all possible orchestrators or tool-selection methods.
- **30 of 48 verified MORI goals are not fully certified emergent capabilities**: 28 composed goals are solved by a single operator (so the singleton-necessity check fails; verifier returns `INSUFFICIENT_EVIDENCE`) and 2 latent-role goals (`cargo_latent_selection`, `viterbi_latent`) are `verified_uncertified` because one latent operator solves them. Only 18 goals (4 `latent`, 14 `composed`) have all certificate checks passing. The report lists them separately; "48/48 verified" must not be read as "48/48 certified emergent".
- The validator mutation audit is a fixed mutant suite (766 mutants + 188 clean controls across 48 goals); it is not exhaustive corruption testing or proof of validator correctness.

## 5. Certificate verification

- Certificates are hash-sealed with SHA-256 digests for tamper evidence, not cryptographically signed by a secret key or external timestamp authority. Anyone can compute valid digests; protection rests on independent evidence recomputation, classification consistency checks and registry/goal identity binding.
- Verification is bound to the current MORI version (`0.1.0`), certificate schema (`mori.certificate.v2`), registry fingerprint and goal identity digest (contract + deterministic cases). Changes to the library or goal definitions cause `EXPIRED_OR_VERSION_MISMATCH`; old certificates are intentionally not silently accepted.
- Optional fresh-worker revalidation executes the same trusted plan code with the same independent validators; it verifies reproducibility, not implementation correctness beyond those validators.
- Artifacts for goals whose checks did not all pass return `INSUFFICIENT_EVIDENCE`, not `VERIFIED`/`VERIFIED_WITH_LIMITATIONS`.

## 6. Generalisation and transfer

- Declared-split evaluation is fixed by deterministic generators; split membership is not an independent random sample.
- **Perturbation is unavailable for the four core goals** (`energy`, `features`, `sensors`, `audit`) because they use fixed hand-authored scenarios without a parameterised generator + oracle. Their perturbation section is explicitly `available: false`; no coverage is claimed. Extended goals expose `build_case`/oracle and were tested with 4 fresh-seed probes each.
- Perturbation tests new seeds of the same generator family, not arbitrary distribution shift.
- Transfer evaluates only declared goals in this repository whose typed ports bind the plan; `features` and `sensors` had zero compatible targets among the other 47 goals. No negative or positive claim is made about tasks outside the library.
- Hidden evaluation records report only pass/fail and failed check names; this limits external audit detail on hidden cases by design.
- `visible_only_success` was zero in the recorded tests; this diagnostic is based on deterministic cases only.

## 7. Open Discovery Studio and observability

- Open Studio accepts declarative metadata only. Validated JSON is stored `unregistered_not_executable`; the API process never imports/evaluates submitted code.
- Activation requires an explicit in-process trusted callable allowlist (`register_trusted_callable`). The running API has no trusted callables registered and exposes no endpoint to register Python callables, so API activation honestly fails and leaves records unregistered.
- Even after in-process registration into an explicit `Registry`, **worker-side plugin loading is unavailable**: the isolated worker imports only `mori.components`. A trusted callable must be installed in worker environment code to execute in the sandbox; Open Studio does not do this. `worker_side_plugin_loading` and `remote_component_marketplace` are reported unavailable.
- Validation checks structure, types, permissions and forbidden keys; it cannot judge whether a declared contract accurately describes future trusted code.
- Search/execution observability excludes inputs, expected values, raw outputs and stderr tails; legacy runs without observability return `available: false`, never fabricated metrics. Execution observability reflects worker-reported metadata, not an independent hardware profiler.

## 8. Security and environment

- The executor is a fresh restricted Python subprocess (sockets disabled, writes denied after imports, `RLIMIT_CPU`/`RLIMIT_FSIZE`/`RLIMIT_NOFILE`, minimal env, wall-clock timeout, declarative JSON plans only). It is **not** a container/VM/namespace/seccomp boundary for hostile arbitrary code.
- **Docker isolation is unverified** because the Docker daemon was unavailable; `docker_isolation` is explicitly reported unavailable.
- The local FastAPI app has no authentication/authorization/rate limiting/multi-user isolation and is intended for local use only.
- The coding-agent benchmark worker is a separate restricted subprocess, not a production sandbox; those baselines were unavailable anyway.

## 9. Frontend and tooling

- The frontend build succeeds (`tsc -b && vite build`), with a Vite warning that the main JS chunk exceeds 500 kB (584.63 kB minified, 157.87 kB gzip). No code-splitting was added in this phase.
- Browser QA was performed in the in-app Chromium browser against a local server at desktop viewport, checking all routes, console errors and key interactions on Hypotheses, Verification and Open Studio. Cross-browser, mobile/tablet layout and accessibility re-audits for the new MORI 2.0 pages were not separately run, and there is no dark-mode toggle or i18n.
- Backend tests emit deprecation warnings from Starlette's test client (`httpx` deprecation); they pass but future dependency upgrades may require changes.
- Benchmark full run wall clock varies between runs (two captures of the same deterministic suite took ~55 s and ~78 s runner wall time); use `latest.json` for the recorded capture, not wall-clock as a constant.
