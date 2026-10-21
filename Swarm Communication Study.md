Swarm search study · no faults

# Which communication mode finds the source fastest?

Twelve agents search a 40×40 walled grid for a hidden heat source. The same 50 maps were run under each of the four communication modes, with no faults injected. Every comparison below is paired by seed, so each mode faced exactly the same map, source and start cells.

200 runs4 modes × 50 seeds12 agents, edge starts600 tick limitcomm radius 8

## Result at a glance

## Conclusions

1. **Communication makes the search faster, not more reliable.** Silent agents still found the source on all 50 maps; they just took a median of 141 ticks. Every talking mode cut that time, so the benefit of messaging is speed.
2. **Mode A (everyone hears everyone) is the fastest by a wide margin, and the most consistent.** Median 48 ticks, about 3.3× faster than silence, and faster than B and C on every one of the 50 maps. Its slowest run (71 ticks) beat the median of every other mode.
3. **Local modes B and C are equally fast when they work.** Both have a median of 76 ticks, about 1.7–1.8× faster than silence. On paired maps B was faster 23 times, C 21 times, with 6 ties: no real speed difference.
4. **Mode C is the only mode that failed.** It missed convergence on 4 of 50 maps (seeds 14, 15, 18, 19), with no fault injected. B, which differs from C by one setting, never failed.
5. **The cause is an echo chamber, not bad luck.** In the failures inspected (seeds 14 and 18), a group of agents cut off from the rest by distance kept passing an inflated noisy reading around among themselves, so none of them could correct it. Because C relays what it hears, a lucky reading outlives the measurement that produced it. This is the same weakness the fault experiments target, appearing here without any fault.

## How quickly the swarm gathers

Average number of agents inside the arrival zone (within 3 steps of the source) at each tick, across the 50 maps. A run counts as converged once 10 of the 12 agents are there.

Agents at the source over time

Mean over 50 seeds per mode

A has nearly every agent at the source by tick 70. B and C rise together for the first 100 ticks, then C levels off at 11.6 because of the stuck groups in its failed runs. The silent swarm climbs slowly and only reaches the line around tick 200.

## Every run, one dot each

Ticks until convergence for all 200 runs. The vertical bar marks each mode's median. Runs that never converged within 600 ticks are drawn as crosses on the right edge.

Ticks to convergence, per seed

Hover a dot to see its seed and the other modes on the same map

The spread matters as much as the median. A sits in a tight band from 38 to 71 ticks. B and C mostly overlap but each has a long tail of slow maps. The silent swarm varies the most, from 76 to 490 ticks, because a lone agent only finds the source by wandering into its heat.

## Summary table

| Mode | Converged | Median tick | Middle half | Fastest | Slowest | Speed vs silent | Map explored |
| --- | --- | --- | --- | --- | --- | --- | --- |

"Speed vs silent" is the median, over maps where both converged, of silent ticks ÷ mode ticks on the same map. "Map explored" is the mean number of distinct cells visited, out of about 1,360 free cells. Talking swarms explore less because they stop searching once someone reports the source.

## Head to head on the same map

For each pair of modes, how many of the 50 maps each one solved first. A run that never converged counts as a loss.

| Comparison | First wins | Second wins | Ties | Median speed-up |
| --- | --- | --- | --- | --- |

## Why mode C failed on 4 maps

In all four failures the swarm as a whole knew exactly where the source was: the strongest claim in the swarm sat on the source itself. In the two failures inspected in detail (seeds 14 and 18), the run still failed because a group of agents never heard that claim. Seed 18 shows it clearly.

1 · Split

Six agents end up around cell (38, 18) on the far side of the map, about 40 steps from the source at (6, 16). They can hear each other but nobody else.

2 · Lucky reading

One of them gets a noisy reading of 11.0 at (38, 18). The true value there is 5.0. It becomes the group's best claim.

3 · Echo

An agent standing on the cell measures about 5 and lowers its belief. On the next exchange it hears 11.0 from its five neighbours and adopts it again.

4 · Stuck

The claim beats their own readings by more than the pull margin, so the group keeps returning to that cell until the 600-tick limit. Only 6 of 12 agents reach the source.

Mode B cannot get stuck this way. An agent there only reports what it measured itself, so once the agent on the cell measures it properly, the inflated claim disappears. Mode A avoids it because the strongest claim in the swarm reaches every agent at once, wherever they are.

## Method

- **Movement:** each tick an agent scores its four neighbours on sensed heat, a pull toward its own best cell and toward the best cell it has been told about, and a small bonus for keeping direction, then steps to the best. Wall-aware distances come from BFS. Early on it sometimes steps at random (20%, decaying to 2%).
- **Modes:** *none*, no messages. *A*, every agent hears every agent and passes on the best claim it knows. *B*, agents within 8 cells and line of sight hear each other and report only their own measurements. *C*, same reach as B, but agents pass on the best claim they know, including what they heard.
- **Setup:** 40×40 grid with 15% walls, 12 agents on distinct random edge cells, source placed far from every start, sensor noise σ = 2, 600-tick limit, convergence when 10 of 12 active agents are within 3 steps of the source.
- **Pairing:** seeds 1–50. A seed fixes the walls, source and start cells, so each mode is compared on the same 50 problems.
- **Reproduce:** `python -m swarm.sweep --failure none --seeds 50 --jobs 8 --ticks 600 --grid 40 --agents 12 --out results/study_50seeds`

## Limits of this study

- No faults were injected. These results describe the healthy swarm only.
- One grid size, one swarm size and one radio range. A shorter radio range would likely isolate more groups and raise C's failure rate; that was not tested.
- Message counts are not compared fairly here: runs kept going after convergence, and gathered agents all hear each other, so B and C end up sending nearly as many messages as A.
- The project's earlier published findings used a single-corner start. Starting agents on random edge cells changes the picture, most visibly by making the silent baseline reliable (50/50 here).

Generated from results/study_50seeds/runs.csv plus a per-tick rerun of the same 200 seeds.