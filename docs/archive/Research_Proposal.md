# Route, Don't Retry
## Budget-Aware and Transferable Recovery Routing for Multi-Agent LLM Systems

**Research Proposal**
Aryaman Srivastava · srivastavaaryaman555@gmail.com
August 2026

---

## Abstract

Multi-agent systems built on large language models fail in ways single models do not: agents disobey their role specification, contradict one another, lose the task constraints across a handoff, or terminate before the work is done. A rapid line of 2025–2026 work has established how to *name* these failures and, increasingly, how to *repair* them. I argue that the repair half of this literature rests on two unexamined assumptions. The first is that the mapping from failure class to repair strategy can be fixed in advance — detect a tool error, therefore retry the tool — irrespective of cost, confidence, or the possibility that intervening makes things worse. The second is that a detector calibrated on one system is meaningful on another; the field's own numbers contradict this, with reported detection AUROC falling from 0.885 after per-deployment recalibration to 0.527 cold on an unfamiliar system.

I propose to treat recovery as a **routing problem under an explicit budget**. Given a suspected failure, a contextual policy selects among seven strategies — including an explicit *do-nothing* arm — subject to a token and latency budget, and is evaluated not on raw task accuracy but on net utility per unit cost. Around this router I propose the first systematic **transfer study** of multi-agent failure detection and repair: train and calibrate on one orchestration framework, evaluate zero-shot on another, on a swapped agent model, and on a held-out task family, reporting the degradation separately for deterministic, statistical, and LLM-judge signals. The project yields three artifacts a reviewer can check independently: a transfer-gap table, a learned recovery router with a measured **overcorrection rate** — the harm caused by repairing runs that were already succeeding, a quantity no published system reports — and a cost-Pareto evaluation that makes the price of current detection methods visible.

---

## 1. Motivation

Agentic systems are increasingly deployed as *collections* of LLM agents — a planner, several workers, a critic, an aggregator — rather than as single models. This buys decomposition and specialization, and it introduces a failure surface that single-model evaluation cannot see. A system can produce a fluent, well-formatted, confidently wrong answer because a constraint was dropped in a handoff three steps earlier, and every individual model call along the way looked locally reasonable.

The field has responded in three waves. The first established vocabulary: MAST (Cemri et al., arXiv:2503.13657) contributes a 14-mode taxonomy across three categories, grounded in over 1600 annotated traces with inter-annotator agreement κ = 0.88. The second established that localizing these failures is hard: on Who&When (arXiv:2505.00212), the best systems identify the responsible agent 53.5% of the time and the decisive step only 14.2% of the time; on TRAIL (arXiv:2505.08638), span-level error identification across 148 traces peaks near 11%. The third wave — largely 2026 — moved to repair, with systems that detect a failure at runtime and apply a corrective action (arXiv:2608.02464; DoVer, arXiv:2512.06749; ErrorProbe, arXiv:2604.17658; FlowFixer, arXiv:2607.02882).

That third wave is where I see the opening. These systems work, and their own papers report the limits honestly:

1. **Detectors do not transfer.** The 0.527-cold versus 0.885-recalibrated gap is stated and quantified in the literature, and left unsolved. Every deployment currently pays a calibration tax, and no one has characterized which detection signals actually survive a change of framework, model, or task.
2. **Strategy selection is static.** Every published repair system hardcodes the failure-class-to-strategy mapping. Learned selection exists for *program* repair (REx) and for *agent configuration* search (arXiv:2602.11574), but not for multi-agent recovery.
3. **Overcorrection is unmeasured.** No paper in this line reports what happens when a repair fires on a run that was going to succeed. There is no "do nothing" control arm anywhere in the literature, which means the reported repair rates have no denominator for harm.
4. **Cost is reported but never optimized.** LLM-judge-based detection frequently costs more than the accuracy it recovers. Cost-aware gating exists for pre-execution security screening (ScopeJudge, arXiv:2607.07774), not for failure detection and repair.
5. **Repair assumes localization it does not have.** Given 14.2% step-level accuracy, repair systems are operating on mostly-wrong location estimates, and the sensitivity of repair success to localization error has not been measured.

These five gaps are not independent. They share a root cause: the literature evaluates repair as a *capability* — can this system fix this failure — rather than as a *decision* — is fixing this failure, with this strategy, at this confidence, worth this cost, on a system I did not tune for. This proposal reframes it as the latter.

