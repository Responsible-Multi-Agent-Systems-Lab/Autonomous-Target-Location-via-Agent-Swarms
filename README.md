# Who Can Hear the Liar?

**An interactive testbed for communication faults in multi-agent source search.**
AAMAS 2027 Demonstration Track · [paper (PDF)](paper/who-can-hear-the-liar.pdf) · BITS Pilani, Hyderabad Campus

A swarm of agents searches a walled grid for a hidden source, such as a fire or a
gas leak. Each agent has only noisy readings of the cells it can touch, plus what
its peers tell it. Talking makes the swarm faster. It also gives one faulty agent a
route into every other agent's beliefs.

The testbed shows that trade-off on one map, live, and then measures it over many.
Visitors pick one of four communication topologies, inject one of five faults, and
watch all four topologies search **the same map** side by side. A headless runner
turns the same setting into paired statistics over seeds.

![Live view: four topologies on seed 3 while three agents lie](docs/live_view.png)

*Scenario 2, "Who can hear the liar?": three agents (red) broadcast every reading
tripled. Pink rings mark agents lured to a false peak. The blackboard (A) has
already gathered at the source; gossip (C) is still carrying the lie.*

## Run the demo

Python 3.11+. Dependencies are `numpy` and `matplotlib` only. No network is needed.

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"      # on Linux or macOS: .venv/bin/pip

python start.py --seed 3                    # opens the live view at http://127.0.0.1:8765/
```

`start.py` relaunches itself under `.venv`, so it works from any Python. Every
flag of `python -m swarm.web --help` passes through it.

### The five scenarios

The bar at the top of the page runs the demonstration as a guided tour. Each
scenario sets every control, shows a caption that says what to watch, and uses the
paper's setting (40x40 grid, 12 agents, radius 8, seed 3), so the live map matches
the evidence panel.

| Key | Scenario | What the visitor does |
|---|---|---|
| `1` | **Does talking help?** | Bets on which topology gathers first, then watches all four with no fault. |
| `2` | **Who can hear the liar?** | Three agents lie. Bets again, and counts the pink rings per topology. |
| `3` | **Range is everything** | Radio range cut to 4. Drags the radius slider to 16 and watches gossip recover. |
| `4` | **From picture to evidence** | Compares one live run against the 20-seed result for the same fault. |
| `5` | **Spot the liar** | One hidden liar in a gossip swarm, on a fresh random map. Clicks the suspect. |

The page keeps a running score of visitor bets and guesses in the browser.

Open a scenario directly with a hash, for a booth laptop: `http://127.0.0.1:8765/#2`.

| Key | Action |
|---|---|
| `1`-`5` | start a scenario |
| `space` | pause or resume |
| `s` | step one tick |
| `r` | restart with new start cells |
| `p` | presenter mode: hide the control panel, larger type |
| `f` | full screen |

The left panel controls every input of a run: topology, comparison, fault and its
severity, number of faulty agents, fault onset, agent count, radio radius, energy
costs, spawn placement and exploration strategy. Drag the star to move the source.
Pick "click map to place" to spawn the swarm around a clicked cell.

The Python server runs the real simulation and streams each tick to the page as
one JSON line. The page draws only ticks it received. Movement between two ticks
is interpolated for display; the simulation has already decided both endpoints.

## The result

Convergence over 20 paired seeds, % (median ticks among converged runs).
40x40 grid, 12 agents of which 3 faulty, radio radius 8, 600-tick cap.

| Fault | `none` | `A` blackboard | `B` local, own readings | `C` gossip |
|---|---|---|---|---|
| control | 30 (535) | **100 (94)** | 60 (427) | 65 (348) |
| silent | 15 (501) | **100 (98)** | 50 (414) | 50 (388) |
| biased | 5 (368) | **100 (89)** | 40 (419) | 40 (289) |
| byzantine | 30 (535) | **100 (86)** | 55 (407) | 60 (305) |
| stale | 30 (535) | **100 (98)** | 50 (421) | 50 (289) |
| lossy | 30 (535) | **100 (94)** | 50 (410) | 55 (365) |

- The blackboard converges on every seed under every fault, at about 1.5 times the
  energy of `B`. Once one agent stands on the source, every agent hears it the
  next tick.
- The radio-range topologies reach 40-65%. Range decides whether they work at all:
  with no fault, radius 16 lifts gossip from 65% to 90% and `B` only from 60% to
  65%. Radius 4 drops both to 45%.
- Message faults leave `none` identical to its control, as they must.

The raw rows are in [`paper/data/`](paper/data/). To reproduce them:

```bash
.venv/Scripts/python -m swarm.sweep --grid 40 --agents 12 --n-faulty 3 --comm-radius 8 \
    --ticks 600 --seeds 20 --jobs 8 --out paper/data/sweep_40x40_12a
.venv/Scripts/python -m swarm.sweep --grid 40 --agents 12 --n-faulty 3 --ticks 600 --seeds 20 --jobs 8 \
    --comm B C --failure none byzantine --comm-radius 16 --out paper/data/radius_16
```

