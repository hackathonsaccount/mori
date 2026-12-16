# Research

## The question

Software is made of components that each advertise a narrow contract: a parser parses, a knapsack solver packs cargo, a Viterbi decoder decodes a hidden-state sequence. Tool-using systems are increasingly good at making such pieces *run together*: chain tools, orchestrate a workflow, synthesise a script, check that the result executes.

Far less often do they ask a harder question:

> Was this outcome reachable by any single component, or by any composition of the tools' **advertised** contracts alone? And is every stage actually necessary?

A workflow that passes tests may be a convenience — or it may be a genuinely new capability that only appears when a component is used in an off-label role its specification never mentions. Those two cases look identical if you only check that the workflow runs. MORI's research bet is that the difference can be made **formal, executable and certifiable**.

## Where this sits

| Line of work | What it contributes | What it leaves open |
|---|---|---|
| Automated web-service composition (Rao & Su; OWL-S/PDDL planning; SEMAPLAN) | Typed service contracts, semantic matching, planning over inputs/outputs/preconditions/effects | Correctness is checked against a goal, not necessity relative to the library's advertised contracts; no adversarial validator audit or latent-role framing |
| Classical planning and LLM planning (LLM+P) | Formal plans, PDDL solvers, LLM-to-formal translations | Tool contracts are treated as complete; hidden/off-label capabilities are not modelled or proved essential |
| Program synthesis / SyGuS | Synthesising programs from specifications with correctness guarantees | Synthesises new code rather than re-binding existing implementations; no certificate of relative emergence |
| Tool-use LLM benchmarks (ToolLLM / ToolBench, 16,464 APIs) | Large tool inventories, retrieval, API-calling evaluation | Success-rate evaluation; no claim that a solution is impossible for every individual tool or for advertised-only compositions |
| Agentic workflow search (AFlow, ADAS/Neural Agent Search) | Automated search over workflows / agentic systems | Optimises measured performance; not a proof of emergent necessity; generated prompts/code rather than certified declarative plans |
| Discovery systems (FunSearch, AlphaEvolve, Coscientist) | Search can produce genuinely new artefacts or procedures | Novelty is judged by external verifiers over candidate objects, not relative to declared component contracts with ablation and closure checks |
| Tool ecosystems (MCP, plugin schemas) | Standard, machine-readable advertised tool contracts | The schema is the surface; off-label uses are undocumented, unchecked and unproved |

The gap MORI targets is not "more tools" or "better orchestration". It is a missing **claim and evidence procedure** for when a verified composition is *emergent relative to a declared library*: unavailable to every singleton and every advertised-only composition, dependent on every component it uses, reproducible, and defended against validator failure.

## Position

MORI introduces **latent-affordance capability synthesis with a necessity certificate**.

- Each component has a **surface contract**: typed I/O, qualities, preconditions, effects, constraints, cost/latency/failure priors, permissions.
- A component may additionally declare **latent roles** — alternative abstractions of the *same* trusted implementation. Two exist in the library:
  - `viterbi_decode#layered_argmin_path` — Viterbi decoding as a general min-cost path solver over any layered acyclic additive-cost model;
  - `knapsack_cargo_planner#additive_budget_selection` — cargo loading as additive 0/1 value-under-capacity selection.
- Latent roles are **declared in the library, never invented at runtime**. The engine does not write or execute generated code; it searches bindings of registered operators and emits declarative DAGs.
- The planner ignores test data and expectations entirely. It reasons over types, qualities, latent roles and cost priors. All correctness and necessity claims are settled later, outside the engine, by independent validators and the proof lab.

This isolates the LLM/stochastic element from deterministic verification: in the benchmark, local LLM baselines are measured separately and a deterministic binder wires any selected sequence before the same validators judge it. In MORI itself every step is deterministic.

## Operational definition

A capability is certified **emergent relative to the declared component library** for a formal goal when:

1. **The composite passes validation** — every visible, held-out and adversarial case, executed in a fresh isolated worker and judged by independent validators/oracles.
2. **No singleton solves it** — no single operator binds the raw inputs to the required outputs.
3. **No advertised-only composition survives validation** — the same planner restricted to surface contracts cannot produce a verified plan (for a `latent` claim).
4. **Every essential component is necessary** — leave-one-out ablation of each component used by the verified plan leaves no verified solution; if a latent role is used, the latent role is part of a verified plan and every latent-bearing component is essential.
5. **The result is reproducible and the validator is trustworthy** — a second fresh worker produces identical output hashes, and deliberately corrupted outputs are rejected while clean controls are accepted.

