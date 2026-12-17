# Limitations and scope

MORI is built to make precise, checkable claims. This page states what those claims do **not** cover. If a claim is not supported here, it should not be made on MORI's behalf.

## 1. Novelty is library-relative, not world-first

- "Emergent" means unavailable to any singleton operator and to any advertised-only composition **within the declared 53-component library**, not unknown to the world or absent from the literature.
- The necessity certificate is evidence relative to these declared contracts and this validation procedure. It is not a mathematical proof over arbitrary implementations, and it does not rule out a different composition using components outside the library.
- "Nothing in the library advertises battery scheduling" (and similarly for feature selection) is a statement about the declared catalog, checked by the planner's surface-only closure; it is not a survey of external tools.

## 2. Latent roles are declared, not discovered autonomously

- The two latent roles (`viterbi_decode#layered_argmin_path` and `knapsack_cargo_planner#additive_budget_selection`) are authored by hand in the library, with their abstractions, assumptions and optimality guarantees stated explicitly.
- MORI discovers that these roles are **necessary** for the goals and synthesises the bindings that use them. It does not infer or invent new latent roles at runtime, and it does not inspect arbitrary third-party code to guess what else it might do.
- Latent role guarantees (global optimality on the compiled model) are properties of the trusted implementation plus the component that compiles the model. The certificate checks outputs against independent oracles for the tested cases; it does not formally verify the implementation.
- The library is small and inspectable by design. Scaling to hundreds of noisy, dynamically discovered or untrusted components is future work.

## 3. Narrow formal goal coverage

- There are exactly **four formal goals** (`energy`, `features`, `sensors`, `audit`) with deterministic generated cases (43 total). Results should not be assumed to transfer to other domains.
- Natural-language entry is a deterministic matcher over these four contracts (`match_goal`, keyword/type scoring with a threshold). It handles paraphrases covered by its keywords and refuses unsupported prompts with suggestions, but it is not open-ended language understanding, intent inference or dialogue.
- Visible prompts can be matched; holdout and adversarial scenarios are not exposed as contexts (`context: None`). Hidden expectations are never given to planners, executors or model prompts.
- The cases are synthetic and deterministic. They include deliberate traps (threshold traps, density/remainder decoys, physical replay shortfalls, near-miss duplicate pairs), but they are not a random sample of real-world workloads. No real factory, sensor or ledger data is used.

## 4. Certificate and validator limits

- The certificate is assembled outside the planner from real checks, but the checks are only as strong as the validators. Each goal's validator is written independently of its component implementations and includes a mutation audit (13–15 corrupted outputs per goal plus 3 clean controls), yet this is a fixed mutant set, not exhaustive adversarial testing or formal verification.
- The planner is complete only to its configured bound (`max_expansions=2400`, `max_candidates=10`, `max_depth=20`, binding cap 28) and returning at most a limited number of candidates. A "no viable capability" result can be strong evidence from rejected candidates (with concrete counterexamples) but is not a proof that no plan exists outside the search bound. In the recorded counterfactuals, one candidate was found and rejected 0/11 (energy) or 0/10 (features).
- The planner's search heuristic is relaxed/additive, with dominance and structural pruning; it is not an optimal-cost planner and does not guarantee finding the minimum-cost plan. Its guarantees are about the candidates it finds after validation.
- The singleton check enumerates single-operator bindings over the registry; the surface-closure check reruns the planner with latent roles hidden. Both sit within the same declared library and bounds.
- The validator mutation audit confirms the validators catch specific plausible corruptions; it cannot prove they catch every possible corruption.
- Sensor p-values use a deterministic circular-shift surrogate with 249 permutations and a fixed seed (1729). This is a calibrated permutation test for the modelled cases, not a universal statistical guarantee; small-sample or unusual autocorrelation cases could differ.
- Energy depends on `scipy.optimize.milp` (HiGHS) for its reference optimum; results are checked within declared policy tolerance on the deterministic cases. MIP solver versions could affect edge cases in other scenarios.
- All 64 repository tests and the recorded 43-case benchmark pass on the capture machine; determinism is verified via identical fresh-worker output hashes, but floating-point/platform details could vary on other BLAS/LAPACK builds.

