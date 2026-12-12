$ErrorActionPreference = 'Stop'

$compiler = 'C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe'
$toolRoot = '<OPENKK_ROOT>/tools\portable-tools\SB3UGS'
$source = Join-Path $PSScriptRoot 'KKLiveP4TargetAppearanceV001.cs'
$output = Join-Path $PSScriptRoot 'KKLiveP4TargetAppearanceV001.dll'
$references = @(
    (Join-Path $toolRoot 'SlimDX.dll'),
    (Join-Path $toolRoot 'SB3Utility.dll'),
    (Join-Path $toolRoot 'plugins\SB3UtilityPP.dll'),
    (Join-Path $toolRoot 'plugins\SB3UtilityPlugins.dll'),
    (Join-Path $toolRoot 'plugins\UnityBase.dll'),
    (Join-Path $toolRoot 'plugins\UnityPlugin.dll')
)

foreach ($required in @($compiler, $source) + $references) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) {
        throw "Missing compile input: $required"
    }
}
if (Test-Path -LiteralPath $output -PathType Leaf) {
    throw "Refusing to overwrite compiled target appearance plugin: $output"
}

$arguments = @('/nologo', '/target:library', "/out:$output")
$arguments += $references | ForEach-Object { "/reference:$_" }
$arguments += $source
& $compiler @arguments
if ($LASTEXITCODE -ne 0) {
    throw "KKLive P4 target appearance plugin compilation failed with exit code $LASTEXITCODE"
}

$compiled = Get-Item -LiteralPath $output
Write-Output "KKLIVE_P4_TARGET_APPEARANCE_PLUGIN=$($compiled.FullName)"
Write-Output "KKLIVE_P4_TARGET_APPEARANCE_PLUGIN_BYTES=$($compiled.Length)"
