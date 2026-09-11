# Changes

Every change made this session, why it was needed, and the evidence it was
needed. Grouped by whether it was a defect or an addition.

---

## Part 1 — defects that made the search not work

The previous state of the repository produced **zero arrivals in every
communication mode**. These six defects each independently prevented convergence,
which is why fixing any one of them in isolation changed nothing visible.

### 1. The gradient term could not rank anything

`swarm/agent.py` computed a single `gradient_bonus` scalar and added `g * gradient_bonus`
to every neighbour's score. The same number for every candidate. It shifted all
scores equally and therefore changed no decision — gradient following did not
exist, despite being weighted, tunable and apparently implemented.

**Fixed:** the term is now the agent's own noisy reading *of that candidate cell*,
normalised by `t_max`. Agents sample their immediate neighbours, which is a real
local sensor rather than a lookup.

### 2. The attraction term was flooded by sensor noise

Attraction to a remembered or reported cell used `c * 1/(1+d)`. That function is
nearly flat at range: between a candidate at distance 10 and one at 11 it differs
by **0.003**, against sensor noise of about **0.02** on the same normalised scale.
Agents drifted off targets they were actively trying to reach, because noise
outvoted the term meant to steer them.

Observed directly before the fix: agents holding a believed best 10 cells away,
walking away from it.

**Fixed:** attraction is now the distance the step *saves* — `d(here) - d(next)`,
so in {-1, 0, +1} — which is scale-free and puts every term in the scoring
function on a comparable scale.

### 3. The attraction pinned the swarm to its own starting cell

An agent's first personal best is, necessarily, the cell it is standing on. With
attraction ungated, every neighbour scored `-1` on that term, the swarm never
left the corner, and the fix in (2) made this *worse* by strengthening the term.

Measured at that point: 11 cells explored in 600 ticks.

**Fixed:** attraction applies only while the target is a *different* cell *and*
its reading beats the agent's current cell by more than `pull_margin`
(default 4.0, roughly twice the sensor noise). The gate also switches the pull
off on arrival, handing control to the gradient term for local refinement.

### 4. Beliefs were inflated by noise and could never be retracted

An agent's belief about a cell was the **maximum** of the noisy samples taken
there. The maximum of many noisy samples is biased upward, and the bias grows
with sample count: across 12 agents and 600 ticks the swarm's "best reading"
drifted about 7 units above `t_max`, which is more than enough to make a cold
cell permanently outrank the true source.

Worse, `receive` only ever adopted *higher* readings, so a belief could only
ratchet up. One lucky reading became permanent swarm-wide dogma with no mechanism
to retract it. Mode `C` on seed 1 sat for 600 ticks with all 12 agents camped on a
cell 40 cells from the source, having explored 88 cells.

**Fixed, two parts:**
- Agents keep a **running mean** per visited cell. The estimate of a cell is the
  mean of its samples, which is unbiased.
- **Belief revision on direct measurement:** standing on a cell, an agent's own
  measurement *overwrites* the stored reading, downward as well as upward.

This second part is also what makes a byzantine claim falsifiable in principle —
an agent that walks to the claimed cell corrects itself — which is what makes the
byzantine condition a measurement rather than a foregone conclusion.

### 5. The source could spawn next to the swarm

`ScalarField` chose the source uniformly at random, then the start cell was
chosen independently. On a 30x30 grid with seed 2 they landed adjacent: every
condition converged at **tick 2** and all four modes returned identical numbers.

**Fixed:** the start cell is chosen first, then `choose_distant_source` places the
source at least 60% of the way across the reachable map from it.

### 6. `decay_rate` defaulted to 1.0, leaving no gradient to follow

The field is `t_max * exp(-geodesic / decay_rate)`. At `decay_rate = 1.0` the
reading is indistinguishable from noise more than two cells from the source.
There was no gradient anywhere on the map. The previous session documented this
and deliberately left it, to avoid invalidating results that might have been
recorded against it — reasoning that does not survive the change of question,
because a study of failure needs a control that succeeds.

**Fixed:** `default_decay_rate` returns `max(w, h) / 3`, which puts the far corner
of an open grid at `t_max * exp(-6)`. This creates two regimes on purpose: inside
about 20 cells an agent can climb the gradient; beyond that it is buried in noise
and only communication helps — which is the regime the faults act on.

### 7. The animation was not showing the simulation

`swarm/visualize.py::_advance_tick` called `agent.decide_and_move` directly and **never
called `sim.run_tick()`**. The animation showed agents moving with no sensing and
no communication taking place. The communication links it drew between them were
decoration.

**Fixed:** the visualiser renders a real `Simulation` by calling `run_tick` and
drawing what that produced, marks faulty agents, and reports arrivals against the
agents still active.

### 8. `seed` did not reproduce a run

