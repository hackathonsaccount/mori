# MORI

**Discover what becomes possible.**

MORI is a capability-discovery instrument. It is given a typed library of ordinary computational components, each with an advertised contract and (for two of them) a latent role the same implementation can honestly serve. For a formal goal, MORI searches the typed space, synthesises a declarative dataflow, validates it in an isolated worker against visible, held-out and adversarial cases, attacks its own proof, and issues a **necessity certificate** — or reports **no viable capability discovered**.

The demo film is at [`film/MORI-demo.mp4`](film/MORI-demo.mp4) (2:52, 1080p, narrated; captions in [`film/MORI-demo.srt`](film/MORI-demo.srt)).

---

## What is real here

- **53 components, 55 operators, 2 latent roles.** 53 advertised surface contracts plus two off-label uses: `compile_objective_lattice → viterbi_decode#layered_argmin_path` and `selection_problem_builder → knapsack_cargo_planner#additive_budget_selection`.
- **Four formal goals**, each with 10–11 deterministic visible / holdout / adversarial test cases (43 cases total) and an independent oracle or validator that never imports the plan's own code.
- **An adversarial proof lab.** Singleton closure, advertised-only closure, leave-one-out ablation of every component, fresh-worker hash reproducibility, and a mutation audit of the validator itself.
- **Three honest outcomes.** `latent` (a certified emergent capability that needs a latent role), `composed` (advertised contracts suffice; no latent claim), and `no_viable_capability` (every candidate rejected with concrete counterexamples).
- **A measured benchmark.** MORI and available baselines run on the same 43 cases and are judged by the same validators. Unavailable baselines are recorded as unavailable, never estimated.
- **A working product.** FastAPI backend + React frontend: one-box discovery launch, optional guided tour, Beginner/Researcher modes, live stages, requirement map, interactive capability landscape, candidate science, evidence ledger with JSON/Markdown/HTML/bundle exports, replay, Reproduce, counterfactual laboratory (prediction separated from real fresh re-runs), Discovery DNA, Lineage, Discovery Atlas with notes and compare, hypothesis-only Unexpected Connections, Failed Discovery Archive, Challenges, capability map, benchmark report and method page. See [`docs/STUDIO.md`](docs/STUDIO.md).
- **A deterministic demo film.** Every number on screen is read from captured API payloads and `benchmark/results/latest.json`; the stage is code (`film/js/`) rendered frame-by-frame at 1920×1080 / 30 fps.

## Quick start

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run mori serve --port 8000
# open http://127.0.0.1:8000
```

The built frontend is in `frontend/dist` and is served by FastAPI. To rebuild it:

```bash
cd frontend && npm install && npm run build
```

Run the tests (64 passing):

```bash
uv run pytest -q
```

### CLI

```bash
uv run mori catalog                                   # list the 53 components / 55 operators
uv run mori discover --goal energy                    # discovery + proof run, printed summary
uv run mori discover --prompt "cut my factory's power bill" --json
uv run mori discover --goal energy --exclude viterbi_decode   # counterfactual: no viable capability
uv run mori benchmark --skip-llm                      # deterministic 4-method benchmark
```

API endpoints: `/api/health`, `/api/goals`, `/api/goals/{id}`, `POST /api/match`, `/api/catalog`, `/api/components/{id}`, `POST /api/discover`, `GET /api/discover/stream` (SSE), `/api/runs`, `/api/runs/{id}`, `/api/runs/{id}/interpretation|dna|replay|lineage|bundle`, `/api/runs/{id}/certificate?format=json|markdown|html`, `POST /api/runs/{id}/reproduce`, `GET|PUT /api/runs/{id}/annotation`, `/api/atlas`, `/api/archive/failed`, `/api/connections`, `/api/challenges`, `POST /api/counterfactual/predict|compare`, `POST /api/counterfactual`, `/api/benchmark`, `/api/benchmark/report`, `/api/benchmark/raw`, `/api/method`. Full descriptions are in [`docs/STUDIO.md`](docs/STUDIO.md) and [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## How it works

```
request
  → decompose    match to a formal goal contract, or refuse
  → search       best-first typed search over surface + latent operators
  → synthesise   bind a declarative DAG (no generated Python)
  → execute      run in a fresh sandboxed worker; validate with independent oracles
  → adversarial  singleton check · surface closure · ablation · fresh-worker replay · validator audit
  → certify      issue a necessity certificate with a classification: latent | composed | no_viable_capability
