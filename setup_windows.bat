@echo off
REM One-time setup of the analysis service on Windows.
REM Needs Python 3.13 from https://www.python.org/downloads/ (tick "Add python.exe to PATH").
cd /d "%~dp0"
echo.
echo === 1/4 Creating Python environment (.venv) ===
py -3.13 -m venv .venv || python -m venv .venv || goto :error
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
echo.
echo === 2/4 Installing the service ===
pip install -r ocr_service\requirements.txt || goto :error
echo.
echo === 3/4 Installing the text reader (EasyOCR, CPU version, about 1 GB) ===
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu || goto :error
pip install -r ocr_service\requirements-ocr.txt || goto :error
echo.
echo === 4/4 Settings file ===
if not exist .env (
  copy .env.example .env >nul
  powershell -NoProfile -Command "(Get-Content .env) -replace '^EASYOCR_ALLOW_DOWNLOAD=0','EASYOCR_ALLOW_DOWNLOAD=1' | Set-Content .env"
  echo Created .env. The first start will download the Bengali + English models once.
)
echo.
echo Setup finished. Now double-click run_service.bat
pause
exit /b 0
:error
echo.
echo Setup stopped because a step failed. Copy the red error text above and send it to Claude.
pause
exit /b 1
