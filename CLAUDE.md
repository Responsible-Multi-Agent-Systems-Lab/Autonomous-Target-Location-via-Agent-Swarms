# CLAUDE.md — working instructions for this repository

## What this project is

A controlled study of **coordination failure in multi-agent search**. A swarm of
agents searches a 2D grid for a hidden source using only local noisy sensing and
peer-to-peer messages. Faults are injected into one stage of the agent loop at a
time, and the experiment measures which communication topology survives which
fault.

The simulation is the instrument, not the product. The result is the comparison.

## Before substantial work

Read, in this order:

1. `.harness/GOAL.md` — what done looks like, and what is deliberately out of scope
2. `.harness/STATE.md` — what currently works, what is broken, what is next
3. The relevant `memory/*.md` for the component being touched (`memory/README.md` indexes them)
4. Relevant entries in `.harness/DECISIONS.md` and `.harness/MISTAKES.md`

Then read the actual code. Memory describes intent; the code is the truth. When
they disagree, fix the memory.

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

After a major change window — a new feature, a significant bug fix, an
architecture or interface change, a substantial refactor, a completed debugging
investigation — do all of the following that apply. A trivial edit needs none of
it.

- Update `.harness/STATE.md` if what works or what is broken changed. Only what
  actually ran this session goes in `works:`. Never bump `verified-at:` without
  having verified something.
- Update the affected `memory/*.md`. Create a new one for a genuinely new
  subsystem, and add it to `memory/README.md`.
- Add a `.harness/DECISIONS.md` entry for a choice worth being able to reverse,
  including what evidence would reverse it.
- Add a `.harness/MISTAKES.md` record when something went wrong in a way that
  will recur.
- Correct stale claims in place. Memory that contradicts the code is worse than
  no memory, because it gets trusted.

`/wrapup` does this at the end of a session. `/harness` audits and refreshes the
whole structure.

Never mention these files in commits, pull requests, code comments, or anything
else written to be read outside this repository. State the underlying project
fact instead.

## Workflow

- `/think` — for non-obvious design work, use it before committing to an approach
- `/debug` or the `debugger` agent — root cause before fix
- `/wrapup` — end-of-session memory synchronisation

## Git

Feature branches, conventional commit prefixes, subject ≤50 characters. Commit
each logical unit separately as work progresses. Confirm before committing,
pushing, opening a PR, or deleting anything.