Use `--comm-radius 4 --out paper/data/radius_4` for the short-range run. The
sweep is deterministic: seed 1 of the first command reproduces the committed rows
exactly.

## How it works

### The world

`swarm/grid.py` holds walls and 4-connected free space, validated to be fully
connected, with breadth-first geodesic distance maps cached per cell.

`swarm/field.py` hides a source far from the swarm's start and defines

```
value(cell) = t_max * exp(-geodesic(cell, source) / decay_rate) + N(0, noise_std²)
```

Distance is **geodesic, not Euclidean**, so a cell just past a wall reads cold.
Beyond `gradient_fraction` (default 0.1) of the grid's longer side from the source
the field is pure noise, so far from the source only communication helps.

### The agent

An agent knows three things: noisy readings of its own cell and its neighbours, its
own history of those readings, and the messages it receives. **No agent ever reads
the source position.** The true position is used only by the metrics and the
drawing.

Each tick it senses, exchanges claims, then scores every free neighbour and steps
to the best:

```
score(n) =  w  * momentum(n)                  # continuing the previous direction
         +  c1 * pull_pb * toward_pb(n)       # distance saved toward own best
         +  c2 * pull_bb * toward_bb(n)       # distance saved toward believed best
         +  g  * sensed(n)                    # its own noisy reading of n
```

Below `signal_threshold` (three noise standard deviations) an agent has no
gradient to follow, so it explores (`bfs`, `dfs`, `least`, `levy` or `random`)
until it reads signal itself or hears a claim of at least `found_fraction` of
`t_max`, meaning a peer is standing on the source. Measuring a cell overrules
hearsay about it, **downward included**; without that, one lucky noisy reading
becomes permanent swarm dogma.

### Four communication topologies

| Mode | Who hears it | What is said |
|---|---|---|
| `none` | nobody | baseline |
| `A` | everyone | best claim known, **including hearsay** |
| `B` | within radius and line of sight | **only own measurements** |
| `C` | within radius and line of sight | best claim known, **including hearsay** |

`B` and `C` differ by one flag: whether relayed claims are forwarded.

### Five faults, one stage each

Each fault corrupts exactly one stage of sense → communicate → move, so an effect
can be attributed to a stage.

| Fault | Stage | Effect |
|---|---|---|
| `silent` | all | faulty agents crash at onset |
| `biased` | sense | faulty agents read every cell +30 |
| `byzantine` | communicate | faulty agents broadcast readings x1.5 |
| `stale` | communicate | every message arrives 5 ticks late |
| `lossy` | communicate | every message is dropped with probability 0.5 |

Count, severity and onset are adjustable in the live view and on the command line.

### Metrics

- **converged**: 80% of *active* agents within `arrival_radius` of the source. A
  crashed agent cannot arrive, so it is not counted against the swarm.
- `n_arrived`, `belief_error` (distance from the swarm's strongest claim to the
  source), `misled_agents`, `cells_explored`, `energy_used`.
- **lured** (live view only): agents whose best belief overstates the true field by
  at least `signal_threshold`, at a cell away from the source. A noise peak or a
  lie, never honest progress up the gradient.

Energy is measured only. It never stops an agent: each step costs `--move-cost`,
and each transmission costs the sender `--message-cost` per listener in range,
even when the message is lost.

**Conditions are compared paired by seed.** A seed fixes the walls, the source,
the start cells, every agent's random stream and which agents are faulty.
Comparing across seeds measures the map, not the condition.

## Layout

```
swarm/
  grid.py         walls, connectivity, cached geodesic distance, line of sight
  field.py        the hidden source and the scalar field
  agent.py        sensing, belief revision, messages, the movement rule
  failures.py     the fault injection layer
  simulation.py   the tick, the four topologies, the metrics
  sweep.py        headless experiment runner -> CSV
  web.py          live view server: runs the simulation, streams each tick
  web.html        live view page: maps, scenarios, games, evidence, charts
  visualize.py    GIF export (--save)
start.py          launches the live view under the project venv
tests/            80 tests (pytest)
paper/            AAMAS 2027 demo paper: LaTeX source, figure, data behind its table
slides/           presentation deck
progress/         earlier write-up and figures (numbers predate the current code)
results/          earlier sweep output
docs/             literature tables, proposal, original design plan
```

```bash
.venv/Scripts/python -m pytest -q
```

The paper builds with `latexmk -pdf who-can-hear-the-liar.tex` inside `paper/` (ACM `aamas` class,
included).

## Earlier results

`progress/` and `results/` record an earlier study in which every agent started on
one shared cell. Its headline, that relay topologies collapse under delayed
messages, does **not** hold under the current code: in the table above, `A`
converges on every seed under `stale`. Quote the table above, not `progress/`.

## Authors

Aryaman Srivastava, Triyansh Agrawal and Jayati Deshmukh, BITS Pilani, Hyderabad
Campus. Code: [Responsible-Multi-Agent-Systems-Lab](https://github.com/Responsible-Multi-Agent-Systems-Lab).
