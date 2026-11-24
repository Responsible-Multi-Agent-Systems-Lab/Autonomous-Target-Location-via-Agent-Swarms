# gpt.md — project context for an outside reviewer

Read this before commenting on anything in this repository. It states what the
project is, what has been built and measured, and what is still open.

## What this project is

A controlled study of **coordination failure in multi-agent search**.

A swarm of agents searches a walled 2D grid for a hidden source — think a fire or
a gas leak — using only noisy local sensing and peer-to-peer messages. No agent is
ever told where the source is, and there is no central controller. Faults are
injected into exactly one stage of the agent loop at a time, and the experiment
measures which communication topology degrades gracefully under which fault.

The simulation is the instrument. The comparison between topologies is the product.

The question it answers: communication makes a swarm faster, but it also gives one
agent's error a route into everybody else's belief. Which topology buys the most
speed for the least exposure?

### The four communication topologies

| mode | what it does |
|---|---|
| `none` | no communication, the baseline |
| `A` | global blackboard — every agent hears every agent |
| `B` | local broadcast of **own observations only**, within radius and line of sight |
| `C` | gossip — **relayed beliefs**, within radius and line of sight |

The `B`/`C` distinction is the load-bearing one. `B` cannot spread a claim beyond
the agents that can hear its author; `C` can carry it across the whole swarm.

### The five injected faults

One per stage of sense → communicate → move, so an effect can be attributed to a
stage.

| fault | stage | what breaks |
|---|---|---|
| `silent` | all | an agent crashes and stops participating |
| `biased` | sense | an agent's sensor carries a constant additive offset |
| `byzantine` | communicate | an agent broadcasts an inflated reading |
| `stale` | communicate | messages arrive `delay` ticks late |
| `lossy` | communicate | messages are dropped with probability `p` |

### Ground rules that constrain the design

- Agents may not read `field.source` or `field.distance_to_source`. Those exist for
  metrics and rendering only. Everything an agent knows arrives through `sense()`
  or `receive()`.
- Distances are BFS geodesic, never Euclidean, so walls visibly bend the gradient.
- A `seed` fully determines a run: walls, source, start cell, agent RNG, and which
  agents are faulty. Conditions are always compared **paired by seed**.
- No fault-tolerance mechanisms. This project measures how failures propagate; it
  does not propose defences. Belief revision on direct measurement exists only
  because without it no condition converges at all.
- Python 3.11+, standard library plus `numpy` and `matplotlib`. Nothing else.

## Layout

```
swarm/grid.py         walls, connectivity, memoised BFS geodesic distance, line of sight
swarm/field.py        hidden source, t_max*exp(-geodesic/decay) + Gaussian noise
swarm/agent.py        local sensing, running-mean estimates, belief revision,
                      Message, PSO-style movement scoring
swarm/failures.py     the five faults plus the control
swarm/simulation.py   the tick, the four comm modes, metrics
swarm/sweep.py        headless sweep CLI, writes CSV
swarm/visualize.py    live animation / GIF CLI
tests/test_swarm.py   pytest suite, 37 tests
progress/             write-ups, figures, animations
results/              sweep CSVs
```

Run from the repository root, inside `.venv`:

```bash
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m swarm.sweep --seeds 20 --jobs 8
.venv/Scripts/python -m swarm.sweep --demo --comm C --failure byzantine --seed 3
.venv/Scripts/python -m swarm.visualize --comm C --failure byzantine --n-faulty 2
```

## What has been done so far

The work fell into two halves, in this order.

**Repair.** The simulation as inherited found the target zero times, in every
configuration. Ten separate defects were found and documented, each alone
sufficient to prevent success — including a field decay default that flattened the
gradient to noise, and an unconditional crash when the start cell was a wall.
`progress/changes.md` lists them.

**The study.** With a converging baseline, the actual experiment: inject one fault
at a time, sweep every (topology, fault, seed) cell headlessly, and run the whole
thing at two scales to check the effect is not an artefact of one grid size.

Completed and verified:

- 37 tests pass. The package installs with `pip install -e ".[dev]"` and imports
  from an arbitrary working directory.
