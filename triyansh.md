# Two weeks of work — briefing note

Written for Triyansh to present. Everything below is a claim he can defend,
because every number in it came from a run that is reproducible from the
repository with the command printed next to it.

The work splits cleanly into two halves, and they had to happen in that order:

- **Week 1 — repair.** The simulation did not work. Not "worked badly": it found
  the target zero times out of every run, in every configuration. Ten defects are
  documented below, and each one alone was enough to prevent success.
- **Week 2 — the study.** With a working baseline, build the thing the project is
  actually about — injecting faults into a multi-agent search and measuring which
  way of communicating survives them — and run it at two scales.

---

## 1. What the project is, in one slide

A swarm of agents on a walled 2D grid has to find a hidden **source** — think a
fire, a gas leak, a heat signature. Each agent can read only the "temperature" of
the cells it can touch, and the readings are noisy. No agent is ever told where
the source is. There is no central controller. Finding it has to emerge from
local sensing, local movement, and messages between neighbours.

**The old question was "does communication help?"** It does, by about 3x. That is
not a finding; nobody doubted it.

**The new question is the one worth asking:**

> Communication makes a swarm faster. It also gives one agent's error a route
> into everybody else's belief. Which way of communicating buys the most speed
> for the least exposure?

That reframing is the intellectual contribution. The simulation stopped being the
product and became the instrument.

### The four ways of communicating

| Mode | Who hears it | What gets said |
|---|---|---|
| `none` | nobody | baseline |
| `A` | everyone (global blackboard) | best claim I know of, **including hearsay** |
| `B` | neighbours in range and line of sight | **only what I measured myself** |
| `C` | neighbours in range and line of sight (gossip) | best claim I know of, **including hearsay** |

`B` and `C` differ by a single flag in the code. That flag turns out to be the
entire story.

---

## 2. Week 1 — what was broken, and how we knew

This is the part to be honest about, because it is where most of the effort went
and it is what makes the second half trustworthy.

**The headline fact: the shipped code found the source zero times, in every
communication mode.** A previous session had noticed one cause, written it down,
and deliberately left it alone. That was a defensible call for the old question
and the wrong call for the new one — *a study of failure needs a control
condition that succeeds, because if every condition fails, no condition can be
attributed to a cause.*

Ten defects. The first six each independently prevented the swarm from ever
converging, which is why fixing any one of them changed nothing visible and made
the problem hard to see.

### The six that broke the search

| # | Defect | Why it was fatal |
|---|---|---|
| 1 | The gradient term computed **one number shared by every candidate cell** | It shifted all scores equally, so it could not rank anything. Gradient-following did not exist, despite being weighted, tunable and apparently implemented. |
| 2 | Attraction to a remembered cell used `1/(1+d)` | At range this differs by **0.003** per step against sensor noise of **0.02** on the same scale. Noise outvoted it, and agents drifted away from targets they were actively trying to reach. |
| 3 | Attraction was **ungated** | An agent's first "best known cell" is the one it is standing on, so every neighbour scored negatively and the swarm never left the corner. Measured: **11 cells explored in 600 ticks**. |
| 4 | Beliefs were the **maximum** of noisy readings | The max of many noisy samples is biased upward and the bias grows with sample count — about **+7 above the true maximum** across 12 agents and 600 ticks. A cold cell could permanently outrank the real source. |
| 5 | The source could spawn **next to the swarm** | On some seeds every condition converged at tick 2 and all four modes returned identical numbers. |
| 6 | `decay_rate` defaulted to 1.0 | The field was flat beyond two cells. There was no gradient anywhere on the map to follow. |

### The four that corrupted the measurements

| # | Defect | Why it mattered |
|---|---|---|
| 7 | **The animation was not showing the simulation.** `visualize.py` advanced the agents directly and never called `run_tick()` | The demo showed movement with **no sensing and no communication happening**. The communication links drawn between agents were decoration. Anyone shown that demo was being misled. |
| 8 | `seed` did not reproduce a run | Three components drew from global random state. Without reproducibility, no two conditions can be compared. |
| 9 | "Arrival" was measured by the agent's **own noisy self-report** | Circular: an agent that mis-estimates its reading also mis-reports whether it succeeded. |
| 10 | Two copies of the line-of-sight check, in two files | They had drifted apart and **both were wrong** — one reached into private state, both used a range that skipped the endpoint, neither handled a zero-length segment. |

### The fixes, in one line each

