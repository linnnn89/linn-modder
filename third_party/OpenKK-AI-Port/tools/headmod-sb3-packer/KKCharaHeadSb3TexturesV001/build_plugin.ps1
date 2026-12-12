param([string]$Sb3Root='<OPENKK_ROOT>/tools\source\KoikatsuModdingTools\Tools\SB3UGS')
$ErrorActionPreference='Stop'
$compiler='C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$compileArgs=@('/nologo','/target:library','/optimize+',"/out:$PSScriptRoot\HeadTexturesV001.dll")
foreach($ref in @('SB3Utility.dll','plugins\SB3UtilityPP.dll','plugins\SB3UtilityPlugins.dll','plugins\UnityBase.dll','plugins\UnityPlugin.dll','SlimDX.dll','System.Web.Extensions.dll')) {
    $refPath=if($ref -like 'System.*'){$ref}else{Join-Path $Sb3Root $ref}
    $compileArgs+="/reference:$refPath"
}
$legacy=Join-Path (Split-Path $PSScriptRoot -Parent) 'KKCharaHeadSb3BuilderV001\KKCharaHeadSb3V001.dll'
$compileArgs+="/reference:$legacy"
$compileArgs+="$PSScriptRoot\HeadTexturesV001.cs"
& $compiler @compileArgs
if($LASTEXITCODE -ne 0){throw 'Head material plugin compilation failed'}
