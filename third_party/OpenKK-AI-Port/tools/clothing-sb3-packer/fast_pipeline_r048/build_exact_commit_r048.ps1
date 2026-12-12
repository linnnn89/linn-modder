param([string]$Sb3Root = '<OPENKK_ROOT>/tools\portable-tools\SB3UGS')
$ErrorActionPreference = 'Stop'
$compiler = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$references = @('SB3Utility.dll','plugins\SB3UtilityPlugins.dll','plugins\UnityPlugin.dll','plugins\UnityBase.dll')
$arguments = @('/nologo','/target:library',('/out:' + (Join-Path $PSScriptRoot 'sb3_plugin\KKCharaExactCommitV001.dll')))
foreach ($reference in $references) { $arguments += '/reference:' + (Join-Path $Sb3Root $reference) }
$arguments += Join-Path $PSScriptRoot 'sb3_plugin\KKCharaExactCommitV001.cs'
& $compiler @arguments
if ($LASTEXITCODE -ne 0) { throw 'ExactCommit R048 build failed' }