## 5. Sandbox and security scope

- MORI's executor never runs generated code: it executes declarative JSON plan DAGs of registered trusted callables in a fresh subprocess. Isolation measures (sockets disabled, writes denied after imports, `RLIMIT_CPU`/`RLIMIT_FSIZE`/`RLIMIT_NOFILE`, minimal environment, wall-clock timeout, 64-node limit, plan validation) are defence-in-depth for this trusted-operator model.
- This is **not** a hardened container or VM boundary for hostile arbitrary code. Resource-limit availability and semantics are platform-dependent, and there is no seccomp/namespace/container isolation in the executor.
- The coding-agent baseline's generated Python is executed in a separate restricted subprocess (`mori/benchmark/code_worker.py`), never in MORI's engine. That worker is a benchmark containment measure, not a claim of production-grade sandboxing for untrusted code.
- The local API has no authentication or multi-user isolation; it is designed to run locally on `127.0.0.1`. The SQLite run store is local and may contain whatever requests were submitted.

## 6. Benchmark limits

- **Only four goals and 43 cases.** All methods are measured on the same cases with the same validators, but the sample is tiny; no confidence intervals or significance tests are claimed.
- **LLM and coding-agent baselines are unavailable in the recorded capture.** No local Ollama runtime was reachable (missing Ollama app binary on the capture machine; endpoint connection refused). They are reported as unavailable with zero/`null` totals, never estimated. Earlier raw directories from scratch/interrupted runs exist under `benchmark/results/raw/` (including a 2026-12-15 capture with partial local-model outputs); they are not part of `latest.json` and are not used for any claim.
- **The LLM baselines target a small local model** (`qwen3.5:4b`, `num_ctx=4096`), not a frontier model. Any future LLM numbers must be read as a small-local-model result, not state-of-the-art tool selection.
- **Coding agent is single-shot**, not a full agentic IDE with REPL/test feedback; it gets at most two generated attempts and is judged on the same validators. That is a conservative baseline design choice, not a claim that agentic coding systems cannot solve these tasks.
- **Manual composition is an upper-bound reference**, hand-authored per goal with search time zero by definition. It encodes the answer; matching it is a sanity check for validation, not evidence of automated discovery. It has no certificate.
- **Search time vs. total time.** MORI's `search_ms` covers plan proposal; its total wall time is dominated by validation and the proof lab (3.37 s across four goals vs ~28 ms total search). "Milliseconds" in the film refers to search, not full certification.
- **Timing is not a controlled micro-benchmark.** Process startup, filesystem caching and machine load vary; exact milliseconds differ between the film's captured API run and `benchmark/results/latest.json` (e.g. energy search 14.988 ms vs 13.11 ms). The film avoids unstable per-run millisecond numbers except where shown from JSON (runner wall 7.2 s, rounded).
- **Visible-only success is diagnostic.** No available non-MORI method produced a visible-only success in this capture; with only a small local LLM baseline that diagnostic would be more informative once LLM/coding rows run.
- **Baseline boundaries are deliberate.** Surface graph search isolates the effect of hiding latent roles; workflow orchestration is greedy and non-backtracking; the LLM baseline selects operator keys and a deterministic binder wires them. These are transparent ablations, not strawmen claimed to represent all possible orchestrators or LLM agents.

## 7. Film and narrative limits

