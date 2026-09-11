# Environment — grid and scalar field

## Purpose

Defines the search problem: where agents can walk, and what they can smell. Two
files, `swarm/grid.py` and `swarm/field.py`, with no knowledge of agents or communication.

## Location

- `swarm/grid.py` — `Grid`, `generate_sparse_walls`, `line_of_sight`
- `swarm/field.py` — `ScalarField`, `choose_distant_source`, `default_decay_rate`

## Architecture

### Grid

Walls are stored as a set of coordinates; every other in-bounds cell is free.
Walls are **immutable for the lifetime of the grid**, which is what makes the
distance cache correct.

`Grid.__init__` rejects any layout whose free space is not fully 4-connected, so
no agent can be spawned into a sealed pocket. `generate_sparse_walls` resamples
until it finds a connected layout, and gives up after 1000 attempts rather than
looping forever at a density that has no connected layout.

`bfs_distances(start)` returns the geodesic distance from `start` to every
reachable free cell, **memoised per start cell**. This is the hot path: agents
call it for their personal best and believed best every tick. Before it was
cached, a single 50x50 run did not finish in two minutes.

The returned dict is the live cache entry, not a copy. Callers must not mutate it.

`geodesic_distance(a, b)` is a lookup into that cache, not a separate search.

`line_of_sight(grid, a, b)` walks the dominant axis of the segment and tests the
nearest cell at each step, endpoints included. It lives here because both
`swarm/simulation.py` (who can hear whom) and `swarm/visualize.py` (which links to draw) need
it, and two separate copies had already drifted apart and both had bugs.

### ScalarField

The noiseless value at a cell is `t_max * exp(-geodesic_distance / decay_rate)`.

Distance is geodesic, not Euclidean, so a cell on the far side of a wall reads
cold even when it is physically close — walls bend the gradient instead of being
invisible to it. Every reading an agent takes adds `N(0, noise_std^2)`.

The distance map from the source is computed once at construction.

## Configuration

| Parameter | Default | Note |
|---|---|---|
| `t_max` | 100.0 | value at the source |
| `decay_rate` | `max(w, h) / 3` | see below |
| `noise_std` | 2.0 | sensor noise, one draw per reading |
| `p_wall` | 0.15 | wall density |

`decay_rate` **must scale with the grid**. It sets the length over which the
field is informative. At the previous hardcoded 1.0 the reading was
indistinguishable from noise more than two cells from the source, so there was no
gradient anywhere and no condition converged — the simulation ran cleanly and
measured nothing. `default_decay_rate` returns `max(w, h) / 3`, which puts the
far corner of an open grid at `t_max * exp(-6)`.

This creates two regimes, and both are wanted. Inside roughly 20 cells the
per-step gradient (about 1.8 at d=20) exceeds the noise (2.0), so an agent can
climb. Beyond that the gradient is buried and an agent can only wander or be told
where to go — which is the regime where communication is the only thing that
works, and therefore where the failure modes matter.

`choose_distant_source` places the source at least `min_fraction` of the way
across the reachable map from the swarm's start cell. Without it the source could
spawn beside the swarm, every condition converged within a couple of ticks, and
no difference between conditions was visible.

## Important constraints

- `field.source` and `field.distance_to_source` are **ground truth, for metrics
  and rendering only**. An agent that reads either is not solving the problem.
- Walls must never change after construction, or `bfs_distances` returns stale
  maps with no error.
- `ScalarField` draws noise from its own seeded generator, and each `Agent` from
  its own. Global `random` state does not reproduce a run.

## Testing

`tests/test_swarm.py`, the `grid` and `field` sections: connectivity enforcement,
rejection of a split grid, geodesic-not-Euclidean distance, walls bending the
gradient, cache consistency, line of sight, seed reproducibility, and that the
source is placed far from the start.

## Change history

- BFS distance maps memoised on the `Grid`; the duplicate connectivity search and
  the duplicate second BFS inside `geodesic_distance` removed.
- `line_of_sight` consolidated here from two divergent, buggy copies.
- `decay_rate` default changed from a fixed 1.0 to `max(w, h) / 3`.
- Source placement constrained to be far from the swarm start.
- Field and wall generation moved off global `random` onto seeded generators.
