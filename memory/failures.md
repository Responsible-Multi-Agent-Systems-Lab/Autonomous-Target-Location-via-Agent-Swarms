# Failures — the fault injection layer

## Purpose

Injects one coordination fault at a time into a running swarm, so that an effect
on the outcome can be attributed to a specific stage of the agent loop rather
than to "something went wrong". `swarm/failures.py`.

This is the component the project exists for. Everything else is the substrate.

## Design

One `FailureModel` dataclass with a `mode` field, not a class per fault. The
faults share their configuration, their seeded agent selection and their onset
logic; five subclasses of a one-method interface would be more code saying the
same thing.

`assign(agents)` is called once by `Simulation.__init__`. It picks the faulty
agents from the model's own seeded RNG, so **the same seed faults the same agents
across every communication mode**, and the comparison stays paired.

Faults that corrupt the channel rather than an agent (`stale`, `lossy`) have no
faulty agents; `faulty_ids` is empty for them, and for the `none` control.

## The faults

| Mode | Stage | Hook | Effect |
|---|---|---|---|
| `none` | — | — | control, injects nothing |
| `silent` | all | `is_silent` | a faulty agent stops sensing, speaking and moving |
| `biased` | sense | `sensor_bias` | a constant offset is added to a faulty agent's own readings |
| `byzantine` | communicate | `corrupt` | a faulty agent's outgoing reading is multiplied by `inflation` |
| `stale` | communicate | `deliver` | every inbox is held back `delay` ticks in a per-agent queue |
| `lossy` | communicate | `deliver` | each message is dropped with probability `loss_prob` |

`onset_tick` delays the start of any fault, which is how a fault is introduced
into an already-converging swarm rather than a cold one.

## Configuration

`mode`, `n_faulty`, `onset_tick`, `inflation`, `bias`, `delay`, `loss_prob`,
`seed`. All are exposed on `swarm/sweep.py` and `swarm/visualize.py`.

## Important constraints

- **A fault must corrupt exactly one stage.** If a new fault touches two, it is
  two faults, and its effect cannot be attributed.
- `sensor_bias` shifts what the agent *believes*, never the field. Two agents on
  the same cell must be able to disagree.
- `deliver` holds mutable per-agent queues, so a `FailureModel` instance belongs
  to exactly one `Simulation` and must not be shared between runs.
- `corrupt` rewrites an outgoing `Message`; it cannot reach into agent state.

## A result worth knowing before changing this file

**A constant additive sensor bias is invisible to an agent working alone.** It
shifts every candidate cell equally, so the ranking of neighbours — and therefore
every movement decision — is unchanged. It only does damage once the agent
*speaks*, because it corrupts that agent's claims relative to everyone else's.

This is why `biased` shows no effect at all under comm mode `none` (identical to
the control on every metric) and a small one under `A`, `B` and `C`. That is
correct behaviour, not a broken injection. A fault that distorts an agent's
*gradient* rather than its *level* would need to be multiplicative or
position-dependent, and would be a different fault.

## Testing

`tests/test_swarm.py`, the failure injection section: rejection of an unknown mode,
seed-stable agent selection, a silent agent freezing at onset and never moving
again, byzantine inflation of an outgoing message, the exact delay profile of
stale delivery, the drop rate of lossy delivery, a biased sensor shifting only
the faulty agent, and the control injecting nothing.

## Change history

- Created. Peers previously read each other's attributes directly, which left
  nothing for a fault to corrupt; `agent.Message` was introduced alongside this.
- Fault magnitude parameters exposed through `swarm/sweep.py`.
