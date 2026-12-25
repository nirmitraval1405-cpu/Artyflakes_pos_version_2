@echo off
title Artyflakes Local Print Agent
cd /d "%~dp0\.."
if exist ".venv\Scripts\python.exe" (
  echo Starting Artyflakes Local Print Agent using .venv...
  ".venv\Scripts\python.exe" "print_agent\print_agent.py"
) else (
  echo Starting Artyflakes Local Print Agent using system Python...
  python "print_agent\print_agent.py"
)
pause
