[CmdletBinding()]
param(
    [string]$Sb3Root = '<OPENKK_ROOT>/tools\portable-tools\SB3UGS',
    [string]$OutputPath = (Join-Path $PSScriptRoot 'KKLiveMaterialAppearanceClosureV003R006R006R002.dll')
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$compiler = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$sourcePath = Join-Path $PSScriptRoot 'KKLiveMaterialAppearanceClosureV003R006R006.cs'
$basePlugin = Join-Path $PSScriptRoot 'KKLiveMaterialAppearanceClosureV003R006R004.dll'
$references = @(
    (Join-Path $Sb3Root 'SB3Utility.dll'),
    (Join-Path $Sb3Root 'plugins\SB3UtilityPlugins.dll'),
    (Join-Path $Sb3Root 'plugins\SB3UtilityPP.dll'),
    (Join-Path $Sb3Root 'plugins\UnityBase.dll'),
    (Join-Path $Sb3Root 'plugins\UnityPlugin.dll'),
    (Join-Path $Sb3Root 'SlimDX.dll'),
    $basePlugin
)
if (Test-Path -LiteralPath $OutputPath) { throw "Versioned plugin output already exists: $OutputPath" }
foreach ($requiredPath in @($compiler, $sourcePath) + $references) {
    if (-not (Test-Path -LiteralPath $requiredPath -PathType Leaf)) {
        throw "Required build input does not exist: $requiredPath"
    }
}
$compilerArgs = @('/nologo', '/target:library', '/optimize+', "/out:$OutputPath")
foreach ($referencePath in $references) { $compilerArgs += "/reference:$referencePath" }
$compilerArgs += $sourcePath
& $compiler @compilerArgs
if ($LASTEXITCODE -ne 0) { throw "C# compiler failed with exit code $LASTEXITCODE" }
$artifact = Get-Item -LiteralPath $OutputPath
$hash = Get-FileHash -Algorithm SHA256 -LiteralPath $OutputPath
[pscustomobject]@{ Path = $artifact.FullName; Length = $artifact.Length; SHA256 = $hash.Hash }
