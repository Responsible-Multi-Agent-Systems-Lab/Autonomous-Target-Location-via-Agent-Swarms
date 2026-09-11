"""Render the figures in progress/ from results/runs.csv.

    .venv/Scripts/python progress/make_figures.py
"""

from __future__ import annotations

import argparse
import csv
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
COMM_ORDER = ["none", "A", "B", "C"]
COMM_LABEL = {
    "none": "none\n(no comms)",
    "A": "A\n(blackboard)",
    "B": "B\n(own obs.)",
    "C": "C\n(gossip)",
}
FAULT_ORDER = ["none", "lossy", "biased", "silent", "byzantine", "stale"]
COLOURS = {"none": "#9e9e9e", "A": "#d62728", "B": "#2ca02c", "C": "#ff7f0e"}


def load(path: Path) -> list[dict]:
    with path.open() as f:
        return list(csv.DictReader(f))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", default="results/runs.csv", help="sweep runs.csv to plot")
    parser.add_argument("--out", default="progress/results.png")
    parser.add_argument("--subtitle", default="20 seeds, 40x40, 12 agents, 3 faulty")
    args = parser.parse_args(argv)

    runs_path = ROOT / args.runs
    if not runs_path.exists():
        print(f"missing {runs_path}; run `python -m swarm.sweep` first", file=sys.stderr)
        return 1
    rows = load(runs_path)

    converged = defaultdict(list)
    belief = defaultdict(list)
    for row in rows:
        key = (row["failure_mode"], row["comm_mode"])
        converged[key].append(row["converged"] == "True")
        belief[key].append(float(row["final_belief_error"]))

    faults = [f for f in FAULT_ORDER if any(k[0] == f for k in converged)]

    fig, (top, bottom) = plt.subplots(2, 1, figsize=(11, 9))
    width = 0.2
    positions = range(len(faults))

    for i, comm in enumerate(COMM_ORDER):
        offset = (i - 1.5) * width
        top.bar(
            [p + offset for p in positions],
            [100 * statistics.mean(converged[(f, comm)]) for f in faults],
            width, label=COMM_LABEL[comm], color=COLOURS[comm],
        )
        bottom.bar(
            [p + offset for p in positions],
            [statistics.mean(belief[(f, comm)]) for f in faults],
            width, label=COMM_LABEL[comm], color=COLOURS[comm],
        )

    top.set_xticks(list(positions), faults)
    top.set_ylabel("runs converged (%)")
    top.set_title(
        f"Convergence under injected faults ({args.subtitle})\n"
        "relaying beliefs (A, C) is fastest when healthy and most fragile when faulted",
        fontsize=11,
    )
    top.legend(fontsize=8, ncol=4, loc="upper center", framealpha=0.95)
    top.set_ylim(0, 132)
    top.grid(axis="y", alpha=0.3)

    bottom.set_xticks(list(positions), faults)
    bottom.set_ylabel("belief error\n(cells from source)")
    bottom.set_xlabel("injected fault")
    bottom.set_title("How wrong the swarm's strongest claim ends up", fontsize=11)
    bottom.legend(fontsize=8, ncol=4, loc="upper left", framealpha=0.95)
    worst = max(statistics.mean(belief[k]) for k in belief)
    bottom.set_ylim(0, worst * 1.35 + 2)
    bottom.grid(axis="y", alpha=0.3)

    fig.tight_layout()
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=130)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
