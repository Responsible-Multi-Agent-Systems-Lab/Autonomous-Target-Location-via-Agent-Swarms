"""Builds the static demo for GitHub Pages: python pages/build.py [folder]"""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def build(out: Path) -> None:
    (out / "swarm").mkdir(parents=True, exist_ok=True)
    worker = (ROOT / "pages/worker.js").read_text(encoding="utf-8")
    for name in re.findall(r'"(\w+)"', re.search(r"FILES = \[(.*?)\]", worker)[1]):
        shutil.copy(ROOT / f"swarm/{name}.py", out / "swarm")
    for name in ("worker.js", "local-server.js"):
        shutil.copy(ROOT / "pages" / name, out)
    page = (ROOT / "swarm/web.html").read_text(encoding="utf-8").replace("__SEED__", "3")
    head, script, tail = page.rpartition("<script>")
    assert script, "web.html has no script"
    (out / "index.html").write_text(f'{head}<script src="local-server.js"></script>\n{script}{tail}', encoding="utf-8")


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "_site"))
