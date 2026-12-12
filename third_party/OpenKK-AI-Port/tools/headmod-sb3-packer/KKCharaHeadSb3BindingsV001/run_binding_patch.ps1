param(
    [Parameter(Mandatory=$true)][string]$Recipe,
    [Parameter(Mandatory=$true)][string]$Output,
    [Parameter(Mandatory=$true)][string]$ReportDir,
    [string]$Sb3Root='<OPENKK_ROOT>/tools\source\KoikatsuModdingTools\Tools\SB3UGS'
)
$ErrorActionPreference='Stop'
$recipePath=(Resolve-Path -LiteralPath $Recipe).Path
$job=Get-Content -LiteralPath $recipePath -Raw | ConvertFrom-Json
if($job.schema -ne 'kkchara.head-bindings-patch.v1'){throw 'Unsupported binding recipe schema'}
if(-not [IO.Path]::IsPathRooted([string]$job.sourceBundle) -or -not (Test-Path -LiteralPath $job.sourceBundle -PathType Leaf)){throw 'Recipe requires an existing absolute sourceBundle'}
$sourcePath=(Resolve-Path -LiteralPath $job.sourceBundle).Path
$outputPath=[IO.Path]::GetFullPath($Output)
$reportFolder=[IO.Path]::GetFullPath($ReportDir)
$outputFolder=[IO.Path]::GetDirectoryName($outputPath)
if([IO.Path]::GetExtension($outputPath) -ine '.unity3d'){throw 'Output must be a unity3d file'}
if([IO.Path]::GetFileName($outputFolder) -ine 'abdata'){throw 'Output must be inside an abdata directory for this SB3 saver'}
if($outputPath -ieq $sourcePath -or (Test-Path -LiteralPath $outputPath)){throw "Refusing source/existing output file: $outputPath"}
$sb3Exe=Join-Path $Sb3Root 'SB3UtilityScript.exe'
if(-not (Test-Path -LiteralPath $sb3Exe -PathType Leaf)){throw 'SB3UtilityScript.exe missing'}
$legacy=Join-Path $reportFolder 'KKCharaHeadSb3V001.dll'
$names=@('resolved-recipe.json','compile.log','patch.sb3.txt','patch.log','patch.log.stderr','patch-report.json',
    'reopen.sb3.txt','reopen.log','reopen.log.stderr','reopened-audit.json','reopened-inspection.json','result.json',
    'KKCharaHeadSb3V001.dll','HeadBindingsV001.dll')
