[CmdletBinding(SupportsShouldProcess)]
param()
$ErrorActionPreference='Stop'
$admin=[Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
if (!$WhatIfPreference -and !$admin.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {throw 'Run PowerShell as administrator.'}
$task=Get-ScheduledTask -TaskName 'BookLeaf Startup' -TaskPath '\'
if ($task.State -eq 'Running' -and $PSCmdlet.ShouldProcess('BookLeaf Startup','Stop running task')) {
    Stop-ScheduledTask -InputObject $task
    Start-Sleep 2
}
function Stop-BookLeafGroup($label,$filter) {
    foreach($proc in (Get-CimInstance Win32_Process | Where-Object $filter)){
        if ($PSCmdlet.ShouldProcess("$label PID $($proc.ProcessId)",'Stop')) {
            $live=Get-Process -Id $proc.ProcessId -ErrorAction SilentlyContinue
            if ($live -and [math]::Abs(($live.StartTime-$proc.CreationDate).TotalSeconds) -lt 1){
                Stop-Process -InputObject $live -Force -ErrorAction SilentlyContinue
            }
        }
    }
}
Stop-BookLeafGroup 'BookLeaf monitor/dashboard' { $_.Name -eq 'python.exe' -and $_.CommandLine -match 'scripts[\\/]bookleaf_watch\.py' }
Stop-BookLeafGroup 'n8n' { $_.Name -eq 'node.exe' -and $_.CommandLine -match 'node_modules[\\/]n8n[\\/]bin[\\/]n8n"?\s+start' }
Stop-BookLeafGroup 'BookLeaf API' { $_.Name -eq 'python.exe' -and $_.CommandLine -match 'uvicorn workflows\.intake_pipeline:app' }
$owners=@(Get-NetTCPConnection -LocalPort 7860 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess)
Stop-BookLeafGroup 'Gradio' { $_.ProcessId -in $owners -and $_.Name -eq 'python.exe' -and $_.CommandLine -match 'ui[\\/]app\.py' }
Stop-BookLeafGroup 'Ollama tray' { $_.Name -eq 'ollama app.exe' }
Stop-BookLeafGroup 'Ollama server and models' { $_.Name -eq 'ollama.exe' -and $_.CommandLine -match '\s(serve|runner)(\s|$)' }
if (!$WhatIfPreference) {
    Start-Sleep 12
    $open=Get-NetTCPConnection -LocalPort 5678,5679,8000,7860,11434 -State Listen -ErrorAction SilentlyContinue
    if($open){$open | Format-Table LocalPort,OwningProcess;throw 'Some ports are still listening.'}
    'BookLeaf and Ollama ports are closed. Boot task remains enabled.'
}
