# MORI benchmark report

Generated: 2026-12-16T13:17:56+00:00 · MORI 0.1.0 · Python 3.12.16 · macOS-27.0-arm64-arm-64bit · 6 CPUs

Note: Deterministic local benchmark: MORI, manual composition, surface-only planner, workflow orchestration. LLM and coding-agent baselines were not run in this pass (no local Ollama runtime available at capture time).

All numbers below come from a real execution of every method on the same 43 test cases (4 goals × visible / held-out / adversarial suites). Unavailable methods are reported as unavailable, never replaced with estimates.

## Headline

| Method | Goals verified | Certified latent / composed | Tests passed | Proposals → bound plans | Visible-only successes | Avg. search / generation | Total wall time |
|---|---:|---:|---:|---:|---:|---:|---:|
| MORI | 4/4 | 2 / 2 | 43/43 (100.0%) | 8 → 8 | 0 | 6.9 ms | 3.37 s |
| Manual composition | 4/4 | — | 43/43 (100.0%) | 4 → 4 | 0 | 0.0 ms | 1.52 s |
| Surface graph search | 2/4 | — | 22/43 (51.2%) | 6 → 5 | 0 | 4.9 ms | 820.1 ms |
| LLM tool selection | unavailable | — | — | — | — | — | — |
| Workflow orchestration | 1/4 | — | 11/43 (25.6%) | 4 → 3 | 0 | 7.4 ms | 352.2 ms |
| Coding agent | unavailable | — | — | — | — | — | — |

## Per-goal results

| Goal | Method | Verified | Tests passed | Visible | Holdout | Adversarial | Classification | Search / generation | Total |
|---|---|---:|---:|---:|---:|---:|---|---:|---:|
| Battery peak-shaving | MORI | yes | 11/11 | 3/3 | 4/4 | 4/4 | latent | 13.1 ms | 1.92 s |
| Battery peak-shaving | Manual composition | yes | 11/11 | 3/3 | 4/4 | 4/4 | verified | 0.0 ms | 888.6 ms |
| Battery peak-shaving | Surface graph search | no | 0/11 | 0/3 | 0/4 | 0/4 | rejected | 6.8 ms | 98.8 ms |
| Battery peak-shaving | LLM tool selection | — | unavailable | — | — | — | unavailable | — | — |
| Battery peak-shaving | Workflow orchestration | no | 0/11 | 0/3 | 0/4 | 0/4 | rejected | 7.7 ms | 7.7 ms |
| Battery peak-shaving | Coding agent | — | unavailable | — | — | — | unavailable | — | — |
| Feature panel under budget | MORI | yes | 10/10 | 3/3 | 4/4 | 3/3 | latent | 4.4 ms | 189.5 ms |
| Feature panel under budget | Manual composition | yes | 10/10 | 3/3 | 4/4 | 3/3 | verified | 0.0 ms | 82.7 ms |
| Feature panel under budget | Surface graph search | no | 0/10 | 0/3 | 0/4 | 0/3 | rejected | 1.8 ms | 80.0 ms |
| Feature panel under budget | LLM tool selection | — | unavailable | — | — | — | unavailable | — | — |
| Feature panel under budget | Workflow orchestration | no | 0/10 | 0/3 | 0/4 | 0/3 | rejected | 4.0 ms | 77.7 ms |
| Feature panel under budget | Coding agent | — | unavailable | — | — | — | unavailable | — | — |
| Sensor coupling diagnosis | MORI | yes | 11/11 | 3/3 | 4/4 | 4/4 | composed | 3.6 ms | 991.5 ms |
| Sensor coupling diagnosis | Manual composition | yes | 11/11 | 3/3 | 4/4 | 4/4 | verified | 0.0 ms | 438.9 ms |
| Sensor coupling diagnosis | Surface graph search | yes | 11/11 | 3/3 | 4/4 | 4/4 | verified | 3.8 ms | 511.9 ms |
| Sensor coupling diagnosis | LLM tool selection | — | unavailable | — | — | — | unavailable | — | — |
| Sensor coupling diagnosis | Workflow orchestration | no | 0/11 | 0/3 | 0/4 | 0/4 | rejected | 4.9 ms | 145.9 ms |
| Sensor coupling diagnosis | Coding agent | — | unavailable | — | — | — | unavailable | — | — |
| Duplicate payment recovery | MORI | yes | 11/11 | 3/3 | 4/4 | 4/4 | composed | 6.6 ms | 270.2 ms |
| Duplicate payment recovery | Manual composition | yes | 11/11 | 3/3 | 4/4 | 4/4 | verified | 0.0 ms | 108.0 ms |
| Duplicate payment recovery | Surface graph search | yes | 11/11 | 3/3 | 4/4 | 4/4 | verified | 7.1 ms | 129.4 ms |
| Duplicate payment recovery | LLM tool selection | — | unavailable | — | — | — | unavailable | — | — |
| Duplicate payment recovery | Workflow orchestration | yes | 11/11 | 3/3 | 4/4 | 4/4 | verified | 12.8 ms | 120.9 ms |
| Duplicate payment recovery | Coding agent | — | unavailable | — | — | — | unavailable | — | — |

