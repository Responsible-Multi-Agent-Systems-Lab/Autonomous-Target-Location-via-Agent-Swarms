"""Simulation module: runs a swarm search under a given comm mode and failure mode.

Comparing communication topologies only means something if the same seed produces
the same map, the same source, the same start and the same faulty agents in every
condition, so every stochastic component draws from a seed derived here.
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional

from swarm.agent import Agent, Message
from swarm.failures import FailureModel
from swarm.field import ScalarField, choose_distant_source
from swarm.grid import Grid, Cell, generate_sparse_walls, line_of_sight

COMM_MODES = ("none", "A", "B", "C")
START_LAYOUTS = ("perimeter", "cluster")


def perimeter_anchors(grid: Grid) -> List[Cell]:
    """The four corners and the four edge midpoints, each snapped to the nearest free cell.

    An anchor is an ideal deployment point, not a guaranteed free one: a wall can
    sit on a corner, so the corner is represented by the closest cell the swarm
    can actually stand on. Duplicates are dropped, which is what collapses the
    eight anchors on a grid too small to separate them.
    """
    w, h = grid.width - 1, grid.height - 1
    ideal = [(0, 0), (w, 0), (0, h), (w, h), (w // 2, 0), (w // 2, h), (0, h // 2), (w, h // 2)]
    anchors: List[Cell] = []
    for px, py in ideal:
        nearest = min(grid.free_cells, key=lambda c: (abs(c[0] - px) + abs(c[1] - py), c))
        if nearest not in anchors:
            anchors.append(nearest)
    return anchors


def perimeter_start_positions(grid: Grid, n: int, rng: random.Random) -> List[Cell]:
    """*n* distinct free cells grouped around randomly chosen perimeter anchors.

    Agents deploy from the edges of the arena rather than from one cell, so no
    condition begins with the whole swarm sharing one neighbourhood's readings.
    Which anchors are used, and in which order agents fill them, is drawn from
    *rng*, so the layout is part of what the seed fixes. Each agent takes the
    nearest free cell to its anchor that no earlier agent claimed, which keeps
    placements distinct and walks around obstacles instead of through them.
    """
    anchors = perimeter_anchors(grid)
    rng.shuffle(anchors)
    anchors = anchors[:n]
    taken: set[Cell] = set()
    positions: List[Cell] = []
    for i in range(n):
        dist = grid.bfs_distances(anchors[i % len(anchors)])
        cell = min((c for c in dist if c not in taken), key=lambda c: (dist[c], c))
        taken.add(cell)
        positions.append(cell)
    return positions

_CORNER_KEYS = {
    "top-left": lambda w, h, x, y: (x + y, x, y),
    "top-right": lambda w, h, x, y: ((w - 1 - x) + y, x, y),
    "bottom-left": lambda w, h, x, y: (x + (h - 1 - y), x, y),
    "bottom-right": lambda w, h, x, y: ((w - 1 - x) + (h - 1 - y), x, y),
}


def corner_start_cell(grid: Grid, corner: str = "bottom-right") -> Cell:
    """Free cell closest to the requested grid corner.

    *corner* is one of 'top-left', 'top-right', 'bottom-left', 'bottom-right'.
    Ties are broken lexicographically by (x, y), same as the original
    top-left-only selection this replaces.
    """
    if corner not in _CORNER_KEYS:
        raise ValueError(f"Unknown corner {corner!r}; expected one of {list(_CORNER_KEYS)}")
    key_fn = _CORNER_KEYS[corner]
    return min(grid.free_cells, key=lambda c: key_fn(grid.width, grid.height, c[0], c[1]))


def _normalize_corners(corners: str | list[str] | tuple[str, ...]) -> List[str]:
    """Accept a single corner or an iterable; validate and de-duplicate."""
    if isinstance(corners, str):
        corners = [corners]
    seen: set[str] = set()
    out: List[str] = []
    for c in corners:
        if c not in _CORNER_KEYS:
            raise ValueError(
                f"Unknown corner {c!r}; expected one of {list(_CORNER_KEYS)}"
            )
        if c not in seen:
            seen.add(c)
            out.append(c)
    if not out:
        raise ValueError("At least one start corner must be specified.")
    return out


def scatter_start_positions(grid: Grid, origin: Cell, n: int, spread: int, rng: random.Random) -> List[Cell]:
    """*n* distinct-where-possible free cells within *spread* geodesic steps of *origin*.

    Agents starting on top of each other search redundantly. If *spread* is too
    small to hold *n* agents, the closest cells outside it fill the rest rather
    than repeating one, so a tight grid still spreads agents as far as it can.
    ``spread <= 0`` means no spread at all: every agent starts at *origin*.
    """
    if spread <= 0:
        return [origin] * n
    dist = grid.bfs_distances(origin)
    near = sorted(c for c, d in dist.items() if d <= spread)
    if len(near) >= n:
        return rng.sample(near, n)
    far = sorted((c for c in dist if c not in near), key=lambda c: dist[c])
    return near + far[: n - len(near)]


def multi_corner_start_positions(
    grid: Grid,
    corners: List[str],
    n: int,
    spread: int,
    rng: random.Random,
) -> tuple[List[Cell], List[Cell]]:
    """Split *n* agents across *corners* and scatter each group near its corner.

    Agents are distributed as evenly as possible; when *n* is not divisible by
    the number of corners, the earliest corners get the extras. Returns
    ``(start_positions, origins)`` where *origins* holds the corner start cell
    used by each group, in the same order as *corners*.
    """
    origins = [corner_start_cell(grid, c) for c in corners]
    base, extra = divmod(n, len(origins))
    positions: List[Cell] = []
    for i, origin in enumerate(origins):
        count = base + (1 if i < extra else 0)
        if count:
            positions.extend(
                scatter_start_positions(grid, origin, count, spread, rng)
            )
    return positions, origins


COMM_MODE_DESCRIPTIONS = {
    "none": "no communication (baseline)",
    "A": "global blackboard - every agent hears every agent",
    "B": "local broadcast - own observations only, within radius and line of sight",
    "C": "gossip - relayed beliefs, within radius and line of sight",
}


@dataclass
class TickRecord:
    """One row of the per-tick log."""

    tick: int
    n_arrived: int
    n_active: int
    mean_distance: float
    min_distance: float
    belief_error: float
    n_messages: int
    cells_explored: int


class Simulation:
    """A swarm of agents searching a scalar field for a hidden source."""

    def __init__(
        self,
        grid_width: int = 50,
        grid_height: int = 50,
        wall_density: float = 0.15,
        comm_radius: float = 8.0,
        walls_block_comms: bool = True,
        *,
        t_max: float = 100.0,
        decay_rate: float | None = None,
        noise_std: float = 2.0,
        num_agents: int = 15,
        w: float = 0.2,
        c1: float = 0.2,
        c2: float = 0.5,
        g: float = 1.0,
        epsilon: float = 0.2,
        epsilon_decay: float = 0.995,
        move_connectivity: int = 4,
        communication_mode: str = "C",
        start_layout: str = "perimeter",
        start_spread: int = 8,
        start_corners: str | list[str] = "bottom-right",
        arrival_radius: int = 3,
        source_distance_fraction: float = 0.6,
        convergence_fraction: float = 0.8,
        failure: FailureModel | None = None,
        seed: int | None = None,
    ):
        if communication_mode not in COMM_MODES:
            raise ValueError(
                f"Unknown communication mode {communication_mode!r}; expected one of {COMM_MODES}."
            )
        if start_layout not in START_LAYOUTS:
            raise ValueError(
                f"Unknown start layout {start_layout!r}; expected one of {START_LAYOUTS}."
            )

        self.seed = seed
        self.communication_mode = communication_mode
        self.comm_radius = comm_radius
        self.walls_block_comms = walls_block_comms
        self.arrival_radius = arrival_radius
        self.start_layout = start_layout
        self.convergence_fraction = convergence_fraction
        self.failure = failure or FailureModel(seed=seed)

        walls = generate_sparse_walls(grid_width, grid_height, wall_density, seed=seed)
        self.grid = Grid(grid_width, grid_height, walls)

        # Place the agents first, then the source far from all of them: a source
        # next to the swarm makes every condition converge immediately and measure
        # nothing. With agents on the perimeter "far" has to mean far from every
        # start, not far from one reference cell, or a corner lands on the source.
        self.start_corners = _normalize_corners(start_corners)
        if start_layout == "perimeter":
            start_positions = perimeter_start_positions(
                self.grid, num_agents, random.Random(seed)
            )
            self.start_cells = perimeter_anchors(self.grid)
        else:
            start_positions, self.start_cells = multi_corner_start_positions(
                self.grid, self.start_corners, num_agents, start_spread, random.Random(seed)
            )
        self.start_cell = self.start_cells[0]
        self.start_positions = start_positions
        self.field = ScalarField(
            self.grid,
            t_max=t_max,
            decay_rate=decay_rate,
            noise_std=noise_std,
            seed=seed,
            source=choose_distant_source(
                self.grid, start_positions, random.Random(seed), source_distance_fraction
            ),
        )
        self.agents = [
            Agent(
                agent_id=i,
                start_pos=start_positions[i],
                grid=self.grid,
                w=w,
                c1=c1,
                c2=c2,
                g=g,
                epsilon=epsilon,
                epsilon_decay=epsilon_decay,
                move_connectivity=move_connectivity,
                seed=None if seed is None else seed * 1000 + i,
            )
            for i in range(num_agents)
        ]
        self.failure.assign(self.agents)

        self.tick_count = 0
        self.log: List[TickRecord] = []
        self.convergence_tick: Optional[int] = None

    # -- communication -------------------------------------------------
    def _can_hear(self, listener: Agent, speaker: Agent) -> bool:
        """Whether *listener* is within radius and line of sight of *speaker*."""
        dx = listener.position[0] - speaker.position[0]
        dy = listener.position[1] - speaker.position[1]
        if dx * dx + dy * dy > self.comm_radius ** 2 + 1e-9:
            return False
        return not self.walls_block_comms or line_of_sight(
            self.grid, listener.position, speaker.position
        )

    def _exchange(self) -> int:
        """Run one round of communication. Returns the number of messages delivered."""
        if self.communication_mode == "none":
            return 0

        relay = self.communication_mode in ("A", "C")
        claims = [
            (a, self.failure.corrupt(a.emit(self.tick_count, relay=relay), self.tick_count))
            for a in self.agents
            if a.active
        ]

        delivered = 0
        inboxes: Dict[int, List[Message]] = {}
        for listener in self.agents:
            if not listener.active:
                continue
            heard = [
                msg
                for speaker, msg in claims
                if speaker is not listener
                and (self.communication_mode == "A" or self._can_hear(listener, speaker))
            ]
            inbox = self.failure.deliver(listener.agent_id, heard, self.tick_count)
            inboxes[listener.agent_id] = inbox
            delivered += len(inbox)

        # Deliver only after every inbox is built, so update order within a tick
        # is not itself a communication channel.
        for listener in self.agents:
            listener.receive(inboxes.get(listener.agent_id, []))
        return delivered

    # -- loop ----------------------------------------------------------
    def run_tick(self) -> TickRecord:
        """Sense, communicate, then move. One tick."""
        self.tick_count += 1

        for agent in self.agents:
            agent.active = not self.failure.is_silent(agent, self.tick_count)

        for agent in self.agents:
            if agent.active:
                agent.sense(self.field, bias=self.failure.sensor_bias(agent, self.tick_count))

        n_messages = self._exchange()

        for agent in self.agents:
            if agent.active:
                agent.decide_and_move(
                    self.field, bias=self.failure.sensor_bias(agent, self.tick_count)
                )

        record = self._measure(n_messages)
        self.log.append(record)
        # Convergence is judged against the agents still running. A crashed agent
        # cannot arrive, so counting it in the denominator would make the silent
        # failure mode unconvergeable by arithmetic rather than by coordination.
        if (
            self.convergence_tick is None
            and record.n_active > 0
            and record.n_arrived >= self.convergence_fraction * record.n_active
        ):
            self.convergence_tick = self.tick_count
        return record

    def run(self, max_ticks: int = 400, stop_on_convergence: bool = True) -> Dict[str, Any]:
        for _ in range(max_ticks):
            self.run_tick()
            if stop_on_convergence and self.convergence_tick is not None:
                break
        return self.summary(max_ticks)

    # -- measurement ---------------------------------------------------
    # Everything below reads the true source position. Agents never do.
    def _measure(self, n_messages: int) -> TickRecord:
        distances = [self.field.distance_to_source(a.position) for a in self.agents]
        leader = max(self.agents, key=lambda a: a.believed_best_reading)
        return TickRecord(
            tick=self.tick_count,
            n_arrived=sum(1 for d in distances if d <= self.arrival_radius),
            n_active=sum(1 for a in self.agents if a.active),
            mean_distance=sum(distances) / len(distances),
            min_distance=min(distances),
            belief_error=self.field.distance_to_source(leader.believed_best_position),
            n_messages=n_messages,
            cells_explored=len(set().union(*(a.visited_cells for a in self.agents))),
        )

    def summary(self, max_ticks: int) -> Dict[str, Any]:
        """Outcome of the run. ``convergence_tick`` is None when the swarm never converged."""
        last = self.log[-1]
        misled = sum(
            1
            for a in self.agents
            if self.field.distance_to_source(a.believed_best_position) > self.arrival_radius
        )
        return {
            "comm_mode": self.communication_mode,
            "failure": self.failure.label(),
            "failure_mode": self.failure.mode,
            "seed": self.seed,
            "n_agents": len(self.agents),
            "max_ticks": max_ticks,
            "convergence_tick": self.convergence_tick,
            "converged": self.convergence_tick is not None,
            "ticks_run": self.tick_count,
            "final_arrived": last.n_arrived,
            "final_active": last.n_active,
            "final_mean_distance": round(last.mean_distance, 3),
            "final_min_distance": last.min_distance,
            "final_belief_error": last.belief_error,
            "misled_agents": misled,
            "cells_explored": last.cells_explored,
            "total_messages": sum(r.n_messages for r in self.log),
            "source": self.field.source,
        }

    # -- export --------------------------------------------------------
    def export_metrics_csv(self, filepath: str) -> None:
        """Write the per-tick log to CSV."""
        with open(filepath, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(TickRecord.__annotations__))
            writer.writeheader()
            for record in self.log:
                writer.writerow(asdict(record))