@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Missing project Python environment. See README.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" classroom.py reset
set "result=%errorlevel%"
pause
exit /b %result%
