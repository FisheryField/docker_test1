#!/bin/sh
set -eu
cd "$(dirname "$0")"
test "$(uname -m)" = aarch64 || { echo "Expected aarch64"; exit 1; }
docker compose version
docker compose --profile field --profile legacy config -q
docker image inspect rk-kossi-reader:1 --format '{{.Os}}/{{.Architecture}} {{.Id}}'
docker compose run --rm -T demo
