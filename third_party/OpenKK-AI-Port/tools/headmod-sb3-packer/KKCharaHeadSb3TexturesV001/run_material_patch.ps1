param([Parameter(Mandatory=$true)][string]$Manifest,[switch]$Plan)
$ErrorActionPreference='Stop'
$manifestPath=(Resolve-Path -LiteralPath $Manifest).Path
$job=Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
if($job.schema -ne 'kkchara.head.material-patch.v1'){throw 'Unsupported manifest schema'}
foreach($key in @('sourceBundle','faceTexture','specialTexture','detailMaskTexture')) {
    $value=[string]$job.$key
    if(-not [IO.Path]::IsPathRooted($value) -or -not (Test-Path -LiteralPath $value -PathType Leaf)){throw "Missing absolute input: $key $value"}
}
foreach($key in @('faceTexture','specialTexture','detailMaskTexture')) {
    if([IO.Path]::GetExtension([string]$job.$key) -ine '.png'){throw "PNG required: $key"}
}
if(-not [IO.Path]::IsPathRooted([string]$job.outputDirectory)){throw 'outputDirectory must be absolute'}
$outputDir=[IO.Path]::GetFullPath([string]$job.outputDirectory)
if(Test-Path -LiteralPath $outputDir){throw "Refusing existing output directory: $outputDir"}
$bundleName=[string]$job.outputBundleName
if([IO.Path]::GetFileName($bundleName) -ne $bundleName -or [IO.Path]::GetExtension($bundleName) -ine '.unity3d'){throw 'outputBundleName must be a unity3d filename'}
$bundle=Join-Path (Join-Path $outputDir 'abdata') $bundleName
if([IO.Path]::GetFullPath($bundle) -ieq [IO.Path]::GetFullPath([string]$job.sourceBundle)){throw 'Cannot overwrite baseline'}
$sb3Root=if($job.sb3Root){[string]$job.sb3Root}else{'<OPENKK_ROOT>/tools\source\KoikatsuModdingTools\Tools\SB3UGS'}
$sb3Exe=Join-Path $sb3Root 'SB3UtilityScript.exe'
if(-not (Test-Path -LiteralPath $sb3Exe -PathType Leaf)){throw 'SB3UtilityScript.exe missing'}
if($Plan) {
    [pscustomobject]@{status='PLAN_HEAD_TEXTURES_V001';source=$job.sourceBundle;output=$bundle;face=$job.faceTexture;special=$job.specialTexture;detailMask=$job.detailMaskTexture;geometry='unchanged';hit='validate existing Mesh reference, do not change'} | ConvertTo-Json
    exit 0
}
New-Item -ItemType Directory -Path (Join-Path $outputDir 'abdata') | Out-Null
$utf8=New-Object Text.UTF8Encoding($false)
function Write-Utf8([string]$Path,[string]$Text){[IO.File]::WriteAllText($Path,$Text,$utf8)}
function Quote-Sb3([string]$Value) {
    if($Value.Contains('"') -or $Value.Contains("`r") -or $Value.Contains("`n")){throw 'Unsupported quote/newline in SB3 path'}
    return '"'+$Value.Replace('\','/')+'"'
}
function Run-Sb3([string]$Script,[string]$Log) {
    $process=Start-Process -FilePath $sb3Exe -ArgumentList ('"'+$Script+'"') -WorkingDirectory $sb3Root -WindowStyle Hidden -PassThru -Wait -RedirectStandardOutput $Log -RedirectStandardError ($Log+'.stderr')
    if($process.ExitCode -ne 0){throw "SB3 failed ($($process.ExitCode)); see $Log"}
}
$resolved=Join-Path $outputDir 'resolved-manifest.json'
Write-Utf8 $resolved ($job | ConvertTo-Json -Depth 8)
$legacy=Join-Path (Split-Path $PSScriptRoot -Parent) 'KKCharaHeadSb3BuilderV001\KKCharaHeadSb3V001.dll'
$plugin=Join-Path $PSScriptRoot 'HeadTexturesV001.dll'
$resultPath=Join-Path $outputDir 'result.json'
$step='compile'
try {
    & (Join-Path $PSScriptRoot 'build_plugin.ps1') -Sb3Root $sb3Root *> (Join-Path $outputDir 'compile.log')
    $header='LoadPlugin(PluginDirectory+"UnityPlugin.dll")'+"`n"+'LoadPlugin(PluginDirectory+"SB3UtilityPlugins.dll")'+"`n"+'LoadPlugin('+ (Quote-Sb3 $legacy)+')'+"`n"+'LoadPlugin('+(Quote-Sb3 $plugin)+')'
    $patchReport=Join-Path $outputDir 'patch-report.json'
    $patchScript=Join-Path $outputDir 'patch.sb3.txt'
    $step='patch_and_save'
    Write-Utf8 $patchScript ($header+"`n"+'head=OpenUnity3d(path='+(Quote-Sb3 $job.sourceBundle)+')'+"`n"+'PatchHeadTexturesV001(parser=head,manifestPath='+(Quote-Sb3 $resolved)+',reportPath='+(Quote-Sb3 $patchReport)+')'+"`n"+'SaveHeadV001(parser=head,path='+(Quote-Sb3 $bundle)+')'+"`n")
    Run-Sb3 $patchScript (Join-Path $outputDir 'patch.log')
    if(-not (Test-Path -LiteralPath $bundle) -or -not (Test-Path -LiteralPath $patchReport)){throw 'SB3 did not finish patch/save'}
    if((Get-Content -LiteralPath $patchReport -Raw | ConvertFrom-Json).status -ne 'PATCHED_HEAD_TEXTURES_V001'){throw 'Patch report did not pass'}
    $step='fresh_reopen'
    $auditReport=Join-Path $outputDir 'reopened-audit.json'
    $auditScript=Join-Path $outputDir 'reopen.sb3.txt'
    Write-Utf8 $auditScript ($header+"`n"+'baseline=OpenUnity3d(path='+(Quote-Sb3 $job.sourceBundle)+')'+"`n"+'head=OpenUnity3d(path='+(Quote-Sb3 $bundle)+')'+"`n"+'AuditHeadTexturesV001(parser=head,baseline=baseline,manifestPath='+(Quote-Sb3 $resolved)+',reportPath='+(Quote-Sb3 $auditReport)+')'+"`n")
    Run-Sb3 $auditScript (Join-Path $outputDir 'reopen.log')
    if(-not (Test-Path -LiteralPath $auditReport)){throw 'No fresh reopen audit'}
    if((Get-Content -LiteralPath $auditReport -Raw | ConvertFrom-Json).status -ne 'PASS_HEAD_TEXTURES_V001'){throw 'Fresh reopen audit failed'}
    $result=[ordered]@{status='READY_FOR_SB3_MATERIAL_REVIEW';bundle=$bundle;audit=$auditReport;baseline=$job.sourceBundle}
    Write-Utf8 $resultPath ($result | ConvertTo-Json)
    $result | ConvertTo-Json
} catch {
    Write-Utf8 $resultPath ([ordered]@{status='FAILED_HEAD_TEXTURES_V001';step=$step;error=$_.Exception.Message} | ConvertTo-Json)
    throw
}
