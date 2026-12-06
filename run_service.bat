@echo off
REM Starts the analysis service on this computer only (127.0.0.1:8765). Keep this window open.
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (
  echo Run setup_windows.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
if exist .env (
  for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do if not "%%a"=="" set "%%a=%%b"
)
if "%ANALYZER_DATA_DIR%"=="" set "ANALYZER_DATA_DIR=%LOCALAPPDATA%\DocAnalyzer\data"
echo Documents are stored in %ANALYZER_DATA_DIR%
echo Service starting at http://127.0.0.1:8765  (close this window to stop it)
uvicorn ocr_service.api.app:create_app --factory --host 127.0.0.1 --port 8765
pause
