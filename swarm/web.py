"""Browser live view of a swarm search, driven by the real simulation loop.

The server runs ``Simulation.run_tick`` and streams every tick to the page as one
JSON line. The page only draws what arrived, so the picture stays evidence about
the thing under study; smoothing between ticks is presentation only.

    python -m swarm.web --comm C --failure byzantine --n-faulty 2 --seed 3
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import chain
from pathlib import Path

from swarm.agent import SEARCH_MODES
from swarm.failures import MODES as FAILURE_MODES, FailureModel
from swarm.simulation import COMM_MODES, Simulation, station_start_positions

PAGE = Path(__file__).with_name("web.html")
EVIDENCE = Path(__file__).resolve().parents[1] / "paper" / "data" / "sweep_40x40_12a" / "summary.csv"
COMPARE_OPTIONS = ("off", *COMM_MODES, "all")


def cluster_start_cells(grid, centre, n: int) -> list:
    """The *n* free cells closest to *centre* by walking distance."""
    dist = grid.bfs_distances(centre)
    return sorted(dist, key=lambda c: (dist[c], c))[:n]


def comms_for(comm: str, compare: str) -> list[str]:
    if compare == "all":
        return list(COMM_MODES)
    return [comm] if compare in ("off", comm) else [comm, compare]


MAX_GRID = 120
MAX_AGENTS = 200
MAX_BODY = 1 << 20


def cell(value):
    if value is None:
        return None
    if not (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(v, int) and not isinstance(v, bool) for v in value)):
        raise ValueError(f"A cell is two integers, got {value!r}.")
    return (value[0], value[1])


def check_params(p: dict) -> None:
    for key, low, high in (("grid", 2, MAX_GRID), ("agents", 1, MAX_AGENTS), ("ticks", 1, 1_000_000)):
        v = p[key]
        if not isinstance(v, int) or isinstance(v, bool) or not low <= v <= high:
            raise ValueError(f"{key} must be an integer in [{low}, {high}], got {v!r}.")
    if p.get("search", "bfs") not in SEARCH_MODES:
        raise ValueError(f"search must be one of {SEARCH_MODES}.")


def build_sims(p: dict) -> list[Simulation]:
    check_params(p)
    n = p["agents"]
    source = cell(p.get("source"))
    starts = [cell(c) for c in p["start_cells"]] if p.get("start_cells") else None

    def make(comm, starts):
        return Simulation(
            grid_width=p["grid"],
            grid_height=p["grid"],
            num_agents=n,
            communication_mode=comm,
            comm_radius=p["comm_radius"],
            move_cost=p["move_cost"],
            message_cost=p["message_cost"],
            failure=FailureModel(
                mode=p["failure"],
                n_faulty=p["n_faulty"],
                onset_tick=p["onset"],
                inflation=p["inflation"],
                bias=p["bias"],
                delay=p["delay"],
                loss_prob=p["loss_prob"],
                seed=p["seed"],
            ),
            seed=p["seed"],
            source=source,
            start_cells=starts,
        )

    comms = comms_for(p["comm"], p["compare"])
    spawn = cell(p.get("spawn_centre"))
    if spawn or p.get("new_starts") or (starts and len(starts) != n):
        grid = make(comms[0], None).grid
        starts = cluster_start_cells(grid, spawn, n) if spawn else station_start_positions(grid, n, random.Random())
    # The first run fixes source and starts, so every pane faces the same problem.
    first = make(comms[0], starts)
    search_mode = p.get("search", "bfs")
    first.field._search_mode = search_mode
    result = [first]
    for c in comms[1:]:
        s = make(c, first.start_cells)
        s.field._search_mode = search_mode
        result.append(s)
    return result


def comm_pairs(sim: Simulation) -> list[tuple[int, int]]:
    if sim.communication_mode == "none":
        return []
    live = [a for a in sim.agents if a.active]
    return [
        (a.agent_id, b.agent_id)
        for i, a in enumerate(live)
        for b in live[i + 1:]
        if sim.communication_mode == "A" or sim._can_hear(a, b)
    ]


def lured(sim: Simulation) -> list[int]:
    """Agents whose best belief overstates the true field by a signal's worth, at a cell away from the source.

    A belief above the true value is a noise peak or a lie; one that merely reads real gradient near the
    source is not counted, so the ring shows misinformation and not progress.
    """
    return [
        a.agent_id for a in sim.agents
        if a.active
        and a.believed_best_reading - sim.field.value_at_deterministic(a.believed_best_position) >= a.signal_threshold
        and sim.field.distance_to_source(a.believed_best_position) > sim.arrival_radius
    ]


def load_evidence(path: Path = EVIDENCE) -> dict:
    if not path.exists():
        return {}
    table: dict = {}
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            table.setdefault(row["failure_mode"], {})[row["comm_mode"]] = float(row["converged_pct"])
    return table


def frame(sim: Simulation, record, found) -> dict:
    leader = max(sim.agents, key=lambda a: a.believed_best_reading)
    return {
        "pos": [a.position for a in sim.agents],
        "lured": lured(sim),
        "guess": leader.believed_best_position,
        "links": comm_pairs(sim),
        "rec": asdict(record),
        "conv": sim.convergence_tick,
        "found": found,
    }


def stream(p: dict):
    """Setup, then one message per tick until every run has converged or timed out."""
    sims = build_sims(p)
    first, max_ticks = sims[0], p["ticks"]
    grid = first.grid
    yield {
        "type": "setup",
        "w": grid.width,
        "h": grid.height,
        "walls": sorted(grid.walls),
        "field": [[first.field.value_at_deterministic((x, y)) if (x, y) in grid.free_cells else None
                   for x in range(grid.width)] for y in range(grid.height)],
        "source": first.field.source,
        "start_cells": first.start_cells,
        "arrival_radius": first.arrival_radius,
        "need": math.ceil(first.convergence_fraction * len(first.agents)),
        "free_cells": len(grid.free_cells),
        "max_ticks": max_ticks,
        "fault": first.failure.mode,
        "onset": first.failure.onset_tick,
        "panes": [{"comm": s.communication_mode, "faulty": sorted(s.failure.faulty_ids),
                   "frame": frame(s, s._measure(0), None)} for s in sims],
    }
    found = [None] * len(sims)
    while True:
        frames = []
        for i, sim in enumerate(sims):
            if sim.convergence_tick is not None or sim.tick_count >= max_ticks:
                frames.append(None)
                continue
            record = sim.run_tick()
            if found[i] is None and record.min_distance <= sim.arrival_radius:
                finder = min(sim.agents, key=lambda a: sim.field.distance_to_source(a.position))
                found[i] = (record.tick, finder.agent_id)
            frames.append(frame(sim, record, found[i]))
        if all(f is None for f in frames):
            return
        yield {"type": "tick", "panes": frames}


def make_handler(defaults: dict):
    page = (PAGE.read_text(encoding="utf-8").replace("__DEFAULTS__", json.dumps(defaults))
            .replace("__EVIDENCE__", json.dumps(load_evidence())).encode())

    class Handler(BaseHTTPRequestHandler):
        # One small write per tick; with Nagle on, each waits for a delayed ACK.
        disable_nagle_algorithm = True

        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def do_POST(self):
            try:
                length = int(self.headers["Content-Length"])
                if not 0 < length <= MAX_BODY:
                    raise ValueError("Content-Length out of range.")
                self.connection.settimeout(10)
                p = json.loads(self.rfile.read(length))
                self.connection.settimeout(None)
                messages = stream(p)
                setup = next(messages)
            except (ValueError, KeyError, TypeError, OSError) as e:
                self.send_error(400, str(e))
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            try:
                for msg in chain([setup], messages):
                    self.wfile.write(json.dumps(msg).encode() + b"\n")
            except ConnectionError:
                # The page aborts the request whenever the panel starts a new run.
                pass

    return Handler


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--comm", default="C", choices=COMM_MODES)
    p.add_argument("--failure", default="none", choices=FAILURE_MODES)
    p.add_argument("--compare", default="off", choices=COMPARE_OPTIONS,
                   help="run a second mode, or all four, on the same seed")
    p.add_argument("--grid", type=int, default=60)
    p.add_argument("--agents", type=int, default=12)
    p.add_argument("--comm-radius", type=float, default=8.0)
    p.add_argument("--n-faulty", type=int, default=1)
    p.add_argument("--onset", type=int, default=0)
    p.add_argument("--inflation", type=float, default=1.5, help="byzantine reading multiplier")
    p.add_argument("--bias", type=float, default=30.0, help="biased sensor offset")
    p.add_argument("--delay", type=int, default=5, help="stale delivery delay in ticks")
    p.add_argument("--loss-prob", type=float, default=0.5, help="lossy drop probability")
    p.add_argument("--move-cost", type=float, default=1.0, help="energy per step")
    p.add_argument("--message-cost", type=float, default=0.1, help="energy per message sent")
    p.add_argument("--ticks", type=int, default=400)
    p.add_argument("--seed", type=int, help="fixes walls, source and start cells; random if omitted")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--search", default="bfs", choices=SEARCH_MODES,
                   help="search mode when outside gradient zone")
    args = p.parse_args(argv)

    if args.seed is None:
        args.seed = random.randrange(10_000)
    defaults = {
        "grid": args.grid, "agents": args.agents, "comm": args.comm, "compare": args.compare,
        "comm_radius": args.comm_radius, "failure": args.failure, "n_faulty": args.n_faulty,
        "onset": args.onset, "inflation": args.inflation, "bias": args.bias, "delay": args.delay,
        "loss_prob": args.loss_prob, "move_cost": args.move_cost, "message_cost": args.message_cost,
        "seed": args.seed, "ticks": args.ticks, "search": args.search,
    }
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(defaults))
    url = f"http://127.0.0.1:{args.port}/"
    print(f"seed {args.seed}   live view at {url}   (Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
