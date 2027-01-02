@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
if exist ".bancut\venv\Scripts\python.exe" (
    ".bancut\venv\Scripts\python.exe" -m scripts.publish %*
) else (
    python -m scripts.publish %*
)
set "result=%errorlevel%"
popd
if "%~1"=="" pause
exit /b %result%
