#!/usr/bin/env bash
# Downloads the candidate AI-image detectors (pinned revisions, resumable) into weights_image/<name>/.
# Usage: bash tools/fetch_image_models.sh   (Git Bash). Log: logs/fetch_image_models.log
cd "$(dirname "$0")/.." || exit 1
mkdir -p logs weights_image
exec >>logs/fetch_image_models.log 2>&1
echo "=== $(date '+%F %T') start"

fetch() {  # fetch <repo> <revision> <dest-dir> <files...>
  local repo=$1 rev=$2 dest=$3; shift 3
  mkdir -p "$dest"
  for f in "$@"; do
    local url="https://huggingface.co/$repo/resolve/$rev/$f" out="$dest/$f"
    for i in $(seq 1 500); do
      local total
      total=$(curl -sIL --connect-timeout 20 "$url" | tr -d '\r' | awk 'tolower($1)=="content-length:"{n=$2} END{print n}')
      local size
      size=$(stat -c %s "$out" 2>/dev/null || echo 0)
      if [ -n "$total" ] && [ "$size" -ge "$total" ]; then echo "ok $repo/$f ($size bytes)"; break; fi
      [ -z "$total" ] && { echo "no connection, waiting"; sleep 30; continue; }
      echo "$(date '+%T') $repo/$f attempt $i: $((size / 1048576)) of $((total / 1048576)) MiB"
      curl -sS -L -C - --connect-timeout 20 --speed-limit 1000 --speed-time 60 -o "$out" "$url" || sleep 15
    done
  done
}

fetch Ateeqq/ai-vs-human-image-detector 60e82406916921b823616bee33397baab38af3f0 weights_image/siglip \
  config.json preprocessor_config.json model.safetensors
fetch haywoodsloan/ai-image-detector-deploy 4ae1822603cb1ec980c217cfde1ef1b8e0477a16 weights_image/swinv2 \
  config.json preprocessor_config.json model.safetensors
echo FETCH_DONE
