# Builds TradeBot0 for Windows: the app folder, then its installer.
#
#   .\build_exe.ps1                  app and installer
#   .\build_exe.ps1 -SkipInstaller   app only
#
# What goes into the app is decided in TradeBot0_Arena.spec, the installer in TradeBot0.iss.
param([switch]$SkipInstaller)

$ErrorActionPreference = "Stop"
$python = ".venv\Scripts\python.exe"
$exe = "dist\TradeBot0_Arena\TradeBot0_Arena.exe"

Push-Location $PSScriptRoot
$previousPath = $env:PATH
try {
    if (-not (Test-Path $python)) {
        throw "Python not found at $python. Create .venv and install requirements.txt first."
    }

    # Only a copy started from dist locks the files being rebuilt; an installed one does not.
    $dist = Join-Path $PSScriptRoot "dist\*"
    if (Get-Process -Name "TradeBot0_Arena" -ErrorAction SilentlyContinue | Where-Object { $_.Path -like $dist }) {
        throw "TradeBot0 is running from the dist folder. Close it (Save & Exit keeps the session), then build again."
    }

    # A .venv based on Anaconda keeps its C libraries (ffi, libssl, sqlite3, ...) here.
    $condaLibraries = Join-Path (& $python -c "import sys; print(sys.base_prefix)") "Library\bin"
    if (Test-Path $condaLibraries) { $env:PATH = "$condaLibraries;$env:PATH" }

    Write-Host "[*] Packaging the app..." -ForegroundColor Cyan
    & $python -m PyInstaller --noconfirm --log-level WARN TradeBot0_Arena.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

    Write-Host "[*] Checking the packaged app (--self-test)..." -ForegroundColor Cyan
    $testData = Join-Path $env:TEMP ("tb0_selftest_" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $testData | Out-Null
    $env:TRADEBOT0_DATA_DIR = $testData
    $env:TRADEBOT0_OFFLINE = "1"
    try {
        $run = Start-Process -FilePath $exe -ArgumentList "--self-test" -Wait -PassThru
        if ($run.ExitCode -ne 0) { throw "Self-test failed with exit code $($run.ExitCode)" }
    } finally {
        Remove-Item Env:TRADEBOT0_DATA_DIR, Env:TRADEBOT0_OFFLINE
        Remove-Item -Recurse -Force $testData -ErrorAction SilentlyContinue
    }
    Write-Host "[+] App ready: $exe" -ForegroundColor Green

    if ($SkipInstaller) { return }
    $iscc = @("$env:LOCALAPPDATA\Programs", ${env:ProgramFiles(x86)}, $env:ProgramFiles) |
        ForEach-Object { Join-Path $_ "Inno Setup 6\ISCC.exe" } |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) {
        Write-Host "[!] Installer skipped: Inno Setup 6.7 or later is not installed (https://jrsoftware.org/isdl.php)." -ForegroundColor Yellow
        return
    }

    Write-Host "[*] Compiling the installer..." -ForegroundColor Cyan
    & $iscc /Q TradeBot0.iss
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed with exit code $LASTEXITCODE" }
    $setup = Get-ChildItem "installer-output\TradeBot0Setup-V*.exe" | Sort-Object LastWriteTime | Select-Object -Last 1
    Write-Host ("[+] Installer ready: installer-output\{0} ({1:N1} MB)" -f $setup.Name, ($setup.Length / 1MB)) -ForegroundColor Green
    Write-Host "    SHA-256: $((Get-FileHash $setup.FullName -Algorithm SHA256).Hash)"
} finally {
    $env:PATH = $previousPath
    Pop-Location
}
