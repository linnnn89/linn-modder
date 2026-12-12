param([string]$Sb3Root = '<OPENKK_ROOT>/tools\portable-tools\SB3UGS')
$ErrorActionPreference = 'Stop'
$compiler = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$source = Join-Path $PSScriptRoot 'sb3_plugin\KKCharaFastPipelineProcessV001.cs'
$output = Join-Path $PSScriptRoot 'sb3_plugin\KKCharaFastPipelineProcessV001.dll'
$staged = "$output.next"
$reference = Join-Path $Sb3Root 'SB3Utility.dll'
foreach ($required in @($compiler, $source, $reference)) {
  if (-not (Test-Path -LiteralPath $required -PathType Leaf)) { throw "Missing build input: $required" }
}
if (Test-Path -LiteralPath $staged) { throw "stale staged output: $staged" }
& $compiler /nologo /target:library "/out:$staged" "/reference:$reference" $source
if ($LASTEXITCODE -ne 0) { throw "csc failed with exit code $LASTEXITCODE" }
if (Test-Path -LiteralPath $output -PathType Leaf) {
  Move-Item -LiteralPath $staged -Destination $output -Force
} else {
  [System.IO.File]::Move($staged, $output)
}
Get-FileHash -Algorithm SHA256 -LiteralPath $output
