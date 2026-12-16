#!/usr/bin/env bash
# irrm-tick.sh: print one "tick" line on stdout at each tick time, forever.
#
# Tick n is due at T0 + n * EVERY (n = 0, 1, 2, ...). Every tick time is
# computed from T0, never from the previous tick, so the ticks do not drift.
# All times are whole epoch seconds. The script keeps no state and never ends
# on its own; whoever runs it stops it and, if needed, starts it again with the
# same --t0 and --every, and --after set to the last tick's time.
#
# Usage:
#   irrm-tick.sh --t0 EPOCH --every SECONDS [--after EPOCH]
#
#   --t0     Time of tick 0. Required.
#   --every  Seconds between ticks. Required.
#   --after  Emit only ticks later than this. If some of them are already due
#            at start, emit the latest of them at once and skip the older ones.
#            Default: T0 - 1.
#
# Output: one line per tick, "tick <n> <time>".
# Errors go to stderr with exit code 2.

set -euo pipefail

t0="" every="" after=""

die() { echo "irrm-tick: $*" >&2; exit 2; }
int() { [[ "$2" =~ ^[0-9]+$ ]] || die "$1 must be a whole number"; }

while (( $# )); do
  (( $# >= 2 )) || die "$1 needs a value"
  case "$1" in
    --t0)    t0="$2" ;;
    --every) every="$2" ;;
    --after) after="$2" ;;
    *) die "unknown argument: $1" ;;
  esac
  shift 2
done

int --t0 "$t0"; int --every "$every"
(( every > 0 )) || die "--every must be above 0"
if [[ -n "$after" ]]; then int --after "$after"; else after=$(( t0 - 1 )); fi

# Latest tick already due (-1 if none), and first tick later than --after.
due=-1
(( EPOCHSECONDS >= t0 )) && due=$(( (EPOCHSECONDS - t0) / every ))
first=0
(( after >= t0 )) && first=$(( (after - t0) / every + 1 ))

if (( due >= first )); then next=$due
elif (( due + 1 > first )); then next=$(( due + 1 ))
else next=$first
fi

while :; do
  target=$(( t0 + next * every ))
  while (( EPOCHSECONDS < target )); do sleep $(( target - EPOCHSECONDS )); done
  echo "tick $next $target"
  next=$(( next + 1 ))
done
