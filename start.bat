@echo off
cd /d "%~dp0"
echo Spoustim Atletika v Dockeru...
docker compose up -d --build
if errorlevel 1 (echo.& echo Chyba - bezi Docker Desktop? & pause & exit /b 1)
echo.
echo Hotovo, otviram http://localhost:8080
start "" http://localhost:8080
timeout /t 5 >nul