- The demo film uses **synthetic voiceover** (`edge-tts`, `en-US-AndrewNeural`, +5%) and **code-rendered motion graphics**, not a live-action presenter or unedited screen recording. Real app screenshots and live-run frames appear as supporting evidence, but main scenes are designed motion graphics compiled from captured payloads.
- The TTS voice and ambient score were produced/synthesised at build time; voice synthesis uses the free `edge-tts` service (network at production time), while MORI itself runs offline with no paid services or API keys. The finished film and MORI require no network to play/run. The music bed is original and synthesises with numpy; no third-party audio samples are used. Fonts are open-source Fontsource packages bundled locally.
- Every on-screen number is sourced from captured payloads or `latest.json`; when screenshots and JSON were captured minutes apart, the film uses stable counts for overlays and only uses wall-clock numbers captured in JSON where labelled. Some on-screen labels are shortened for space (e.g., "4 inputs · 11 test cases · 24 hours"), while the underlying payloads carry full values.
- Rhetorical lines such as "5 conditions · 1 usually checked" and "almost never certified" describe the motivation in the gap scene and are not measurements from the benchmark. The benchmark result for unavailable LLM/coding-agent baselines is framed explicitly as unavailable and never estimated.
- The film is English-only, 1080p30, 2:52; captions are generated from TTS word boundaries. No optional 60-second cut was produced; the full 2:52 film is the submission cut.
- The product's "fixtures" are four formal goal contracts; the UI and film never claim more goals exist.
- The capability map and catalog are built from declared contracts; an edge means "these contracts could connect under the planner's typing", not "proven useful in a plan".

## 8. Product scope

- Local-first single-user tool: no accounts, auth, rate limiting or cloud deployment hardening. `data/mori.sqlite3` is local state; clearing it resets recent runs, pins/notes stored with runs, and challenge progress computed from stored runs.
- No streaming of partial component results; discovery runs synchronously in the API process (or via SSE for progress) with the worker subprocess doing plan execution.
- The frontend is responsive and browser-QA'd at desktop, tablet and mobile widths, with keyboard focus handling, Escape-to-dismiss onboarding and `prefers-reduced-motion` support. It offers no dark-mode toggle or i18n.
- No external tool marketplace or dynamic component loading; the registry is populated by trusted package imports at startup.

## 9. Discovery Studio boundaries

- **Interpretation is not understanding.** `mori/reasoning.py` is deterministic, rule-based decomposition into requirement templates. It is explicitly non-certifying and does not add open-ended language understanding.
- **No AI self-certification.** Any AI reasoning layer can only interpret or propose hypotheses. Verification comes from deterministic search, execution in the sandboxed worker, independent goal oracles and the proof lab.
- **Unexpected Connections are hypotheses only.** The `/api/connections` and Connections page compare declared static contracts (types, preconditions, guarantees, latent roles) across the 53 components and propose untested pairs. They are labelled HYPOTHESIS ONLY and carry no evidence level; they must be run through discovery to be tested.
- **Lineage is structural overlap.** It compares recorded plan architectures and component overlaps; it is not causal ancestry or evidence of conceptual influence.
- **Counterfactual predictions are not results.** `/api/counterfactual/predict` extrapolates from recorded evidence and is labelled as a prediction. Only `POST /api/counterfactual` runs a fresh pipeline execution; its new run id, candidate results and comparison are shown separately. Predictions can be wrong for the new search path.
- **Replay is a record viewer.** It steps through stored stage events and checks; it does not re-run the plan. Reproduce re-executes the verified plan in fresh workers and reports the comparison.
- **Certificates and bundles are scoped.** Exported JSON/Markdown/HTML certificates and reproduction bundles package recorded evidence for inspection. They are necessity evidence relative to the declared 53-component library and tested cases, not independent scientific certification or external audit.
- **Failed Discovery Archive is bounded negative evidence.** It lists stored `no_viable_capability` runs with their rejected candidates; because search is bounded, absence of a verified run is not a proof that no plan exists outside the configured bounds.
- **Candidate labels are assigned only from real data.** `KNOWN` means a single registered component; `COMPOSED` means advertised contracts; `EMERGENT` means a verified plan using a declared latent role; `VERIFIED` requires passed validation in the stored run.
- **Challenges are computed, not tracked separately.** Progress and best runs are derived from runs actually stored in `data/mori.sqlite3`.
