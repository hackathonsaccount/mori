# Submission package

**Project:** MORI — *Discover what becomes possible.*
**Track:** Capability Discovery and Synthesis from existing computational components.
**One line:** MORI searches a typed library of ordinary components, re-binds latent affordances, synthesises executable dataflows, and certifies emergent capabilities — or honestly reports that no viable capability was discovered.

## Deliverables

| Deliverable | Location | Status |
|---|---|---|
| Working product (backend API + built frontend) | `mori/`, `frontend/`, `frontend/dist/` | complete; 64 tests passing; browser-QA'd desktop/tablet/mobile |
| Discovery Studio + signature features | `mori/reasoning.py`, `studio_core.py`, `studio_exports.py`, `studio_library.py`, `studio.py`, `frontend/src/components/studio/` | interpretation, requirement map, landscape, candidate science, DNA, replay, lineage, counterfactual lab, reproduce, certificate exports, atlas, connections (hypotheses), failed archive, challenges |
| Discovery engine + proof lab | `mori/planner.py`, `executor.py`, `sandbox_worker.py`, `adversary.py`, `pipeline.py`, `goals/`, `components/` | complete |
| Component library | `mori/components/` (+ `mori/algorithms.py`) | 53 components, 55 operators, 2 latent roles |
| Goal contracts & hidden suites | `mori/goals/` | 4 goals, 43 cases (visible / holdout / adversarial), independent oracles |
| Benchmark harness + recorded results | `mori/benchmark/`, `benchmark/results/latest.json`, `REPORT.md`, `raw/20261216T131748Z/` | recorded 2026-12-16; 4 deterministic methods run, 2 LLM-based methods honestly recorded unavailable |
| Demo film + captions | `film/MORI-demo.mp4`, `film/MORI-demo.srt` | **2:52.30**, 1920×1080, 30 fps, H.264/AAC, narrated + captioned |
| Film source (reproducible) | `film/` (script, timeline, canvas scenes, audio mix, renderer) | complete |
| Documentation | `README.md`, `docs/` (7 documents) | complete |
| Submission archive | `MORI-project.zip` | refreshed from final tree |

## How to run / verify in 5 minutes

```bash
# tests
uv run pytest -q                              # 64 passed
# product
uv run mori serve --port 8000                 # open http://127.0.0.1:8000
# CLI demo (latent vs counterfactual)
uv run mori discover --goal energy
uv run mori discover --goal energy --exclude viterbi_decode
# benchmark (deterministic four methods; LLM rows unavailable if no Ollama)
uv run mori benchmark --skip-llm
# watch the film
open film/MORI-demo.mp4
```

In the product: `#/discover` starts from one box or a goal card and streams a real run; `#/run/:id` is the Discovery Studio (overview with requirement map and landscape, candidate science, experiments, evidence ledger with JSON/Markdown/HTML/bundle exports, replay, DNA, Counterfactual Laboratory, lineage); `#/atlas` searches, annotates and compares recorded runs; `#/connections` shows hypothesis-only contract overlaps; `#/challenges` computes progress from stored runs; `#/map` inspects the component library and `viterbi_decode`'s latent role; `#/benchmark` is the scoreboard; `#/method` is the definition and references. Unsupported prompts are refused with suggestions. Onboarding is optional and skippable; Beginner/Researcher modes share the same engine and preserve work.

## Recorded evidence (capture 2026-12-16)

### Engine / goals

- 53 components · 55 operators · 2 latent roles (`viterbi_decode#layered_argmin_path`, `knapsack_cargo_planner#additive_budget_selection`).
- Energy: latent; 12-node verified plan; 11/11; 7/7 certificate checks; 11/11 essential; 15/15 mutants rejected, 3/3 clean controls; fresh-worker PIDs 1777/1778 with 11 identical hashes; rejected greedy candidate 0/11 (visible-1 terminal SoC 16.274 vs 20.0 kWh); surface-only 0/11.
- Features: latent; 7-node verified plan; 10/10; 7/7 essential; 15/15 mutants, 3/3 controls; rejected greedy candidate 0/10 (visible-1 gain 143 vs optimum 149, budget $55; exact panel $53).
- Sensors: composed; 7-node advertised-only plan; 11/11; 7/7 essential; 13/13 mutants, 3/3 controls.
- Audit: composed; 8-node advertised-only plan; 11/11; 8/8 essential; 15/15 mutants, 3/3 controls.
- Counterfactuals: excluding `viterbi_decode` (energy) → 1 candidate, 0/11, `no_viable_capability`, certificate not issued; excluding `knapsack_cargo_planner` (features) → 1 candidate, 0/10, `no_viable_capability`.

