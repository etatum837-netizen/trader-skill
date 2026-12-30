@echo off
cd /d "%~dp0"
title Agent Office
where node >nul 2>nul || (echo Node.js is missing. Install it from https://nodejs.org and run this again. & pause & exit /b 1)
set "PY="
py -3 -c "" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "" >nul 2>nul && set "PY=python"
if not defined PY (echo Python is missing. Install it from https://www.python.org and run this again. & pause & exit /b 1)
if not exist node_modules (echo Setting up, first time only... & call npm install --no-audit --no-fund || (pause & exit /b 1))
%PY% -c "import PIL, imageio_ffmpeg" >nul 2>nul || %PY% -m pip install -r requirements.txt || (pause & exit /b 1)
start "" cmd /c "timeout /t 2 >nul & start http://localhost:4173"
node server.js
pause
