@echo off
REM =========================================================================
REM VICTOR Autonomous Assistant - Windows Background Service & HUD Launcher
REM =========================================================================

set VICTOR_ROOT=%~dp0..
cd /d "%VICTOR_ROOT%"

REM Check for Python virtual environment
if exist "%VICTOR_ROOT%\venv\Scripts\python.exe" (
    set PYTHON_EXE="%VICTOR_ROOT%\venv\Scripts\python.exe"
) else (
    set PYTHON_EXE=python
)

echo Starting VICTOR Autonomous Cockpit on Windows...
%PYTHON_EXE% "%VICTOR_ROOT%\main.py" --cockpit %*
