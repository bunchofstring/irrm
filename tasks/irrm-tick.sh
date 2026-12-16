#!/usr/bin/env bash
# irrm-tick.sh TIME...
# Print "tick <time>" at each TIME, given in epoch seconds in ascending order.
# Only upcoming times are used: a TIME at or before now is skipped, so a
# restart with the same list never repeats a tick. Ends after the last TIME.
set -euo pipefail

(( $# )) || { echo "usage: irrm-tick.sh TIME..." >&2; exit 2; }

for t in "$@"; do
  [[ "$t" =~ ^[0-9]+$ ]] || { echo "irrm-tick: not epoch seconds: $t" >&2; exit 2; }
  (( t > EPOCHSECONDS )) || continue
  sleep $(( t - EPOCHSECONDS ))
  echo "tick $t"
done