---

## 2. Research questions

- **RQ1.** How much failure-detection performance survives a change of orchestration framework, of agent model, and of task family — and does that degradation differ systematically across deterministic, statistical, and LLM-judge signal families?
- **RQ2.** Does a budget-aware contextual policy over recovery strategies outperform the best fixed strategy, and by how much, at matched cost?
- **RQ3.** What is the overcorrection rate of always-repair policies of the kind currently published, and how much task success do they destroy?
- **RQ4.** How sensitive is repair success to localization error? If localization improved from 14% to 50%, how much repair performance would that actually buy?
- **RQ5.** At what budget does LLM-judge-based detection stop paying for itself?

---

## 3. Proposed contributions

### C1 — A cross-framework and cross-model transfer study of failure detection and repair

**Claim.** The first measurement of how far a multi-agent failure detector and repair policy carry from the system they were built on to one they were not.

**Approach.** All detection signals are trained and calibrated on one framework, then frozen. They are evaluated zero-shot in three shift conditions: a different orchestration framework running the identical agent design; the same framework with a swapped agent model; and the same framework and model on a held-out task family. The reported quantity is the *transfer gap* — the per-metric drop under frozen calibration — broken out by signal family.

**Falsifiable prediction.** Deterministic verifiers lose fewer than 10 AUROC points across frameworks; LLM-judge signals lose more than 20. If judges transfer as well as verifiers, the central premise is wrong, and I will report that, since it directly contradicts the recalibration gap reported in the current literature.

**Why it is the safe floor of the project.** C1 requires no novel algorithm. It requires careful instrumentation and honest measurement. Even if the router in C2 shows no gain, a clean transfer-gap table with a per-signal breakdown is a self-contained result.

### C2 — A learned recovery router with an explicit no-op arm

**Claim.** A contextual policy over recovery strategies outperforms every fixed strategy and outperforms universal retry, at equal or lower cost.

**Approach.** A contextual bandit (LinUCB or Thompson sampling) over features comprising the predicted failure class and its confidence, the raw detection signal vector, span depth in the execution graph, remaining budget, retries already expended, and task family. The arms are seven recovery strategies (§4.6). Reward is the change in task success minus normalized cost. Training data comes from traces with programmatically injected faults, which supply exact ground-truth labels.

**The no-op arm is the methodological point.** Including "do nothing" as a first-class arm is what makes **overcorrection rate** measurable: the fraction of interventions fired on runs that would have succeeded untouched, paired with the absolute task success lost to those interventions. Measuring it requires a paired no-intervention run at the same seed, which is why it is absent from the literature — it is an experimental-design cost, not a hard problem, and paying it is part of the contribution.

**Baselines.** (a) never intervene; (b) always retry; (c) each fixed strategy applied alone; (d) oracle failure class mapped to a hardcoded strategy — the published state of the art; (e) an oracle router as the upper bound.

### C3 — Cost-Pareto evaluation

**Claim.** Accuracy numbers in this literature are not comparable across systems because no one fixes the budget.

**Approach.** Every result is reported at fixed token and wall-clock budgets, with the budget swept to produce a Pareto frontier. The headline metric is **net utility** — task-success gain minus a λ-weighted cost — reported across a λ sweep so that no conclusion depends on one arbitrary weighting. Detection runs as a cost-aware cascade: near-free deterministic checks on every span, statistical signals only on flagged spans, and LLM-judge calls only where the expected value of the additional information exceeds its price. Cost-awareness is therefore a property of the detector's architecture, not an analysis applied afterwards.

**Deliverable.** Accuracy-per-1000-tokens and accuracy-per-second curves for every policy in C2, which render the unreported costs of existing approaches visible and comparable.

**Explicitly not claimed.** I do not propose a new failure taxonomy — MAST's is adequate and adopted. I do not propose a better detector in isolation; that space is crowded and the marginal gains are small. I do not propose to improve localization itself; the Who&When and TRAIL numbers suggest a multi-year problem, and RQ4 asks the cheaper and more useful question of how much improving it would be worth.

---

## 4. Proposed system

Eight modules, with one architectural constraint enforced from the first commit: **the detection, classification, and recovery modules never import an orchestration framework SDK.** They consume a framework-neutral trace representation and nothing else. This is not a style preference — it is what makes the transfer claim in C1 measurable rather than asserted. If those modules could see framework internals, a transfer result would be uninterpretable.

