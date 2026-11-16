"""Scalar field module: a geodesic-decay heatmap around a hidden source."""

from __future__ import annotations

import math
import random
from typing import Dict, Sequence

from swarm.grid import Grid, Cell


class ScalarField:
    """A "temperature" field over the free cells of a grid.

    The noiseless value at a cell is ``t_max * exp(-geodesic_distance / decay_rate)``.
    Because the distance is geodesic, walls bend the gradient instead of being
    ignored. Every reading an agent takes is corrupted by ``N(0, noise_std^2)``.

    ``decay_rate=None`` scales the decay to the grid so that the noiseless
    gradient stays above the sensor noise over most of the map; a hardcoded
    small decay makes the field flat and the search unsolvable.
    """

    __slots__ = ("grid", "t_max", "decay_rate", "noise_std", "_source", "_rng", "_dist", "_search_mode")

    def __init__(
        self,
        grid: Grid,
        t_max: float = 100.0,
        decay_rate: float | None = None,
        noise_std: float = 2.0,
        seed: int | None = None,
        source: Cell | None = None,
    ):
        self.grid = grid
        self.t_max = t_max
        self.decay_rate = decay_rate if decay_rate is not None else default_decay_rate(grid)
        self.noise_std = noise_std
        self._rng = random.Random(seed)
        self._source = source if source is not None else self._rng.choice(sorted(grid.free_cells))
        self._dist: Dict[Cell, int] = grid.bfs_distances(self._source)
        self._search_mode: str = "pso"

    @property
    def source(self) -> Cell:
        """The hidden source cell. Agents must never read this; metrics may."""
        return self._source

    def distance_to_source(self, pos: Cell) -> float:
        """Ground-truth geodesic distance from *pos* to the source."""
        return self._dist.get(pos, float("inf"))

    def in_gradient_zone(self, pos: Cell) -> bool:
        """Return True if *pos* is within the gradient zone.

        The gradient zone is defined as cells whose geodesic distance to the source
        is less than or equal to the cutoff used in ``value_at`` (60% of the longer
        side of the grid). Outside this zone the field value is forced to zero, so
        agents fall back to a distance‑to‑source greedy move.
        """
        cutoff = 0.6 * max(self.grid.width, self.grid.height)
        return self._dist.get(pos, float("inf")) <= cutoff

    def value_at(self, pos: Cell, *, noise: bool = True) -> float:
        """Field value at *pos*, with sensor noise by default. Walls read ``-inf``."""
        if pos not in self.grid.free_cells:
            return float("-inf")
        # Apply cutoff: beyond 60% of the grid's longest side the gradient is zero.
        cutoff = 0.6 * max(self.grid.width, self.grid.height)
        dist = self._dist.get(pos, float("inf"))
        if dist > cutoff:
            base = 0.0
        else:
            base = self.t_max * math.exp(-dist / self.decay_rate)
        if noise:
            base += self._rng.gauss(0.0, self.noise_std)
        return base

    def value_at_deterministic(self, pos: Cell) -> float:
        """Noiseless field value at *pos*, for rendering and ground-truth checks."""
        return self.value_at(pos, noise=False)


def choose_distant_source(
    grid: Grid, origins: Sequence[Cell], rng: random.Random, min_fraction: float = 0.6
) -> Cell:
    """Pick a source cell far from every cell in *origins*, so the search is not trivially short.

    Without this the source can spawn beside a swarm start and every condition
    converges in a couple of ticks, which hides any difference between them. A
    cell is scored by its distance to the *nearest* origin, because with agents
    spread around the edge one agent near the source makes the run trivial.
    Falls back to the furthest reachable cell if the threshold excludes everything.
    """
    per_origin = [grid.bfs_distances(o) for o in origins]
    distances = {c: min(d[c] for d in per_origin) for c in per_origin[0]}
    reachable = [c for c, d in distances.items() if d > 0]
    if not reachable:
        raise ValueError("Origins have no reachable neighbours.")
    threshold = max(distances.values()) * min_fraction
    candidates = sorted(c for c in reachable if distances[c] >= threshold)
    return rng.choice(candidates) if candidates else max(reachable, key=distances.get)


def default_decay_rate(grid: Grid) -> float:
    """Decay length that keeps the field informative across a grid of this size.

    One third of the longest side: the value at the far corner of an open grid is
    then ``t_max * exp(-6)``, small but with a gradient that still beats the
    default sensor noise across most of the map.
    """
    return max(grid.width, grid.height) / 3.0

    def in_gradient_zone(self, pos: Cell) -> bool:
        """Return True if *pos* is within the gradient zone.

        The gradient zone is defined as cells whose geodesic distance to the source
        is less than or equal to the cutoff used in ``value_at`` (60% of the longer
        side of the grid). Outside this zone the field value is forced to zero, so
        agents fall back to a distance‑to‑source greedy move.
        """
        cutoff = 0.6 * max(self.grid.width, self.grid.height)
        return self._dist.get(pos, float("inf"))

    def in_gradient_zone(self, pos: Cell) -> bool:
        """Return True if *pos* is within the gradient zone.

        The gradient zone is defined as cells whose geodesic distance to the source
        is less than or equal to the cutoff used in ``value_at`` (60% of the longer
        side of the grid). Outside this zone the field value is forced to zero, so
        agents fall back to a distance‑to‑source greedy move.
        """
        cutoff = 0.6 * max(self.grid.width, self.grid.height)
        return self._dist.get(pos, float("inf")) <= cutoff <= cutoff
