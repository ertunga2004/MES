@echo off
setlocal
if exist "%~dp0..\local_erp_mes.py" (
    where py >nul 2>nul
    if errorlevel 1 (
        python "%~dp0..\local_erp_mes.py"
    ) else (
        py -3 "%~dp0..\local_erp_mes.py"
    )
) else (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0start.ps1" -OpenBrowser
)
set "ERP_START_EXIT=%ERRORLEVEL%"
if not "%ERP_START_EXIT%"=="0" if not "%ERP_START_EXIT%"=="130" pause
exit /b %ERP_START_EXIT%