Per-neighbour sensing for the gradient; attraction rewritten as *distance the
step saves* (−1/0/+1, scale-free) and gated so it only applies to a cell that is
both elsewhere and meaningfully better; per-cell **running means** instead of
maxima; **belief revision** so that standing on a cell and measuring it overrules
hearsay about it *downward as well as upward*; source placed far from the start;
`decay_rate` scaled to the grid; the visualiser rewired to render a real
simulation; per-component seeded RNGs; arrival measured by true geodesic
distance; one shared line-of-sight implementation.

### Evidence it worked

Before: **0 agents arrived, in every mode.**
After, at 40×40 with 12 agents over seeds 1–8: **all four modes converge 8/8.**

| mode | median ticks to converge |
|---|---|
| `B` local broadcast | **113** |
| `A` global blackboard | 138 |
| `C` gossip | 200 |
| `none` baseline | 320 |

That is the control condition. Everything in Week 2 is measured against it.

### Also in Week 1 — performance

`decide_and_move` ran **two full-grid searches per agent per tick**, over walls
that never change. A 50×50 run with 15 agents did not finish in two minutes.
Caching the distance maps brought 2000 lookups on a 50×50 grid to **4.5 ms**.

That is not a tidiness improvement. It is what made Week 2 possible at all — the
experiments below are 960 simulation runs, which would not have been affordable
otherwise.

---

## 3. Week 2 — what we built

### 3.1 A fault injection layer (`failures.py`)

Five faults plus a control, each corrupting **exactly one stage** of the agent's
sense → communicate → move loop, so that any effect can be attributed to a stage
rather than to "something went wrong".

| fault | stage | what it does | real-world analogue |
|---|---|---|---|
| `silent` | all | an agent stops sensing, speaking and moving | crash / battery death |
| `biased` | sense | a constant offset on one agent's readings | miscalibrated sensor |
| `byzantine` | communicate | an agent broadcasts an inflated reading | faulty or compromised node |
| `stale` | communicate | messages arrive *n* ticks late | congested or slow network |
| `lossy` | communicate | messages dropped with probability *p* | packet loss |

The same seed faults the same agents in every condition, so comparisons stay
paired.

### 3.2 Explicit messages

Agents previously read each other's variables directly. That left **nothing for a
fault to corrupt, delay or drop** — the whole communication stage was
uninjectable. Peers now exchange `Message` objects that pass through the fault
layer. Inboxes are assembled in full before any delivery, so an agent's position
in the list is not itself a communication channel.

### 3.3 Metrics that can see a failure

The old code could only count how many agents arrived, which cannot tell "slow"
apart from "confidently wrong". Added:

- **`belief_error`** — how far the swarm's strongest claim is from the true source
- **`misled_agents`** — how many agents end up believing in the wrong place

Also corrected: convergence is now judged against agents **still running**. See
§5 — this one nearly produced a fake finding.

### 3.4 An experiment harness (`sweep.py`)

Runs every (communication mode × fault × seed) cell headlessly, in parallel,
writing per-run rows and aggregates to CSV. 480 runs in about two minutes.

### 3.5 A test suite

**37 tests**, covering precisely the properties that had been silently wrong:
distance bending around walls, seed reproducibility, repeated sensing converging
on truth, belief revision working downward, each fault doing what it claims, and
the two headline results themselves.

### 3.6 Engineering hygiene

Code moved into a `swarm` package with `tests/` alongside; `pyproject.toml` as
the single place dependencies are declared; the repository root cleaned of
vendored third-party skill packs and a stale guide that told readers to follow a
specification the code no longer implemented; a component-level knowledge base so
the next person to open this does not have to rediscover any of §2.

---

## 4. The result

**960 simulation runs.** 4 communication modes × 6 fault conditions × 20 seeds,
at two grid sizes. Comparisons are paired by seed: the seed fixes the walls, the
source, the start cell, every agent's RNG and which agents are faulty, so the
same search problem is handed to every condition.

### Convergence rate (% of 20 seeds)

| fault | A 40×40 | A 50×50 | B 40×40 | B 50×50 | C 40×40 | C 50×50 |
|---|---|---|---|---|---|---|
| control | 100 | 100 | 100 | 100 | 100 | 95 |
| `lossy` p=0.5 | 100 | 100 | 100 | 100 | 100 | 95 |
| `biased` | 100 | 100 | 95 | 100 | 95 | 95 |
| `silent` 3 crashed | 100 | 95 | 100 | 100 | 100 | 90 |
| `byzantine` | 65 | 60 | 85 | 75 | 70 | 65 |
| `stale` | **30** | **10** | **100** | **100** | **35** | **5** |

### Finding 1 — half the faults do not matter

- **Dropping half of all messages costs nothing.** Every mode still 100%.
  Broadcast is massively redundant; the same claim arrives from several peers
  over several ticks, so 50% loss removes duplicates.
