@echo off
chcp 65001 >nul
setlocal
set "HERE=%~dp0"
set "PYEXE="

if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PYEXE if exist "C:\Users\79652\AppData\Local\Programs\Python\Python312\python.exe" set "PYEXE=C:\Users\79652\AppData\Local\Programs\Python\Python312\python.exe"
if not defined PYEXE for /f "delims=" %%i in ('where python 2^>nul') do if not defined PYEXE set "PYEXE=%%i"

if not defined PYEXE (
  echo Python 3 not found. Install Python or add it to PATH.
  exit /b 1
)

"%PYEXE%" "%HERE%rick.py" %*
exit /b %ERRORLEVEL%