```

Key design points:

- **The planner never executes components and never looks at test data.** It reasons over types, qualities, latent roles and cost priors. Correctness claims are deferred to the proof lab.
- **The validator is independent of the engine.** Goal validators parse raw scenarios and check outputs against independent oracles (MILP for energy, brute-force enumeration for features, reference statistics for sensors, policy replay for audit).
- **The executor runs declarative JSON plans**, not generated code: network sockets disabled, writes denied, CPU/file-size limits, minimal environment, wall-clock timeout, fresh subprocess per batch.
- **Novelty is scoped.** A capability is certified *emergent relative to the declared library* — not claimed to be world-first. If advertised contracts already suffice, MORI classifies the goal `composed`, not `latent`.

## Four goals

| Goal | Suites (V/H/A) | MORI classification | Verified plan | Evidence |
|---|---|---|---|---|
| Battery peak-shaving — keep a factory under its 46 kW grid cap and cut its power bill with a 40 kWh battery | 3/4/4 = 11 | **latent** | 12 nodes (11 distinct components; `viterbi_decode#layered_argmin_path` at `n8`) | 11/11 cases; 0/55 singleton plans; surface-only 0/11; 11/11 components essential; 15/15 mutants rejected, 3/3 controls accepted; fresh-worker hashes identical; greedy candidate 10 nodes 0/11 (terminal SoC 16.274 vs 20.0 kWh) |
| Feature panel under budget — spend a $60 data budget on the highest-information feature set | 3/4/3 = 10 | **latent** | 7 nodes (`knapsack_cargo_planner#additive_budget_selection` at `n4`) | 10/10 cases; greedy candidate 0/10 (gain 143 vs optimum 149 on visible-1); 7/7 essential; 15/15 mutants, 3/3 controls |
| Sensor coupling diagnosis — are two noisy channels truly coupled, and by how many samples? | 3/4/4 = 11 | **composed** | 7 nodes, advertised contracts only | 11/11; 7/7 essential; 13/13 mutants, 3/3 controls; surface-only plan also verified |
| Duplicate payment recovery — find duplicate vendor payments and total recoverable amount | 3/4/4 = 11 | **composed** | 8 nodes, advertised contracts only | 11/11; 8/8 essential; 15/15 mutants, 3/3 controls; surface-only plan also verified |

Counterfactual (real pipeline re-run with `viterbi_decode` excluded): one candidate proposed, 0/11 cases pass, classification `no_viable_capability`, certificate not issued. The same holds for features when `knapsack_cargo_planner` is excluded (1 candidate, 0/10).

## Benchmark (2026-12-16 capture)

43 cases, same validators for every method. Full protocol and boundaries in [`docs/BENCHMARK.md`](docs/BENCHMARK.md); machine-readable results in [`benchmark/results/latest.json`](benchmark/results/latest.json); raw logs under `benchmark/results/raw/20261216T131748Z/`.

| Method | Goals verified | Tests passed | Certified (latent/composed) | Avg. search | Notes |
|---|---:|---:|---:|---:|---|
| **MORI** | **4/4** | **43/43** | 4 (2 / 2) | 6.9 ms | necessity certificates; 58/58 mutants rejected |
| Manual composition | 4/4 | 43/43 | — | 0 ms | upper-bound reference written by an expert; not automated discovery |
| Surface graph search | 2/4 | 22/43 | — | 4.9 ms | MORI planner with latent roles hidden; energy/features rejected |
| Workflow orchestration | 1/4 | 11/43 | — | 7.4 ms | greedy keyword/type chaining; audit only |
| LLM tool selection | unavailable | — | — | — | local Ollama (`qwen3.5:4b`) runtime not present; never estimated |
| Coding agent | unavailable | — | — | — | same; generated code runs only in a restricted baseline worker |

MORI's search is fast (milliseconds); its total wall time is dominated by running validation and the adversarial proof lab. The manual baseline is an upper bound, not an automated method: it encodes the answer by hand and has no certificate.

## MORI 2.0 extended benchmark (2026-12-19 capture)

