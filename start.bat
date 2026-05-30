@echo off
title Smart Factory Shuttle Scheduler

echo.
echo ==========================================
echo   Smart Factory Shuttle Scheduler
echo   shu zhi gong chang jiao tong che
echo ==========================================
echo.

:: Step 1: Clean old ports
echo [1/4] Cleaning old processes...

for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8001.*LISTENING"') do taskkill /F /PID %%a >nul 2>&1
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":3000.*LISTENING"') do taskkill /F /PID %%a >nul 2>&1

echo       Done
echo.

:: Step 2: Start backend
echo [2/4] Starting backend (port 8001)...

cd /d "%~dp0backend"
start "Backend - Shuttle API" cmd /c "python -m uvicorn app.main:app --host 0.0.0.0 --port 8001"

:: Wait for backend
echo       Waiting...
:wait_backend
timeout /t 1 /nobreak >nul
netstat -ano | findstr ":8001.*LISTENING" >nul
if errorlevel 1 goto wait_backend

echo       Backend OK
echo.

:: Step 3: Start frontend
echo [3/4] Starting frontend (port 3000)...

cd /d "%~dp0frontend"
start "Frontend - Shuttle UI" cmd /c "npx vite --host 0.0.0.0 --port 3000"

:: Wait for frontend
echo       Waiting...
:wait_frontend
timeout /t 1 /nobreak >nul
netstat -ano | findstr ":3000.*LISTENING" >nul
if errorlevel 1 goto wait_frontend

echo       Frontend OK
echo.

:: Step 4: Open browser
echo [4/4] Opening browser...
start http://localhost:3000
echo.

echo ==========================================
echo   ALL DONE!
echo.
echo   Frontend : http://localhost:3000
echo   Backend  : http://localhost:8001
echo   API Docs : http://localhost:8001/docs
echo.
echo   Login : diaodu / zongzhuang / employee1
echo   Pass  : 123456
echo ==========================================
echo.
echo   Close the "Backend" and "Frontend" CMD
echo   windows to stop the services.
echo.
pause
