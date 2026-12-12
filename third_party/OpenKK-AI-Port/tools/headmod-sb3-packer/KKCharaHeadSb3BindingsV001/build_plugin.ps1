param([string]$Sb3Root='<OPENKK_ROOT>/tools\source\KoikatsuModdingTools\Tools\SB3UGS',
    [string]$OutputDirectory=$PSScriptRoot)
$ErrorActionPreference='Stop'
$compiler='C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& "$PSScriptRoot\..\KKCharaHeadSb3BuilderV001\build_plugin.ps1" -Sb3Root $Sb3Root -OutputDirectory $OutputDirectory
$compileArgs=@('/nologo','/target:library','/optimize+',"/out:$OutputDirectory\HeadBindingsV001.dll")
foreach($ref in @('SB3Utility.dll','plugins\SB3UtilityPP.dll','plugins\SB3UtilityPlugins.dll','plugins\UnityBase.dll','plugins\UnityPlugin.dll','SlimDX.dll','System.Web.Extensions.dll')) {
    $refPath=if($ref -like 'System.*'){$ref}else{Join-Path $Sb3Root $ref}
    $compileArgs+="/reference:$refPath"
}
$legacy=Join-Path $OutputDirectory 'KKCharaHeadSb3V001.dll'
$compileArgs+="/reference:$legacy"
$compileArgs+="$PSScriptRoot\HeadBindingsV001.cs"
$compileArgs+="$PSScriptRoot\HeadBindingPatchV001.cs"
& $compiler @compileArgs
if($LASTEXITCODE -ne 0){throw 'Head binding plugin compilation failed'}
