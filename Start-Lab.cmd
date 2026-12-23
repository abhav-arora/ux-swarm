@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "LITELLM_LOCAL_MODEL_COST_MAP=True"
set "PYTHONPATH=%CD%\src"
if not exist ".env" copy /-Y ".env.example" ".env" >nul
if not exist ".venv\Scripts\python.exe" (
    uv sync --frozen || goto fail
)
set "OPEN_BROWSER=--open"
if /I "%~1"=="--no-open" set "OPEN_BROWSER="
".venv\Scripts\python.exe" -m lab --serve %OPEN_BROWSER%
if errorlevel 1 goto fail
exit /b 0
:fail
echo Could not start the dashboard. Check Chrome and run uv sync --frozen if dependencies are missing.
pause
exit /b 1
