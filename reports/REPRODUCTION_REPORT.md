# MORI 3.0 Reproduction Report

Date: 2026-12-26. Commands that produced the committed evidence in this workspace. Prerequisites: `uv sync`, Python 3.12+, Node + npm for the frontend, no provider credentials needed (all commands below run offline).

## 1. Environment

- `mori 3.0.0`, Python 3.12.16, macOS arm64 (6 CPUs), `cryptography 51.0.1`.
- SQLite path from `MORI_DB` (default `data/mori.sqlite3`); signing keys from `MORI_KEY_DIR` (default `data/keys`, gitignored).
- LLM provider unconfigured (`DEEPSEEK_API_KEY` / `MORI_LLM_*` / `OLLAMA_HOST` unset; Ollama not running).
- Docker unavailable (`docker info` fails).

## 2. Tests and build

```bash
uv run pytest -o addopts="" -q --disable-warnings      # 159 passed, 1 warning
cd frontend && npm install && npm run build           # tsc -b && vite build succeeds
```

## 3. Benchmark Arena (full 48 goals)

```bash
MORI_DB=/tmp/mori-arena.sqlite3 uv run mori arena --extended --skip-llm \
  --notes "MORI 3.0 full deterministic arena rerun against MORI 2.0 baseline (2026-12-26)"
```

Writes `benchmark/results/arena/latest.json`, `REPORT.md`, `raw/arena_<timestamp>/`. To compare against a custom baseline: `--baseline PATH`; to change results directory: `MORI_ARENA_DIR`.

LLM baselines (requires credentials; not run here):

```bash
DEEPSEEK_API_KEY=... uv run mori arena --extended --provider deepseek --model deepseek-chat
```

## 4. MORI 2.0 protocol regression rerun

```bash
uv run mori benchmark --extended --skip-llm --skip-coding-agent \
  --output-dir benchmark/results/mori3_rerun \
  --notes "MORI 3.0 regression rerun of the MORI 2.0 benchmark protocol (2026-12-26)"
```

Comparison extract (already generated in `reports/benchmark_rerun_comparison.json`): 288 matched rows, 0 differences in verified / tests / classification / certified; aggregate method numbers identical; environment `mori_version` 3.0.0 vs 0.1.0.

## 5. ADI ablation (48 goals)

```bash
MORI_DB=/private/var/folders/g4/kj_r07w92rj6plhq7fd89hx80000gn/T/opencode/mori-evidence-adi.sqlite3 uv run python - <<'PY'
import json, warnings, os
warnings.filterwarnings('ignore')
from mori.goals import resolve_goal_order
from mori.adi import ingest_run, adi_ablation
from mori.storage import RunStore
from mori.pipeline import run_discovery
store = RunStore(os.environ['MORI_DB'])
ids = list(resolve_goal_order())
for gid in ids:
    run = run_discovery(gid)
    store.save_run(run)
    ingest_run(run, store=store, persist=True)
res = adi_ablation(ids, store=store, evaluate=True, max_candidates=4)
res['evidence_note'] = ('All 48 declared goals; ADI memory populated from one fresh run per goal before the ablation; '
                        'each arm validated in fresh isolated workers by independent goal oracles (not full certificate proof lab).')
open('reports/adi_ablation.json','w').write(json.dumps(res, indent=2, ensure_ascii=False)+'\n')
print(res['summary'])
PY
```

Result: 57 baseline candidates vs 49 guided, 28 duplicates skipped, 48/48 verified in both arms, 0 regressions.

## 6. Robustness Laboratory (48 goals, seed 20261226, 2 per category)

