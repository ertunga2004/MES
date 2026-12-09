[CmdletBinding()]
param(
    [string]$App,
    [switch]$ListApps,
    [switch]$PrintCommand,
    [switch]$OpenBrowser,
    [switch]$WorkshopPc,
    [switch]$ConveyorTest
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$supportRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$launcherRoot = Split-Path -Parent $supportRoot
$repoRoot = Split-Path -Parent $launcherRoot

function Get-TabletIPv4 {
    try {
        $networks = @(Get-NetIPConfiguration -ErrorAction Stop | Where-Object {
            $_.NetAdapter -and $_.NetAdapter.Status -eq 'Up' -and
            (-not $env:MES_WEB_TABLET_INTERFACE -or $_.InterfaceAlias -eq $env:MES_WEB_TABLET_INTERFACE)
        })
        $candidates = @(foreach ($network in $networks) {
            foreach ($address in $network.IPv4Address) {
                if ($address.AddressState -eq 'Preferred' -and $address.IPAddress -notmatch '^(127\.|169\.254\.)') {
                    [pscustomobject]@{
                        Address = "$($address.IPAddress)/$($address.PrefixLength)"
                        HasGateway = [bool]$network.IPv4DefaultGateway
                    }
                }
            }
        })
    } catch {
        Write-Warning 'Tablet agi okunamadi. MES bu PC ile sinirli acilacak.'
        return
    }
    if ($candidates.Count -eq 1) { return $candidates[0].Address }
    $withGateway = @($candidates | Where-Object HasGateway)
    if ($withGateway.Count -eq 1) { return $withGateway[0].Address }
    Write-Warning 'Tek tablet agi secilemedi. Gerekirse MES_WEB_TABLET_INTERFACE ile Windows ag arayuzunun adini belirtin.'
}

function Resolve-PythonCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string]$WorkingDir
    )

    $candidatePaths = @(
        (Join-Path $WorkingDir ".venv\Scripts\python.exe"),
        (Join-Path $repoRoot ".venv\Scripts\python.exe"),
        (Join-Path (Split-Path -Parent $WorkingDir) ".venv\Scripts\python.exe")
    ) | Select-Object -Unique

    function Test-PythonCommand {
        param(
            [Parameter(Mandatory = $true)]
            [string]$Exe,
            [string[]]$Prefix = @()
        )

        try {
            & $Exe @Prefix -c "import sys" *> $null
            $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
            return $exitCode -eq 0
        } catch {
            return $false
        }
    }

    foreach ($candidate in $candidatePaths) {
        if ($candidate -and (Test-Path -LiteralPath $candidate) -and (Test-PythonCommand -Exe $candidate)) {
            return @{
                Exe = $candidate
                Prefix = @()
            }
        }
    }

    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python -and (Test-PythonCommand -Exe $python.Source)) {
        return @{
            Exe = $python.Source
            Prefix = @()
        }
    }

    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py -and (Test-PythonCommand -Exe $py.Source -Prefix @("-3"))) {
        return @{
            Exe = $py.Source
            Prefix = @("-3")
        }
    }

    throw "Python bulunamadi. Bir .venv veya sistem Python kurulumu gerekli."
}

function Invoke-RaspberryClockSync {
    param(
        [Parameter(Mandatory = $true)]
        [string]$RepoRoot
    )

    $syncScript = Join-Path $RepoRoot "raspberry\tools\publish_time_sync.ps1"
    if (-not (Test-Path -LiteralPath $syncScript)) {
        throw "Saat senkron scripti bulunamadi: $syncScript"
    }

    Write-Host "Observer ve Raspberry Pi saati guncelleniyor..."
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $syncScript -ApplySystemClock
    $syncExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($syncExitCode -ne 0) {
        throw "Saat senkronu basarisiz oldu. Cikis kodu: $syncExitCode"
    }
    Write-Host "Saat senkronu tamamlandi."
    Write-Host ""
}

