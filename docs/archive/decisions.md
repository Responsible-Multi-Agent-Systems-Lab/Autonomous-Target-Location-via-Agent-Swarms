# Decisions Log

All decisions taken autonomously (user instruction: no human-in-the-loop). Newest phase last.

---

## Phase 0 — Literature Search & Viability Verdict (2026-08-11)

### D0.1 — Verdict on the proposal as written: **NOT publishable as-is. Scooped on all four claimed contributions.**

The SOP (`Research_SOP.docx`) claims four novel contributions. Every one now exists in published work:

| SOP claim | Already published | Status |
|---|---|---|
| "First formal taxonomy of MAS failure modes" | **MAST** — 14 modes / 3 categories, 1600+ annotated traces, κ=0.88, NeurIPS 2025 D&B **spotlight** (arXiv:2503.13657 — the SOP cites this paper but understates it) | Dead |
| "Architecture-agnostic failure-aware wrapper w/ recovery" | **Real-Time Detection and Repair of LLM Agent Failures** (arXiv:2608.02464), **DoVer** (2512.06749), **ErrorProbe** (2604.17658), **FlowFixer / Diagnosis-Driven Automatic Repair** (2607.02882) | Dead |
| "Empirical benchmark of recovery strategies per failure class" | Partially covered by 2608.02464 (rollback + re-run) and FlowFixer (targeted workflow repair) | Weak, salvageable |
| "Synthetic failure injection harness" | **AgentChaos** (2608.06790, crash/omission/value faults, runtime HTTP interception, 65 fault configs), **MAS-FIRE**, **ReliabilityBench**, **MAESTRO** | Dead |

Additional problem: the SOP's own related-work section is thin and two of its three citations are off-target — arXiv:2506.12508 is *AgentOrchestra* (TEA protocol, GAIA orchestration) and arXiv:2511.15755 is *Multi-Agent LLM Orchestration for Incident Response*. Neither is about failure handling. A supervisor who greps these will notice.

### D0.2 — Benchmark plan in the SOP is wrong for the domain. **Replaced.**

HotpotQA / FEVER / TruthfulQA / GSM8K are single-model QA benchmarks. They do not exercise coordination failure, which is the entire premise. The field's actual failure-eval assets:

| Asset | What it gives | Use |
|---|---|---|
| **MAST-Data** (2503.13657) | 1600+ MAS traces labelled with 14 failure modes | Taxonomy + classifier supervision |
| **Who&When** (arXiv:2505.00212, ICML 2025) | 127 MAS failure logs, labelled culprit agent + decisive error step | Localization eval. SOTA: 53.5% agent acc, **14.2% step acc** |
| **TRAIL** (arXiv:2505.08638, HF `PatronusAI/TRAIL`) | 148 OTel traces (GAIA + SWE-bench), 841 span-level errors, 20+ categories | Cross-taxonomy detection eval. Best model: **11%** |
| **GAIA / SWE-bench / TravelPlanner** | Live tasks to run our own MAS on | Trace generation, end-task accuracy |
| **AgentChaos-style injection** | Programmatic ground-truth failure labels | Detection recall/FPR, router training |

Decision: **drop HotpotQA/FEVER/TruthfulQA/GSM8K entirely.** Keep GSM8K only as a cheap smoke-test pipeline during development.

### D0.3 — What is *actually* still open (the gaps the 2026 papers admit themselves)

1. **Detectors do not transfer.** 2608.02464 reports AUROC **0.527 cold** vs **0.885 recalibrated**. Nobody has a monitor that survives a change of framework/model/task without per-deployment recalibration. This is stated, quantified, and unsolved.
2. **Recovery strategy selection is static everywhere.** Every published repair system hardcodes strategy→failure-class. Bandit/learned selection exists for *program* repair (REx) and for *agent configuration* (2602.11574), not for MAS recovery routing.
3. **Overcorrection is unmeasured.** No paper reports the harm from repairing a run that was actually fine. No "do nothing" arm.
4. **Cost is reported, never optimized.** Judge-based detection frequently costs more than the accuracy it buys. Cost-aware gating exists only for security pre-execution (ScopeJudge, 2607.07774).
5. **Localization is near-useless** (14.2% / 11%), yet repair systems assume good localization. The sensitivity of repair to localization error is untested.

### D0.4 — **Chosen research direction** (decided, not proposed)

> **Budget-Aware, Transferable Recovery Routing for Multi-Agent LLM Systems.**
> Given a detected failure, do not apply a fixed strategy — *route* among {no-op, retry, re-prompt-with-grounding, tool fallback, rollback-and-rerun, arbiter, escalate} with a contextual policy trained on injected-failure traces under an explicit token/latency budget, and measure how the policy degrades across framework / model / task shift.

Three defensible contributions, mapped to the gaps above:

