param([Parameter(Mandatory=$true)][string]$Bundle,[Parameter(Mandatory=$true)][string]$Report,
    [string]$Sb3Root='<OPENKK_ROOT>/tools\source\KoikatsuModdingTools\Tools\SB3UGS')
$ErrorActionPreference='Stop'
$bundlePath=(Resolve-Path -LiteralPath $Bundle).Path
$reportPath=[IO.Path]::GetFullPath($Report)
$folder=[IO.Path]::GetDirectoryName($reportPath)
New-Item -ItemType Directory -Path $folder -Force | Out-Null
function Quote-Sb3([string]$Value) {
    if($Value.Contains('"') -or $Value.Contains("`r") -or $Value.Contains("`n")){throw 'Unsupported quote/newline in path'}
    return '"'+$Value.Replace('\','/')+'"'
}
$legacy=Join-Path (Split-Path $PSScriptRoot -Parent) 'KKCharaHeadSb3BuilderV001\KKCharaHeadSb3V001.dll'
$scriptPath=[IO.Path]::ChangeExtension($reportPath,'.sb3.txt')
$lines=@('LoadPlugin(PluginDirectory+"UnityPlugin.dll")','LoadPlugin(PluginDirectory+"SB3UtilityPlugins.dll")',
    ('LoadPlugin('+(Quote-Sb3 $legacy)+')'),('LoadPlugin('+(Quote-Sb3 (Join-Path $PSScriptRoot 'HeadBindingsV001.dll'))+')'),
    ('head=OpenUnity3d(path='+(Quote-Sb3 $bundlePath)+')'),
    ('InspectHeadBindingsV001(parser=head,reportPath='+(Quote-Sb3 $reportPath)+')'))
[IO.File]::WriteAllText($scriptPath,($lines -join "`n"),(New-Object Text.UTF8Encoding($false)))
$logPath=[IO.Path]::ChangeExtension($reportPath,'.log')
$process=Start-Process -FilePath (Join-Path $Sb3Root 'SB3UtilityScript.exe') -ArgumentList ('"'+$scriptPath+'"') -WorkingDirectory $Sb3Root -WindowStyle Hidden -PassThru -Wait -RedirectStandardOutput $logPath -RedirectStandardError ($logPath+'.stderr')
if($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $reportPath)){throw "Binding inspection failed; see $logPath"}
$result=Get-Content -LiteralPath $reportPath -Raw | ConvertFrom-Json
if($result.status -ne 'INSPECTED_HEAD_BINDINGS_V001'){throw 'Inspection report did not complete'}
$result.summary | ConvertTo-Json
