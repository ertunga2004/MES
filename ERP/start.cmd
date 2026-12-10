@echo off
setlocal
pushd "%~dp0" || exit /b 1
if exist "..\local_erp_mes.py" (
    rem Use ERP/.env or the default port for the paired Windows launcher.
    set "ERP_PORT="
    if exist ".venv\Scripts\python.exe" (
        ".venv\Scripts\python.exe" "..\local_erp_mes.py"
    ) else (
        where py >nul 2>nul
        if errorlevel 1 (
            python "..\local_erp_mes.py"
        ) else (
            py -3 "..\local_erp_mes.py"
        )
    )
) else (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0start.ps1" -OpenBrowser
)
set "ERP_START_EXIT=%ERRORLEVEL%"
popd
if not "%ERP_START_EXIT%"=="0" if not "%ERP_START_EXIT%"=="130" pause
exit /b %ERP_START_EXIT%