The MORI 2.0 extended deterministic suite covers **48 goals, 500 cases and 8 domains**. In the recorded capture MORI verified 48/48 goals and passed 500/500 cases; 18/48 goals have certificates whose declared checks all pass (4 latent, 14 composed), while 30 are verified but not fully certified (28 single-operator composed goals and 2 `verified_uncertified` latent-role goals). LLM tool-selection and coding-agent baselines were unavailable in this environment and are reported as unavailable, never estimated.

Full protocol, per-domain results, certification nuance and honest limitations are in [`docs/BENCHMARK_METHODOLOGY.md`](docs/BENCHMARK_METHODOLOGY.md), [`docs/FINAL_EVALUATION.md`](docs/FINAL_EVALUATION.md) and [`docs/MORI_2_LIMITATIONS.md`](docs/MORI_2_LIMITATIONS.md). The machine-readable capture is [`benchmark/results/mori2_full/latest.json`](benchmark/results/mori2_full/latest.json).

## Repository layout

```
mori/                 discovery engine, goals, proof lab, pipeline, API, CLI, benchmark
  core.py             types, ports, qualities, components, latent roles, registry
  planner.py          best-first typed planner with dominance pruning
  executor.py         parent-side sandbox client   sandbox_worker.py  isolated worker
  adversary.py        proof lab + necessity certificate
  components/         53 components in 7 modules
  goals/              four formal goals + independent oracles + deterministic test suites
  benchmark/          runner + 5 baseline implementations
  api.py cli.py pipeline.py storage.py catalog.py
frontend/             React 19 + Vite + TypeScript product UI (source + built dist)
tests/                64 tests across core, planner, components, goals, executor, proof, API, studio
benchmark/results/    latest.json, REPORT.md, raw logs
film/                 demo film: script, timeline, canvas scenes, audio mix, renderer, MP4/SRT
docs/                 research, architecture, studio, benchmark, demo script, limitations, submission
```

## Reproducing the film

The film is fully scripted and reproducible from the repository:

```bash
# 1. capture real payloads and real app screenshots (server running on :8000)
uv run mori serve --port 8000 &
uv run python film/collect_data.py
uv run --with playwright python film/capture_app.py
# 2. narration (edge-tts), timeline, audio bed
uv run --with edge-tts --with imageio-ffmpeg python film/tts.py
uv run python film/build_timeline.py
uv run --with numpy python film/mix_audio.py
# 3. render 5169 frames @ 30 fps and mux
uv run --with playwright --with imageio-ffmpeg python film/render.py
uv run python film/make_srt.py
```

See [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) for the scene-by-scene script, timings and data provenance.

## Honest boundaries

- Novelty and necessity are **relative to the declared 53-component library** and the four goal contracts.
- Natural-language entry is a deterministic matcher over four goal contracts; unsupported requests are refused with suggestions. It is not open-ended language understanding.
- LLM and coding-agent baselines are **unavailable** in the recorded benchmark because no local Ollama runtime was present at capture time; they are reported as unavailable, never estimated.
- The sandbox is designed for trusted registered operators and declarative plan DAGs. The coding-agent baseline's generated Python runs in a separate restricted worker, never in MORI's engine.
- Goal interpretation is deterministic, rule-based and non-certifying. Unexpected Connections are **hypotheses only**; Lineage is structural overlap, not causal ancestry; counterfactual predictions are labelled predictions until a fresh experiment is run; certificates are necessity evidence relative to the declared library and tested cases, not independent scientific certification.
- The film is code-rendered motion graphics with synthetic voiceover (`edge-tts`, `en-US-AndrewNeural`); the ambient music bed is original and synthesised with numpy.

See [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) for the full list and [`docs/RESEARCH.md`](docs/RESEARCH.md) for positioning and references.

## Docs

- [`docs/RESEARCH.md`](docs/RESEARCH.md) — landscape, gap, operational definition, references
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — engine, goals, proof lab, API, frontend, film pipeline
- [`docs/STUDIO.md`](docs/STUDIO.md) — Discovery Studio features, layer separation, API additions and boundaries
- [`docs/BENCHMARK.md`](docs/BENCHMARK.md) — protocol, baselines, results, caveats
- [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) — film narration, timings, data provenance, production commands
- [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) — what MORI does not claim or do
- [`docs/SUBMISSION.md`](docs/SUBMISSION.md) — deliverables, claim audit, checklist
