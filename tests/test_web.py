import http.client
import json
import threading

import pytest

from swarm.sweep import main as sweep
from swarm.web import SETTING, Server, load_evidence, make_handler, stream

REQUEST = {"comm": "A", "failure": "byzantine", "seed": 2, "verify_claims": False}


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
    assert max(len(t["frames"][1]["fooled"]) for t in ticks) == SETTING["agents"] - SETTING["n_faulty"]
    assert ticks[-1]["tick"] == SETTING["ticks"] and ticks[-1]["frames"][1]["done"] is None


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
    json.dumps({**REQUEST, "verify_claims": 1}), '{"comm": "A", "failure": "none", "seed": NaN}', "[" * 4000,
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


def test_evidence_is_empty_before_a_sweep(tmp_path):
    assert load_evidence(tmp_path) == {}


def test_a_second_demo_on_the_same_port_fails_instead_of_hiding(server):
    with pytest.raises(OSError):
        Server(("127.0.0.1", server), make_handler(4))
