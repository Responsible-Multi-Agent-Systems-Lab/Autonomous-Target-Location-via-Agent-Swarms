# Coordination Failure in Multi-Agent Search

A swarm of agents on a walled 2D grid hunts a hidden **source** cell — think a
fire, a gas leak, a heat signature — using nothing but the noisy scalar field
reading at the cells it can touch, plus whatever its peers tell it.

No agent is ever given the source position. No central controller has global
vision. Convergence has to emerge from local sensing, local movement and
peer-to-peer messages.

Communication makes such a swarm roughly three times faster. It also gives one
agent's error a route into everybody else's belief. **This project measures which
communication topology buys the most speed for the least exposure**, by injecting
one fault at a time into a swarm that otherwise works.

![results](progress/results.png)

## The result in one paragraph

The two topologies that relay hearsay — a global blackboard and local gossip —
are the fastest when healthy and the most fragile when faulted. Delayed messages
take them from 100% convergence to 30% and 35%; a single lying agent takes them
to 65% and 70%. The topology that broadcasts **only first-hand observations** is
untouched by delay (100%), resists the liar best (85%), and is the *fastest* of
all in the healthy case.

The reason is that relaying a claim separates it from the only agent able to
falsify it. An agent can correct a cell's reading only by standing on it and
measuring it, and for that correction to stick it must reach its peers before
they re-assert the old value. When peers relay hearsay they are all holding
un-retracted copies, so the correction races its own echo — and any delay at all
makes it lose permanently. Measured: the swarm's peak claim falls 15 times per
200 ticks with no delay and **exactly zero times with a one-tick delay**.

Full write-up with the numbers, the mechanism and the limits: **[`progress/`](progress/)**.

**These fault numbers are out of date.** They were measured with every agent
starting on one shared cell, before agents started at spread stations, before
the field got a gradient cutoff and before agents explored on flat ground. They
have not been re-run. Fault-free, on a 40x40 grid with 12 agents over seeds 1-8
(600-tick cap), the total ticks to converge are: `A` 931, `C` 4009, `B` 4360,
`none` 4773. Only `A` reliably brings the swarm in: once one agent stands at the
source, everyone hears it the next tick. `B` and `C` reach only agents within
radio range of the finder or of a relay.

## Running it

Python 3.11+, `numpy` and `matplotlib`. Run from the repository root.

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"

.venv/Scripts/python -m pytest -q                        # 77 tests
.venv/Scripts/python -m swarm.sweep --seeds 20 --jobs 8  # the experiment -> results/
.venv/Scripts/python start.py --seed 3                   # the live view in the browser, from any Python
.venv/Scripts/python -m swarm.web --comm C --failure byzantine --n-faulty 2

# agents start grouped around stations spread over the grid, fixed by --seed
.venv/Scripts/python -m swarm.web --comm A --failure none --n-faulty 2 --agents 12 --seed 4
```

`python -m swarm.sweep --help` and `python -m swarm.web --help` list every knob.

The live view has a control panel for every input of a run: communication mode,
fault and its severity, number of faulty agents, fault start, agent count, comm
radius, energy costs and spawn placement. Slider changes restart the run when
the slider is released. "Compare with" runs a second mode, or all four, on the
same seed; that is a picture of one map, not a result. Pause, Step and Speed
control playback. Add `--compare B` or `--compare all` to start in that view.
Drag the star to move the source, and pick "click map to place" to spawn the
swarm around a clicked cell. The page opens at http://127.0.0.1:8765/; the
Python process runs every tick and the page only animates between ticks it was sent.

Each step costs energy, and each transmission costs the sender energy per
listener in range, even if the message is lost. Energy is measured only: it never
stops an agent, and `--move-cost` and `--message-cost` set it on both CLIs.

## How it works

### The world

`swarm/grid.py` holds walls and 4-connected free space, validated to be fully
connected, with BFS geodesic distance maps memoised per cell.

`swarm/field.py` puts a hidden source somewhere far from the swarm's start and defines

```
value(cell) = t_max * exp(-geodesic(cell, source) / decay_rate) + N(0, noise_std²)
```

Distance is **geodesic, not Euclidean**, so a cell just past a wall reads cold
and walls visibly bend the gradient. `decay_rate` scales with the grid, which
creates two regimes on purpose: near the source an agent can climb the gradient,
and further out it is buried in noise and only communication helps. Beyond
`gradient_fraction` (default 0.1) of the grid's longer side from the source, the
field reads zero plus noise.

### The agent

An agent knows three things and nothing else: noisy readings of its own cell and
its neighbours, its own history of those readings, and the messages it receives.

Each tick it senses, exchanges claims, then scores every free neighbour and steps
to the best:

```
score(n) =  w  * momentum(n)                  # continuing the previous direction
         +  c1 * pull_pb * toward_pb(n)       # distance saved toward own best
         +  c2 * pull_bb * toward_bb(n)       # distance saved toward believed best
         +  g  * sensed(n)                    # its own noisy reading of n
