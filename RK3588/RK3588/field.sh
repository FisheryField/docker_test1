#!/bin/sh
set -eu
cd "$(dirname "$0")"
test -s config/plc.json || { echo "Missing config/plc.json"; exit 1; }
# 时钟检查：无 RTC 的板子开机可能是 1970 年，NTP 同步前证书校验必失败
year=$(date -u +%Y)
[ "$year" -ge 2020 ] || { echo "FAIL: system clock year=$year — sync NTP before field run"; exit 1; }
umask 077
mkdir -p results
# 结果保留期（默认 7 天，可用 RESULTS_RETENTION_DAYS 覆盖）
find results -name '*.jsonl' -mtime +"${RESULTS_RETENTION_DAYS:-7}" -delete 2>/dev/null || true
file=results/$(date -u +%Y%m%dT%H%M%SZ)-$$.jsonl
echo "Output: $file"
rc=0
docker compose --profile field run --no-deps --rm -T reader >"$file" || rc=$?
tail -n 3 "$file"
exit "$rc"
