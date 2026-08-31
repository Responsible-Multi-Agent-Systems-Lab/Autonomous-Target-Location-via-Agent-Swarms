"""Visualization module: animated demo of the swarm source-search simulation."""

from __future__ import annotations

import numpy as np
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from matplotlib.colors import LinearSegmentedColormap

from grid import Grid
from field import ScalarField
from agent import Agent


# ---------------------------------------------------------------------------
# Colour map: blue (cold) → red (hot)
# ---------------------------------------------------------------------------
def make_heatmap_cmap() -> plt.cm.Colormap:
    """Create a blue→red heatmap colormap for the scalar field."""
    return plt.cm.colors.ListedColormap(
        ["#0000FF", "#00FFFF", "#FFFF00", "#FF0000"]
    )


# ---------------------------------------------------------------------------
# Visualization class
# ---------------------------------------------------------------------------
class SwarmVisualizer:
    """Runs an animated visualization of the swarm searching for a hidden source."""

    def __init__(
        self,
        grid: Grid,
        field: ScalarField,
        agents: list[Agent],
        *,
        comm_radius: float = 5.0,
        walls_block_comms: bool = True,
        agent_colors: list[str] | None = None,
    ):
        self.grid = grid
        self.field = field
        self.agents = agents
        self.comm_radius = comm_radius
        self.walls_block_comms = walls_block_comms
        self.n_agents = len(agents)
        self.cmap = make_heatmap_cmap()
        self.tick_count = 0

        # Figure setup
        self.fig, self.ax = plt.subplots(figsize=(10, 9))
        self.fig.suptitle("Swarm Source-Search Simulation", fontsize=16)

        # Heatmap background
        self._setup_heatmap()

        # Grid elements - walls
        self._draw_walls()

        # Agent scatter
        self.agent_scatter = self.ax.scatter(
            [a.position[0] for a in agents],
            [a.position[1] for a in agents],
            s=100,
            c=agent_colors or ["C0"] * self.n_agents,
            edgecolors="k",
            zorder=5,
            label="Agents",
        )

        # Believed global best markers (small triangles)
        self.belief_scatter = self.ax.scatter(
            [a.believed_global_best_position[0] for a in agents],
            [a.believed_global_best_position[1] for a in agents],
            s=30,
            marker="v",
            c="k",
            zorder=5,
            label="Believed best",
        )

        # Communication links: will be redrawn each frame as a line collection
        self.comm_collection = None

        # HUD text
        self.tick_text = self.ax.text(
            0.02, 0.95, "", transform=self.ax.transAxes, fontsize=12,
            verticalalignment="top", bbox=dict(boxstyle="round", facecolor="white", alpha=0.8),
        )
        self.arrived_text = self.ax.text(
            0.02, 0.88, "", transform=self.ax.transAxes, fontsize=12,
            verticalalignment="top", bbox=dict(boxstyle="round", facecolor="white", alpha=0.8),
        )
        self.best_reading_text = self.ax.text(
            0.02, 0.81, "", transform=self.ax.transAxes, fontsize=12,
            verticalalignment="top", bbox=dict(boxstyle="round", facecolor="white", alpha=0.8),
        )

        # Source marker (star) - shown throughout
        self.source_marker = self.ax.scatter(
            [], [], marker="*", s=200, c="yellow", edgecolors="gold", zorder=6, label="Source"
        )

        # Set axis limits
        self.ax.set_xlim(-0.5, self.grid.width - 0.5)
        self.ax.set_ylim(-0.5, self.grid.height - 0.5)
        self.ax.set_xticks(range(self.grid.width))
        self.ax.set_yticks(range(self.grid.height))
        self.ax.set_aspect("equal")
        self.ax.grid(True, alpha=0.3)
        self.ax.set_title("FREE = traversable, WALL = obstacle")

        # Legend
        self.ax.legend(loc="lower right", fontsize=9)

    # -----------------------------------------------------------------
    # Grid / wall rendering
    # -----------------------------------------------------------------
    def _setup_heatmap(self):
        """Render the scalar field as a heatmap background."""
        field_vals = np.zeros((self.grid.height, self.grid.width))
        for x in range(self.grid.width):
            for y in range(self.grid.height):
                if (x, y) in self.grid.free_cells:
                    field_vals[y, x] = self.field.value_at_deterministic((x, y))
        self.im = self.ax.imshow(
            field_vals,
            extent=(0, self.grid.width, 0, self.grid.height),
            origin="upper",
            cmap=self.cmap,
            alpha=0.8,
            vmin=0,
            vmax=100,
        )

    def _draw_walls(self):
        """Draw wall cells as black blocks."""
        wall_xs = []
        wall_ys = []
        for x in range(self.grid.width):
            for y in range(self.grid.height):
                if (x, y) not in self.grid.free_cells:
                    wall_xs.append(x)
                    wall_ys.append(y)
        if wall_xs:
            self.ax.scatter(wall_xs, wall_ys, s=100, c="black", edgecolor="black", zorder=4)
        # Store wall positions for potential updates
        self._wall_xs = wall_xs
        self._wall_ys = wall_ys

    # -----------------------------------------------------------------
    # Communication links
    # -----------------------------------------------------------------
    def _get_comm_segments(self) -> list[tuple[tuple[float, float], tuple[float, float]]]:
        """Return list of ((x_start, y_start), (x_end, y_end)) for communication links."""
        segments = []
        for i in range(self.n_agents):
            for j in range(i + 1, self.n_agents):
                a_i = self.agents[i]
                a_j = self.agents[j]
                dx = a_i.position[0] - a_j.position[0]
                dy = a_i.position[1] - a_j.position[1]
                if dx * dx + dy * dy <= self.comm_radius ** 2 + 1e-9:
                    if not self.walls_block_comms or self._line_of_sight(a_i.position, a_j.position, self.grid):
                        segments.append(((a_i.position[0], a_i.position[1]), (a_j.position[0], a_j.position[1])))
        return segments

    @staticmethod
    def _line_of_sight(a: tuple[int, int], b: tuple[int, int], grid: Grid) -> bool:
        """Bresenham line-of-sight check: returns True if no wall blocks the line."""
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
                cx, cy = y, x
            else:
                cx, cy = x, y
            if cx < 0 or cx >= grid.width or cy < 0 or cy >= grid.height:
                continue
            if (cx, cy) not in grid.free_cells:
                return False
            err -= dy
            if err < 0:
                x += 1
                err += dx
        return True

    # -----------------------------------------------------------------
    # Animation update
    # -----------------------------------------------------------------
    def update(self, frame: int):
        """Update one animation frame."""
        # Run one simulation tick
        self._advance_tick()

        # Update agent positions
        positions = [(a.position[0], a.position[1]) for a in self.agents]
        xs, ys = zip(*positions) if positions else ([], [])
        self.agent_scatter.set_offsets(list(zip(xs, ys)))

        # Update believed global best markers
        belief_positions = [(a.believed_global_best_position[0], a.believed_global_best_position[1]) for a in self.agents]
        bx, by = zip(*belief_positions) if belief_positions else ([], [])
        self.belief_scatter.set_offsets(list(zip(bx, by)))

        # Update communication links
        segments = self._get_comm_segments()
        if self.comm_collection is None:
            # Create line collection on first frame
            from matplotlib.collections import LineCollection
            self.comm_collection = self.ax.add_collection(
                LineCollection(
                    segments,
                    colors="c",
                    alpha=0.3,
                    linewidths=1,
                    zorder=2,
                )
            )
        else:
            # Update existing collection
            self.comm_collection.set_segments(segments)

        # Update HUD
        n_arrived = sum(1 for a in self.agents if a.has_arrived(self.field.t_max))
        self.tick_count += 1
        tick_str = f"Tick: {self.tick_count}"
        arrived_str = f"Arrived: {n_arrived}/{self.n_agents}"
        best_reading = max(a.personal_best_reading for a in self.agents)
        best_str = f"Best reading: {best_reading:.1f}"

        self.tick_text.set_text(tick_str)
        self.arrived_text.set_text(arrived_str)
        self.best_reading_text.set_text(best_str)

        # Update source marker
        self.source_marker.set_offsets([self.field.source])

        return (
            self.agent_scatter,
            self.belief_scatter,
            self.comm_collection,
            self.tick_text,
            self.arrived_text,
            self.best_reading_text,
            self.source_marker,
            self.im,
        )

    def _advance_tick(self):
        """Advance the simulation one tick.

        In a full integration, this would call sim.run_tick().
        For the visualization, we directly advance agent states.
        """
        # Directly advance each agent's decision and movement
        for agent in self.agents:
            agent.decide_and_move(self.field)

    # -----------------------------------------------------------------
    # Run
    # -----------------------------------------------------------------
    def run(self, max_ticks: int = 200, interval: int = 200):
        """Run the animated simulation."""
        anim = FuncAnimation(
            self.fig,
            self.update,
            frames=max_ticks,
            interval=interval,
            blit=False,
            repeat=False,
        )
        plt.tight_layout()
        plt.show()


# ---------------------------------------------------------------------------
# Entry point for quick demo
# ---------------------------------------------------------------------------
def run_visualization(
    grid_width: int = 50,
    grid_height: int = 50,
    wall_density: float = 0.15,
    num_agents: int = 10,
    comm_radius: float = 5.0,
    communication_mode: str = "C",
    seed: int | None = None,
    walls_block_comms: bool = True,
    max_ticks: int = 200,
    interval: int = 200,
):
    """Run the full simulation + visualization end-to-end."""
    from simulation import Simulation

    sim = Simulation(
        grid_width=grid_width,
        grid_height=grid_height,
        wall_density=wall_density,
        num_agents=num_agents,
        communication_mode=communication_mode,
        seed=seed,
        comm_radius=comm_radius,
        walls_block_comms=walls_block_comms,
    )

    agents = sim.agents
    visualizer = SwarmVisualizer(
        grid=sim.grid,
        field=sim.field,
        agents=agents,
        comm_radius=comm_radius,
        walls_block_comms=walls_block_comms,
    )

    visualizer.run(max_ticks=max_ticks, interval=interval)


# ---------------------------------------------------------------------------
# Standalone entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    run_visualization()