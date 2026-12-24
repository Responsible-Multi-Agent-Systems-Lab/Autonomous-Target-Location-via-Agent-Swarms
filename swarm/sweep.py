"""Headless experiment runner: every (comm mode, failure mode, seed) cell, to CSV.

The unit of comparison is a seed. A seed fixes the walls, the source, the start
cell and which agents are faulty, so the same search problem is handed to every
communication mode and every failure condition. Differences between rows with the
same seed are caused by the condition, not by the map.

    python sweep.py --seeds 20 --out results
    python sweep.py --comm none C --failure none byzantine --seeds 30 --grid 50
    python sweep.py --demo --comm C --failure byzantine --seed 3
"""

from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Dict, List

from swarm.failures import MODES as FAILURE_MODES, FailureModel
from swarm.simulation import COMM_MODES, Simulation

SUMMARY_FIELDS = [
    "comm_mode", "failure", "failure_mode", "seed", "n_agents", "max_ticks",
    "convergence_tick", "converged", "ticks_run", "final_arrived", "final_active",
    "final_mean_distance", "final_min_distance", "final_belief_error",
    "misled_agents", "cells_explored", "total_messages", "total_energy", "source",
]


def run_one(job: Dict[str, Any]) -> Dict[str, Any]:
    """Run a single condition. Top-level so it can be sent to a worker process."""
    failure = FailureModel(
        mode=job["failure_mode"],
        n_faulty=job["n_faulty"],
        onset_tick=job["onset_tick"],
        lie_fraction=job["lie_fraction"],
        bias=job["bias"],
        delay=job["delay"],
        loss_prob=job["loss_prob"],
        seed=job["seed"],
    )
    sim = Simulation(
        grid_width=job["grid"],
        grid_height=job["grid"],
        num_agents=job["n_agents"],
        communication_mode=job["comm_mode"],
        comm_radius=job["comm_radius"],
        move_cost=job["move_cost"],
        message_cost=job["message_cost"],
        verify_claims=job["verify_claims"],
        failure=failure,
        seed=job["seed"],
    )
    return sim.run(max_ticks=job["max_ticks"], stop_on_convergence=False)


def build_jobs(args: argparse.Namespace) -> List[Dict[str, Any]]:
    return [
        {
            "comm_mode": comm,
            "failure_mode": fail,
            "seed": seed,
            "grid": args.grid,
            "n_agents": args.agents,
            "comm_radius": args.comm_radius,
            "move_cost": args.move_cost,
            "message_cost": args.message_cost,
            "max_ticks": args.ticks,
            "n_faulty": args.n_faulty,
            "onset_tick": args.onset,
            "lie_fraction": args.lie_fraction,
            "verify_claims": args.verify_claims,
            "bias": args.bias,
            "delay": args.delay,
            "loss_prob": args.loss_prob,
        }
        for comm in args.comm
        for fail in args.failure
        for seed in range(1, args.seeds + 1)
    ]


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a rate, in percent. Unlike the normal interval it is honest at 0% and 100%."""
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return 100 * max(0.0, centre - half), 100 * min(1.0, centre + half)


def median_ticks(group: List[Dict[str, Any]]) -> float | None:
    """Median time to gather over all runs, or None when the median run never gathered.

    The median over converged runs only would make a fault that ruins most runs look fast.
    """
    middle = statistics.median(math.inf if r["convergence_tick"] is None else r["convergence_tick"] for r in group)
    return None if math.isinf(middle) else middle


def summarise(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Aggregate runs by (failure mode, comm mode) across seeds."""
    cells: Dict[tuple, List[Dict[str, Any]]] = {}
    for row in rows:
        cells.setdefault((row["failure_mode"], row["comm_mode"]), []).append(row)

    out = []
    for (fail, comm), group in cells.items():
        converged = sum(r["converged"] for r in group)
        lo, hi = wilson(converged, len(group))
        out.append({
            "failure_mode": fail,
            "comm_mode": comm,
            "runs": len(group),
            "converged_pct": 100.0 * converged / len(group),
            "converged_lo": round(lo, 1),
            "converged_hi": round(hi, 1),
            "median_ticks": median_ticks(group),
            "mean_arrived": statistics.mean(r["final_arrived"] for r in group),
            "mean_final_distance": statistics.mean(r["final_mean_distance"] for r in group),
            "mean_belief_error": statistics.mean(r["final_belief_error"] for r in group),
            "mean_misled": statistics.mean(r["misled_agents"] for r in group),
            "mean_cells_explored": statistics.mean(r["cells_explored"] for r in group),
            "mean_energy": statistics.mean(r["total_energy"] for r in group),
        })
    return out


