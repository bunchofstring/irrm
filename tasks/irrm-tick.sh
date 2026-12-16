#!/usr/bin/env bash
# irrm-tick.sh SECONDS ALIGN
# Print "tick <time>" at ALIGN + k * SECONDS (k = 0, 1, 2, ...), with times in
# epoch seconds. Only upcoming times are used: a time at or before
# now is skipped, so a restart with the same arguments never repeats a tick.
set -euo pipefail

period=${1:?usage: irrm-tick.sh SECONDS ALIGN}
align=${2:?usage: irrm-tick.sh SECONDS ALIGN}

# First upcoming time on the grid.
next=$align
if (( next <= EPOCHSECONDS )); then
  next=$(( align + ((EPOCHSECONDS - align) / period + 1) * period ))
fi

while :; do
  (( next > EPOCHSECONDS )) && sleep $(( next - EPOCHSECONDS ))
  tick=$next
  next=$(( tick + period ))
  # A tick that is not printed before the next one is due is stale: skip it.
  (( EPOCHSECONDS < next )) && echo "tick $tick"
done
