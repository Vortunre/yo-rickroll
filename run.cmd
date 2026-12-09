@echo off
rem run.cmd — запуск без установки и без PATH.
rem Рядом должны лежать rick.exe (и rick.dat) либо rick.py.
chcp 65001 >nul
setlocal
set "HERE=%~dp0"

if exist "%HERE%rick.exe" (
    "%HERE%rick.exe" %*
    exit /b %ERRORLEVEL%
)

set "PYEXE="
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
    if not defined PYEXE if exist "%%~fD\python.exe" set "PYEXE=%%~fD\python.exe"
)
if not defined PYEXE for /f "delims=" %%P in ('where python 2^>nul') do (
    if not defined PYEXE "%%P" -c "import sys" >nul 2>&1 && set "PYEXE=%%P"
)
if defined PYEXE if exist "%HERE%rick.py" (
    "%PYEXE%" "%HERE%rick.py" %*
    exit /b %ERRORLEVEL%
)

if exist "%HERE%play.ps1" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%HERE%play.ps1" -Path "%HERE%rick.dat"
    exit /b %ERRORLEVEL%
)

echo rick.exe / rick.py / rick.dat not found next to %HERE%
exit /b 1
