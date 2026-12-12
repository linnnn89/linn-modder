param([string]$Sb3Root = '<OPENKK_ROOT>/tools\portable-tools\SB3UGS')
$ErrorActionPreference = 'Stop'
$compiler = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$source = Join-Path $PSScriptRoot 'sb3_plugin\KKCharaCandidateHalfImportV001.cs'
$output = Join-Path $PSScriptRoot 'sb3_plugin\KKCharaCandidateHalfImportV001.dll'
$staged = "$output.next"
if (Test-Path -LiteralPath $staged) { throw "Stale compilation output: $staged" }
$references = @('SB3Utility.dll', 'SlimDX.dll') | ForEach-Object { "/reference:$(Join-Path $Sb3Root $_)" }
& $compiler /nologo /target:library "/out:$staged" $references $source
if ($LASTEXITCODE -ne 0) { throw "Half import plugin compilation failed: $LASTEXITCODE" }
Move-Item -LiteralPath $staged -Destination $output -Force
Get-FileHash -Algorithm SHA256 -LiteralPath $output
