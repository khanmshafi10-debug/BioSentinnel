#!/usr/bin/env bash
# Installs the DeepFake-Sentinel Python environment on a slow or unstable connection.
#
#   Phase A  CPU build of PyTorch (206 MB) + all requirements -> the API can start (sentinel_service.bat).
#   Phase B  CUDA build of PyTorch (2.5 GB), downloaded with resume and SHA-256 check, then swapped in
#            while the API is paused -> full GPU speed.
#
# Safe to run again at any time: finished steps are skipped and the big download resumes.
# Log: logs/setup.log     Run:  bash tools/install_backend.sh   (Git Bash)
cd "$(dirname "$0")/.." || exit 1
mkdir -p logs .setup_cache
exec >>logs/setup.log 2>&1
echo "=================== $(date '+%F %T') install_backend.sh start"

LOCK=.setup_cache/install.lock
if ! mkdir "$LOCK" 2>/dev/null; then echo "another install is already running ($LOCK) - exiting"; exit 0; fi
trap 'rmdir "$LOCK" 2>/dev/null; rm -f logs/api_pause.flag' EXIT

BASE_PY="$(cygpath -u "${LOCALAPPDATA:-$USERPROFILE/AppData/Local}")/Programs/Python/Python311/python.exe"
PY=".venv/Scripts/python.exe"
PIP="$PY -m pip install --retries 30 --timeout 60 --progress-bar off --disable-pip-version-check"
TORCH=2.6.0
VISION=0.21.0
CUDA=cu124
WHEEL=".setup_cache/torch-${TORCH}+${CUDA}-cp311-cp311-win_amd64.whl"
WHEEL_URL="https://download-r2.pytorch.org/whl/${CUDA}/torch-${TORCH}%2B${CUDA}-cp311-cp311-win_amd64.whl"
WHEEL_SHA=6a1fb2714e9323f11edb6e8abf7aad5f79e45ad25c081cde87681a18d99c29eb

retry() {  # retry <attempts> <command...>
  local n=$1; shift
  for i in $(seq 1 "$n"); do "$@" && return 0; echo "-- attempt $i failed, retrying in 15 s: $*"; sleep 15; done
  return 1
}
has() { $PY -c "import $1" >/dev/null 2>&1; }
torch_build() { $PY -c "import torch; print(torch.__version__)" 2>/dev/null; }

# ---------------------------------------------------------------- Phase A: working environment (CPU)
touch logs/api_pause.flag                       # sentinel_service.bat waits while this exists
[ -x "$PY" ] || "$BASE_PY" -m venv .venv || { echo "FAILED: could not create .venv"; exit 1; }
if ! has torch; then
  echo "== A1 torch (CPU build)"
  retry 20 $PIP "torch==${TORCH}" "torchvision==${VISION}" --index-url https://download.pytorch.org/whl/cpu \
    || { echo "FAILED: torch CPU"; exit 1; }
fi
if ! has fastapi || ! has uvicorn || ! has cv2 || ! has timm || ! has c2pa || ! has streamlit; then
  echo "== A2 requirements.txt"
  retry 20 $PIP -r requirements.txt || { echo "FAILED: requirements"; exit 1; }
fi
has facenet_pytorch || retry 20 $PIP facenet-pytorch --no-deps
has imwatermark || retry 20 $PIP invisible-watermark --no-deps
{ has PIL && has tqdm; } || retry 20 $PIP pillow tqdm
rm -f logs/api_pause.flag
echo "== Phase A done: torch $(torch_build)"
echo PHASE_A_DONE

# ---------------------------------------------------------------- Phase B: GPU build
case "$(torch_build)" in *"+${CUDA}") echo "GPU build already installed"; echo SETUP_DONE; exit 0;; esac
command -v nvidia-smi >/dev/null 2>&1 || { echo "no NVIDIA GPU found - staying on the CPU build"; echo SETUP_DONE; exit 0; }

sha_ok() { [ -f "$WHEEL" ] && [ "$(sha256sum "$WHEEL" | cut -d' ' -f1)" = "$WHEEL_SHA" ]; }
echo "== B1 download CUDA wheel (about 2.5 GB, resumable)"
for i in $(seq 1 2000); do
  total=$(curl -sIL --connect-timeout 20 "$WHEEL_URL" | tr -d '\r' | awk 'tolower($1)=="content-length:"{n=$2} END{print n}')
  size=$(stat -c %s "$WHEEL" 2>/dev/null || echo 0)
  if [ -z "$total" ]; then echo "-- $(date '+%T') no connection, waiting"; sleep 30; continue; fi
  if [ "$size" -ge "$total" ]; then sha_ok && break; echo "checksum mismatch - downloading again"; rm -f "$WHEEL"; continue; fi
  echo "-- $(date '+%T') attempt $i, $((size / 1048576)) of $((total / 1048576)) MiB"
  curl -sS -L -C - --connect-timeout 20 --speed-limit 1000 --speed-time 60 -o "$WHEEL" "$WHEEL_URL" || sleep 15
done
sha_ok || { echo "FAILED: CUDA wheel download"; exit 1; }
echo "== B2 wheel verified, swapping it in (API paused)"

touch logs/api_pause.flag                       # sentinel_service.bat waits while this exists
powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { \$_.CommandLine -match 'uvicorn api\.main:app' } | ForEach-Object { Stop-Process -Id \$_.ProcessId -Force }"
sleep 4
if retry 5 $PIP "$WHEEL" && retry 20 $PIP --force-reinstall --no-deps "torchvision==${VISION}" --index-url "https://download.pytorch.org/whl/${CUDA}"; then
  $PY -c "import torch; print('torch', torch.__version__, '| CUDA available:', torch.cuda.is_available(), '|', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'no GPU')"
  rm -f "$WHEEL"
  echo SETUP_DONE
else
  echo "FAILED: GPU swap - restoring the CPU build"
  retry 20 $PIP --force-reinstall --no-deps "torch==${TORCH}" "torchvision==${VISION}" --index-url https://download.pytorch.org/whl/cpu
fi
rm -f logs/api_pause.flag
