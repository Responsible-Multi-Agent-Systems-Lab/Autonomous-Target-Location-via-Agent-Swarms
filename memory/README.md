# memory/ — component knowledge

Read the file for a component before changing that component. These describe how
things work now and why they are shaped that way; `.harness/` holds current
status and open work.

| File | Covers | Read before |
|---|---|---|
| `environment.md` | `swarm/grid.py`, `swarm/field.py` — walls, geodesic distance, the scalar field, source placement | touching the map, the distance cache, the field shape, or `decay_rate` |
| `agent.md` | `swarm/agent.py` — sensing, belief revision, messages, the movement scoring function | touching how agents decide, what they know, or the PSO weights |
| `failures.md` | `swarm/failures.py` — the fault taxonomy and where each one hooks in | adding or changing a fault, or interpreting a condition's result |
| `experiments.md` | `swarm/simulation.py`, `swarm/sweep.py`, `swarm/visualize.py` — the tick, comm modes, metrics, the sweep | changing the loop, adding a metric, or running an experiment |

## When to add a file

Add one when a new component is substantial enough that a future session should
read about it before touching it. A helper function, a single bug or a batch of
notes belongs in the relevant existing file. Update this index whenever a file is
added, renamed, merged or removed.

## What does not belong here

- Current status, open bugs, next steps → `.harness/STATE.md`
- Why a choice was made and what would reverse it → `.harness/DECISIONS.md`
- A reusable lesson from something going wrong → `.harness/MISTAKES.md`
- Experiment results → `progress/` and `results/`
