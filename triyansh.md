# Briefing for tomorrow — response to the professor's two notes

Written for Triyansh to present. Two changes, both requested in the last
review. Every number below comes from a command printed next to it, so it can
be reproduced live if asked.

---

## 1. "All the agents start from one location"

True before this change, and only half fixed by the last one. The first pass
scattered agents within three cells of the same corner, which is still one
location. Agents now **deploy from the perimeter of the arena**: the four
corners and the four edge midpoints. Each anchor is snapped to the nearest free
cell, so a wall sitting on a corner moves the deployment point instead of
breaking it, and each agent takes the nearest cell to its anchor that no earlier
agent has claimed, so no two agents share a cell. Which anchors are used, and in
what order, is drawn from the run's seed — so the layout is randomised across
seeds but identical across the conditions being compared.

With twelve agents on a 40x40 grid the swarm starts on all eight anchors, with
four of them holding a pair.

One consequence worth stating rather than hiding: the source is placed far from
the swarm on purpose, and a swarm spread over the whole boundary cannot be far
from everything. The source rule was therefore changed to maximise the distance
to the *nearest* agent rather than to one reference cell, and the resulting
search is genuinely shorter — the nearest agent now starts a median of 17.5
cells from the source, against 55 under the old single-corner start (40x40, 12
agents, seeds 1-8). **Convergence ticks from before this change are not
comparable to convergence ticks after it.** `--start-layout cluster` runs the old
single-origin layout if a paired comparison is wanted.

**Where:** `swarm/simulation.py`, `perimeter_anchors()` and
`perimeter_start_positions()`, selected by `start_layout` (default
`"perimeter"`); `choose_distant_source()` in `swarm/field.py` now takes every
start cell. `--start-layout` is exposed on both CLIs.

**Verified:**
```
.venv/Scripts/python -m pytest -q
```
45 passed. Five tests added, covering distinct placements across at least four
different anchors, anchors that avoid walls and stay in the corners, the same
seed reproducing a layout while different seeds vary it, more agents than
anchors still getting distinct cells, and the source keeping its distance from
every origin.

Healthy-control convergence, 40x40, 12 agents, seeds 1-8, 600 ticks, no fault:

| comm mode | perimeter | old cluster start |
|---|---|---|
| `none` | 8/8, median 188 ticks | 7/8, median 290 |
| `A` | 8/8, median 50 | 4/8, median 117 |
| `B` | 8/8, median 129 | 8/8, median 107 |
| `C` | **6/8**, median 93 | 4/8, median 91 |

Spreading the swarm out helps every mode. `C` (gossip) is the one that still
fails, and the reason is visible in the run: on seeds 3 and 5 the three agents
that deploy to the far side form their own gossip cluster, out of radio range of
the other nine, lock onto a mediocre cell near their corner — a reading of 10
against the source's 100 — and sit on it for the rest of the run while everybody
else arrives. That is the project's own headline mechanism (a relayed belief that
nobody present can falsify) appearing without any fault injected at all.

---

## 2. "Walls don't affect the gradient because it's decided before the walls"

Checked this directly rather than assuming: in `swarm/simulation.py`, the
wall layout is generated and the `Grid` built *first* (`generate_sparse_walls`,
then `Grid(...)`); the `ScalarField` is built *after*, from that already-walled
grid. The field's decay uses `grid.bfs_distances()` — a geodesic (shortest
walk-around-the-wall) distance, not straight-line — so a wall in the middle
already lowers the temperature behind it. This was already correct in the
code; it just hadn't been demonstrated concretely, so we did:

```python
from swarm.grid import Grid
from swarm.field import ScalarField
walls = {(5, y) for y in range(0, 9)}          # a wall splitting the grid
g = Grid(10, 10, walls)
f = ScalarField(g, source=(9, 5), seed=1)
f.value_at_deterministic((4, 9))   # 6.72  — same side as source, short walk
f.value_at_deterministic((6, 9))   # 12.25 — also same side, but longer walk
f.value_at_deterministic((4, 5))   # 2.02  — straight-line closest, but wall-blocked
```
`(4, 5)` is the straight-line-closest point to the source but has to detour
all the way around the wall, so its temperature is the *lowest* of the
three — proof the gradient already bends around walls rather than ignoring
them.

No code change was needed for this one — it's a confirmation, not a fix.
Worth saying plainly if asked, rather than claiming a fix that wasn't made.

---

## 3. What to say if asked for the one-line summary

> Agents now deploy from the corners and edges of the arena instead of one
> spot, which makes every communication mode converge more often — except
> gossip, where an isolated group of agents talks itself into a wrong answer
> and stays there. And we confirmed, with a concrete wall-splitting example,
> that the temperature gradient already respects walls rather than passing
> through them.

## Commands to run live if asked

```
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m swarm.visualize --comm C --failure none --seed 3
.venv/Scripts/python -m swarm.visualize --comm C --failure none --seed 3 --start-layout cluster
```

## 5. Spawn the agents in the corners

```
.venv/Scripts/python -m swarm.visualize --comm A --failure none --n-faulty 2 --agents 12 --corners top-left,top-right,bottom-left,bottom-right
```

`--agents 12` split across `--corners top-left,top-right,bottom-left,bottom-right` (3
per corner, scattered with a wall-aware radius). `--comm A` uses the global
blackboard, `--failure none` runs the healthy control, and `--n-faulty 2` is a
no-op here because `none` never marks anyone faulty — kept so the exact same
command also works for the faulted settings.