- Healthy baseline, 40x40, 12 agents, seeds 1–8, 600 ticks: all four topologies
  converge 8/8. Median time to converge — `B` 113 ticks, `A` 138.5, `C` 200.5,
  `none` 320.5.
- Sweep A: 480 runs, 40x40, 12 agents, 3 faulty, 600 ticks, in `results/`.
- Sweep B: 480 runs, 50x50, 15 agents, 3 faulty, 900 ticks, in `results/grid50/`.
- Parallel (`--jobs 8`) and serial sweeps return identical results under Windows
  spawn semantics.
- Animations rendered from the real simulation loop, in `progress/media/`; figures
  regenerated from the CSVs by `progress/make_figures.py`.

### The results

Convergence percentage, 20 seeds per cell, at both scales.

| fault | A 40 | A 50 | B 40 | B 50 | C 40 | C 50 |
|---|---|---|---|---|---|---|
| control | 100 | 100 | 100 | 100 | 100 | 95 |
| `lossy` p=0.5 | 100 | 100 | 100 | 100 | 100 | 95 |
| `biased` +30 | 100 | 100 | 95 | 100 | 95 | 95 |
| `silent` 3 crashed | 100 | 95 | 100 | 100 | 100 | 90 |
| `byzantine` x1.5 | **65** | **60** | 85 | 75 | **70** | **65** |
| `stale` d=5 | **30** | **10** | 100 | 100 | **35** | **5** |

The `none` baseline sits at 80 (40x40) and 75 (50x50) for every fault that only
touches messages, as expected — those faults cannot reach an agent that never
listens.

**The headline.** The two topologies that relay beliefs, `A` and `C`, are the
fastest when healthy and by far the most fragile when faulted. `B`, which
broadcasts only first-hand observations, gives up little speed and survives
everything tested. The effect is *stronger* at 50x50, which is what the mechanism
predicts.

**The mechanism**, verified and locked in a test: a relayed belief keeps
circulating after its author has re-measured the cell and lowered its own estimate,
so a correction has to outrun copies of the claim it corrects. Any delay at all
makes the correction lose, and the swarm's collective claim becomes unable to fall.
Retraction counts over 200 ticks, seed 1: `A` 15 retractions at delay 0 and **0**
at delay 1; `C` 10 and **0**; `B` 18 and 14. `stale` at delay=1 is already as
damaging as delay=5 — a cliff, not a curve.

## Known weak points

Worth attacking if you want to find the soft spot in the claim.

- **Mode `C` converges only 95% in the healthy 50x50 control**, with no fault
  injected. That is the same belief lock-in appearing spontaneously, and it is
  unexplained. `C`'s healthy 50x50 performance should not be quoted as 100%.
- **`biased` is a weak fault by construction.** A constant additive offset shifts
  every candidate cell equally, so it cannot change a movement decision and has
  literally no effect under mode `none`. A gradient-distorting sensor fault would
  have to be multiplicative or position-dependent, and is not implemented.
- **`Message.tick` is carried but never read.** It is the obvious hook for
  version-stamped claims, left deliberately unused because defences are a stated
  non-goal.
- **The `Grid` distance cache is unbounded** — one full-grid dict per distinct
  target cell ever queried. Fine at the sizes run, untested on much larger grids.
- **Grid size and agent count were raised together** between the two sweeps
  (40x40 with 12 agents, then 50x50 with 15), so the scale effect is not cleanly
  attributed to size alone.
- `docs/swarm_agent_project_plan.md` is the original spec and predates this
  direction. It is stale; the code and `progress/` are current.

## What is next

1. **Version-stamped claims.** Read `Message.tick` and prefer the newest claim over
   the highest. Falsifiable prediction: it restores `C` to `B`'s robustness under
   `stale` without costing speed.
2. Explain `C`'s 95% healthy control at 50x50 before quoting that number.
3. Introduce faults mid-run (`--onset`) to measure recovery time, not just final
   state. The machinery exists and has never been exercised.
4. Sweep `n_faulty` from 1 to 6 under `byzantine` to find where resistance to a lie
   breaks down.
5. Add a gradient-distorting sensor fault, since `biased` cannot move an agent.
6. Separate grid size from agent count.
