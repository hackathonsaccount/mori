# Demo film script and production notes

**Final film:** `film/MORI-demo.mp4` — **2:52.30** (172.276 s), 1920×1080, 30 fps, H.264 High / yuv420p / bt709, AAC 192 kb/s 48 kHz stereo, faststart, ~75 MB.
**Captions:** `film/MORI-demo.srt` — 50 cues generated from the real narration word boundaries.
**Voice:** synthetic narration via `edge-tts`, voice `en-US-AndrewNeural`, rate `+5%`; 8 segments, 156.0 s of speech.
**Music:** original ambient bed synthesised in numpy (D-major pads, sparse felt-piano motif, air), ducked under narration (`music_gain 0.30`, `narration_gain 0.94`).
**Canvas:** every frame is drawn by code (`film/stage.html` + `film/js/*.js`) and captured frame-by-frame; no stock footage, no screen-recording drift.

The film is a motion-graphics essay in eight chapters. It shows no invented data: all numbers, sequences, hashes, PIDs and benchmark cells come from real API payloads captured in `film/assets/data/all.json` (from the running MORI server) and `benchmark/results/latest.json`. Real app screenshots from Playwright live in `film/assets/shots/`; some appear in the product sections of the film as supporting imagery, while the main evidence is drawn live from payloads.

## Timing map

Times in seconds; VO start is scene start + 0.55 s. `timeline.json` is the single clock used by the renderer and the audio mixer.

| # | Scene id | Label | Start | End | Duration | VO | VO starts | VO ends |
|---|---|---|---:|---:|---:|---|---:|---:|
| 1 | `hook` | 01 — THE QUESTION | 0.00 | 10.11 | 10.11 | `s1_hook` | 0.55 | 9.26 |
| 2 | `gap` | 02 — THE GAP | 10.11 | 26.68 | 16.57 | `s2_gap` | 10.66 | 25.83 |
| 3 | `mechanism` | 03 — THE METHOD | 26.68 | 50.06 | 23.38 | `s3_mechanism` | 27.23 | 49.21 |
| 4 | `energy` | 04 — THE DEMO | 50.06 | 81.10 | 31.04 | `s4_energy` | 50.61 | 80.25 |
| 5 | `proof` | 05 — NECESSITY | 81.10 | 105.47 | 24.37 | `s5_proof` | 81.65 | 104.62 |
| 6 | `fourgoals` | 06 — FOUR GOALS | 105.47 | 122.06 | 16.59 | `s6_four_goals` | 106.02 | 121.21 |
| 7 | `benchmark` | 07 — THE BENCHMARK | 122.06 | 154.67 | 32.60 | `s7_benchmark` | 122.61 | 153.12 |
| 8 | `close` | 08 — THE CLOSE | 154.67 | 172.28 | 17.61 | `s8_close` | 155.22 | 167.03 |

Scene-to-scene transitions fade to warm ivory over the persistent chrome (MORI wordmark, tagline, chapter label, progress hairline, timestamp).

## Narration script (final)

**01 — THE QUESTION** (`s1_hook`)
> Every tool you own is advertised to do one thing. MORI asks a harder question: what becomes possible when those tools work together, and can it be proven?

**02 — THE GAP** (`s2_gap`)
> Tool-using systems are good at checking whether a workflow runs. They rarely check whether the outcome was impossible for any single tool, or for the advertised contracts alone. That is the line between composition and a genuinely new capability. And it is almost never certified.

**03 — THE METHOD** (`s3_mechanism`)
> MORI is a capability discovery engine. It models fifty-three typed components: every advertised contract, plus any latent role the same algorithm can honestly serve. It searches that space, synthesizes a plan, tests it in an isolated worker against visible, held-out, and adversarial cases, then attacks its own proof. What survives earns a necessity certificate.

**04 — THE DEMO** (`s4_energy`)
> Here is the challenge. Keep a factory under a forty-six kilowatt grid cap, and cut its power bill with a forty kilowatt-hour battery. Nothing in the library advertises battery scheduling. MORI searches the typed space in milliseconds. Its first candidate, a greedy controller, fails every one of eleven cases: the battery ends at sixteen kilowatt-hours instead of twenty. Its second candidate routes through the Viterbi decoder's latent role, a layered min-cost path solver. Twelve operators, and all eleven tests pass.

