@echo off
setlocal
cd /d "%~dp0"
title RS-Clip Setup

echo.
echo  ============================================
echo                 RS-CLIP
echo       YouTube video to gaming clips
echo  ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python was not found.
  echo Install Python 3.11 or 3.12 from python.org
  echo and enable "Add Python to PATH".
  pause
  exit /b 1
)

where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo [ERROR] FFmpeg was not found on PATH.
  echo Open Command Prompt and run:
  echo winget install --id Gyan.FFmpeg --exact
  echo Then close and reopen this window.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Creating Python environment...
  python -m venv .venv
  if errorlevel 1 goto failed
)

echo [2/3] Installing or updating required packages...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed

echo [3/3] Starting RS-Clip...
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo RS-Clip could not start. Read the error above.
pause
exit /b 1
