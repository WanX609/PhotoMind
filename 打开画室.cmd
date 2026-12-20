@echo off
setlocal DisableDelayedExpansion
set "program=%~dp0.venv\Scripts\impasto.exe"
if not exist "%program%" set "program=impasto"
set "painting=%~dp0gallery\headland.impasto"
if not "%~1"=="" set "painting=%~f1"
echo PhotoMind Viewer - Press Ctrl+C to stop the local viewer.
"%program%" view "%painting%"
if errorlevel 1 (
  echo Check the project path and the installation steps in README.md.
  pause
  exit /b 1
)
