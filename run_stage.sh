#!/bin/bash
set -euo pipefail
# usage: bash run_stage.sh before|after mixed|heavy 40 30s [label]
VERSION=$1; SCENARIO=$2; RATE=$3; DURATION=$4; LABEL=${5:-${VERSION}_${SCENARIO}_${RATE}}
[ "$VERSION" = before ] || [ "$VERSION" = after ]
[ "$SCENARIO" = mixed ] || [ "$SCENARIO" = heavy ]
mkdir -p "results/$LABEL"
if [ "$VERSION" = after ]; then CACHE=1; else CACHE=0; fi
CACHE_ENABLED=$CACHE SQL_LOG=0 docker compose up -d --wait db api
docker compose exec -T api python -m app.setup_db working >"results/$LABEL/seed.txt"
if [ "$CACHE" = 1 ]; then docker compose exec -T api python -m app.indexes; fi
docker compose restart api >/dev/null
until curl -fsS http://localhost:20813/health >/dev/null 2>&1; do sleep 1; done
# Identical 10-second warm-up at 10 RPS. The pure heavy scenario is also measured separately.
docker compose --profile load run --rm -T -e BASE_URL=http://api:8000 -e MODE=warm -e RPS=10 -e DURATION=10s -e SUMMARY_FILE="/results/$LABEL/warm.json" k6 run "$SCENARIO.js" >"results/$LABEL/warm.txt" 2>&1 || [ "$?" = 99 ]
(
  while true; do
    date -u +%FT%TZ
    docker stats --no-stream --format '{{.Name}} {{.CPUPerc}} {{.MemUsage}}' karina_dz3-api-1 karina_dz3-db-1
    sleep 1
  done
) >"results/$LABEL/resources.txt" 2>&1 &
MON=$!
trap 'kill "$MON" 2>/dev/null || true' EXIT
set +e
docker compose --profile load run --rm -T -e BASE_URL=http://api:8000 -e MODE=open -e RPS="$RATE" -e DURATION="$DURATION" -e STAGE="$LABEL" -e SUMMARY_FILE="/results/$LABEL/summary.json" k6 run --out "json=/results/$LABEL/raw.jsonl" "$SCENARIO.js" | tee "results/$LABEL/console.txt"
CODE=${PIPESTATUS[0]}
set -e
kill "$MON" 2>/dev/null || true
trap - EXIT
[ "$CODE" = 0 ] || [ "$CODE" = 99 ]
python3 load/summary.py "$LABEL" "$VERSION" "$SCENARIO" "$RATE" "$DURATION"
