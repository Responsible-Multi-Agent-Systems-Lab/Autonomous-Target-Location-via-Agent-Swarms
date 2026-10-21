"""Live animation of a swarm search, driven by the real simulation loop.

The animation is a view onto a ``Simulation``; it calls ``run_tick`` and renders
whatever state that produced. It must never advance agents itself, or the picture
stops being evidence about the thing under study.

    python -m swarm.visualize --comm C --failure byzantine --n-faulty 2 --seed 3
"""

from __future__ import annotations

import argparse
import math
import random
import sys
from collections import deque

import numpy as np
import matplotlib
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.collections import LineCollection
from matplotlib.colors import LinearSegmentedColormap, to_rgba
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Rectangle
from matplotlib.ticker import MaxNLocator
from matplotlib.widgets import Button, RadioButtons

from swarm.failures import MODES as FAILURE_MODES, FailureModel
from swarm.simulation import COMM_MODE_DESCRIPTIONS, COMM_MODES, Simulation, boundary_start_positions

PAGE = "#0d0d0d"
SURFACE = "#1a1a19"
INK = "#ffffff"
INK_2 = "#c3c2b7"
MUTED = "#898781"
GRID = "#2c2c2a"
BASELINE = "#383835"
WALL = "#4a4945"
FAULTY = "#e66767"
GOOD = "#0ca30c"
FOUND = "#fab219"
SOURCE = "#fab219"
AGENT = "#3987e5"
FIELD_CMAP = LinearSegmentedColormap.from_list("field", [SURFACE, "#4a2414", "#eb6834"])
TRAIL = 18
SUBFRAMES = 4
HOLD_FRAMES = 25
FAULT_DESCRIPTIONS = {
    "none": "no fault",
    "silent": "faulty agents crash",
    "byzantine": "faulty agents inflate their claims",
    "stale": "every message arrives late",
    "lossy": "messages are randomly dropped",
    "biased": "faulty agents' sensors read too high",
}


