#!/usr/bin/env bash
# Regenerates every number in the paper and the demo. Usage: paper/run_experiments.sh [seeds] [jobs] [out]
set -euo pipefail
cd "$(dirname "$0")/.."
SEEDS=${1:-100} JOBS=${2:-4} OUT=${3:-paper/data}
PY=${PYTHON:-.venv/Scripts/python}; [ -x "$PY" ] || PY=.venv/bin/python
sweep() { "$PY" -m swarm.sweep --grid 40 --agents 12 --comm-radius 8 --ticks 600 --seeds "$SEEDS" --jobs "$JOBS" "$@"; }

sweep --n-faulty 3 --out "$OUT/main/trust"
sweep --n-faulty 3 --verify-claims --out "$OUT/main/verify"
for n in 1 2; do
  sweep --n-faulty $n --comm A B C --failure byzantine --out "$OUT/liars_$n/trust"
  sweep --n-faulty $n --comm A B C --failure byzantine --verify-claims --out "$OUT/liars_$n/verify"
done
