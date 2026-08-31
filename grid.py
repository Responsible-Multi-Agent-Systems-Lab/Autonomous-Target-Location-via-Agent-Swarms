"""Grid module: generates a 2D grid with walls and validates connectivity."""

from __future__ import annotations

from collections import deque
from typing import Set, Tuple

WALL = "WALL"
FREE = "FREE"


class Grid:
    """A 2D grid of cells, some of which are walls.

    The grid is stored as a set of wall coordinates; all other cells are free.
    Connectivity is verified using a breadth-first search so that no free cell
    becomes isolated.
    """

    __slots__ = ("width", "height", "_walls", "_free")

    def __init__(self, width: int, height: int, walls: Set[Tuple[int, int]] | None = None):
        self.width = width
        self.height = height
        if walls is None:
            walls = set()
        self._walls = set(walls)
        self._free = {
            (x, y)
            for x in range(width)
            for y in range(height)
            if (x, y) not in self._walls
        }
        if not self._is_connected():
            raise ValueError("Generated grid is not fully connected.")

    # -----------------------------------------------------------------
    # Connectivity validation
    # -----------------------------------------------------------------
    def _is_connected(self) -> bool:
        """Return True iff every free cell can reach every other free cell."""
        if not self._free:
            return False
        start = next(iter(self._free))
        visited = {start}
        queue = deque([start])
        neighbours = [(1, 0), (-1, 0), (0, 1), (0, -1)]
        while queue:
            cx, cy = queue.popleft()
            for dx, dy in neighbours:
                nx, ny = cx + dx, cy + dy
                if (
                    0 <= nx < self.width
                    and 0 <= ny < self.height
                    and (nx, ny) in self._free
                    and (nx, ny) not in visited
                ):
                    visited.add((nx, ny))
                    queue.append((nx, ny))
        return len(visited) == len(self._free)

    # -----------------------------------------------------------------
    # Distance queries (BFS-based geodesic distance)
    # -----------------------------------------------------------------
    def bfs_distances(self, start: Tuple[int, int]) -> dict[Tuple[int, int], int]:
        """Return a dictionary mapping every reachable free cell to its BFS distance from *start*.

        The start cell has distance 0.  Unreachable cells are omitted.
        """
        if start not in self._free:
            raise ValueError("Start cell must be a free cell.")
        dist: dict[Tuple[int, int], int] = {start: 0}
        queue = deque([start])
        neighbours = [(1, 0), (-1, 0), (0, 1), (0, -1)]
        while queue:
            cx, cy = queue.popleft()
            for dx, dy in neighbours:
                nx, ny = cx + dx, cy + dy
                if (
                    0 <= nx < self.width
                    and 0 <= ny < self.height
                    and (nx, ny) in self._free
                    and (nx, ny) not in dist
                ):
                    dist[(nx, ny)] = dist[(cx, cy)] + 1
                    queue.append((nx, ny))
        return dist

    def geodesic_distance(self, a: Tuple[int, int], b: Tuple[int, int]) -> int:
        """Return the shortest-path distance between two free cells, respecting walls.

        If either cell is unreachable, returns ``float('inf')``.
        """
        if a not in self._free or b not in self._free:
            return float("inf")
        dist: dict[Tuple[int, int], int] = {a: 0}
        queue = deque([a])
        neighbours = [(1, 0), (-1, 0), (0, 1), (0, -1)]
        while queue:
            cx, cy = queue.popleft()
            if (cx, cy) == b:
                return dist[(cx, cy)]
            for dx, dy in neighbours:
                nx, ny = cx + dx, cy + dy
                if (
                    0 <= nx < self.width
                    and 0 <= ny < self.height
                    and (nx, ny) in self._free
                    and (nx, ny) not in dist
                ):
                    dist[(nx, ny)] = dist[(cx, cy)] + 1
                    queue.append((nx, ny))
        return float("inf")

    # -----------------------------------------------------------------
    # Neighbour queries (movement)
    # -----------------------------------------------------------------
    def neighbours(self, x: int, y: int, *, diagonal: bool = False) -> List[Tuple[int, int]]:
        """Return all free, in‑bounds neighbours of (x, y).

        By default only the 4 orthogonal directions are returned.
        Set *diagonal* to ``True`` to include the four diagonal cells.
        """
        candidates = [
            (x + 1, y),
            (x - 1, y),
            (x, y + 1),
            (x, y - 1),
        ]
        if diagonal:
            candidates += [
                (x + 1, y + 1),
                (x + 1, y - 1),
                (x - 1, y + 1),
                (x - 1, y - 1),
            ]
        return [
            (nx, ny)
            for nx, ny in candidates
            if self.in_bounds(nx, ny) and (nx, ny) in self._free
        ]

    def in_bounds(self, x: int, y: int) -> bool:
        """Return True if (x, y) is within the grid boundaries."""
        return 0 <= x < self.width and 0 <= y < self.height

    @property
    def walls(self) -> Set[Tuple[int, int]]:
        """Set of wall coordinates."""
        return self._walls

    @property
    def free_cells(self) -> Set[Tuple[int, int]]:
        """Set of free (non-wall) coordinates."""
        return self._free

    def __repr__(self) -> str:
        return f"Grid({self.width}x{self.height}, {len(self._walls)} walls)"


def generate_sparse_walls(
    width: int, height: int, p_wall: float = 0.15, seed: int | None = None
) -> Set[Tuple[int, int]]:
    """Generate a set of wall coordinates using independent per-cell probability.

    Each cell becomes a wall independently with probability *p_wall*.
    The returned set is guaranteed to leave the grid fully connected; if the
    random generation produces an disconnected grid the function repeats until
    a valid configuration is found (may take many iterations for high densities).
    """
    import random

    if seed is not None:
        random.seed(seed)

    while True:
        walls = {
            (x, y)
            for x in range(width)
            for y in range(height)
            if random.random() < p_wall
        }
        free = {(x, y) for x in range(width) for y in range(height) if (x, y) not in walls}
        if _is_connected(width, height, walls, free):
            return walls


def _is_connected(
    w: int, h: int, walls: Set[Tuple[int, int]], free: Set[Tuple[int, int]]
) -> bool:
    """Check that every free cell is reachable from every other free cell (4-connected)."""
    if not free:
        return False
    start = next(iter(free))
    visited = {start}
    queue = deque([start])
    neighbours = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    while queue:
        cx, cy = queue.popleft()
        for dx, dy in neighbours:
            nx, ny = cx + dx, cy + dy
            if (
                0 <= nx < w
                and 0 <= ny < h
                and (nx, ny) in free
                and (nx, ny) not in visited
            ):
                visited.add((nx, ny))
                queue.append((nx, ny))
    return len(visited) == len(free)