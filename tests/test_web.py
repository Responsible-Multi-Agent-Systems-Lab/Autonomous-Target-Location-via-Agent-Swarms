import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from swarm.web import cluster_start_cells, load_evidence, make_handler, stream

PARAMS = dict(grid=20, agents=6, comm="C", compare="off", comm_radius=8.0, failure="byzantine", n_faulty=2,
              onset=0, inflation=1.5, bias=30.0, delay=5, loss_prob=0.5, move_cost=1.0, message_cost=0.1,
              seed=3, ticks=60)


def run(**overrides):
    messages = list(stream({**PARAMS, **overrides}))
    return messages[0], messages[1:]


def test_compared_runs_share_the_problem_and_differ_only_in_mode():
    setup, ticks = run(compare="all")
    assert [p["comm"] for p in setup["panes"]] == ["none", "A", "B", "C"]
    assert len({tuple(p["faulty"]) for p in setup["panes"]}) == 1
    assert all(len(t["panes"]) == 4 for t in ticks)
    first_moves = [p["pos"] for p in ticks[0]["panes"]]
    assert all(len(pos) == 6 for pos in first_moves)


def test_comparing_a_mode_with_itself_is_one_run():
    setup, _ = run(comm="B", compare="B")
    assert len(setup["panes"]) == 1


def test_frames_follow_the_simulation_until_it_stops():
    setup, ticks = run(failure="none", ticks=400)
    recs = [t["panes"][0]["rec"] for t in ticks]
    assert [r["tick"] for r in recs] == list(range(1, len(recs) + 1))
    last = ticks[-1]["panes"][0]
    assert last["conv"] == len(ticks) or len(ticks) == 400
    assert any(r["n_arrived"] > 0 for r in recs)
    assert setup["panes"][0]["frame"]["pos"] == setup["start_cells"]


def test_a_dragged_source_is_used_by_every_pane():
    setup, _ = run()
    target = next(c for c in [(x, y) for y in range(20) for x in range(20)]
                  if list(c) not in setup["walls"] and abs(c[0] - setup["source"][0]) + abs(c[1] - setup["source"][1]) > 8)
    moved, ticks = run(compare="B", source=target, start_cells=setup["start_cells"])
    assert tuple(moved["source"]) == target
    assert moved["start_cells"] == setup["start_cells"]


def test_a_spawn_click_clusters_the_swarm_around_the_cell():
    setup, _ = run()
    centre = setup["start_cells"][0]
    spawned, _ = run(spawn_centre=centre, source=setup["source"])
    assert tuple(centre) in spawned["start_cells"] and len(spawned["start_cells"]) == 6


def test_changing_the_agent_count_draws_new_starts():
    setup, _ = run()
    more, _ = run(agents=9, start_cells=setup["start_cells"], source=setup["source"])
    assert len(more["start_cells"]) == 9


def test_cluster_starts_surround_the_centre():
    from swarm.simulation import Simulation
    grid = Simulation(grid_width=20, grid_height=20, num_agents=6, seed=3).grid
    centre = sorted(grid.free_cells)[len(grid.free_cells) // 2]
    cells = cluster_start_cells(grid, centre, 5)
    assert len(set(cells)) == 5 and cells[0] == centre


def test_server_streams_one_json_line_per_tick():
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(PARAMS))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/"
        assert b"__DEFAULTS__" not in urllib.request.urlopen(url).read()
        req = urllib.request.Request(url + "run", data=json.dumps({**PARAMS, "ticks": 5}).encode(), method="POST")
        lines = urllib.request.urlopen(req).read().splitlines()
        assert json.loads(lines[0])["type"] == "setup" and len(lines) == 6
        bad = urllib.request.Request(url + "run", data=json.dumps({**PARAMS, "comm": "Z"}).encode(), method="POST")
        try:
            urllib.request.urlopen(bad)
            raise AssertionError("bad comm mode accepted")
        except urllib.error.HTTPError as e:
            assert e.code == 400
    finally:
        server.shutdown()


def test_hostile_requests_are_rejected_with_400():
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(PARAMS))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/run"
        for bad in ({"agents": 0}, {"grid": 5000}, {"ticks": "a"}, {"search": "bogus"},
                    {"source": [1]}, {"source": [1.9, 2.7]}, {"start_cells": [[1]]}):
            req = urllib.request.Request(url, data=json.dumps({**PARAMS, **bad}).encode(), method="POST")
            try:
                urllib.request.urlopen(req, timeout=10)
                raise AssertionError(f"accepted {bad}")
            except urllib.error.HTTPError as e:
                assert e.code == 400
        req = urllib.request.Request(url, data=b"{}", method="POST", headers={"Content-Length": "-1"})
        try:
            urllib.request.urlopen(req, timeout=10)
            raise AssertionError("negative Content-Length accepted")
        except urllib.error.HTTPError as e:
            assert e.code == 400
    finally:
        server.shutdown()


def test_lies_ring_agents_on_the_blackboard_and_honest_search_does_not():
    paper = dict(PARAMS, grid=40, agents=12, comm="A", n_faulty=3, ticks=600)
    _, honest = run(**{**paper, "failure": "none"})
    _, lied = run(**{**paper, "failure": "byzantine", "inflation": 3.0})
    assert all(not t["panes"][0]["lured"] for t in honest)
    assert max(len(t["panes"][0]["lured"]) for t in lied) > 6


def test_evidence_table_covers_every_fault_and_mode(tmp_path):
    table = load_evidence()
    assert set(table) == {"none", "silent", "byzantine", "stale", "lossy", "biased"}
    assert all(set(row) == {"none", "A", "B", "C"} for row in table.values())
    assert load_evidence(tmp_path / "missing.csv") == {}
