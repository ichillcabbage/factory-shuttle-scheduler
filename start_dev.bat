@echo off
chcp 65001 >nul
:: 确保 Node.js 在 PATH 中（无需重启）
set "PATH=D:\nodejs\node-v20.11.0-win-x64;%PATH%"
set "PATH=D:\npm-global\bin;%PATH%"
title 交通车排程系统 - 开发模式

echo ==========================================
echo   交通车排程系统 - 开发模式启动
echo ==========================================
echo.

:: 检查并安装依赖
echo [1/4] 检查 Node.js 环境...
node --version >nul 2>&1
if %errorlevel% equ 0 (
    echo [OK] Node.js 已安装:
    node --version

    echo.
    echo [安装] 正在安装前端依赖...
    cd /d "%~dp0frontend"
    npm install

    if %errorlevel% equ 0 (
        echo [OK] 依赖安装完成
    ) else (
        echo [错误] 依赖安装失败
        pause
        exit /b 1
    )
) else (
    echo [错误] Node.js 未安装！
    echo.
    echo 请先安装 Node.js 18 LTS:
    echo 1. 访问: https://nodejs.org/dist/v18.20.4/node-v18.20.4-x64.msi
    echo 2. 下载并安装
    echo 3. 重新运行此脚本
    echo.
    echo 或者使用便携版:
    echo 双击 portable_node_solution.bat
    pause
    exit /b 1
)

:: 启动后端
echo.
echo [2/4] 启动后端...
cd /d "%~dp0backend"
start "Backend - 开发模式" cmd /c "python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8001"

:: 等待后端启动
echo       等待后端启动...
:wait_backend
timeout /t 2 /nobreak >nul
netstat -ano | findstr ":8001.*LISTENING" >nul
if errorlevel 1 goto wait_backend

echo [OK] 后端已启动

:: 启动前端开发服务器
echo.
echo [3/4] 启动前端开发服务器...
cd /d "%~dp0frontend"
start "Frontend - 开发模式" cmd /c "npm run dev"

:: 等待前端启动
echo       等待前端启动...
:wait_frontend
timeout /t 5 /nobreak >nul
netstat -ano | findstr ":3000.*LISTENING" >nul
if errorlevel 1 goto wait_frontend

echo [OK] 前端已启动

:: 打开浏览器
echo.
echo [4/4] 打开浏览器...
start http://localhost:3000

echo.
echo ==========================================
echo   开发模式已启动！
echo.
echo   前端: http://localhost:3000  (支持热更新)
echo   后端: http://localhost:8001
echo   API文档: http://localhost:8001/docs
echo.
echo   开发模式特点:
echo   - 修改代码自动刷新
echo   - 可以使用所有开发工具
echo   - 支持热重载调试
echo ==========================================
echo.
echo 提示:
echo - 修改前端代码后会自动刷新
echo - 修改后端代码后会自动重启
echo - 关闭 CMD 窗口停止服务
echo.
pause