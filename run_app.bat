@echo off
REM Builds the Windows app the first time, then opens it. Needs Flutter (see docs\WINDOWS_SETUP.md).
cd /d "%~dp0"
set EXE=build\windows\x64\runner\Release\doc_analyzer.exe
if not exist "%EXE%" (
  echo Building the Windows app - first time only, takes a few minutes...
  call flutter pub get || goto :error
  call flutter build windows --release || goto :error
)
start "" "%EXE%"
exit /b 0
:error
echo Build failed. Copy the error text above and send it to Claude.
pause
exit /b 1
