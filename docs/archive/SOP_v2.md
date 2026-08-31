# Research SOP v2 — Budget-Aware, Transferable Recovery Routing for Multi-Agent LLM Systems

**Supersedes:** `Research_SOP.docx` (v1). v1's four claimed contributions were all scooped; see `decisions.md` §D0.1 for the citation-by-citation audit.
**Status:** committed direction (`decisions.md` §D0.4).
**Date:** 2026-08-18.
**Working title:** *Route, Don't Retry: Budget-Aware and Transferable Recovery Routing for Multi-Agent LLM Systems.*

---

## 1. One-paragraph statement of the work

Multi-agent LLM systems fail often, and a 2025–2026 wave of papers now detects those failures and repairs them. Every one of those systems does two things we believe are wrong. First, it **hardcodes** the mapping from failure class to repair strategy — detect "tool error", therefore retry the tool — with no notion of whether repairing is worth its cost, and no option to do nothing. Second, it is **tuned per deployment**: the same detector that scores AUROC 0.885 after recalibration scores 0.527 cold on a new framework, a number the field reports but does not fix. This work treats recovery as a *routing problem under budget*: given a suspected failure, choose among {no-op, retry, re-prompt-with-grounding, tool fallback, rollback-and-rerun, arbiter, escalate} using a contextual policy trained on injected-failure traces, subject to an explicit token and latency budget — and then measure how much of that policy survives a change of framework, model, and task.

---

## 2. Why this and not v1

v1 claimed: first MAS failure taxonomy, architecture-agnostic failure-aware wrapper, empirical benchmark of recovery strategies, synthetic failure-injection harness.

| v1 claim | Published prior work | Verdict |
|---|---|---|
| First formal MAS failure taxonomy | **MAST** — 14 modes / 3 categories, 1600+ annotated traces, κ=0.88, NeurIPS 2025 D&B spotlight (arXiv:2503.13657) | Dead |
| Architecture-agnostic wrapper + recovery | arXiv:2608.02464; **DoVer** (2512.06749); **ErrorProbe** (2604.17658); **FlowFixer** (2607.02882) | Dead |
| Benchmark of recovery strategies per class | Partially covered by 2608.02464 (rollback + re-run), FlowFixer (targeted repair) | Weak, salvageable → becomes our baseline suite |
| Synthetic failure-injection harness | **AgentChaos** (2608.06790), **MAS-FIRE**, **ReliabilityBench**, **MAESTRO** | Dead → becomes a dependency, not a contribution |

The re-aim keeps the salvageable row (recovery-strategy comparison) and builds three contributions on gaps the 2026 papers state about themselves:

1. Detectors do not transfer. Quantified (0.527 → 0.885), unsolved.
2. Strategy selection is static in every published repair system. Learned selection exists for *program* repair (REx) and *agent configuration* (2602.11574), not for MAS recovery routing.
3. Overcorrection — the harm of repairing a run that was fine — is never measured. No paper has a "do nothing" arm.
4. Cost is reported, never optimized. Judge-based detection often costs more than the accuracy it buys.
5. Localization is near-useless (Who&When: 14.2% step accuracy; TRAIL: 11%), yet repair systems assume it is good. Sensitivity of repair to localization error is untested.

---

## 3. Contributions

### C1 — Cross-framework / cross-model transfer study of MAS failure detection and repair
**Claim:** the first measurement of how far a failure detector and a repair policy carry from the system they were built on to one they were not.
**Method:** train and calibrate all detection signals on framework A (LangGraph); evaluate zero-shot on framework B (CrewAI), on a swapped agent model, and on a held-out task family. Report the *transfer gap* per signal family: deterministic verifiers (schema, tool-contract, assertion), statistical anomaly (span-length, retry-count, embedding drift), and LLM-judge.
**Why it stands alone:** even if the router in C2 fails, a clean transfer-gap table with a per-signal-family breakdown is a publishable workshop result. This is the risk floor of the project.
**Falsifiable prediction:** deterministic verifiers lose <10 AUROC points across frameworks; LLM-judge loses >20. If judges transfer as well as verifiers, C1's story collapses and we report that instead.

### C2 — Learned recovery router with a no-op arm
**Claim:** a contextual policy over recovery strategies beats every fixed strategy and beats universal retry, at equal or lower cost.
**Method:** contextual bandit (LinUCB / Thompson) over features = {predicted failure class + confidence, signal vector, span depth, remaining budget, retries already spent, task family}. Arms = the seven strategies. Reward = task-success delta minus normalized cost.
**The no-op arm is the point.** Including it lets us report **overcorrection rate**: fraction of interventions fired on runs that would have succeeded untouched, and the success lost by firing them. Nobody publishes this number.
**Baselines to beat:** (a) do-nothing always; (b) retry always; (c) each fixed strategy alone; (d) oracle failure-class → hardcoded strategy (the published state of the art); (e) oracle router (upper bound).

