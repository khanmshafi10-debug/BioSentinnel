@echo off
REM DeepFake-Sentinel - one-time setup on Windows (run from this folder in Command Prompt).
REM Needs: Python 3.10-3.12 on PATH ("py" launcher), an NVIDIA GPU driver (for CUDA), internet.
setlocal

where py >nul 2>nul || (echo Python launcher "py" not found. Install Python 3.11 from python.org and tick "Add to PATH". & exit /b 1)
where ffmpeg >nul 2>nul || (
  echo ffmpeg not found - installing with winget...
  winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
  echo If ffmpeg is still not found after this, close and reopen Command Prompt and re-run setup_windows.bat.
)

if not exist .venv (py -3 -m venv .venv || exit /b 1)
call .venv\Scripts\activate.bat || exit /b 1
python -m pip install --upgrade pip || exit /b 1

REM CUDA 12.1 build of PyTorch. For CPU only, remove the --index-url part.
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121 || exit /b 1
pip install -r requirements.txt || exit /b 1
REM facenet-pytorch pins an old torch in its metadata; install it without dependencies.
pip install facenet-pytorch --no-deps || exit /b 1
REM invisible-watermark would replace opencv-python-headless with opencv-python; install it without dependencies.
pip install invisible-watermark --no-deps || exit /b 1
pip install pillow tqdm || exit /b 1

echo.
python -c "import torch; print('torch', torch.__version__, '| CUDA available:', torch.cuda.is_available(), '|', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'no GPU found')"
echo.
echo Setup done. Next:  .venv\Scripts\activate  then  python -m pytest -q  then  python scripts\smoke_test.py
endlocal
