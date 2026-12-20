# Generalisation and Transfer

Implementation: `mori/generalisation.py`. Tests: `tests/test_mori2_extended_benchmark.py`. API: `POST /api/generalisation/evaluate`, `POST /api/runs/{run_id}/generalisation`. Frontend: Verification & Generalisation page (`#/verification`).

Generalisation in MORI 2.0 reports only what was actually executed. It never estimates coverage, never pools perturbed probes into benchmark totals, and reports unavailable sections explicitly.

## 1. Declared-split evaluation

`evaluate_plan_splits(goal, plan, registry=None, requested_suites=None, timeout_s=None)`:

- runs the plan only on the goal's actual cases, in a fresh isolated worker, judged by the goal's independent validator;
- groups results by suite and by split (`development`, `public`, `heldout`, `adversarial`; core legacy suites `visible` → public, `holdout` → heldout);
- records provenance for each suite (`origin`, `split`, `exposed_context`);
- applies the hidden-record policy: for hidden suites (holdout/heldout/adversarial) records expose only `case_id`, `suite`, `passed` and failed check **names**; no inputs, expected values, outputs or counterexample text; visible/development/public records may include public context;
- computes summary counts (`passed`, `cases_total`, `fully_passed`, per-split results, `hidden_passed`/`hidden_cases`, `visible_only_success`);
- reports `unavailable` if requested suites do not exist or no cases match;
- returns sanitized sandbox metadata (limits, guards, timing, memory, worker pid).

Hidden-context tests assert that public contexts never contain answers such as `milp_optimum_cost`, `true_groups`, `optimum_gain`, `true_lag_samples`, `true_coupled` or `true_recoverable`.

## 2. Perturbation evaluation

`evaluate_perturbation(goal, plan, registry=None, salts=(1, 2), timeout_s=None)` generates fresh probes only when the goal exposes a parameterised deterministic generator (`build_case`) and independent oracle:

- seed derivation is deterministic from `mori2-generalisation:<goal_id>:perturbation:<salt>:<variant>:v1`;
- each probe gets a fresh ID (`<goal>-perturbed-<salt>-<variant>`), suite `perturbed`, title `Fresh perturbation probe`, tags stripped of `heldout` and tagged `perturbed`;
- probes are executed and validated with the same worker/validator; `method` is `fresh_seed_generator_perturbation`;
- perturbation probes are **not** part of declared split counts or benchmark totals;
- for goals without a parameterised generator (the four core fixed-scenario goals), the function returns `available: false`, `evaluated: false`, counts 0, and an explicit `unavailable` reason: the goal uses fixed hand-authored scenarios and does not expose a generator + oracle for fresh perturbation probes. No synthetic coverage is claimed.

## 3. Transfer evaluation

`evaluate_transfer(source_goal_id, plan, registry=None, timeout_s=None)`:

1. Extracts the plan and checks static typed binding to every other registered goal (`candidates_considered` = 47 on the current 48-goal registry) using `plan_binding(plan, target_goal, registry)`. Incompatible goals are recorded in a bounded `incompatible_sample` with reasons.
2. For compatible targets only, executes and validates the plan on **all** of that target's declared cases.
3. Marks a target `transferred: true` only when every case passes; records per-target summary, splits, cases, sandbox metadata and unavailable entries.
4. Returns `compatible_target_ids`, `verified_transfer_target_ids` and per-target records. Transfer is scoped to declared goal contracts in this repository; it is not evidence on external tasks. A compatible binding is only a static type match; transfer is claimed only after all target cases pass.

## 4. Actual results on representative goals

Executed during final QA (with `include_perturbation=True, include_transfer=True`):

| Source goal | Declared splits | Perturbation | Typed transfer targets |
|---|---|---|---|
| core `energy` | visible 3/3, holdout 4/4, adversarial 4/4 (11/11, hidden 8/8) | unavailable (fixed scenarios) | `energy_extended` verified 10/10 |
| core `features` | visible 3/3, holdout 4/4, adversarial 3/3 (10/10, hidden 7/7) | unavailable (fixed scenarios) | none compatible among 47 (reverse-type mismatch: plan takes `RawCSV<FeatureRow>` + `RawJSON<BudgetPolicyRaw>`) |
| core `sensors` | visible 3/3, holdout 4/4, adversarial 4/4 (11/11, hidden 8/8) | unavailable (fixed scenarios) | none compatible among 47 |
| core `audit` | visible 3/3, holdout 4/4, adversarial 4/4 (11/11, hidden 8/8) | unavailable (fixed scenarios) | `compose_audit_report` verified 11/11 |
| extended `dijkstra_city` | development 2/2, public 3/3, heldout 4/4, adversarial 2/2 (11/11, hidden 6/6) | available, 4/4 fresh probes (`fresh_seed_generator_perturbation`) | `dijkstra_station` 10/10, `dijkstra_task` 10/10 |
| extended `energy_extended` | development 2/2, public 3/3, heldout 3/3, adversarial 2/2 (10/10, hidden 5/5) | available, 4/4 fresh probes | core `energy` 11/11 |
| extended `selection_realize` | development 2/2, public 3/3, heldout 3/3, adversarial 2/2 (10/10, hidden 5/5) | available, 4/4 fresh probes | none compatible among 47 |

`visible_only_success` was false in every evaluated case (hidden suites also passed wherever declared).

## 5. Unavailable measurements

`evaluate_generalisation` and the methodology API also carry the explicit unavailable list:

- `frontier_llm_baselines` — no frontier API credentials/network configured;
- `docker_isolation` — Docker daemon unavailable; process-level sandbox is the verified boundary;
- `coding_agent_extended_goals` — code-generation specifications exist only for the four core goals, so extended coding-agent rows stay unavailable.

Section-level unavailability (e.g. perturbation for fixed-scenario goals) is appended under `unavailable` with section name, component, status and reason. The frontend renders both executed results and unavailable entries.

## 6. Tests

- split, perturbation and transfer evaluation with hidden-boundary checks;
- actual-failure reporting without hidden-context leakage (failed checks names only);
- unavailable perturbation for core goals is explicit and not fabricated;
- extended coding-agent row is honestly unavailable;
- methodology and generalisation API endpoints return real computed data; full benchmark smoke tests run generalisation invariants.

## 7. Limits

- Split membership is fixed by deterministic generators; these are not independent samples from an external distribution.
- Perturbation probes test new seeds of the same declared generator family, not arbitrary distribution shift.
- Transfer is limited to typed goal bindings within the declared library. No compatible target does not mean the plan is useless externally; it means transfer was not tested.
- Passing all declared splits verifies the plan on that goal contract and library, not on arbitrary real-world inputs.
