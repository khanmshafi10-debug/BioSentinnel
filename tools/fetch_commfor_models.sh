#!/usr/bin/env bash
# Community Forensics AI-image detectors (MIT): original CVPR 2025 weights and two 2026 fine-tunes. Resumable.
cd "$(dirname "$0")/.." || exit 1
mkdir -p logs weights_image
exec >>logs/fetch_image_models.log 2>&1
source <(sed -n '/^fetch()/,/^}/p' tools/fetch_image_models.sh)
echo "=== $(date '+%F %T') commfor start"
fetch Thermostatic/community-forensics-low-quality-detector-2026-08 6fca3e7f4365363ee5c0fdb1a17d73917d54413d \
  weights_image/commfor_lowq config.json calibrator.json model.safetensors
fetch Thermostatic/community-forensics-frontier-detector-2026-08 16db135220b318d811b207db576d90368980b595 \
  weights_image/commfor_frontier config.json calibrator.json model.safetensors
fetch OwensLab/commfor-model-384 6076002bf0d9dd37537f965ee2f06f826c333b61 weights_image/commfor_orig \
  config.json model.safetensors
echo COMMFOR_DONE
