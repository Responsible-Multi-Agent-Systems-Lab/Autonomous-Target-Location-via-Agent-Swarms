import http.client
import json
import threading

import pytest

from swarm.sweep import main as sweep
from swarm.web import SETTING, Server, build_pair, make_handler, stream

REQUEST = {"comm": "A", "failure": "byzantine", "seed": 2, "n_agents": 12, "n_faulty": 3, "check": False}


def run(**overrides):
    setup, *ticks, end = stream({**REQUEST, **overrides})
    assert end == {"type": "end"}
    return setup, ticks


def test_both_swarms_start_from_the_same_problem():
    setup, _ = run()
    healthy, faulty = setup["frames"]
    assert healthy["pos"] == faulty["pos"]
    assert len(setup["faulty"]) == SETTING["n_faulty"]


def test_the_healthy_swarm_gathers_while_the_lied_to_swarm_is_fooled():
    _, ticks = run()
    assert any(t["frames"][0] and t["frames"][0]["done"] for t in ticks)
    assert max(len(t["frames"][1]["fooled"]) for t in ticks if t["frames"][1]) == SETTING["agents"] - SETTING["n_faulty"]
    last = [t["frames"][1] for t in ticks if t["frames"][1]][-1]
    assert last["trapped"] is not None and last["done"] is None


def test_a_swarm_that_checks_the_false_leak_leaves_it_and_gathers():
    _, ticks = run(check=True)
    faulty = [t["frames"][1] for t in ticks if t["frames"][1]]
    assert max(f["checked"] for f in faulty) > 0
    assert all(f["trapped"] is None for f in faulty)
    assert faulty[-1]["done"] is not None


def test_the_page_and_the_sweep_agree(tmp_path):
    args = ["--grid", "40", "--agents", "12", "--n-faulty", "3", "--ticks", "600", "--seeds", "1",
            "--comm", "A", "--failure", "silent", "--out", str(tmp_path)]
    sweep(args)
    header, row = [line.split(",") for line in (tmp_path / "runs.csv").read_text().splitlines()[:2]]
    measured = dict(zip(header, row))["convergence_tick"]
    _, ticks = run(failure="silent", seed=1)
    shown = next((t["frames"][1]["done"] for t in ticks if t["frames"][1] and t["frames"][1]["done"]), "")
    assert str(shown) == measured


@pytest.fixture
def server():
    s = Server(("127.0.0.1", 0), make_handler(3))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()
    s.server_close()


def post(port, body, **headers):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    c.request("POST", "/", body, headers)
    r = c.getresponse()
    return r.status, r.read()


def test_the_server_streams_one_json_line_per_tick(server):
    status, body = post(server, json.dumps({**REQUEST, "failure": "none"}))
    lines = [json.loads(line) for line in body.splitlines()]
    assert status == 200
    assert lines[0]["type"] == "setup"
    assert [m["tick"] for m in lines[1:-1]] == list(range(1, len(lines) - 1))
    assert lines[-1] == {"type": "end"}


@pytest.mark.parametrize("bad", [
    "nonsense", "[]", "NaN", json.dumps({**REQUEST, "seed": -1}), json.dumps({**REQUEST, "seed": True}),
    json.dumps({**REQUEST, "comm": "Z"}), json.dumps({**REQUEST, "failure": ["none"]}),
    json.dumps({**REQUEST, "n_faulty": 12}), json.dumps({**REQUEST, "n_faulty": 0}),
    json.dumps({**REQUEST, "check": 1}), json.dumps({**REQUEST, "n_faulty": True}), json.dumps({**REQUEST, "n_agents": 31}), json.dumps({**REQUEST, "n_agents": 2, "n_faulty": 1}), json.dumps({**REQUEST, "n_agents": 12.0}),
    json.dumps({**REQUEST, "source": [40, 0]}), json.dumps({**REQUEST, "source": [True, 1]}), json.dumps({**REQUEST, "source": 5}), '{"comm": "A", "failure": "none", "seed": NaN}', "[" * 4000,
])
def test_malformed_requests_are_rejected(server, bad):
    assert post(server, bad)[0] == 400


def test_other_websites_cannot_drive_the_server(server):
    body = json.dumps(REQUEST)
    assert post(server, body, Origin="https://evil.example")[0] == 403
    assert post(server, body, Host="evil.example")[0] == 403
    assert post(server, body, Host="[")[0] == 403
    assert post(server, body, Origin="http://[")[0] == 403
    assert post(server, json.dumps({**REQUEST, "failure": "none"}), Origin="http://127.0.0.1:8765")[0] == 200


def test_the_visitor_can_place_the_leak_but_not_inside_a_wall(server):
    setup, _ = run(failure="none")
    free = next([x, y] for x in range(40) for y in range(40) if (x, y) not in setup["walls"] and (x, y) != setup["source"])
    _, body = post(server, json.dumps({**REQUEST, "failure": "none", "source": free}))
    moved = json.loads(body.splitlines()[0])
    assert moved["source"] == free
    assert moved["walls"] == [list(w) for w in setup["walls"]]
    assert post(server, json.dumps({**REQUEST, "source": list(setup["walls"][0])}))[0] == 400


def test_one_liar_is_shown_as_one_liar():
    setup, _ = run(n_faulty=1)
    assert len(setup["faulty"]) == 1


@pytest.mark.parametrize("agents, crashed, need", [(12, 3, 8), (12, 4, 8), (12, 9, 3), (3, 2, 1), (30, 1, 20)])
def test_both_swarms_need_the_same_number_and_a_crashed_swarm_can_reach_it(agents, crashed, need):
    for sim in build_pair({**REQUEST, "failure": "silent", "n_agents": agents, "n_faulty": crashed, "source": None}):
        assert round(sim.convergence_fraction * len(sim.agents)) == need <= agents - crashed


def test_a_second_demo_on_the_same_port_fails_instead_of_hiding(server):
    with pytest.raises(OSError):
        Server(("127.0.0.1", server), make_handler(4))


def test_result_numbers_only_grow_and_end_plausible():
    _, ticks = run(failure="silent", seed=3)
    for side in (0, 1):
        frames = [t["frames"][side] for t in ticks if t["frames"][side]]
        for key in ("searched", "messages"):
            values = [f[key] for f in frames]
            assert values == sorted(values) and values[-1] > values[0]
        assert frames[-1]["searched"] <= 100
        # Every working robot hears every other one, every tick.
        alive = 12 - 3 * side
        assert frames[-1]["messages"] == len(frames) * alive * (alive - 1)
