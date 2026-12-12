param(
    [Parameter(Mandatory=$true, Position=0)][string]$InputBlend,
    [Parameter(Mandatory=$true, Position=1)][string]$OutputFbx,
    [string]$Blender = $env:BLENDER_EXE
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $Blender -PathType Leaf)) { throw "Blender not found: $Blender" }
$sourceBlend = (Resolve-Path -LiteralPath $InputBlend).Path
$destinationFbx = [System.IO.Path]::GetFullPath($OutputFbx)
if ([System.IO.Path]::GetExtension($sourceBlend) -ne '.blend') { throw 'Input must be a .blend file.' }
if ([System.IO.Path]::GetExtension($destinationFbx) -ne '.fbx') { throw 'Output must be an .fbx file.' }
if (Test-Path -LiteralPath $destinationFbx) { throw "Refusing to overwrite: $destinationFbx" }
& $Blender --factory-startup --background $sourceBlend --python-exit-code 1 --python "$PSScriptRoot\export_head_fbx.py" -- --output $destinationFbx
if ($LASTEXITCODE -ne 0) { throw "Head FBX export/check failed (exit $LASTEXITCODE). Read the report; do not use a failed FBX." }
Write-Host "Head FBX and independent round-trip check completed: $destinationFbx"
