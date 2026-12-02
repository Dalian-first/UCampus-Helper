@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem FFmpeg 是本机解压的绿色版，这里显式加进 PATH，避免每次都要改系统环境变量
set "PATH=%LOCALAPPDATA%\ffmpeg\ffmpeg-master-latest-win64-gpl\bin;%PATH%"

if not exist ".venv\Scripts\python.exe" (
    echo [错误] 没找到 .venv，请先执行:
    echo     python -m venv .venv
    echo     .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

".venv\Scripts\python.exe" UnipusAI_Helper.py %*
if errorlevel 1 pause