| Module | Responsibility | Interface contract |
|---|---|---|
| `traces` | OpenTelemetry-compatible span schema, recorder, loaders for public trace datasets | `Trace = list[Span]`; the only type crossing module boundaries |
| `pipeline` | Baseline multi-agent system (3–5 agents), implemented on two frameworks; task adapters | `run(task) -> (Trace, output)`; identical surface on both frameworks |
| `inject` | Fault injection at the LLM API boundary; fault specifications, rates, ground-truth labels | `inject(spec)` as a context manager; emits a `FaultLabel` per affected span |
| `detect` | Signal extraction across three families, plus the cost-aware cascade | `score(Trace) -> list[Signal]`, one row per span, each cost-tagged |
| `classify` | Span-level failure to collapsed failure class | `classify(span, signals) -> FailureClass` |
| `recover` | Strategy implementations, the router, and budget accounting | `route(state, budget) -> Strategy`; all strategies share `apply(Trace, span) -> Trace` |
| `eval` | Metrics, the transfer harness, ablations, significance testing | reads run manifests, emits result tables |
| `cli` | Entry points for each experimental stage | thin; contains no logic |

### 4.1 Trace layer

An OpenTelemetry span schema matching that used by TRAIL, so that its 148 public traces load without conversion. Each span records the agent identity and role, parent span, input and output text, tool name and arguments, token counts, wall-clock duration, and an optional ground-truth fault label when injected. Every downstream computation is a pure function of a `Trace`. A metric that cannot be computed from a trace is out of scope by construction.

### 4.2 Baseline multi-agent system

A 3–5 agent system — planner, workers, critic, aggregator — implemented twice: once on LangGraph, whose explicit state graph provides natural checkpoints for rollback and clean points of attachment for span recording, and once on CrewAI as the transfer target. Both expose the same `run(task)` interface, with identical prompts, roles, and tools. Only the orchestration differs. This equivalence is what allows a measured A-to-B gap to be attributed to the framework rather than to an incidental prompt rewrite.

### 4.3 Fault injection

Faults are injected at the LLM API boundary in three families: **crash** (the call raises), **omission** (the response is dropped or truncated), and **value** (the response is corrupted — a wrong tool argument, a hallucinated fact, a dropped constraint, a role violation). I will use an existing injection harness where the code is available (AgentChaos, arXiv:2608.06790, offers 65 fault configurations via runtime HTTP interception) and otherwise implement a small interception shim. Injection is a **dependency, not a contribution**, and will be cited as such; its role is to supply the exact span-level ground truth that detection recall, false-positive rate, and router training all require.

### 4.4 Detection

Three signal families, kept architecturally separate precisely so that C1 can report them separately:

- **Deterministic** — output-schema validation, tool-contract checks, assertion and unit-test verifiers, explicit constraint satisfaction. Near-zero marginal cost. *Hypothesis: transfers best, because it encodes task semantics rather than system idiosyncrasy.*
- **Statistical** — span-length outliers, retry counts, embedding drift between a span's stated goal and its realized output, disagreement across parallel agents. Cheap, but requires a calibration set. *Hypothesis: transfers partially; recalibration recovers most of the loss.*
- **LLM-judge** — a small model scoring a span against its role contract. Expensive per call. *Hypothesis: strongest cold accuracy, worst cost profile; its transfer behaviour is the informative result in either direction.*

These are composed into a cascade with per-stage cost accounting.

### 4.5 Classification

I adopt MAST's 14 failure modes, collapsed to the five or six that are **actionable** — a class earns a slot only if at least one recovery strategy plausibly addresses it. A failure distinction that no strategy can act on is a taxonomy detail, not a routing feature. The collapse mapping will be published as a minor supporting artifact.

### 4.6 Recovery strategies

Seven arms, all implementing a common `apply(Trace, span) -> Trace` interface:

| Strategy | Action | Approximate cost |
|---|---|---|
| `no-op` | nothing; the control arm | zero |
| `retry` | re-run the failing span with unchanged inputs | one span |
| `re-prompt-with-grounding` | re-run with retrieved or verified context injected | one span plus retrieval |
| `tool-fallback` | switch to an alternate tool or a deterministic implementation | one span |
| `rollback-and-rerun` | rewind graph state to a checkpoint and re-execute the sub-graph | many spans |
| `arbiter` | invoke a larger model to adjudicate conflicting agent outputs | one expensive span |
| `escalate` | halt and return a partial result with a failure report | zero, but scores as task failure |

