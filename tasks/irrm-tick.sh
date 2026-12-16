#!/usr/bin/env bash
# irrm-tick.sh MINUTES
# Print "tick <epoch seconds>" every MINUTES minutes, at the top of the minute.
set -euo pipefail

minutes=${1:?usage: irrm-tick.sh MINUTES}
period=$(( minutes * 60 ))

while :; do
  echo "tick $EPOCHSECONDS"
  sleep $(( period - EPOCHSECONDS % period ))
done
