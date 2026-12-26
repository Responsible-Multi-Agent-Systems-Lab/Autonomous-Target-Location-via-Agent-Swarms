import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from swarm.web import make_handler


class handler(make_handler(3)):
    # The local server refuses other hosts to protect the visitor's own machine. Here it is meant to be public.
    def allowed(self) -> bool:
        return True
