@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONPATH=src
".venv\Scripts\python.exe" -X utf8 -m officeflow.tunnel
pause
