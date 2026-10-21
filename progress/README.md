# Progress — session of 11 September 2026

What the project was, what was wrong with it, what it is now, and what the
experiment found.

- `findings.md` — the experimental result and the mechanism behind it
- `scale_check.md` — the same sweep repeated at 50x50; it replicates and strengthens
- `media/` — animations of a healthy run and of the same fault breaking one mode but not another
- `changes.md` — every change made, why it was needed, and the evidence
- `results.png` — the headline figure
- `make_figures.py` — regenerates the figure from `results/runs.csv`
- `communication_study.md` — 50-seed fault-free comparison of the four communication modes with random edge starts
- `communication_study.html` — the same study as an interactive report; `communication_curves.py` produces its per-tick data

---

## The re-aim

The repository was a swarm source-search simulation. Agents hunt a hidden source
on a grid using noisy local readings and peer messages. The question it asked was
*does communication help a swarm search faster?* — and the answer is yes, which
is not news.

It now asks a question worth asking:

> **Communication makes a swarm faster. It also gives one agent's error a route
> into everybody else's belief. Which topology buys the most speed for the least
> exposure?**

The simulation became the instrument rather than the product. Nothing was thrown
away: the grid, the field, the agents and the four communication modes are all
still here. What was added is a fault injection layer, failure-specific metrics,
and an experiment harness that runs the whole grid of conditions headlessly.

This also gives the working directory's name — "MultiAgent Failure" — an honest
meaning for the first time, without reviving the abandoned LLM failure-recovery
direction that sits in `docs/archive/`.

## The problem that had to be solved first

**A study of failure needs a control condition that succeeds.** When every
condition fails, no condition can be attributed to a cause.

The search did not work. Not "worked badly" — the shipped defaults produced zero
arrivals in every communication mode, and the previous session had documented
that and deliberately left it alone. Six independent defects each individually
prevented convergence, so fixing any one of them changed nothing visible. They
are itemised with evidence in `changes.md`.

After the fixes, at 40x40 with 12 agents over seeds 1–8, all four modes converge
8 times out of 8. Median convergence: mode `B` 113 ticks, `A` 138, `C` 200,
against 320 for the no-communication baseline.

That is the control. Everything below is measured against it.

## What was run

| | |
|---|---|
| Tests | 37, all passing, ~20s |
| Main sweep | 480 runs — 4 comm modes x 6 fault conditions x 20 seeds |
| Configuration | 40x40 grid, 15% walls, 12 agents, 3 faulty, 600 ticks |
| Wall-clock | ~2 minutes with `--jobs 8` |
| Output | `results/runs.csv`, `results/summary.csv` |

Every condition is paired by seed: a seed fixes the walls, the source, the start
cell, every agent's RNG and which agents are faulty, so the same search problem
is handed to every condition and a difference between rows is caused by the
condition rather than by the map.

## Reproducing it

```bash
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m swarm.sweep --seeds 20 --jobs 8 --ticks 600 --n-faulty 3
.venv/Scripts/python progress/make_figures.py
.venv/Scripts/python -m swarm.visualize --comm C --failure byzantine --n-faulty 2
```
