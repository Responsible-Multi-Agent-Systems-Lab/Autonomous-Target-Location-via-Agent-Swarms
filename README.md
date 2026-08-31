# Autonomous Target Location via Agent Swarms

A swarm of agents on a walled 2D grid finds a hidden **source** cell — think a fire,
a gas leak, a heat signature — using nothing but the scalar field value at the cell
each agent is standing on, plus whatever its neighbours tell it.

No agent is ever given the source position. No central controller has global vision.
Convergence has to emerge from three local things: sensing, movement, and gossip.

---

## The two mechanics

**Movement — grid-discretised PSO.** Each tick an agent scores its valid neighbour
cells and steps to the best one:

```
score(n) = w  * momentum(n)                       # continue the last direction
         + c1 * 1/(1 + geodesic(n, personal_best))
         + c2 * 1/(1 + geodesic(n, believed_global_best))
         + g  * gradient_bonus(n)                 # optional, off by default
```

With probability `epsilon` it ignores that entirely and steps randomly, which is what
keeps the swarm off a noisy local hot spot before any good point has propagated.

Distances are **BFS geodesic, not Euclidean**. That is the point of the walls: a wall
between an agent and the source bends the field the agent perceives, the same way heat
would diffuse around an obstacle, and the movement term routes around it instead of
walking into it.

**Communication — four modes**, selectable with `communication_mode`:

| Mode | What happens |
|---|---|
| `none` | Independent walkers. The baseline the whole project is measured against. |
| `A` | Global blackboard — everyone reads everyone, every tick. Unrealistic; the performance ceiling. |
| `B` | Local radius broadcast — only peers within `comm_radius`, optionally requiring line of sight through walls. |
| `C` | Gossip on top of B — agents also relay each other's *believed* global best, so a good reading travels multiple hops over successive ticks without anyone having global range. Default. |

---

## The field

```
field(x, y) = T_max * exp(-geodesic_distance((x,y), source) / decay_rate) + N(0, noise_std)
```

Walls have no defined value. Noise is resampled per read, so the gradient is never
perfectly smooth.

---

## Layout

| File | Owns |
|---|---|
| `grid.py` | Walls, connectivity validation, BFS distance maps, geodesic distance |
| `field.py` | Hidden source placement, field values, per-read sensor noise |
| `agent.py` | Per-agent state, sensing, messaging, PSO scoring, movement |
| `simulation.py` | Orchestration, the four comm modes, metrics, CSV export |
| `visualize.py` | Live matplotlib animation — heatmap, agents, comm links. Only entry point. |
| `swarm_agent_project_plan.md` | Full spec. Source of truth for algorithms and parameters. |
| `AGENTS.md` | Working rules for AI coding agents on this repo |
| `docs/` | Literature tables and the project proposal |
| `docs/archive/` | Superseded research direction — see *History* below |

Modules import each other by bare name, so run everything from the repo root.

---

## Running it

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # numpy, matplotlib

# live animation
.venv/Scripts/python visualize.py
```

Headless, for metrics:

```python
from simulation import Simulation

sim = Simulation(
    grid_width=30, grid_height=30,
    wall_density=0.15,
    num_agents=8,
    communication_mode="C",     # "none" | "A" | "B" | "C"
    comm_radius=5.0,
    decay_rate=8.0,             # see Known issues
    seed=3,
)
metrics = sim.run(max_ticks=200)
sim.export_metrics_csv("metrics.csv")
print(metrics["convergence_tick"], metrics["convergence_agents"])
```

Every tunable — grid size, wall density, `T_max`, `decay_rate`, `noise_std`,
`num_agents`, `comm_radius`, `walls_block_comms`, the PSO weights `w`/`c1`/`c2`/`g`,
`epsilon` and its decay, 4- vs 8-connectivity — is a keyword argument on
`Simulation.__init__`. `seed` makes walls, source placement and agent RNG reproducible.

---

## Known issues

- **`decay_rate` defaults to `1.0`, which makes the simulation do nothing.** The field
  is `T_max*exp(-d/decay_rate)`; at `1.0` the reading is effectively zero more than two
  cells from the source, so there is no gradient and not one agent arrives, in any mode.
  Measured (mode C, `max_ticks=200`, `decay_rate=8.0`, 30x30, 8 agents): seeds 2/3/4
  converge 7, 6 and 8 agents; seed 1 converges none. The default is left alone rather
  than silently retuned, in case recorded results depend on it.
- **Convergence does not hold at the plan's default 50x50 grid.** Measured (15 agents,
  `comm_radius=7`, `max_ticks=500`): `decay_rate` 1.0 and 5.0 arrive zero agents in both
  mode `none` and mode `C`; `decay_rate=15.0` arrives one agent in mode C and zero in
  `none`. So raising `decay_rate` is necessary but not sufficient — either the tick
  budget, `comm_radius`, `epsilon` decay or the PSO weights need tuning at that scale
  before any mode comparison at 50x50 means anything.
- **Slow.** `Agent.decide_and_move` runs two full-grid BFS passes per agent per tick.
  A 30x30 / 8-agent / 200-tick run takes ~10s; 50x50 with 15 agents does not finish
  quickly. The fix `AGENTS.md` already prescribes — cache one BFS map per unique target
  per tick and let every agent look up from it — is not implemented yet.
- No tests, and no CLI for parameter sweeps.

---

## History

This repository was previously aimed at multi-agent **LLM** failure detection and
recovery routing. That direction was dropped after a literature audit found its four
claimed contributions already published. The proposal, the SOP, the re-aimed v2 plan
and the audit itself are preserved in `docs/archive/` for reference. Nothing in the
code here relates to it.
