#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
: "${HHS_DATA_ROOT:?Set HHS_DATA_ROOT to the existing directory containing the four downloaded HHS Parquet files}"
case "$HHS_DATA_ROOT" in /*) ;; *) echo 'HHS_DATA_ROOT must be absolute' >&2; exit 1;; esac
[ -d "$HHS_DATA_ROOT" ] || { echo 'HHS_DATA_ROOT does not exist' >&2; exit 1; }
[ -z "$(git status --porcelain --untracked-files=normal)" ] || { echo 'Commit changes before starting: provenance must identify the code being run' >&2; exit 1; }
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-fraud-buster-real-demo}"
export FRAUD_BUSTER_PORT="${FRAUD_BUSTER_PORT:-8181}"
export FRAUD_BUSTER_BUILD_COMMIT="$(git rev-parse HEAD)"
docker compose -f compose.yaml -f deploy/compose.raw.yaml -f deploy/compose.real-demo.yaml up --build -d --wait --wait-timeout 600
printf 'Real HHS demo: http://127.0.0.1:%s\n' "$FRAUD_BUSTER_PORT"
