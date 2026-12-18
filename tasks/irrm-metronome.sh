#!/usr/bin/env bash
# irrm-metronome.sh PERIOD ALIGN
# Print "tick HH:MM ZONE" at ALIGN + k * PERIOD (k = 0, 1, 2, ...). Both are in
# seconds: PERIOD is the time between ticks, ALIGN an epoch time on the grid.
# The first tick is the first upcoming time, so a restart with the same
# arguments never repeats a tick. Needs bash 5.0 or later.
set -euo pipefail

usage='usage: irrm-metronome.sh PERIOD ALIGN'
period=${1:?$usage}
align=${2:?$usage}

# First upcoming time on the grid.
next=$align
if (( next <= EPOCHSECONDS )); then
  next=$(( align + ((EPOCHSECONDS - align) / period + 1) * period ))
fi

while :; do
  (( next > EPOCHSECONDS )) && sleep $(( next - EPOCHSECONDS ))
  printf 'tick %(%H:%M %Z)T\n' "$next"
  next=$(( next + period ))
done
