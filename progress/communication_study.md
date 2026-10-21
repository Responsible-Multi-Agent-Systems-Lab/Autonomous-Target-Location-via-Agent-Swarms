# Communication study — no faults

Which communication mode finds the source fastest when nothing is broken?

200 runs: 4 communication modes x 50 seeds, no fault injected. 40x40 grid, 15%
walls, 12 agents on distinct random edge cells, 600-tick limit, convergence when
10 of 12 agents are within 3 steps of the source. Paired by seed: every mode
faced the same 50 maps, sources and start cells.

The full report with interactive charts is `communication_study.html` (open it
in a browser). Raw rows are in `results/study_50seeds/`.

## Results

| Mode | Converged | Median ticks | Middle half | Fastest | Slowest | Speed vs silent |
|---|---|---|---|---|---|---|
| `none` — no messages | 50/50 | 141 | 119–221 | 76 | 490 | — |
| `A` — everyone hears everyone, relayed claims | 50/50 | **48** | 44–54 | 38 | 71 | **3.25x** |
| `B` — nearby agents, own readings only | 50/50 | 76 | 64–98 | 54 | 237 | 1.79x |
| `C` — nearby agents, relayed claims | **46/50** | 76 | 65–103 | 48 | 195 | 1.74x |

"Speed vs silent" is the median, over maps where both converged, of silent
ticks / mode ticks on the same map.

Head to head on the same map (a run that never converged counts as a loss):

| Comparison | First faster | Second faster | Ties | Median speed-up |
|---|---|---|---|---|
| A vs none | 50 | 0 | 0 | 3.25x |
| B vs none | 47 | 3 | 0 | 1.79x |
| C vs none | 46 | 4 | 0 | 1.74x |
| A vs B | 50 | 0 | 0 | 1.66x |
| A vs C | 50 | 0 | 0 | 1.58x |
| B vs C | 23 | 21 | 6 | 1.00x |

## Conclusions

1. **Communication makes the search faster, not more reliable.** Silent agents
   found the source on all 50 maps, just slowly.
2. **Mode A is the fastest and the most consistent.** It beat every other mode
   on all 50 maps, and its slowest run (71 ticks) beat every other mode's median.
3. **B and C are equally fast when they work.** On paired maps the split is
   23 / 21 / 6 ties.
4. **C is the only mode that failed**, on 4 of 50 maps (seeds 14, 15, 18, 19),
   with no fault injected. B, which differs from C by one flag, never failed.
5. **The failures are an echo chamber.** In all four, the swarm's strongest
   claim sat on the source (belief error 0), yet 3–6 agents ended up believing
   in the wrong cell. In the two inspected in detail (seeds 14 and 18), a group
   out of radio range of everyone else kept relaying a noise-inflated reading
   (11.0 claimed where the true value is 5.0). An agent standing on the cell
   measured it lower, then heard the old claim from its neighbours and adopted
   it again. Mode B cannot do this because only the measuring agent can assert a
   claim; mode A avoids it because the strongest claim reaches everyone.

This is the same mechanism behind the stale-message result in `findings.md`,
appearing here without any fault.

## Limits

- No faults: this describes the healthy swarm only.
- One grid size, one swarm size, one radio range. A shorter range would likely
  isolate more groups and raise C's failure rate; not tested.
- Message counts are not compared: runs continued after convergence, and
  gathered agents all hear each other, so B and C end up sending nearly as many
  messages as A.
- `findings.md` used a single-corner start. With random edge starts the silent
  baseline becomes reliable (50/50 here, 80% there), so the two are not directly
  comparable.

## Reproduce

```bash
.venv/Scripts/python -m swarm.sweep --failure none --seeds 50 --jobs 8 --ticks 600 --grid 40 --agents 12 --out results/study_50seeds
.venv/Scripts/python progress/communication_curves.py curves.json   # per-tick arrival curves for the report's line chart
```
