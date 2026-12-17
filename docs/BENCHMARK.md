# Benchmark

**Recorded:** 2026-12-16T13:17:56Z · MORI 0.1.0 · Python 3.12.16 · macOS-27.0-arm64 · 6 CPUs · numpy 2.5.5, scipy 1.18.1 · runner wall clock 7.22 s.

Artifacts: [`benchmark/results/latest.json`](../benchmark/results/latest.json) (`schema: mori.benchmark.v1`), [`benchmark/results/REPORT.md`](../benchmark/results/REPORT.md), raw per-goal logs in `benchmark/results/raw/20261216T131748Z/` (24 files: 6 methods × 4 goals).

> Every number in this document was produced by a real execution of the harness. Unavailable methods are reported as unavailable — not estimated. Earlier raw directories in `benchmark/results/raw/` are historical scratch captures and are not used in `latest.json` or any claim here.

## Protocol

- **Goals:** four formal goals (`energy`, `features`, `sensors`, `audit`), each with visible, holdout and adversarial cases generated deterministically. **43 cases total** (energy 11, features 10, sensors 11, audit 11).
- **Methods (6):** MORI, Manual composition, Surface graph search, LLM tool selection, Workflow orchestration, Coding agent.
- **Verification rule:** a candidate is verified only if it executes in the isolated worker and every check passes on every visible, held-out and adversarial case. The same goal validators judge every plan-based method.
- **Hidden expectations:** expected values and test inputs are never shown to any planner, executor or model prompt. Methods receive only the goal contract/types and (for LLM baselines) the operator catalogue. Holdout and adversarial contexts are not exposed in run payloads.
- **Search vs. total time:** `search_ms` is the method's plan-proposal time (planner search for MORI/surface search, greedy chaining for workflow orchestration, model wall time for LLM/coding agent; zero by definition for manual). `total_ms` includes validation and the proof lab for MORI. The two are reported separately.
- **LLM protocol (when a local runtime is present):** Ollama at `http://127.0.0.1:11434`, model `qwen3.5:4b`, `num_ctx=4096`, temperature 0, seed 0, think off; LLM tool selection gets 3 attempts per goal (`num_predict=260`), coding agent gets 2 attempts (`num_predict=2400`, stops early when an attempt verifies).
- **No fabricated baselines:** `manual_predefined` is labelled a reference/upper bound, not automated discovery. When Ollama is unreachable, LLM and coding-agent rows are marked `available: false` and all four goals are listed as unavailable; their aggregate totals are zero/`null` and are not treated as failures.

## Methods and boundaries

| Method | What it does | Boundary |
|---|---|---|
| **MORI** | Latent-aware best-first typed planner over surface + latent operators; every candidate executed in a fresh isolated worker; proof lab runs singleton check, surface-only closure, leave-one-out ablation, fresh-worker replay and validator mutation audit; issues necessity certificate. | Uses only declared contracts and latent roles; sees no expected outputs during planning or execution. |
| **Manual composition** (`manual_predefined`) | Hand-authored valid plan per goal, validated on the same cases. | **Upper-bound reference** that encodes the answer; not automated discovery; no certificate. |
| **Surface graph search** | MORI planner with latent roles hidden (`include_latent=False`); plans validated by the same worker/validators. | Cannot use latent roles; can only propose advertised shortcuts. |
| **LLM tool selection** | Local Ollama `qwen3.5:4b` selects an operator sequence from the full 55-operator catalogue (including latent roles) in 3 attempts; a deterministic typed binder wires the sequence into a plan; same validators judge it. | Small local model, not a frontier model; only selects operator keys; deterministic binder handles wiring. **Unavailable in this capture.** |
| **Workflow orchestration** | Greedy keyword/type chaining of advertised tools (latent roles hidden), scored by text overlap with the goal request and type overlap with required outputs; bound and validated. | No backtracking, no latent roles, no proof search. |
| **Coding agent** | Local Ollama `qwen3.5:4b` writes a standalone `solve(inputs) -> dict` Python function in up to 2 attempts; each attempt runs in a separate restricted subprocess and is judged by the same validators. | Small local model re-implementing from specification; single-shot generation, no REPL/test feedback; generated code never enters MORI's engine. **Unavailable in this capture.** |

## Runtime environment and availability

