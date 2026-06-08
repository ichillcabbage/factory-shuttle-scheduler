@echo off
chcp 65001 >nul
title 数智工厂交通车自动排程助手

echo ==========================================
echo   交通车自动排程助手 - 一键启动
echo ==========================================
echo.

echo 正在启动服务...
cd /d "%~dp0backend"
start "ShuttleBackend" cmd /c "python -m uvicorn app.main:app --host 0.0.0.0 --port 8001"
timeout /t 3 /nobreak >nul

start http://localhost:8001

echo.
echo ==========================================
echo   启动完成！
echo.
echo   地址    : http://localhost:8001
echo   API文档 : http://localhost:8001/docs
echo   账号    : diaodu / 123456
echo ==========================================
echo.
pause
