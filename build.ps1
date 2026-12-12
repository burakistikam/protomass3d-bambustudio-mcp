$ErrorActionPreference = 'Stop'
$net = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$wpf = Join-Path $net 'WPF'
$source = Join-Path $PSScriptRoot 'Fields.cs'
$output = Join-Path $PSScriptRoot 'Fields.exe'
& "$net\csc.exe" /nologo /optimize+ /target:exe "/out:$output" "/reference:$wpf\UIAutomationClient.dll" "/reference:$wpf\UIAutomationTypes.dll" "/reference:$wpf\WindowsBase.dll" $source
if ($LASTEXITCODE -ne 0) { throw 'Could not compile Fields.cs' }
