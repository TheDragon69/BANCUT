@echo off
setlocal
title BANCUT
pushd "%~dp0" || (pause & exit /b 1)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\start-windows.ps1"
set "result=%errorlevel%"
popd
if not "%result%"=="0" (
    echo.
    echo BANCUT stopped. Check the message above, then double-click BANCUT.bat to retry.
    pause
)
exit /b %result%
