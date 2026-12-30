@echo off
chcp 65001 >nul
title DJ USB Studio — Windows Installer

echo ========================================================
echo   DJ USB Studio (Pioneer XDJ-RX3 Edition) — Windows Setup
echo ========================================================
echo.

cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python 3.10+ not found. Please install Python 3 from https://www.python.org/downloads/
    echo         Make sure to check "Add Python to PATH" during installation.
    pause
    exit /b 1
)

where ffmpeg >nul 2>nul
if %errorlevel% neq 0 (
    echo [WARN] FFmpeg not found in PATH. Audio analysis & WAV transcoding require FFmpeg.
    echo        You can install it via: winget install Gyan.FFmpeg
    echo.
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating isolated Python virtual environment (.venv)...
    python -m venv .venv
)

echo [2/3] Installing Python dependencies...
set "NO_PROXY=*"
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [INFO] Retrying via Tsinghua PyPI mirror...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
)

echo [3/3] Creating Desktop Shortcut (Single-Entry Silent App)...
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut([Environment]::GetFolderPath('Desktop') + '\DJ USB Studio.lnk'); $s.TargetPath = 'wscript.exe'; $s.Arguments = '\"' + (Get-Location).Path + '\DJ USB Studio.vbs\"'; $s.WorkingDirectory = (Get-Location).Path; $s.Description = 'DJ USB Studio (Pioneer XDJ-RX3 Workbench)'; $s.Save()"

echo.
echo [DONE] Setup complete! Launching DJ USB Studio...
start "" wscript.exe "%~dp0DJ USB Studio.vbs"
timeout /t 2 >nul