Budget accounting lives inside this module, so a strategy can be refused when its expected cost exceeds the remaining budget — the budget is a hard constraint on the policy, not a quantity reported after the fact.

---

## 5. Experimental plan

**E1 — Baseline characterization.** Both implementations run across all task families with no injection and no repair, establishing the natural failure rate and the cost floor against which every intervention is measured.

**E2 — In-framework detection.** Faults injected into the primary framework at controlled rates; all three signal families calibrated. *Deliverable:* recall, false-positive rate, and AUROC per family and per fault type, each with its cost.

**E3 — Transfer (C1).** E2's calibration is frozen and evaluated under the three shift conditions of §3. *Deliverable:* the transfer-gap table — the anticipated headline result.

**E4 — Fixed-strategy characterization.** Each strategy applied alone to each failure class. *Deliverable:* the strategy × failure-class success matrix and its cost twin. This also constitutes the empirical comparison of recovery strategies that the literature currently lacks in consolidated form.

**E5 — Router evaluation (C2).** The bandit is trained on injected-fault traces from the primary framework and evaluated against every baseline in §3, including the oracle upper bound. *Deliverable:* net utility and overcorrection rate per policy.

**E6 — Localization sensitivity (RQ4).** The localizer is synthetically degraded from oracle to random in controlled steps, with repair success measured as a function of localization accuracy. *Deliverable:* the sensitivity curve — inexpensive to produce, and directly informative about whether continued investment in localization is warranted.

**E7 — Cost-Pareto (C3).** Budgets swept, with E5 re-run at each point. *Deliverable:* Pareto frontiers and the budget threshold below which judge-based detection is net-negative.

**E8 — Ablations.** Each signal family removed in turn; the no-op arm removed; budget-awareness removed; the bandit replaced by a static best arm. *Deliverable:* attribution of the observed gains to specific design decisions.

### Evaluation data

| Dataset | Contents | Role |
|---|---|---|
| MAST-Data (arXiv:2503.13657) | 1600+ traces labelled with 14 failure modes | Taxonomy grounding, classifier supervision |
| Who&When (arXiv:2505.00212) | 127 failure logs with labelled culprit agent and decisive step | Localization evaluation against a published SOTA |
| TRAIL (arXiv:2505.08638) | 148 OpenTelemetry traces, 841 span-level errors, 20+ categories | Cross-taxonomy detection evaluation |
| GAIA, SWE-bench, TravelPlanner | Live task suites | Trace generation and end-task accuracy |
| Injected faults | Programmatic ground-truth labels | Detection recall and FPR; router training |

Single-model question-answering benchmarks are deliberately excluded. They do not exercise coordination failure, which is the entire object of study; a system can score well on them while failing in exactly the ways this work targets.

### Statistical protocol

Temperature zero wherever the framework permits it. Seeds fixed and recorded in every run manifest. A minimum of three runs per configuration, with paired t-tests across seeds for policy comparisons and Holm correction across the family of arms. Confidence intervals reported rather than bare means. Any claim that a policy beats a baseline requires significance after correction *and* an accompanying statement of matched cost. Every run writes a manifest recording configuration hash, seed, model identifiers, token counts, and wall-clock time; no number enters a results table without a manifest behind it.

---

## 6. Metrics

- **Detection recall and false-positive rate** — computed over injected spans with ground-truth labels, with FPR measured over clean spans *within the same run* rather than a separate clean run, so that run-level variance does not contaminate the estimate.
- **Localization accuracy** — reported at both agent level and step level, using Who&When's definitions so the numbers are directly comparable to published results.
- **Repair rate** — the fraction of correctly detected failures where the applied strategy restores task success.
- **Overcorrection rate** — the fraction of interventions fired on runs that would have succeeded untouched, reported alongside *success lost to overcorrection*, the absolute drop in task success attributable to those interventions. Requires a paired no-intervention run at matched seed.
- **Net utility** — task-success gain minus λ-weighted cost in tokens and latency, reported across a λ sweep.
- **Transfer gap** — the difference in a metric between the calibration framework and the target framework under frozen calibration, reported per signal family.

---

## 7. Timeline