function Start-BrowserOpenWhenReady {
    param(
        [Parameter(Mandatory = $true)]
        [string]$HealthUrl,
        [Parameter(Mandatory = $true)]
        [string[]]$Urls
    )

    if (-not $HealthUrl -or -not $Urls -or $Urls.Count -eq 0) {
        return
    }

    $scriptBlock = {
        param(
            [string]$HealthUrl,
            [string[]]$Urls
        )

        $ready = $false
        for ($attempt = 0; $attempt -lt 90; $attempt++) {
            try {
                $response = Invoke-WebRequest -Uri $HealthUrl -UseBasicParsing -TimeoutSec 2
                if ([int]$response.StatusCode -ge 200 -and [int]$response.StatusCode -lt 500) {
                    $ready = $true
                    break
                }
            } catch {
                Start-Sleep -Seconds 1
            }
        }

        if ($ready) {
            foreach ($url in $Urls) {
                if ($url) {
                    Start-Process $url
                }
            }
        }
    }

    try {
        Start-Job -ScriptBlock $scriptBlock -ArgumentList @($HealthUrl, $Urls) | Out-Null
    } catch {
        Write-Host ("Tarayici otomatik acma baslatilamadi: {0}" -f $_.Exception.Message)
    }
}

function Get-AppCatalog {
    return [ordered]@{
        "mes_web" = @{
            DisplayName = "MES Web"
            WorkingDir = $repoRoot
            EntryKind = "module"
            Entry = "mes_web"
            Args = @()
            Requirements = Join-Path $repoRoot "mes_web\requirements.txt"
            Url = "http://127.0.0.1:18780"
            UrlHints = @(
                "Lokal panel: http://127.0.0.1:18780",
                "Konveyor tableti: http://<BU_BILGISAYAR_IP>:18785/",
                "Kiosk Tasarimci: http://127.0.0.1:18780/designer"
            )
            OpenUrls = @("http://127.0.0.1:18780")
            Env = @{
                "MES_WEB_HOST" = $(if ($env:MES_WEB_HOST) { $env:MES_WEB_HOST } else { "127.0.0.1" })
                "MES_WEB_PORT" = "18780"
                "MES_WEB_STATION_PORTS_ENABLED" = "1"
            }
        }
        "picktolight" = @{
            DisplayName = "Pick To Light"
            WorkingDir = Join-Path $repoRoot "picktolight"
            EntryKind = "script"
            Entry = "app.py"
            Args = @()
            Requirements = Join-Path $repoRoot "picktolight\requirements.txt"
            Url = $null
        }
        "giyotin_kontrol" = @{
            DisplayName = "Giyotin Kontrol"
            WorkingDir = Join-Path $repoRoot "Giyotin_kontrol\pc_app"
            EntryKind = "script"
            Entry = "cli.py"
            Args = @()
            Requirements = Join-Path $repoRoot "Giyotin_kontrol\pc_app\requirements.txt"
            Url = $null
        }
        "raspberry_observer_gui" = @{
            DisplayName = "Raspberry Observer GUI"
            WorkingDir = Join-Path $repoRoot "raspberry"
            EntryKind = "script"
            Entry = "run_observer.py"
            Args = @("--config", "config/observer.example.json", "--boxes", "config/boxes.example.json")
            Requirements = Join-Path $repoRoot "raspberry\requirements.txt"
            Url = $null
            SyncClock = $true
        }
        "raspberry_observer_headless" = @{
            DisplayName = "Raspberry Observer Headless"
            WorkingDir = Join-Path $repoRoot "raspberry"
            EntryKind = "script"
            Entry = "run_observer.py"
            Args = @("--config", "config/observer.example.json", "--boxes", "config/boxes.example.json", "--no-gui")
            Requirements = Join-Path $repoRoot "raspberry\requirements.txt"
            Url = $null
            SyncClock = $true
        }
        "raspberry_hsv_calibration" = @{
            DisplayName = "Raspberry HSV Kalibrasyon"
            WorkingDir = Join-Path $repoRoot "raspberry"
            EntryKind = "script"
            Entry = "calibrate_hsv.py"
            Args = @("--source", "0")
            Requirements = Join-Path $repoRoot "raspberry\requirements.txt"
            Url = $null
            SyncClock = $true
        }
        "raspberry_clock_sync" = @{
            DisplayName = "Raspberry Saat Senkronu"
            WorkingDir = Join-Path $repoRoot "raspberry"
            EntryKind = "sync_only"
            Entry = ""
            Args = @()
            Requirements = $null
            Url = $null
            SyncClock = $true
        }
    }
}

