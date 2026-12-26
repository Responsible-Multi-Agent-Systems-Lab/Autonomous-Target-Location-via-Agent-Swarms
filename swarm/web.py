"""Browser demo: a healthy swarm beside the same swarm with a fault, on the same map.

The server runs ``Simulation.run_tick`` and streams every tick to the page as one
JSON line. The page only draws what arrived, so the picture stays evidence about
the thing under study. It opens at the setting the paper measures. The visitor may move the
leak and change how many agents there are and how many fail; use ``swarm.sweep`` for the rest.

    python -m swarm.web --seed 3
"""

from __future__ import annotations

import argparse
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
SETTING = {"grid": 40, "agents": 12, "n_faulty": 3, "comm_radius": 8.0, "ticks": 600}
MAX_BODY = 4096
MAX_SEED = 999_999
MIN_AGENTS, MAX_AGENTS = 3, 30


def check_request(p) -> dict:
    if not isinstance(p, dict):
        raise ValueError("Expected a JSON object.")
    comm, failure, seed, agents, n, check = (p.get(k) for k in ("comm", "failure", "seed", "n_agents", "n_faulty", "check"))
    if comm not in COMM_MODES:
        raise ValueError(f"comm must be one of {COMM_MODES}.")
    if failure not in FAILURE_MODES:
        raise ValueError(f"failure must be one of {FAILURE_MODES}.")
    if type(seed) is not int or not 0 <= seed <= MAX_SEED:
        raise ValueError(f"seed must be an integer in [0, {MAX_SEED}].")
    if type(check) is not bool:
        raise ValueError("check must be true or false.")
    if type(agents) is not int or not MIN_AGENTS <= agents <= MAX_AGENTS:
        raise ValueError(f"n_agents must be an integer in [{MIN_AGENTS}, {MAX_AGENTS}].")
    if type(n) is not int or not 1 <= n < agents:
        raise ValueError("n_faulty must be at least 1 and less than n_agents.")
    source = p.get("source")
    if source is not None:
        if not (isinstance(source, list) and len(source) == 2
                and all(type(v) is int and 0 <= v < SETTING["grid"] for v in source)):
            raise ValueError("source must be a cell of the grid.")
        source = tuple(source)
    return {"comm": comm, "failure": failure, "seed": seed, "n_agents": agents, "n_faulty": n, "check": check, "source": source}


def needed(p: dict) -> int:
    """How many agents must reach the leak, the same number in both swarms.

    Two thirds of the swarm, as in the experiments, unless so many crash that fewer are left.
    """
    two_thirds = -(-2 * p["n_agents"] // 3)
    return min(two_thirds, p["n_agents"] - p["n_faulty"]) if p["failure"] == "silent" else two_thirds


def build_pair(p: dict) -> list[Simulation]:
    """The healthy swarm, then the same swarm on the same seed with the fault."""
    return [
        Simulation(
            grid_width=SETTING["grid"],
            grid_height=SETTING["grid"],
            num_agents=p["n_agents"],
            convergence_fraction=needed(p) / p["n_agents"],
            comm_radius=SETTING["comm_radius"],
            communication_mode=p["comm"],
            verify_claims=p["check"],
            failure=FailureModel(mode=mode, n_faulty=p["n_faulty"], seed=p["seed"]),
            seed=p["seed"],
            source=p.get("source"),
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


def working(sim: Simulation) -> list:
    return [a for a in sim.agents if a.agent_id not in sim.failure.faulty_ids]


def trapped(sim: Simulation) -> bool:
    """Whether every working agent stands at the false leak."""
    distance = sim.grid.bfs_distances(sim.failure.decoy)
    return all(distance[a.position] <= sim.arrival_radius for a in working(sim))


def frame(sim: Simulation) -> dict:
    return {
        "pos": [a.position for a in sim.agents],
        "links": sorted(sim.last_links),
        "fooled": fooled(sim),
        "arrived": sim.log[-1].n_arrived if sim.log else 0,
        "active": sum(a.active for a in sim.agents),
        "done": sim.convergence_tick,
        "trapped": None,
        "checked": sum(sim.failure.decoy in a.visited_cells for a in working(sim)),
        "searched": round(100 * sim.log[-1].cells_explored / len(sim.grid.free_cells)) if sim.log else 0,
        "messages": sum(r.n_messages for r in sim.log),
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
        "needed": needed(p),
        "max_ticks": SETTING["ticks"],
        "radius": SETTING["comm_radius"],
        "frames": [frame(s) for s in sims],
    }
    # Agents that trust every message never left the false leak again in 287 measured runs, so
    # such a run ends there. Agents that check for themselves do leave, so theirs goes on.
    can_trap = p["failure"] == "byzantine" and not p["check"]
    is_trapped = False
    for tick in range(1, SETTING["ticks"] + 1):
        frames = []
        for sim in sims:
            if sim.convergence_tick is not None or (sim is faulty and is_trapped):
                frames.append(None)
                continue
            sim.run_tick()
            frames.append(frame(sim))
            if sim is faulty and can_trap and sim.convergence_tick is None and trapped(sim):
                is_trapped = True
                frames[-1]["trapped"] = tick
        if not any(frames):
            break
        yield {"type": "tick", "tick": tick, "frames": frames}
    yield {"type": "end"}


def is_local(host: str | None) -> bool:
    try:
        return urlsplit(f"//{host or ''}").hostname in ("127.0.0.1", "localhost")
    except ValueError:
        return False


def make_handler(seed: int):
    page = PAGE.read_text(encoding="utf-8").replace("__SEED__", str(seed)).encode()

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
            try:
                length = int(self.headers["Content-Length"])
                if not 0 < length <= MAX_BODY:
                    raise ValueError("Content-Length out of range.")
                self.connection.settimeout(10)
                # Read before any refusal: closing with unread data makes Windows reset the
                # connection, and the visitor gets an error instead of the answer.
                body = self.rfile.read(length)
                if not self.allowed():
                    return
                messages = stream(check_request(json.loads(body)))
                # Building the swarms is what finds out that the chosen leak is inside a wall.
                setup = next(messages)
                self.connection.settimeout(None)
            except (ValueError, TypeError, OSError, RecursionError):
                self.send_error(400)
                return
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
