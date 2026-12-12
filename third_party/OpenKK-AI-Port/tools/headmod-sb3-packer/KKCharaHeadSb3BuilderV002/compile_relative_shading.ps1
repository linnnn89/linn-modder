param([Parameter(Mandatory=$true)][string]$Sb3Root,[Parameter(Mandatory=$true)][string]$OutputDll)
$ErrorActionPreference='Stop'
if(Test-Path -LiteralPath $OutputDll){throw 'Refusing existing DLL output'}
$compileArgs=@('/nologo','/target:library','/optimize+',"/out:$OutputDll")
foreach($ref in @('SB3Utility.dll','plugins\SB3UtilityPP.dll','plugins\SB3UtilityPlugins.dll','plugins\UnityBase.dll','plugins\UnityPlugin.dll','SlimDX.dll','System.Web.Extensions.dll')) {
 $refPath=if($ref -like 'System.*'){$ref}else{Join-Path $Sb3Root $ref}
 $compileArgs+="/reference:$refPath"
}
$compileArgs+="$PSScriptRoot\RelativeShading.cs"
& 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe' @compileArgs
if($LASTEXITCODE -ne 0){throw 'Relative shading compilation failed'}
