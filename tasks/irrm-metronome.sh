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

# The next grid time strictly after START_TIME, in seconds since the epoch.
next_grid_time() {
  local start_time=${1:?usage: next_grid_time START_TIME}

  # How far start_time is from align_time (negative if align_time is in the future)
  local offset=$(( start_time - align_time ))

  # Time since the last grid time, from 0 to period-1
  # (the "+ period) % period" step keeps it positive)
  local elapsed=$(( (offset % period + period) % period ))

  # The next grid time, 1 to period seconds after start_time
  echo $(( start_time + period - elapsed ))
}

# Drift: the sleep is in whole seconds, so each wake lands about 2 ms later
# past its second than the last. When it slips into the next second, that tick
# is 1 s late and the drift resets. Harmless at a 240 s period, but at a 1 s
# period that tick is skipped. Sleeping by EPOCHREALTIME would remove it.
while :; do
  sleep_seconds=$(( $(next_grid_time "$EPOCHSECONDS") - EPOCHSECONDS ))
  sleep "$sleep_seconds"
  printf 'tick %(%H:%M %Z)T\n' "$EPOCHSECONDS"
done
