@echo off
cd /d "%~dp0"
docker compose down
call start.bat
