#!/usr/bin/env bash
# irrm-tick.sh: print one "tick" line on stdout at each scheduled loop time.
#
# Tick n falls at exactly T0 + n * EVERY seconds (n = 0, 1, 2, ...). Every tick
# time is computed from T0, never from the previous tick, so the schedule does
# not drift and has no jitter. The main thread reads stdout as an event stream
# (in Claude Code, the Monitor tool) and runs one loop per tick line.
#
# A watch on this script has a maximum lifetime, so the script ends itself
# before then and the main thread starts it again with the same arguments. The
# state file remembers the last tick emitted, so a restart never repeats a tick
# and keeps the same grid.
#
# Usage:
#   irrm-tick.sh [--t0 TIME] [--every SECONDS] [--for SECONDS]
#                [--grace SECONDS] [--state FILE]
#
#   --t0     First tick, in any form `date -d` accepts, read in $TZ.
#            Default: 06:30 today (TZ defaults to America/Los_Angeles).
#   --every  Seconds between ticks. Default: 240.
#   --for    Run for at most this many seconds, then end. Keep it below the
#            watch's timeout. Default: 1680 (28 minutes).
#   --grace  At start, a tick that is at most this many seconds overdue and
#            was not emitted yet is emitted at once, so a ticker started just
#            after a tick time still fires it. On a restart, older ones are
#            reported as missed. Default: 60.
#   --state  File that holds the index of the last tick emitted.
#            Default: /tmp/irrm-tick-<T0 epoch>-<EVERY>.last
#
# Output, one line per event:
#   tick <n> <scheduled time, ISO 8601>          a loop is due now
#   tick <n> <scheduled time, ISO 8601> last     same, and the script now ends
#   rearm                                        no tick before --for ran out;
#                                                the script now ends
#   missed <first>-<last>                        ticks skipped while no script
#                                                was running
# A tick emitted more than a second late, at start, ends in "late=<s>s".
# Errors go to stderr with a non-zero exit code.

set -euo pipefail
export TZ="${TZ:-America/Los_Angeles}"

t0_arg="06:30"
every=240
lifetime=1680
grace=60
state=""

die() { echo "irrm-tick: $*" >&2; exit 2; }

while (( $# )); do
  case "$1" in
    --t0)    t0_arg="${2:?}"; shift 2 ;;
    --every) every="${2:?}"; shift 2 ;;
    --for)   lifetime="${2:?}"; shift 2 ;;
    --grace) grace="${2:?}"; shift 2 ;;
    --state) state="${2:?}"; shift 2 ;;
    -h|--help) sed -n '2,/^$/s/^# \{0,1\}//p' "$0"; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

for v in every lifetime grace; do
  [[ "${!v}" =~ ^[0-9]+$ ]] || die "--${v/lifetime/for} must be a whole number of seconds"
done
(( every > 0 )) || die "--every must be greater than 0"

t0=$(date -d "$t0_arg" +%s) || die "cannot read --t0: $t0_arg"
state="${state:-/tmp/irrm-tick-${t0}-${every}.last}"

NS=1000000000
now_ns() { date +%s%N; }
iso() { date -d "@$1" +%FT%T%:z; }

# Sleep until the epoch time in nanoseconds $1. Re-check after waking, so an
# early wake-up never emits a tick ahead of time.
sleep_until_ns() {
  local d
  while d=$(( $1 - $(now_ns) )); (( d > 0 )); do
    sleep "$(printf '%d.%09d' $(( d / NS )) $(( d % NS )))"
  done
}

start=$(now_ns)
deadline=$(( start + lifetime * NS ))
t0_ns=$(( t0 * NS ))
every_ns=$(( every * NS ))

last=-1
if [[ -s "$state" ]]; then
  read -r last < "$state" || true
  [[ "$last" =~ ^-?[0-9]+$ ]] || last=-1
fi

# The latest tick at or before now, or -1 before T0.
if (( start >= t0_ns )); then due=$(( (start - t0_ns) / every_ns )); else due=-1; fi

next=$(( due + 1 ))
late_ns=0
if (( due >= 0 && due > last )); then
  late_ns=$(( start - (t0_ns + due * every_ns) ))
  if (( late_ns <= grace * NS )); then next=$due; fi
fi
(( next > last )) || next=$(( last + 1 ))
if (( last >= 0 && next - 1 > last )); then
  echo "missed $(( last + 1 ))-$(( next - 1 ))"
fi

while :; do
  target=$(( t0_ns + next * every_ns ))
  if (( target > deadline )); then
    sleep_until_ns "$deadline"
    echo "rearm"
    exit 0
  fi
  sleep_until_ns "$target"

  line="tick $next $(iso $(( target / NS )))"
  lag=$(( $(now_ns) - target ))
  (( lag > NS )) && line+=" late=$(( lag / NS ))s"
  ending=0
  (( t0_ns + (next + 1) * every_ns > deadline )) && { line+=" last"; ending=1; }

  echo "$line"
  printf '%s\n' "$next" > "$state.tmp" && mv -f "$state.tmp" "$state"
  (( ending )) && exit 0
  next=$(( next + 1 ))
done
