#!/bin/bash
set -euo pipefail
# Same main stages as DZ2 for both versions; 60-second pairs at 40/45/50.
for scenario in mixed heavy; do
  for rate in 20 40 45 50 60 65 70 80 100 140; do
    for version in before after; do
      bash run_stage.sh "$version" "$scenario" "$rate" 30s
    done
  done
  for rate in 40 45 50; do
    for version in before after; do
      bash run_stage.sh "$version" "$scenario" "$rate" 60s "${version}_${scenario}_${rate}_60s"
    done
  done
done
