> **Historical design document.** This is the original specification, written
> before the project was re-aimed at coordination failure. It is kept for design
> history and is **not** current: the movement rule it specifies (`1/(1+d)`
> proximity with an optional scalar gradient bonus) is not what the code does,
> and the `decay_rate` guidance in it produces a field with no usable gradient.
> For what is actually implemented and why, read `README.md` and `memory/`.

# Swarm Agent Source-Search: Project Plan

## 1. Project Overview

**Goal:** Simulate a swarm of autonomous agents on a 2D grid that collaboratively locate an undefined "source" (e.g., a fire) by sensing a local scalar field (e.g., temperature) and sharing information with each other. The result should be visualized as a live animation showing agents moving, communicating, and converging on the source.

**Core theme:** No agent has global knowledge. Each agent only knows its own position and the field value at its current cell. Discovery of the source location must emerge from (a) local sensing, (b) local movement decisions, and (c) local communication between agents — not from any central controller with god-vision.

**Deliverable:** A runnable simulation + animated visualization (see Section 6) demonstrating convergence, plus configurable parameters and logged metrics (see Section 7) to evaluate swarm performance.

---

## 2. Environment Design

### 2.1 Grid
- 2D discrete grid of size `W x H` (e.g., 50x50), each cell identified by `(x, y)`.
- Each cell has one of two types: `FREE` or `WALL`.
- Walls are static and generated once at the start of a run (before agents are placed).
- Wall generation options (implementer should support at least one):
  - Random sparse walls (each cell independently a wall with probability `p_wall`).
  - Structured walls: a few rectangular rooms/corridors, to create interesting bottlenecks for both movement and communication relay.
- All wall configurations must be validated to guarantee the grid remains fully connected (no isolated pockets), so the source is always reachable.

### 2.2 Scalar Field (the "temperature")
- One hidden **source cell** `(sx, sy)` is chosen at random on a FREE cell at the start of each run and never revealed directly to agents.
- Field value at any FREE cell `(x, y)` is computed as:
  ```
  field(x, y) = T_max * exp(-distance(x, y, sx, sy) / decay_rate) + noise(x, y)
  ```
- Distance should be **geodesic distance through the grid respecting walls** (e.g., BFS distance), not straight-line Euclidean distance — this is important, since a wall between an agent and the source should visibly distort the field gradient the agent perceives (temperature "wraps around" the wall the same way heat/smoke would diffuse around an obstacle).
- `noise(x, y)` is small random Gaussian noise added per read (optionally re-sampled every tick, to simulate sensor noise) — this prevents agents from following a perfectly smooth, trivial gradient.
- WALL cells have no defined field value (agents cannot occupy or sense them).
- Parameters `T_max`, `decay_rate`, and `noise_std` should all be configurable.

### 2.3 Starting Conditions
- All agents start stacked on the same single FREE cell, chosen at random (or fixed for reproducibility) and guaranteed to not be the source cell itself.

---

## 3. Agent Design

### 3.1 Agent State
Each agent maintains:
- `position (x, y)` — current cell.
- `personal_best_position`, `personal_best_reading` — the highest field value this agent has itself measured, and where.
- `believed_global_best_position`, `believed_global_best_reading` — the highest field value this agent has learned about, either from its own sensing or from any peer (directly or via multi-hop gossip).
- `last_move_direction` — used for momentum/inertia in the movement formula.
- `visited_cells` (optional) — a small memory of recently visited cells to discourage immediate backtracking/oscillation.

### 3.2 Per-Tick Agent Behavior (order matters)
On every simulation tick, each agent performs, in this order:
1. **Sense**: read the field value at its current cell (with noise). Update `personal_best_*` if this is the highest reading it has personally seen.
2. **Communicate**: exchange information with any agents currently within communication range (see Section 4). Update `believed_global_best_*` based on anything heard that beats its current belief.
3. **Decide & Move**: choose the next cell to move into, using the movement algorithm (see Section 5).
4. **Check termination condition** (for this agent): if its current reading is within some threshold of `T_max` (i.e., "close enough" to the true source), mark itself as `arrived`. Optionally, an agent that has arrived could broadcast this as a special high-confidence signal to accelerate the rest of the swarm's convergence.

---

## 4. Communication Design

