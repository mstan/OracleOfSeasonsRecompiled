param(
    [int]$Frames = 6000
)

$ErrorActionPreference = "Stop"

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$exe = Join-Path $projectRoot "generated\build_mingw\Oracle_of_Seasons.exe"
$runDir = Join-Path $projectRoot ".coverage-run"
$runExe = Join-Path $runDir "Oracle_of_Seasons.exe"
$logCandidates = @(
    (Join-Path $projectRoot "interp_fallbacks.log"),
    (Join-Path $runDir "interp_fallbacks.log"),
    (Join-Path $projectRoot "roms\interp_fallbacks.log")
)

function Read-FallbackSummary($logPath) {
    $romCount = 0
    $runtimeCount = 0
    $romSites = @{}
    $runtimeSites = @{}

    foreach ($line in [IO.File]::ReadLines($logPath)) {
        if ([string]::IsNullOrWhiteSpace($line) -or $line.StartsWith("#")) {
            continue
        }

        $parts = $line -split "\s+"
        if ($parts.Length -lt 2) {
            continue
        }

        $bank = [int]$parts[0]
        $addrText = $parts[1]
        if ($addrText.StartsWith("0x")) {
            $addr = [Convert]::ToInt32($addrText.Substring(2), 16)
        }
        else {
            $addr = [int]$addrText
        }

        $key = "{0:X3}:{1:X4}" -f $bank, $addr
        if ($addr -lt 0x8000) {
            $romCount++
            $romSites[$key] = $true
        }
        else {
            $runtimeCount++
            $runtimeSites[$key] = $true
        }
    }

    [pscustomObject]@{
        Log = $logPath
        RomFallbacks = $romCount
        RomSites = $romSites.Count
        RuntimeFallbacks = $runtimeCount
        RuntimeSites = $runtimeSites.Count
    }
}

if (!(Test-Path -LiteralPath $exe)) {
    throw "Missing built executable: $exe"
}

New-Item -ItemType Directory -Force -Path $runDir | Out-Null
Copy-Item -LiteralPath $exe -Destination $runExe -Force

foreach ($candidate in $logCandidates) {
    if (Test-Path -LiteralPath $candidate) {
        Remove-Item -LiteralPath $candidate -Force
    }
}

$startTime = Get-Date
Push-Location $runDir
try {
    & $runExe --benchmark --limit-frames $Frames --report-interpreter-hotspots --interpreter-hotspot-limit 12
    if ($LASTEXITCODE -ne 0) { throw "attract run failed with exit code $LASTEXITCODE" }
}
finally {
    Pop-Location
}

$log = $logCandidates |
    Where-Object { Test-Path -LiteralPath $_ } |
    Get-Item |
    Where-Object { $_.LastWriteTime -ge $startTime.AddSeconds(-2) } |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1

if ($null -eq $log) {
    Write-Host "No interpreter fallback log was produced; ROM fallback count is 0."
    exit 0
}

$summary = Read-FallbackSummary $log.FullName
$summary | Format-List

if ($summary.RomFallbacks -ne 0) {
    throw "Attract coverage is not saturated: $($summary.RomFallbacks) ROM fallback entries across $($summary.RomSites) sites."
}
