@echo off
setlocal
pushd "%~dp0" || exit /b 1
title BookLeaf - Startup and Health
".venv\Scripts\python.exe" -B -u scripts\bookleaf_watch.py %*
set "result=%errorlevel%"
popd
exit /b %result%