function Quote-Args {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Parts
    )

    return ($Parts | ForEach-Object {
        if ($_ -match "\s") {
            '"' + $_ + '"'
        } else {
            $_
        }
    }) -join " "
}

$catalog = Get-AppCatalog

if ($ListApps) {
    foreach ($key in $catalog.Keys) {
        Write-Host ("{0,-28} {1}" -f $key, $catalog[$key].DisplayName)
    }
    exit 0
}

if (-not $App) {
    Write-Host "Kullanim: Start-MesApp.ps1 -App <uygulama_kodu>"
    Write-Host ""
    Write-Host "Mevcut uygulamalar:"
    foreach ($key in $catalog.Keys) {
        Write-Host ("  {0,-28} {1}" -f $key, $catalog[$key].DisplayName)
    }
    exit 2
}

if (-not $catalog.Contains($App)) {
    throw "Bilinmeyen uygulama kodu: $App"
}

$config = $catalog[$App]
$workingDir = [string]$config.WorkingDir
$entryKind = [string]$config.EntryKind
$entry = [string]$config.Entry
$requirements = [string]$config.Requirements
$url = [string]$config.Url
$syncClock = if ($config.Contains("SyncClock")) { [bool]$config["SyncClock"] } else { $false }
$urlHints = if ($config.Contains("UrlHints")) { [string[]]$config["UrlHints"] } else { @() }
$openUrls = if ($config.Contains("OpenUrls")) { [string[]]$config["OpenUrls"] } elseif ($url) { @($url) } else { @() }
$envMap = if ($config.Contains("Env")) { [hashtable]$config["Env"] } else { @{} }
if ($WorkshopPc) {
    if ($App -ne 'mes_web') { throw "WorkshopPc sadece Atolye MES icin kullanilabilir." }
    $envMap["MES_WEB_HOST"] = "127.0.0.1"
    $envMap["MES_WEB_TABLET_IPV4"] = ""
    $envMap["MES_WEB_WORKSPACE_LOCAL_PREVIEW"] = "0"
    $envMap["MES_WEB_WORKSPACE_DEMO_DATA"] = "0"
    $envMap["MES_WEB_WORKSPACE_PC_MODE"] = "1"
    $envMap["MES_WEB_MANUAL_COMMAND_ENABLED"] = "0"
    if (-not $env:MES_WEB_CONVEYOR_CONTROL_ENABLED) { $envMap["MES_WEB_CONVEYOR_CONTROL_ENABLED"] = "1" }
    if (-not $env:MES_WEB_GIYOTIN_PROTOCOL4_ENABLED) { $envMap["MES_WEB_GIYOTIN_PROTOCOL4_ENABLED"] = "1" }
    if ($env:MES_WEB_PORT -eq "18880") {
        $envMap["MES_WEB_PORT"] = "18880"
        $envMap["MES_WEB_STATION_PORTS_ENABLED"] = "0"
        $url = "http://127.0.0.1:18880"
    } elseif (-not $ConveyorTest) {
        $envMap["MES_WEB_TABLET_IPV4"] = [string](Get-TabletIPv4)
    }
    $openUrls = @("$url/")
    $urlHints = @("Atolye ana paneli: $url/", "Istasyonlar: $url/?tab=stations")
}
if ($ConveyorTest) {
    if ($App -ne 'mes_web' -or -not $WorkshopPc) { throw "ConveyorTest sadece Atolye MES icin kullanilabilir." }
    $entry = "unittest"
    $url = ""
    $urlHints = @()
    $openUrls = @()
    $envMap = @{}
    $config.Args = @("-v", "tests.test_mes_web_conveyor", "tests.test_mes_web_giyotin")
}
$bindHost = if ($envMap.Contains("MES_WEB_HOST")) { [string]$envMap["MES_WEB_HOST"] } else { "" }
$bindPort = if ($envMap.Contains("MES_WEB_PORT")) { [string]$envMap["MES_WEB_PORT"] } else { "" }
$bindAddress = if ($bindHost -and $bindPort) { "{0}:{1}" -f $bindHost, $bindPort } else { "" }
$healthUrl = if ($bindPort) { "http://127.0.0.1:{0}/health" -f $bindPort } else { "" }

