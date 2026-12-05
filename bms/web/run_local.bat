@echo off
REM ---------------------------------------------------------------
REM  AGV BMS dashboard - test on a Windows laptop WITHOUT the AGV.
REM  Replays 5 minutes of real recorded data (web\sample).
REM  Double-click this file, then open  http://localhost:8080
REM  Stop with Ctrl+C or close the window.
REM ---------------------------------------------------------------
cd /d "%~dp0.."
echo.
echo   Dashboard:  http://localhost:8080     (replay of recorded data)
echo   Stop:       Ctrl+C
echo.
start "" cmd /c "timeout /t 3 /nobreak >nul & start http://localhost:8080"
python web\server.py --replay web\sample\decoded_sample.jsonl --host 127.0.0.1 --port 8080
if errorlevel 1 (
  echo.
  echo The server stopped with an error. Is Python installed? Is port 8080 already in use?
  pause
)
