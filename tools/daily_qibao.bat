@echo off
chcp 65001 >nul
echo ========================================
echo   起爆器每日扫描 + 启动服务器
echo ========================================
echo.

echo [1/2] 运行起爆器扫描...
cd /d F:\股票量化测试
python tools\scripts\qibao_scanner.py
if errorlevel 1 (
    echo 扫描失败！
    pause
    exit /b 1
)

echo.
echo [2/2] 启动本地服务器 (端口 8765)...
echo 手机App可通过 http://192.168.1.9:8765/api/qibao 拉取数据
echo 按 Ctrl+C 停止服务器
echo.
python tools\server.py
