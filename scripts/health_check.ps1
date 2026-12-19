$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    & (Join-Path $root "health_check.ps1") @args
} finally {
    Pop-Location
}