| Month | Work | Milestone |
|---|---|---|
| 1 | Trace layer; both multi-agent implementations; injection harness | Baseline failure-rate table (E1) |
| 2 | Detection signal families and cascade; in-framework calibration | E2 complete |
| 3 | Transfer harness; shift-condition evaluation | **Gate: transfer-gap table (E3). A clean result here secures a workshop submission independently of later work.** |
| 4 | Fixed-strategy suite; router implementation | E4 matrix complete |
| 5 | Router training and evaluation; localization sensitivity | **Gate: does the router beat the best fixed strategy?** |
| 6 | Cost-Pareto sweep; ablations; second-framework confirmation | All result tables frozen |
| 7 | Writing, artifact release, buffer | Submission |

The month-3 gate is deliberate. It places the lowest-risk contribution earliest, so that the project has a defensible result before it commits effort to the highest-variance one.

---

## 8. Risks and mitigations

| Risk | Consequence | Mitigation |
|---|---|---|
| The router shows no gain over the best fixed strategy | C2 fails | C1 and C3 are independent and stand alone; a negative router result remains publishable given a clean transfer table and the first published overcorrection numbers |
| Public injection harness unavailable | ~1 week slippage | A minimal interception shim is already scoped as the fallback |
| The transfer gap turns out to be small | Weakens the premise | This would itself contradict the recalibration gap reported in the literature and warrants direct reporting with a discrepancy analysis |
| Trace fidelity differs between the two frameworks | Confounds C1 | Span-coverage parity measured and reported before E3; if coverage differs, the comparison is restricted to spans both frameworks emit |
| Compute cost across two frameworks × task suites × three seeds | Budget overrun | Small models throughout except the arbiter; the cascade keeps judge calls rare; a cheap task suite used for development smoke tests |
| Overcorrection requires paired runs, doubling some experiments | Cost and schedule | Paired runs restricted to the subset of configurations where overcorrection is actually claimed |

---

## 9. Expected outcomes

The project is designed so that its contributions degrade gracefully rather than all-or-nothing:

- **Minimum viable outcome.** A transfer-gap table with per-signal-family attribution, plus the first published overcorrection numbers for always-repair policies. Suitable for an agentic-AI workshop at NeurIPS, ICML, or ACL. Reachable by month 3.
- **Target outcome.** The above, plus a router that significantly outperforms fixed strategies on both frameworks at matched cost, plus cost-Pareto frontiers. Suitable for a main-conference submission (EMNLP, ACL, NAACL, or ICLR). I estimate this at roughly 30% likelihood, conditional on the router result, and prefer to state that estimate up front rather than discover it in month 6.
- **Artifacts released in either case.** The trace schema and loaders, the two matched multi-agent implementations, the actionable-class collapse mapping over MAST's taxonomy, and all run manifests.

---

## 10. Resources

Two orchestration frameworks (LangGraph as primary, CrewAI as transfer target; a third is explicitly out of scope, since transfer requires only two). Small commercial models for the agent roles and the cheap judge, with a single large model reserved for the arbiter strategy; a local open-weight model is a contingency for cost control. Public datasets as listed in §5. No human annotation study is proposed — MAST has already established inter-annotator agreement on this taxonomy, and repeating it would add cost without adding evidence.

---

## 11. Scope boundaries

The following are deliberately excluded, recorded here so that scope is settled rather than repeatedly re-argued: a third orchestration framework; reinforcement-learning approaches to the router beyond contextual bandits; a fresh human annotation study; any claim about production throughput or asynchronous batching; and improving localization itself, as distinct from measuring repair's sensitivity to it.

---

## References

- Cemri et al. *Why Do Multi-Agent LLM Systems Fail?* (MAST). arXiv:2503.13657. NeurIPS 2025 Datasets & Benchmarks, spotlight.
- *Which Agent Causes Task Failures and When?* (Who&When). arXiv:2505.00212. ICML 2025.
- *TRAIL: Trace Reasoning and Agentic Issue Localization.* arXiv:2505.08638.
- *Real-Time Detection and Repair of LLM Agent Failures.* arXiv:2608.02464.
- *DoVer.* arXiv:2512.06749.
- *ErrorProbe.* arXiv:2604.17658.
- *FlowFixer: Diagnosis-Driven Automatic Repair.* arXiv:2607.02882.
- *AgentChaos.* arXiv:2608.06790.
- *ScopeJudge.* arXiv:2607.07774.
- Automated agent-configuration search. arXiv:2602.11574.
