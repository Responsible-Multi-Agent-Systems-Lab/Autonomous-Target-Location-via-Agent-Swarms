#!/usr/bin/env bash
# Regenerates every number in the paper and the demo.
# Usage: paper/run_experiments.sh [seeds] [jobs] [out] [part]
# Runs every part unless one is named, e.g. main/trust. GitHub Actions runs one part per machine.
set -euo pipefail
cd "$(dirname "$0")/.."
SEEDS=${1:-100} JOBS=${2:-4} OUT=${3:-paper/data} PART=${4:-}
PY=${PYTHON:-.venv/Scripts/python}; [ -x "$PY" ] || PY=.venv/bin/python
ran=0
# The folder prefix names the swarm size; the 12-robot runs came first and have none.
sweep() {
  local name=$PREFIX$1; shift
  [ -z "$PART" ] || [ "$PART" = "$name" ] || return 0
  ran=1
  "$PY" -m swarm.sweep --grid 40 --agents "$AGENTS" --comm-radius 8 --ticks 600 --seeds "$SEEDS" --jobs "$JOBS" --out "$OUT/$name" "$@"
}

# About a quarter of the swarm fails: 3 of 12, 8 of 30.
for setup in "12 3 2" "30 8 3"; do
  read -r AGENTS FAULTY FEW <<< "$setup"
  PREFIX=; [ "$AGENTS" = 12 ] || PREFIX=robots_$AGENTS/
  sweep main/trust --n-faulty "$FAULTY"
  sweep main/verify --n-faulty "$FAULTY" --verify-claims
  sweep sensor_high/trust --n-faulty "$FAULTY" --comm A B C --failure biased --bias 30
  for n in 1 "$FEW"; do
    sweep liars_$n/trust --n-faulty $n --comm A B C --failure byzantine
    sweep liars_$n/verify --n-faulty $n --comm A B C --failure byzantine --verify-claims
  done
done
[ "$ran" = 1 ] || { echo "no part named $PART" >&2; exit 1; }
