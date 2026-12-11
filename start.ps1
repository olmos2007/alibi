# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
#
# One-command launcher for Windows (Windows PowerShell 5.1 or PowerShell 7). From the repository root:
#
#   powershell -ExecutionPolicy Bypass -File .\start.ps1              set up if needed, check, start the app
#   powershell -ExecutionPolicy Bypass -File .\start.ps1 -CheckOnly   set up if needed and check, no server
#   powershell -ExecutionPolicy Bypass -File .\start.ps1 -Port 8502 -NoBrowser
#
# "-ExecutionPolicy Bypass" applies to this one run only; it changes no setting on the computer.
# Steps: pick Python 3.12, 3.14 or 3.13; create .venv if it is missing; run
# "pip install -r requirements.txt" only when requirements.txt changed since the last install
# (or with -Reinstall); run "python -m alibi check"; start Streamlit and open the browser.
# The same steps by hand are in README.md, "Quick start".
param(
    [switch]$CheckOnly,
    [switch]$NoBrowser,
    [switch]$Reinstall,
    [ValidateRange(1, 65535)][int]$Port = 8501
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Continue'
Set-Location -LiteralPath $PSScriptRoot

$Supported = 'import sys; sys.exit(0 if (3, 12) <= sys.version_info[:2] <= (3, 14) else 1)'
$VenvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$Stamp = Join-Path $PSScriptRoot '.venv\alibi-requirements.sha256'

function Stop-Launcher([string]$Message) {
    Write-Host $Message -ForegroundColor Red
    exit 1
}

function Test-Python([string[]]$Command) {
    $rest = @($Command | Select-Object -Skip 1)
    try { & $Command[0] @rest -c $Supported *> $null } catch { return $false }
    return ($LASTEXITCODE -eq 0)
}

function Find-Python {
    $candidates = New-Object System.Collections.ArrayList
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in '3.12', '3.14', '3.13') { [void]$candidates.Add(@('py', "-$v")) }
    }
    foreach ($name in 'python', 'python3') {
        foreach ($c in @(Get-Command $name -CommandType Application -ErrorAction SilentlyContinue)) {
            [void]$candidates.Add(@($c.Path))
        }
    }
    foreach ($candidate in $candidates) {
        if (Test-Python $candidate) { return ,$candidate }
    }
    return $null
}

Write-Host 'CONTRANEXIS (formerly ALIBI) launcher' -ForegroundColor Cyan

# 1. Python environment
if (Test-Path -LiteralPath $VenvPython) {
    if (-not (Test-Python @($VenvPython))) {
        Stop-Launcher '.venv was made with a Python version this project does not support. Delete the .venv folder and run this again.'
    }
    Write-Host '[1/4] Using the existing .venv'
} else {
    $py = Find-Python
    if ($null -eq $py) {
        Stop-Launcher 'Python 3.12, 3.13 or 3.14 was not found. Install Python 3.12 or 3.14 from https://www.python.org/downloads/ and run this again.'
    }
    $rest = @($py | Select-Object -Skip 1)
    $version = [string](& $py[0] @rest -c "import sys; print('%d.%d.%d' % sys.version_info[:3])")
    Write-Host "[1/4] Creating .venv with Python $version ($($py -join ' '))"
    if ($version -like '3.13*') {
        Write-Host '      Note: the automated tests run on Python 3.12 and 3.14; 3.13 is expected to work but is not tested.' -ForegroundColor Yellow
    }
    $hadVenvFolder = Test-Path -LiteralPath '.venv'
    & $py[0] @rest -m venv .venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $VenvPython)) {
        if (-not $hadVenvFolder -and (Test-Path -LiteralPath '.venv')) {
            Remove-Item -LiteralPath '.venv' -Recurse -Force -ErrorAction SilentlyContinue
        }
        Stop-Launcher 'Could not create .venv (see the message above).'
    }
}

# 2. Packages, only when requirements.txt changed since the last successful install
$want = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $PSScriptRoot 'requirements.txt')).Hash.ToLowerInvariant()
$have = ''
if (Test-Path -LiteralPath $Stamp) { $have = ([string](Get-Content -LiteralPath $Stamp -Raw)).Trim() }
if ($Reinstall -or $want -ne $have) {
    Write-Host '[2/4] Installing packages from requirements.txt (the first run downloads about 120 MB)'
    & $VenvPython -m pip install --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE -ne 0) {
        Stop-Launcher 'pip install failed (see the message above). Check the internet connection and run this again.'
    }
    Set-Content -LiteralPath $Stamp -Value $want -Encoding Ascii
} else {
    Write-Host '[2/4] Packages already installed for this requirements.txt (pip skipped; -Reinstall forces it)'
}

# 3. Integrity check of the bundled case
Write-Host '[3/4] Checking the bundled case: python -m alibi check'
& $VenvPython -m alibi check
if ($LASTEXITCODE -ne 0) {
    Stop-Launcher 'The check failed (see the lines above). If a package is missing, run again with -Reinstall.'
}
if ($CheckOnly) {
    Write-Host 'Check-only run finished: the app is ready to start.' -ForegroundColor Green
    exit 0
}

# 4. The app (Streamlit listens on 127.0.0.1 only, see .streamlit/config.toml)
$url = "http://127.0.0.1:$Port"
Write-Host "[4/4] Starting the app at $url (stop it with Ctrl+C)" -ForegroundColor Green
$opener = $null
if (-not $NoBrowser) {
    # Opens the browser once the server answers, so the page never shows "connection refused".
    $opener = Start-Job -ArgumentList $url -ScriptBlock {
        param($u)
        for ($i = 0; $i -lt 240; $i++) {
            try {
                $r = Invoke-WebRequest -UseBasicParsing -Uri "$u/_stcore/health" -TimeoutSec 2
                if ($r.StatusCode -eq 200) { Start-Process $u; return }
            } catch { }
            Start-Sleep -Milliseconds 500
        }
    }
}
& $VenvPython -m streamlit run app.py --server.port $Port
$code = $LASTEXITCODE
if ($null -ne $opener) { Remove-Job -Job $opener -Force -ErrorAction SilentlyContinue }
exit $code
