#!/bin/sh
set -eu
cd "$(dirname "$0")"
test -s config/plc.json || { echo "Missing config/plc.json"; exit 1; }
umask 077
mkdir -p results
file=results/$(date -u +%Y%m%dT%H%M%SZ)-$$.jsonl
echo "Output: $file"
rc=0
docker compose --profile field run --no-deps --rm -T reader >"$file" || rc=$?
tail -n 3 "$file"
exit "$rc"
