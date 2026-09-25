# Experiments — orchestration, metrics and the sweep

## Purpose

Runs conditions and measures them. `swarm/simulation.py` is one run; `swarm/sweep.py` is the
grid of runs; `swarm/visualize.py` is one run rendered live.

## Location

- `swarm/simulation.py` — `Simulation`, `TickRecord`, `COMM_MODES`, `START_LAYOUTS`,
  `perimeter_anchors`, `perimeter_start_positions`, `scatter_start_positions`
- `swarm/sweep.py` — CLI, `run_one`, `summarise`
- `swarm/visualize.py` — `SwarmVisualizer`, CLI

## Where the agents start

`start_layout="perimeter"` is the default. `perimeter_anchors` returns the four
corners and four edge midpoints, each snapped to the nearest free cell, so a wall
sitting on a corner moves the anchor instead of breaking it; duplicates collapse
on a grid too small to separate eight anchors. `perimeter_start_positions`
shuffles the anchors with the run's seeded RNG, keeps the first `n`, and walks
agents round-robin over them, each taking the nearest free cell no earlier agent
claimed. Placements are therefore distinct, wall-aware and seed-reproducible.

`start_layout="cluster"` is the older behaviour: `scatter_start_positions` puts
every agent within `start_spread` geodesic steps of `Simulation.start_cell`, and
`start_spread=0` collapses that to one shared cell. One test needs the shared
cell, because it measures message relay and not start-position variance.

`start_spread` applies to `cluster` only. `Simulation.start_cell` survives as the
cluster origin and as a deterministic reference; it is not where agents start
under the default layout. `Simulation.start_positions` is the real answer.

Perimeter deployment is not a free speedup to quote against the old tables: it
both spreads the search and shortens it, since a swarm on the whole boundary is
necessarily nearer the source than a swarm in one corner.

## The tick

`run_tick` is strictly sense → communicate → move.

1. Set `active` on every agent from the failure model.
2. Every active agent senses its own cell, with any injected sensor bias.
3. `_exchange`: active agents emit claims, the failure model corrupts them,
   listeners' inboxes are assembled, the failure model applies delay and loss,
   and only then is every inbox delivered.
4. Every active agent scores its neighbours and steps.
5. Measure.

Inboxes are assembled in full before any delivery. Delivering inside the
assembly loop would make position in the agent list a communication channel, so
agent 0 would see a different world from agent 11.

## Communication modes

| Mode | Reach | Content |
|---|---|---|
| `none` | — | baseline, no messages |
| `A` | everyone | relayed belief |
| `B` | radius + line of sight | **own observations only** |
| `C` | radius + line of sight | relayed belief |

`B` versus `C` is the load-bearing distinction and is one flag:
`Agent.emit(relay=...)`. `B` cannot carry a claim past the agents who can hear
its author; `C` can move it across the swarm hop by hop over successive ticks.

## Metrics

Everything in `_measure` and `summary` reads the true source position. **Agents
never do.** Arrival used to be judged by an agent's own noisy self-report, which
is circular — an agent that mis-estimates its reading also mis-reports arrival.

`TickRecord` per tick: `n_arrived`, `n_active`, `mean_distance`, `min_distance`,
`belief_error`, `n_messages`, `cells_explored`.

`summary` per run adds `convergence_tick`, `converged`, `misled_agents`,
`total_messages`.

Two of these carry most of the signal:

- **`belief_error`** — geodesic distance from the source to the cell that the
  agent with the strongest claim believes in. This is the swarm's collective
  wrongness, and it is what a byzantine or stale fault moves.
- **`misled_agents`** — how many agents end up believing in a cell more than
  `arrival_radius` from the source.

**Convergence is judged against agents still active**, not against the roster. A
crashed agent cannot arrive, so counting it in the denominator made the `silent`
condition unconvergeable by arithmetic rather than by coordination — it reported
0/6 across every mode and looked like a dramatic finding.

## The sweep

```bash
.venv/Scripts/python -m swarm.sweep --seeds 20 --jobs 8 --ticks 600 --n-faulty 3
.venv/Scripts/python -m swarm.sweep --comm A B C --failure stale --delay 1 --seeds 8
.venv/Scripts/python -m swarm.sweep --demo --comm C --failure byzantine --seed 3
```

Fault magnitude is exposed on both CLIs: `--inflation`, `--bias`, `--delay`,
`--loss-prob`, plus `--n-faulty` and `--onset`. `--start-layout` switches between
`perimeter` (the default: agents deploy from corners and edge midpoints) and
`cluster` (the older single-origin start). A sweep must hold it fixed — the two
layouts put the source at different distances, so runs under them are not paired.

Writes `runs.csv` (one row per run) and `summary.csv` (aggregated by failure
mode and comm mode) into `--out`, and prints the summary table.

**The unit of comparison is the seed.** A seed fixes the walls, the source, which
perimeter anchors the agents deploy from, every agent's RNG and which agents are
faulty. Comparisons are paired
by seed; comparing across seeds measures the map.

`run_one` is a module-level function taking a plain dict so it can be sent to a
worker process. `--jobs 8` takes the full 480-run sweep to a couple of minutes.

Runs in a sweep use `stop_on_convergence=False`, so every condition gets the same
tick budget and `cells_explored` stays comparable.

## Visualisation

`swarm/visualize.py` renders a real `Simulation` by calling `run_tick` and drawing what
that produced. It previously advanced the agents itself, which meant the
animation showed movement with no sensing and no communication, and the links it
drew were decoration. **It must never advance agents itself**, or the picture
stops being evidence about the thing under study.

`--save out.gif` writes an animation instead of opening a window, switching the
matplotlib backend to Agg. Rendering costs roughly 0.5 s per frame and holds the
frames in memory, so render one at a time and never alongside a running sweep.

An animation is an illustration of an effect, never evidence for it. The seed
behind one must be checked against a headless run of the same configuration
before any caption is written — a seed that shows the effect on average need not
show it in the instance picked.

## Figures

`progress/make_figures.py --runs <runs.csv> --out <png> --subtitle <text>` builds
the two-panel convergence and belief-error figure from a sweep's raw rows. The
belief-error axis scales to the data.

## Important constraints

- Run from the repository root; modules import by bare name.
- Never report a result from one run. Run variance is enormous; that is what
  `swarm/sweep.py` is for.
- A run that exits without an exception has demonstrated nothing. Check that the
  non-trivial outcome occurred and that conditions actually differ.

## Change history

- Communication rewritten to pass explicit `Message` objects through the failure
  model instead of agents reading each other's attributes.
- Arrival switched from self-reported reading to true geodesic distance.
- Convergence denominator switched to active agents.
- `swarm/sweep.py` and its CSV output created; fault magnitude parameters exposed
  on both CLIs.
- `swarm/visualize.py` rewired to drive the real simulation loop, then given
  `--save` for GIF output.
- `progress/make_figures.py` parameterised by results directory and output path.
- Moved into the `swarm` package; entry points are run with `-m`.
