# install.ps1 - ставит команду "ё" в систему.
# Копирует файлы в %LOCALAPPDATA%\Rickroll и добавляет папку в PATH пользователя.
$ErrorActionPreference = 'Stop'

$src = $PSScriptRoot
$dest = Join-Path $env:LOCALAPPDATA 'Rickroll'
$yo = [string][char]0x0451 + '.cmd'

Write-Host ''
Write-Host '  Установка команды "ё" (рикролл в символах)' -ForegroundColor Cyan
Write-Host '  -----------------------------------------' -ForegroundColor DarkGray

New-Item -ItemType Directory -Force -Path $dest | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $dest 'cache') | Out-Null

$files = @('rick.exe', 'rick.wav', 'ffmpeg.exe', 'ffplay.exe', 'ffprobe.exe', 'rick.py', 'rick.dat', 'play.ps1', 'rick.cmd', 'README.md', 'LICENSE', 'install.ps1', 'install.cmd', 'uninstall.ps1')
$copied = 0
foreach ($f in $files) {
    $p = Join-Path $src $f
    if (Test-Path $p) {
        Copy-Item $p (Join-Path $dest $f) -Force
        $copied++
    }
}
$yoSrc = Join-Path $src $yo
if (Test-Path $yoSrc) {
    Copy-Item $yoSrc (Join-Path $dest $yo) -Force
    $copied++
} else {
    Write-Host "  [!] Не найден файл $yo" -ForegroundColor Yellow
}
# тот же скрипт с расширением .bat — на случай привычки печатать "ё.bat"
$yoBat = [string][char]0x0451 + '.bat'
$batSrc = Join-Path $src $yoBat
if (Test-Path $batSrc) { Copy-Item $batSrc (Join-Path $dest $yoBat) -Force }

# уже скачанный клип переносим вместе с установкой — тогда работает сразу
$cacheSrc = Join-Path $src 'cache'
if (Test-Path $cacheSrc) {
    $clips = Get-ChildItem $cacheSrc -Filter *.mp4 -ErrorAction SilentlyContinue
    foreach ($c in $clips) {
        Copy-Item $c.FullName (Join-Path $dest 'cache') -Force
    }
    if ($clips) { Write-Host ("  клип в кэше: {0:N0} МБ" -f (($clips | Measure-Object Length -Sum).Sum / 1MB)) -ForegroundColor DarkGray }
}

# --- PATH --------------------------------------------------------------------
$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if (-not $userPath) { $userPath = '' }
$parts = $userPath -split ';' | Where-Object { $_ -ne '' }
if ($parts -contains $dest) {
    Write-Host '  PATH: уже прописан' -ForegroundColor DarkGray
} else {
    $newPath = (($parts + $dest) -join ';')
    [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
    Write-Host '  PATH: добавлено' -ForegroundColor Green
}
# чтобы работало и в текущем окне PowerShell
if (($env:Path -split ';') -notcontains $dest) { $env:Path = "$env:Path;$dest" }

# --- проверка окружения -------------------------------------------------------
Write-Host ''
$py = $null
foreach ($d in (Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Programs\Python') -Directory -ErrorAction SilentlyContinue)) {
    $cand = Join-Path $d.FullName 'python.exe'
    if (Test-Path $cand) { $py = $cand; break }
}
if (-not $py) {
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($cmd) {
        & $cmd.Source -c "import sys" 2>$null
        if ($LASTEXITCODE -eq 0) { $py = $cmd.Source }
    }
}
if ($py) { Write-Host "  Python: $py" -ForegroundColor Green }
else { Write-Host '  Python: не найден — будет играть встроенная анимация (без звука)' -ForegroundColor Yellow }

$ff = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue
if ($ff) {
    # путь к ffmpeg, если он не в PATH у пользователя — rick.exe прочитает этот файл
    [IO.File]::WriteAllText((Join-Path $dest 'ffmpeg.path'), $ff.Source, (New-Object Text.UTF8Encoding($false)))
}
if ($ff) { Write-Host "  ffmpeg: $($ff.Source)" -ForegroundColor Green }
else { Write-Host '  ffmpeg: не найден — скачивание клипа недоступно, играет встроенная анимация' -ForegroundColor Yellow }

Write-Host ''
Write-Host '  Готово! Откройте НОВОЕ окно командной строки и введите:' -ForegroundColor Cyan
Write-Host ''
Write-Host '      ё' -ForegroundColor White
Write-Host ''
Write-Host "  Папка: $dest" -ForegroundColor DarkGray
Write-Host '  Удалить: uninstall.ps1 (из той же папки)' -ForegroundColor DarkGray
Write-Host ''
