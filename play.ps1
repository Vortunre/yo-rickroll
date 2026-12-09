# play.ps1 - plays the bundled ANSI animation (rick.dat).
# Needs only PowerShell: no Python, no ffmpeg, no network.
param(
    [string]$Path = (Join-Path $PSScriptRoot 'rick.dat'),
    [int]$Fps = 18,
    [int]$Loops = 2
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path $Path)) {
    Write-Host "Animation file not found: $Path" -ForegroundColor Red
    exit 1
}

# --- enable ANSI (VT) processing ---------------------------------------------
$src = @'
using System;
using System.Runtime.InteropServices;
public static class RickVt {
    [DllImport("kernel32.dll")] public static extern IntPtr GetStdHandle(int h);
    [DllImport("kernel32.dll")] public static extern bool GetConsoleMode(IntPtr h, out uint m);
    [DllImport("kernel32.dll")] public static extern bool SetConsoleMode(IntPtr h, uint m);
}
'@
try { Add-Type -TypeDefinition $src -ErrorAction Stop } catch { }
try {
    $h = [RickVt]::GetStdHandle(-11)
    $mode = 0
    if ([RickVt]::GetConsoleMode($h, [ref]$mode)) {
        [void][RickVt]::SetConsoleMode($h, $mode -bor 0x4)
    }
} catch { }

# --- read length-prefixed frames ---------------------------------------------
$data = [IO.File]::ReadAllBytes($Path)
$frames = New-Object System.Collections.Generic.List[array]
$i = 0
while ($i + 4 -le $data.Length) {
    $len = [BitConverter]::ToInt32($data, $i)
    $i += 4
    if ($len -le 0 -or ($i + $len) -gt $data.Length) { break }
    $frames.Add(@($i, $len))
    $i += $len
}
if ($frames.Count -eq 0) {
    Write-Host "Animation file is empty or broken: $Path" -ForegroundColor Red
    exit 1
}

$esc = [char]27
$out = [Console]::OpenStandardOutput()
$altOn = [Text.Encoding]::ASCII.GetBytes(("{0}[?1049h{0}[?25l{0}[2J" -f $esc))
$reset = [Text.Encoding]::ASCII.GetBytes(("{0}[0m{0}[?25h{0}[?1049l" -f $esc))

try {
    $out.Write($altOn, 0, $altOn.Length)
    $out.Flush()

    $step = 1.0 / [math]::Max(1, $Fps)
    for ($loop = 0; $loop -lt $Loops; $loop++) {
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $n = 0
        foreach ($f in $frames) {
            $out.Write($data, $f[0], $f[1])
            $out.Flush()
            $n++
            $lag = ($n * $step) - $sw.Elapsed.TotalSeconds
            if ($lag -gt 0.004) {
                Start-Sleep -Milliseconds ([int]($lag * 1000))
            }
        }
    }
}
finally {
    try { $out.Write($reset, 0, $reset.Length); $out.Flush() } catch { }
}
