# Build the interactive KOMPAS v24 package without installing it.
param([switch]$Standalone)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root 'native\Razvertka'
$bin = Join-Path $root 'build\stage1\bin'
if ($Standalone) { $bin = Join-Path $root 'build\package\native' }

if ([string]::IsNullOrWhiteSpace($env:KOMPAS_SDK)) {
    throw 'Укажите в KOMPAS_SDK каталог SDK КОМПАС-3D v24.'
}
foreach ($item in 'Include\KAPI7Dual.h', 'lib64\kAPI7.lib', 'lib\kAPI7.tlb', 'lib\ksConstants.tlb', 'lib\ksConstants3D.tlb') {
    $path = Join-Path $env:KOMPAS_SDK $item
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Не найден файл SDK КОМПАС-3D v24 $path"
    }
}

$python = & python -B -c 'import sys, pythoncom, win32com.client, win32event, win32process, tkinter; print(sys.executable)'
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Для локальной сборки нужен Python с pywin32 и Tk.'
}

$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vs = & $vswhere -latest -products '*' -version '[17.0,18.0)' -requires Microsoft.Component.MSBuild Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if ($LASTEXITCODE -ne 0 -or -not $vs) {
    throw 'Не найдены MSBuild и инструменты C++ x64 для Visual Studio 2022.'
}
$msbuild = Join-Path $vs 'MSBuild\Current\Bin\MSBuild.exe'
$version = (Get-Content -LiteralPath (Join-Path $vs 'VC\Auxiliary\Build\Microsoft.VCToolsVersion.v143.default.txt') -Raw).Trim()
$dumpbin = Join-Path $vs "VC\Tools\MSVC\$version\bin\Hostx64\x64\dumpbin.exe"

& $msbuild (Join-Path $source 'Razvertka.vcxproj') /nologo /verbosity:minimal /p:Configuration=Release /p:Platform=x64 "/p:Standalone=$($Standalone.IsPresent)"
if ($LASTEXITCODE -ne 0) {
    throw "Сборка завершилась с кодом $LASTEXITCODE."
}

$library = Join-Path $bin 'Razvertka.rtw'
$info = & $dumpbin /nologo /headers /exports $library
if ($LASTEXITCODE -ne 0 -or -not ($info -match '^\s*8664 machine \(x64\)')) {
    throw "Не подтверждён формат x64 для $library"
}
foreach ($export in '1\s+\w+\s+\w+\s+LIBRARYENTRY', '2\s+\w+\s+\w+\s+LIBRARYID') {
    if (-not ($info -cmatch "^\s*$export\s*$")) {
        throw 'Проверьте экспорт LIBRARYENTRY @1 и LIBRARYID @2 в Razvertka.rtw.'
    }
}

# Keep the source diffable in UTF-8, ship UTF-16LE with BOM like the v24 toolbars.
$xml = Get-Content -LiteralPath (Join-Path $source 'Razvertka.xml') -Raw -Encoding utf8
$null = [xml]$xml
[System.IO.File]::WriteAllText((Join-Path $bin 'Razvertka.xml'), $xml, [System.Text.Encoding]::Unicode)
if ($Standalone) {
    Write-Output "Готово. Автономная библиотека x64 и XML в $bin"
    return
}
# Local development only. Do not distribute the absolute interpreter and checkout paths.
@('[worker]', "Python=$python", "Root=$root", 'Mode=interactive') | Set-Content -LiteralPath (Join-Path $bin 'Razvertka.ini') -Encoding unicode
Write-Output "Готово. Razvertka.rtw (x64), Razvertka.xml и локальный Razvertka.ini в $bin"
