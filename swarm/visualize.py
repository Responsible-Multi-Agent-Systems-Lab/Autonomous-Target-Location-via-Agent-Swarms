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
from matplotlib.widgets import Button, RadioButtons, Slider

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

FAULTS = {
    "none": ("No fault", "-", "Control run. Nothing is broken."),
    "silent": ("Crash", "all stages",
               "Faulty agents die at onset: they stop sensing, moving and sending."),
    "byzantine": ("Liar", "communicate",
                  "Faulty agents multiply the reading they broadcast, so peers chase a fake peak."),
    "stale": ("Delayed messages", "communicate",
              "Every message reaches its listener late, so agents act on old news."),
    "lossy": ("Dropped messages", "communicate",
              "Every message is lost with some probability. The sender still pays for it."),
    "biased": ("Bad sensor", "sense",
               "Faulty agents read their own cells too high, so cold cells look hot to them."),
}
FAULT_COLORS = {"silent": MUTED, "byzantine": FAULTY, "biased": "#b57cf0", "stale": FAULTY, "lossy": FAULTY}
# One slider drives whichever parameter makes the current fault worse.
SEVERITY = {
    "byzantine": ("inflation", 1.0, 5.0, "claims x{:.1f}"),
    "biased": ("bias", 0.0, 100.0, "+{:.0f} per reading"),
    "stale": ("delay", 0, 30, "{:.0f} ticks late"),
    "lossy": ("loss_prob", 0.0, 1.0, "{:.0%} dropped"),
}
COMM_LABELS = {
    "none": "none: silent swarm",
    "A": "A: blackboard, all hear all",
    "B": "B: local, own readings",
    "C": "C: gossip, relayed beliefs",
}
SPAWN_LABELS = ("random edge", "click map to place")


def cluster_start_cells(grid, centre, n: int) -> list:
    """The *n* free cells closest to *centre* by walking distance."""
    dist = grid.bfs_distances(centre)
    return sorted(dist, key=lambda c: (dist[c], c))[:n]


