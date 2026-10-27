param(
    [string]$Recompiler = '',
    [string]$BuildDirectory = '',
    [int]$Jobs = 4,
    [ValidateSet(0,1,2,3)][int]$OptimizationLevel = 3
)
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$engineRoot = (Resolve-Path (Join-Path $projectRoot '../gb-recompiled')).Path
$tool = 'C:/msys64/mingw64/bin'
$oldPath = $env:PATH
function Invoke-Native([string]$Program, [string[]]$Arguments) {
    $savedPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $Program @Arguments; $nativeExitCode = $LASTEXITCODE }
    finally { $ErrorActionPreference = $savedPreference }
    if ($nativeExitCode) { throw "Command failed ($nativeExitCode): $Program" }
}
try {
    $env:PATH = "$tool;$oldPath"
    $compilerOptions = @('-G','Ninja',"-DCMAKE_C_COMPILER=$tool/gcc.exe","-DCMAKE_CXX_COMPILER=$tool/g++.exe","-DCMAKE_MAKE_PROGRAM=$tool/ninja.exe")
    if (!$Recompiler) {
        $engineBuild = Join-Path $engineRoot 'build'
        Invoke-Native "$tool/cmake.exe" (@('-S',$engineRoot,'-B',$engineBuild)+$compilerOptions)
        Invoke-Native "$tool/cmake.exe" @('--build',$engineBuild,'--target','gbrecomp','--parallel',"$Jobs")
        $Recompiler = Join-Path $engineBuild 'bin/gbrecomp.exe'
    }
    $Recompiler = (Resolve-Path -LiteralPath $Recompiler).Path
    if (!(Test-Path -LiteralPath (Join-Path $projectRoot 'reference/oracle_symbols.h'))) {
        throw 'Run scripts/prepare_reference.py first to build and verify the pinned disassembly.'
    }
    if (!$BuildDirectory) { $BuildDirectory = Join-Path $projectRoot 'generated/build_mingw' }
    Invoke-Native $Recompiler @('--config',(Join-Path $projectRoot 'oracle_of_seasons.toml'),'--jobs',"$Jobs")
    Invoke-Native "$tool/cmake.exe" (@('-S',(Join-Path $projectRoot 'generated'),'-B',$BuildDirectory,"-DGBRECOMP_HOST_COMPILER=$Recompiler",'-DRECOMP_UI_ENABLE_MODS=ON',"-DGBRECOMP_GENERATED_OPT_LEVEL=$OptimizationLevel")+$compilerOptions)
    Invoke-Native "$tool/cmake.exe" @('--build',$BuildDirectory,'--parallel',"$Jobs")
} finally { $env:PATH = $oldPath }
