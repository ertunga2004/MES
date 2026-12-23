@echo off
setlocal

rem MES Web tek baslatici.
rem   MES Web.cmd            gunluk kullanim (0.0.0.0:8080, tarayiciyi acar)
rem   MES Web.cmd demo       yerel test brokeri, read_only, yayin kapali
rem   MES Web.cmd izle       gercek hat brokeri, yalniz dinler
rem   MES Web.cmd fiziksel   gercek hat brokeri, komutlar donanimi hareket ettirir
rem   MES Web.cmd sim        ayrik SIM broker konulari ve kayitlar (127.0.0.1:8090)
rem   MES Web.cmd demo erp   is emirlerini yerel ERPNext'ten ceker
rem ERPNext erisim kontrolunu ve uyarisini Start-MesKip.ps1 yapar.
rem Sunucu bu pencerede on planda calisir; pencere kapaninca kapanir.
rem Ajan kullanimi: cmd /c "Baslaticilar\MES Web.cmd" demo

set "SCRIPT_DIR=%~dp0"
set "KIP=%~1"
set "ERP_ARG="

if /I "%~2"=="erp" (
  if not defined KIP (
    echo erp argumanindan once demo, izle veya fiziksel kipi gerekli.
    exit /b 1
  )
  if /I "%KIP%"=="sim" (
    echo SIM kipi erp argumani ile baslatilamaz.
    exit /b 1
  )
  set "ERP_ARG=-Erp"
)

set "MES_WEB_GIYOTIN_IZIN="
for %%K in (demo fiziksel) do if /I "%KIP%"=="%%K" set "MES_WEB_GIYOTIN_IZIN=acik"
if "%KIP%"=="" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%ps1\Start-MesApp.ps1" -App mes_web -OpenBrowser
) else (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%ps1\Start-MesKip.ps1" -Kip "%KIP%" %ERP_ARG%
)
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
  echo.
  echo MES Web launcher failed with exit code %EXIT_CODE%.
  echo Gecerli kipler: demo, izle, fiziksel, sim ^(bos = gunluk kullanim^).
  pause
)

exit /b %EXIT_CODE%
