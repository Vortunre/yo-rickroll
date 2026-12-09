@echo off
rem "yo" command - plays the rickroll in symbols
chcp 65001 >nul
setlocal
set "HERE=%~dp0"

rem 1) fast native player: распознанный клип уже в кэше
if exist "%HERE%rick.exe" if exist "%HERE%cache\*.mp4" (
  "%HERE%rick.exe" %*
  if not errorlevel 1 exit /b 0
)

rem 2) python-конвейер: скачает клип и проиграет
set "PYEXE="
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
  if not defined PYEXE if exist "%%~fD\python.exe" set "PYEXE=%%~fD\python.exe"
)
if not defined PYEXE for /f "delims=" %%P in ('where python 2^>nul') do (
  if not defined PYEXE "%%P" -c "import sys" >nul 2>&1 && set "PYEXE=%%P"
)
if not defined PYEXE (
  where py >nul 2>&1 && set "PYEXE=py"
)
if defined PYEXE if exist "%HERE%rick.py" (
  "%PYEXE%" "%HERE%rick.py" %*
  if not errorlevel 1 exit /b 0
)

rem 3) встроенная анимация: ни python, ни ffmpeg, ни сети
if exist "%HERE%rick.exe" (
  "%HERE%rick.exe" anim "%HERE%rick.dat" %*
  exit /b 0
)
if exist "%HERE%play.ps1" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%HERE%play.ps1" -Path "%HERE%rick.dat"
  exit /b 0
)
echo rick.dat not found next to %HERE%
exit /b 1