```bash
MORI_DB=/private/var/folders/g4/kj_r07w92rj6plhq7fd89hx80000gn/T/opencode/mori-evidence-rob.sqlite3 uv run python - <<'PY'
import json, warnings, os
warnings.filterwarnings('ignore')
from mori.goals import resolve_goal_order
from mori.generalisation import extract_verified_plan
from mori.robustness import run_robustness, replay_experiment
from mori.pipeline import run_discovery
from mori.storage import RunStore
store = RunStore(os.environ['MORI_DB'])
rows = []
for gid in resolve_goal_order():
    run = run_discovery(gid); store.save_run(run)
    plan = extract_verified_plan(run)
    res = run_robustness(gid, plan, seed=20261226, per_category=2, store=store, persist=True, run_id=run['id'])
    replay = replay_experiment(res['id'], store=store, persist=False) if res.get('replayable') else None
    rows.append({
        'goal_id': gid, 'available': not bool(res.get('unavailable')),
        'cases_executed': res['summary']['cases_executed'], 'passed': res['summary']['passed'],
        'failed': res['summary']['failed'], 'pass_rate': res['summary']['pass_rate'],
        'wilson_95_ci': res['summary']['wilson_95_ci'], 'failure_categories': res['summary']['failure_categories'],
        'fresh_worker_reproducible': res['reproducibility']['reproducible'],
        'declared_replay_reproducible': res['declared_replay']['reproducible'],
        'replay_reproducible': (replay or {}).get('reproducible'),
        'cross_platform': res['cross_platform_reproducibility']['available'],
        'unavailable': res.get('unavailable'), 'limitations': res.get('limitations'),
    })
open('reports/robustness_summary.json','w').write(json.dumps({'schema':'mori.evidence.robustness_summary.v1','seed':20261226,'per_category':2,'goals_total':len(rows),'rows':rows}, indent=2, ensure_ascii=False)+'\n')
PY
```

Result: 44 extended goals available, 482 cases, 443 passed, 39 failed (21 goals), 4 core goals perturbation unavailable; all replays reproducible; cross-platform unavailable.

## 7. Examples

Real pipeline/CLI runs produced the committed artifacts (see `reports/EXAMPLES.md`):

- `examples/generated_component/` — ACIE invention `inv_20261226125303_962357a0` / registered `gen_affine_clamp_50f33a77` (`mori invent`).
- `examples/research_mission/` — mission created, blocked at approval gate, approved, run (`mori` API / mission module); outcome `bounded_component_invented`.
- `examples/universal_discovery/` — `mori universal "Normalize whitespace and lowercase the text" --local --json`.
- `examples/certificate/` — key `mori-example-key` created, `csv_dedupe` run signed with 365-day expiry, verification report, reproduction bundle.

Standalone verification:

```bash
MORI_KEY_DIR="$PWD/examples/certificate" uv run mori verify-certificate \
  examples/certificate/signed_certificate.json \
  --trusted-key examples/certificate/mori-example-key.pem --require-signature --json
```

→ rc 0, `VERIFIED_WITH_LIMITATIONS`, `verified: true`, `signature_valid: true`, `key_source: explicit_trust_store`.

Key CLI lifecycle:

```bash
MORI_KEY_DIR=/tmp/mori-keys uv run mori keygen --key-id demo --export-public-key /tmp/demo.pem
MORI_KEY_DIR=/tmp/mori-keys uv run mori revoke-key demo --reason "rotation"
MORI_KEY_DIR=/tmp/mori-keys uv run mori expire-key demo 2027-01-01
```

## 8. Frontend and API server

```bash
uv run mori serve --port 8000
# routes: /#/discovery-studio /#/invention /#/arena /#/missions /#/ecosystem /#/certificates /#/robustness /#/network
```

Optional hardening: set `MORI_API_KEY`, `MORI_REQUIRE_API_KEY=1`, `MORI_RATE_LIMIT`. See `.env.example`.

## 9. Notes on temp paths

The `MORI_DB=/private/var/folders/.../opencode/…` paths above were pre-approved temp storage in this environment; any writable temp path works. `data/keys/` created during browser QA was deleted; `data/keys/` is gitignored.