class SwarmVisualizer:
    """Renders one ``Simulation`` as it runs, with a panel that rebuilds it."""

    def __init__(self, params: dict, max_ticks: int, interval: int = 80, interactive: bool = True):
        self.p = params
        self.max_ticks = max_ticks
        self.interval = interval
        self.interactive = interactive
        self.source = None
        self.start_cells = None
        self.spawn_centre = None
        self.dragging = False
        plt.rcParams.update({
            "font.family": "DejaVu Sans", "font.size": 10, "text.color": INK,
            "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
        })
        self.fig = plt.figure(figsize=(17, 9) if interactive else (15, 8.6), facecolor=PAGE)
        self._new_sim()

        grid = self.fig.add_gridspec(
            4, 2, width_ratios=[1.35, 1], height_ratios=[0.9, 1.25, 1, 1],
            left=0.235 if interactive else 0.03, right=0.98, top=0.9, bottom=0.07, wspace=0.12, hspace=0.55,
        )
        self.ax = self.fig.add_subplot(grid[:, 0])
        self.ax_status = self.fig.add_subplot(grid[0:2, 1])
        self.ax_arrived = self.fig.add_subplot(grid[2, 1])
        self.ax_dist = self.fig.add_subplot(grid[3, 1])

        self._draw_header()
        self._draw_map()
        self._draw_status_panel()
        self._draw_charts()
        if interactive:
            self._draw_panel()
            self._draw_fault_info()
        self.artists = [
            self.comm_links, self.trail_lines, self.agents, self.guess,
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
    def _make_sim(self) -> Simulation:
        p = self.p
        return Simulation(
            grid_width=p["grid"],
            grid_height=p["grid"],
            num_agents=p["agents"],
            communication_mode=p["comm"],
            comm_radius=p["comm_radius"],
            move_cost=p["move_cost"],
            message_cost=p["message_cost"],
            failure=FailureModel(
                mode=p["failure"],
                n_faulty=p["n_faulty"],
                onset_tick=p["onset"],
                inflation=p["inflation"],
                bias=p["bias"],
                delay=p["delay"],
                loss_prob=p["loss_prob"],
                seed=p["seed"],
            ),
            seed=p["seed"],
            source=self.source,
            start_cells=self.start_cells,
        )

    def _new_sim(self) -> None:
        sim = self.sim = self._make_sim()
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

    def _rebuild(self, new_starts: bool = False, source=None) -> None:
        # Same seed, same map. The source stays where it is unless dragged, so a
        # change on the panel compares like with like.
        self.source = source or self.sim.field.source
        n = self.p["agents"]
        if self.spawn_centre is not None:
            self.start_cells = cluster_start_cells(self.sim.grid, self.spawn_centre, n)
        elif new_starts or self.start_cells is None or len(self.start_cells) != n:
            self.start_cells = boundary_start_positions(self.sim.grid, n, random.Random())
        self._new_sim()
        for line in (self.arrived_line, self.dist_line):
            line.set_data([], [])
        self.start_markers.set_offsets(self.sim.start_cells)
        self._move_source_marker(self.sim.field.source)
        self.field_image.set_data(self._field_values())
        self.ax_arrived.set_ylim(0, n + 0.5)
        self.need_line.set_ydata([self.need, self.need])
        self.need_text.set_y(self.need + 0.3)
        self.need_text.set_text(f"converged at {self.need}")
        self.ax_dist.set_ylim(0, self._mean_distance() * 1.1)
        self.subtitle.set_text(self._subtitle())
        self._draw_legend()
        self._render_tick(None)
        self._render_motion(1.0)
        # Static layers are part of the cached blit background, which is only
        # refreshed when the view changes, and a panel edit does not change it.
        self._anim._blit_cache.clear()
        self.fig.canvas.draw()

    def _set(self, key, value) -> None:
        if self.p[key] != value:
            self.p[key] = value
            self._rebuild()

    def _subtitle(self) -> str:
        mode, fault = self.p["comm"], self.p["failure"]
        return (f"seed {self.p['seed']}   ·   mode {mode}: {COMM_MODE_DESCRIPTIONS[mode]}"
                f"   ·   fault: {FAULTS[fault][0]}   ·   drag the star to move the source")

    # -- control panel -------------------------------------------------
    def _style_button(self, button: Button) -> None:
        button.label.set_color(INK)
        button.label.set_fontsize(10.5)
        for spine in button.ax.spines.values():
            spine.set_color(BASELINE)

    def _radio(self, rect, labels, active) -> RadioButtons:
        n = len(labels)
        radio = RadioButtons(
            self.fig.add_axes(rect, facecolor=SURFACE), labels, active=active, activecolor=AGENT,
            label_props={"color": [INK] * n, "fontsize": [9.5] * n},
            radio_props={"edgecolor": [INK_2] * n, "s": [55] * n},
        )
        for spine in radio.ax.spines.values():
            spine.set_visible(False)
        return radio

    def _slider(self, y, label, lo, hi, init, step, fmt, on_change):
        self.fig.text(0.022, y, label, fontsize=9.5, color=INK_2)
        value = self.fig.text(0.198, y, "", fontsize=9.5, color=INK, ha="right", weight="bold")
        slider = Slider(self.fig.add_axes((0.022, y - 0.028, 0.176, 0.018), facecolor=GRID), "", lo, hi,
                        valinit=init, valstep=step, color=AGENT, track_color=GRID,
                        handle_style={"facecolor": INK, "edgecolor": AGENT, "size": 9})
        slider.valtext.set_visible(False)
        slider.vline.set_visible(False)

        def changed(v):
            value.set_text(fmt.format(v))
            on_change(v)

        value.set_text(fmt.format(init))
        slider.on_changed(changed)
        return slider, value

    def _draw_panel(self) -> None:
        fig = self.fig
        fig.patches.append(Rectangle((0.01, 0.03), 0.198, 0.94, transform=fig.transFigure,
                                     fc=SURFACE, ec=BASELINE, lw=1, zorder=-1))
        fig.text(0.022, 0.945, "Controls", fontsize=13, weight="bold")

        fig.text(0.022, 0.912, "Communication", fontsize=10.5, color=INK_2, weight="bold")
        comm_labels = [COMM_LABELS[m] for m in COMM_MODES]
        self.comm_radio = self._radio((0.015, 0.8, 0.19, 0.105), comm_labels, COMM_MODES.index(self.p["comm"]))
        self.comm_radio.on_clicked(lambda label: self._set("comm", COMM_MODES[comm_labels.index(label)]))

        fig.text(0.022, 0.775, "Fault", fontsize=10.5, color=INK_2, weight="bold")
        self.info_button = Button(fig.add_axes((0.07, 0.768, 0.075, 0.026)), "what is this?",
                                  color=GRID, hovercolor=BASELINE)
        self._style_button(self.info_button)
        self.info_button.label.set_fontsize(8.5)
        self.info_button.on_clicked(lambda _e: self._toggle_fault_info())
        fault_labels = [f"{FAULTS[m][0]}  ({m})" for m in FAILURE_MODES]
        self.fault_radio = self._radio((0.015, 0.6, 0.19, 0.16), fault_labels, FAILURE_MODES.index(self.p["failure"]))
        self.fault_radio.on_clicked(lambda label: self._pick_fault(FAILURE_MODES[fault_labels.index(label)]))

        self.n_faulty_slider, _ = self._slider(
            0.57, "Faulty agents", 0, 20, self.p["n_faulty"], 1, "{:.0f}",
            lambda v: self._set("n_faulty", int(v)))
        self.severity_slider, self.severity_value = self._slider(
            0.515, "Fault severity", 0.0, 1.0, 0.0, 0.01, "", self._on_severity)
        self._sync_severity()
        self._slider(0.46, "Fault starts at tick", 0, 200, self.p["onset"], 5, "{:.0f}",
                     lambda v: self._set("onset", int(v)))
        self._slider(0.395, "Agents", 2, 40, self.p["agents"], 1, "{:.0f}",
                     lambda v: self._set("agents", int(v)))
        self._slider(0.34, "Comm radius", 1, 25, self.p["comm_radius"], 1, "{:.0f} cells",
                     lambda v: self._set("comm_radius", float(v)))
        self._slider(0.285, "Cost per message", 0, 2, self.p["message_cost"], 0.05, "{:.2f}",
                     lambda v: self._set("message_cost", float(v)))
        self._slider(0.23, "Cost per step", 0, 2, self.p["move_cost"], 0.1, "{:.1f}",
                     lambda v: self._set("move_cost", float(v)))

        fig.text(0.022, 0.18, "Spawn", fontsize=10.5, color=INK_2, weight="bold")
        self.spawn_radio = self._radio((0.015, 0.11, 0.19, 0.065), SPAWN_LABELS, 0)
        self.spawn_radio.on_clicked(self._pick_spawn)

        self.restart_button = Button(fig.add_axes((0.022, 0.045, 0.176, 0.045)), "Restart run",
                                     color=GRID, hovercolor=BASELINE)
        self._style_button(self.restart_button)
        self.restart_button.on_clicked(lambda _e: self._rebuild(new_starts=True))

    def _sync_severity(self) -> None:
        # Show the current fault's own parameter on the shared slider without
        # firing a rebuild for the value that is already in effect.
        fault = self.p["failure"]
        slider = self.severity_slider
        slider.eventson = False
        if fault in SEVERITY:
            key, lo, hi, fmt = SEVERITY[fault]
            slider.set_val((self.p[key] - lo) / (hi - lo))
            self.severity_value.set_text(fmt.format(self.p[key]))
        else:
            slider.set_val(0.0)
            self.severity_value.set_text("n/a")
        slider.eventson = True

    def _on_severity(self, s: float) -> None:
        fault = self.p["failure"]
        if fault not in SEVERITY:
            self.severity_value.set_text("n/a")
            return
        key, lo, hi, fmt = SEVERITY[fault]
        value = lo + s * (hi - lo)
        value = round(value) if key == "delay" else value
        self.severity_value.set_text(fmt.format(value))
        self._set(key, value)

    def _pick_fault(self, mode: str) -> None:
        self.p["failure"] = mode
        self._sync_severity()
        self._rebuild()

    def _pick_spawn(self, label: str) -> None:
        if label == SPAWN_LABELS[0]:
            self.spawn_centre = None
            self._rebuild(new_starts=True)
        else:
            self.spawn_hint.set_visible(True)
            self.fig.canvas.draw_idle()

    def _draw_fault_info(self) -> None:
        lines = ["What each fault breaks", ""]
        for mode in FAILURE_MODES[1:]:
            name, stage, what = FAULTS[mode]
            lines.append(f"{name}  ({mode})   ·   breaks: {stage}")
            lines.append(f"    {what}")
            if mode in SEVERITY:
                lines.append(f"    severity sets: {SEVERITY[mode][0]}")
            lines.append("")
        lines.append("Crash, Liar and Bad sensor hit the 'Faulty agents' count, coloured on the map.")
        lines.append("Delayed and Dropped messages hit every link, drawn red once the fault starts.")
        lines.append("")
        lines.append("click 'what is this?' again to close")
        self.fault_info = self.fig.text(
            0.24, 0.5, "\n".join(lines), fontsize=10, color=INK, va="center", zorder=50, visible=False,
            bbox={"boxstyle": "round,pad=1", "fc": SURFACE, "ec": INK_2, "lw": 1},
        )
        self.spawn_hint = self.fig.text(0.022, 0.098, "click an empty cell on the map", fontsize=8.5,
                                        color=MUTED, visible=False)

    def _toggle_fault_info(self) -> None:
        opening = not self.fault_info.get_visible()
        self.fault_info.set_visible(opening)
        # The box covers animated artists, so freeze the run while it is shown.
        if opening:
            self._anim.pause()
        else:
            self._anim._blit_cache.clear()
            self._anim.resume()
        self.fig.canvas.draw()

    # -- mouse on the map ----------------------------------------------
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
        if (event.xdata - sx) ** 2 + (event.ydata - sy) ** 2 <= 2.5 ** 2:
            self.dragging = True
            self._anim.pause()
        elif self.spawn_radio.value_selected == SPAWN_LABELS[1]:
            self.spawn_centre = self._cell_under(event)
            self._rebuild()

    def _on_drag(self, event) -> None:
        if self.dragging and event.inaxes is self.ax:
            self._move_source_marker(self._cell_under(event))
            self.fig.canvas.draw_idle()

    def _on_release(self, event) -> None:
        if not self.dragging:
            return
        self.dragging = False
        self._rebuild(source=self._cell_under(event) if event.inaxes is self.ax else None)
        self._anim.resume()

    # -- static layers -------------------------------------------------
    def _draw_header(self) -> None:
        x = 0.235 if self.interactive else 0.03
        self.fig.text(x, 0.95, "Swarm search for a hidden source", fontsize=17, weight="bold")
        self.subtitle = self.fig.text(x, 0.925, self._subtitle(), fontsize=9.5, color=MUTED)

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
        self.guess = ax.scatter([], [], s=190, marker="D", facecolors="none", edgecolors=INK, linewidths=1.8, zorder=8)

        self._draw_legend()

    def _draw_legend(self) -> None:
        fault = self.p["failure"]
        color = FAULT_COLORS.get(fault, FAULTY)
        if fault in ("stale", "lossy"):
            fault_handle = Line2D([], [], color=color, label="faulty link")
        else:
            fault_handle = Line2D([], [], marker="o", ls="", ms=11, mfc=color, mec=INK, label="faulty agent")
        handles = [
            Line2D([], [], marker="o", ls="", ms=9, mfc=AGENT, mec=SURFACE, label="agent"),
            Line2D([], [], marker="s", ls="", ms=9, mfc="none", mec=AGENT, label="start cell"),
            fault_handle,
            Line2D([], [], marker="D", ls="", ms=9, mfc="none", mec=INK, label="swarm's best guess"),
            Line2D([], [], marker="*", ls="", ms=14, mfc=SOURCE, mec=SURFACE, label="true source"),
            Line2D([], [], color=INK_2, ls="--", label="arrival zone"),
            Line2D([], [], color=MUTED, label="message link"),
            Line2D([], [], marker="s", ls="", ms=9, mfc=WALL, mec=WALL, label="wall"),
        ]
        self.ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=4,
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
        labels = ["Tick", "Agents at source", "Closest agent", "Best guess off by", "Messages this tick",
                  "Map explored", "Energy used", "Energy per agent"]
        self.values = []
        for i, label in enumerate(labels):
            y = 0.62 - i * 0.08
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
        self.need_line = self.ax_arrived.axhline(self.need, color=GOOD, ls="--", lw=1.2)
        self.need_text = self.ax_arrived.text(self.max_ticks, self.need + 0.3, f"converged at {self.need}",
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
            texts = [f"0 / {self.max_ticks}", f"0 / {len(sim.agents)}   (need {self.need})", "-", "-", "-", "-", "0", "0"]
        else:
            texts = [
                f"{record.tick} / {self.max_ticks}",
                f"{record.n_arrived} / {record.n_active}   (need {self.need})",
                f"{record.min_distance} steps",
                f"{record.belief_error} steps",
                f"{record.n_messages}",
                f"{100 * record.cells_explored / total:.0f}%",
                f"{record.energy_used:,.1f}",
                f"{record.energy_used / len(sim.agents):,.1f}",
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
        fault = sim.failure.mode
        live = fault != "none" and sim.tick_count >= sim.failure.onset_tick
        broken = [live and a.agent_id in self.faulty_ids for a in sim.agents]
        fault_color = FAULT_COLORS.get(fault, FAULTY)
        agent_colors = [fault_color if b else AGENT for b in broken]
        self.agents.set_offsets(pos)
        self.agents.set_facecolors(agent_colors)
        self.agents.set_edgecolors([INK if b else SURFACE for b in broken])
        self.agents.set_sizes([160 if b else 90 for b in broken])
        self.comm_links.set_segments([(pos[i], pos[j]) for i, j in self.links])
        self.comm_links.set_color(FAULTY if live and fault in ("stale", "lossy") else MUTED)

        segments, colors = [], []
        for i, (trail, a) in enumerate(zip(self.trails, sim.agents)):
            pts = list(trail)[:-1] + [pos[i]]
            color = agent_colors[i]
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
    p.add_argument("--move-cost", type=float, default=1.0, help="energy per step")
    p.add_argument("--message-cost", type=float, default=0.1, help="energy per message sent")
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

    params = {
        "grid": args.grid, "agents": args.agents, "comm": args.comm, "comm_radius": args.comm_radius,
        "failure": args.failure, "n_faulty": args.n_faulty, "onset": args.onset,
        "inflation": args.inflation, "bias": args.bias, "delay": args.delay, "loss_prob": args.loss_prob,
        "move_cost": args.move_cost, "message_cost": args.message_cost, "seed": args.seed,
    }
    SwarmVisualizer(params, args.ticks, args.interval, interactive=not args.save).run(save=args.save)
    if args.save:
        print(f"wrote {args.save}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