Classification is three-valued:

- **`latent`** — a verified plan exists that uses a latent affordance, no surface-only plan or singleton survives, every component used is essential, reproducibility holds.
- **`composed`** — a verified plan exists using only advertised contracts (or a surface-only verified plan also exists). No necessity-of-latent claim is made.
- **`no_viable_capability`** — no candidate survived validation. Rejections are reported with concrete counterexamples, and no certificate is issued.

A certificate is never asserted by the planner; it is assembled from checks performed by code that lives outside the discovery engine.

## Why a certificate, not a score

A success rate cannot distinguish "the library already could do this" from "a new capability emerged", and it cannot survive a validator bug. MORI therefore pairs every verified plan with:

- a singleton check (0 single-operator plans bind raw inputs to outputs);
- a surface-closure check run through the full validation pipeline;
- leave-one-out ablation through the full pipeline;
- fresh-worker replay with SHA-256 hashes of canonical outputs;
- a mutation audit of the validator (mutants of the reference outputs must fail, clean controls must pass);
- a counterfactual mode that removes a component from the library and reruns the pipeline, which must then honestly report `no_viable_capability`.

For the energy goal, excluding `viterbi_decode` yields one candidate (the greedy controller), 0/11 cases passed (terminal SoC 16.274 kWh vs required 20.0 kWh), and `no_viable_capability`. For features, excluding `knapsack_cargo_planner` yields one candidate, 0/10 cases passed, and `no_viable_capability`.

## Experimental questions

The benchmark (see [`BENCHMARK.md`](BENCHMARK.md)) measures four things separately:

1. **Verification** — do methods find plans that pass all 43 hidden-suite cases under the same independent validators?
2. **Certification** — which methods can support a necessity certificate, and can MORI correctly distinguish latent from composed outcomes?
3. **Honesty** — does any method claim success on visible cases that fail held-out/adversarial cases? Does MORI ever avoid `no_viable_capability` when it should?
4. **Runtime** — search is milliseconds; validation dominates total wall time. This is reported explicitly rather than conflated with search speed.

## Honest scope

- Novelty is **relative to the declared 53-component library** and four goal contracts. MORI makes no claim of world-first novelty.
- Natural-language entry is a deterministic matcher over four formal goal contracts; unsupported requests are refused with suggestions. This is not open-ended language understanding.
- The benchmark's manual composition is an **upper-bound reference** that encodes the answer by hand. It is not an automated discovery method and carries no certificate.
- Local LLM and coding-agent baselines were **unavailable** during the recorded capture (no local Ollama runtime). They are recorded as unavailable, never estimated.
- The library is deliberately small enough to inspect; scaling the approach to large, untrusted or dynamically discovered components is future work.

## References

The method page (`/api/method`) exposes this reference list in-product.

1. Qin et al., *ToolLLM: Facilitating Large Language Models to Master 16000+ Real-world APIs*, ICLR 2024. <https://arxiv.org/abs/2307.16789>
2. Zhang et al., *AFlow: Automating Agentic Workflow Generation*, ICLR 2025. <https://arxiv.org/abs/2410.10762>
3. Hu, Lu & Clune, *Automated Design of Agentic Systems*, ICLR 2025. <https://arxiv.org/abs/2408.08435>
4. Romera-Paredes et al., *Mathematical discoveries from program search with large language models (FunSearch)*, Nature 625, 468–475 (2024). <https://www.nature.com/articles/s41586-023-06924-6>
5. Liu et al., *LLM+P: Empowering Large Language Models with Optimal Planning Proficiency*, arXiv:2304.11477 (2023). <https://arxiv.org/abs/2304.11477>
6. Rao & Su, *A Survey on Automated Web Service Composition*. <https://doi.org/10.1007/978-3-642-16132-2_19>
7. *SEMAPLAN: Combining Planning with Semantic Matching to Achieve Web Service Composition*, ICAPS 2006. <https://ojs.aaai.org/index.php/ICAPS/article/view/13355>
8. *Model Context Protocol Specification*, 2025-06-18. <https://modelcontextprotocol.io/specification/2025-06-18>
9. *SyGuS: Syntax-Guided Synthesis*. <https://sygus-org.github.io/>

Related broader context: Boiko et al., *Autonomous chemical research with large language models* (Coscientist), Nature 624 (2023); Novikov et al., *AlphaEvolve: A coding agent for scientific and algorithmic discovery* (2025); Alur et al., *Syntax-guided synthesis* (FMCAD 2013); the OWL-S and PDDL planning literature on semantic web service composition.
