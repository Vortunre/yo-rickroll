# uninstall.ps1 - убирает команду "ё" и папку установки.
$ErrorActionPreference = 'Stop'

$dest = Join-Path $env:LOCALAPPDATA 'Rickroll'

$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if ($userPath) {
    $parts = $userPath -split ';' | Where-Object { $_ -ne '' -and $_ -ne $dest }
    [Environment]::SetEnvironmentVariable('Path', ($parts -join ';'), 'User')
    Write-Host 'PATH: запись удалена' -ForegroundColor Green
}

if (Test-Path $dest) {
    Remove-Item $dest -Recurse -Force
    Write-Host "Удалено: $dest" -ForegroundColor Green
} else {
    Write-Host "Папка не найдена: $dest" -ForegroundColor DarkGray
}
Write-Host 'Команда "ё" больше не работает в новых окнах.' -ForegroundColor DarkGray
