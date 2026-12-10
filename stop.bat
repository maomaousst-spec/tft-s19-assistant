@echo off
chcp 65001 >nul
taskkill /F /IM TFT_S19_Assistant.exe >nul 2>&1
echo TFT S19 Assistant closed.
timeout /t 1 /nobreak >nul
exit /b
