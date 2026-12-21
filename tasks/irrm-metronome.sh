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
align_time=${2:?$usage}

# Seconds from START_TIME until the next tick, from 1 to PERIOD.
next_alignment() {
  local start_time=${1:?usage: next_alignment START_TIME}

  # How far start_time is from align_time (negative if align_time is in the future)
  local offset=$(( start_time - align_time ))

  # Time since the last aligned tick, from 0 to period-1
  # (the "+ period) % period" step keeps it positive)
  local elapsed=$(( (offset % period + period) % period ))

  # Seconds until the next aligned tick, from 1 to period
  echo $(( period - elapsed ))
}

while :; do
  sleep "$(next_alignment "$EPOCHSECONDS")"
  printf 'tick %(%H:%M %Z)T\n' "$EPOCHSECONDS"
done
