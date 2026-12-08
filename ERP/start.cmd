@echo off
setlocal
powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0start.ps1" -OpenBrowser
set "ERP_START_EXIT=%ERRORLEVEL%"
if not "%ERP_START_EXIT%"=="0" pause
exit /b %ERP_START_EXIT%
