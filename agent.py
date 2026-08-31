"""Agent module: discrete-grid PSO-based agents that seek a hidden source."""

from __future__ import annotations

import random
from typing import Tuple, List, Optional

from grid import Grid


class Agent:
    """A single agent navigating a grid-based scalar field using PSO-style scoring."""

    # -----------------------------------------------------------------
    # Initialization
    # -----------------------------------------------------------------
    def __init__(
        self,
        agent_id: int,
        start_pos: Tuple[int, int],
        grid: Grid,
        *,
        w: float = 0.3,
        c1: float = 0.3,
        c2: float = 0.4,
        g: float = 0.0,
        epsilon: float = 0.15,
        epsilon_decay: float = 1.0,
        use_gradient_term: bool = False,
        move_connectivity: int = 4,  # 4 or 8
    ):
        self.agent_id = agent_id
        self.position = start_pos
        self.grid = grid
        self.w = w
        self.c1 = c1
        self.c2 = c2
        self.g = g
        self.epsilon = epsilon
        self.epsilon_decay = epsilon_decay
        self.use_gradient_term = use_gradient_term
        self.move_connectivity = move_connectivity

        # Agent state (Section 3.1)
        self.personal_best_position: Tuple[int, int] = start_pos
        self.personal_best_reading: float = float("-inf")

        self.believed_global_best_position: Tuple[int, int] = start_pos
        self.believed_global_best_reading: float = float("-inf")

        self.last_move_direction: Optional[Tuple[int, int]] = None  # (dx, dy) from previous move
        self.visited_cells: List[Tuple[int, int]] = [start_pos]
        self._prev_position: Tuple[int, int] = start_pos

    # -----------------------------------------------------------------
    # Per-tick behaviour (Section 5.1 order: Sense → Communicate → Decide & Move)
    # -----------------------------------------------------------------
    def sense(self, field: "ScalarField") -> float:
        """Read the field at the agent's current cell and update personal best.

        Returns the reading just obtained.
        """
        reading = field.value_at(self.position, noise=True)
        if reading > self.personal_best_reading:
            self.personal_best_reading = reading
            self.personal_best_position = self.position
        return reading

    def communicate(self, peers: List["Agent"]) -> None:
        """Exchange believed-global-best with peers and update own belief.

        For Mode C (gossip): adopt the highest believed_global_best_reading
        seen among peers.
        """
        for peer in peers:
            if peer.believed_global_best_reading > self.believed_global_best_reading:
                self.believed_global_best_position = peer.believed_global_best_position
                self.believed_global_best_reading = peer.believed_global_best_reading

    def decide_and_move(self, field: "ScalarField", epsilon: float | None = None) -> None:
        """Choose the next cell and move there (Sections 5.2–5.4)."""

        # Apply exploration term: with probability epsilon, move random
        eps = epsilon if epsilon is not None else self.epsilon
        if random.random() < eps:
            neighbours = self.grid.neighbours(*self.position, diagonal=self.move_connectivity == 8)
            if not neighbours:
                return  # stuck, stay put
            self._prev_position = self.position
            self.position = random.choice(neighbours)
            dx = self.position[0] - self._prev_position[0]
            dy = self.position[1] - self._prev_position[1]
            self.last_move_direction = (dx, dy)
            if self.position not in self.visited_cells:
                self.visited_cells.append(self.position)
            return

        # --- Score all valid neighbours using PSO-style function (Section 5.2) ---
        neighbours = self.grid.neighbours(*self.position, diagonal=self.move_connectivity == 8)
        if not neighbours:
            return  # stuck

        # Precompute BFS distance maps for O(1) per-neighbour lookup
        pb_dist_map = self.grid.bfs_distances(self.personal_best_position)
        bgb_dist_map = self.grid.bfs_distances(self.believed_global_best_position)

        # Compute local gradient term if enabled
        gradient_bonus = 0.0
        if self.use_gradient_term:
            # If agents can sense adjacent cells, reward moving toward higher readings
            cx, cy = self.position
            best_neighbour_reading = float("-inf")
            for nx, ny in neighbours:
                r = field.value_at_deterministic((nx, ny))
                if r > best_neighbour_reading:
                    best_neighbour_reading = r
                    best_neighbour_pos = (nx, ny)
            if best_neighbour_reading > field.value_at_deterministic(self.position):
                gradient_bonus = 1.0

        # Track the best neighbour
        best_score = float("-inf")
        best_neighbour: Optional[Tuple[int, int]] = None
        best_direction: Optional[Tuple[int, int]] = None

        for nx, ny in neighbours:
            # Momentum term: +1 if continuing in same direction as last move
            momentum = 0
            if self.last_move_direction is not None:
                ldx, ldy = self.last_move_direction
                # Direction from _prev_position to current position should match
                # the move direction we took last tick
                move_dir = (nx - self.position[0], ny - self.position[1])
                # Actually, last_move_direction is the direction we moved *to get here*.
                # To continue in the same direction, the next step should have the same delta.
                # So we check if moving from current position in the same delta would
                # take us to nx,ny. But nx,ny IS a neighbour of current position.
                # So we just check if (nx - cx, ny - cy) == (ldx, ldy)
                cx, cy = self.position
                if (nx - cx, ny - cy) == (ldx, ldy):
                    momentum = 1

            # Proximity to personal best
            d_pb = pb_dist_map.get((nx, ny), float("inf"))
            prot_pb = 1.0 / (1.0 + d_pb)

            # Proximity to believed global best
            d_bgb = bgb_dist_map.get((nx, ny), float("inf"))
            prot_bgb = 1.0 / (1.0 + d_bgb)

            # Local gradient term
            gradient_term = gradient_bonus if self.use_gradient_term else 0.0

            # PSO scoring function (Section 5.2)
            score = (
                self.w * momentum
                + self.c1 * prot_pb
                + self.c2 * prot_bgb
                + self.g * gradient_term
            )

            if score > best_score:
                best_score = score
                best_neighbour = (nx, ny)
                dx, dy = nx - self.position[0], ny - self.position[1]
                best_direction = (dx, dy)

        # Execute move
        self._prev_position = self.position
        self.position = best_neighbour  # type: ignore[assignment]
        self.last_move_direction = best_direction  # type: ignore[assignment]
        if self.position not in self.visited_cells:
            self.visited_cells.append(self.position)

    # -----------------------------------------------------------------
    # State inspection
    # -----------------------------------------------------------------
    def has_arrived(self, t_max: float, fraction: float = 0.35) -> bool:
        """Return True if personal best reading is at least *fraction* of T_max.
        
        With decay_rate ~3.0 on a ~30x30 grid, this corresponds to being
        within ~3 geodesic cells of the source.
        """
        return self.personal_best_reading >= fraction * t_max