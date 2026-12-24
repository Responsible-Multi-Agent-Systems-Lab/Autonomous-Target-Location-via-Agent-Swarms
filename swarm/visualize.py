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

from swarm.agent import SEARCH_MODES
from swarm.failures import MODES as FAILURE_MODES, FailureModel
from swarm.simulation import COMM_MODE_DESCRIPTIONS, COMM_MODES, Simulation, station_start_positions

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
WINDOW_CHROME = 165
TOOLBAR_HEIGHT = 50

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
    "byzantine": ("lie_fraction", 0.0, 1.0, "claims {:.1f} of peak"),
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
SPAWN_LABELS = ("stations", "click map to place")
COMPARE_OPTIONS = ("off", *COMM_MODES, "all")
MODE_COLORS = {"A": "#3987e5", "B": "#d95926", "C": "#199e70", "none": "#c98500"}
MODE_DASHES = {"A": "-", "B": "--", "C": "-.", "none": ":"}


def cluster_start_cells(grid, centre, n: int) -> list:
    """The *n* free cells closest to *centre* by walking distance."""
    dist = grid.bfs_distances(centre)
    return sorted(dist, key=lambda c: (dist[c], c))[:n]


class RunPane:
    """One simulation, its map and its lines on the shared charts."""

    def __init__(self, sim: Simulation, ax, max_ticks: int, small: bool):
        self.sim = sim
        self.ax = ax
        self.max_ticks = max_ticks
        self.scale = 0.45 if small else 1.0
        self.comm = sim.communication_mode
        self.need = math.ceil(sim.convergence_fraction * len(sim.agents))
        self.found_tick: int | None = None
        self.found_by: int | None = None
        self.record = None
        self.trails = [deque([a.position], maxlen=TRAIL) for a in sim.agents]
        self.prev = [a.position for a in sim.agents]
        self.links: list[tuple[int, int]] = []
        self.ticks: list[int] = []
        self.arrived: list[int] = []
        self.mean_dist: list[float] = []
        self.energy: list[float] = []
        self.values: list = []

    @property
    def running(self) -> bool:
        return self.sim.convergence_tick is None and self.sim.tick_count < self.max_ticks

    def mean_distance(self) -> float:
        return sum(self.sim.field.distance_to_source(a.position) for a in self.sim.agents) / len(self.sim.agents)

    # -- static layers -------------------------------------------------
    def draw_map(self, framed: bool) -> None:
        sim, ax, k = self.sim, self.ax, self.scale
        extent = (-0.5, sim.grid.width - 0.5, sim.grid.height - 0.5, -0.5)
        ax.imshow(self._field_values(), origin="upper", cmap=FIELD_CMAP, extent=extent, zorder=0)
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
            spine.set_color(MODE_COLORS[self.comm] if framed else BASELINE)
            spine.set_linewidth(2 if framed else 1)
        ax.set_facecolor(SURFACE)
        if framed:
            ax.set_title(COMM_LABELS[self.comm], fontsize=10, color=INK, pad=5)

        sx, sy = sim.field.source
        self.source_ring = Circle((sx, sy), sim.arrival_radius + 0.5, fill=False, ls="--", lw=1.4, ec=INK_2, zorder=3)
        ax.add_patch(self.source_ring)
        self.source_star = ax.scatter([sx], [sy], s=420 * k, marker="*", c=SOURCE, edgecolors=SURFACE,
                                      linewidths=1.5, zorder=9)
        self.source_label = ax.annotate("source", (sx, sy), xytext=(0, 16 * k + 4), textcoords="offset points",
                                        ha="center", fontsize=9, color=INK, weight="bold", zorder=9)
        ax.scatter(*zip(*sim.start_cells), s=150 * k, marker="s", facecolors="none",
                   edgecolors=AGENT, linewidths=1.6 * k, zorder=3)

        self.comm_links = LineCollection([], colors=MUTED, alpha=0.5, linewidths=0.9, zorder=2)
        ax.add_collection(self.comm_links)
        self.trail_lines = LineCollection([], linewidths=1.8 * k, zorder=4)
        ax.add_collection(self.trail_lines)
        self.agents = ax.scatter([], [], s=90 * k, edgecolors=SURFACE, linewidths=1.6 * k, zorder=6)
        self.guess = ax.scatter([], [], s=190 * k, marker="D", facecolors="none", edgecolors=INK,
                                linewidths=1.8 * k, zorder=8)

    def draw_lines(self, ax_arrived, ax_dist, ax_energy) -> None:
        style = {"color": MODE_COLORS[self.comm], "ls": MODE_DASHES[self.comm], "lw": 2}
        (self.arrived_line,) = ax_arrived.plot([], [], label=self.comm, **style)
        (self.dist_line,) = ax_dist.plot([], [], **style)
        (self.energy_line,) = ax_energy.plot([], [], **style)

    def _field_values(self) -> np.ndarray:
        sim = self.sim
        values = np.full((sim.grid.height, sim.grid.width), np.nan)
        for (x, y) in sim.grid.free_cells:
            values[y, x] = sim.field.value_at_deterministic((x, y))
        return values

    def move_source_marker(self, cell) -> None:
        self.source_star.set_offsets([cell])
        self.source_ring.center = cell
        self.source_label.xy = cell

    def map_artists(self) -> list:
        return [self.comm_links, self.trail_lines, self.agents, self.guess]

    def artists(self) -> list:
        return [*self.map_artists(), *self.values, self.arrived_line, self.dist_line, self.energy_line]

    # -- per tick ------------------------------------------------------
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

    def advance(self) -> None:
        self.prev = [a.position for a in self.sim.agents]
        if self.running:
            self.render_tick(self.sim.run_tick())

    def render_tick(self, record) -> None:
        sim = self.sim
        self.record = record
        if self.found_tick is None and record.min_distance <= sim.arrival_radius:
            self.found_tick = record.tick
            finder = min(sim.agents, key=lambda a: sim.field.distance_to_source(a.position))
            self.found_by = finder.agent_id
        for trail, a in zip(self.trails, sim.agents):
            trail.append(a.position)
        self.links = self._comm_pairs()
        self.ticks.append(record.tick)
        self.arrived.append(record.n_arrived)
        self.mean_dist.append(self.mean_distance())
        self.energy.append(record.energy_used)
        self.arrived_line.set_data(self.ticks, self.arrived)
        self.dist_line.set_data(self.ticks, self.mean_dist)
        self.energy_line.set_data(self.ticks, self.energy)
        leader = max(sim.agents, key=lambda a: a.believed_best_reading)
        self.guess.set_offsets([leader.believed_best_position])

    def outcome(self) -> str:
        if self.sim.convergence_tick is not None:
            return f"done @{self.sim.convergence_tick}"
        if self.found_tick is not None:
            return "found"
        return "timed out" if self.sim.tick_count >= self.max_ticks else "searching"

    def status_texts(self, compact: bool) -> list[str]:
        sim, record = self.sim, self.record
        need = "" if compact else f"   (need {self.need})"
        limit = "" if compact else f" / {self.max_ticks}"
        if record is None:
            texts = [f"0{limit}", f"0 / {len(sim.agents)}{need}", "-", "-", "-", "-", "0", "0"]
        else:
            total = len(sim.grid.free_cells)
            texts = [
                f"{record.tick}{limit}",
                f"{record.n_arrived} / {record.n_active}{need}",
                f"{record.min_distance} steps",
                f"{record.belief_error} steps",
                f"{record.n_messages}",
                f"{100 * record.cells_explored / total:.0f}%",
                f"{record.energy_used:,.0f}" if compact else f"{record.energy_used:,.1f}",
                f"{record.energy_used / len(sim.agents):,.1f}",
            ]
        return [self.outcome(), *texts] if compact else texts

    def render_motion(self, frac: float) -> None:
        # Agents move one whole cell per tick. Drawing them part-way between the
        # previous and the current cell is presentation only: the simulation has
        # already decided both endpoints before any in-between frame is drawn.
        sim, k = self.sim, self.scale
        pos = [
            (p[0] + (a.position[0] - p[0]) * frac, p[1] + (a.position[1] - p[1]) * frac)
            for p, a in zip(self.prev, sim.agents)
        ]
        fault = sim.failure.mode
        live = fault != "none" and sim.tick_count >= sim.failure.onset_tick
        broken = [live and a.agent_id in sim.failure.faulty_ids for a in sim.agents]
        fault_color = FAULT_COLORS.get(fault, FAULTY)
        agent_colors = [fault_color if b else AGENT for b in broken]
        self.agents.set_offsets(pos)
        self.agents.set_facecolors(agent_colors)
        self.agents.set_edgecolors([INK if b else SURFACE for b in broken])
        self.agents.set_sizes([(160 if b else 90) * k for b in broken])
        self.comm_links.set_segments([(pos[i], pos[j]) for i, j in self.links])
        self.comm_links.set_color(FAULTY if live and fault in ("stale", "lossy") else MUTED)

        segments, colors = [], []
        for i, trail in enumerate(self.trails):
            pts = list(trail)[:-1] + [pos[i]]
            for j in range(1, len(pts)):
                segments.append((pts[j - 1], pts[j]))
                colors.append(to_rgba(agent_colors[i], 0.65 * j / len(pts)))
        self.trail_lines.set_segments(segments)
        self.trail_lines.set_colors(colors or "none")


