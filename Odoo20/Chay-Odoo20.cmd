@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "D:\QTDN\venv\Scripts\python.exe" (
 echo Khong tim thay D:\QTDN\venv\Scripts\python.exe
 pause
 exit /b 1
)
"D:\QTDN\venv\Scripts\python.exe" -X utf8 "%~dp0launch.py"
if errorlevel 1 pause
