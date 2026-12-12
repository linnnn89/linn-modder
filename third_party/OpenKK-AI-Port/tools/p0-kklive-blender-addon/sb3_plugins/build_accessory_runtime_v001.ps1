param(
    [string]$Sb3Root = '<OPENKK_ROOT>/tools\portable-tools\SB3UGS',
    [string]$TutorialSourceDll = '<OPENKK_ROOT>\artifacts\exusiai-new-covenant-koikatu-port\20-clothing\p5-tutorial-runtime-source-v001-r010\JougasakiMikaSSROutfitsV1\automation\KKCharaTutorialP5GenericComponentsV001.dll'
)

$ErrorActionPreference = 'Stop'
$compiler = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$source = Join-Path $PSScriptRoot 'KKLiveAccessoryRuntimeV001.cs'
$output = Join-Path $PSScriptRoot 'KKLiveAccessoryRuntimeV001.dll'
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
