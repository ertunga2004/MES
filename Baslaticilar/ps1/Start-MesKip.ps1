# MES Web kip baslaticisi. Dogrudan degil, "Baslaticilar\MES Web.cmd <kip>" uzerinden cagrilir.
#   demo     : yerel test brokeri, read_only, yayin kapali
#   izle     : gercek hat brokeri, yalniz dinler, komut gondermez
#   fiziksel : gercek hat brokeri, komutlar donanimi hareket ettirir
#   sim      : ayrik SIM broker konulari ve kayitlar (127.0.0.1:8090)
# Sunucu bu pencerede on planda calisir; pencere kapaninca kapanir. Port 8080, SIM kipi 8090.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('demo', 'izle', 'fiziksel', 'sim')]
    [string]$Kip,
    [switch]$Erp
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Mode = @{ 'demo' = 'Demo'; 'izle' = 'Observe'; 'fiziksel' = 'Physical'; 'sim' = 'Sim' }[$Kip.ToLowerInvariant()]
if ($Mode -eq 'Sim' -and $Erp) {
    throw 'SIM kipi erp argumani ile baslatilamaz.'
}
$Port = 8080
$launcherRoot = Split-Path -Parent $PSScriptRoot
$projectRoot = Split-Path -Parent $launcherRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
    throw 'Proje Python ortami bulunamadi: .venv\Scripts\python.exe. Kurulum icin docs\KURULUM.md dosyasina bakin.'
}

# Disaridan gelen MES_WEB_* ayarlarini yok say; kip ayarlari asagida eksiksiz kurulur.
Get-ChildItem Env: | Where-Object { $_.Name -like 'MES_WEB_*' } | ForEach-Object {
    Remove-Item -LiteralPath ('Env:' + $_.Name)
}
if ($Mode -in 'Demo', 'Physical') { $env:MES_WEB_GIYOTIN_IZIN = 'acik' } else { Remove-Item Env:MES_WEB_GIYOTIN_IZIN -ErrorAction SilentlyContinue }
if ($Erp) {
    $env:MES_WEB_WORK_ORDER_SOURCE = 'erpnext'
    try {
        Invoke-WebRequest -Uri 'http://127.0.0.1:8081/api/method/ping' -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop | Out-Null
    } catch {
        Write-Warning ('ERPNext kapal{0}' -f [char]0x0131)
    }
}
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:MES_WEB_HOST = '127.0.0.1'
$env:MES_WEB_PORT = [string]$Port
$env:MES_WEB_TOPIC_ROOT = 'sau/iot/mega/konveyor'
$env:MES_WEB_MQTT_HOST = '127.0.0.1'
$env:MES_WEB_MQTT_PORT = '18883'
$env:MES_WEB_COMMAND_MODE = 'read_only'
$env:MES_WEB_PUBLISH_ENABLED = 'false'
$env:MES_WEB_MANUAL_COMMAND_ENABLED = 'false'
$env:MES_WEB_VISION_INGEST_ENABLED = 'false'
$env:MES_WEB_VISION_UI_VISIBLE = 'false'
$env:MES_WEB_EXCEL_ENABLED = 'true'
$env:MES_WEB_OEE_RUNTIME_STATE_PATH = Join-Path $projectRoot 'logs\oee_runtime_state.json'
$env:MES_WEB_EXCEL_TEMPLATE_PATH = Join-Path $projectRoot 'MES_Konveyor_Veritabani_Sablonu.xlsx'
$env:MES_WEB_FERP_IMPORT_DIR = Join-Path $projectRoot 'mes_web\ferp_import'
$env:MES_WEB_WORK_ORDERS_DIR = $env:MES_WEB_FERP_IMPORT_DIR
$env:MES_WEB_FERP_EXPORT_PENDING_DIR = Join-Path $projectRoot 'logs\ferp_exports\pending'
$env:MES_WEB_FERP_EXPORT_EXAMPLES_DIR = Join-Path $projectRoot 'logs\ferp_exports\examples\ferp_xls_seeded'
$env:MES_WORKBOOK_SCHEMA_VALIDATION_ENABLED = 'false'
$env:MES_MASTERDATA_VALIDATION_ENABLED = 'false'