class SwarmVisualizer:
    """Renders one or more paired ``Simulation`` runs, with a panel that rebuilds them."""

    def __init__(self, params: dict, max_ticks: int, interval: int = 80, interactive: bool = True):
        self.p = params
        self.max_ticks = max_ticks
        self.interval = interval
        self.interactive = interactive
        self.source = None
        self.start_cells = None
        self.spawn_centre = None
        self.dragging = False
        self.paused = False
        self.step_frames = 0
        self.subframe = 0
        self.subframes = SUBFRAMES
        self.full_frame = True
        self.pending: dict = {}
        self.panes: list[RunPane] = []
        self.legend = None
        plt.rcParams.update({
            "font.family": "DejaVu Sans", "font.size": 10, "text.color": INK,
            "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
        })
        self.fig = plt.figure(figsize=(17, 9) if interactive else (15, 8.6), facecolor=PAGE)
        self._fit_to_screen()

        grid = self.fig.add_gridspec(
            4, 2, width_ratios=[1.35, 1], height_ratios=[2.5, 1, 1, 1],
            left=0.235 if interactive else 0.03, right=0.98, top=0.885, bottom=0.09, wspace=0.12, hspace=0.42,
        )
        self.map_area = grid[:, 0]
        self.ax_status = self.fig.add_subplot(grid[0, 1])
        self.ax_arrived = self.fig.add_subplot(grid[1, 1])
        self.ax_dist = self.fig.add_subplot(grid[2, 1])
        self.ax_energy = self.fig.add_subplot(grid[3, 1])

        self._draw_header()
        self._draw_runs()
        if interactive:
            self._draw_panel()
            self._draw_fault_info()
            self.fig.canvas.mpl_connect("button_press_event", self._on_press)
            self.fig.canvas.mpl_connect("motion_notify_event", self._on_drag)
            self.fig.canvas.mpl_connect("button_release_event", self._on_release)
            self.fig.canvas.mpl_connect("resize_event", lambda _event: setattr(self, "full_frame", True))
            self.fig.canvas.mpl_connect("close_event", lambda _event: self._anim.event_source.stop())

    def _fit_to_screen(self) -> None:
        # The layout is in inches, so a scaled desktop can push the bottom and right
        # of the panel off screen. Lowering dpi shrinks everything evenly. Tk applies
        # the desktop scale to the original dpi once the window opens, so that is the
        # value to lower.
        window = getattr(self.fig.canvas.manager, "window", None)
        if not hasattr(window, "winfo_screenwidth"):
            return
        desktop_scale = window.winfo_fpixels("1i") / 96
        width, height = self.fig.get_size_inches() * self.fig._original_dpi * desktop_scale
        fit = min(1.0, window.winfo_screenwidth() / width, (window.winfo_screenheight() - WINDOW_CHROME) / height)
        self.fig._original_dpi *= fit
        self.fig.set_dpi(self.fig._original_dpi)
        window.geometry(f"{int(width * fit)}x{int(height * fit) + TOOLBAR_HEIGHT}+0+0")

    # -- state ---------------------------------------------------------
    def _make_sim(self, comm: str) -> Simulation:
        p = self.p
        sim = Simulation(
            grid_width=p["grid"],
            grid_height=p["grid"],
            num_agents=p["agents"],
            communication_mode=comm,
            comm_radius=p["comm_radius"],
            move_cost=p["move_cost"],
            message_cost=p["message_cost"],
            failure=FailureModel(
                mode=p["failure"],
                n_faulty=p["n_faulty"],
                onset_tick=p["onset"],
                lie_fraction=p["lie_fraction"],
                bias=p["bias"],
                delay=p["delay"],
                loss_prob=p["loss_prob"],
                seed=p["seed"],
            ),
            seed=p["seed"],
            source=self.source,
            start_cells=self.start_cells,
        )
        sim.field._search_mode = p["search"]
        return sim

    def _comms(self) -> list[str]:
        comm, compare = self.p["comm"], self.p["compare"]
        if compare == "all":
            return list(COMM_MODES)
        return [comm] if compare in ("off", comm) else [comm, compare]

    def _draw_runs(self) -> None:
        # Panes are redrawn from scratch: rebuilds happen on a release or a click,
        # never per frame, so reusing artists would only add ways to go stale.
        for pane in self.panes:
            pane.ax.remove()
        if self.legend is not None:
            self.legend.remove()
        comms = self._comms()
        n = len(comms)
        sims = []
        # The first run fixes source and starts, so every pane faces the same problem.
        for comm in comms:
            sims.append(self._make_sim(comm))
            self.source = sims[0].field.source
            self.start_cells = sims[0].start_cells
        rows, cols = (1, 1) if n == 1 else (2, n // 2)
        cells = self.map_area.subgridspec(rows, cols, hspace=0.12, wspace=0.04)
        self.panes = []
        for i, sim in enumerate(sims):
            pane = RunPane(sim, self.fig.add_subplot(cells[i]), self.max_ticks, small=n > 1)
            pane.draw_map(framed=n > 1)
            self.panes.append(pane)
        self.subframe = 0
        self.step_frames = 0
        self.subtitle.set_text(self._subtitle())
        self._draw_legend()
        self._draw_status_panel()
        self._draw_charts()
        self._render_status()
        for pane in self.panes:
            pane.render_motion(1.0)

    def _artists(self) -> list:
        return [self.banner, self.banner_sub, *[a for pane in self.panes for a in pane.artists()]]

    def _redraw(self) -> None:
        # Static layers are part of the cached blit background, which is only
        # refreshed when the view changes, and a panel edit does not change it.
        self.full_frame = True
        if self.interactive:
            self._anim._blit_cache.clear()
            self.fig.canvas.draw()

    def _rebuild(self, new_starts: bool = False, source=None) -> None:
        # Same seed, same map. The source stays where it is unless dragged, so a
        # change on the panel compares like with like.
        self.source = source or self.source
        grid, n = self.panes[0].sim.grid, self.p["agents"]
        if self.spawn_centre is not None:
            self.start_cells = cluster_start_cells(grid, self.spawn_centre, n)
        elif new_starts or len(self.start_cells) != n:
            # Only an explicit restart draws fresh starts; a new agent count keeps the seed's.
            rng = random.Random() if new_starts else random.Random(self.p["seed"])
            self.start_cells = station_start_positions(grid, n, rng)
        self._draw_runs()
        # A draw before the first animation frame would bake these into the background.
        for artist in self._artists():
            artist.set_animated(True)
        self._redraw()

    def _set(self, key, value) -> None:
        if self.p[key] != value:
            self.p[key] = value
            self._rebuild()

    def _queue(self, key, value) -> None:
        # Sliders only record the value: a rebuild restarts the run, so doing it
        # per drag event would restart it dozens of times for one adjustment.
        self.pending[key] = value

    def _subtitle(self) -> str:
        mode, fault = self.p["comm"], self.p["failure"]
        modes = ", ".join(self._comms())
        what = f"mode {mode}: {COMM_MODE_DESCRIPTIONS[mode]}" if modes == mode else f"modes {modes}"
        return (f"seed {self.p['seed']}   ·   {what}   ·   fault: {FAULTS[fault][0]}"
                f"   ·   drag the star to move the source")

    # -- control panel -------------------------------------------------
    def _style_button(self, button: Button) -> None:
        button.label.set_color(INK)
        button.label.set_fontsize(10)
        for spine in button.ax.spines.values():
            spine.set_color(BASELINE)

    def _button(self, rect, label, on_click) -> Button:
        button = Button(self.fig.add_axes(rect), label, color=GRID, hovercolor=BASELINE)
        self._style_button(button)
        button.on_clicked(lambda _e: on_click())
        return button

    def _radio(self, rect, labels, active, layout=None) -> RadioButtons:
        n = len(labels)
        radio = RadioButtons(
            self.fig.add_axes(rect, facecolor=SURFACE), labels, active=active, activecolor=AGENT, layout=layout,
            label_props={"color": [INK] * n, "fontsize": [9.5] * n},
            radio_props={"edgecolor": [INK_2] * n, "s": [55] * n},
        )
        for spine in radio.ax.spines.values():
            spine.set_visible(False)
        return radio

    def _slider(self, y, label, lo, hi, init, step, fmt, on_change):
        self.fig.text(0.022, y, label, fontsize=9.5, color=INK_2)
        value = self.fig.text(0.198, y, "", fontsize=9.5, color=INK, ha="right", weight="bold")
        slider = Slider(self.fig.add_axes((0.022, y - 0.024, 0.176, 0.016), facecolor=GRID), "", lo, hi,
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
        fig.text(0.022, 0.948, "Controls", fontsize=13, weight="bold")

        fig.text(0.022, 0.922, "Communication", fontsize=10.5, color=INK_2, weight="bold")
        comm_labels = [COMM_LABELS[m] for m in COMM_MODES]
        self.comm_radio = self._radio((0.015, 0.825, 0.19, 0.092), comm_labels, COMM_MODES.index(self.p["comm"]))
        self.comm_radio.on_clicked(lambda label: self._set("comm", COMM_MODES[comm_labels.index(label)]))

        fig.text(0.022, 0.803, "Compare with", fontsize=10.5, color=INK_2, weight="bold")
        self.compare_radio = self._radio((0.015, 0.77, 0.19, 0.03), COMPARE_OPTIONS,
                                         COMPARE_OPTIONS.index(self.p["compare"]), layout="horizontal")
        self.compare_radio.on_clicked(lambda label: self._set("compare", label))

        fig.text(0.022, 0.748, "Fault", fontsize=10.5, color=INK_2, weight="bold")
        self.info_button = self._button((0.07, 0.741, 0.075, 0.025), "what is this?", self._toggle_fault_info)
        self.info_button.label.set_fontsize(8.5)
        fault_labels = [f"{FAULTS[m][0]}  ({m})" for m in FAILURE_MODES]
        self.fault_radio = self._radio((0.015, 0.598, 0.19, 0.138), fault_labels, FAILURE_MODES.index(self.p["failure"]))
        self.fault_radio.on_clicked(lambda label: self._pick_fault(FAILURE_MODES[fault_labels.index(label)]))

        self.n_faulty_slider, _ = self._slider(
            0.575, "Faulty agents", 0, 20, self.p["n_faulty"], 1, "{:.0f}",
            lambda v: self._queue("n_faulty", int(v)))
        self.severity_slider, self.severity_value = self._slider(
            0.53, "Fault severity", 0.0, 1.0, 0.0, 0.01, "", self._on_severity)
        self._sync_severity()
        self._slider(0.485, "Fault starts at tick", 0, 200, self.p["onset"], 5, "{:.0f}",
                     lambda v: self._queue("onset", int(v)))
        self.agents_slider, _ = self._slider(
            0.435, "Agents", 2, 40, self.p["agents"], 1, "{:.0f}", lambda v: self._queue("agents", int(v)))
        self._slider(0.39, "Comm radius", 1, 25, self.p["comm_radius"], 1, "{:.0f} cells",
                     lambda v: self._queue("comm_radius", float(v)))
        self._slider(0.345, "Cost per message", 0, 2, self.p["message_cost"], 0.05, "{:.2f}",
                     lambda v: self._queue("message_cost", float(v)))
        self._slider(0.3, "Cost per step", 0, 2, self.p["move_cost"], 0.1, "{:.1f}",
                     lambda v: self._queue("move_cost", float(v)))

        fig.text(0.022, 0.255, "Spawn", fontsize=10.5, color=INK_2, weight="bold")
        self.spawn_radio = self._radio((0.015, 0.195, 0.19, 0.055), SPAWN_LABELS, 0)
        self.spawn_radio.on_clicked(self._pick_spawn)

        fig.text(0.022, 0.178, "Search outside gradient", fontsize=10.5, color=INK_2, weight="bold")
        self.search_radio = self._radio((0.015, 0.135, 0.19, 0.03), [m.upper() for m in SEARCH_MODES],
                                        SEARCH_MODES.index(self.p["search"]), layout="horizontal")
        self.search_radio.on_clicked(lambda label: self._set("search", label.lower()))

        self.speed_slider, _ = self._slider(0.118, "Speed", 0.25, 4, 1, 0.25, "{:.2f}x", self._set_speed)
        self.pause_button = self._button((0.022, 0.045, 0.055, 0.045), "Pause", self._toggle_pause)
        self.step_button = self._button((0.082, 0.045, 0.05, 0.045), "Step", self._step)
        self.restart_button = self._button((0.137, 0.045, 0.061, 0.045), "Restart",
                                           lambda: self._rebuild(new_starts=True))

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
        self._queue(key, value)

    def _pick_fault(self, mode: str) -> None:
        self.p["failure"] = mode
        self._sync_severity()
        self._rebuild()

    def _pick_spawn(self, label: str) -> None:
        if label == SPAWN_LABELS[0]:
            self.spawn_centre = None
            self.spawn_hint.set_visible(False)
            self._rebuild(new_starts=True)
        else:
            self.spawn_hint.set_visible(True)
            self._redraw()

    # -- playback ------------------------------------------------------
    def _set_speed(self, speed: float) -> None:
        # A frame takes longer than the timer can ask for, so above 1x the run speeds
        # up by dropping in-between frames, not by shortening the timer.
        self.subframes = max(1, round(SUBFRAMES / speed)) if speed > 1 else SUBFRAMES
        self._anim.event_source.interval = max(1, int(self.interval / min(speed, 1)) // SUBFRAMES)

    def _toggle_pause(self) -> None:
        self.paused = not self.paused
        self.pause_button.label.set_text("Resume" if self.paused else "Pause")
        self._redraw()

    def _step(self) -> None:
        if not self.paused:
            self._toggle_pause()
        # One tick is several drawn frames; finish the current tick first if mid-motion.
        self.step_frames = self.subframes - self.subframe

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
        self.spawn_hint = self.fig.text(0.022, 0.183, "click an empty cell on the map", fontsize=8.5,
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
        self.full_frame = True
        self.fig.canvas.draw()

    # -- mouse on the map ----------------------------------------------
    def _on_map(self, event) -> bool:
        return any(event.inaxes is pane.ax for pane in self.panes)

    def _cell_under(self, event):
        return min(self.panes[0].sim.grid.free_cells,
                   key=lambda c: (c[0] - event.xdata) ** 2 + (c[1] - event.ydata) ** 2)

    def _on_press(self, event) -> None:
        if not self._on_map(event) or event.button != 1:
            return
        sx, sy = self.source
        if (event.xdata - sx) ** 2 + (event.ydata - sy) ** 2 <= 2.5 ** 2:
            self.dragging = True
            self._anim.pause()
        elif self.spawn_radio.value_selected == SPAWN_LABELS[1]:
            self.spawn_centre = self._cell_under(event)
            self._rebuild()

    def _on_drag(self, event) -> None:
        if self.dragging and self._on_map(event):
            cell = self._cell_under(event)
            for pane in self.panes:
                pane.move_source_marker(cell)
            self.fig.canvas.draw_idle()

    def _on_release(self, event) -> None:
        pending, self.pending = self.pending, {}
        changed = any(self.p[key] != value for key, value in pending.items())
        self.p.update(pending)
        if self.dragging:
            self.dragging = False
            self._rebuild(source=self._cell_under(event) if self._on_map(event) else None)
            self._anim.resume()
        elif changed:
            self._rebuild()

    # -- static layers -------------------------------------------------
    def _draw_header(self) -> None:
        x = 0.235 if self.interactive else 0.03
        self.fig.text(x, 0.95, "Swarm search for a hidden source", fontsize=17, weight="bold")
        self.subtitle = self.fig.text(x, 0.925, "", fontsize=9.5, color=MUTED)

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
        box = self.map_area.get_position(self.fig)
        self.legend = self.fig.legend(handles=handles, loc="lower center", bbox_to_anchor=((box.x0 + box.x1) / 2, 0.005),
                                      ncol=4, frameon=False, fontsize=9, handletextpad=0.4, columnspacing=1.2,
                                      labelcolor=INK_2)

    def _draw_status_panel(self) -> None:
        ax = self.ax_status
        ax.clear()
        ax.set_axis_off()
        ax.add_patch(Rectangle((0, 0), 1, 1, transform=ax.transAxes, fc=SURFACE, ec=BASELINE, lw=1))
        self.banner = ax.text(0.05, 0.87, "", transform=ax.transAxes, fontsize=16, weight="bold")
        self.banner_sub = ax.text(0.05, 0.78, "", transform=ax.transAxes, fontsize=10, color=INK_2)
        labels = ["Tick", "Agents at source", "Closest agent", "Best guess off by", "Messages this tick",
                  "Map explored", "Energy used", "Energy per agent"]
        n = len(self.panes)
        compact = n > 1
        if compact:
            labels.insert(0, "Outcome")
        gap = 0.23 if n == 2 else 0.17
        columns = [0.95 - gap * (n - 1 - i) for i in range(n)]
        for pane, x in zip(self.panes, columns):
            pane.values = []
            if compact:
                ax.text(x, 0.72, pane.comm, transform=ax.transAxes, fontsize=10, ha="right", weight="bold", color=INK)
        for i, label in enumerate(labels):
            y = 0.65 - i * 0.073
            ax.text(0.05, y, label, transform=ax.transAxes, fontsize=10, color=INK_2)
            for pane, x in zip(self.panes, columns):
                pane.values.append(ax.text(x, y, "", transform=ax.transAxes, fontsize=9.5 if compact else 10,
                                           ha="right", weight="bold", color=INK))

    def _style_chart(self, ax, title: str) -> None:
        ax.clear()
        ax.set_facecolor(SURFACE)
        ax.set_title(title, loc="left", fontsize=10.5, color=INK, pad=6)
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.tick_params(labelsize=8.5, length=0)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(BASELINE)
        ax.set_xlim(0, self.max_ticks)

    def _draw_charts(self) -> None:
        self._style_chart(self.ax_arrived, "Agents inside the arrival zone")
        self._style_chart(self.ax_dist, "Mean distance to source")
        self._style_chart(self.ax_energy, "Total energy used")
        for pane in self.panes:
            pane.draw_lines(self.ax_arrived, self.ax_dist, self.ax_energy)

        n, need = self.p["agents"], self.panes[0].need
        self.ax_arrived.set_ylim(0, n + 0.5)
        self.ax_arrived.yaxis.set_major_locator(MaxNLocator(integer=True))
        self.ax_arrived.axhline(need, color=GOOD, ls="--", lw=1.2)
        self.ax_arrived.text(self.max_ticks, need + 0.3, f"converged at {need}",
                             ha="right", va="bottom", fontsize=8.5, color=GOOD)
        if len(self.panes) > 1:
            self.ax_arrived.legend(loc="center right", ncol=len(self.panes), frameon=False, fontsize=8.5,
                                   labelcolor=INK_2, handlelength=2.6, columnspacing=1.2)

        self.ax_dist.set_ylim(0, max(p.mean_distance() for p in self.panes) * 1.1)
        self.ax_energy.set_ylim(0, max(1.0, n * self.p["move_cost"] * 30))
        self.ax_energy.set_xlabel("tick", fontsize=9)

    # -- per tick ------------------------------------------------------
    def _render_status(self) -> None:
        panes = self.panes
        if len(panes) > 1:
            self.banner.set_text(f"Comparing {len(panes)} modes")
            self.banner.set_color(INK)
            self.banner_sub.set_text(f"need {panes[0].need} agents  ·  same map, one seed: a picture, not a result")
        else:
            self._render_banner(panes[0])
        compact = len(panes) > 1
        for pane in panes:
            for artist, text in zip(pane.values, pane.status_texts(compact)):
                artist.set_text(text)

    def _render_banner(self, pane: RunPane) -> None:
        sim = pane.sim
        if sim.convergence_tick is not None:
            self.banner.set_text(f"Converged at tick {sim.convergence_tick}")
            self.banner.set_color(GOOD)
            self.banner_sub.set_text(f"{pane.record.n_arrived} of {pane.record.n_active} active agents reached the source")
        elif pane.found_tick is not None:
            self.banner.set_text("Source found, swarm gathering")
            self.banner.set_color(FOUND)
            self.banner_sub.set_text(f"first reached by agent {pane.found_by} at tick {pane.found_tick}")
        elif sim.tick_count >= self.max_ticks:
            self.banner.set_text("Out of time")
            self.banner.set_color(FAULTY)
            self.banner_sub.set_text(f"no agent reached the source in {self.max_ticks} ticks")
        else:
            self.banner.set_text("Searching")
            self.banner.set_color(INK)
            self.banner_sub.set_text("no agent has reached the source yet")

    def _fit_energy(self) -> None:
        # Energy has no useful upper bound in advance (mode A grows with n squared).
        # Rescaling needs a full redraw, so double rather than creep.
        top = max(p.energy[-1] for p in self.panes if p.energy)
        if top > self.ax_energy.get_ylim()[1]:
            self.ax_energy.set_ylim(0, top * 2)
            self._redraw()

    def update(self, _frame):
        if (not self.paused or self.step_frames) and (self.subframe or any(p.running for p in self.panes)):
            if self.subframe == 0:
                for pane in self.panes:
                    pane.advance()
                self._render_status()
                self._fit_energy()
                self.full_frame = True
            self.subframe = (self.subframe + 1) % self.subframes
            self.step_frames = max(0, self.step_frames - 1)
            for pane in self.panes:
                pane.render_motion(1.0 if self.subframe == 0 else self.subframe / self.subframes)
        else:
            self.step_frames = 0
        # Text is the slowest thing to draw and only changes per tick. Blitting
        # repaints only the axes it is given, so what is left out stays on screen.
        full, self.full_frame = self.full_frame, False
        return self._artists() if full else [a for pane in self.panes for a in pane.map_artists()]

    def _frames(self):
        if self.interactive:
            while True:
                yield None
        while any(pane.running for pane in self.panes) or self.subframe:
            yield None
        for _ in range(HOLD_FRAMES):
            yield None

    def _animate(self, blit: bool) -> None:
        # Without init_func, setting up blit calls update, which runs a tick before
        # the window exists and before self._anim is assigned.
        self._anim = FuncAnimation(
            self.fig, self.update, frames=self._frames, init_func=self._artists,
            interval=max(1, self.interval // SUBFRAMES), blit=blit, cache_frame_data=False,
            save_count=(self.max_ticks + HOLD_FRAMES) * SUBFRAMES,
        )

    def run(self, save: str | None = None) -> None:
        """Animate the run. With *save*, write a GIF instead of opening a window."""
        self._animate(blit=not save)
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
    p.add_argument("--compare", default="off", choices=COMPARE_OPTIONS,
                   help="run a second mode, or all four, on the same seed")
    p.add_argument("--grid", type=int, default=60)
    p.add_argument("--agents", type=int, default=12)
    p.add_argument("--comm-radius", type=float, default=8.0)
    p.add_argument("--n-faulty", type=int, default=1)
    p.add_argument("--onset", type=int, default=0)
    p.add_argument("--lie-fraction", type=float, default=1.0, help="byzantine claim, as a fraction of the source value")
    p.add_argument("--bias", type=float, default=-30.0, help="biased sensor offset")
    p.add_argument("--delay", type=int, default=5, help="stale delivery delay in ticks")
    p.add_argument("--loss-prob", type=float, default=0.5, help="lossy drop probability")
    p.add_argument("--move-cost", type=float, default=1.0, help="energy per step")
    p.add_argument("--message-cost", type=float, default=0.1, help="energy per message sent")
    p.add_argument("--search", default="bfs", choices=SEARCH_MODES,
                   help="search mode when outside gradient zone")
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
        "grid": args.grid, "agents": args.agents, "comm": args.comm, "compare": args.compare, "comm_radius": args.comm_radius,
        "failure": args.failure, "n_faulty": args.n_faulty, "onset": args.onset,
        "lie_fraction": args.lie_fraction, "bias": args.bias, "delay": args.delay, "loss_prob": args.loss_prob,
        "move_cost": args.move_cost, "message_cost": args.message_cost, "seed": args.seed,
        "search": args.search,
    }
    SwarmVisualizer(params, args.ticks, args.interval, interactive=not args.save).run(save=args.save)
    if args.save:
        print(f"wrote {args.save}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
