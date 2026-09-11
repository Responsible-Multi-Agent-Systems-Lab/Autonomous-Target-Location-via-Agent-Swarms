"""Grid module: a 2D grid with walls, connectivity validation and geodesic distances."""

from __future__ import annotations

import random
from collections import deque
from typing import Dict, List, Set, Tuple

WALL = "WALL"
FREE = "FREE"

_NEIGHBOUR_DELTAS = ((1, 0), (-1, 0), (0, 1), (0, -1))
_DIAGONAL_DELTAS = ((1, 1), (1, -1), (-1, 1), (-1, -1))

Cell = Tuple[int, int]


def _reachable(free: Set[Cell], start: Cell) -> Set[Cell]:
    """Return every free cell reachable from *start* by 4-connected steps."""
    visited = {start}
    queue = deque([start])
    while queue:
        cx, cy = queue.popleft()
        for dx, dy in _NEIGHBOUR_DELTAS:
            n = (cx + dx, cy + dy)
            if n in free and n not in visited:
                visited.add(n)
                queue.append(n)
    return visited


class Grid:
    """A 2D grid of cells, some of which are walls.

    Walls are immutable for the lifetime of the grid, so BFS distance maps are
    cached per source cell and reused across ticks and agents.
    """

    __slots__ = ("width", "height", "_walls", "_free", "_dist_cache")

    def __init__(self, width: int, height: int, walls: Set[Cell] | None = None):
        self.width = width
        self.height = height
        self._walls = set(walls or ())
        self._free = {
            (x, y)
            for x in range(width)
            for y in range(height)
            if (x, y) not in self._walls
        }
        self._dist_cache: Dict[Cell, Dict[Cell, int]] = {}
        if not self._free or len(_reachable(self._free, next(iter(self._free)))) != len(self._free):
            raise ValueError("Generated grid is not fully connected.")

    def bfs_distances(self, start: Cell) -> Dict[Cell, int]:
        """Geodesic distance from *start* to every reachable free cell, memoised.

        The returned dict is the live cache entry — callers must not mutate it.
        """
        cached = self._dist_cache.get(start)
        if cached is not None:
            return cached
        if start not in self._free:
            raise ValueError("Start cell must be a free cell.")
        dist = {start: 0}
        queue = deque([start])
        while queue:
            cx, cy = queue.popleft()
            d = dist[(cx, cy)] + 1
            for dx, dy in _NEIGHBOUR_DELTAS:
                n = (cx + dx, cy + dy)
                if n in self._free and n not in dist:
                    dist[n] = d
                    queue.append(n)
        self._dist_cache[start] = dist
        return dist

    def geodesic_distance(self, a: Cell, b: Cell) -> float:
        """Shortest wall-respecting path length between two free cells, else ``inf``."""
        if a not in self._free or b not in self._free:
            return float("inf")
        return self.bfs_distances(a).get(b, float("inf"))

    def neighbours(self, x: int, y: int, *, diagonal: bool = False) -> List[Cell]:
        """Every free, in-bounds neighbour of (x, y)."""
        deltas = _NEIGHBOUR_DELTAS + _DIAGONAL_DELTAS if diagonal else _NEIGHBOUR_DELTAS
        return [(x + dx, y + dy) for dx, dy in deltas if (x + dx, y + dy) in self._free]

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def is_free(self, cell: Cell) -> bool:
        return cell in self._free

    @property
    def walls(self) -> Set[Cell]:
        return self._walls

    @property
    def free_cells(self) -> Set[Cell]:
        return self._free

    def __repr__(self) -> str:
        return f"Grid({self.width}x{self.height}, {len(self._walls)} walls)"


def generate_sparse_walls(
    width: int, height: int, p_wall: float = 0.15, seed: int | None = None
) -> Set[Cell]:
    """Random per-cell walls, resampled until the free space is fully connected."""
    rng = random.Random(seed)
    for _ in range(1000):
        walls = {
            (x, y)
            for x in range(width)
            for y in range(height)
            if rng.random() < p_wall
        }
        free = {(x, y) for x in range(width) for y in range(height) if (x, y) not in walls}
        if free and len(_reachable(free, next(iter(free)))) == len(free):
            return walls
    raise ValueError(f"No connected layout found at p_wall={p_wall} after 1000 attempts.")


def line_of_sight(grid: Grid, a: Cell, b: Cell) -> bool:
    """True if the straight segment a-b crosses no wall cell.

    Walks the dominant axis and tests the cell nearest the segment at each step,
    endpoints included. Used to decide whether two agents can hear each other.
    """
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    steps = max(abs(dx), abs(dy))
    if steps == 0:
        return grid.is_free(a)
    for i in range(steps + 1):
        t = i / steps
        cell = (round(ax + dx * t), round(ay + dy * t))
        if not grid.is_free(cell):
            return False
    return True