**05 — NECESSITY** (`s5_proof`)
> The certificate is earned, not asserted. No single component solves the goal. No advertised-only plan survives. Every one of the eleven components is essential. A fresh worker reproduces identical hashes, and the validator catches fifteen out of fifteen corrupted outputs. Remove the Viterbi decoder, and MORI re-runs the pipeline and reports the truth: no viable capability discovered.

**06 — FOUR GOALS** (`s6_fourgoals`)
> The same engine finds a second latent capability: exact feature selection through a cargo planner's knapsack solver. And when a capability follows directly from advertised contracts, like sensor coupling or duplicate-payment audits, MORI calls it composed, not latent.

**07 — THE BENCHMARK** (`s7_benchmark`)
> Then we measure it. Four goals, forty-three hidden test cases, six methods, all judged by the same independent validators. MORI certifies all four: two latent, two composed. Surface-only graph search certifies two. Workflow orchestration, one. Manual composition also matches four out of four, as it should. It is an upper bound written by an expert who already knows the plan. Language-model and coding-agent baselines are recorded as unavailable when no local model runtime was present. Never estimated.

**08 — THE CLOSE** (`s8_close`)
> Everything runs locally and deterministically. Every claim reproduces in a fresh worker. Every result is allowed to be no. MORI doesn't tell you what its components are for. It discovers what becomes possible.

## Scene-by-scene visuals and on-screen data

### 01 — The question (0.00–10.11)
Ivory paper field with soft lavender/sage washes and hairline geometry. Title types in two beats: "Every tool you own is advertised to do one thing." then "What becomes possible?" with italic emphasis, followed by "when they work together?" and "and can it be proven?" Three faint example component cards (`Viterbi Decoder`, `CSV Parser`, `Cargo Load Planner`) introduce ordinary utilities. Closing micro-strip: "latent affordances · surface contracts · proof".

Data: catalog names/summaries from `/api/catalog`. No performance numbers.

### 02 — The gap (10.11–26.68)
Headline: "Checking that it runs is the easy part." Five cards lay out the conditions (1 It runs / 2 No single tool could / 3 No advertised-only plan / 4 Every part is essential / 5 Reproducible & tested) with small state glyphs that animate in. A pill reads "5 conditions · 1 usually checked". The bottom two-liner contrasts "Does the workflow run?" (with check) against "Was the outcome out of reach for every single tool — and for every advertised-only combination?" (italic lavender), ending "— almost never certified."

Data: the five conditions are MORI's own definition (`/api/method`); "1 usually checked" is the argument of the scene, not a benchmark measurement (it is framed as a claim about common practice).

### 03 — The method (26.68–50.06)
Headline: "Every component reads two ways." Top-right counters tick to **53 components · 55 operators · 2 latent roles**. Two large cards (lavender back, cream front) introduce the surface contract of `Viterbi Decoder` and the latent role `viterbi_decode#layered_argmin_path` ("Solve any finite-horizon additive-cost decision problem whose states and transitions form a layered acyclic graph"), then flip/augment to show `Cargo Load Planner` → `knapsack_cargo_planner#additive_budget_selection`. Below, the six-stage pipeline strip lights in sequence: Decompose, Search, Synthesise, Execute & validate, Adversarial proof, Certify. Footer legend: "fresh subprocess · no network · no writes · ≤64 nodes · hold-out · adversarial" and a "necessity certificate" pill.

Data: all text from `/api/catalog` component details and `/api/method`.

