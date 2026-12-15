@echo off
REM Starts the API (port 8000) and the Streamlit portal (port 8501). Needs trained weights in .\weights
call .venv\Scripts\activate.bat || (echo Run setup_windows.bat first. & exit /b 1)
if not exist weights\visual.pt if not exist weights\pulse.pt if not exist weights\audio.pt (
  echo No trained weights found in .\weights - train first, see README.md. The API would report "degraded".
  exit /b 1
)
set SENTINEL_WEIGHTS=weights
set SENTINEL_API_URL=http://localhost:8000
start "Sentinel API" cmd /k ".venv\Scripts\activate.bat && uvicorn api.main:app --port 8000"
timeout /t 8 >nul
start "Sentinel Portal" cmd /k ".venv\Scripts\activate.bat && streamlit run app\streamlit_app.py"
echo Portal: http://localhost:8501   API health: http://localhost:8000/health
