$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    & (Join-Path $root "start_ui.ps1") @args
} finally {
    Pop-Location
}