### 04 — The demo: battery peak-shaving (50.06–81.10)
Headline: "Keep a factory under its 46 kW grid cap, and cut its power bill with a 40 kWh battery." Beat 1 (50.6–61): goal card shows inputs (`load` CSV, `tariff` CSV, `battery` JSON, `policy` JSON) → outputs (`Schedule<Battery>`, `ScheduleCertificate<Battery>`), plus stat tiles **4 inputs · 11 test cases · 24 hours** and the note "Nothing advertised does battery scheduling." A wall of the 53 component contracts sweeps in, all dimmed, then a bottom panel reports the real search: **55 operators indexed (53 surface + 2 latent) · 14 relevant (13 surface + 1 latent) · 53 states generated · 48 expanded · 54 pruned · 2 candidates**, plus "470 literal steps explored" and "complete to bound · verified-first".

Beat 2 (61–71): "First candidate: a greedy controller fails every case." Card shows candidate 1's 10-node plan including `greedy_threshold_controller` and the result **0/11** with visible 0/3, holdout 0/4, adversarial 0/4; the first failure counterexample is shown verbatim: terminal SoC **16.274 kWh** below required **20.0 kWh** (visible-1). A gauge plots the SoC shortfall against the required reserve: "required terminal reserve ≥ 20.0 kWh", "short by 3.726 kWh". A one-line strip reads "Candidate 1 · greedy · 0/11 · rejected."

Beat 3 (71–81): "Candidate 2 routes through the Viterbi decoder's hidden role." Shows the 12-node plan chips, highlighting `n8 viterbi_decode#layered_argmin_path` with its contract text and guarantee, **11/11** (3/3, 4/4, 4/4) and a top-right pill "12 operators · uses a latent role". The SoC chart plots the real 24-hour schedule: charge from 20→40 kWh overnight/cheap hours, discharge through the evening peak to meet the 20.0 kWh reserve; footer "meets the reserve exactly · cost $154.10" on visible-1. Certificate banner appears: **Necessity certificate issued · 11/11 cases passed · classified latent · 7/7 checks passed · 11/11 components essential · 15/15 mutants rejected**; subtitle "all seven checks passed · classified latent".

