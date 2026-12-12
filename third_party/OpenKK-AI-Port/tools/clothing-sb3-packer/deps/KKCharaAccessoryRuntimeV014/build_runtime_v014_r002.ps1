param(
    [string]$Sb3Root = '<OPENKK_ROOT>/tools\portable-tools\SB3UGS'
)

$ErrorActionPreference = 'Stop'
$compiler = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$source = Join-Path $PSScriptRoot 'KKCharaAccessoryRuntimeV014.cs'
$output = Join-Path $PSScriptRoot 'KKCharaAccessoryRuntimeV014R002.dll'
$references = @(
    (Join-Path $Sb3Root 'SB3Utility.dll'),
    (Join-Path $Sb3Root 'plugins\SB3UtilityPlugins.dll'),
    (Join-Path $Sb3Root 'plugins\SB3UtilityPP.dll'),
    (Join-Path $Sb3Root 'plugins\UnityBase.dll'),
    (Join-Path $Sb3Root 'plugins\UnityPlugin.dll'),
    (Join-Path $Sb3Root 'SlimDX.dll')
)

if (Test-Path -LiteralPath $output -PathType Leaf) { throw "fail-if-exists: $output" }
foreach ($required in @($compiler, $source) + $references) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) { throw "Missing build input: $required" }
}
$arguments = @('/nologo', '/target:library', "/out:$output")
foreach ($reference in $references) { $arguments += "/reference:$reference" }
$arguments += $source
& $compiler @arguments
if ($LASTEXITCODE -ne 0) { throw "csc failed with exit code $LASTEXITCODE" }
Get-Item -LiteralPath $output | Select-Object FullName, Length
