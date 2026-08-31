"""Simulation module: runs the swarm simulation with various communication modes."""

from __future__ import annotations

import csv
import random
from typing import List, Dict, Any, Optional

from grid import Grid, generate_sparse_walls
from field import ScalarField
from agent import Agent


# ---------------------------------------------------------------------------
# Simulation orchestration
# ---------------------------------------------------------------------------

class Simulation:
    """Runs a swarm of agents on a grid with a hidden source field.

    Supports three communication modes (A: global blackboard, B: local radius,
    C: gossip propagation) plus a no-communication baseline.
    """

    def __init__(
        self,
        grid_width: int = 50,
        grid_height: int = 50,
        wall_density: float = 0.15,
        comm_radius: float = 5.0,
        walls_block_comms: bool = True,
        *,
        t_max: float = 100.0,
        decay_rate: float = 1.0,
        noise_std: float = 2.0,
        num_agents: int = 10,
        w: float = 0.3,
        c1: float = 0.3,
        c2: float = 0.4,
        g: float = 0.0,
        epsilon: float = 0.15,
        epsilon_decay: float = 1.0,
        use_gradient_term: bool = False,
        move_connectivity: int = 4,
        communication_mode: str = "C",  # "A" | "B" | "C" | "none"
        seed: int | None = None,
        comm_radius_sq: Optional[float] = None,
    ):
        self.seed = seed
        if seed is not None:
            random.seed(seed)

        # Grid + walls
        walls = generate_sparse_walls(
            grid_width, grid_height, wall_density, seed=seed
        )
        self.grid: Grid = Grid(grid_width, grid_height, walls)

        # Scalar field with hidden source
        self.field: ScalarField = ScalarField(
            grid=self.grid,
            t_max=t_max,
            decay_rate=decay_rate,
            noise_std=noise_std,
            seed=seed,
        )

        # Communication settings
        self.comm_radius = comm_radius if comm_radius_sq is None else comm_radius_sq ** 0.5
        self.walls_block_comms = walls_block_comms
        self.communication_mode = communication_mode

        # Agents
        self.agents: List[Agent] = self._create_agents(
            num_agents, w, c1, c2, g, epsilon, epsilon_decay,
            use_gradient_term, move_connectivity
        )

        # Metrics logging
        self.metrics: Dict[str, Any] = {
            "convergence_tick": None,
            "convergence_agents": 0,
            "total_ticks": 0,
            "arrival_log": [],  # list of (tick, n_arrived)
            "exploration_cells": set(),
        }

        # Track per-tick state for analysis
        self.tick_count = 0
        self.comm_history: List[Dict[str, Any]] = []

    # -----------------------------------------------------------------
    # Agent creation
    # -----------------------------------------------------------------
    def _create_agents(
        self,
        num_agents: int,
        w: float,
        c1: float,
        c2: float,
        g: float,
        epsilon: float,
        epsilon_decay: float,
        use_gradient_term: bool,
        move_connectivity: int,
    ) -> List[Agent]:
        """Place all agents on (0,0) if free, otherwise nearest free cell to (0,0)."""
        # Start at (0,0) if free, otherwise find nearest free cell
        start_cell = (0, 0)
        if start_cell not in self.grid.free_cells:
            # Find nearest free cell to (0,0) using BFS
            dist_map = self.grid.bfs_distances((0, 0))
            # Find the free cell with smallest distance
            candidates = [(k, v) for k, v in dist_map.items() if k in self.grid.free_cells]
            if candidates:
                start_cell = min(candidates, key=lambda x: x[1])[0]
            else:
                start_cell = list(self.grid.free_cells)[0]

        # Ensure start cell is not the source
        if start_cell == self.field.source:
            # Find another free cell
            free_cells = list(self.grid.free_cells)
            free_cells.remove(start_cell)
            start_cell = free_cells[0] if free_cells else (0, 0)

        agents: List[Agent] = []
        for i in range(num_agents):
            agent = Agent(
                agent_id=i,
                start_pos=start_cell,
                grid=self.grid,
                w=w,
                c1=c1,
                c2=c2,
                g=g,
                epsilon=epsilon,
                epsilon_decay=epsilon_decay,
                use_gradient_term=use_gradient_term,
                move_connectivity=move_connectivity,
            )
            agents.append(agent)
        return agents

    # -----------------------------------------------------------------
    # Communication helpers
    # -----------------------------------------------------------------
    def _communication_range(self) -> float:
        """Return the communication radius for this simulation."""
        return self.comm_radius

    def _agents_in_range(self, agent: Agent) -> List[Agent]:
        """Return agents within communication range of *agent*.

        If walls_block_comms is True, we check squared Euclidean distance
        as a proxy; a more accurate line-of-sight check can be added later.
        """
        radius_sq = self.comm_radius ** 2
        in_range: List[Agent] = []
        ax, ay = agent.position
        for other in self.agents:
            if other is agent:
                continue
            bx, by = other.position
            dx = ax - bx
            dy = ay - by
            if dx * dx + dy * dy <= radius_sq + 1e-9:
                # Optional: line-of-sight check against walls
                if not self.walls_block_comms or self._line_of_sight((ax, ay), (bx, by), self.grid):
                    in_range.append(other)
        return in_range

    @staticmethod
    def _line_of_sight(a: Tuple[int, int], b: Tuple[int, int], grid: Grid) -> bool:
        """Simple line-of-sight check using grid Bresenham — returns True if no wall blocks."""
        # Implement a basic B Bresenham traversal; if any intermediate cell is a wall, blocked.
        ax, ay = a
        bx, by = b
        steep = abs(by - ay) > abs(bx - ax)
        if steep:
            ax, ay = ay, ax
            bx, by = by, bx
        if ax > bx:
            ax, bx = bx, ax
            ay, by = by, ay
        dx = bx - ax
        dy = abs(by - ay)
        err = dx // 2
        ystep = 1 if by > ay else -1
        x = ax
        for y in range(ay, by, ystep):
            if steep:
                if grid.in_bounds(y, x) and (x, y) in grid._walls:
                    return False
            else:
                if grid.in_bounds(x, y) and (x, y) in grid._walls:
                    return False
            err -= dy
            if err < 0:
                x += 1
                err += dx
        return True

    # -----------------------------------------------------------------
    # Communication modes
    # -----------------------------------------------------------------
    def _communicate_mode_a(self) -> None:
        """Mode A: Global blackboard — every agent shares with all peers every tick."""
        # In Mode A, every agent communicates with every other agent.
        # The blackboard is implicit: every agent just adopts the best reading
        # from the entire swarm. Since all agents are peers, we can just
        # let each agent communicate with a representative subset or all.
        # For simplicity, we let each agent communicate with all others.
        for agent in self.agents:
            peers = [a for a in self.agents if a is not agent]
            agent.communicate(peers)

    def _communicate_mode_b(self) -> None:
        """Mode B: Local radius broadcast — agents share only with peers within comm_radius."""
        for agent in self.agents:
            peers = self._agents_in_range(agent)
            agent.communicate(peers)

    def _communicate_mode_c(self) -> None:
        """Mode C: Gossip propagation of best-known-point on top of Mode B.

        When two agents are in range, each adopts the higher believed_global_best_reading.
        This allows information to propagate multi-hop across the swarm over successive ticks.
        """
        for agent in self.agents:
            peers = self._agents_in_range(agent)
            # Mode C: adopt peer's believed_global_best if it's better
            for peer in peers:
                if peer.believed_global_best_reading > agent.believed_global_best_reading:
                    agent.believed_global_best_position = peer.believed_global_best_position
                    agent.believed_global_best_reading = peer.believed_global_best_reading
                # Also check peer's personal best in case global hasn't been set well yet
                if peer.personal_best_reading > agent.believed_global_best_reading:
                    agent.believed_global_best_position = peer.personal_best_position
                    agent.believed_global_best_reading = peer.personal_best_reading

    # -----------------------------------------------------------------
    # Tick loop
    # -----------------------------------------------------------------
    def run_tick(self) -> Dict[str, Any]:
        """Run one simulation tick.

        Order (Section 5.1): Sense → Communicate → Decide & Move.
        Returns per-tick metrics.
        """
        self.tick_count += 1
        arrived_this_tick = 0

        # --- 1. Sense ---
        readings: Dict[int, float] = {}
        for agent in self.agents:
            reading = agent.sense(self.field)
            readings[agent.agent_id] = reading
            if agent.has_arrived(self.field.t_max, fraction=0.35):
                arrived_this_tick += 1

        # --- 2. Communicate ---
        if self.communication_mode == "A":
            self._communicate_mode_a()
        elif self.communication_mode == "B":
            self._communicate_mode_b()
        elif self.communication_mode == "C":
            self._communicate_mode_c()
        # "none" means no communication — believed_global_best stays as-is

        # --- 3. Decide & Move ---
        for agent in self.agents:
            agent.decide_and_move(self.field)

        # --- 4. Track metrics ---
        n_arrived = sum(1 for a in self.agents if a.has_arrived(self.field.t_max))
        self.metrics["arrival_log"].append((self.tick_count, n_arrived))

        # Track exploration: cells visited by at least one agent
        for agent in self.agents:
            self.metrics["exploration_cells"].update(agent.visited_cells)

        # Check convergence: 90% of agents arrived
        convergence_threshold = 0.9
        if self.metrics["convergence_tick"] is None and n_arrived >= convergence_threshold * len(self.agents):
            self.metrics["convergence_tick"] = self.tick_count
            self.metrics["convergence_agents"] = n_arrived

        self.metrics["total_ticks"] = self.tick_count
        self.metrics["convergence_agents"] = n_arrived

        # Communication history (for analysis)
        comm_info = {
            "tick": self.tick_count,
            "mode": self.communication_mode,
            "n_messages": sum(len(self._agents_in_range(a)) for a in self.agents) // 2,  # avoid double count
        }
        if self.walls_block_comms:
            comm_info["walls_block_comms"] = True
        self.comm_history.append(comm_info)

        return self.metrics.copy()

    # -----------------------------------------------------------------
    # Run full simulation
    # -----------------------------------------------------------------
    def run(self, max_ticks: int = 500) -> Dict[str, Any]:
        """Run the simulation until convergence or max_ticks reached."""
        for _ in range(max_ticks):
            self.run_tick()
            if self.metrics["convergence_tick"] is not None:
                break

        # Final metrics
        self.metrics["convergence_tick"] = self.metrics["convergence_tick"] or max_ticks
        self.metrics["total_ticks"] = self.tick_count
        self.metrics["n_agents"] = len(self.agents)
        self.metrics["grid_width"] = self.grid.width
        self.metrics["grid_height"] = self.grid.height
        self.metrics["source"] = self.field.source

        return self.metrics.copy()

    # -----------------------------------------------------------------
    # CSV export for metrics
    # -----------------------------------------------------------------
    def export_metrics_csv(self, filepath: str) -> None:
        """Write per-tick arrival data to CSV."""
        with open(filepath, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["tick", "n_arrived"])
            for tick, n_arrived in self.metrics["arrival_log"]:
                writer.writerow([tick, n_arrived])