class SwarmVisualizer:
    """Renders one ``Simulation`` as it runs."""

    def __init__(self, make_sim, max_ticks: int, interval: int = 80, interactive: bool = True):
        self.make_sim = make_sim
        self.max_ticks = max_ticks
        self.interval = interval
        self.interactive = interactive
        self.source = None
        self.start_cells = None
        self.comm = None
        self.fault = None
        self.dragging = False
        plt.rcParams.update({
            "font.family": "DejaVu Sans", "font.size": 10, "text.color": INK,
            "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
        })
        self.fig = plt.figure(figsize=(15, 8.6), facecolor=PAGE)
        self._new_sim()

        grid = self.fig.add_gridspec(
            4, 2, width_ratios=[1.35, 1], height_ratios=[0.9, 1.25, 1, 1],
            left=0.03, right=0.97, top=0.92, bottom=0.07, wspace=0.12, hspace=0.55,
        )
        self.ax = self.fig.add_subplot(grid[:, 0])
        self.ax_status = self.fig.add_subplot(grid[0:2, 1])
        self.ax_arrived = self.fig.add_subplot(grid[2, 1])
        self.ax_dist = self.fig.add_subplot(grid[3, 1])

        self._draw_header()
        self._draw_map()
        self._draw_status_panel()
        self._draw_charts()
        self.artists = [
            self.comm_links, self.trail_lines, self.agents, self.faulty, self.guess,
            self.banner, self.banner_sub, *self.values, self.arrived_line, self.dist_line,
        ]
        self._render_tick(None)
        self._render_motion(1.0)
        if interactive:
            self.fig.canvas.mpl_connect("button_press_event", self._on_press)
            self.fig.canvas.mpl_connect("motion_notify_event", self._on_drag)
            self.fig.canvas.mpl_connect("button_release_event", self._on_release)
            self.fig.canvas.mpl_connect("close_event", lambda _event: self._anim.event_source.stop())

    # -- state ---------------------------------------------------------
    def _new_sim(self) -> None:
        sim = self.sim = self.make_sim(self.source, self.start_cells, self.comm, self.fault)
        self.need = math.ceil(sim.convergence_fraction * len(sim.agents))
        self.found_tick: int | None = None
        self.faulty_ids = sim.failure.faulty_ids
        self.trails = [deque([a.position], maxlen=TRAIL) for a in sim.agents]
        self.prev = [a.position for a in sim.agents]
        self.links: list[tuple[int, int]] = []
        self.subframe = 0
        self.ticks: list[int] = []
        self.arrived: list[int] = []
        self.mean_dist: list[float] = []

    def _running(self) -> bool:
        return self.sim.convergence_tick is None and self.sim.tick_count < self.max_ticks

    def _restart(self, _event) -> None:
        # Same seed, same map: only the agents and the time series need resetting,
        # so the static layers stay drawn and the one animation keeps running.
        self._new_sim()
        for line in (self.arrived_line, self.dist_line):
            line.set_data([], [])
        self._render_tick(None)
        self._render_motion(1.0)

    def _new_starts(self, _event) -> None:
        # Fresh edge cells on the same map and source, so restarts show how much
        # the outcome depends on where the agents happened to begin.
        self.source = self.sim.field.source
        self.start_cells = boundary_start_positions(self.sim.grid, len(self.sim.agents), random.Random())
        self._restart(None)
        self.start_markers.set_offsets(self.sim.start_cells)
        self.ax_dist.set_ylim(0, self._mean_distance() * 1.1)
        self._anim._blit_cache.clear()
        self.fig.canvas.draw()

    def _change_condition(self, comm=None, fault=None) -> None:
        # Same map, source and starts, so switching mode or fault compares like with like.
        self.source = self.sim.field.source
        self.start_cells = self.sim.start_cells
        self.comm = comm or self.sim.communication_mode
        self.fault = fault or self.sim.failure.mode
        self._restart(None)
        self.subtitle.set_text(self._subtitle())
        self._anim._blit_cache.clear()
        self.fig.canvas.draw()

    def _subtitle(self) -> str:
        mode, fault = self.sim.communication_mode, self.sim.failure.mode
        return (f"seed {self.sim.seed}   ·   mode {mode}: {COMM_MODE_DESCRIPTIONS[mode]}"
                f"   ·   fault: {FAULT_DESCRIPTIONS[fault]}   ·   drag the star to move the source")

    # -- fault dropdown -------------------------------------------------
    def _style_button(self, button: Button) -> None:
        button.label.set_color(INK)
        button.label.set_fontsize(10.5)
        for spine in button.ax.spines.values():
            spine.set_color(BASELINE)

    def _draw_fault_menu(self) -> None:
        x, y, w, h = 0.715, 0.935, 0.14, 0.045
        self.fault_button = Button(self.fig.add_axes((x, y, w, h)), "", color=GRID, hovercolor=BASELINE)
        self._style_button(self.fault_button)
        self.fault_button.on_clicked(lambda _e: self._toggle_fault_menu())
        self.fault_options = []
        for i, mode in enumerate(FAILURE_MODES):
            option = Button(self.fig.add_axes((x, y - (i + 1) * h, w, h)), mode, color=SURFACE, hovercolor=BASELINE)
            self._style_button(option)
            option.ax.set_zorder(20)
            option.ax.set_visible(False)
            option.on_clicked(lambda _e, m=mode: self._pick_fault(m))
            self.fault_options.append(option)
        self._label_fault_button()

    def _label_fault_button(self) -> None:
        self.fault_button.label.set_text(f"Fault: {self.sim.failure.mode}  ▾")

    def _toggle_fault_menu(self) -> None:
        opening = not self.fault_options[0].ax.get_visible()
        # The open list covers animated panels, so freeze the run while it is shown.
        if opening:
            self._anim.pause()
        for option in self.fault_options:
            option.ax.set_visible(opening)
            option.color = BASELINE if option.label.get_text() == self.sim.failure.mode else SURFACE
            option.ax.set_facecolor(option.color)
        if not opening:
            self._anim._blit_cache.clear()
            self._anim.resume()
        self.fig.canvas.draw()

    def _pick_fault(self, mode: str) -> None:
        for option in self.fault_options:
            option.ax.set_visible(False)
        self._change_condition(fault=mode)
        self._label_fault_button()
        self._anim._blit_cache.clear()
        self._anim.resume()
        self.fig.canvas.draw()

    # -- dragging the source ------------------------------------------
    def _cell_under(self, event):
        return min(self.sim.grid.free_cells, key=lambda c: (c[0] - event.xdata) ** 2 + (c[1] - event.ydata) ** 2)

    def _move_source_marker(self, cell) -> None:
        self.source_star.set_offsets([cell])
        self.source_ring.center = cell
        self.source_label.xy = cell

    def _on_press(self, event) -> None:
        if event.inaxes is not self.ax or event.button != 1:
            return
        sx, sy = self.sim.field.source
        if (event.xdata - sx) ** 2 + (event.ydata - sy) ** 2 > 2.5 ** 2:
            return
        self.dragging = True
        self._anim.pause()

    def _on_drag(self, event) -> None:
        if self.dragging and event.inaxes is self.ax:
            self._move_source_marker(self._cell_under(event))
            self.fig.canvas.draw_idle()

    def _on_release(self, event) -> None:
        if not self.dragging:
            return
        self.dragging = False
        if event.inaxes is self.ax:
            self.source = self._cell_under(event)
        self._restart(None)
        self._move_source_marker(self.sim.field.source)
        self.field_image.set_data(self._field_values())
        self.ax_dist.set_ylim(0, self._mean_distance() * 1.1)
        # The heatmap and the star are part of the cached blit background, and
        # that cache is only refreshed when the view changes, which a drag does not do.
        self._anim._blit_cache.clear()
        self._anim.resume()
        self.fig.canvas.draw()

    # -- static layers -------------------------------------------------
    def _draw_header(self) -> None:
        self.fig.text(0.03, 0.95, "Swarm search for a hidden source", fontsize=17, weight="bold")
        self.subtitle = self.fig.text(0.03, 0.925, self._subtitle(), fontsize=9.5, color=MUTED)
        if self.interactive:
            self.fig.text(0.42, 0.957, "Comm mode", va="center", fontsize=10.5, color=INK_2)
            n = len(COMM_MODES)
            self.comm_radio = RadioButtons(
                self.fig.add_axes((0.495, 0.935, 0.2, 0.045), facecolor=PAGE),
                COMM_MODES, active=COMM_MODES.index(self.sim.communication_mode), activecolor=AGENT,
                layout="horizontal", label_props={"color": [INK] * n, "fontsize": [10.5] * n},
                radio_props={"edgecolor": [INK_2] * n, "s": [90] * n},
            )
            for spine in self.comm_radio.ax.spines.values():
                spine.set_visible(False)
            self.comm_radio.on_clicked(lambda label: self._change_condition(comm=label))
            self._draw_fault_menu()
            self.restart_button = Button(
                self.fig.add_axes((0.87, 0.935, 0.1, 0.045)), "Restart run", color=GRID, hovercolor=BASELINE
            )
            self._style_button(self.restart_button)
            self.restart_button.on_clicked(self._new_starts)

    def _draw_map(self) -> None:
        sim, ax = self.sim, self.ax
        extent = (-0.5, sim.grid.width - 0.5, sim.grid.height - 0.5, -0.5)
        self.field_image = ax.imshow(self._field_values(), origin="upper", cmap=FIELD_CMAP, extent=extent, zorder=0)
        walls = np.zeros((sim.grid.height, sim.grid.width, 4))
        for (x, y) in sim.grid.walls:
            walls[y, x] = to_rgba(WALL)
        ax.imshow(walls, origin="upper", extent=extent, zorder=1, interpolation="nearest")

        ax.set_xlim(-0.5, sim.grid.width - 0.5)
        ax.set_ylim(sim.grid.height - 0.5, -0.5)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_color(BASELINE)
        ax.set_facecolor(SURFACE)

        sx, sy = sim.field.source
        self.source_ring = Circle((sx, sy), sim.arrival_radius + 0.5, fill=False, ls="--", lw=1.4, ec=INK_2, zorder=3)
        ax.add_patch(self.source_ring)
        self.source_star = ax.scatter([sx], [sy], s=420, marker="*", c=SOURCE, edgecolors=SURFACE,
                                      linewidths=1.5, zorder=9)
        self.source_label = ax.annotate("source", (sx, sy), xytext=(0, 16), textcoords="offset points",
                                        ha="center", fontsize=9, color=INK, weight="bold", zorder=9)

        self.start_markers = ax.scatter(*zip(*sim.start_cells), s=150, marker="s", facecolors="none",
                                        edgecolors=AGENT, linewidths=1.6, zorder=3)

        self.comm_links = LineCollection([], colors=MUTED, alpha=0.5, linewidths=0.9, zorder=2)
        ax.add_collection(self.comm_links)
        self.trail_lines = LineCollection([], linewidths=1.8, zorder=4)
        ax.add_collection(self.trail_lines)
        self.agents = ax.scatter([], [], s=90, edgecolors=SURFACE, linewidths=1.6, zorder=6)
        self.faulty = ax.scatter([], [], s=150, marker="X", c=FAULTY, edgecolors=SURFACE, linewidths=1.2, zorder=7)
        self.guess = ax.scatter([], [], s=190, marker="D", facecolors="none", edgecolors=INK, linewidths=1.8, zorder=8)

        handles = [
            Line2D([], [], marker="o", ls="", ms=9, mfc=AGENT, mec=SURFACE, label="agent"),
            Line2D([], [], marker="s", ls="", ms=9, mfc="none", mec=AGENT, label="start cell"),
            Line2D([], [], marker="X", ls="", ms=10, mfc=FAULTY, mec=SURFACE, label="faulty agent"),
            Line2D([], [], marker="D", ls="", ms=9, mfc="none", mec=INK, label="swarm's best guess"),
            Line2D([], [], marker="*", ls="", ms=14, mfc=SOURCE, mec=SURFACE, label="true source"),
            Line2D([], [], color=INK_2, ls="--", label="arrival zone"),
            Line2D([], [], color=MUTED, label="message link"),
            Line2D([], [], marker="s", ls="", ms=9, mfc=WALL, mec=WALL, label="wall"),
        ]
        ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=5,
                  frameon=False, fontsize=9, handletextpad=0.4, columnspacing=1.2, labelcolor=INK_2)

    def _field_values(self) -> np.ndarray:
        sim = self.sim
        values = np.full((sim.grid.height, sim.grid.width), np.nan)
        for (x, y) in sim.grid.free_cells:
            values[y, x] = sim.field.value_at_deterministic((x, y))
        return values

    def _draw_status_panel(self) -> None:
        ax = self.ax_status
        ax.set_axis_off()
        ax.add_patch(Rectangle((0, 0), 1, 1, transform=ax.transAxes, fc=SURFACE, ec=BASELINE, lw=1))
        self.banner = ax.text(0.05, 0.86, "", transform=ax.transAxes, fontsize=16, weight="bold")
        self.banner_sub = ax.text(0.05, 0.75, "", transform=ax.transAxes, fontsize=10, color=INK_2)
        labels = ["Tick", "Agents at source", "Closest agent", "Best guess off by", "Messages this tick", "Map explored"]
        self.values = []
        for i, label in enumerate(labels):
            y = 0.6 - i * 0.1
            ax.text(0.05, y, label, transform=ax.transAxes, fontsize=10.5, color=INK_2)
            self.values.append(ax.text(0.95, y, "", transform=ax.transAxes, fontsize=10.5,
                                       ha="right", weight="bold", color=INK))

    def _draw_charts(self) -> None:
        for ax, title in (
            (self.ax_arrived, "Agents inside the arrival zone"),
            (self.ax_dist, "Mean distance to source"),
        ):
            ax.set_facecolor(SURFACE)
            ax.set_title(title, loc="left", fontsize=10.5, color=INK, pad=6)
            ax.grid(axis="y", color=GRID, lw=0.8)
            ax.tick_params(labelsize=8.5, length=0)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
            for side in ("left", "bottom"):
                ax.spines[side].set_color(BASELINE)
            ax.set_xlim(0, self.max_ticks)

        n = len(self.sim.agents)
        self.ax_arrived.set_ylim(0, n + 0.5)
        self.ax_arrived.yaxis.set_major_locator(MaxNLocator(integer=True))
        self.ax_arrived.axhline(self.need, color=GOOD, ls="--", lw=1.2)
        self.ax_arrived.text(self.max_ticks, self.need + 0.3, f"converged at {self.need}",
                             ha="right", va="bottom", fontsize=8.5, color=GOOD)
        (self.arrived_line,) = self.ax_arrived.plot([], [], color=INK, lw=2)

        self.ax_dist.set_ylim(0, self._mean_distance() * 1.1)
        self.ax_dist.set_xlabel("tick", fontsize=9)
        (self.dist_line,) = self.ax_dist.plot([], [], color=AGENT, lw=2)

    # -- per tick ------------------------------------------------------
    def _mean_distance(self) -> float:
        return sum(self.sim.field.distance_to_source(a.position) for a in self.sim.agents) / len(self.sim.agents)

    def _comm_pairs(self) -> list[tuple[int, int]]:
        sim = self.sim
        if sim.communication_mode == "none":
            return []
        live = [a for a in sim.agents if a.active]
        return [
            (a.agent_id, b.agent_id)
            for i, a in enumerate(live)
            for b in live[i + 1:]
            if sim.communication_mode == "A" or sim._can_hear(a, b)
        ]

    def _render_tick(self, record) -> None:
        sim = self.sim
        if record is not None:
            if self.found_tick is None and record.min_distance <= sim.arrival_radius:
                self.found_tick = record.tick
                finder = min(sim.agents, key=lambda a: sim.field.distance_to_source(a.position))
                self.found_by = finder.agent_id
            for trail, a in zip(self.trails, sim.agents):
                trail.append(a.position)
            self.links = self._comm_pairs()
            self.ticks.append(record.tick)
            self.arrived.append(record.n_arrived)
            self.arrived_line.set_data(self.ticks, self.arrived)
            self.mean_dist.append(self._mean_distance())
            self.dist_line.set_data(self.ticks, self.mean_dist)

        leader = max(sim.agents, key=lambda a: a.believed_best_reading)
        self.guess.set_offsets([leader.believed_best_position] if record else np.empty((0, 2)))

        if sim.convergence_tick is not None:
            self.banner.set_text(f"Converged at tick {sim.convergence_tick}")
            self.banner.set_color(GOOD)
            self.banner_sub.set_text(f"{record.n_arrived} of {record.n_active} active agents reached the source")
        elif self.found_tick is not None:
            self.banner.set_text("Source found, swarm gathering")
            self.banner.set_color(FOUND)
            self.banner_sub.set_text(f"first reached by agent {self.found_by} at tick {self.found_tick}")
        elif sim.tick_count >= self.max_ticks:
            self.banner.set_text("Out of time")
            self.banner.set_color(FAULTY)
            self.banner_sub.set_text(f"no agent reached the source in {self.max_ticks} ticks")
        else:
            self.banner.set_text("Searching")
            self.banner.set_color(INK)
            self.banner_sub.set_text("no agent has reached the source yet")

        total = len(sim.grid.free_cells)
        if record is None:
            texts = [f"0 / {self.max_ticks}", f"0 / {len(sim.agents)}   (need {self.need})", "-", "-", "-", "-"]
        else:
            texts = [
                f"{record.tick} / {self.max_ticks}",
                f"{record.n_arrived} / {record.n_active}   (need {self.need})",
                f"{record.min_distance} steps",
                f"{record.belief_error} steps",
                f"{record.n_messages}",
                f"{100 * record.cells_explored / total:.0f}%",
            ]
        for artist, text in zip(self.values, texts):
            artist.set_text(text)

    def _render_motion(self, frac: float) -> None:
        # Agents move one whole cell per tick. Drawing them part-way between the
        # previous and the current cell is presentation only: the simulation has
        # already decided both endpoints before any in-between frame is drawn.
        sim = self.sim
        pos = [
            (p[0] + (a.position[0] - p[0]) * frac, p[1] + (a.position[1] - p[1]) * frac)
            for p, a in zip(self.prev, sim.agents)
        ]
        healthy = [i for i, a in enumerate(sim.agents) if a.agent_id not in self.faulty_ids]
        self.agents.set_offsets([pos[i] for i in healthy] or np.empty((0, 2)))
        self.agents.set_facecolors([AGENT] * len(healthy) or "none")
        faulty = [pos[i] for i, a in enumerate(sim.agents) if a.agent_id in self.faulty_ids]
        self.faulty.set_offsets(faulty or np.empty((0, 2)))
        self.comm_links.set_segments([(pos[i], pos[j]) for i, j in self.links])

        segments, colors = [], []
        for i, (trail, a) in enumerate(zip(self.trails, sim.agents)):
            pts = list(trail)[:-1] + [pos[i]]
            color = FAULTY if a.agent_id in self.faulty_ids else AGENT
            for k in range(1, len(pts)):
                segments.append((pts[k - 1], pts[k]))
                colors.append(to_rgba(color, 0.65 * k / len(pts)))
        self.trail_lines.set_segments(segments)
        self.trail_lines.set_colors(colors or "none")

    def update(self, _frame):
        if self.subframe == 0:
            if not self._running():
                return self.artists
            self.prev = [a.position for a in self.sim.agents]
            self._render_tick(self.sim.run_tick())
        self.subframe = (self.subframe + 1) % SUBFRAMES
        self._render_motion(1.0 if self.subframe == 0 else self.subframe / SUBFRAMES)
        return self.artists

    def _frames(self):
        if self.interactive:
            while True:
                yield None
        while self._running() or self.subframe:
            yield None
        for _ in range(HOLD_FRAMES):
            yield None

    def run(self, save: str | None = None) -> None:
        """Animate the run. With *save*, write a GIF instead of opening a window."""
        self._anim = FuncAnimation(
            self.fig, self.update, frames=self._frames, interval=max(1, self.interval // SUBFRAMES),
            blit=not save, cache_frame_data=False, save_count=(self.max_ticks + HOLD_FRAMES) * SUBFRAMES,
        )
        if save:
            self._anim.save(save, writer=PillowWriter(fps=max(1, 1000 * SUBFRAMES // self.interval)), dpi=70,
                            savefig_kwargs={"facecolor": PAGE})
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
    p.add_argument("--n-faulty", type=int, default=1)
    p.add_argument("--onset", type=int, default=0)
    p.add_argument("--inflation", type=float, default=1.5, help="byzantine reading multiplier")
    p.add_argument("--bias", type=float, default=30.0, help="biased sensor offset")
    p.add_argument("--delay", type=int, default=5, help="stale delivery delay in ticks")
    p.add_argument("--loss-prob", type=float, default=0.5, help="lossy drop probability")
    p.add_argument("--ticks", type=int, default=400)
    p.add_argument("--interval", type=int, default=80, help="milliseconds per tick")
    p.add_argument("--seed", type=int, help="fixes walls, source and start cells; random if omitted")
    p.add_argument("--save", help="write a GIF here instead of opening a window")
    args = p.parse_args(argv)

    if args.save:
        matplotlib.use("Agg")
    if args.seed is None:
        args.seed = random.randrange(10_000)
    print(f"seed {args.seed}")

    def make_sim(source=None, start_cells=None, comm=None, fault=None) -> Simulation:
        return Simulation(
            grid_width=args.grid,
            grid_height=args.grid,
            num_agents=args.agents,
            communication_mode=comm or args.comm,
            comm_radius=args.comm_radius,
            failure=FailureModel(
                mode=fault or args.failure,
                n_faulty=args.n_faulty,
                onset_tick=args.onset,
                inflation=args.inflation,
                bias=args.bias,
                delay=args.delay,
                loss_prob=args.loss_prob,
                seed=args.seed,
            ),
            seed=args.seed,
            source=source,
            start_cells=start_cells,
        )

    SwarmVisualizer(make_sim, args.ticks, args.interval, interactive=not args.save).run(save=args.save)
    if args.save:
        print(f"wrote {args.save}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
