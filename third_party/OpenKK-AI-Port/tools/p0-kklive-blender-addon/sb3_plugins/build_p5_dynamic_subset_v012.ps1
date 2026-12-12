param(
    [string]$Sb3Root = '<OPENKK_ROOT>/tools\portable-tools\SB3UGS',
    [string]$TutorialSourceDll = '<USER_HOME>\Documents\KKchara\p4_tutorial_source_automation_v001\KKCharaTutorialP4P5SourceV001.dll'
)

$ErrorActionPreference = 'Stop'
$compiler = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$source = Join-Path $PSScriptRoot 'KKLiveP5DynamicSubsetV012.cs'
$output = Join-Path $PSScriptRoot 'KKLiveP5DynamicSubsetV012.dll'
$references = @(
    (Join-Path $Sb3Root 'SB3Utility.dll'),
    (Join-Path $Sb3Root 'plugins\SB3UtilityPlugins.dll'),
    (Join-Path $Sb3Root 'plugins\UnityBase.dll'),
    (Join-Path $Sb3Root 'plugins\UnityPlugin.dll'),
    (Join-Path $Sb3Root 'SlimDX.dll'),
    $TutorialSourceDll
)

foreach ($required in @($compiler, $source) + $references) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) {
        throw "Missing build input: $required"
    }
}

$arguments = @('/nologo', '/target:library', "/out:$output")
foreach ($reference in $references) {
    $arguments += "/reference:$reference"
}
$arguments += $source
& $compiler @arguments
if ($LASTEXITCODE -ne 0) {
    throw "csc failed with exit code $LASTEXITCODE"
}
Get-FileHash -LiteralPath $output -Algorithm SHA256
