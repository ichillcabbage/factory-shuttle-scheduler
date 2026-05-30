# 数智工厂交通车排程助手 — 一键启动脚本
# 用法：右键此文件 → "使用 PowerShell 运行"
#      或在项目目录下执行：powershell -ExecutionPolicy Bypass -File start.ps1

$ErrorActionPreference = "SilentlyContinue"

Write-Host ""
Write-Host "  ╔══════════════════════════════════════╗" -ForegroundColor Cyan
Write-Host "  ║  数智工厂交通车自动排程助手       ║" -ForegroundColor Cyan
Write-Host "  ║  Smart Factory Shuttle Scheduler   ║" -ForegroundColor Cyan
Write-Host "  ╚══════════════════════════════════════╝" -ForegroundColor Cyan
Write-Host ""

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

# ─── 1. 清理旧端口 ───
Write-Host "[1/4] 清理旧进程..." -ForegroundColor Yellow

$ports = @(8001, 3000)
foreach ($port in $ports) {
    $connections = netstat -ano | Select-String ":$port.*LISTENING"
    foreach ($conn in $connections) {
        $pidStr = ($conn -split '\s+')[-1]
        if ($pidStr -match '^\d+$') {
            Stop-Process -Id $pidStr -Force -ErrorAction SilentlyContinue
        }
    }
}

Write-Host "      旧进程已清理" -ForegroundColor Green
Write-Host ""

# ─── 2. 启动后端 ───
Write-Host "[2/4] 启动后端服务 (端口 8001)..." -ForegroundColor Yellow

$backendDir = Join-Path $root "backend"
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command", "Set-Location '$backendDir'; Write-Host '后端启动中...' -ForegroundColor Green; python -m uvicorn app.main:app --host 0.0.0.0 --port 8001"
) -WindowStyle Minimized

# 等待后端就绪
Write-Host "      等待后端就绪..."
$ready = $false
for ($i = 0; $i -lt 15; $i++) {
    Start-Sleep -Seconds 1
    if (netstat -ano | Select-String ":8001.*LISTENING") {
        $ready = $true
        break
    }
}
if ($ready) { Write-Host "      后端已就绪 ✓" -ForegroundColor Green }
else { Write-Host "      后端启动超时，请手动检查" -ForegroundColor Red }
Write-Host ""

# ─── 3. 启动前端 ───
Write-Host "[3/4] 启动前端服务 (端口 3000)..." -ForegroundColor Yellow

$frontendDir = Join-Path $root "frontend"
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command", "Set-Location '$frontendDir'; Write-Host '前端启动中...' -ForegroundColor Green; npx vite --host 0.0.0.0 --port 3000"
) -WindowStyle Minimized

# 等待前端就绪
Write-Host "      等待前端就绪..."
$ready = $false
for ($i = 0; $i -lt 15; $i++) {
    Start-Sleep -Seconds 1
    if (netstat -ano | Select-String ":3000.*LISTENING") {
        $ready = $true
        break
    }
}
if ($ready) { Write-Host "      前端已就绪 ✓" -ForegroundColor Green }
else { Write-Host "      前端启动超时，请手动检查" -ForegroundColor Red }
Write-Host ""

# ─── 4. 打开浏览器 ───
Write-Host "[4/4] 打开浏览器..." -ForegroundColor Yellow
Start-Process "http://localhost:3000"
Write-Host ""

# ─── 完成 ───
Write-Host "  ╔══════════════════════════════════════╗" -ForegroundColor Green
Write-Host "  ║  ✅ 启动完成！                     ║" -ForegroundColor Green
Write-Host "  ║                                    ║" -ForegroundColor Green
Write-Host "  ║  前端:  http://localhost:3000      ║" -ForegroundColor Green
Write-Host "  ║  后端:  http://localhost:8001      ║" -ForegroundColor Green
Write-Host "  ║  API文档: http://localhost:8001/docs║" -ForegroundColor Green
Write-Host "  ║                                    ║" -ForegroundColor Green
Write-Host "  ║  演示账号: diaodu / zongzhuang     ║" -ForegroundColor Green
Write-Host "  ║  密码:     123456                  ║" -ForegroundColor Green
Write-Host "  ╚══════════════════════════════════════╝" -ForegroundColor Green
Write-Host ""
Write-Host "  两个最小化窗口分别是后端和前端，关闭即停止服务。" -ForegroundColor DarkGray
Write-Host ""
Read-Host "按 Enter 关闭此窗口"
