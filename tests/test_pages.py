import re
import subprocess
import sys

from pages.build import build


def test_static_build_can_import_and_run_the_demo(tmp_path):
    build(tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "__SEED__" not in html
    assert html.index("local-server.js") < html.index("const state")
    code = (
        "from swarm.web import check_request, stream;"
        "p = dict(comm='A', failure='byzantine', seed=3, n_agents=12, n_faulty=3, check=False);"
        "m = list(stream(check_request(p))); print(m[-1]['type'], len(m))"
    )
    # -S hides installed packages: the browser has only the standard library.
    out = subprocess.run([sys.executable, "-S", "-c", code], cwd=tmp_path, capture_output=True, text=True, check=True).stdout
    assert re.match(r"end \d+", out)
