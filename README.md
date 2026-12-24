# What Breaks a Swarm?

**A live demo and testbed for failures in multi-agent search.**
AAMAS 2027 Demonstration Track · BITS Pilani, Hyderabad Campus

Twelve simple agents search a walled grid for a gas leak. Each one senses only the
cells beside it and tells the others what it finds. There is no central controller.
Then three of them fail. Does the swarm still gather at the leak, and how much longer
does it take?

![A healthy swarm beside the same swarm with three liars](docs/live_view.png)

## Run the demo

Python 3.11+. Dependencies are `numpy` and `matplotlib` only. No network is needed.

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"      # on Linux or macOS: .venv/bin/pip

python start.py                             # opens http://127.0.0.1:8765/
```

The healthy swarm runs on the left. The same swarm, on the same map, with the fault
you picked runs on the right. The page has three choices:

| Choice | Options |
|---|---|
| What goes wrong | 3 robots crash, 3 bad sensors, 3 liars, half the messages lost |
| Who hears an agent | everyone, nearby with claims passed on, nearby only |
| Do agents trust what they hear | always, or not about cells they checked themselves |

**New map** draws another map. **Replay** shows the same run again. The bars under the
maps show the measured result over 100 maps for the current choice. The page draws only
what the real simulation streamed to it, at the setting the paper measures.

## The result

How often the swarm gathers at the leak within 600 ticks, in % of 100 maps, with the
median ticks in brackets. 40x40 grid, 12 agents, radio radius 8. A dash in brackets means
the median run never gathered.

| | no messages | `A` everyone hears | `B` nearby, own readings | `C` nearby, passed on |
|---|---|---|---|---|
| healthy | 21 (-) | **98 (93)** | 56 (565) | 57 (556) |
| 3 crash | 17 (-) | 98 (101) | 52 (598) | 55 (574) |
| 3 bad sensors | 8 (-) | 98 (90) | 45 (-) | 46 (-) |
| messages 5 ticks late | 21 (-) | 98 (97) | 56 (567) | 56 (555) |
| half the messages lost | 21 (-) | 98 (94) | 56 (565) | 56 (551) |
| **1 liar** | | **5 (-)** | **30 (-)** | **1 (-)** |
| **3 liars** | 21 (-) | **4 (-)** | **5 (-)** | **0 (-)** |
| 1 liar, agents check claims | | 100 (227) | 59 (457) | 57 (476) |
| 3 liars, agents check claims | 21 (-) | 100 (234) | 60 (505) | 53 (520) |

- **Agents that stop working barely matter. Agents that lie destroy the swarm.** One liar
  in twelve is enough, and a swarm that never talks then does better than one that does.
- **Passing claims on is what spreads the lie.** With one liar, `B` keeps about half of its
  success and `C` keeps almost none.
- **Checking claims restores the swarm, at a cost.** With three liars, `A` gathers on every
  map again, but takes 105 ticks longer on the typical map (95% interval 73 to 149).

That an unchecked lie attracts agents follows from the movement rule. What is measured
here is the size of the damage, how few liars it takes, and the price of recovering. The
check works because the liars keep to one false place; a liar that keeps moving the lie is
not tested.

To reproduce every number (raw rows are in [`paper/data/`](paper/data/)):

```bash
bash paper/run_experiments.sh 100 4         # maps, worker processes
python paper/stats.py paper/data            # paired changes with 95% intervals
```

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
`t_max`, meaning a peer is standing on the source. Measuring a cell corrects the
agent's own belief about it, **downward included**.

By default an agent believes the next claim it hears about that cell all the same, so a
liar that repeats itself wins. With `--verify-claims` an agent ignores claims about cells
it has measured. This is a separate experimental condition, not part of the baseline. It
also changes paths in fault-free runs, because honest claims about checked cells are
ignored too.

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
| `byzantine` | communicate | faulty agents claim to stand on the source, at one false cell at least half the map's longest walk from it; they relay nothing else |
| `stale` | communicate | every message arrives 5 ticks late |
| `lossy` | communicate | every message is dropped with probability 0.5 |

Count, severity and onset are adjustable on the command line.

### Metrics

- **converged**: 80% of *active* agents within `arrival_radius` of the source. A
  crashed agent cannot arrive, so it is not counted against the swarm.
- **median ticks**: median time to gather over *all* runs. Runs that never gather count
  as longer than the cap, so the median is blank when at least half of them fail.
- `n_arrived`, `belief_error` (distance from the swarm's strongest claim to the
  source) and `misled_agents` (agents whose best belief is not at the source, whether
  they were lied to or have found nothing yet) cover active agents only. `cells_explored` and
  `energy_used` cover all agents.

Energy is measured only. It never stops an agent: each step costs `--move-cost`,
and each transmission costs the sender `--message-cost` per listener in range,
even when the message is lost.

**Conditions are compared paired by seed.** A seed fixes the walls, the source,
the start cells, which agents are faulty, and a separate noise and movement stream
for each agent, so a fault in one agent cannot change what another one senses.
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
  web.html        live view page: two maps, three choices, measured bars
  visualize.py    older matplotlib viewer and GIF export (--save)
start.py          launches the live view under the project venv
tests/            pytest suite
paper/            AAMAS 2027 demo paper: LaTeX source, figure, experiment script and data
slides/           presentation deck
progress/         earlier write-up and figures (numbers predate the current code)
results/          earlier sweep output
docs/             literature tables, proposal, original design plan
```

```bash
.venv/Scripts/python -m pytest -q
```

`paper/who-can-hear-the-liar.tex`, `paper/data/sweep_40x40_12a` and `paper/data/radius_*` are an
earlier draft and its data, from before the liar was redefined; do not quote them. The draft
builds with `latexmk -pdf who-can-hear-the-liar.tex` inside `paper/` (ACM `aamas` class,
included).

## Earlier results

`progress/` and `results/` record an earlier study with a different start layout, agent
rule and lying fault. Its numbers do not hold under the current code. Quote the table
above, not those folders.

## Authors

Aryaman Srivastava, Triyansh Agrawal and Jayati Deshmukh, BITS Pilani, Hyderabad
Campus. Code: [Responsible-Multi-Agent-Systems-Lab](https://github.com/Responsible-Multi-Agent-Systems-Lab).
