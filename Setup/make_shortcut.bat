@echo off
rem Creates or repairs the "Medical Records Uploader" shortcut in the project folder.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_shortcut.ps1"
echo.
pause