```

`toward_*` is the distance the step *saves*, in {-1, 0, +1}, rather than a
`1/(1+d)` proximity — the reciprocal form is flat enough at range that sensor
noise outvotes it. `pull_*` switches the attraction off unless the target is
elsewhere and meaningfully better, without which an agent is pinned to its own
starting cell, which is its own first personal best.

An agent whose own reading is below `signal_threshold` (default 6, three noise
standard deviations) has no gradient to follow, so it explores, with the search
mode chosen by `--search`: `bfs`, `dfs`, `least`, `levy` or `random`. It stops
exploring when it reads signal itself, or when it hears a claim of at least
`found_fraction` (default 0.9) of `t_max`, meaning a peer is standing at the
source. It then walks to that cell. Weaker claims are ignored from flat ground,
because a noise peak followed by everyone herds the whole swarm onto an empty
cell. Agents decide all of this from readings and messages only, never by asking
the field how far the source is.

Readings are averaged per cell, and measuring a cell you are standing on
overrules hearsay about it, **downward included**. Without that, beliefs can only
ratchet up and one lucky noisy reading becomes permanent swarm dogma.

### The four communication modes

| Mode | Who hears it | What is said |
|---|---|---|
| `none` | nobody | baseline |
| `A` | everyone | best claim known, **including hearsay** |
| `B` | within radius and line of sight | **only own measurements** |
| `C` | within radius and line of sight | best claim known, **including hearsay** |

`B` and `C` differ by one flag, and that flag turns out to be the whole story.

### The five faults

One per stage of sense → communicate → move, so an effect can be attributed to a
stage. `silent` (an agent crashes), `biased` (a sensor offset), `byzantine` (an
inflated broadcast), `stale` (delayed delivery), `lossy` (dropped delivery), plus
`none` as the control.

## Layout

```
swarm/
  grid.py         walls, connectivity, memoised geodesic distance, line of sight
  field.py        the hidden source and the scalar field
  agent.py        sensing, belief revision, messages, the movement rule
  failures.py     the fault injection layer
  simulation.py   the tick, the four comm modes, the metrics
  sweep.py        headless experiment runner -> CSV
  web.py          live view server: runs the simulation, streams each tick to the page
  web.html        live view page: canvas map, control panel, charts, side-by-side comparison
  visualize.py    GIF export (--save)
start.py          launches the live view under the project venv
tests/            77 tests
progress/         the write-up, the figure, and what changed
results/          sweep output
docs/             literature tables, the proposal, and the original design plan
docs/archive/     an abandoned earlier direction, kept for reference only
pyproject.toml    dependencies, dev extra, pytest configuration
```

## Reading the metrics

Everything measured reads the true source position; **no agent ever does**.

- `n_arrived` — agents within `arrival_radius` geodesic cells of the source
- `belief_error` — how far the swarm's strongest claim is from the source
- `misled_agents` — how many agents end up believing somewhere wrong
- `cells_explored` — union of cells any agent has visited
- `energy_used` — total cost of steps and transmissions so far; measured only, it
  never limits an agent

Convergence is judged against agents still **active**: a crashed agent cannot
arrive, so counting it in the denominator would make crash faults unconvergeable
by arithmetic rather than by coordination.

A seed fixes the walls, the source, the start cell, every agent's RNG and which
agents are faulty, so conditions are compared **paired by seed**. Comparing across
seeds measures the map, not the condition.
