#!/usr/bin/env bash
# irrm-tick.sh: print one "tick" line on stdout at each tick time.
#
# Tick n is due at T0 + n * EVERY (n = 0, 1, 2, ...). Every tick time is
# computed from T0, never from the previous tick, so the ticks do not drift.
# All times are whole epoch seconds. The script keeps no state.
#
# The script ends itself after --for seconds. To keep ticking, start it again
# with the same --t0 and --every, and --after set to the last tick's time.
#
# Usage:
#   irrm-tick.sh --t0 EPOCH --every SECONDS [--after EPOCH] [--for SECONDS]
#
#   --t0     Time of tick 0. Required.
#   --every  Seconds between ticks. Required.
#   --after  Emit only ticks later than this. If some of them are already due
#            at start, emit the latest of them at once and skip the older ones.
#            Default: T0 - 1.
#   --for    End after this many seconds. Default: 1680 (28 minutes).
#
# Output, one line per event:
#   tick <n> <time>         tick n is due now
#   tick <n> <time> last    same, and the script now ends
#   rearm                   no tick fell within --for; the script now ends
# Errors go to stderr with exit code 2.

set -euo pipefail

t0="" every="" after="" lifetime=1680

die() { echo "irrm-tick: $*" >&2; exit 2; }
int() { [[ "$2" =~ ^[0-9]+$ ]] || die "$1 must be a whole number"; }

while (( $# )); do
  (( $# >= 2 )) || die "$1 needs a value"
  case "$1" in
    --t0)    t0="$2" ;;
    --every) every="$2" ;;
    --after) after="$2" ;;
    --for)   lifetime="$2" ;;
    *) die "unknown argument: $1" ;;
  esac
  shift 2
done

int --t0 "$t0"; int --every "$every"; int --for "$lifetime"
(( every > 0 )) || die "--every must be above 0"
if [[ -n "$after" ]]; then int --after "$after"; else after=$(( t0 - 1 )); fi

deadline=$(( EPOCHSECONDS + lifetime ))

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
  if (( target > deadline )); then
    while (( EPOCHSECONDS < deadline )); do sleep $(( deadline - EPOCHSECONDS )); done
    echo "rearm"
    exit 0
  fi
  while (( EPOCHSECONDS < target )); do sleep $(( target - EPOCHSECONDS )); done

  if (( target + every > deadline )); then
    echo "tick $next $target last"
    exit 0
  fi
  echo "tick $next $target"
  next=$(( next + 1 ))
done