### C3 — Cost-Pareto evaluation
**Claim:** the field's accuracy numbers are not comparable because nobody fixes the budget.
**Method:** every result reported at fixed token and wall-clock budgets, sweeping the budget to produce a Pareto frontier. Headline metric is **net utility** = task-success gain − λ·(tokens, latency), not raw accuracy. Detection runs as a cost-aware cascade: cheap deterministic checks on every span, statistical signals on flagged spans, LLM-judge only when the cascade's expected value of information exceeds its price.
**Deliverable:** an accuracy-per-1k-tokens and accuracy-per-second curve for every baseline in C2, which makes prior systems' unreported costs visible.

**Explicitly not claimed:** a new taxonomy (MAST owns it), a better detector in isolation (crowded, marginal), improved localization (Who&When numbers suggest a multi-year problem).

---

## 4. Research questions

- **RQ1** How much detection performance survives a framework change, a model change, and a task-family change, per signal family?
- **RQ2** Does budget-aware routing beat the best fixed strategy, and by how much, at matched cost?
- **RQ3** What is the overcorrection rate of published-style always-repair policies, and how much task success do they destroy?
- **RQ4** How sensitive is repair success to localization error? (Inject known-position faults, degrade the localizer synthetically, measure the curve.)
- **RQ5** Where does the cost-Pareto frontier sit — at what budget does LLM-judge detection stop paying for itself?

---

## 5. System design

Eight modules under `mafr/`. One rule enforced from the first commit: **`detect`, `classify`, and `recover` never import a framework SDK.** They consume `Trace` and nothing else. That constraint is what makes C1 measurable rather than asserted.

| Module | Owns | Key contract |
|---|---|---|
| `mafr/traces` | OTel-compatible span schema, recorder, loaders for MAST-Data / Who&When / TRAIL | `Trace = list[Span]`; every other module consumes only this |
| `mafr/pipeline` | Baseline MAS (3–5 agents) on LangGraph + CrewAI, task adapters | `run(task) -> (Trace, final_output)`; framework-agnostic surface |
| `mafr/inject` | Fault injection at the LLM-API boundary; fault specs, rates, ground-truth labels | `inject(spec) -> context manager`; emits `FaultLabel` per span |
| `mafr/detect` | Signal extraction (deterministic verifiers, schema/tool checks, statistical anomaly, LLM-judge) + cascade | `score(Trace) -> list[Signal]`, one row per span, cost-tagged |
| `mafr/classify` | Span-level failure → MAST-collapsed class | `classify(span, signals) -> FailureClass` |
| `mafr/recover` | Strategy implementations + the **router** (the contribution) + budget accounting | `route(state, budget) -> Strategy`; strategies share `apply(Trace, span) -> Trace` |
| `mafr/eval` | Metrics, transfer harness, ablations, significance tests | reads run manifests, writes result tables |
| `mafr/cli.py` | `run-baseline`, `inject`, `detect`, `repair`, `transfer`, `report` | thin; no logic |

### 5.1 Trace layer (`mafr/traces`)
OpenTelemetry span schema, identical to TRAIL's, so their 148 traces load without conversion. A span carries: agent id, role, parent span, input/output text, tool name and arguments, token counts, wall-clock, and an optional `FaultLabel` when injected. Everything downstream is a pure function of `Trace`. If a metric cannot be computed from a `Trace`, it is out of scope.

### 5.2 Baseline MAS (`mafr/pipeline`)
A 3–5 agent system — planner, worker(s), critic, aggregator — implemented twice: once in LangGraph (primary; explicit state graph gives clean rollback points and easy span attachment) and once in CrewAI (transfer target). Both expose the same `run(task)`. Same prompts, same roles, same tools; only the orchestration framework differs. That is what makes the A→B transfer number attributable to the framework and not to a prompt rewrite.

### 5.3 Fault injection (`mafr/inject`)
Use **AgentChaos** if its code is released; otherwise a ~150-line shim intercepting the LLM API boundary. Fault families: crash (call raises), omission (response dropped or truncated), value (response corrupted — wrong tool arg, hallucinated fact, dropped constraint, role violation). Injection gives ground-truth span-level labels, which is the only way to get clean detection recall/FPR and a training signal for the router. **Not a contribution — a dependency.** It is cited as such in the paper.

### 5.4 Detection (`mafr/detect`)
Three signal families, deliberately separated so C1 can report them separately:
- **Deterministic** — output-schema validation, tool-contract checks, assertion/unit-test verifiers, constraint satisfaction. Near-zero cost. Hypothesis: transfers best.
- **Statistical** — span-length outliers, retry counts, embedding drift between a span's stated goal and its output, agreement across parallel agents. Cheap, needs a calibration set. Hypothesis: transfers moderately, needs recalibration.
- **LLM-judge** — a small model scoring a span against its role contract. Expensive. Hypothesis: highest cold accuracy, worst cost, and the transfer story it tells is the interesting one either way.

