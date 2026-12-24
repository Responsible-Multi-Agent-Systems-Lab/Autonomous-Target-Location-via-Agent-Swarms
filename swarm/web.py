"""Browser demo: a healthy swarm beside the same swarm with a fault, on the same map.

The server runs ``Simulation.run_tick`` and streams every tick to the page as one
JSON line. The page only draws what arrived, so the picture stays evidence about
the thing under study. The setting is the one the paper measures and is not
adjustable here; use ``swarm.sweep`` for anything else.

    python -m swarm.web --seed 3
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import chain
from pathlib import Path
from urllib.parse import urlsplit

from swarm.failures import MODES as FAILURE_MODES, FailureModel
from swarm.simulation import COMM_MODES, Simulation

PAGE = Path(__file__).with_name("web.html")
EVIDENCE = Path(__file__).resolve().parents[1] / "paper" / "data" / "main"
SETTING = {"grid": 40, "agents": 12, "n_faulty": 3, "comm_radius": 8.0, "ticks": 600}
MAX_BODY = 4096
MAX_SEED = 999_999


def check_request(p) -> dict:
    if not isinstance(p, dict):
        raise ValueError("Expected a JSON object.")
    comm, failure, seed, verify = (p.get(k) for k in ("comm", "failure", "seed", "verify_claims"))
    if comm not in COMM_MODES:
        raise ValueError(f"comm must be one of {COMM_MODES}.")
    if failure not in FAILURE_MODES:
        raise ValueError(f"failure must be one of {FAILURE_MODES}.")
    if type(seed) is not int or not 0 <= seed <= MAX_SEED:
        raise ValueError(f"seed must be an integer in [0, {MAX_SEED}].")
    if type(verify) is not bool:
        raise ValueError("verify_claims must be true or false.")
    return {"comm": comm, "failure": failure, "seed": seed, "verify_claims": verify}


def build_pair(p: dict) -> list[Simulation]:
    """The healthy swarm, then the same swarm on the same seed with the fault."""
    return [
        Simulation(
            grid_width=SETTING["grid"],
            grid_height=SETTING["grid"],
            num_agents=SETTING["agents"],
            comm_radius=SETTING["comm_radius"],
            communication_mode=p["comm"],
            verify_claims=p["verify_claims"],
            failure=FailureModel(mode=mode, n_faulty=SETTING["n_faulty"], seed=p["seed"]),
            seed=p["seed"],
        )
        for mode in ("none", p["failure"])
    ]


def fooled(sim: Simulation) -> list[int]:
    """Working agents that currently believe the liars' claim."""
    if sim.failure.mode != "byzantine":
        return []
    claim = sim.failure.lie_fraction * sim.field.t_max
    return [
        a.agent_id for a in sim.agents
        if a.agent_id not in sim.failure.faulty_ids
        and a.believed_best_position == sim.failure.decoy
        and a.believed_best_reading == claim
    ]


def frame(sim: Simulation) -> dict:
    return {
        "pos": [a.position for a in sim.agents],
        "links": sorted(sim.last_links),
        "fooled": fooled(sim),
        "arrived": sim.log[-1].n_arrived if sim.log else 0,
        "active": sum(a.active for a in sim.agents),
        "done": sim.convergence_tick,
    }


def stream(p: dict):
    """Setup, then one message per tick until both swarms have gathered or run out of time."""
    sims = build_pair(p)
    healthy, faulty = sims
    grid = healthy.grid
    yield {
        "type": "setup",
        "size": grid.width,
        "walls": sorted(grid.walls),
        "glow": [(*c, round(v / healthy.field.t_max, 3)) for c in sorted(grid.free_cells)
                 if (v := healthy.field.value_at_deterministic(c)) > 0],
        "source": healthy.field.source,
        "decoy": faulty.failure.decoy if p["failure"] == "byzantine" else None,
        "faulty": sorted(faulty.failure.faulty_ids),
        "max_ticks": SETTING["ticks"],
        "frames": [frame(s) for s in sims],
    }
    for tick in range(1, SETTING["ticks"] + 1):
        frames = []
        for sim in sims:
            if sim.convergence_tick is not None:
                frames.append(None)
                continue
            sim.run_tick()
            frames.append(frame(sim))
        if not any(frames):
            break
        yield {"type": "tick", "tick": tick, "frames": frames}
    yield {"type": "end"}


def load_evidence(root: Path = EVIDENCE) -> dict:
    """Measured results per rule, communication mode and fault. Empty if the sweep has not been run."""
    table: dict = {}
    for rule in ("trust", "verify"):
        path = root / rule / "summary.csv"
        if not path.exists():
            continue
        with path.open(newline="") as f:
            for row in csv.DictReader(f):
                table.setdefault(rule, {}).setdefault(row["comm_mode"], {})[row["failure_mode"]] = {
                    "runs": int(row["runs"]),
                    "gathered": float(row["converged_pct"]),
                    "median": float(row["median_ticks"]) if row["median_ticks"] else None,
                }
    return table


def is_local(host: str | None) -> bool:
    try:
        return urlsplit(f"//{host or ''}").hostname in ("127.0.0.1", "localhost")
    except ValueError:
        return False


def make_handler(seed: int):
    page = (PAGE.read_text(encoding="utf-8").replace("__SEED__", str(seed))
            .replace("__EVIDENCE__", json.dumps(load_evidence())).encode())

    class Handler(BaseHTTPRequestHandler):
        # One small write per tick; with Nagle on, each waits for a delayed ACK.
        disable_nagle_algorithm = True

        def log_message(self, *args):
            pass

        def allowed(self) -> bool:
            # Any website open in the same browser can send requests to this port.
            origin = self.headers.get("Origin")
            if is_local(self.headers.get("Host")) and (origin is None or is_local(origin.partition("://")[2])):
                return True
            self.send_error(403)
            return False

        def do_GET(self):
            if not self.allowed():
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def do_POST(self):
            if not self.allowed():
                return
            try:
                length = int(self.headers["Content-Length"])
                if not 0 < length <= MAX_BODY:
                    raise ValueError("Content-Length out of range.")
                self.connection.settimeout(10)
                p = check_request(json.loads(self.rfile.read(length)))
                self.connection.settimeout(None)
            except (ValueError, TypeError, OSError, RecursionError):
                self.send_error(400)
                return
            messages = stream(p)
            setup = next(messages)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            try:
                for msg in chain([setup], messages):
                    self.wfile.write(json.dumps(msg, allow_nan=False).encode() + b"\n")
            except ConnectionError:
                # The page aborts the request whenever the visitor starts a new run.
                pass

    return Handler


class Server(ThreadingHTTPServer):
    # On Windows, address reuse lets a second demo bind the same port and never be reached.
    allow_reuse_address = sys.platform != "win32"
    # The default backlog of 5 refuses connections when a visitor clicks quickly.
    request_queue_size = 128


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seed", type=int, default=3, help="the first map shown")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args(argv)
    if not 0 <= args.seed <= MAX_SEED:
        p.error(f"--seed must be in [0, {MAX_SEED}]")

    try:
        server = Server(("127.0.0.1", args.port), make_handler(args.seed))
    except OSError:
        p.error(f"port {args.port} is in use; is the demo already open? Try --port {args.port + 1}")
    url = f"http://127.0.0.1:{args.port}/"
    print(f"demo at {url}   (Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
