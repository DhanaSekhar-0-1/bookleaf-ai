$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    & (Join-Path $root "start_pipeline.ps1") @args
} finally {
    Pop-Location
}
