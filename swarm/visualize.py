"""Live animation of a swarm search, driven by the real simulation loop.

The animation is a view onto a ``Simulation``; it calls ``run_tick`` and renders
whatever state that produced. It must never advance agents itself, or the picture
stops being evidence about the thing under study.

    python visualize.py --comm C --failure byzantine --n-faulty 2 --seed 3

    # spawn groups at all four corners
    python visualize.py --comm C --agents 16 \
        --corners top-left,top-right,bottom-left,bottom-right

    # two opposite corners
    python visualize.py --comm C --agents 12 --corners top-left,bottom-right
"""

from __future__ import annotations

import argparse
import sys

import numpy as np
import matplotlib
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.collections import LineCollection

from swarm.failures import MODES as FAILURE_MODES, FailureModel
from swarm.grid import line_of_sight
from swarm.simulation import COMM_MODES, COMM_MODE_DESCRIPTIONS, START_LAYOUTS, Simulation


class SwarmVisualizer:
    """Renders one ``Simulation`` as it runs."""

    def __init__(self, sim: Simulation):
        self.sim = sim
        self.fig, self.ax = plt.subplots(figsize=(7.5, 7.5))

        self._draw_field()
        self._draw_walls()

        self.comm_links = LineCollection([], colors="#00bcd4", alpha=0.45, linewidths=1.0, zorder=2)
        self.ax.add_collection(self.comm_links)

        # Hollow green rings mark every corner the swarm was spawned from,
        # so the multi-corner layout is visible even after agents move away.
        for i, cell in enumerate(sim.start_cells):
            self.ax.scatter(
                [cell[0]], [cell[1]],
                s=200, facecolors="none", edgecolors="#00e676",
                linewidths=2.0, zorder=3,
                label="start corner" if i == 0 else None,
            )

        self.healthy = self.ax.scatter([], [], s=90, c="#1f77b4", edgecolors="k", zorder=5, label="agent")
        self.faulty = self.ax.scatter([], [], s=110, c="#d62728", marker="X", edgecolors="k", zorder=6, label="faulty agent")
        self.beliefs = self.ax.scatter([], [], s=40, c="k", marker="v", zorder=4, label="believed best")
        self.ax.scatter(
            [sim.field.source[0]], [sim.field.source[1]],
            s=280, c="yellow", marker="*", edgecolors="k", zorder=7, label="true source",
        )

        self.hud = self.ax.text(
            0.02, 0.98, "", transform=self.ax.transAxes, fontsize=10, family="monospace",
            va="top", bbox=dict(boxstyle="round", facecolor="white", alpha=0.85),
        )

        self.ax.set_xlim(-0.5, sim.grid.width - 0.5)
        self.ax.set_ylim(-0.5, sim.grid.height - 0.5)
        self.ax.set_aspect("equal")
        self.ax.legend(loc="lower right", fontsize=8, framealpha=0.9)
        self.ax.set_title(
            f"mode {sim.communication_mode}: {COMM_MODE_DESCRIPTIONS[sim.communication_mode]}\n"
            f"failure: {sim.failure.label()}   |   starts: {sim.start_layout if sim.start_layout == 'perimeter' else ', '.join(sim.start_corners)}",
            fontsize=10,
        )

    def _draw_field(self) -> None:
        """Heatmap of the noiseless field. Agents never see this, the viewer does."""
        values = np.full((self.sim.grid.height, self.sim.grid.width), np.nan)
        for (x, y) in self.sim.grid.free_cells:
            values[y, x] = self.sim.field.value_at_deterministic((x, y))
        image = self.ax.imshow(
            values, origin="lower", cmap="inferno", zorder=0,
            extent=(-0.5, self.sim.grid.width - 0.5, -0.5, self.sim.grid.height - 0.5),
        )
        self.fig.colorbar(image, ax=self.ax, shrink=0.75, label="field value")

    def _draw_walls(self) -> None:
        walls = list(self.sim.grid.walls)
        if walls:
            self.ax.scatter(
                [w[0] for w in walls], [w[1] for w in walls],
                s=28, c="#222222", marker="s", zorder=1,
            )

    def _comm_segments(self) -> list:
        """The links that actually carried a message this tick."""
        if self.sim.communication_mode == "none":
            return []
        live = [a for a in self.sim.agents if a.active]
        segments = []
        for i, a in enumerate(live):
            for b in live[i + 1:]:
                if self.sim.communication_mode == "A":
                    segments.append((a.position, b.position))
                elif self.sim._can_hear(a, b):
                    segments.append((a.position, b.position))
        return segments

    def update(self, _frame: int):
        record = self.sim.run_tick()

        faulty_ids = self.sim.failure.faulty_ids
        healthy = [a.position for a in self.sim.agents if a.agent_id not in faulty_ids]
        faulty = [a.position for a in self.sim.agents if a.agent_id in faulty_ids]
        self.healthy.set_offsets(healthy or np.empty((0, 2)))
        self.faulty.set_offsets(faulty or np.empty((0, 2)))
        self.beliefs.set_offsets([a.believed_best_position for a in self.sim.agents])
        self.comm_links.set_segments(self._comm_segments())

        self.hud.set_text(
            f"tick        {record.tick}\n"
            f"arrived     {record.n_arrived}/{record.n_active} active\n"
            f"mean dist   {record.mean_distance:.1f}\n"
            f"belief err  {record.belief_error}\n"
            f"messages    {record.n_messages}\n"
            f"explored    {record.cells_explored}"
        )
        return self.healthy, self.faulty, self.beliefs, self.comm_links, self.hud

    def run(self, max_ticks: int = 400, interval: int = 60, save: str | None = None) -> None:
        """Animate the run. With *save*, write a GIF instead of opening a window."""
        self._anim = FuncAnimation(
            self.fig, self.update, frames=max_ticks, interval=interval, blit=False, repeat=False
        )
        plt.tight_layout()
        if save:
            self._anim.save(save, writer=PillowWriter(fps=max(1, 1000 // interval)), dpi=70)
            plt.close(self.fig)
        else:
            plt.show()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--comm", default="C", choices=COMM_MODES)
    p.add_argument("--failure", default="none", choices=FAILURE_MODES)
    p.add_argument("--grid", type=int, default=40)
    p.add_argument("--agents", type=int, default=12)
    p.add_argument("--comm-radius", type=float, default=8.0)
    p.add_argument(
        "--start-layout",
        default="perimeter",
        choices=START_LAYOUTS,
        help="perimeter: agents deploy from corners and edge midpoints; cluster: scatter around --corners",
    )
    p.add_argument(
        "--corners",
        default="bottom-right",
        help=(
            "start corner(s), comma-separated: top-left, top-right, "
            "bottom-left, bottom-right. e.g. 'top-left,bottom-right' "
            "or 'top-left,top-right,bottom-left,bottom-right'"
        ),
    )
    p.add_argument("--n-faulty", type=int, default=1)
    p.add_argument("--onset", type=int, default=0)
    p.add_argument("--inflation", type=float, default=1.5, help="byzantine reading multiplier")
    p.add_argument("--bias", type=float, default=30.0, help="biased sensor offset")
    p.add_argument("--delay", type=int, default=5, help="stale delivery delay in ticks")
    p.add_argument("--loss-prob", type=float, default=0.5, help="lossy drop probability")
    p.add_argument("--ticks", type=int, default=400)
    p.add_argument("--interval", type=int, default=60, help="milliseconds per frame")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--save", help="write a GIF here instead of opening a window")
    args = p.parse_args(argv)

    if args.save:
        matplotlib.use("Agg")

    corners = [c.strip() for c in args.corners.split(",") if c.strip()]

    sim = Simulation(
        grid_width=args.grid,
        grid_height=args.grid,
        num_agents=args.agents,
        communication_mode=args.comm,
        comm_radius=args.comm_radius,
        start_layout=args.start_layout,
        start_corners=corners,
        failure=FailureModel(
            mode=args.failure,
            n_faulty=args.n_faulty,
            onset_tick=args.onset,
            inflation=args.inflation,
            bias=args.bias,
            delay=args.delay,
            loss_prob=args.loss_prob,
            seed=args.seed,
        ),
        seed=args.seed,
    )
    SwarmVisualizer(sim).run(max_ticks=args.ticks, interval=args.interval, save=args.save)
    if args.save:
        print(f"wrote {args.save}")
    return 0


if __name__ == "__main__":
    sys.exit(main())