# Agent — sensing, belief, and the movement rule

## Purpose

One searcher. Reads its own cell and its immediate neighbours, holds a belief
about where the best reading is, exchanges claims with peers, and steps one cell
per tick. `swarm/agent.py`.

## What an agent knows

Only three things, and this list is the contract:

1. Noisy readings of the cell it stands on and the cells adjacent to it
2. Its own history of those readings
3. `Message`s it has received

It does not know where the source is, where other agents are, or what the swarm
as a whole believes.

## Per-tick loop

`sense` → `emit`/`receive` → `decide_and_move`, driven by `Simulation.run_tick`.

### sense

Takes one noisy sample of the current cell and folds it into a **running mean**
for that cell (`_sums` / `_counts`). The agent's estimate of a cell is the mean of
its samples, not the best sample.

This matters more than it looks. The maximum of many noisy samples is biased
upward, and it grows with the number of samples: across 12 agents and 600 ticks
the swarm's "best reading" drifted roughly 7 units above `t_max`, which is enough
to make a cold cell outrank the source permanently.

Then belief revision, in this order:

- If the agent is standing **on** its personal or believed best, direct
  measurement **overwrites** the stored reading, downward as well as upward.
- Otherwise a better estimate replaces the stored best.
- A personal best stronger than the believed best is promoted.

The downward revision is load-bearing. Without it a belief can only ratchet up,
so one lucky reading becomes permanent swarm-wide dogma that no agent has any
mechanism to retract. Mode `C` seed 1 was previously stuck for 600 ticks with all
12 agents camped on a cell 40 cells from the source.

It is also what makes a byzantine claim *falsifiable in principle*: an agent that
walks to the claimed cell will measure it and correct itself. How long that takes
is a result, not an assumption.

### emit / receive

`emit(tick, relay=True)` returns the best claim the agent knows of, including
hearsay. `relay=False` returns only what the agent measured itself. That flag is
the entire difference between comm mode `C` and comm mode `B`.

`receive` adopts any claim stronger than the current belief. An agent has **no
way to verify a claim** — it cannot re-measure a cell it is not standing on — so a
single inflated reading can capture the belief of everyone that hears it. That
vulnerability is the object of study, not a bug.

### decide_and_move

With probability `epsilon`, step to a uniformly random free neighbour. Otherwise
score every free neighbour and take the best, breaking ties at random:

```
score(n) =  w  * momentum(n)        # 1 if continuing the previous direction
         +  c1 * pull_pb * toward_pb(n)
         +  c2 * pull_bb * toward_bb(n)
         +  g  * sensed(n)          # own noisy reading of n, divided by t_max
```

Three details in that expression are each the fix to a specific stall:

**`toward_*` is the distance the step saves** (`d(here) - d(neighbour)`, so in
{-1, 0, +1}), not `1/(1+d)`. The reciprocal form is nearly flat at range — the
difference between d=10 and d=11 is 0.003, against sensor noise of about 0.02
normalised — so noise outweighed the attraction and agents drifted off targets
they were actively trying to reach.

**`pull_*` gates the attraction.** It is 1 only when the target is a different
cell *and* its reading beats the agent's current cell by more than `pull_margin`.
An agent's first personal best is the cell it is standing on, so an ungated
attraction pins the whole swarm in the starting corner forever. The gate also
turns the pull off on arrival, which hands control to the gradient term for local
refinement.

**Tie-breaks are random.** Iteration order over neighbours is a direction bias,
not a decision, and it previously made whole conditions produce identical results.

`epsilon` decays multiplicatively each move toward `epsilon_min`: broad early
exploration, tight late exploitation.

## Configuration

| Parameter | Default | Role |
|---|---|---|
| `w` | 0.2 | momentum; dominates noise, so agents travel in lines and cover ground |
| `c1` | 0.2 | pull toward own best |
| `c2` | 0.5 | pull toward believed best; the channel a fault travels down |
| `g` | 1.0 | weight on local sensing |
| `epsilon` | 0.2 | initial random-move probability |
| `epsilon_decay` | 0.995 | per move |
| `epsilon_min` | 0.02 | floor |
| `pull_margin` | 4.0 | roughly `2 * noise_std`; how much better a target must look |
| `move_connectivity` | 4 | 4 or 8 |

`c2` versus `g` is the exploit/explore balance. Raising `c2` makes the swarm
herd harder and become more vulnerable to a false claim; raising `g` makes agents
trust their own noses over what they are told.

## Important constraints

- Every agent has its own `random.Random`. `Agent(..., seed=None)` is
  non-reproducible by design; `Simulation` derives a distinct seed per agent.
- `bias` passed into `sense` and `decide_and_move` is the injected sensor fault.
  It shifts what the agent believes, never the field itself.
- `active` is set by the simulation each tick. A crashed agent neither senses,
  speaks, nor moves.

## Testing

`tests/test_swarm.py`, the `agent` section: repeated sensing converging on truth,
downward belief revision on direct measurement, adoption of a stronger peer
claim, movement never leaving free cells, and the relay/non-relay emit split.

## Change history

- Gradient term made per-neighbour; it was previously one scalar shared by every
  neighbour and could not rank them.
- Attraction changed from `1/(1+d)` to distance saved, then gated on the target
  being both elsewhere and meaningfully better.
- Readings changed from max-of-samples to a per-cell running mean.
- Belief revision on direct measurement added.
- Per-agent seeded RNG and random tie-breaking added.
- `Message` introduced; peers no longer read each other's attributes directly.