- **C1 (gap 1):** the first cross-framework / cross-model **transfer study** of MAS failure detection + repair. Train on framework A, test zero-shot on B. Report the transfer gap and which signal families (deterministic verifier vs statistical vs LLM-judge) survive it. *This alone is a workshop paper even if the router fails.*
- **C2 (gaps 2,3):** learned **recovery router** with a no-op arm, beaten against every fixed-strategy policy and against universal retry. Reports overcorrection rate — a metric nobody publishes.
- **C3 (gap 4):** **cost-Pareto** evaluation — accuracy gain per 1k tokens and per second, at fixed budgets. Headline metric is *net utility*, not raw accuracy.

Rejected alternatives: (a) new taxonomy — dead, MAST owns it; (b) better detector alone — crowded, marginal; (c) improve localization — hard, and Who&When numbers suggest a multi-year problem.

### D0.5 — Reuse, do not rebuild

- Taxonomy: adopt **MAST's 14 modes**, collapsed to the 5–6 that are *actionable* (i.e. a recovery strategy exists). Do not invent the SOP's 7-class taxonomy. Publish the collapse mapping as a minor artifact.
- Injection: use **AgentChaos** if code is released; otherwise a ~150-line LLM-API-interception shim doing crash/omission/value faults. Not a contribution — a dependency.
- Traces: OpenTelemetry span schema, same as TRAIL, so their 148 traces load without conversion.

### D0.6 — Honest publication ceiling

- Workshop (NeurIPS/ICML/ACL agentic-AI workshops): **likely**, if C1 produces a clean transfer-gap number.
- Main conference (EMNLP/ACL/NAACL, or ICLR): **only** if the router beats fixed strategies significantly on ≥2 frameworks *and* transfer holds. Realistic odds ~30%.
- The original SOP unmodified: **reject**, all four contributions scooped.

Timeline: SOP's 5–7 months is fine for the re-aimed scope. Month 1–2 collapses to "reuse MAST + build trace layer" instead of taxonomy construction.

### D0.7 — Engineering decisions

- Base framework: **LangGraph** primary (explicit state graph → clean rollback + span attach). **CrewAI** as the transfer target. AutoGen third if time allows. Transfer needs ≥2, so 2 is the commit.
- Models: `gpt-4o-mini` / `gpt-5-mini` class for agents and cheap judge, one large model as arbiter only. Local Qwen optional later for cost control.
- Everything runs in `.venv`. `OPENAI_API_KEY` read from `.env` (already present).
- Determinism: temperature 0 where possible, fixed seeds, 3 runs, paired t-test — the SOP was right about this, keep it.
- **Security note (not caveman):** the OpenAI API key is currently stored in plaintext at `.env` in the project root. Before this directory is ever initialized as a git repository or shared, add `.env` to `.gitignore`. If the key has ever been committed or shared, rotate it at platform.openai.com.

### D0.8 — Module layout committed (see `mafr/`)

Modules and their contracts:

| Module | Owns | Key contract |
|---|---|---|
| `mafr/traces` | OTel-compatible span schema, recorder, loaders for MAST-Data / Who&When / TRAIL | `Trace = list[Span]`; every other module consumes only this |
| `mafr/pipeline` | Baseline MAS (3–5 agents) on LangGraph + CrewAI, task adapters | `run(task) -> (Trace, final_output)`; framework-agnostic surface |
| `mafr/inject` | Fault injection at the LLM-API boundary; fault specs, rates, ground-truth labels | `inject(spec) -> context manager`; emits `FaultLabel` per span |
| `mafr/detect` | Signal extraction (deterministic verifiers, schema/tool checks, statistical anomaly, LLM-judge) + cascade | `score(Trace) -> list[Signal]`, one row per span, cost tagged |
| `mafr/classify` | Span-level failure → MAST-collapsed class | `classify(span, signals) -> FailureClass` |
| `mafr/recover` | Strategy implementations + the **router** (the contribution) + budget accounting | `route(state, budget) -> Strategy`; strategies share `apply(Trace, span) -> Trace` |
| `mafr/eval` | Metrics (recall/FPR, repair rate, overcorrection, net utility), transfer harness, ablations, stats | reads run manifests, writes results tables |
| `mafr/cli.py` | Entry points: `run-baseline`, `inject`, `detect`, `repair`, `transfer`, `report` | thin; no logic |

Rule enforced from the start: `detect` / `classify` / `recover` **never** import a framework SDK. They see `Trace` only. That constraint is what makes C1 (transfer) measurable at all.

### D0.9 — Deferred

- AutoGen as a third framework.
- Learned (RL) router beyond contextual bandit.
- Human annotation study / Cohen's κ (SOP secondary criterion) — dropped; MAST already did it, ours would be redundant.
- Any claim about production throughput/async batching.
