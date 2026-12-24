"""Agent module: discrete-grid PSO-style agents that seek a hidden source.

An agent knows only three things: the noisy readings it takes from its own cell
and the cells adjacent to it, its own history, and the messages it receives. It
never sees the source position or the global state of the swarm.
"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass
from typing import List, Optional, Tuple

from swarm.grid import Grid, Cell

SEARCH_MODES = ("bfs", "dfs", "random", "least", "levy")


@dataclass(frozen=True)
class Message:
    """A claim broadcast by one agent: "the best reading I know of is X, at P".

    Making the claim an explicit value rather than a direct attribute read is what
    lets the failure layer corrupt, delay or drop it.
    """

    sender_id: int
    position: Cell
    reading: float
    tick: int


class Agent:
    """A single searcher moving one cell per tick over a scalar field."""

    def __init__(
        self,
        agent_id: int,
        start_pos: Cell,
        grid: Grid,
        *,
        w: float = 0.2,
        c1: float = 0.2,
        c2: float = 0.5,
        g: float = 1.0,
        epsilon: float = 0.2,
        epsilon_decay: float = 0.995,
        epsilon_min: float = 0.02,
        pull_margin: float = 4.0,
        move_connectivity: int = 4,
        levy_alpha: float = 2.0,
        signal_threshold: float = 6.0,
        found_fraction: float = 0.9,
        verify_claims: bool = False,
        seed: int | None = None,
    ):
        self.agent_id = agent_id
        self.position = start_pos
        self.grid = grid
        self.w = w
        self.c1 = c1
        self.c2 = c2
        self.g = g
        self.signal_threshold = signal_threshold
        self.found_fraction = found_fraction
        self.epsilon = epsilon
        self.epsilon_decay = epsilon_decay
        self.epsilon_min = min(epsilon_min, epsilon)
        self.pull_margin = pull_margin
        self.move_connectivity = move_connectivity
        self.levy_alpha = levy_alpha
        self.verify_claims = verify_claims
        self.seed = seed
        self.rng = random.Random()
        self.noise_rng = random.Random()
        self._tick = 0
        self._reseed()

        self.personal_best_position: Cell = start_pos
        self.personal_best_reading: float = float("-inf")
        self.believed_best_position: Cell = start_pos
        self.believed_best_reading: float = float("-inf")

        self.last_move_direction: Optional[Tuple[int, int]] = None
        self.visited_cells: set[Cell] = {start_pos}
        # Cells left behind by DFS, most recent last, so the agent can backtrack.
        self._trail: List[Cell] = []
        self._visits: dict[Cell, int] = {start_pos: 1}
        # Lévy walk state: the current heading and how many more steps to take on it.
        self._levy_dir: Optional[Tuple[int, int]] = None
        self._levy_left = 0
        self.active = True
        self.energy_used = 0.0
        self.last_reading: float = float("-inf")
        # Running mean per visited cell. A single noisy sample is biased upward
        # whenever the swarm keeps the maximum over many samples, which inflates
        # every belief and makes a cold cell look like the source.
        self._sums: dict[Cell, float] = {}
        self._counts: dict[Cell, int] = {}

    def _reseed(self) -> None:
        """Give this tick its own random draws, whatever happened on earlier ticks.

        On one running stream, a single late or missing message shifts every later draw.
        The faulty swarm then searches along different random paths, and can win by luck.
        """
        if self.seed is not None:
            self.rng.seed(f"move-{self.seed}-{self._tick}")
            self.noise_rng.seed(f"noise-{self.seed}-{self._tick}")

    # -- Sense ---------------------------------------------------------
    def sense(self, field, bias: float = 0.0) -> float:
        """Read the current cell and update the personal best.

        *bias* is an additive sensor miscalibration injected by the failure layer;
        it is applied to the reading the agent believes, not to the field.
        """
        self._tick += 1
        self._reseed()
        sample = field.value_at(self.position, rng=self.noise_rng) + bias
        self._sums[self.position] = self._sums.get(self.position, 0.0) + sample
        self._counts[self.position] = self._counts.get(self.position, 0) + 1
        estimate = self._sums[self.position] / self._counts[self.position]

        self.last_reading = estimate

        # Belief revision: standing on a cell, direct measurement overrules hearsay
        # about that cell, downward as well as upward. Without this a belief can
        # only ever ratchet up, so one lucky reading becomes permanent swarm dogma
        # that nobody is able to retract.
        if self.personal_best_position == self.position:
            self.personal_best_reading = estimate
        elif estimate > self.personal_best_reading:
            self.personal_best_reading = estimate
            self.personal_best_position = self.position

        if self.believed_best_position == self.position:
            self.believed_best_reading = estimate
        elif estimate > self.believed_best_reading:
            self.believed_best_reading = estimate
            self.believed_best_position = self.position

        if self.personal_best_reading > self.believed_best_reading:
            self.believed_best_reading = self.personal_best_reading
            self.believed_best_position = self.personal_best_position
        return estimate

    # -- Communicate ---------------------------------------------------
    def emit(self, tick: int, *, relay: bool = True) -> Message:
        """The claim this agent broadcasts this tick.

        With *relay* the agent forwards the best claim it knows of, including
        things it only heard about, so information travels multi-hop. Without it
        the agent reports only what it measured itself.
        """
        if relay:
            return Message(self.agent_id, self.believed_best_position, self.believed_best_reading, tick)
        return Message(self.agent_id, self.personal_best_position, self.personal_best_reading, tick)

    def receive(self, messages: List[Message]) -> None:
        """Adopt the strongest claim heard, if it beats what this agent believes.

        An agent has no way to check a claim, so a single inflated reading can
        capture the belief of everyone that hears it. That is the point.

        With *verify_claims* the agent ignores claims about a cell it has measured
        itself. Without it, a liar that repeats its claim every tick is believed again
        one tick after the agent stood on the cell and found nothing there.
        """
        for msg in messages:
            if self.verify_claims and msg.position in self._counts:
                continue
            if msg.reading > self.believed_best_reading:
                self.believed_best_reading = msg.reading
                self.believed_best_position = msg.position

    # -- Explore outside the gradient zone -----------------------------
    def _explore_step(self, neighbours: List[Cell], mode: str) -> Cell:
        if mode == "dfs":
            return self._dfs_step(neighbours)
        if mode == "bfs":
            return self._bfs_step(neighbours)
        if mode == "least":
            return self._least_step(neighbours)
        if mode == "levy":
            return self._levy_step(neighbours)
        return self.rng.choice(neighbours)

    def _least_step(self, neighbours: List[Cell]) -> Cell:
        """Step onto the neighbour this agent has stood on least often (ant-style coverage)."""
        fewest = min(self._visits.get(n, 0) for n in neighbours)
        return self.rng.choice([n for n in neighbours if self._visits.get(n, 0) == fewest])

    def _levy_step(self, neighbours: List[Cell]) -> Cell:
        """Run straight for a heavy-tailed number of steps, then turn to a random heading.

        Run lengths follow a Pareto law with shape ``levy_alpha``, so the walk is mostly
        short hops with occasional long straight sweeps across the map.
        """
        if self._levy_left <= 0 or self._levy_dir is None:
            pick = self.rng.choice(neighbours)
            self._levy_dir = (pick[0] - self.position[0], pick[1] - self.position[1])
            longest = max(self.grid.width, self.grid.height)
            self._levy_left = min(longest, int(self.rng.paretovariate(self.levy_alpha)))
        ahead = (self.position[0] + self._levy_dir[0], self.position[1] + self._levy_dir[1])
        if ahead in neighbours:
            self._levy_left -= 1
            return ahead
        self._levy_left = 0
        return self.rng.choice(neighbours)

    def _bfs_step(self, neighbours: List[Cell]) -> Cell:
        """First step toward the nearest frontier: a visited cell with an unvisited neighbour.

        The search runs only through cells this agent has already walked, so it uses the
        agent's own history and never the field.
        """
        diagonal = self.move_connectivity == 8
        parent: dict[Cell, Optional[Cell]] = {self.position: None}
        queue = deque([self.position])
        frontier = None
        while queue and frontier is None:
            cell = queue.popleft()
            around = self.grid.neighbours(*cell, diagonal=diagonal)
            if any(n not in self.visited_cells for n in around):
                frontier = cell
                break
            for n in around:
                if n in self.visited_cells and n not in parent:
                    parent[n] = cell
                    queue.append(n)
        if frontier is None:
            return self.rng.choice(neighbours)
        if frontier == self.position:
            return self.rng.choice([n for n in neighbours if n not in self.visited_cells])
        step = frontier
        while parent[step] != self.position:
            step = parent[step]
        return step

    def _dfs_step(self, neighbours: List[Cell]) -> Cell:
        """Go to an unvisited neighbour if there is one, otherwise backtrack along the trail."""
        unvisited = [n for n in neighbours if n not in self.visited_cells]
        if unvisited:
            self._trail.append(self.position)
            return self.rng.choice(unvisited)
        # A random or gradient step leaves the trail behind, so its end may not be adjacent.
        # Popping it anyway would teleport the agent.
        if self._trail and self._trail[-1] in neighbours:
            return self._trail.pop()
        self._trail.clear()
        return self.rng.choice(neighbours)

    # -- Decide & move -------------------------------------------------
    def decide_and_move(self, field, bias: float = 0.0) -> None:
        """Score every reachable neighbour and step onto the best one."""
        neighbours = self.grid.neighbours(*self.position, diagonal=self.move_connectivity == 8)
        if not neighbours:
            return

        if self.rng.random() < self.epsilon:
            target = self.rng.choice(neighbours)
        else:
            # A reading near the noise floor carries no gradient, so the agent searches
            # what it has already seen instead of the field. From flat ground it answers
            # only a peer claim near t_max, which means someone stands at the source: a
            # weaker claim may be a noise peak, and following one herds the whole swarm
            # onto an empty cell. Asking the field whether it is in range would leak the
            # source.
            heard_found = self.believed_best_reading >= self.found_fraction * field.t_max
            if self.last_reading < self.signal_threshold and not heard_found:
                target = self._explore_step(neighbours, getattr(field, "_search_mode", "bfs"))
            else:
                pb_dist = self.grid.bfs_distances(self.personal_best_position)
                bb_dist = self.grid.bfs_distances(self.believed_best_position)
                cx, cy = self.position
                here_pb = pb_dist.get(self.position, 0)
                here_bb = bb_dist.get(self.position, 0)
                # Only chase a remembered or reported cell while it is meaningfully
                # better than where the agent already stands. Without this gate the
                # agent is pinned to its own starting cell, which is its own first
                # personal best, and the swarm never leaves the corner.
                pull_pb = 1.0 if (
                    self.personal_best_position != self.position
                    and self.personal_best_reading > self.last_reading + self.pull_margin
                ) else 0.0
                pull_bb = 1.0 if (
                    self.believed_best_position != self.position
                    and self.believed_best_reading > self.last_reading + self.pull_margin
                ) else 0.0
                scored = []
                for n in neighbours:
                    momentum = 1.0 if self.last_move_direction == (n[0] - cx, n[1] - cy) else 0.0
                    # Attraction is the distance this step saves, not 1/(1+d). The
                    # reciprocal form is almost flat once a target is more than a few
                    # cells away, so sensor noise outweighs it and the agent drifts off
                    # a target it is actively trying to reach.
                    toward_pb = pull_pb * (here_pb - pb_dist.get(n, here_pb + 1))
                    toward_bb = pull_bb * (here_bb - bb_dist.get(n, here_bb + 1))
                    # Local sensing: the agent samples the adjacent cell, noise and all.
                    sensed = (field.value_at(n, rng=self.noise_rng) + bias) / field.t_max
                    score = (
                        self.w * momentum
                        + self.c1 * toward_pb
                        + self.c2 * toward_bb
                        + self.g * sensed
                    )
                    scored.append((score, n))
                best = max(s for s, _ in scored)
                # Random tie-break: iteration order is a direction bias, not a decision.
                target = self.rng.choice([n for s, n in scored if s == best])

        self.last_move_direction = (target[0] - self.position[0], target[1] - self.position[1])
        self.position = target
        self.visited_cells.add(target)
        self._visits[target] = self._visits.get(target, 0) + 1
        self.epsilon = max(self.epsilon_min, self.epsilon * self.epsilon_decay)
