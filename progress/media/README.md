# Animations

All three are the **same map, the same source, the same start cell and the same
seed (6)**, 40x40 with 12 agents over 260 ticks. The only thing that changes is
the communication mode and whether messages are delayed by one tick.

Yellow star is the true source. Agents never see it; it is drawn for the viewer.
Black triangles are what each agent currently believes is the best cell — watch
those, not the agents. Cyan lines are links that actually carried a message.

| file | condition | outcome |
|---|---|---|
| `1_control_C.gif` | gossip, no fault | 12/12 arrive, belief error 0, 140 cells explored |
| `2_stale_C_breaks.gif` | gossip, messages delayed 1 tick | **0/12 arrive, belief error 45 cells, 17 cells explored** |
| `3_stale_B_survives.gif` | first-hand broadcast, same 1-tick delay | 12/12 arrive, belief error 0 |

## What to watch for

In `2_stale_C_breaks.gif` the black triangles collapse onto a single cell early
and then never move again. The swarm has agreed, and it is wrong. Agents walk to
that cell, stand on it, measure that it is cold — and still cannot shift the
consensus, because every peer is rebroadcasting the un-retracted claim faster
than any correction can spread. The exploration front stops advancing: 17 cells
visited in 260 ticks, against 140 for the identical run without the delay.

`3_stale_B_survives.gif` has exactly the same one-tick delay. The triangles keep
moving, because in mode `B` a cell's reading is only ever asserted by the agent
standing on it, so a correction has no stale copy to compete with.

## Regenerating

```bash
python -m swarm.visualize --comm C --failure none  --delay 1 --grid 40 --agents 12 \
    --ticks 260 --seed 6 --interval 50 --save progress/media/1_control_C.gif
python -m swarm.visualize --comm C --failure stale --delay 1 --grid 40 --agents 12 \
    --ticks 260 --seed 6 --interval 50 --save progress/media/2_stale_C_breaks.gif
python -m swarm.visualize --comm B --failure stale --delay 1 --grid 40 --agents 12 \
    --ticks 260 --seed 6 --interval 50 --save progress/media/3_stale_B_survives.gif
```

Seed 6 is one of seven seeds in 1–20 where all three outcomes are visible inside
a 260-tick window; it is an illustration of the effect, not evidence for it. The
evidence is the 20-seed sweep in `../findings.md` and `../scale_check.md`.
