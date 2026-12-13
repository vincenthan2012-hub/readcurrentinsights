@echo off
chcp 65001 >nul 2>&1
setlocal EnableExtensions
REM 双击运行：自动进入项目目录、准备依赖并启动（与当前所在路径无关）
cd /d "%~dp0"

if not defined PORT set "PORT=8765"
set "URL=http://127.0.0.1:%PORT%/"

echo ========================================
echo   英语时文阅读工作台
echo   项目目录: %CD%
echo ========================================
echo.

set "USE_PY_LAUNCHER="
py -3 -V >nul 2>&1
if %ERRORLEVEL% equ 0 set "USE_PY_LAUNCHER=1"

if not defined USE_PY_LAUNCHER (
    python -V >nul 2>&1
    if errorlevel 1 (
        echo 错误：未找到 Python 3。
        echo 请从 https://www.python.org 安装，并勾选「Add python.exe to PATH」。
        echo.
        pause
        exit /b 1
    )
)

if not exist ".venv\Scripts\python.exe" (
    echo 首次运行：创建虚拟环境并安装依赖（仅需一次）…
    if defined USE_PY_LAUNCHER (
        py -3 -m venv .venv
    ) else (
        python -m venv .venv
    )
    if errorlevel 1 (
        echo 创建虚拟环境失败。
        pause
        exit /b 1
    )
    call ".venv\Scripts\activate.bat"
    python -m pip install --upgrade pip -q
    pip install -r requirements.txt
    if errorlevel 1 (
        echo 安装依赖失败，请检查网络后重试。
        pause
        exit /b 1
    )
    echo.
) else (
    call ".venv\Scripts\activate.bat"
)

REM 等服务就绪后再打开浏览器
start "" /MIN cmd /c "ping -n 4 127.0.0.1 >nul & start "" "%URL%""

echo 服务地址: %URL%
echo 关闭本窗口或按 Ctrl+C 即可停止服务。
echo.

set "PORT=%PORT%"
python app.py

echo.
echo 服务已停止。
pause