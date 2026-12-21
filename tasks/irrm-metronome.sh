#!/usr/bin/env bash
# irrm-metronome.sh PERIOD ALIGN
# Print "tick HH:MM ZONE" at ALIGN + k * PERIOD for every whole k. Both are in
# seconds: PERIOD is the time between ticks, ALIGN seconds since the epoch.
# ALIGN may be in the past or the future: it only fixes where the ticks fall.
# The first tick is the first upcoming time, so a restart with the same
# arguments never repeats a tick. Needs bash 5.0 or later.
set -euo pipefail

usage='usage: irrm-metronome.sh PERIOD ALIGN'
period=${1:?$usage}
align=${2:?$usage}

# Seconds from NOW until the next tick, from 1 to PERIOD.
next_aligned() {
  local period=$1 align=$2 now=$3

  # How far now is from align (negative if align is in the future)
  local offset=$(( now - align ))

  # Time since the last aligned tick, from 0 to period-1
  # (the "+ period) % period" step keeps it positive)
  local elapsed=$(( (offset % period + period) % period ))

  # Seconds until the next aligned tick, from 1 to period
  echo $(( period - elapsed ))
}

while :; do
  now=$EPOCHSECONDS
  wait=$(next_aligned "$period" "$align" "$now")
  sleep "$wait"
  printf 'tick %(%H:%M %Z)T\n' "$(( now + wait ))"
done