### Benchmark (`benchmark/results/latest.json`, sha256 `92791f52…d536b4`)

| Method | Goals verified | Tests passed | Certified (latent/composed) |
|---|---:|---:|---:|
| MORI | 4/4 | 43/43 | 4 (2 / 2) |
| Manual composition (upper-bound reference, not discovery) | 4/4 | 43/43 | — |
| Surface graph search (latent roles hidden) | 2/4 | 22/43 | — |
| Workflow orchestration (greedy keyword/type chaining) | 1/4 | 11/43 | — |
| LLM tool selection (`qwen3.5:4b` via Ollama) | unavailable | — | — |
| Coding agent (`qwen3.5:4b` via Ollama) | unavailable | — | — |

Runner wall clock 7.22 s. LLM and coding-agent baselines are recorded as unavailable because no local Ollama runtime was reachable at capture time; they are never estimated. 58/58 validator mutants rejected and 12/12 clean controls accepted across the four MORI goal audits. Zero visible-only successes and zero false-positive declarations for MORI.

### Product QA

- `uv run pytest -q`: 64 passed (including studio API contracts in `tests/test_studio.py`).
- Browser QA in Chromium: landing preview/refusal, SSE discovery launch, all studio tabs, certificate exports (JSON/Markdown/HTML/bundle), annotation persistence, replay controls, reproduce (identical outcome, 5 checks), counterfactual prediction + real fresh run + comparison + open new run, Discovery Atlas search/star/note/compare, Connections expand/filter, Challenges hint/route/launch, Capability Map, Benchmark, Method, onboarding full flow + Escape + focus trap, mode switch preserving draft, pinned goals across reload, keyboard `/` shortcut, reduced motion, responsive widths 390/768/1024/1440 with no horizontal overflow and zero console/page errors.

### Demo film

- `film/MORI-demo.mp4` — 2:52.30, 1920×1080, 30 fps, H.264 High yuv420p bt709 + AAC 192 kb/s stereo 48 kHz, faststart, ~75 MB, sha256 `a81714f4…4811c63`.
- `film/MORI-demo.srt` — 50 cues, monotonic, derived from narration word boundaries.
- 8 scenes: The Question · The Gap · The Method · The Demo (energy) · Necessity · Four Goals · The Benchmark · The Close.
- Voice: `edge-tts` `en-US-AndrewNeural` (+5%), 156.0 s of narration. Music: original numpy-synthesised ambient bed, ducked under narration.
- All on-screen figures traced to captured API payloads (`film/assets/data/all.json`) and `benchmark/results/latest.json`; see [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) for the provenance table and claim audit.

## Claim audit (what we say, and what backs it)

| Claim | Evidence | Scope / honesty |
|---|---|---|
| "MORI discovers capabilities that emerge only when components are re-bound to latent roles." | Energy and features verified plans use latent roles; surface-only closure rejects all advertised-only plans (0/11 energy; greedy suboptimal features 0/10); counterfactual removal yields `no_viable_capability`. | Relative to the declared 53-component library, four goals, 43 deterministic cases. Latent roles are declared, not inferred. |
| "Every part is essential." | Leave-one-out ablation of all 11 energy components (and 7 features, 7 sensors, 8 audit) leaves no verified plan. | Within planner bounds and declared library. |
| "A fresh worker reproduces identical hashes." | Re-run in a second fresh subprocess: 11/11 identical canonical hashes for energy; 4/4 benchmark goals reproducible. | Hash equality on the recorded deterministic cases. |
| "The validator catches corruptions." | Mutation audit: 15/15 energy, 15/15 features, 13/13 sensors, 15/15 audit mutants rejected; 3/3 clean controls accepted per goal (12/12 total). | Fixed mutant sets, not exhaustive verification. |
| "MORI certifies all four goals: two latent, two composed." | `certificate` on all four runs; 7/7 checks for the two latent goals, 6/6 for composed (no advertised-only check); benchmark aggregate 4 certified (2/2). | Composed goals explicitly disclaim latent necessity. |
| "Surface-only graph search verifies 2/4; workflow orchestration 1/4; manual upper bound 4/4." | Benchmark rows/aggregates from real runs. | Manual is hand-authored reference, not automated discovery. |
| "Language-model and coding-agent baselines are unavailable; never estimated." | `environment.ollama.available=false`, connection refused; rows marked unavailable with zeros/nulls and explicit note. | Small local model target; absence of runtime is a limitation of this capture, not a result about those methods. |
| "Runs locally and deterministically; no paid services or API keys." | Engine/pipeline/proof lab run offline via `uv`; validation in local subprocess; no network/LLM calls in MORI. | Film production used free `edge-tts` for narration at build time; finished film/MORI runtime needs no network. |
| "No viable capability discovered when a needed component is removed." | Real counterfactual re-runs of the full pipeline, 1 candidate each rejected 0/11 and 0/10, certificate not issued. | Search is bounded; not a proof no plan exists outside the bound. |
| "Interpretation is deterministic and never certifies." | `mori/reasoning.py` rule-based templates explicitly marked non-certifying; all verification remains in search/execution/proof lab. | Template decomposition over four contracts, not open-ended understanding. |
| "Unexpected Connections are hypotheses only." | `/api/connections` compares static declared contracts (types, preconditions, guarantees, roles) and labels pairs HYPOTHESIS ONLY with no evidence level. | Untested proposals; not capabilities or evidence. |
| "Counterfactual predictions are separated from real re-runs." | `POST /api/counterfactual/predict` returns a prediction from recorded evidence; `POST /api/counterfactual` executes a fresh run with new id and comparison. | Predictions can be wrong for the fresh search; only fresh runs are evidence. |
| "Certificates are necessity evidence, not independent scientific certification." | Exported JSON/Markdown/HTML and bundles package recorded case evidence, proof-lab checks and scope note. | Relative to the declared 53-component library and tested cases. |

