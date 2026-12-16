#!/usr/bin/env bash
# irrm-tick.sh: print one "tick" line on stdout at each tick time.
#
# Tick n falls at exactly T0 + n * EVERY seconds (n = 0, 1, 2, ...). Every tick
# time is computed from T0, never from the previous tick, so the ticks do not
# drift and have no jitter. The script knows nothing else: no market hours, no
# time zone, no files. It keeps no state.
#
# A watch on a running command may have a maximum lifetime, so the script ends
# itself after --for seconds. To keep ticking, start it again with the same
# --t0 and --every, and --after set to the last tick line's time: the grid is
# the same, and no tick is repeated.
#
# Usage:
#   irrm-tick.sh --t0 TIME --every SECONDS [--after TIME] [--for SECONDS]
#
#   --t0     The time of tick 0, in any form `date -d` accepts, for example
#            @1765895400 or 2026-12-16T06:30:00-08:00. Required.
#   --every  Seconds between ticks. Required.
#   --after  Emit only ticks later than this time. If one or more of those are
#            already due when the script starts, it emits the latest of them at
#            once and skips the older ones. Default: just before T0.
#   --for    End after this many seconds. Default: 1680 (28 minutes).
#
# Output, one line per event:
#   tick <n> <time, ISO 8601>         tick n is due now
#   tick <n> <time, ISO 8601> last    same, and the script now ends
#   rearm                             no tick fell within --for; the script
#                                     now ends
# Errors go to stderr with exit code 2.

set -euo pipefail

t0_arg=""
every=""
after_arg=""
lifetime=1680

die() { echo "irrm-tick: $*" >&2; exit 2; }

while (( $# )); do
  case "$1" in
    --t0)    t0_arg="${2:?}"; shift 2 ;;
    --every) every="${2:?}"; shift 2 ;;
    --after) after_arg="${2:?}"; shift 2 ;;
    --for)   lifetime="${2:?}"; shift 2 ;;
    -h|--help) sed -n '2,/^$/s/^# \{0,1\}//p' "$0"; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

[[ -n "$t0_arg" ]] || die "--t0 is required"
[[ "$every" =~ ^[0-9]+$ ]] && (( every > 0 )) || die "--every must be a whole number of seconds, above 0"
[[ "$lifetime" =~ ^[0-9]+$ ]] || die "--for must be a whole number of seconds"

NS=1000000000
epoch() { date -d "$1" +%s 2>/dev/null || die "cannot read time: $1"; }
t0=$(epoch "$t0_arg")
t0_ns=$(( t0 * NS ))
every_ns=$(( every * NS ))
if [[ -n "$after_arg" ]]; then
  after=$(epoch "$after_arg")
  after_ns=$(( after * NS ))
else
  after_ns=$(( t0_ns - 1 ))
fi

now_ns() { date +%s%N; }

# Sleep until the epoch time in nanoseconds $1. Re-check after waking, so an
# early wake-up never emits a tick ahead of time.
sleep_until_ns() {
  local d
  while d=$(( $1 - $(now_ns) )); (( d > 0 )); do
    sleep "$(printf '%d.%09d' $(( d / NS )) $(( d % NS )))"
  done
}

# Index of the latest tick at or before epoch-ns $1 (-1 before T0).
tick_at_or_before() {
  if (( $1 < t0_ns )); then echo -1; else echo $(( ($1 - t0_ns) / every_ns )); fi
}

start=$(now_ns)
deadline=$(( start + lifetime * NS ))

# First tick to emit: the latest one already due, if it is later than --after;
# otherwise the first one later than both --after and now.
due=$(tick_at_or_before "$start")
first_after=$(( $(tick_at_or_before "$after_ns") + 1 ))
if (( due >= first_after )); then next=$due; else next=$(( due + 1 > first_after ? due + 1 : first_after )); fi

while :; do
  target=$(( t0_ns + next * every_ns ))
  if (( target > deadline )); then
    sleep_until_ns "$deadline"
    echo "rearm"
    exit 0
  fi
  sleep_until_ns "$target"

  line="tick $next $(date -d "@$(( target / NS ))" +%FT%T%:z)"
  if (( t0_ns + (next + 1) * every_ns > deadline )); then
    echo "$line last"
    exit 0
  fi
  echo "$line"
  next=$(( next + 1 ))
done