# demo gercek veriye dokunmaz: durum dosyasi, Excel ve FERP ciktisi logs\demo altinda.
if ($Mode -eq 'Demo') {
    $demoDir = Join-Path $projectRoot 'logs\demo'
    New-Item -ItemType Directory -Force -Path (Join-Path $demoDir 'ferp_exports\pending') | Out-Null
    $env:MES_WEB_OEE_RUNTIME_STATE_PATH = Join-Path $demoDir 'oee_runtime_state.json'
    $env:MES_WEB_EXCEL_WORKBOOK_PATH = Join-Path $demoDir 'MES_Konveyor_Veritabani_demo.xlsx'
    $env:MES_WEB_FERP_EXPORT_PENDING_DIR = Join-Path $demoDir 'ferp_exports\pending'
    $env:MES_WEB_FERP_EXPORT_EXAMPLES_DIR = Join-Path $demoDir 'ferp_exports\examples\ferp_xls_seeded'
    Write-Host ('Demo verisi: {0} (gercek veriye dokunulmaz)' -f $demoDir)
}

if ($Mode -eq 'Sim') {
    $Port = 8090
    $env:MES_WEB_KIP = 'sim'
    $env:MES_WEB_PORT = [string]$Port
    $env:MES_WEB_HOST = '127.0.0.1'
    $env:MES_WEB_TOPIC_ROOT = 'sau/iot/sim/mega/konveyor'
    $env:MES_WEB_GIYOTIN_KOK = 'sau/iot/sim/giyotin'
    $env:MES_WEB_GIYOTIN_IZIN = 'acik'
    $env:MES_WEB_MQTT_HOST = 'broker.emqx.io'
    $env:MES_WEB_MQTT_PORT = '1883'
    $env:MES_WEB_COMMAND_MODE = 'read_only'
    $env:MES_WEB_PUBLISH_ENABLED = 'false'
    $env:MES_WEB_WORK_ORDER_SOURCE = 'file'

    $simDir = Join-Path $projectRoot 'logs\sim'
    New-Item -ItemType Directory -Force -Path (Join-Path $simDir 'ferp_exports\pending') | Out-Null
    $env:MES_WEB_OEE_RUNTIME_STATE_PATH = Join-Path $simDir 'oee_runtime_state.json'
    $env:MES_WEB_EXCEL_WORKBOOK_PATH = Join-Path $simDir 'MES_SIM.xlsx'
    $env:MES_WEB_FERP_EXPORT_PENDING_DIR = Join-Path $simDir 'ferp_exports\pending'
    $env:MES_WEB_FERP_EXPORT_EXAMPLES_DIR = Join-Path $simDir 'ferp_exports\examples\ferp_xls_seeded'
    Write-Host ('SIM verisi: {0}' -f $simDir)
}

if ($Mode -in @('Observe', 'Physical')) {
    $env:MES_WEB_MQTT_HOST = 'broker.emqx.io'
    $env:MES_WEB_MQTT_PORT = '1883'
}
if ($Mode -eq 'Physical') {
    $env:MES_WEB_COMMAND_MODE = 'full_live'
    $env:MES_WEB_PUBLISH_ENABLED = 'true'
    $env:MES_WEB_MANUAL_COMMAND_ENABLED = 'true'
}

Write-Host ('MES Web - Kip: {0} ({1})' -f $Kip.ToLowerInvariant(), $Mode)
Write-Host ('Dashboard : http://127.0.0.1:{0}/' -f $Port)
Write-Host ('Kiosk     : http://127.0.0.1:{0}/kiosk/kiosk-test-1' -f $Port)
Write-Host ('Teknisyen : http://127.0.0.1:{0}/technician/tech-1' -f $Port)
Write-Host ('MQTT      : {0}:{1}' -f $env:MES_WEB_MQTT_HOST, $env:MES_WEB_MQTT_PORT)
Write-Host 'Raspberry Pi gerekli degil. Durdurmak icin Ctrl+C.'
if ($Mode -eq 'Demo') {
    Write-Host 'Yerel test brokeri acik degilse Broker Offline normaldir; web ekranlari calisir.'
} elseif ($Mode -eq 'Observe') {
    Write-Host 'Fiziksel hat dinlenir; MQTT komut gonderimi kapali.'
} elseif ($Mode -eq 'Physical') {
    Write-Host 'FIZIKSEL KONTROL: Ekrandaki komutlar ESP32/Mega uzerinden donanimi hareket ettirebilir.'
}

Push-Location -LiteralPath $projectRoot
try {
    & $pythonPath -m mes_web
    $runtimeExitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $runtimeExitCode