## Packaging

`MORI-project.zip` is built from the final tree (`git archive --format=zip --prefix=MORI/ -o MORI-project.zip HEAD`) with sources, tests, built frontend, benchmark results (latest + report + latest raw logs), film source + final MP4/SRT + captured data/fonts, docs and README. Excluded from the archive: `.venv/`, `node_modules/`, caches, QA/preview/render intermediates, narration WAV/MP3 working files, SQLite runtime store and WAL/SHM files, and `.DS_Store`.

## Credits and licenses

- **MORI code:** original, written for this project (Python engine, FastAPI API, React/Vite frontend, canvas film stage, benchmark harness).
- **Python dependencies:** FastAPI, Uvicorn, NumPy, SciPy, HTTPX; dev: pytest, pytest-asyncio; film tooling: Playwright, Pillow, imageio-ffmpeg, edge-tts. Each under its own license (MIT/BSD/Apache-style; SciPy BSD-3; NumPy BSD-3; Playwright Apache-2.0; imageio-ffmpeg packs FFmpeg under its build's LGPL/GPL terms).
- **Frontend:** React 19 (MIT), Vite 6 (MIT), TypeScript (Apache-2.0), lucide-react (ISC), Fontsource variable fonts: Fraunces, Instrument Sans, JetBrains Mono (SIL Open Font License 1.1), bundled locally in `film/assets/fonts/` for the film.
- **Voice:** synthetic via Microsoft Edge TTS voice `en-US-AndrewNeural` (production-only asset; no human voice recording).
- **Music:** original ambient bed synthesised in `film/mix_audio.py` (numpy); no samples or third-party recordings.
- **Data:** all test scenarios, ledgers, load profiles, sensor series and feature catalogs are deterministic synthetic data generated by `mori/goals/*`; no real-world personal or proprietary data.
- **References:** cited in [`RESEARCH.md`](RESEARCH.md) and `/api/method`; no code or text copied from them.

## Final status checklist

- [x] Working local product (`uv run mori serve`) with built frontend and persistent run history
- [x] 64/64 tests passing (`uv run pytest -q`)
- [x] Four goals verified by independent oracles; no fabricated or staged outputs
- [x] Deterministic, reproducible proof pipeline; certificate earned from real checks
- [x] Discovery Studio: interpretation/requirement map/landscape, candidate science, DNA, replay, reproducibility, exports, atlas, connections (hypotheses), failed archive, challenges, lineage, counterfactual lab
- [x] Counterfactual refusal path demonstrated (`no_viable_capability`) and fresh-run comparison UI verified
- [x] Benchmark recorded with honest unavailable rows; raw logs and report archived
- [x] 2:52 narrated, captioned, 1080p demo film rendered and QA'd
- [x] README + seven docs (`RESEARCH`, `ARCHITECTURE`, `STUDIO`, `BENCHMARK`, `DEMO_SCRIPT`, `LIMITATIONS`, `SUBMISSION`)
- [x] `.gitignore` updated to exclude derived/cache/runtime artifacts
- [x] `MORI-project.zip` refreshed
