param([string]$Sb3Root='<OPENKK_ROOT>/tools\source\KoikatsuModdingTools\Tools\SB3UGS',
    [string]$OutputDirectory=$PSScriptRoot)
$ErrorActionPreference='Stop'
$compiler='C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$compileArgs=@('/nologo','/target:library','/optimize+',"/out:$OutputDirectory\KKCharaHeadSb3V001.dll")
foreach($ref in @('SB3Utility.dll','plugins\SB3UtilityPP.dll','plugins\SB3UtilityPlugins.dll','plugins\UnityBase.dll','plugins\UnityPlugin.dll','SlimDX.dll','System.Web.Extensions.dll','System.Drawing.dll')) {
    $refPath=if($ref -like 'System.*'){$ref}else{Join-Path $Sb3Root $ref}
    $compileArgs+="/reference:$refPath"
}
$compileArgs+="$PSScriptRoot\KKCharaHeadSb3V001.cs"
$compileArgs+="$PSScriptRoot\HeadMorphImportV001.cs"
$compileArgs+="$PSScriptRoot\HeadMorphNormals.cs"
$compileArgs+="$PSScriptRoot\HeadPostBuildAuditV001.cs"
& $compiler @compileArgs
if($LASTEXITCODE -ne 0){throw 'Head SB3 plugin compilation failed'}
