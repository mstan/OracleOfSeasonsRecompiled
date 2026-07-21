# The Legend of Zelda: Oracle of Seasons - Static Recompilation

A static recompilation project for **The Legend of Zelda: Oracle of Seasons**
(Game Boy Color) to native code, built on the sibling
[`gb-recompiled`](https://github.com/mstan/gbrecompiled) engine.

This repo is intentionally lean. It tracks only the files that define and
reproduce the port: the recompiler config, the runtime-harvested dispatch seed
manifest, build/harvest/verify scripts, and documentation. The ROM, generated C,
build outputs, logs, saves, and verifier scratch state are not committed.

## Status

**Attract-mode coverage stop point reached.** The game builds and the current
6000-frame attract workload has zero ROM-resident interpreter fallback sites.

| Metric | Value |
|---|---:|
| Runtime-confirmed ROM seeds | 2147 |
| 6000-frame attract ROM fallback sites | 0 |
| Remaining fallback class | Runtime-copied WRAM routines around `C006`/`C00E` |

The remaining WRAM fallback is not a missing static ROM function. It is runtime
code copied into RAM by the game and handled separately from ROM dispatch
coverage.

## ROM

No ROM or copyrighted game data is included. Provide your own verified US dump:

```text
roms/Legend of Zelda, The - Oracle of Seasons (U) [C][!].gbc
```

Expected identity:

| Hash | Value |
|---|---|
| CRC32 | `D7E9F5D7` |
| SHA-1 | `BA1268290FB2B1B70505D2D7B5825FC8A4816A4B` |
| SHA-256 | `862A51368FB30539279D336B3FE193B43876D2CB15C87A36F5DA517804AB3971` |

## Dependencies

- `gb-recompiled` checked out as a sibling of this repo
- Built `../gb-recompiled/build/bin/gbrecomp.exe`
- Windows MSYS2 MinGW64 toolchain with CMake, Ninja, GCC/G++, and SDL2

Expected layout:

```text
<workspace>/
  gb-recompiled/
  Oracle of Seasons/
```

## Build

From this directory in PowerShell:

```powershell
.\scripts\build.ps1
```

The script regenerates `generated/` from `oracle_of_seasons.toml` and builds
with the MSYS2 MinGW CMake/Ninja toolchain into `generated/build_mingw/`.

## Verify Attract Coverage

```powershell
.\scripts\verify_attract.ps1
```

The verifier copies the built executable into `.coverage-run/`, clears known
fallback logs, runs a 6000-frame benchmark attract window, and fails if any
fallback address is in ROM space (`addr < 0x8000`).

If a future run exposes ROM fallback, fold the runtime-confirmed sites back into
the manifest and rebuild:

```powershell
.\scripts\harvest.ps1 -LogPath ".coverage-run\interp_fallbacks.log"
.\scripts\build.ps1
.\scripts\verify_attract.ps1
```

Runtime fallback logs are zero-false-positive seed sources: every harvested ROM
address has actually executed as an opcode. `dispatch_misses.toml` is
auto-ingested by the recompiler when it sits next to the TOML config.

## What's In This Repo

| Path | Purpose |
|---|---|
| `oracle_of_seasons.toml` | ROM identity, generated output path, runtime path, analyzer options |
| `dispatch_misses.toml` | Runtime-confirmed ROM entry seeds for static dispatch coverage |
| `scripts/build.ps1` | Regenerate and build the native executable |
| `scripts/harvest.ps1` | Fold an interpreter fallback log into the seed manifest |
| `scripts/verify_attract.ps1` | Reproduce the 6000-frame attract coverage check |
| `.gitignore` | Whitelist model that excludes ROMs and generated artifacts |

## Rules

- Do not commit ROMs or generated C.
- Do not edit generated C; fix config or engine behavior and regenerate.
- Treat new ROM fallback sites as harvest input, not as guessed static entries.

## Legal

This project does not include Nintendo copyrighted material. You must supply
your own legally obtained Oracle of Seasons ROM dump to build and run it.