These run as a **cascade** with per-stage cost accounting, so C3's Pareto curve is a property of the detector, not a post-hoc analysis.

### 5.5 Classification (`mafr/classify`)
Adopt MAST's 14 modes, collapsed to the 5–6 that are **actionable** — a failure class earns a slot only if at least one recovery strategy plausibly addresses it. The collapse mapping is published as a minor artifact (a table, not a contribution). We do not invent v1's 7-class taxonomy.

### 5.6 Recovery (`mafr/recover`)
Seven arms, all implementing `apply(Trace, span) -> Trace`:

| Strategy | What it does | Typical cost |
|---|---|---|
| `no-op` | nothing; the control arm | 0 |
| `retry` | re-run the failing span, same inputs | 1 span |
| `re-prompt-with-grounding` | re-run with retrieved/verified context injected | 1 span + retrieval |
| `tool-fallback` | swap to an alternate tool or a deterministic implementation | 1 span |
| `rollback-and-rerun` | rewind graph state to a checkpoint, re-run the sub-graph | many spans |
| `arbiter` | call a larger model to adjudicate between conflicting agent outputs | 1 expensive span |
| `escalate` | halt, return partial result with a failure report | 0, but scores as task failure |

The **router** picks among them. Budget accounting is inside this module so a strategy can be refused when its expected cost exceeds the remaining budget.

### 5.7 Evaluation (`mafr/eval`)
Metrics: detection recall / FPR / AUROC; localization accuracy (agent-level, step-level); repair rate; **overcorrection rate**; task success; tokens; wall-clock; **net utility**. Transfer harness runs the full A-train → B-test matrix. All tables generated from run manifests — no hand-copied numbers.

---

## 6. Data and benchmarks

Dropped from v1 entirely: HotpotQA, FEVER, TruthfulQA, GSM8K. They are single-model QA benchmarks and do not exercise coordination failure, which is the entire premise. GSM8K is retained *only* as a cheap smoke-test pipeline during development.

| Asset | What it gives | Used for |
|---|---|---|
| **MAST-Data** (2503.13657) | 1600+ MAS traces labelled with 14 failure modes | Taxonomy grounding, classifier supervision |
| **Who&When** (2505.00212, ICML 2025) | 127 MAS failure logs, labelled culprit agent + decisive error step | Localization eval. SOTA: 53.5% agent acc, 14.2% step acc |
| **TRAIL** (2505.08638, HF `PatronusAI/TRAIL`) | 148 OTel traces (GAIA + SWE-bench), 841 span-level errors, 20+ categories | Cross-taxonomy detection eval. Best model: 11% |
| **GAIA / SWE-bench / TravelPlanner** | Live tasks to run our own MAS on | Trace generation, end-task accuracy |
| **Injected faults** | Programmatic ground-truth labels | Detection recall/FPR, router training |

---

## 7. Experimental protocol

**E1 — Baseline characterization.** Run both MAS implementations on all task families, no injection, no repair. Establishes natural failure rate and the cost floor. Deliverable: natural-failure-rate table.

**E2 — Detection, in-framework.** Inject faults into LangGraph runs at controlled rates. Calibrate all three signal families. Deliverable: recall/FPR/AUROC per family, per fault type, with cost.

**E3 — Transfer (C1).** Freeze E2's calibration. Evaluate on: (a) CrewAI, same model, same tasks; (b) LangGraph, swapped agent model; (c) LangGraph, held-out task family. Deliverable: the transfer-gap table — the paper's likely headline figure.

**E4 — Fixed-strategy baselines.** For each failure class, apply each strategy alone. Deliverable: the strategy × class success matrix, plus its cost twin. This is also the salvaged v1 contribution.

**E5 — Router (C2).** Train the contextual bandit on injected-fault traces from framework A. Evaluate against every E4 baseline, plus do-nothing, plus universal retry, plus the oracle upper bound. Deliverable: net utility per policy; overcorrection rate per policy.

**E6 — Localization sensitivity (RQ4).** Synthetically degrade the localizer from oracle to random in steps; measure repair success as a function of localization accuracy. Deliverable: the sensitivity curve — cheap to run, and it tells the field whether better localization is worth funding.

**E7 — Cost-Pareto (C3).** Sweep budgets; re-run E5 at each. Deliverable: Pareto frontiers, and the budget threshold below which LLM-judge detection is net-negative.

**E8 — Ablations.** Drop each signal family; drop the no-op arm; drop budget awareness; replace the bandit with a static best-arm. Deliverable: contribution attribution.

