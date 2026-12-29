# CLAUDE.md — working instructions for this repository

## What this project is

A controlled study of **coordination failure in multi-agent search**. A swarm of
agents searches a 2D grid for a hidden source using only local noisy sensing and
peer-to-peer messages. Faults are injected into one stage of the agent loop at a
time, and the experiment measures which communication topology survives which
fault.

The simulation is the instrument, not the product. The result is the comparison.

## Before substantial work

Project memory (state, known bugs, decisions, measured results, traps) loads
through the block at the end of this file. Check it before grepping. Then read
the actual code. Memory describes intent; the code is the truth. When they
disagree, fix the memory.

## Running things

Run from the repository root. The simulation is the `swarm` package; the two
entry points are modules inside it, run with `-m`.

```bash
.venv/Scripts/python -m pytest -q     # tests
.venv/Scripts/python -m swarm.sweep --seeds 20 --jobs 8   # full experiment, writes results/
.venv/Scripts/python -m swarm.sweep --demo --comm C --failure byzantine --seed 3
.venv/Scripts/python -m swarm.visualize --comm C --failure byzantine --n-faulty 2
```

Always use `.venv`. If it is absent:
`python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"`.

Dependencies live in `pyproject.toml` and nowhere else. `pytest` is a `dev`
extra, not a runtime dependency.

## Rules specific to this repository

**A result is a claim about behaviour, not about exit status.** A run that
completes without an exception has demonstrated nothing. Before reporting that
anything works, check that the non-trivial outcome actually occurred: agents
arrived, the metric moved, the conditions differ from each other. This repository
has already shipped a parameter default that produced zero convergence in every
condition and read as working code.

**Agents may not read the source position.** `field.source` and
`field.distance_to_source` exist for metrics and rendering only. An agent that
consults either is not solving the problem. Everything an agent knows must arrive
through `sense()` or `receive()`.

**Never compare conditions across different seeds.** A seed fixes the walls, the
source, the start cell and which agents are faulty. Comparisons are paired by
seed, otherwise the difference being measured is the map.

**Report failure rates over seeds, never a single run.** Individual runs vary
enormously. `swarm/sweep.py` exists so that no claim rests on one trajectory.

**Every tunable is a keyword argument** on `Simulation.__init__`,
`Agent.__init__` or `FailureModel`. Never inline a constant into the loop.

**A fault must corrupt exactly one stage** of sense → communicate → move, so an
effect can be attributed to a stage. If a new fault touches two, it is two faults.

## Code style

Python 3.11+. Standard library plus `numpy` and `matplotlib`; nothing else.
Inside the package, import siblings absolutely — `from swarm.grid import Grid`.
No comments or docstrings except where they explain *why* a non-obvious choice was
made — the scoring function in `swarm/agent.py` is the model for that. Prefer flat code
over abstraction. Add or update a test for non-trivial logic changes.

## Maintaining this memory

After a major change window, run `mimi-close`. Only what actually ran this
session is claimed as working. Correct stale claims in place.

Never mention the memory files in commits, pull requests, code comments, or
anything else written to be read outside this repository. State the underlying
project fact instead.

## Workflow

- Non-obvious design work: agree on an approach before building (`/kickoff`, if you have it)
- Bugs: find the root cause before the fix (`/fix-bug`, if you have it)
- `mimi-close` — end-of-session memory synchronisation

## Git

Feature branches, conventional commit prefixes, subject ≤50 characters. Commit
each logical unit separately as work progresses. Confirm before committing,
pushing, opening a PR, or deleting anything.

<!-- memory-layer:start -->
@mimi/MIMI.md
If mimi/MIMI.md is not already in your context, read it and mimi/STATE.md before starting any task.
<!-- memory-layer:end -->
