@echo off
REM ---------------------------------------------------------------
REM  AGV Monitor - start the dashboard on this Windows laptop.
REM  Double-click this file.  Stop it with Ctrl+C or close the window.
REM
REM    run_local.bat            -> replays the real BMS recording (30 Nov)
REM    run_local.bat simulate   -> simulated battery (drives + charges)
REM ---------------------------------------------------------------
cd /d "%~dp0backend"

if not exist ".venv\Scripts\python.exe" (
  echo First start: creating the Python environment, this takes about 1 minute...
  python -m venv .venv || goto :error
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :error
)

set "AGV_SOURCE=%~1"
if "%AGV_SOURCE%"=="" set "AGV_SOURCE=replay"
set "AGV_REPLAY_FILE=..\sample-data\bms_2026-11-30_sample.log"
set "AGV_HOST=127.0.0.1"
set "AGV_PORT=8080"

echo.
echo   Dashboard:  http://localhost:8080      (data source: %AGV_SOURCE%)
echo   Stop:       Ctrl+C
echo.
start "" cmd /c "timeout /t 4 /nobreak >nul & start http://localhost:8080"
".venv\Scripts\python.exe" -m app
if errorlevel 1 (
  echo.
  echo The server stopped with an error. Is another program already using port 8080?
  pause
)
goto :eof

:error
echo.
echo Something went wrong. Is Python installed and on the PATH?  Try:  python --version
pause
