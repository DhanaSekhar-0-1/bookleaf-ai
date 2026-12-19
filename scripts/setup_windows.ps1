$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    & (Join-Path $root "setup_windows.ps1") @args
} finally {
    Pop-Location
}
