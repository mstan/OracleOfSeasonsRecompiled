$ErrorActionPreference = "Stop"

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$engineRoot = Resolve-Path (Join-Path $projectRoot "..\gb-recompiled")
$recompiler = Join-Path $engineRoot "build\bin\gbrecomp.exe"
$cmake = "C:\msys64\mingw64\bin\cmake.exe"
$ninja = "C:\msys64\mingw64\bin\ninja.exe"
$buildDir = Join-Path $projectRoot "generated\build_mingw"
$cache = Join-Path $buildDir "CMakeCache.txt"

if (!(Test-Path -LiteralPath $recompiler)) {
    throw "Missing recompiler: $recompiler"
}

Push-Location $projectRoot
try {
    & $recompiler --config oracle_of_seasons.toml
    if ($LASTEXITCODE -ne 0) { throw "gbrecomp failed with exit code $LASTEXITCODE" }

    if ((Test-Path -LiteralPath $cache) -and
        (Select-String -LiteralPath $cache -SimpleMatch '$ninja' -Quiet)) {
        Remove-Item -LiteralPath $cache -Force
    }

    & $cmake -G Ninja -S generated -B $buildDir `
        "-DCMAKE_C_COMPILER=C:/msys64/mingw64/bin/gcc.exe" `
        "-DCMAKE_CXX_COMPILER=C:/msys64/mingw64/bin/g++.exe" `
        "-DCMAKE_MAKE_PROGRAM=$ninja"
    if ($LASTEXITCODE -ne 0) { throw "cmake configure failed with exit code $LASTEXITCODE" }

    & $ninja -C $buildDir
    if ($LASTEXITCODE -ne 0) { throw "ninja failed with exit code $LASTEXITCODE" }
}
finally {
    Pop-Location
}
