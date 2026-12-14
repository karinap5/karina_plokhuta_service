#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p results/scale
# Isolated DB/containers. Existing DZ3 results and volumes are preserved.
# Both one and two instance trials use nginx, same SQL indexes, seeded workload, and warm cache.
# No POST/DELETE allowed at the balancer: caches are local to their processes.
dc() { docker compose -f compose.scale.yaml "$@"; }
docker info --format 'Docker VM: {{.NCPU}} CPU, {{.MemTotal}} bytes memory'
docker compose stop api db >/dev/null
dc up -d --build --wait db api
dc exec -T api python -m app.setup_db working | tee results/scale/seed.txt
dc exec -T api python -m app.indexes
rates=("$@"); [[ ${#rates[@]} -gt 0 ]] || rates=(140 220)
for rate in "${rates[@]}"; do
  [[ "$rate" =~ ^[0-9]+$ ]] || exit 2
  for replicas in 1 2; do
    label="scale_${replicas}_${rate}"
    mkdir -p "results/scale/$label"
    export LB_CONFIG=one.conf
    dc --profile two stop lb api2 >/dev/null
    dc restart api >/dev/null
    dc up -d --wait api
    if [[ "$replicas" = 2 ]]; then
      export LB_CONFIG=two.conf
      dc --profile two up -d --wait api2
    fi
    dc up -d --force-recreate --wait lb
    url=http://localhost:20814
    for i in {1..30}; do curl -fsS "$url/health" >/dev/null 2>&1 && break; sleep 1; done
    echo "=== $label | same target $rate RPS / 30 s ==="
    dc --profile two ps | tee "results/scale/$label/containers.txt"
    for i in {1..8}; do curl -fsS -D - -o /dev/null "$url/health" | grep -i '^X-Upstream:'; done | tee "results/scale/$label/distribution.txt"
    dc --profile load run --rm -T -e BASE_URL=http://lb:8080 -e MODE=warm -e RPS=10 -e DURATION=10s -e SUMMARY_FILE="/results/$label/warm.json" k6 run heavy.js >"results/scale/$label/warm.txt" 2>&1 || [[ "$?" = 99 ]]
    begin=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    containers=(karina_dz3_scale-api-1 karina_dz3_scale-db-1 karina_dz3_scale-lb-1)
    [[ "$replicas" = 1 ]] || containers+=(karina_dz3_scale-api2-1)
    (while true; do date -u +%FT%TZ; docker stats --no-stream --format '{{.Name}} {{.CPUPerc}} {{.MemUsage}}' "${containers[@]}"; sleep 1; done) >"results/scale/$label/resources.txt" 2>&1 &
    mon=$!; trap 'kill "$mon" 2>/dev/null || true' EXIT
    set +e
    dc --profile load run --rm -T -e BASE_URL=http://lb:8080 -e MODE=open -e RPS="$rate" -e DURATION=30s -e STAGE="$label" -e SUMMARY_FILE="/results/$label/summary.json" k6 run --out "json=/results/$label/raw.jsonl" heavy.js 2>&1 | tee "results/scale/$label/console.txt"
    code=${PIPESTATUS[0]}
    set -e
    kill "$mon" 2>/dev/null || true; wait "$mon" 2>/dev/null || true; trap - EXIT
    [[ "$code" = 0 || "$code" = 99 ]]
    dc logs --no-color --since "$begin" lb >"results/scale/$label/upstreams.txt"
    python3 scale/summary.py "$label" "$replicas" "$rate" 30s
    sleep 3
  done
done
echo "=== итог 1 против 2 ==="
cat results/scale/comparison.csv
dc --profile two stop lb api api2 db >/dev/null
