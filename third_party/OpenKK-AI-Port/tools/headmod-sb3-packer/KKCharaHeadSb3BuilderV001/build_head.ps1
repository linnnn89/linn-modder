param(
    [Parameter(Mandatory=$true)][string]$Fbx,
    [Parameter(Mandatory=$true)][string]$TextureDir,
    [Parameter(Mandatory=$true)][string]$OutputDir,
    [string]$Template='tools/headmod-sb3-packer/KKCharaheadmod\bo_head_00.unity3d',
    [string]$MaterialDonor='tools/headmod-sb3-packer/KKCharaheadmod\mizuki_headmod_v2.unity3d',
    [string]$Sb3Root='<OPENKK_ROOT>/tools\source\KoikatsuModdingTools\Tools\SB3UGS',
    [string]$Blender = $env:BLENDER_EXE
)
$ErrorActionPreference='Stop'
foreach($path in @($Fbx,$TextureDir,$Template,$MaterialDonor,$Blender,$Sb3Root)) {
    if(!(Test-Path -LiteralPath $path)){throw "Input missing: $path"}
}
if(Test-Path -LiteralPath $OutputDir){throw "Use a NEW output folder; refusing overwrite: $OutputDir"}
$null=New-Item -ItemType Directory -Path $OutputDir
$OutputDir=(Resolve-Path -LiteralPath $OutputDir).Path
& "$PSScriptRoot\build_plugin.ps1" -Sb3Root $Sb3Root
$transform=Join-Path $OutputDir 'fbx-mesh-transforms.json'
& $Blender --background --factory-startup --python "$PSScriptRoot\inspect_fbx_model_transforms.py" -- $Fbx $transform *> (Join-Path $OutputDir 'transform.log')
if(!(Test-Path -LiteralPath $transform)){throw 'FBX transform extraction failed; inspect transform.log'}
function S([string]$p){return $p.Replace('\','/')}
$null=New-Item -ItemType Directory -Path (Join-Path $OutputDir 'abdata')
$bundle=Join-Path $OutputDir 'abdata\Exusiai_Head_H15_review.unity3d'
$buildReport=Join-Path $OutputDir 'build-report.json'
$header=@"
LoadPlugin(PluginDirectory+"UnityPlugin.dll")
LoadPlugin(PluginDirectory+"SB3UtilityPlugins.dll")
LoadPlugin(PluginDirectory+"SB3UtilityFBX.dll")
LoadPlugin("$(S "$PSScriptRoot\KKCharaHeadSb3V001.dll")")
"@
$script=@"
$header
stock=OpenUnity3d(path="$(S $Template)")
mizuki=OpenUnity3d(path="$(S $MaterialDonor)")
fbx=ImportFbx(path="$(S $Fbx)", averageNormals=False, negateQuaternionFlips=False, forceTypeSampled=False)
workspace=ImportedEditor(fbx)
BuildHeadV001(parser=stock,materialDonor=mizuki,workspace=workspace,transformPath="$(S $transform)",textureDir="$(S $TextureDir)",reportPath="$(S $buildReport)")
SaveHeadV001(parser=stock,path="$(S $bundle)")
"@
$encoding=New-Object System.Text.UTF8Encoding($false)
$scriptPath=Join-Path $OutputDir 'build.sb3.txt'
[IO.File]::WriteAllText($scriptPath,$script,$encoding)
Push-Location -LiteralPath $Sb3Root
try {& '.\SB3UtilityScript.exe' $scriptPath *> (Join-Path $OutputDir 'build.log')} finally {Pop-Location}
if(!(Test-Path -LiteralPath $buildReport) -or !(Test-Path -LiteralPath $bundle)){throw 'Build did not finish; inspect build.log'}
$inspection=Join-Path $OutputDir 'reopened-inspection.json'
$verify=@"
$header
result=OpenUnity3d(path="$(S $bundle)")
InspectHeadV001(parser=result,reportPath="$(S $inspection)")
AuditHeadBuiltV001(parser=result,reportPath="$(S (Join-Path $OutputDir 'reopened-audit.json'))")
"@
$verifyPath=Join-Path $OutputDir 'reopen.sb3.txt'
[IO.File]::WriteAllText($verifyPath,$verify,$encoding)
Push-Location -LiteralPath $Sb3Root
try {& '.\SB3UtilityScript.exe' $verifyPath *> (Join-Path $OutputDir 'reopen.log')} finally {Pop-Location}
if(!(Test-Path -LiteralPath $inspection)){throw 'Saved bundle failed fresh reopen; inspect reopen.log'}
$auditPath=Join-Path $OutputDir 'reopened-audit.json'
if(!(Test-Path -LiteralPath $auditPath)){throw 'Fresh-open audit did not complete; inspect reopen.log'}
$audit=Get-Content -LiteralPath $auditPath -Raw | ConvertFrom-Json
if($audit.status -ne 'PASS_OFFLINE_HEAD_BUILD'){throw 'Fresh-open audit failed; inspect reopened-audit.json'}
Write-Output "HEAD_SAVED_AND_REOPENED $bundle"
