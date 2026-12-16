#!/usr/bin/env bash
# irrm-tick.sh MINUTES ALIGN
# Print "tick <time>" at ALIGN + k * MINUTES minutes (k = 0, 1, 2, ...), with
# times in epoch seconds. Only upcoming times are used: a time at or before
# now is skipped, so a restart with the same arguments never repeats a tick.
set -euo pipefail

minutes=${1:?usage: irrm-tick.sh MINUTES ALIGN}
align=${2:?usage: irrm-tick.sh MINUTES ALIGN}
period=$(( minutes * 60 ))

# First upcoming time on the grid.
next=$align
if (( next <= EPOCHSECONDS )); then
  next=$(( align + ((EPOCHSECONDS - align) / period + 1) * period ))
fi

while :; do
  (( next > EPOCHSECONDS )) && sleep $(( next - EPOCHSECONDS ))
  echo "tick $next"
  next=$(( next + period ))
done
