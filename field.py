"""Scalar field module: generates a geodesic-distance-based heatmap with a hidden source."""

from __future__ import annotations

import math
import random
from typing import Tuple, Dict

from grid import Grid, WALL, FREE


class ScalarField:
    """A geodesic-distance-based scalar field (``"temperature"``) over a grid.

    The field is defined on FREE cells only.  WALL cells have no field value.
    The perceived heat at a cell decays with geodesic distance from a hidden
    source cell, plus optional Gaussian sensor noise.
    """

    __slots__ = ("grid", "t_max", "decay_rate", "noise_std", "_source", "_cached_distances")

    def __init__(
        self,
        grid: Grid,
        t_max: float = 100.0,
        decay_rate: float = 1.0,
        noise_std: float = 2.0,
        seed: int | None = None,
    ):
        self.grid = grid
        self.t_max = t_max
        self.decay_rate = decay_rate
        self.noise_std = noise_std
        self._cached_distances: Dict[Tuple[int, int], dict[Tuple[int, int], int]] = {}

        # Choose a hidden source cell that is guaranteed to be free
        free_cells = list(grid.free_cells)
        self._source = random.Random(seed).choice(free_cells)
        # Ensure source is not at (0,0) seed just for determinism visibility
        # The source stays fixed for the entire run

    @property
    def source(self) -> Tuple[int, int]:
        """The hidden source cell coordinates."""
        return self._source

    # -----------------------------------------------------------------
    # Distance caching per tick
    # -----------------------------------------------------------------
    def _distances_from(self, target: Tuple[int, int]) -> dict[Tuple[int, int], int]:
        """Return BFS distances from *target* across all free cells, with caching."""
        if target not in self._cached_distances:
            self._cached_distances[target] = self.grid.bfs_distances(target)
        return self._cached_distances[target]

    # -----------------------------------------------------------------
    # Field evaluation
    # -----------------------------------------------------------------
    def value_at(self, pos: Tuple[int, int], *, noise: bool = True) -> float:
        """Return the field value at *pos* (with optional sensor noise).

        The value is ``T_max * exp(-dist / decay_rate) + N(0, noise_std^2)``.
        If *pos* is a wall, returns ``float('-inf')``.
        """
        if pos not in self.grid.free_cells:
            return float("-inf")

        dist_map = self._distances_from(self._source)
        d = dist_map.get(pos, float("inf"))

        base = self.t_max * math.exp(-d / self.decay_rate)

        if noise:
            base += random.gauss(0.0, self.noise_std)
        return base

    def value_at_deterministic(self, pos: Tuple[int, int]) -> float:
        """Return the noiseless field value at *pos*."""
        if pos not in self.grid.free_cells:
            return float("-inf")
        dist_map = self._distances_from(self._source)
        d = dist_map.get(pos, float("inf"))
        return self.t_max * math.exp(-d / self.decay_rate)