# AGENTS.md — Guide for AI Coding Agents

This file tells any AI coding agent (Claude Code, Cursor, Copilot Workspace, etc.) how to work on this repository efficiently and produce high-quality output on the first pass. Read this in full before writing any code.

---

## 1. What this project is

A swarm of agents on a 2D grid (with walls) locate a hidden source cell by sensing a local scalar field (e.g., temperature) and sharing information with each other — no agent has global knowledge. Full spec: `swarm_agent_project_plan.md` in this repo. **Read that file first.** It is the single source of truth for behavior, parameters, and algorithms. Do not redesign the algorithm — implement what's specified there. If something in the plan is ambiguous, pick the most reasonable interpretation, note the assumption in a code comment, and keep moving rather than stalling on it.

---

## 2. Ground rules for working on this repo

1. **Read before writing.** Before touching a file, view its current contents. Don't assume what's there from a filename or from an earlier turn — code changes, so check.
2. **Small, verifiable steps.** Implement one module, run it, confirm it does what Section 9 (build order) of the plan says it should before moving to the next. Don't write the entire simulation in one shot and hope it works — you'll spend more time debugging a large diff than you saved writing it.
3. **Follow the build order in the plan (Section 9) exactly.** It exists specifically so that each stage is independently testable: grid → field → single agent → walls → multi-agent baseline → communication → visualization → metrics. Skipping ahead (e.g., building visualization before the field generator is verified correct) produces bugs that are hard to localize.
4. **Match existing style.** If a module already exists with a naming/formatting convention, follow it rather than introducing a new one. Don't refactor working code you weren't asked to touch.
5. **Config over hardcoding.** Every tunable parameter listed in Section 10 of the plan (grid size, `comm_radius`, `epsilon`, PSO weights, etc.) must live in one config location (a dataclass, JSON, or YAML file — pick one and use it consistently), never hardcoded inline inside logic. This is what makes the parameter sweeps in Section 7 possible later.
6. **Determinism when needed.** Expose a random seed parameter for the wall generator, source placement, and agent RNG so runs are reproducible for debugging and for generating comparable evaluation plots.

---

## 3. Efficiency guidelines (avoid wasted cycles)

- **Don't recompute what can be cached.** The BFS-based wall-aware distance field (used for both the scalar field generation in Section 2.2 and the movement proximity term in Section 5.4) should be computed once per unique target per tick, not per-agent-per-neighbor-per-tick. If multiple agents share the same `believed_global_best_position` in a given tick, compute that BFS distance field once and let all of them look up their distance from it.
- **Vectorize grid/field operations** with numpy where possible instead of nested Python loops over every cell — this matters once grid size or agent count grows for the parameter sweeps in Section 7.
- **Profile before optimizing.** If the simulation feels slow, check whether it's the field computation, the communication pairwise-distance check, or the rendering loop that's the bottleneck — don't guess.
- **Keep the simulation loop decoupled from rendering.** The simulation should be able to run headless (no animation) for the metrics/parameter-sweep runs in Section 7, and only attach the visualization layer when actually demoing. Don't force every simulation run through the animation code path.

---

## 4. Verification checklist before considering any stage "done"

- [ ] Grid + walls: generated grid is fully connected (no isolated regions) — verify this programmatically, not just visually.
- [ ] Field: heatmap visually bends around walls rather than showing straight-line circular contours through obstacles.
- [ ] Single agent (no swarm): reliably reaches the source from a random start position across multiple seeds, not just one lucky run.
- [ ] Multi-agent, no communication: runs as an independent baseline — confirm this is genuinely slower/less reliable than the communicating version, or the whole comparison in Section 7 is meaningless.
- [ ] Communication: verify with a printed/logged trace on a small grid that `believed_global_best` actually changes on an agent after a peer with a better reading comes into range — don't just trust that the code compiles.
- [ ] Visualization: confirm it runs at a reasonable frame rate for the target grid/swarm size, and that communication links, agent positions, and the heatmap all update in sync per tick (no stale frames).
- [ ] Metrics: convergence-time and exploration-efficiency numbers are actually written out (CSV or equivalent), not just printed to console and lost.

---

## 5. What "best output" looks like here

- Code that runs correctly on the first try for the reviewer, with clear module boundaries (`grid.py` / `field.py` / `agent.py` / `swarm.py` / `visualize.py` / `metrics.py` or equivalent — don't cram everything into one script).
- A working animation that visibly demonstrates the swarm converging, with communication links visible, run end-to-end without manual fixes needed after generation.
- Config values matching Section 10 of the plan as sensible defaults, but easily overridable.
- Comments only where the *why* isn't obvious from the code (e.g., why BFS distance is used instead of Euclidean) — don't narrate obvious lines.
- No half-implemented features: if a communication mode (A/B/C) or a stretch goal (infotaxis) isn't going to be finished, leave it out entirely rather than shipping a broken stub.

---

## 6. Do NOT

- Do not deviate from the algorithms specified in the plan (PSO-style discretized movement, gossip-based communication) in favor of a different approach without flagging it explicitly — the plan was designed deliberately, including the choice of BFS-based distance over Euclidean.
- Do not skip the no-communication baseline — it's required for the core comparison result, not optional scaffolding.
- Do not hardcode the source location's visibility into agent logic — agents must never have direct access to the true source position, only to their own sensor readings and messages from peers. This is the single most important invariant in the whole project; breaking it invalidates every result.
- Do not block the simulation loop on rendering calls when running headless evaluation sweeps.
