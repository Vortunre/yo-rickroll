@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "RUSTC=rustc"
where rustc >nul 2>&1 || set "RUSTC="
if not defined RUSTC if exist "%USERPROFILE%\.cargo\bin\rustc.exe" set "RUSTC=%USERPROFILE%\.cargo\bin\rustc.exe"
if not defined RUSTC if exist "C:\orbita\tools\rust\rustup\toolchains" for /d %%T in ("C:\orbita\tools\rust\rustup\toolchains\*") do if exist "%%~fT\bin\rustc.exe" set "RUSTC=%%~fT\bin\rustc.exe"

if not defined RUSTC (
  echo rustc не найден: поставьте Rust с https://rustup.rs и повторите.
  exit /b 1
)

echo собираю rick.exe ...
"%RUSTC%" -O -o rick.exe src\rick.rs
if errorlevel 1 exit /b 1
echo готово: rick.exe
