@echo off
pushd "%~dp0"
".venv\Scripts\python.exe" app.py %*
set "WT_EXIT=%ERRORLEVEL%"
popd
if not "%WT_EXIT%"=="0" pause
exit /b %WT_EXIT%
