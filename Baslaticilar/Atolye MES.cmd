@echo off
setlocal
if /i "%~1"=="--test-mqtt" goto mqtt_test

title Atolye MES

echo Atolye MES bu pencere acik kaldigi surece calisir.
echo Duzgun kapatmak icin Ctrl+C tuslarina basin.
echo.

set "BROWSER=-OpenBrowser"
if /i "%~1"=="--no-browser" set "BROWSER="
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0ps1\Start-MesApp.ps1" -App mes_web -WorkshopPc %BROWSER%
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
  echo.
  echo Atolye MES baslaticisi hata ile kapandi. Cikis kodu: %EXIT_CODE%.
  pause
)

exit /b %EXIT_CODE%

:mqtt_test
set "TEST_LAUNCHER=%~dp0..\.local\Konveyor MQTT Test.cmd"
if not exist "%TEST_LAUNCHER%" (
  echo Bu bilgisayarda yerel Konveyor MQTT test baslaticisi bulunamadi.
  exit /b 1
)
set "TEST_BROWSER="
if /i "%~2"=="--no-browser" set "TEST_BROWSER=--no-browser"
call "%TEST_LAUNCHER%" %TEST_BROWSER%
exit /b %ERRORLEVEL%