if (-not (Test-Path -LiteralPath $workingDir)) {
    throw "Calisma klasoru bulunamadi: $workingDir"
}

$entryPath = if ($entryKind -eq "script") {
    Join-Path $workingDir $entry
} else {
    $null
}

if ($entryPath -and -not (Test-Path -LiteralPath $entryPath)) {
    throw "Giris dosyasi bulunamadi: $entryPath"
}

$commandPreview = ""
$python = $null
$commandArgs = @()

if ($entryKind -ne "sync_only") {
    $python = Resolve-PythonCommand -WorkingDir $workingDir
    $commandArgs += $python.Prefix
    if ($ConveyorTest) { $commandArgs += "-B" }

    switch ($entryKind) {
        "module" {
            $commandArgs += "-m"
            $commandArgs += $entry
        }
        "script" {
            $commandArgs += $entry
        }
        default {
            throw "Desteklenmeyen entry tipi: $entryKind"
        }
    }

    $commandArgs += [string[]]$config.Args
    $commandPreview = "{0} {1}" -f $python.Exe, (Quote-Args -Parts $commandArgs)
} else {
    $syncScript = Join-Path $repoRoot "raspberry\tools\publish_time_sync.ps1"
    $commandPreview = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$syncScript`" -ApplySystemClock"
}

if ($PrintCommand) {
    Write-Host ("Uygulama      : {0}" -f $config.DisplayName)
    Write-Host ("Calisma klasoru: {0}" -f $workingDir)
    Write-Host ("Komut         : {0}" -f $commandPreview)
    if ($syncClock) {
        Write-Host "Saat senkronu : Observer + Raspberry Pi (otomatik)"
    }
    if ($requirements -and (Test-Path -LiteralPath $requirements)) {
        Write-Host ("Requirements  : {0}" -f $requirements)
    }
    if ($url) {
        Write-Host ("URL           : {0}" -f $url)
    }
    if ($bindAddress) {
        Write-Host ("Dinleme       : {0}" -f $bindAddress)
    }
    foreach ($hint in $urlHints) {
        Write-Host ("URL           : {0}" -f $hint)
    }
    foreach ($openUrl in $openUrls) {
        Write-Host ("Tarayici      : {0}" -f $openUrl)
    }
    foreach ($key in $envMap.Keys) {
        Write-Host ("ENV           : {0}={1}" -f $key, $envMap[$key])
    }
    exit 0
}

Write-Host ("Baslatiliyor: {0}" -f $config.DisplayName)
Write-Host ("Calisma klasoru: {0}" -f $workingDir)
if ($url) {
    Write-Host ("Hazir olunca tarayicidan ac: {0}" -f $url)
}
if ($bindAddress) {
    Write-Host ("Ag dinleme adresi: {0}" -f $bindAddress)
}
foreach ($hint in $urlHints) {
    Write-Host ("Link          : {0}" -f $hint)
}
if ($OpenBrowser -and $openUrls.Count -gt 0 -and $healthUrl) {
    Write-Host "Tarayici      : sunucu hazir olunca ana panel acilacak."
}
if ($requirements -and (Test-Path -LiteralPath $requirements)) {
    Write-Host ("Bagimlilik gerekirse: python -m pip install -r {0}" -f $requirements)
}
Write-Host ""

if ($syncClock) {
    Invoke-RaspberryClockSync -RepoRoot $repoRoot
}

if ($entryKind -eq "sync_only") {
    exit 0
}

Push-Location $workingDir
try {
    foreach ($key in $envMap.Keys) {
        [System.Environment]::SetEnvironmentVariable($key, [string]$envMap[$key], "Process")
    }
    if ($OpenBrowser -and $healthUrl -and $openUrls.Count -gt 0) {
        Start-BrowserOpenWhenReady -HealthUrl $healthUrl -Urls $openUrls
    }
    & $python.Exe @commandArgs
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
} finally {
    Pop-Location
}

exit $exitCode
