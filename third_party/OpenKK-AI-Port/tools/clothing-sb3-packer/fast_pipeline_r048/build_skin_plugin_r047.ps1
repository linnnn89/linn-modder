param([string]$Sb3Root = '<OPENKK_ROOT>/tools\portable-tools\SB3UGS')
$ErrorActionPreference = 'Stop'
$compiler = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$output = Join-Path $PSScriptRoot 'sb3_plugin\KKCharaCandidateSkinR047.dll'
$references = @('SB3Utility.dll', 'SlimDX.dll', 'plugins\UnityBase.dll', 'plugins\UnityPlugin.dll', 'plugins\SB3UtilityPlugins.dll') | ForEach-Object { "/reference:$(Join-Path $Sb3Root $_)" }
$source = Join-Path $PSScriptRoot 'sb3_plugin\KKCharaCandidateSkinV002R030.cs'
$native = Join-Path $PSScriptRoot 'sb3_plugin\KKCharaNativeBindSpaceV001.cs'
& $compiler /nologo /target:library "/out:$output" $references $source $native
if ($LASTEXITCODE -ne 0) { throw "R047 skin plugin compilation failed: $LASTEXITCODE" }
Get-FileHash -Algorithm SHA256 -LiteralPath $output

