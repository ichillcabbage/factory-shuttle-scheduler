@echo off
title 交通车排程系统 - 快速启动

echo 交通车排程系统启动中...
echo.

echo 1. 后端地址: http://localhost:8001
echo 2. 前端地址: http://localhost:3000
echo.

echo 启动服务...
timeout /t 2 /nobreak >nul

echo 打开浏览器...
start http://localhost:3000

echo.
echo 如果服务未启动，请稍等几秒钟
echo 按 Ctrl+C 停止所有服务
echo.

echo 后端启动...
cd backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload

pause