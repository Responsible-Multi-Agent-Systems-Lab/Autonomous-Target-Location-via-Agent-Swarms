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
you picked runs on the right. Both wait until you click a map to place the leak, or press
**Start**. The panel has these choices, and its **?** button explains each option:

| Choice | Options |
|---|---|
| What goes wrong | liars, crashes, bad sensors, lost messages, late messages |
| How many robots | 3 to 30 in total, and how many of them fail |
| Who hears a robot | everyone, nearby with claims passed on, nearby only, nobody |

In the two nearby modes, rings show how far each robot is heard, lines show who heard whom,
and a shared colour marks robots that pass messages on to each other. Each swarm is
drawn twice: from above, and as a 3D model that turns when dragged.
When every working robot stands at the false leak, that run ends as fooled, and a button
replays the map with robots that check claims for themselves.
The page draws only what the real simulation streamed to it. It opens at the setting the paper
measures, 12 robots with 3 failing; other numbers are for exploring and are not in the table below.

## The result

How often the swarm gathers at the leak within 600 ticks, in % of 100 maps, with the
median ticks in brackets. 40x40 grid, 12 agents, radio radius 8. A dash in brackets means
the median run never gathered.

| | no messages | `A` everyone hears | `B` nearby, own readings | `C` nearby, passed on |
|---|---|---|---|---|
| healthy | 51 (578) | 100 (88) | 72 (334) | 73 (317) |
| 3 crash | 26 (-) | 100 (110) | 50 (-) | 54 (503) |
| 3 bad sensors | 51 (585) | 100 (99) | 71 (378) | 74 (325) |
| messages 5 ticks late | 51 (578) | 100 (92) | 69 (337) | 69 (335) |
| half the messages lost | 51 (578) | 100 (89) | 71 (356) | 70 (333) |
| **1 liar** |  | 10 (-) | 43 (-) | 5 (-) |
| **3 liars** | 51 (578) | 8 (-) | 5 (-) | 0 (-) |
| 1 liar, agents check claims |  | 99 (211) | 68 (405) | 77 (373) |
| 3 liars, agents check claims | 51 (578) | 99 (232) | 71 (401) | 76 (358) |

- **With everyone connected, broken agents only slow the swarm down.** Crashes, bad sensors,
  late and lost messages all leave `A` at 100%. Three crashes cost a median of 12 ticks.
- **One liar in twelve destroys it.** `A` falls from 100% to 10%, far below the 51% of a swarm
  that never talks.
- **Crashes do hurt a poorly connected swarm.** With three crashes `B`, `C` and swarms that
  never talk lose 19 to 25 points, because fewer agents are left to find the leak and fewer spares to gather at it.
- **Passing claims on is what spreads the lie.** With one liar, `B` still gathers on 43% of
  maps and `C` on 5%.
- **Checking claims restores the swarm, at a cost.** With three liars, `A` gathers on 99% of
  maps again, but takes 136 ticks longer on the typical map (95% interval 92 to 171).

That an unchecked lie attracts agents follows from the movement rule. What is measured
here is the size of the damage, how few liars it takes, and the price of recovering. The
check works because the liars keep to one false place; a liar that keeps moving the lie is
not tested.

**A faulty swarm can still win on a single map.** Search is partly luck. In `A` it is rare:
bad sensors and late messages each win on 1 map of 100, by 2 ticks. On 8 maps the route to the
lie happens to pass the leak, so the swarm finds it early. Read the 100-map numbers, not one map.

**A sensor that reads too high is not a fault for this swarm.** At +30 an agent reports the
source from a few cells away and calls the others sooner: the median in `A` drops from 88 to
81 ticks. The bad sensor above therefore reads 30 too low. The +30 runs are in
`paper/data/sensor_high/`.

To reproduce every number (raw rows are in [`paper/data/`](paper/data/)):

```bash
bash paper/run_experiments.sh 100 4         # maps, worker processes
                                            # or push a tag exp-<name> to run it on GitHub Actions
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
| `biased` | sense | faulty agents read every cell 30 too low |
| `byzantine` | communicate | faulty agents claim to stand on the source, at one false cell at least half the map's longest walk from it; they relay nothing else |
| `stale` | communicate | every message arrives 5 ticks late |
| `lossy` | communicate | every message is dropped with probability 0.5 |

Count, severity and onset are adjustable on the command line.

### Metrics

- **converged**: two thirds of the swarm, 8 of 12 agents, within `arrival_radius` of the
  source. The number is the same in every condition. A share of the agents still running
  would ask less of a swarm that lost some.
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
the start cells, which agents are faulty, and separate random draws for each agent and
each tick. So a fault cannot change what another agent senses, and one late message does
not reshuffle the rest of the search.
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
  web.html        live view page: each swarm from above and in 3D, control panel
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