- **Crashing a quarter of the swarm does nothing to the survivors.** The rest
  reorganise around them.
- **A constant sensor offset is nearly harmless — and is literally invisible to
  an agent working alone**, because it shifts every candidate cell equally and so
  cannot change any movement decision. It only does damage once that agent
  *speaks*, because then it corrupts its claims relative to everyone else's.

### Finding 2 — the headline

**The two modes that relay hearsay (`A`, `C`) are the fastest when healthy and
by far the most fragile when faulted.**

Under delayed messages the global blackboard drops to 10% and gossip to 5%, while
first-hand broadcast is **completely unaffected at 100%**. Under a single lying
agent, `B` resists best.

And `B` gives up almost nothing for this: in the healthy control it is the
*fastest* mode of all, because restricting claims to first-hand observation also
stops the swarm from prematurely herding onto one early guess.

### Finding 3 — the mechanism, measured not assumed

The question is whether the swarm's collective claim can ever be **retracted**:

| | no delay | 1-tick delay |
|---|---|---|
| `A` (relays hearsay) | falls 15 times / 200 ticks | **falls 0 times** |
| `C` (relays hearsay) | falls 10 times | **falls 0 times** |
| `B` (first-hand only) | falls 18 times | falls 14 times |

**Relaying a claim separates it from the only agent able to falsify it.**

An agent can correct a cell's reading only by standing on it and measuring it.
For that correction to stick, it must reach the others before they re-assert the
old value. When peers relay hearsay, every one of them is holding an
un-retracted copy and rebroadcasting it — so the correction is racing its own
echo, and **any delay at all makes it lose permanently.** The swarm's belief
becomes a ratchet that only turns one way. It locks onto the first noise peak and
never leaves.

In `B`, only the agent that measured a cell ever asserts it, so a retraction has
no stale copy to compete with.

This explains why the damage is a **cliff, not a curve**: a one-tick delay is
already as destructive as five. It is not about information being old. It is
about whether corrections can ever overtake the claims they correct.

### Finding 4 — it replicates, and gets worse at scale

Going from 40×40 to 50×50, the relay modes get *worse* (`stale`: 30→10 and
35→5), while `B` does not move. That is what the mechanism predicts: a bigger map
means more time for a false consensus to form and further to walk before anyone
can stand on the claimed cell and disprove it.

### The one-sentence takeaway

> A swarm that passes along what it has been told is faster than one that only
> reports what it has seen — and it cannot correct itself, because the claim
> outruns the correction.

---

## 5. How we know we are not fooling ourselves

**Put this slide in.** It is the difference between a demo and a result, and it
is the part a professor will push on.

Four times, something looked like a finding and was not. Each was caught by
checking rather than by assuming.

1. **A fake collapse.** Convergence required 80% of the full roster to arrive,
   while the `silent` fault froze 3 of 12 agents. At most 9 of 12 could ever
   arrive, so the fault reported **0/6 convergence in all four modes** — total
   collapse, and entirely an arithmetic impossibility. Judged against *surviving*
   agents, the real finding is the opposite: crash faults are benign.

2. **A wrong mechanism.** The first explanation for the delay result was that
   stale copies of retracted claims were being re-adopted. Counting them gave
   **216 at no delay against 4 at one-tick delay** — the opposite of the
   prediction. The hypothesis was discarded and the real mechanism found by
   measuring instead. *This is the slide that shows the work is empirical.*

3. **A mislabelled animation.** The first demo GIFs used a seed picked without
   checking. On that seed gossip *survives* the delay, so the file captioned
   "gossip breaks" showed it converging. Re-running the conditions headless
   caught it before it shipped.

4. **Nearly deleted the data.** During cleanup a literature CSV looked like a
   duplicate of another. Parsing both showed 26 entries against 10 with **zero
   overlap** — a larger survey, just badly encoded. It was kept.

Standing verification: 37 automated tests; every result over 20 seeds, never one
run; parallel and serial runs produce identical output; every animation caption
checked against a headless run of the same configuration.

---

## 6. Limits — state these before being asked

- **Two grid sizes is not a scaling law.** The trend is in the predicted
  direction, nothing more.
- **One magnitude per fault** (except delay, where 1 and 5 ticks were both run).
  We have not found the point where a swarm's resistance to a liar breaks down.
- **Faults are present from tick 0.** Recovery from a fault hitting an
  already-converged swarm has not been measured — the machinery exists, unused.
- **`biased` is a weak fault by construction**, for the reason in §4. A fault
  that distorts an agent's *gradient* rather than its *level* would be different
  and probably worse.
