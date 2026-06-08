@echo off
chcp 65001 >nul
title Shuttle Scheduler

echo ==========================================
echo   Shuttle Scheduler - Starting...
echo ==========================================
echo.

echo Starting server on port 8001...
cd /d "%~dp0backend"
start "ShuttleScheduler" cmd /c "python -m uvicorn app.main:app --host 0.0.0.0 --port 8001"

timeout /t 3 /nobreak >nul
start http://localhost:8001

echo.
echo ==========================================
echo   Open: http://localhost:8001
echo   Login: diaodu / 123456
echo ==========================================
pause
