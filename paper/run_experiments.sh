#!/usr/bin/env bash
# Regenerates every number in the paper and the demo.
# Usage: paper/run_experiments.sh [seeds] [jobs] [out] [part]
# Runs every part unless one is named, e.g. main/trust. GitHub Actions runs one part per machine.
set -euo pipefail
cd "$(dirname "$0")/.."
SEEDS=${1:-100} JOBS=${2:-4} OUT=${3:-paper/data} PART=${4:-}
PY=${PYTHON:-.venv/Scripts/python}; [ -x "$PY" ] || PY=.venv/bin/python
ran=0
sweep() {
  local name=$1; shift
  [ -z "$PART" ] || [ "$PART" = "$name" ] || return 0
  ran=1
  "$PY" -m swarm.sweep --grid 40 --agents 12 --comm-radius 8 --ticks 600 --seeds "$SEEDS" --jobs "$JOBS" --out "$OUT/$name" "$@"
}

sweep main/trust --n-faulty 3
sweep main/verify --n-faulty 3 --verify-claims
sweep sensor_high/trust --n-faulty 3 --comm A B C --failure biased --bias 30
for n in 1 2; do
  sweep liars_$n/trust --n-faulty $n --comm A B C --failure byzantine
  sweep liars_$n/verify --n-faulty $n --comm A B C --failure byzantine --verify-claims
done
[ "$ran" = 1 ] || { echo "no part named $PART" >&2; exit 1; }
