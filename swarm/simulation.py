"""Simulation module: runs a swarm search under a given comm mode and failure mode.

Comparing communication topologies only means something if the same seed produces
the same map, the same source, the same start and the same faulty agents in every
condition, so every stochastic component draws from a seed derived here.
"""

from __future__ import annotations

import csv
import math
import random
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional

from swarm.agent import Agent, Message
from swarm.failures import FailureModel
from swarm.field import ScalarField, choose_distant_source
from swarm.grid import Grid, Cell, generate_sparse_walls, line_of_sight

COMM_MODES = ("none", "A", "B", "C")


def station_start_positions(grid: Grid, n: int, rng: random.Random, num_stations: int = 6) -> List[Cell]:
    """*n* distinct free cells, grouped around *num_stations* stations spread evenly over the grid.

    The stations sit on the lattice of cell centres whose shape best matches the grid's
    aspect ratio, each snapped to its nearest free cell. Agents are dealt round-robin to
    the stations and take the free cells geodesically nearest their station, so the swarm
    starts in clusters across the map rather than on the edge.
    """
    if n > len(grid.free_cells):
        raise ValueError(f"Grid has fewer than {n} free cells.")
    rows, cols = min(
        ((r, num_stations // r) for r in range(1, num_stations + 1) if num_stations % r == 0),
        key=lambda rc: abs(math.log(rc[1] / rc[0]) - math.log(grid.width / grid.height)),
    )
    free = sorted(grid.free_cells)
    stations = [
        min(free, key=lambda c: (c[0] - (col + 0.5) * grid.width / cols) ** 2
                              + (c[1] - (row + 0.5) * grid.height / rows) ** 2)
        for row in range(rows)
        for col in range(cols)
    ]
    chosen: List[Cell] = []
    taken: set = set()
    for i, station in enumerate(stations):
        dist = grid.bfs_distances(station)
        # Shuffle before the stable sort so equidistant cells are tie-broken by the seed, not by set order.
        order = list(free)
        rng.shuffle(order)
        order.sort(key=lambda c: dist.get(c, math.inf))
        share = n // len(stations) + (i < n % len(stations))
        picked = [c for c in order if c not in taken][:share]
        taken.update(picked)
        chosen.extend(picked)
    # Agent ids decide which agents are faulty, so the id order must not encode the station.
    rng.shuffle(chosen)
    return chosen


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
    energy_used: float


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
        arrival_radius: int = 3,
        source_distance_fraction: float = 0.6,
        num_stations: int = 6,
        source: Cell | None = None,
        gradient_fraction: float = 0.1,
        start_cells: List[Cell] | None = None,
        convergence_fraction: float = 0.8,
        move_cost: float = 1.0,
        message_cost: float = 0.1,
        verify_claims: bool = False,
        failure: FailureModel | None = None,
        seed: int | None = None,
    ):
        if communication_mode not in COMM_MODES:
            raise ValueError(
                f"Unknown communication mode {communication_mode!r}; expected one of {COMM_MODES}."
            )

        self.seed = seed
        self.communication_mode = communication_mode
        self.comm_radius = comm_radius
        self.walls_block_comms = walls_block_comms
        self.arrival_radius = arrival_radius
        self.convergence_fraction = convergence_fraction
        self.move_cost = move_cost
        self.message_cost = message_cost
        self.failure = failure or FailureModel(seed=seed)

        walls = generate_sparse_walls(grid_width, grid_height, wall_density, seed=seed)
        self.grid = Grid(grid_width, grid_height, walls)

        # Start first, then place the source far from every agent: a source next to
        # any start makes every condition converge immediately and measure nothing.
        if start_cells is None:
            start_cells = station_start_positions(
                self.grid, num_agents, random.Random(seed), num_stations
            )
        elif len(start_cells) != num_agents or not set(start_cells) <= self.grid.free_cells:
            raise ValueError(f"Need {num_agents} start cells, all free.")
        self.start_cells = list(start_cells)

        if source is None:
            source = choose_distant_source(
                self.grid, self.start_cells, random.Random(seed), source_distance_fraction
            )
        elif source not in self.grid.free_cells:
            raise ValueError(f"Source {source!r} is not a free cell.")

        self.field = ScalarField(
            self.grid,
            t_max=t_max,
            decay_rate=decay_rate,
            noise_std=noise_std,
            seed=seed,
            source=source,
            gradient_fraction=gradient_fraction,
        )

        self.agents = [
            Agent(
                agent_id=i,
                start_pos=self.start_cells[i],
                grid=self.grid,
                w=w,
                c1=c1,
                c2=c2,
                g=g,
                epsilon=epsilon,
                epsilon_decay=epsilon_decay,
                move_connectivity=move_connectivity,
                verify_claims=verify_claims,
                seed=None if seed is None else seed * 1000 + i,
            )
            for i in range(num_agents)
        ]
        self.failure.assign(self.agents)
        self.failure.place_decoy(self.field)

        self.tick_count = 0
        # Pairs that spoke this tick, for drawing. Agents move afterwards, so recomputing
        # this from their positions would show links that carried no message.
        self.last_links: set[tuple[int, int]] = set()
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
        self.last_links = set()
        if self.communication_mode == "none":
            return 0

        relay = self.communication_mode in ("A", "C")
        claims = [
            (a, self.failure.corrupt(a, a.emit(self.tick_count, relay=relay), self.tick_count))
            for a in self.agents
            if a.active
        ]

        delivered = 0
        inboxes: Dict[int, List[Message]] = {}
        for listener in self.agents:
            if not listener.active:
                continue
            in_range = [
                (speaker, msg)
                for speaker, msg in claims
                if speaker is not listener
                and (self.communication_mode == "A" or self._can_hear(listener, speaker))
            ]
            # The sender pays for every transmission it makes, whether or not the
            # failure layer later drops or delays it, so loss is never free.
            for speaker, _ in in_range:
                speaker.energy_used += self.message_cost
                self.last_links.add(tuple(sorted((speaker.agent_id, listener.agent_id))))
            heard = [msg for _, msg in in_range]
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
                before = agent.position
                agent.decide_and_move(
                    self.field, bias=self.failure.sensor_bias(agent, self.tick_count)
                )
                if agent.position != before:
                    agent.energy_used += self.move_cost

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
        # Crashed agents are left out: one that froze beside the source did not arrive.
        live = [a for a in self.agents if a.active] or self.agents
        distances = [self.field.distance_to_source(a.position) for a in live]
        leader = max(live, key=lambda a: a.believed_best_reading)
        return TickRecord(
            tick=self.tick_count,
            n_arrived=sum(1 for a, d in zip(live, distances) if a.active and d <= self.arrival_radius),
            n_active=sum(1 for a in self.agents if a.active),
            mean_distance=sum(distances) / len(distances),
            min_distance=min(distances),
            belief_error=self.field.distance_to_source(leader.believed_best_position),
            n_messages=n_messages,
            cells_explored=len(set().union(*(a.visited_cells for a in self.agents))),
            energy_used=sum(a.energy_used for a in self.agents),
        )

    def summary(self, max_ticks: int) -> Dict[str, Any]:
        """Outcome of the run. ``convergence_tick`` is None when the swarm never converged."""
        last = self.log[-1]
        misled = sum(
            1
            for a in self.agents
            if a.active
            and self.field.distance_to_source(a.believed_best_position) > self.arrival_radius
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
            "total_energy": round(last.energy_used, 3),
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