From `latest.json → environment.ollama`:

- host `http://127.0.0.1:11434`, configured model `qwen3.5:4b`, `num_ctx` 4096, available **false**.
- reason: `Ollama endpoint unreachable at http://127.0.0.1:11434: URLError: [urlopen error [Errno 61] Connection refused]`.
- installed models: `[]`.

The benchmark therefore records four deterministic methods and two unavailable methods. No score is imputed for the unavailable rows.

## Headline results

| Method | Available | Goals verified | Tests passed | Proposals → bound plans | Valid / invalid plans | Certified (latent / composed) | Avg. search | Sum execution | Sum total | Wall time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **MORI** | yes | **4/4** | **43/43 (100%)** | 8 → 8 | 8 / 0 | **4 (2 / 2)** | 6.9 ms | 3,324.0 ms | 3,374.7 ms | 3.37 s |
| Manual composition | yes | 4/4 | 43/43 (100%) | 4 → 4 | 4 / 0 | — | 0.0 ms | 1,518.2 ms | 1,518.2 ms | 1.52 s |
| Surface graph search | yes | 2/4 | 22/43 (51.2%) | 6 → 5 | 5 / 1 | — | 4.9 ms | 800.7 ms | 820.1 ms | 0.82 s |
| Workflow orchestration | yes | 1/4 | 11/43 (25.6%) | 4 → 3 | 3 / 1 | — | 7.4 ms | 322.8 ms | 352.3 ms | 0.35 s |
| LLM tool selection | **no** | unavailable | — | — | — | — | — | — | — | — |
| Coding agent | **no** | unavailable | — | — | — | — | — | — | — | — |

Runner wall clock (all methods, all goals, including process startup and file writes): **7.22 s**. Peak RSS per method: MORI 66.1 MB, manual 64.0 MB, surface 37.4 MB, workflow 32.4 MB (from aggregates; worker subprocess memory is separate).

### MORI proof-lab results (aggregate)