## Method boundaries

- **MORI** — Latent-aware typed planner + isolated validation + necessity certificate. Best-first typed search over surface and latent operator contracts, binding candidate DAGs and validating every candidate in a fresh isolated worker; surface-only closure, singleton check, validator mutation audit, fresh-worker replay and leave-one-out ablation produce a necessity certificate. *Boundary:* Uses the declared contracts and latent roles; never sees expected test outputs during planning or execution.
- **Manual composition** — Hand-authored valid plan per goal. A human expert who already knows the answer writes the valid plan by hand for each goal. It is validated on the same cases. Search time is zero because no search happens. *Boundary:* Upper-bound reference that encodes the answer; it is not an automated discovery method and has no certificate.
- **Surface graph search** — MORI planner with latent affordances disabled. The same typed best-first planner restricted to advertised surface contracts. Any plans it finds are executed and validated in the same isolated worker with the same validators. *Boundary:* Cannot use latent roles; for goals whose solution needs one, it can only propose advertised shortcuts.
- **LLM tool selection** — Local Ollama qwen3.5:4b selects an operator sequence from the full catalogue. A local Ollama model (qwen3.5:4b by default) receives the goal types and the full 55-operator catalogue (including latent roles) and returns a JSON operator sequence in three attempts. Each sequence is wired into a plan by a deterministic typed binder, then validated on all cases. *Boundary:* Small local model, not a frontier model. It only selects operator keys; a separate deterministic binder handles wiring and the same validators judge the result.
- **Workflow orchestration** — Greedy keyword/type chaining of advertised tools. Scores advertised tools (latent roles hidden) by text overlap with the goal request and type overlap with the required outputs, greedily chains type-compatible tools, binds the chain into a plan and validates it. *Boundary:* Semantic tool matching with greedy type chaining; no backtracking, no latent roles, no proof search.
- **Coding agent** — Local Ollama qwen3.5:4b writes a standalone solve(inputs) function. A local Ollama model receives a precise input/output specification per goal and writes standalone Python (`solve(inputs) -> dict`) in up to two attempts (up to 2400 generated tokens each, stopping early if an attempt verifies). Each attempt runs in a restricted subprocess (network disabled, writes denied, CPU and wall-clock limits) and is judged with the same goal validators on all cases. *Boundary:* Small local model asked to re-implement the algorithm from a specification, not to compose the library. Single-shot code generation with no REPL or test feedback; not a full agentic IDE. Generated code runs only inside the restricted baseline worker, never in MORI's engine.

## Provenance & caveats

- Local LLM baseline: Ollama at `http://127.0.0.1:11434`, model `qwen3.5:4b`, num_ctx 4096. Available at run time: False. This is a small local model, not a frontier model, so LLM numbers should not be read as state-of-the-art LLM tool-selection performance.
- `manual_predefined` is an upper-bound reference that encodes the answer; search time is zero by definition. It is not an automated method.
- Every plan produced by a plan-based baseline is executed and validated with the same isolated worker and the same validators used for MORI. The coding agent's Python code runs in a separate restricted worker and is judged by the same validators.
- MORI's certificate and necessity claims are relative to the declared 53-component library and the four goal contracts; they are not claims of world-first novelty or general natural-language understanding.
- Hidden test expectations are never shown to any method, planner, executor or model prompt.

## Reproduction

```bash
uv run mori benchmark
# skip the local LLM baselines (reported as skipped, not as failures):
uv run mori benchmark --skip-llm
```
