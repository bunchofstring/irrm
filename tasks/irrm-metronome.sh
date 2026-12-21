#!/usr/bin/env bash
# irrm-metronome.sh PERIOD ALIGN
# Print "tick HH:MM ZONE" at ALIGN + k * PERIOD for every whole k. PERIOD is the
# seconds between ticks, and ALIGN is a time in seconds since the epoch.
# ALIGN may be in the past or the future: it only fixes where the ticks fall.
# The first tick is the first upcoming time, so a restart with the same
# arguments never repeats a tick. Needs bash 5.0 or later.
set -euo pipefail

usage='usage: irrm-metronome.sh PERIOD ALIGN'
period=${1:?$usage}
align_time=${2:?$usage}

# Store the next grid time strictly after START_TIME, in seconds since the
# epoch, in the caller's variable named VAR. This avoids a subshell.
next_grid_time() {
  local start_time=${1:?usage: next_grid_time START_TIME VAR}
  local var=${2:?usage: next_grid_time START_TIME VAR}

  # How far start_time is from align_time (negative if align_time is in the future)
  local offset=$(( start_time - align_time ))

  # Time since the last grid time, from 0 to period-1
  # (the "+ period) % period" step keeps it positive)
  local elapsed=$(( (offset % period + period) % period ))

  # The next grid time, 1 to period seconds after start_time
  printf -v "$var" '%d' "$(( start_time + period - elapsed ))"
}

# Sleep until the next grid time.
# The grid may drift because the sleep is in whole seconds. Expect < 1s of total
# drift in 24 h of continuous operation.
wait_for_next_grid_time() {
  local target_time
  next_grid_time "$EPOCHSECONDS" target_time
  sleep "$(( target_time - EPOCHSECONDS ))"
}

while :; do
  wait_for_next_grid_time
  printf 'tick %(%H:%M %Z)T\n' "$EPOCHSECONDS"
done