- 4/4 goals certified; **2 latent** (energy, features), **2 composed** (sensors, audit).
- **43/43** cases passed; `visible_only_success_goals: []`; `false_positive_declarations: 0`.
- **58/58** validator mutants rejected; **12/12** clean controls accepted (across all four goals' validator audits).
- **4/4** goals reproducible in a fresh worker with identical hashes; **4/4** goals have every used component essential under leave-one-out ablation.
- **0** single-component solutions across the library; **2** goals certified emergent (the two latent ones).
- 8 candidates proposed across four goals (2 per goal: a rejected first candidate and the verified second candidate), 8 valid plan structures produced, 4 verified plans.
- Search: 88 states expanded across four goals, avg search 6.9 ms (per-goal: energy 13.1 ms, features 4.4 ms, sensors 3.6 ms, audit 6.6 ms).

## Per-goal results

| Goal | Method | Verified | Tests (V/H/A) | Classification | Search | Total |
|---|---|---|---:|---|---:|---:|
| Battery peak-shaving (11 cases) | MORI | yes | 11/11 (3/3, 4/4, 4/4) | latent | 13.1 ms | 1,923.6 ms |
| | Manual (upper bound) | yes | 11/11 | — | 0.0 ms | 888.6 ms |
| | Surface graph search | no | 0/11 | rejected | 6.8 ms | 98.8 ms |
| | Workflow orchestration | no | 0/11 | not bindable (`binding failed: no bindable advertised operator remains…`) | 7.7 ms | 7.7 ms |
| Feature panel under budget (10 cases) | MORI | yes | 10/10 (3/3, 4/4, 3/3) | latent | 4.4 ms | 189.5 ms |
| | Manual (upper bound) | yes | 10/10 | — | 0.0 ms | 82.7 ms |
| | Surface graph search | no | 0/10 | rejected (greedy panel gain 143 vs optimum 149) | 1.8 ms | 80.0 ms |
| | Workflow orchestration | no | 0/10 | rejected (same greedy gap) | 4.0 ms | 77.7 ms |
| Sensor coupling diagnosis (11 cases) | MORI | yes | 11/11 (3/3, 4/4, 4/4) | composed | 3.6 ms | 991.5 ms |
| | Manual (upper bound) | yes | 11/11 | — | 0.0 ms | 438.9 ms |
| | Surface graph search | yes | 11/11 | verified | 3.8 ms | 511.9 ms |
| | Workflow orchestration | no | 0/11 | rejected (no calibrated p-value; effect size alone insufficient) | 4.9 ms | 145.9 ms |
| Duplicate payment recovery (11 cases) | MORI | yes | 11/11 (3/3, 4/4, 4/4) | composed | 6.6 ms | 270.2 ms |
| | Manual (upper bound) | yes | 11/11 | — | 0.0 ms | 108.0 ms |
| | Surface graph search | yes | 11/11 | verified | 7.1 ms | 129.4 ms |
| | Workflow orchestration | yes | 11/11 | verified | 12.8 ms | 120.9 ms |

LLM tool selection and Coding agent rows are unavailable for all four goals.

### Why the non-MORI methods fail where they do

- **Surface graph search** finds verified plans for the two composed goals (sensors, audit) because advertised contracts suffice there. On energy it finds one candidate that executes but fails physical replay (terminal SoC 16.274 kWh < 20.0 kWh required); on features it finds a feasible but suboptimal panel (gain 143 vs optimum 149).
- **Workflow orchestration** cannot bind the energy chain at all from advertised contracts. On features it proposes the same greedy suboptimal plan. On sensors it proposes a threshold report without the calibrated surrogate p-value, which the validator rejects. On audit greedy chaining happens to find the correct advertised chain and passes 11/11.
- **MORI's rejected first candidates** are reported, not hidden: on energy the greedy 10-node candidate passes 0/11 (first failure visible-1: terminal SoC 16.274 vs required 20.0 kWh); on features the 5-node greedy candidate passes 0/10 (visible-1 gain 143 vs optimum 149, exact panel $53). Only the second candidate, which uses a latent role, verifies.
- **Manual composition** matches 4/4 by construction: an expert hand-writes the valid plan for each goal. It is useful as an upper bound and sanity check for the validators, not as a discovery competitor.

## Honest framing for the film and submission

The benchmark supports these claims:

- With the same validators and hidden suites, MORI finds a verified plan for all four goals and certifies two latent and two composed capabilities, while refusing to over-claim on the composed goals.
- MORI's necessity certificates are backed by real checks: singleton closure, surface-only closure, leave-one-out ablation, fresh-worker hash replay, and validator mutation audits.
- Deterministic baselines fail exactly where theory predicts: hidden-only traps (energy reserve replay, feature density/remainder decoys, sensor threshold trap) and lack of latent roles.
- Manual composition is an upper bound, not discovery.
- LLM tool selection and coding agent were not run in this capture; they are unavailable, never estimated.

It does **not** support claims of world-first novelty, frontier-LLM comparison, open-ended natural-language understanding, or performance on libraries beyond these 53 components and four goals.

## Reproduce

```bash
uv run pytest -q                      # 64 tests
uv run mori benchmark --skip-llm      # deterministic 4-method benchmark (skips LLM/coding agent)
uv run mori benchmark                 # full harness; LLM rows recorded unavailable if Ollama is unreachable
```

Notes:

- The benchmark runner writes a timestamped raw directory plus `benchmark/results/latest.json` and `REPORT.md` (use `--output-dir` to redirect; `--notes` adds a note). Re-running overwrites `latest.json`, so copy it if you need to preserve a capture.
- Raw logs are JSON payloads per method × goal (including failures, timings and details).
- The API exposes `/api/benchmark` (flat JSON), `/api/benchmark/report` (Markdown), `/api/benchmark/raw` (list/read raw files); the frontend Benchmark page renders these real results and labels unavailable rows explicitly.

## Caveats

- Small local model caveat: the LLM baselines target `qwen3.5:4b` via Ollama, not a frontier model. Even when run, LLM numbers should not be read as state-of-the-art tool-selection performance.
- Coding-agent caveat: the baseline asks a small model to re-implement the algorithm from a specification in one shot; it is not a full agentic IDE with REPL/test feedback.
- Timing caveat: wall-clock numbers depend on machine load and macOS process startup; they are illustrative of scale (search in milliseconds, validation in seconds) rather than a controlled micro-benchmark.
- The manual baseline's `uses_latent` flag reflects that its hand-written plan for energy/features uses the latent operators; it is not an EMERGENT certificate holder.