Data: `run_energy` from the captured API run (search stats, candidates, certificate, artifact_preview schedule for visible-1, first failure). Visible-1 peak limit shown as **44.5 kW** limit and **44.5 kW** actual peak (not the 46 kW goal headline — the per-case policy value is shown in data-facing places; the headline uses the goal's public question).

### 05 — Necessity: the certificate (81.10–105.47)
Headline: "The certificate is earned, not asserted." Left: persistent certificate card with seven checks (passes all suites, no singleton solves it, no advertised-only plan survives, every component is essential, reproducible in a fresh worker, validator catches corruptions, sandboxed execution) and the claim line scoped to the declared library. Right: seven beats synchronized to the VO:

1. **Seal** — circular sage seal draws; "Seven independent checks" with note that the certificate is issued only when every check passes.
2. **Singleton** — **0 single-operator plans** bind raw inputs to outputs alone; a 11×5 dot grid (55 operators) has no lit dot.
3. **Surface-only closure** — "One advertised-only plan. Rejected." **0/11** cases passed; shows the real counterexample (terminal SoC 16.274 < 20.0).
4. **Ablation** — **11/11 essential**: list of the 11 components; for each, the pipeline was re-run with that component excluded and no verified plan remained.
5. **Fresh worker** — PID **1777** vs PID **1778**, 11 case hashes side by side, "11/11 identical SHA-256 hashes".
6. **Validator audit** — **15/15** mutants rejected, **3/3** clean controls accepted, grid of the five corruption types across three cases.
7. **Counterfactual** — "Remove the Viterbi decoder." The pipeline strip (Decompose → Search → Synthesise → Execute → Adversarial → Certify) runs again; result **No viable capability discovered**: 1 candidate proposed, 0 verified, 0/11 cases passed, counterexample terminal SoC 16.274 vs 20.0 (candidate-1, 10 operators, visible-1), classification `no_viable_capability`, footer "A clear negative is a result. The excluded operator was necessary for this capability."

Data: `run_energy` certificate/proof/reproducibility/ablation/validator_audit and `cf_energy` counterfactual run.

### 06 — Four goals (105.47–122.06)
Part A (latent features): headline "The same engine finds a second latent capability." Goal card: "Spend a $60 data budget on the feature set with the highest possible information gain." Plan of 7 chips with `n4` highlighted for `knapsack_cargo_planner#additive_budget_selection`; **10/10** cases (visible 3/3, holdout 4/4, adversarial 3/3); callout "n4: Cargo Load Planner as additive budget selector"; bar comparison on visible-1 at $55 budget: exact optimum **149** vs greedy **143** (+6 gap), note "exact selection via the cargo planner's knapsack solver"; certificate strip: **Necessity certificate issued · 10/10 cases passed · 7/7 components essential · 15/15 mutants rejected**; pill "7 operators · uses a latent role".

Part B (composed): headline "Not every capability is latent. Some are simply composed." Two cards:
- **Sensor coupling diagnosis** — 7-operator advertised-only plan; **11/11**; 7/7 essential; validator 13/13 mutants rejected, 3/3 controls accepted; "surface-only planner finds a verified plan — no latent role needed".
- **Duplicate payment recovery** — 8-operator advertised-only plan; **11/11**; 8/8 essential; validator 15/15 mutants rejected, 3/3 controls accepted; same surface-only note.

Bottom: "MORI calls it composed, not latent." with four pills: ENERGY latent · FEATURES latent · SENSORS composed · AUDIT composed.

Data: `run_features`, `run_sensors`, `run_audit` (plans, counts, audit results, greedy rejection details).

### 07 — The benchmark (122.06–154.67)
Part A — protocol (122.1–131.5): Headline "Then we measure it." Four goal cards (11, 10, 11, 11 cases → 43 cases); six method tiles (MORI, Manual composition, Surface graph search, Workflow orchestration, LLM tool selection, Coding agent) with roles; three principle cards: "Same hidden suites", "Same verification rule", "Same independent validators". Runner footer: "1 runner · 7.2 s wall · 6 methods" (actual `runner_wall_s` 7.22) and "ollama 127.0.0.1:11434 unreachable · configured model qwen3.5:4b · recorded as unavailable, never estimated".

Part B — scoreboard (131.5–154.7): Headline "One table. Every method judged the same way." Rows populate in sync with the narration:
- **MORI** — latent 11/11 cases; latent 10/10; composed 11/11; composed 11/11; **4/4** goals verified, 43/43 checks passed, CERTIFIED pill.
- **Manual composition** — 4/4 verified (11/11, 10/10, 11/11, 11/11), upper-bound gold highlight; "hand-authored · upper bound, not discovery"; annotation below: "Manual composition is an upper bound — an expert writes the answer by hand. Not discovery; no certificate. MORI finds the same four plans automatically."
- **Surface graph search** — rejected 0/11 energy; rejected 0/10 features; verified 11/11 sensors; verified 11/11 audit; **2/4**.
- **Workflow orchestration** — not bindable 0/11 energy; rejected 0/10 features; rejected 0/11 sensors; verified 11/11 audit; **1/4**.
- **LLM tool selection** — dashes; UNAVAILABLE; "not run · no local runtime"; subtitle "local qwen3.5:4b · 3 attempts".
- **Coding agent** — dashes; UNAVAILABLE; "not run · no local runtime"; subtitle "local qwen3.5:4b · standalone solve()".

Legend: "✓ verified on all suites · ✗ rejected by validator · — not run (runtime unavailable)". At the narration's "Never estimated." a clay stamp lands bottom-right.

Data: `benchmark/results/latest.json` (aggregate, per-goal rows, failures, methodology, environment).

### 08 — The close (154.67–172.28)
Part A — three proof claims on ivory rules:
- "Everything runs locally and deterministically." — *isolated worker · no network · no file writes · no API keys in the loop*
- "Every claim reproduces in a fresh worker." — *4/4 goals reproduced with identical case hashes in a second fresh subprocess*
- "Every result is allowed to be no." — *2 / 2 counterfactual removals returned an honest "no viable capability discovered"*

Part B — end card: brand mark, **MORI**, tagline "It doesn't tell you what its components are for. It discovers what becomes possible." Stats row: **53 components · 55 operators · 2 latent roles · 4 goal contracts · 4/4 certified**; pill `uv run mori serve`; footline "local · deterministic · certificate-verified · ground truth: independent oracles"; credit "CAPABILITY DISCOVERY & SYNTHESIS · MORI · FIGURES FROM RECORDED RUNS"; film fades out.

## On-screen number provenance and claim audit

| On-screen value | Source | Check |
|---|---|---|
| 53 components, 55 operators, 2 latent roles | `/api/health`, `/api/catalog` stats | exact |
| 4 inputs, 11 test cases, 24 hours (energy) | goal summary + `run_energy.goal` | exact |
| 55 operators indexed (53 surface + 2 latent), 14 relevant (13 surface + 1 latent), 53 states generated, 48 expanded, 54 pruned, 2 candidates, 470 literal steps | `run_energy.search` | exact |
| Candidate 1: 10 nodes, 0/11 (0/3, 0/4, 0/4); first failure terminal SoC 16.274 vs 20.0 (visible-1) | `run_energy.candidates[0]` | exact |
| Candidate 2: 12 nodes, 11/11 (3/3, 4/4, 4/4), latent at n8; visible-1 cost 154.10, terminal 20.0 kWh, 44.5 kW peak/limit | `run_energy.candidates[1]`, `certificate.verified_plan`, `artifact_preview` | exact; cost rounded to 2 dp in overlay |
| 7/7 certificate checks; 0/55 singleton; 0/11 advertised-only; 11/11 essential; 15/15 mutants, 3/3 controls; PIDs 1777/1778; 11 identical hashes | `run_energy.certificate`, `proof`, `reproducibility`, `validator_audit`, `ablation` | exact |
| Counterfactual: 1 candidate proposed, 0 verified, 0/11 cases, terminal 16.274 vs 20.0, `no_viable_capability` | `cf_energy.counterfactual`, `.candidates[0]` | exact |
| Features: 7 operators, latent at n4, 10/10 (3/3, 4/4, 3/3), 7/7 essential, 15/15 mutants, 3/3 controls; visible-1 optimum 149 vs greedy 143, $55 budget | `run_features` | exact; bars show 149 vs 143 |
| Features: "$60 data budget" in the goal card | `goals.features.question` (public prompt); visible-1 test budget is $55 as labelled in the comparison | not conflated: card text and visible-1 label are distinct |
| Sensors: 7 operators, 11/11, 7/7 essential, 13/13 mutants, 3/3 controls | `run_sensors` | exact |
| Audit: 8 operators, 11/11, 8/8 essential, 15/15 mutants, 3/3 controls | `run_audit` | exact |
| Benchmark cells (4/4, 2/4, 1/4, unavailable), per-goal counts, 43 cases, 7.2 s runner wall, qwen3.5:4b / endpoint unreachable | `benchmark/results/latest.json` | exact; manual labelled upper bound; unavailable rows never given scores |
| Close stats 4/4 certified, 4/4 reproduced, 2 counterfactual no_viable, 2 composed | `run_*`, `cf_*`, `benchmark.aggregate` | exact |
| Latent role descriptions ("layered min-cost path solver", etc.) | `/api/catalog` component detail | verbatim/quoted |

**Honesty checks passed in the film:**

- Manual composition is never called discovery; it is labelled upper bound, hand-authored, no certificate.
- LLM and coding-agent baselines are shown as unavailable / not run / never estimated; no scores are shown for them.
- Counterfactual is labelled classification `no_viable_capability` and "A refusal is a result."
- Classification is explicitly "latent, not world-first"; composed goals are called composed.
- Per-case numbers are labelled visible-1 where they are case-specific (cost, SoC, 44.5 kW limit, 143/149 gain bars, $55 budget).
- "fresh-subprocess / no network / no file writes / ≤64 nodes" matches executor/sandbox constants (default wall 45 s, RLIMIT_CPU 20 s, max 64 nodes).
- "MS" search timing in the energy scene ("searches the typed space in milliseconds") is true across the recorded runs (avg 6.9 ms; energy 13.1 ms) while the benchmark uses the exact captured avg 7.2 s runner wall.

## Film production pipeline

```bash
# 0. (once) render real API payloads + real app screenshots with server on :8000
uv run mori serve --port 8000 &
uv run python film/collect_data.py           # -> film/assets/data/all.json + per-key JSONs
uv run --with playwright python film/capture_app.py   # -> film/assets/shots/*.png|jpg

# 1. narration + timeline
uv run --with edge-tts --with imageio-ffmpeg python film/tts.py
uv run python film/build_timeline.py         # -> film/timeline.json (172.276 s, 5169 frames)
uv run --with numpy python film/mix_audio.py # -> film/assets/audio/mix.wav

# 2. preview stills (optional QA)
uv run --with playwright python film/preview.py energy:28.5 proof:22.5 close:11.5
#    -> film/assets/preview/<scene>_<time>.png

# 3. full render + mux + captions
uv run --with playwright --with imageio-ffmpeg python film/render.py \
  --workers 4 --audio film/assets/audio/mix.wav --out film/MORI-demo.mp4
uv run python film/make_srt.py               # -> film/MORI-demo.srt (50 cues)
```

Technical notes:

- **Stage** (`film/stage.html`, `film/js/`): 1920×1080 canvas. `core.js` holds palette, fonts, easing, drawing helpers, image loader (37-image manifest), `FACTS`/`GOAL_META` built from `all.json`, timing helper `vt(scene, phrase)` using narration word boundaries, `initFilm()` (waits for images, sets `window.FILM_READY`/`FILM_ERROR`) and `renderFrame(t)`/`frameDataURL(t, quality)`.
- **Scenes:** `scenes1.js` (hook, gap, mechanism), `scenes2.js` (energy, proof), `scenes3.js` (fourgoals, benchmark, close). Each scene is a pure function of local time `t`, so frames can be rendered out of order and in parallel.
- **Render:** `render.py` starts a threaded local HTTP server and spawns 4 worker processes; each opens a headless Chromium page at 1920×1080 (DSF 1) and pipes JPEG frames (quality 0.93) straight into its own ffmpeg H.264 encoder (CRF 16, preset medium, High profile, level 4.2, GOP 60, bt709 tv-range conversion). Chunks are concatenated with stream copy and muxed with AAC 192 kb/s (`-shortest`, `+faststart`). Full render took ~184 s on the 6-core dev machine; output 75 MB.
- **Audio:** `mix.wav` 48 kHz stereo, duration 172.300 s; measured peak 0.689; RMS narration 0.0852, bed 0.0308, mix 0.0906. Encoded MP4 measured mean −20.9 dB, max −3.3 dB (no clipping).
- **Timeline math:** scene durations derive from each narration WAV's actual duration plus padding (head 0.55 s before speech, tail breathing room, inter-scene transition); `timeline.json` frames = round(172.276 × 30) → 5169 frames at 30 fps. `render.py` and `mix_audio.py` both round to the same 172.300 s container.
- **Captions:** `make_srt.py` groups word boundaries into 50 cues using pause (>0.42 s), length (≤9 words / ≤58 chars), and sentence-end rules, clamps overlaps and enforces monotonic timings.

## Delivery checks (performed)

- Container: `ffmpeg -i film/MORI-demo.mp4` reports 172.30 s, 1920×1080, 30 fps, h264 High yuv420p bt709, AAC LC 48 kHz stereo; video stream decodes cleanly with zero errors.
- Visual QA: contact sheets of 45 frames across all eight scenes and 16 edge frames at scene boundaries/start/end were inspected; full-res spot checks for counterfactual, benchmark, composed goals and close confirmed no overflow, clipped text or placeholder `undefined`/`NaN` values. Transitions fade cleanly to ivory and back; end card holds to fade-out.
- Caption QA: 50 cues, monotonic, none negative or overlapping.
- Audio QA: max −3.3 dB, mean −20.9 dB; narration sits above the ambient bed; fades at head/tail.
- Data QA: every number on screen traced against `film/assets/data/all.json` and `benchmark/results/latest.json` (table above).