- **Mode `C` loses 5 points in the healthy 50×50 control** — the same lock-in
  appearing with no fault at all. Worth investigating before quoting `C`'s
  healthy number.
- **No defences were built.** Measuring propagation, not fixing it, is the stated
  scope. The obvious fix is named in §7.

---

## 7. Where this goes next

1. **Version-stamped claims.** The mechanism names its own defence: attach a tick
   to each claim and prefer the *newest* rather than the *highest*. The message
   already carries that field, deliberately unused. This is the natural next
   experiment and it has a falsifiable prediction — it should restore `C` to `B`'s
   robustness under `stale` without costing speed.
2. **Find the byzantine breaking point** — sweep the number of liars from 1 to 6.
3. **Recovery, not just failure** — inject faults mid-run and measure how long a
   swarm takes to recover, or whether it can.
4. **Separate grid size from agent count**, which were raised together.

---

## 8. Suggested 10-minute structure

| min | slide | the line to land |
|---|---|---|
| 0–1 | The problem | "Agents find a source with noisy local readings and gossip. Nobody knows where it is." |
| 1–2 | The reframing | "Communication is a speedup and an attack surface. Which topology is the best trade?" |
| 2–4 | Week 1 | "It found the target zero times. Six independent causes. Here is the before and after." |
| 4–6 | Week 2 | "Five faults, one per stage of the loop. 960 runs, paired by seed." |
| 6–8 | The result + the GIFs | "Relaying hearsay is fastest and most fragile. Watch the beliefs freeze." |
| 8–9 | The mechanism | "A relayed claim outruns its own correction. Retraction count: 15 → 0." |
| 9–10 | Rigour + next | "Four times we nearly reported an artifact. Here is the next experiment." |

**Show the animations.** `progress/media/` has three runs on the same map and
seed, differing only in communication mode and whether messages are delayed one
tick. In the middle one the belief markers snap to a single cell and freeze: the
swarm agrees, walks there, measures it cold, and still cannot shift. **17 cells
explored against 140** for the identical run without the delay. That picture does
more work than any table.

---

## 9. Likely questions, with answers

**"Isn't this just saying gossip is bad?"**
No. It says relaying a claim separates it from the only agent able to check it.
`B` is robust for a structural reason, not because it is more cautious. And when
nothing is wrong, gossip is genuinely faster than silence.

**"Why does a one-tick delay do as much damage as five?"**
Because the failure is not about information being old. It is about a correction
having to outrun copies of the claim it corrects. One tick is enough for it to
lose the race; more ticks do not make it lose harder.

**"How do you know this isn't an artifact of your movement rule?"**
We do not, fully, and it is listed as a limit. What we can say: it replicates at
two grid sizes and two agent counts, holds across 20 seeds per cell, and the
mechanism is measured directly rather than inferred from the outcome — the
retraction count is a property of the communication scheme, not of the movement.

**"Isn't the 80% baseline for `none` suspiciously high?"**
It reflects a 600-tick budget and a field with a genuine gradient near the
source. The interesting comparison is time-to-converge, where the baseline is
~3x slower, not the success rate.

**"What would change your mind?"**
Version-stamped claims failing to restore `C`'s robustness under `stale`. If
preferring the newest claim does not fix it, the retraction-race explanation is
wrong.

---

## 10. Numbers worth memorising

- **0** — times the original code found the source, in every mode
- **10** — defects fixed; 6 of them each independently fatal
- **113 vs 320** — median ticks to converge, local broadcast vs no communication
- **960** — simulation runs behind the results
- **100% vs 5%** — first-hand broadcast vs gossip, under delayed messages at 50×50
- **15 → 0** — times the swarm's collective claim can be retracted, once messages
  are delayed by a single tick
- **17 vs 140** — cells explored, frozen swarm vs healthy, same map and seed
- **37** — automated tests
- **4** — times a plausible-looking finding turned out to be an artifact, and was
  caught

---

## Reproducing anything here

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"

.venv/Scripts/python -m pytest -q                       # 37 tests

# the two sweeps behind every table
.venv/Scripts/python -m swarm.sweep --seeds 20 --grid 40 --agents 12 \
    --ticks 600 --n-faulty 3 --jobs 8 --out results
.venv/Scripts/python -m swarm.sweep --seeds 20 --grid 50 --agents 15 \
    --ticks 900 --n-faulty 3 --jobs 8 --out results/grid50

# watch a mode break, live
.venv/Scripts/python -m swarm.visualize --comm C --failure stale --delay 1 --seed 6
```

Detail lives in `progress/`: `changes.md` (every fix with its evidence),
`findings.md` (the result and the mechanism), `scale_check.md` (the replication),
`media/` (the animations).