### Statistical protocol
Temperature 0 wherever the framework allows it. Fixed seeds, recorded in every manifest. Minimum 3 runs per configuration; paired t-test across seeds for policy comparisons, with Holm correction across the arm family. Report confidence intervals, not bare means. Any claim of "beats baseline" requires p < 0.05 after correction *and* a non-overlapping cost budget statement. (v1 was right about this; kept unchanged.)

---

## 8. Engineering standards

- Everything runs in `.venv`. Create with `python -m venv .venv` if absent.
- Primary framework **LangGraph**, transfer target **CrewAI**. AutoGen only if time allows; transfer needs ≥2, so 2 is the commit.
- Models: `gpt-4o-mini` / `gpt-5-mini` class for agents and the cheap judge; one large model as arbiter only. Local Qwen optional later for cost control.
- Every run writes a manifest: git SHA, config hash, seed, model ids, token counts, wall-clock. No number enters a table without a manifest behind it.
- Tests: pytest. Non-trivial logic (router, cascade, budget accounting, trace loaders) gets a test. Trivial glue does not.
- Smoke-test rule: any generation or evaluation run over N items must first be validated on 1 item with the *same* flags, output inspected, before scaling.

### Security note (stated plainly, not abbreviated)
The OpenAI API key is currently stored in plaintext in `.env` at the project root. `.env` is already listed in `.gitignore`. Before this directory is initialized as a git repository, shared, or pushed anywhere, confirm that `.gitignore` entry is in effect. If the key has ever been committed, pasted into an issue, or shared, rotate it at platform.openai.com — rotation is the only reliable remedy once a key has left the machine.

---

## 9. Risks and their mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Router shows no gain over best fixed strategy | Kills C2 | C1 and C3 stand alone; the negative result is publishable if the transfer table and overcorrection numbers are clean |
| AgentChaos code not released | Slips schedule ~1 week | The 150-line interception shim is the fallback and is already scoped |
| Transfer gap turns out to be small | Weakens the paper's premise | That is itself a finding contradicting 2608.02464's reported 0.527/0.885; report it directly with the discrepancy analysis |
| Cost of running two frameworks × N tasks × 3 seeds | Budget | Small models everywhere except the arbiter; cascade keeps judge calls rare; GSM8K smoke tests during development |
| CrewAI trace fidelity worse than LangGraph's | Confounds C1 | Measure and report span-coverage parity before running E3; if coverage differs, restrict the comparison to spans both frameworks emit |

---

## 10. Timeline

| Month | Work | Gate |
|---|---|---|
| 1 | Trace layer, both MAS implementations, injection shim | E1 baseline table exists |
| 2 | Detection signal families + cascade, in-framework calibration | E2 complete |
| 3 | Transfer harness, E3 | **Gate: transfer-gap table. If clean → workshop paper is secured.** |
| 4 | Fixed-strategy suite (E4), router implementation | E4 matrix complete |
| 5 | Router training and evaluation (E5), localization sensitivity (E6) | Gate: does the router beat fixed strategies? |
| 6 | Cost-Pareto (E7), ablations (E8), second framework confirmation | All tables frozen |
| 7 | Writing, artifact release, buffer | Submission |

---

## 11. Publication targets and honest ceiling

- **Workshop** (NeurIPS / ICML / ACL agentic-AI workshops): **likely**, contingent on C1 producing a clean transfer-gap number. This is the floor and it is reachable by month 3.
- **Main conference** (EMNLP / ACL / NAACL / ICLR): **only** if the router beats fixed strategies significantly on ≥2 frameworks *and* transfer holds. Realistic odds ~30%.
- v1's SOP unmodified: **reject** — all four contributions scooped.

---

## 12. Deferred (not in scope, recorded so it is not re-litigated)

- AutoGen as a third framework.
- RL router beyond contextual bandit.
- Human annotation study / Cohen's κ — dropped; MAST already did it and ours would be redundant.
- Any claim about production throughput or async batching.
- Improving localization itself (as opposed to measuring repair's sensitivity to it).

---

## Appendix A — Metric definitions

- **Detection recall / FPR** — over injected spans with ground-truth `FaultLabel`; FPR measured over clean spans in the same run, not a separate clean run.
- **Localization accuracy** — agent-level (did we name the right agent) and step-level (did we name the right span), matching Who&When's definitions so numbers are comparable.
- **Repair rate** — fraction of detected true failures where the applied strategy restores task success.
- **Overcorrection rate** — fraction of interventions fired on runs that would have succeeded untouched; paired with *success lost to overcorrection*, the absolute drop in task success caused by those interventions. Requires the paired no-intervention run at the same seed.
- **Net utility** — task-success gain minus λ-weighted cost (tokens, latency); λ reported, and results shown across a λ sweep so the headline does not depend on one arbitrary weight.
- **Transfer gap** — metric on framework A minus the same metric on framework B under frozen calibration, reported per signal family.
