@echo off
setlocal
cd /d "%~dp0" || exit /b 1
start "BookLeaf" cmd.exe /c BookLeaf.cmd --dashboard-only
for /L %%i in (1,1,60) do (
  curl.exe -fs http://127.0.0.1:11434/api/tags --max-time 2 >nul && goto warm
  powershell.exe -NoProfile -NonInteractive -Command "Start-Sleep -Seconds 2"
)
echo Ollama did not become ready.
set warm=1
goto portal
:warm
curl.exe -fsS --max-time 180 http://127.0.0.1:11434/api/generate -H "Content-Type: application/json" -d "{\"model\":\"mistral:7b-instruct\",\"keep_alive\":\"15m\"}"
set "warm=%errorlevel%"
:portal
echo.
echo Checking the Author Submission Portal...
call BookLeaf.cmd --open-portal
if errorlevel 1 exit /b 1
exit /b %warm%

