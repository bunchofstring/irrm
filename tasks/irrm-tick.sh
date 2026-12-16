#!/usr/bin/env bash
# irrm-tick.sh MINUTES
# Print "tick <epoch seconds>" every MINUTES minutes, at the top of the minute.
set -euo pipefail

period=$(( ${1:?usage: irrm-tick.sh MINUTES} * 60 ))

while :; do
  sleep $(( period - EPOCHSECONDS % period ))
  echo "tick $EPOCHSECONDS"
done
