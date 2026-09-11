# Findings

480 runs. 4 communication modes x 6 fault conditions x 20 seeds. 40x40 grid,
12 agents, 3 of them faulty, 600 ticks. Paired by seed.

![results](results.png)

## The four modes

| Mode | Who hears it | What is said |
|---|---|---|
| `none` | nobody | baseline |
| `A` | everyone | the best claim I know of, **including hearsay** |
| `B` | within radius and line of sight | **only what I measured myself** |
| `C` | within radius and line of sight | the best claim I know of, **including hearsay** |

`B` and `C` differ by one flag. `B` cannot carry a claim past the agents who can
hear its author; `C` moves it across the swarm hop by hop.

## Convergence rate (% of 20 seeds)

| fault | none | A | B | C |
|---|---|---|---|---|
| control | 80 | **100** | **100** | **100** |
| `lossy` p=0.5 | 80 | 100 | 100 | 100 |
| `biased` +30 | 80 | 100 | 95 | 95 |
| `silent` 3/12 crash | 80 | 100 | 100 | 100 |
| `byzantine` x1.5 | 80 | **65** | 85 | **70** |
| `stale` delay 5 | 80 | **30** | **100** | **35** |

## 1. Communication helps, and half the faults do not matter

The control line is unambiguous: 100% against 80%, and roughly three times faster
(median 113 ticks for `B` against 320 for `none`).

Three of the five faults barely dent it.

**Dropping half of all messages does nothing at all.** Every mode still converges
100%. Broadcast is massively redundant — the same claim arrives from several
peers over several ticks, so a 50% omission rate removes duplicates.

**Crashing three of twelve agents does nothing to the survivors.** All modes
still converge 100% among agents still running. The remaining nine reorganise
without them. Note that this is only visible with the right denominator; see
`changes.md`.

**A constant sensor offset is almost harmless, and is literally invisible to an
agent working alone.** An additive bias shifts every candidate cell equally, so
it cannot change a movement decision. It has exactly zero effect under mode
`none` — identical to the control on every metric — and only does damage once
the agent speaks, because then it corrupts that agent's claims relative to
everyone else's. This is a property of the fault as defined, not a bug.

## 2. The headline: relaying beliefs is fast and fragile

The two modes that relay hearsay, `A` and `C`, are the ones that break.

- Under a **byzantine** agent inflating its readings by 50%: `A` falls to 65%,
  `C` to 70%, while `B` holds 85%.
- Under **stale** messages: `A` falls to 30%, `C` to 35%, while `B` is
  **completely unaffected at 100%**.

The belief-error panel shows the same thing more starkly. Under stale messages
the swarm's strongest claim in `A` and `C` ends up ~35 cells from the source —
the swarm confidently agrees on somewhere completely wrong. In `B` it ends up at
zero.

`B` gives up almost nothing for this. In the healthy control it is the *fastest*
mode (113 ticks against `A`'s 138 and `C`'s 200), because restricting claims to
first-hand observations also stops the swarm from prematurely herding onto one
early guess.

## 3. Why: a relayed belief cannot be retracted

The mechanism was measured, not assumed. The first hypothesis — that stale copies
of retracted claims were being re-adopted — was checked and was **wrong**: 216
re-adoptions at delay 0 against 4 at delay 1, the opposite of the prediction.

Counting instead of theorising gave the real answer. The question is whether the
swarm's peak claim can ever *fall*:

| | delay 0 | delay 1 |
|---|---|---|
| `A` (relayed) | falls 15 times / 200 ticks | **falls 0 times** |
| `C` (relayed) | falls 10 times | **falls 0 times** |
| `B` (first-hand) | falls 18 times | falls 14 times |

An agent can only correct a cell's reading by standing on it and measuring it.
For that correction to stick, it has to reach the other agents before they
re-assert the old value. In `A` and `C` every peer is holding a copy of the
un-retracted claim and rebroadcasting it, so the correction is racing its own
echo — and **any delay at all makes it lose, permanently**. The swarm's collective
claim becomes a ratchet that can only go up, it locks onto the first noise peak
it finds, and it never leaves.

In `B` only the agent that measured a cell ever asserts it, so a retraction has
no stale copy to compete with and always lands.

This is why the damage is a cliff rather than a curve: a **one-tick** delay is
already as destructive as five (`A` 38% at delay 1, 30% at delay 5). It is not
about how old the information is. It is about whether corrections can ever
overtake the claims they correct.

The result is locked in `tests/test_swarm.py` as
`test_a_delay_destroys_retraction_for_relayed_beliefs_but_not_first_hand_ones`.

## What this suggests

The failure is not "gossip is bad". It is that **relaying a claim separates it
from the only agent able to falsify it.** Mode `B` is robust for a structural
reason — an assertion and the ability to check it stay attached — not because it
is somehow more conservative.

That also names the fix, which this project deliberately does not implement:
version-stamp each claim and prefer the newest rather than the highest.
`agent.Message` already carries a `tick` field for exactly this, deliberately
unread, because defences are a stated non-goal.

## Limits on these claims

- **Swept at 40x40 and 50x50.** Both sizes agree and the effect is stronger at
  the larger one — see `scale_check.md`. Two points is not a scaling law.
- **One point per fault magnitude**, except `stale`, where delay 1 and 5 were
  both run. `n_faulty` was fixed at 3 of 12; the point where a swarm's resistance
  to a lie breaks down was not located.
- **Faults are present from tick 0.** Recovery from a fault introduced into an
  already-converged swarm was not measured. The machinery (`--onset`) exists and
  has not been exercised.
- **`biased` is a weak fault by construction**, as explained above. A
  gradient-distorting sensor fault would be a different and probably more
  damaging one.
