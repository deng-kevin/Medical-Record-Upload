@echo off
echo ============================================
echo  Medical Records Uploader - Setup
echo ============================================
echo.
echo Installing required Python packages...
python -m pip install -r "%~dp0..\requirements.txt"
echo.
echo ============================================
echo  Setup Complete!
echo ============================================
echo.
echo Make sure you have also installed:
echo  1. Python 3.8+       - python.org
echo  2. Google Chrome     - google.com/chrome
echo  3. Tesseract OCR     - github.com/UB-Mannheim/tesseract/wiki
echo  4. Poppler           - github.com/oschwartz10612/poppler-windows/releases
echo.
echo After installing the above, run these steps:
echo  1. Create folder: C:\Users\%USERNAME%\AppData\Local\Google\Chrome\SeleniumProfile
echo  2. Open Command Prompt and run:
echo     chrome.exe --user-data-dir="C:\Users\%USERNAME%\AppData\Local\Google\Chrome\SeleniumProfile"
echo  3. Log into SIS Complete, complete MFA, then close Chrome
echo.
pause