foreach($name in $names) {
    $candidate=Join-Path $reportFolder $name
    if(Test-Path -LiteralPath $candidate){throw "Refusing existing run artifact: $candidate"}
}
New-Item -ItemType Directory -Path $reportFolder -Force | Out-Null
New-Item -ItemType Directory -Path $outputFolder -Force | Out-Null
$utf8=New-Object Text.UTF8Encoding($false)
function Write-Utf8([string]$Path,[string]$Text){[IO.File]::WriteAllText($Path,$Text,$utf8)}
function Quote-Sb3([string]$Value) {
    if($Value.Contains('"') -or $Value.Contains("`r") -or $Value.Contains("`n")){throw 'Unsupported quote/newline in SB3 path'}
    return '"'+$Value.Replace('\','/')+'"'
}
function Run-Sb3([string]$Script,[string]$Log) {
    $process=Start-Process -FilePath $sb3Exe -ArgumentList ('"'+$Script+'"') -WorkingDirectory $Sb3Root -WindowStyle Hidden -PassThru -Wait -RedirectStandardOutput $Log -RedirectStandardError ($Log+'.stderr')
    if($process.ExitCode -ne 0){throw "SB3 failed ($($process.ExitCode)); see $Log"}
}
function Require-Report([string]$Path,[string]$Status) {
    if(-not (Test-Path -LiteralPath $Path -PathType Leaf)){throw "SB3 report missing: $Path"}
    $value=Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
    if($value.status -ne $Status){throw "Unexpected SB3 report status '$($value.status)' in $Path"}
    return $value
}
$resolved=Join-Path $reportFolder 'resolved-recipe.json'
Write-Utf8 $resolved ($job | ConvertTo-Json -Depth 100)
$resultPath=Join-Path $reportFolder 'result.json'
$step='compile'
try {
    & (Join-Path $PSScriptRoot 'build_plugin.ps1') -Sb3Root $Sb3Root -OutputDirectory $reportFolder *> (Join-Path $reportFolder 'compile.log')
    $header=@('LoadPlugin(PluginDirectory+"UnityPlugin.dll")','LoadPlugin(PluginDirectory+"SB3UtilityPlugins.dll")',
        ('LoadPlugin('+(Quote-Sb3 $legacy)+')'),
        ('LoadPlugin('+(Quote-Sb3 (Join-Path $reportFolder 'HeadBindingsV001.dll'))+')')) -join "`n"
    $patchReport=Join-Path $reportFolder 'patch-report.json'
    $patchScript=Join-Path $reportFolder 'patch.sb3.txt'
    $step='patch_and_save'
    $lines=@($header,('head=OpenUnity3d(path='+(Quote-Sb3 $sourcePath)+')'),
        ('PatchHeadBindingsV001(parser=head,recipePath='+(Quote-Sb3 $resolved)+',reportPath='+(Quote-Sb3 $patchReport)+')'),
        ('SaveHeadV001(parser=head,path='+(Quote-Sb3 $outputPath)+')'))
    Write-Utf8 $patchScript (($lines -join "`n")+"`n")
    Run-Sb3 $patchScript (Join-Path $reportFolder 'patch.log')
    $patch=Require-Report $patchReport 'PATCHED_HEAD_BINDINGS_V001'
    if(-not (Test-Path -LiteralPath $outputPath -PathType Leaf) -or (Get-Item -LiteralPath $outputPath).Length -eq 0){throw 'SB3 did not save a nonempty new bundle'}
    $step='fresh_reopen'
    $auditReport=Join-Path $reportFolder 'reopened-audit.json'
    $inspectionReport=Join-Path $reportFolder 'reopened-inspection.json'
    $reopenScript=Join-Path $reportFolder 'reopen.sb3.txt'
    $lines=@($header,('baseline=OpenUnity3d(path='+(Quote-Sb3 $sourcePath)+')'),
        ('head=OpenUnity3d(path='+(Quote-Sb3 $outputPath)+')'),
        ('AuditHeadBindingsV001(parser=head,baseline=baseline,recipePath='+(Quote-Sb3 $resolved)+',reportPath='+(Quote-Sb3 $auditReport)+')'),
        ('InspectHeadBindingsV001(parser=head,reportPath='+(Quote-Sb3 $inspectionReport)+')'))
    Write-Utf8 $reopenScript (($lines -join "`n")+"`n")
    Run-Sb3 $reopenScript (Join-Path $reportFolder 'reopen.log')
    $audit=Require-Report $auditReport 'PASS_HEAD_BINDINGS_V001'
    $inspection=Require-Report $inspectionReport 'INSPECTED_HEAD_BINDINGS_V001'
    $result=[ordered]@{status='READY_FOR_SB3_BINDING_REVIEW';bundle=$outputPath;baseline=$sourcePath;
        recipe=$resolved;audit=$auditReport;inspection=$inspectionReport;
        changedComponents=$audit.changedComponents;unchangedComponents=$audit.unchangedComponents}
    Write-Utf8 $resultPath ($result | ConvertTo-Json -Depth 8)
    $result | ConvertTo-Json -Depth 8
} catch {
    Write-Utf8 $resultPath ([ordered]@{status='FAILED_HEAD_BINDINGS_V001';step=$step;error=$_.Exception.Message;bundle=$outputPath;baseline=$sourcePath} | ConvertTo-Json -Depth 8)
    throw
}
