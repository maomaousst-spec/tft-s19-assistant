@echo off
chcp 65001 >nul
set "APP_DIR=%~dp0"

net session >nul 2>&1
if %errorlevel% equ 0 goto :IS_ADMIN
powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b

:IS_ADMIN
cd /d "%APP_DIR%"
if exist "%APP_DIR%TFT_S19_Assistant.exe" (
    start "" "%APP_DIR%TFT_S19_Assistant.exe"
) else (
    start "" pythonw "%APP_DIR%main.py"
)
exit /b
