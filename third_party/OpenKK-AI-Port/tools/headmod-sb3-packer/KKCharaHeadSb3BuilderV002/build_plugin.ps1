param([Parameter(Mandatory=$true)][string]$Sb3Root)
$ErrorActionPreference='Stop'
$compiler='C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$compileArgs=@('/nologo','/target:library','/optimize+',"/out:$PSScriptRoot\HeadBuildJobV002.dll")
foreach($ref in @('SB3Utility.dll','plugins\SB3UtilityPP.dll','plugins\SB3UtilityPlugins.dll','plugins\UnityBase.dll','plugins\UnityPlugin.dll','SlimDX.dll','System.Web.Extensions.dll','System.Drawing.dll')) {
    $refPath=if($ref -like 'System.*'){$ref}else{Join-Path $Sb3Root $ref}
    $compileArgs+="/reference:$refPath"
}
$compileArgs+="/reference:$PSScriptRoot\..\KKCharaHeadSb3BuilderV001\KKCharaHeadSb3V001.dll"
$compileArgs+="$PSScriptRoot\HeadBuildJobV002.cs"
$compileArgs+="$PSScriptRoot\HeadPostBuildAuditV002.cs"
& $compiler @compileArgs
if($LASTEXITCODE -ne 0){throw 'Head job plugin compilation failed'}
