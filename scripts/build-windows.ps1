$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $compiler /nologo /target:winexe /platform:x64 /optimize+ /win32icon:scripts\bancut.ico /out:BANCUT.exe packaging\Launcher.cs
if ($LASTEXITCODE) { throw 'BANCUT.exe compilation failed.' }
