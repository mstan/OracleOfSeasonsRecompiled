param(
    [string]$LogPath = "interp_fallbacks.log"
)

$ErrorActionPreference = "Stop"

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$engineRoot = Resolve-Path (Join-Path $projectRoot "..\gb-recompiled")
$recompiler = Join-Path $engineRoot "build\bin\gbrecomp.exe"
$resolvedLog = Resolve-Path (Join-Path $projectRoot $LogPath)
$manifest = Join-Path $projectRoot "dispatch_misses.toml"

Push-Location $projectRoot
try {
    & $recompiler --harvest $resolvedLog --manifest $manifest
    if ($LASTEXITCODE -ne 0) { throw "harvest failed with exit code $LASTEXITCODE" }
}
finally {
    Pop-Location
}
