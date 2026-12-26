# Run with PowerShell 7 and Python 3.12 x64. Never touch a loaded dev build.
param([string]$Version = '0.23.0')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$work = Join-Path $root 'build\package'
& python -B -c 'import sys, msilib, PyInstaller; sys.exit(0 if sys.version_info[:2] == (3,12) and msilib.AMD64 else 1)'
if ($LASTEXITCODE) { throw 'Для упаковки нужен Python 3.12 x64 с msilib и PyInstaller.' }
& "$PSScriptRoot\build-native.ps1" -Standalone

$exclude = foreach ($module in 'matplotlib','numpy','IPython','pytest','PyQt5','PySide6','pandas','scipy','PIL','jupyter','probes') {
    '--exclude-module'
    $module
}
$originalPath = $env:PATH
try {
    # Conda can run Python without activation, but its extension DLLs then
    # aren't visible to the PyInstaller dependency scanner.
    $dlls = & python -B -c 'import sys; print(sys.prefix + "/Library/bin")'
    if (Test-Path -LiteralPath $dlls) { $env:PATH = "$dlls;$originalPath" }
    & python -B -m PyInstaller --noconfirm --onefile --windowed --noupx --log-level WARN --name RazvertkaWorker --paths $root --specpath $work --workpath "$work\freeze" --distpath "$work\native" @exclude "$root\razvertka\standalone.py"
} finally {
    $env:PATH = $originalPath
}
if ($LASTEXITCODE) { throw 'Не удалось собрать помощник.' }

& python -B -X utf8 "$PSScriptRoot\package_v24.py" $Version
if ($LASTEXITCODE) { throw 'Ошибка упаковки комплекта.' }
