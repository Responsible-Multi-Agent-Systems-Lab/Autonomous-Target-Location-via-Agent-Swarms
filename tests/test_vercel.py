import http.client
import json
import threading

from api.index import handler
from swarm.web import Server


def test_the_hosted_demo_answers_a_public_host():
    s = Server(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=60)
        body = json.dumps({"comm": "A", "failure": "none", "seed": 3, "n_agents": 12, "n_faulty": 3, "check": False})
        c.request("POST", "/", body, {"Host": "demo.example", "Origin": "https://demo.example"})
        r = c.getresponse()
        lines = r.read().splitlines()
        assert r.status == 200
        assert json.loads(lines[-1]) == {"type": "end"}
    finally:
        s.shutdown()
        s.server_close()
