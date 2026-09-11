# Scale check — does the finding survive a bigger grid?

The original sweep ran only at 40x40. That left open the possibility that the
whole result was an artifact of one grid size. This repeats the full sweep at
50x50 with 15 agents and a 900-tick budget, everything else unchanged.

    python -m swarm.sweep --seeds 20 --grid 50 --agents 15 --ticks 900 \
        --n-faulty 3 --jobs 8 --out results/grid50

![50x50 results](results_50x50.png)

## Convergence rate, both sizes (% of 20 seeds)

| fault | A 40 | A 50 | B 40 | B 50 | C 40 | C 50 |
|---|---|---|---|---|---|---|
| control | 100 | 100 | 100 | 100 | 100 | 95 |
| `lossy` | 100 | 100 | 100 | 100 | 100 | 95 |
| `biased` | 100 | 100 | 95 | 100 | 95 | 95 |
| `silent` | 100 | 95 | 100 | 100 | 100 | 90 |
| `byzantine` | 65 | 60 | 85 | 75 | 70 | 65 |
| `stale` | **30** | **10** | **100** | **100** | **35** | **5** |

## It replicates, and the effect grows

Every qualitative claim holds at the larger size, and the central one gets
sharper rather than weaker:

- **Stale messages go from crippling to near-total.** The blackboard falls from
  30% to **10%**, gossip from 35% to **5%**. Mode `B` is unmoved at **100%** in
  both. The swarm's strongest claim under `stale` ends up ~60 cells from the
  source at 50x50, against ~37 at 40x40.
- **The byzantine ordering is unchanged**, with every mode a few points lower:
  `B` still resists best (75%), the two relaying modes still fail worst (60%, 65%).
- **Redundancy still absorbs message loss.** Dropping half of all messages costs
  nothing at either size.
- **Crash faults stay benign** among the surviving agents.

That a larger map makes the relay modes *worse* is what the mechanism predicts. A
bigger grid means more cells, longer distances and more ticks before the swarm
finds real heat, so there is more time for a false consensus to form and more
distance to travel before anyone can stand on the claimed cell and disprove it.
Nothing about the correction race changes; there is simply more of it.

## What this does not establish

- Two sizes are two points. The trend is in the predicted direction but no
  scaling law is claimed.
- `C` loses 5 points in the healthy control at 50x50 (95% rather than 100%),
  which is the same lock-in failure appearing without any injected fault. Worth
  a closer look before quoting `C`'s healthy performance.
- Agent count and grid size were raised together, so their contributions are not
  separated.
