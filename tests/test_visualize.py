import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pytest
from matplotlib.backend_bases import FigureCanvasBase, MouseEvent

from swarm.visualize import SUBFRAMES, SwarmVisualizer, cluster_start_cells


def make_view(**overrides):
    params = dict(grid=20, agents=6, comm="C", compare="off", comm_radius=8.0, failure="byzantine", n_faulty=2,
                  onset=0, lie_fraction=1.0, bias=30.0, delay=5, loss_prob=0.5, move_cost=1.0, message_cost=0.1, seed=3,
                  search="bfs")
    view = SwarmVisualizer({**params, **overrides}, 400)
    view._animate(blit=True)
    return view


@pytest.fixture(autouse=True)
def close_figures(monkeypatch):
    # Agg redraws the whole figure on every draw_idle, and each widget asks for one.
    monkeypatch.setattr(FigureCanvasBase, "draw_idle", lambda self, *args, **kwargs: None)
    yield
    plt.close("all")


def release(view):
    view._on_release(MouseEvent("button_release_event", view.fig.canvas, 0, 0, button=1))


def test_compared_runs_share_the_map_and_differ_only_in_mode():
    panes = make_view(compare="all").panes
    assert [p.comm for p in panes] == ["none", "A", "B", "C"]
    first = panes[0].sim
    for pane in panes[1:]:
        assert pane.sim.field.source == first.field.source
        assert pane.sim.start_cells == first.start_cells
        assert pane.sim.grid.walls == first.grid.walls
        assert pane.sim.failure.faulty_ids == first.failure.faulty_ids


def test_comparing_a_mode_with_itself_is_one_run():
    assert len(make_view(comm="B", compare="B").panes) == 1


def test_a_slider_rebuilds_on_release_and_not_while_dragging():
    view = make_view()
    sim = view.panes[0].sim
    view.agents_slider.set_val(9)
    view.agents_slider.set_val(10)
    assert view.panes[0].sim is sim
    release(view)
    assert len(view.panes[0].sim.agents) == 10


def test_a_release_without_a_change_keeps_the_run():
    view = make_view()
    sim = view.panes[0].sim
    view.agents_slider.set_val(6)
    release(view)
    assert view.panes[0].sim is sim


def test_pause_freezes_the_run_and_step_advances_one_tick():
    view = make_view()
    view._toggle_pause()
    for _ in range(SUBFRAMES * 3):
        view.update(None)
    assert view.panes[0].sim.tick_count == 0
    view._step()
    for _ in range(SUBFRAMES * 3):
        view.update(None)
    assert view.panes[0].sim.tick_count == 1


def test_speed_above_one_drops_frames_so_ticks_come_faster():
    view = make_view()
    view.speed_slider.set_val(4)
    for _ in range(SUBFRAMES):
        view.update(None)
    assert view.panes[0].sim.tick_count == SUBFRAMES


def test_energy_axis_grows_to_hold_the_line():
    view = make_view(comm="A", message_cost=50.0)
    for _ in range(SUBFRAMES * 3):
        view.update(None)
    assert view.ax_energy.get_ylim()[1] >= view.panes[0].energy[-1]


def mouse(view, name, cell):
    x, y = view.panes[0].ax.transData.transform(cell)
    return MouseEvent(name, view.fig.canvas, x, y, button=1)


def test_dragging_the_star_moves_the_source_in_every_pane():
    view = make_view(compare="B")
    target = next(c for c in sorted(view.panes[0].sim.grid.free_cells)
                  if abs(c[0] - view.source[0]) + abs(c[1] - view.source[1]) > 8)
    view._on_press(mouse(view, "button_press_event", view.source))
    view._on_release(mouse(view, "button_release_event", target))
    assert [p.sim.field.source for p in view.panes] == [target, target]


def test_a_click_spawns_the_swarm_around_the_cell_when_placing():
    view = make_view()
    view.spawn_radio.set_active(1)
    source = view.source
    cell = max(view.panes[0].sim.grid.free_cells,
               key=lambda c: abs(c[0] - source[0]) + abs(c[1] - source[1]))
    view._on_press(mouse(view, "button_press_event", cell))
    sim = view.panes[0].sim
    assert cell in sim.start_cells and len(sim.start_cells) == 6 and sim.field.source == source


def test_cluster_starts_surround_the_clicked_cell():
    view = make_view()
    grid = view.panes[0].sim.grid
    centre = sorted(grid.free_cells)[len(grid.free_cells) // 2]
    cells = cluster_start_cells(grid, centre, 5)
    assert len(set(cells)) == 5 and cells[0] == centre


def test_the_search_mode_reaches_every_pane_and_changing_it_rebuilds():
    view = make_view(compare="all")
    assert all(pane.sim.field._search_mode == "bfs" for pane in view.panes)
    view._set("search", "dfs")
    assert all(pane.sim.field._search_mode == "dfs" for pane in view.panes)