def print_table(summary: List[Dict[str, Any]]) -> None:
    header = f"{'failure':<12}{'comm':<6}{'conv%':>7}{'arrived':>9}{'dist':>8}{'belief_err':>12}{'misled':>8}{'cells':>8}{'energy':>9}"
    print(header)
    print("-" * len(header))
    for row in sorted(summary, key=lambda r: (r["failure_mode"], r["comm_mode"])):
        print(
            f"{row['failure_mode']:<12}{row['comm_mode']:<6}"
            f"{row['converged_pct']:>7.0f}{row['mean_arrived']:>9.1f}"
            f"{row['mean_final_distance']:>8.1f}{row['mean_belief_error']:>12.1f}"
            f"{row['mean_misled']:>8.1f}{row['mean_cells_explored']:>8.0f}{row['mean_energy']:>9.0f}"
        )


def write_csv(path: Path, rows: List[Dict[str, Any]], fields: List[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def demo(args: argparse.Namespace) -> None:
    """Run one condition and write its per-tick trace, for inspecting a single run."""
    failure = FailureModel(
        mode=args.failure[0],
        n_faulty=args.n_faulty,
        onset_tick=args.onset,
        lie_fraction=args.lie_fraction,
        bias=args.bias,
        delay=args.delay,
        loss_prob=args.loss_prob,
        seed=args.seed,
    )
    sim = Simulation(
        grid_width=args.grid,
        grid_height=args.grid,
        num_agents=args.agents,
        communication_mode=args.comm[0],
        comm_radius=args.comm_radius,
        move_cost=args.move_cost,
        message_cost=args.message_cost,
        verify_claims=args.verify_claims,
        failure=failure,
        seed=args.seed,
    )
    result = sim.run(max_ticks=args.ticks, stop_on_convergence=False)
    for key, value in result.items():
        print(f"{key:>22}: {value}")
    out = Path(args.out) / f"trace_{args.comm[0]}_{failure.mode}_seed{args.seed}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    sim.export_metrics_csv(str(out))
    print(f"\nper-tick trace -> {out}")


def main(argv: List[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--comm", nargs="+", default=list(COMM_MODES), choices=COMM_MODES)
    p.add_argument("--failure", nargs="+", default=list(FAILURE_MODES), choices=FAILURE_MODES)
    p.add_argument("--seeds", type=int, default=20, help="run seeds 1..N")
    p.add_argument("--seed", type=int, default=1, help="single seed, --demo only")
    p.add_argument("--grid", type=int, default=60)
    p.add_argument("--agents", type=int, default=12)
    p.add_argument("--comm-radius", type=float, default=8.0)
    p.add_argument("--ticks", type=int, default=1000)
    p.add_argument("--n-faulty", type=int, default=1)
    p.add_argument("--onset", type=int, default=0, help="tick at which the fault starts")
    p.add_argument("--lie-fraction", type=float, default=1.0, help="byzantine claim, as a fraction of the source value")
    p.add_argument("--verify-claims", action="store_true", help="agents ignore claims about cells they measured themselves")
    p.add_argument("--bias", type=float, default=-30.0, help="biased sensor offset")
    p.add_argument("--delay", type=int, default=5, help="stale delivery delay in ticks")
    p.add_argument("--loss-prob", type=float, default=0.5, help="lossy drop probability")
    p.add_argument("--move-cost", type=float, default=1.0, help="energy per step")
    p.add_argument("--message-cost", type=float, default=0.1, help="energy per transmission")
    p.add_argument("--jobs", type=int, default=0, help="worker processes; 0 = serial")
    p.add_argument("--out", default="results")
    p.add_argument("--demo", action="store_true", help="one run with a per-tick trace")
    args = p.parse_args(argv)
    if args.seeds < 1:
        p.error("--seeds must be at least 1")

    if args.demo:
        demo(args)
        return 0

    jobs = build_jobs(args)
    print(f"{len(jobs)} runs: {len(args.comm)} comm x {len(args.failure)} failure x {args.seeds} seeds")

    if args.jobs > 1:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            rows = list(pool.map(run_one, jobs, chunksize=4))
    else:
        rows = [run_one(job) for job in jobs]

    out_dir = Path(args.out)
    write_csv(out_dir / "runs.csv", rows, SUMMARY_FIELDS)
    summary = summarise(rows)
    write_csv(out_dir / "summary.csv", summary, list(summary[0].keys()))

    print()
    print_table(summary)
    print(f"\nper-run rows -> {out_dir / 'runs.csv'}\naggregates   -> {out_dir / 'summary.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