This is one of the two central mechanics of the project (along with movement). Implementer should build it in the following order, ideally supporting all three modes behind a config flag so they can be compared:

### 4.1 Mode A — Global Blackboard (baseline, build first)
- A single shared structure every agent can read/write to every tick, containing `{best_position, best_reading}` seen by anyone so far.
- No realism to range, but useful as a fast baseline / sanity check and as a "ceiling" performance benchmark to compare the more realistic modes against.

### 4.2 Mode B — Local Radius Broadcast (primary mode to build)
- Each agent can only exchange messages with other agents currently within `comm_radius` of its position (Euclidean or grid distance — decide once and be consistent).
- Optionally: walls block communication too (line-of-sight check between agents), not just movement — this makes wall placement matter for both mechanics and creates a genuine multi-hop relay problem. Recommended for the "interesting" version of this project; can be a togglable flag (`walls_block_comms: true/false`) if the implementer wants an easier first pass.
- Message content exchanged between two agents in range each tick:
  ```
  { sender_id, sender_position, sender_reading,
    sender_personal_best_position, sender_personal_best_reading,
    sender_believed_global_best_position, sender_believed_global_best_reading }
  ```

### 4.3 Mode C — Gossip Propagation of Best-Known-Point (build on top of Mode B)
- When two agents are in range, each one compares its own `believed_global_best_reading` against everything it just heard (including the peer's own `believed_global_best`, not just their raw current sensor reading) and adopts whichever is higher:
  ```
  if peer.believed_global_best_reading > self.believed_global_best_reading:
      self.believed_global_best_position = peer.believed_global_best_position
      self.believed_global_best_reading = peer.believed_global_best_reading
  ```
- This is what allows information to travel multiple hops across the swarm over successive ticks without any agent needing global range — like an epidemic/rumor-spreading protocol. This should be the default mode used in the main demo, with Mode A kept only as a benchmark comparison.

### 4.4 What to log about communication (for later analysis)
- Number of messages exchanged per tick.
- Tick at which the "true" global best (ground truth, known only to the simulator, not agents) has propagated to 100% of agents.
- Comparison of convergence speed across Modes A vs. B vs. C.

---

## 5. Movement Algorithm

This is the second central mechanic. Use a **grid-discretized Particle Swarm Optimization (PSO)** approach.

### 5.1 Conceptual basis
Classic continuous-space PSO velocity update:
```
v_i = w * v_i + c1 * r1 * (personal_best - pos_i) + c2 * r2 * (global_best - pos_i)
pos_i = pos_i + v_i
```
where `w` = inertia weight, `c1`/`c2` = trust in own experience vs. swarm's best-known point, `r1`/`r2` = random floats in [0,1] for stochasticity.

### 5.2 Grid adaptation
Since agents move to one of a discrete set of neighboring cells rather than along a continuous vector, convert the PSO formula into a **scoring function over valid neighboring cells** (4-connected: up/down/left/right; or 8-connected if diagonal movement is desired):

For each valid neighbor cell `n` (must be FREE, in bounds, not currently a WALL):
```
score(n) = w  * momentum_term(n, last_move_direction)
         + c1 * proximity_term(n, personal_best_position)
         + c2 * proximity_term(n, believed_global_best_position)
         + g  * local_gradient_term(n)      # bonus if field(n) > field(current position), from direct sensing of neighbor cells if allowed, or 0 if agents can only sense their own cell
```
Where:
- `momentum_term`: +1 if `n` continues in the same direction as the last move, else 0 (encourages smoother, less jittery paths).
- `proximity_term(n, target)`: `1 / (1 + geodesic_distance(n, target))` — higher score the closer `n` is to the target, respecting walls (BFS distance recommended over Euclidean, since straight-line distance can be misleading around obstacles).
- `local_gradient_term`: optional — if agents are allowed to sense adjacent cells (not just their own), reward moving toward locally higher readings directly. If agents can *only* sense their own current cell (a stricter, more realistic setting), omit this term and rely purely on directional bias toward best-known points.

Move to the neighbor with the highest `score(n)`.

### 5.3 Exploration term (critical — do not skip)
With probability `epsilon` (e.g., 0.1, configurable and optionally decaying over time), ignore the score-based decision entirely and move to a uniformly random valid neighbor instead. This prevents premature convergence on a local/noisy hot spot and keeps the swarm exploring, which matters especially early in the run before any reliable best-known-point has propagated.

### 5.4 Pathfinding around walls toward a distant best-known point
The scoring approach above is naturally local and works fine when the target is nearby or line-of-sight-reachable. When `believed_global_best_position` is far away and a wall lies between the agent and it:
- Recommended approach: **precompute a distance field via BFS from the target cell across all FREE cells** (a single BFS per tick per unique target is cheap on a 50x50 grid) — then `proximity_term(n, target)` simply looks up this precomputed distance, which automatically handles routing around walls without needing full A* per agent.
- This avoids needing per-agent A* pathfinding, keeps the movement rule fully local/greedy in form, and still produces wall-aware navigation.

### 5.5 Parameters to expose as config
`w` (inertia), `c1` (self trust), `c2` (swarm trust), `g` (local gradient weight, if used), `epsilon` (exploration rate), `epsilon_decay`, movement connectivity (4 vs 8-directional).

---

## 6. Visualization Requirements

This must show, live/animated, at minimum:
1. **The grid**, with walls clearly rendered as solid blocks.
2. **The scalar field**, rendered as a heatmap/color gradient underneath the grid (e.g., blue = cold, red = hot), so a human viewer can visually confirm agents are moving toward the hot region.
3. **All agents**, rendered as distinct markers/dots, updating position every frame/tick.
4. **The true source location** — optionally hidden until the end, then revealed, or shown with a marker (e.g., a star) only in a "debug/God view" toggle, separate from what agents "know."
5. **Communication links** (nice-to-have but valuable for demonstrating the "swarm" aspect): draw a faint line between any two agents currently within `comm_radius` of each other on that frame, so the viewer can see the communication network forming and dissolving as agents move — this is what visually sells the "information sharing" story, not just agents randomly converging.
6. **Believed-global-best marker per agent** (nice-to-have): a small indicator showing where each agent currently *thinks* the best point is, to visualize how the "belief" propagates across the swarm over time like a spreading rumor.
7. **A running readout/HUD** showing: current tick count, number of agents "arrived," and the best reading found so far by the swarm.

### 6.1 Recommended implementation options (pick one)
- **Python + matplotlib.animation (`FuncAnimation`)**: simplest to build, good enough for a submission/demo video; render the heatmap with `imshow`, agents as a scatter plot updated per frame, communication links as line segments recomputed each frame.
- **Python + pygame**: better for a smoother, faster, more "alive"-feeling real-time animation with interactivity (e.g., pause, adjust comm radius live, click to reset).
- **Web (HTML5 Canvas + JavaScript)**: best if the deliverable should be a shareable, interactive, no-install demo; grid rendered on canvas, agents as circles, requestAnimationFrame loop, sliders for live parameter tuning (swarm size, comm radius, noise level, epsilon).

Recommendation: pygame or web/canvas over matplotlib if interactivity (live parameter sliders, pause/reset) is desired; matplotlib is sufficient if a static/recorded animation is all that's needed for submission.

### 6.2 Animation must clearly show, as an outcome (not just per-frame state)
- The moment/tick at which the swarm converges (all or most agents within a small radius of the true source).
- A visibly different (and ideally faster) convergence behavior when communication is enabled vs. disabled — consider building a side-by-side or before/after comparison view as a stretch goal, since this comparison is the core "result" of the project.

---

## 7. Metrics & Evaluation

Track and log the following across simulation runs (store as CSV or similar for later plotting):
- **Time-to-convergence**: tick count until some fraction (e.g., 90%) of agents are within `epsilon_distance` of the true source.
- **Exploration efficiency**: fraction of grid cells visited by at least one agent by convergence time (lower is more efficient, assuming convergence still succeeds).
- **Effect of communication radius**: sweep `comm_radius` across several values and plot convergence time vs. radius.
- **Effect of swarm size**: sweep number of agents (e.g., 5, 10, 20, 50) and plot convergence time vs. swarm size (expect diminishing returns beyond some point).
- **Effect of noise level**: sweep `noise_std` and observe robustness/degradation of convergence.
- **Effect of wall density/complexity**: compare open grid vs. sparse walls vs. maze-like structured walls.
- **Comparison across communication modes**: no-communication baseline (independent random/gradient walkers) vs. Mode A (global blackboard) vs. Mode C (local gossip) — this comparison is the single most important result to produce, since it demonstrates the value of the "swarm" aspect over independent agents.

---

## 8. Suggested Tech Stack

- **Language**: Python (numpy for grid/field arithmetic, straightforward OOP for `Agent` and `Simulation` classes).
- **Visualization**: matplotlib.animation for a quick build, or pygame for a more polished real-time view (see Section 6.1).
- **Data/metrics logging**: plain CSV via Python's csv module or pandas, plotted afterward with matplotlib for the evaluation plots in Section 7.
- Alternative: if an interactive, shareable, browser-based deliverable is preferred over a Python script, implement in JavaScript with HTML5 Canvas instead — same algorithmic design applies, only the rendering layer changes.

---

## 9. Suggested Build Order (incremental milestones)

1. Build the static grid + wall generation + connectivity validation (Section 2.1).
2. Build the scalar field generator using BFS-based geodesic distance from a random source cell (Section 2.2). Visualize just the heatmap alone to confirm it looks correct (should show smooth falloff that bends around walls).
3. Implement a single agent doing pure local-gradient movement, no swarm, no communication — sanity check that one agent can find the source alone given perfect local-gradient sensing.
4. Add walls into the single agent's movement (BFS-based proximity term from Section 5.4) and confirm it correctly routes around obstacles.
5. Add multiple independent agents with **no communication** (each running its own personal-best-driven movement in isolation) — this is the baseline for later comparison.
6. Add Mode A (global blackboard) communication on top of the multi-agent baseline; confirm convergence is faster than the no-communication baseline.
7. Add Mode B/C (local radius + gossip propagation); confirm it approaches Mode A's performance without requiring global range — this is the most "interesting" version and should be the default configuration in the final demo.
8. Build out the full visualization (Section 6): heatmap, agents, communication links, HUD.
9. Run the parameter sweeps in Section 7 and produce comparison plots.
10. (Stretch) Add the infotaxis/Bayesian probability-map approach as an alternative "smart" movement mode, and compare it against the PSO-style approach — good for demonstrating depth if this is being evaluated academically.

---

## 10. Configuration Summary (all parameters in one place)

| Parameter | Description | Suggested default |
|---|---|---|
| `grid_width`, `grid_height` | Grid dimensions | 50 x 50 |
| `wall_density` / wall layout mode | Sparse random or structured rooms | sparse, p=0.15 |
| `T_max` | Peak field value at the source | 100 |
| `decay_rate` | Field falloff rate with distance | tune so field is ~near-zero at grid edges |
| `noise_std` | Sensor noise standard deviation | small, e.g. 2–5% of `T_max` |
| `num_agents` | Swarm size | 10–20 for demo, sweep 5–50 for evaluation |
| `comm_radius` | Communication range between agents | ~10–15% of grid width, sweep for evaluation |
| `walls_block_comms` | Whether walls also block communication line-of-sight | true (for the more interesting version) |
| `w`, `c1`, `c2`, `g` | Movement scoring weights (Section 5.2) | tune empirically; start with w=0.3, c1=0.3, c2=0.4 |
| `epsilon`, `epsilon_decay` | Random exploration rate and decay | epsilon=0.15, decay to ~0.02 over run |
| `connectivity` | 4-directional or 8-directional movement | 4-directional (simpler) |
| `arrival_threshold` | How close a reading must be to `T_max` to count as "arrived" | within ~5% of `T_max` |

---

## 11. Summary of the Two Core Mechanics (for quick reference)

- **Communication**: agents gossip their `believed_global_best_position/reading` with any peer within `comm_radius` each tick; whichever value is higher wins and propagates further next tick — multi-hop consensus emerges without a central coordinator (Section 4.3).
- **Movement**: agents score each valid neighboring cell using a discretized PSO-style formula balancing momentum, pull toward their own best-seen point, and pull toward the swarm's best-known point (with wall-aware BFS-based distance), plus a random exploration chance to avoid premature convergence (Section 5).

This document should contain everything needed to implement the simulation and its visualization from scratch without further clarification. Any implementer following Sections 2–6 in the build order given in Section 9 should arrive at a working, visually compelling demo.
