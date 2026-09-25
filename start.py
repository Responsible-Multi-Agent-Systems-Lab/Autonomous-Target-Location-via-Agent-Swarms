import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

# Relaunch under the project venv so `python start.py` works from any interpreter.
if VENV_PYTHON.exists() and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
    sys.exit(subprocess.call([str(VENV_PYTHON), __file__, *sys.argv[1:]]))

sys.path.insert(0, str(ROOT))
from swarm.visualize import main

sys.exit(main())