`Agent`, `ScalarField` and the wall generator all used the global `random` module,
so any interleaving changed every downstream draw.

**Fixed:** each draws from its own seeded generator; `Simulation` derives a
distinct seed per agent. A seed now fixes walls, source, start cell, agent RNG
and which agents are faulty. `test_same_seed_reproduces_the_whole_run` guards it.

### 9. A measurement artifact reported as a finding

Convergence required 80% of the agent **roster** to arrive, while the `silent`
fault freezes 3 of 12 agents. At most 9 of 12 could ever arrive, so `silent`
reported **0/6 convergence in all four modes** — total collapse, and entirely an
arithmetic impossibility.

**Fixed:** convergence is judged against agents still **active**. The real finding
is the opposite of the artifact: crash faults are benign, all modes still
converge 100% among the survivors.

### 10. Arrival was measured circularly

An agent "arrived" when its own noisy self-reported reading passed a threshold —
so an agent that mis-estimated its reading also mis-reported its own arrival.

**Fixed:** arrival is true geodesic distance to the source. All metrics may read
ground truth; **no agent may**. That split is now stated in `CLAUDE.md`.

---

## Part 2 — performance

`Agent.decide_and_move` ran **two full-grid BFS searches per agent per tick**.
Walls never change, so every one after the first was recomputing a known answer.
A 50x50 / 15-agent / 500-tick run did not finish in two minutes.

**Fixed:** `Grid.bfs_distances` memoises per start cell. 2000 lookups on a 50x50
grid now take 4.5 ms. This is what makes a 480-run sweep possible at all. The
duplicated connectivity search and the second BFS inside `geodesic_distance` were
deleted rather than also cached.

`line_of_sight` existed in two copies, in `swarm/simulation.py` and `swarm/visualize.py`. They
had drifted apart and both were wrong — one reached into `grid._walls`, both used
a `range` that excluded the endpoint, neither handled a zero-length segment.
Consolidated into one implementation in `swarm/grid.py`, used by both.

---

## Part 3 — what was added

### `swarm/failures.py`

The fault injection layer, and the reason the project exists. One `FailureModel`
dataclass, five faults plus a control, each corrupting exactly one stage of the
sense → communicate → move loop so that an effect can be attributed to a stage:

| mode | stage | effect |
|---|---|---|
| `silent` | all | an agent crashes and stops participating |
| `biased` | sense | a constant offset on a faulty agent's own readings |
| `byzantine` | communicate | a faulty agent's broadcast reading is inflated |
| `stale` | communicate | every inbox is held back `delay` ticks |
| `lossy` | communicate | each message is dropped with probability `p` |

`assign` picks the faulty agents from its own seeded generator, so the same seed
faults the same agents in every condition and the comparison stays paired.

### Explicit messages

Agents previously read each other's attributes directly, which left nothing for
a fault to corrupt, delay or drop — the entire communicate stage was uninjectable.
Peers now exchange `Message` objects that pass through the failure model.

`Message` carries a `tick` field that is **deliberately never read**. It is the
natural hook for version-stamped claims, which is the obvious defence against the
stale-message finding, and defences are a stated non-goal.

Inboxes are now assembled in full before any delivery. Delivering inside the
assembly loop made position in the agent list a communication channel, so agent 0
saw a different world from agent 11.

### Failure-aware metrics

`belief_error` (how far the swarm's strongest claim is from the source) and
`misled_agents` (how many agents end up believing somewhere wrong) carry most of
the signal in the results. Neither existed; the old metrics could only say how
many agents arrived, which cannot distinguish "slow" from "confidently wrong".

### `swarm/sweep.py`

Headless experiment runner over every (comm mode, fault, seed) cell, parallel
across processes, writing per-run rows and aggregates to CSV and printing a
summary table. 480 runs in about 2 minutes at `--jobs 8`. Also `--demo` for one
run with a per-tick trace.

### `tests/test_swarm.py`

37 tests, covering exactly the properties that were silently wrong: geodesic
distance bending around walls, seed reproducibility, repeated sensing converging
on truth, downward belief revision, each fault doing what it claims, and the two
headline results — that communication beats the silent baseline, and that a delay
destroys retraction for relayed beliefs but not for first-hand ones.

---

## What was deliberately not done

- **No fault tolerance.** The project measures how failures propagate. It does
  not propose defences, and `Message.tick` sits unused for that reason.
- **`decay_rate`, `pull_margin` and the PSO weights were tuned to make a control
  exist**, not swept. Whether the findings survive different weights is open.
- **Only 40x40 was characterised.** `Simulation`'s own defaults are 50x50 and
  have not been swept. No result should be quoted at a size that was not run.
- **The original spec was not rewritten.** `docs/swarm_agent_project_plan.md`
  still describes the old `1/(1+d)` movement rule and the untuned `decay_rate`.
  It is kept as design history; the code and `memory/` are what is current.
