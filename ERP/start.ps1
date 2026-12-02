$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

$PythonLauncher = Get-Command py -ErrorAction SilentlyContinue
if ($PythonLauncher) {
    $PythonCommand = "py"
    $PythonArguments = @("-3")
} else {
    $PythonLauncher = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonLauncher) {
        throw "Python 3.11 veya üzeri bulunamadı. Python'u kurup PowerShell'i yeniden açın."
    }
    $PythonCommand = "python"
    $PythonArguments = @()
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    & $PythonCommand @PythonArguments -m venv .venv
}
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
& $VenvPython -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.11 veya üzeri gerekiyor. Python sürümünü güncelleyip .venv klasörünü silerek yeniden deneyin."
}
$RequirementsHash = (Get-FileHash "requirements.txt" -Algorithm SHA256).Hash
$RequirementsMarker = Join-Path $ProjectRoot ".venv\.requirements.sha256"
$InstalledRequirementsHash = if (Test-Path $RequirementsMarker) { (Get-Content $RequirementsMarker -Raw).Trim() } else { "" }
if ($InstalledRequirementsHash -ne $RequirementsHash) {
    & $VenvPython -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) {
        throw "Bağımlılıklar kurulamadı. İnternet bağlantısını ve Python paket kurulumunu kontrol edin."
    }
    Set-Content -Path $RequirementsMarker -Value $RequirementsHash -NoNewline -Encoding ascii
}

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host ".env oluşturuldu. ERP_SESSION_SECRET ve ERP_MES_EVENT_SECRET için uzun, birbirinden ayrı sırlar belirleyip start.ps1 dosyasını yeniden çalıştırın."
    exit 1
}

& $VenvPython -m erp_production serve

