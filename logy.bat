@echo off
cd /d "%~dp0"
docker compose logs --no-log-prefix > logy.txt 2>&1
docker compose ps >> logy.txt 2>&1
