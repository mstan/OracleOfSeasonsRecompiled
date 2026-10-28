# The Legend of Zelda: Oracle of Seasons

Native Game Boy Color port using the sibling `gb-recompiled` engine. Seamless
overworld traversal and adaptive **Fit to screen** are enabled by default.
The current build is a development playtest; the complete boss audit remains open.

## Build and reference source

Provide the US ROM in `roms/`. Expected CRC32 `D7E9F5D7`, SHA-1
`BA1268290FB2B1B70505D2D7B5825FC8A4816A4B`, SHA-256 `862a51368fb30539279d336b3fe193b43876d2cb15c87a36f5da517804ab3971`.
ROMs, generated C, captures and save data are excluded from Git.

The pinned [Stewmath disassembly](https://github.com/Stewmath/oracles-disasm)
is recorded in `reference.lock.json`. `scripts/prepare_reference.py` builds it
with WLA-DX and imports symbols, expanded source entry points and verified data
spans. Imported code bytes must match the supplied ROM; unused padding does
not establish executable coverage. There are 9,983 source-discovered functions.
The engine also compiles verified copied WRAM routines and mutable JP veneers.

```powershell
python scripts/prepare_reference.py --source <reference-checkout> --wla-bin <wla-binaries>
./scripts/build.ps1 -Recompiler ../gb-recompiled/build/bin/gbrecomp.exe
```

Requires Python 3, PyYAML, pypng, WLA-DX, MSYS2 MinGW64 CMake/Ninja/GCC/SDL2,
the sibling engine and its initialized shared UI/runtime dependencies.
`-OptimizationLevel 3` is the build default; `-BuildDirectory` puts bulky output
on a selected drive. Never edit generated C: change these sources and regenerate.

## Seamless world

Visible neighboring rooms execute their original compiled loader, enemy and
interaction code in isolated guest instances. They retain room terrain, actors,
graphics and local scripts. The primary machine owns Link, equipment, progress,
audio and native saves. Crossing an ordinary geographic border runs the original
primary room-entry logic without presenting its scrolling frames, then adopts
the live neighboring actors. This retains music and story-entry side effects.
Player item objects travel with the player; their attacks must not be duplicated
at unchanged coordinates in speculative neighbors. Link is rendered once from
his current native object and original ROM metasprite, with no room-edge clipping;
neighbors never own his sprite or its old fragments.

The compositor uses original tile, palette and sprite data, with the HUD centered
at its native readable size. Fit follows the current window aspect; fixed 16:9,
21:9 and 32:9 choices are available under Mods. Menus keep a full-width panel with readable native controls and extended borders.
Interiors render their full horizontal room layout (160 or 240 physical pixels),
with black void beyond the actual room boundaries. Small rooms with matching
walkable edge cells form a connected building; native door collision masks do
not join unrelated rooms. Connected interiors use the same native seam handoff
and continuous camera as outdoors. The two-part Ages village house spans 320 pixels. Additional interior actors are
visible beyond the native 160-pixel camera. Vertical scrolling remains native.
Entrances and exits present the native blank/reveal while the original loader
switches room identity and assets. Save/quit releases cached gameplay
so the native title and file menus remain visible. Dialog
and palette fades retain the wide canvas. Neighbors freeze during modal states;
nongeographic maze transitions keep their original gameplay logic. Native save data is separate from disposable states;
room caches participate in current-build save/load and rewind.

The sampled handoff gate passed actual border crossings, menu open/freeze/close,
physical house entry and exit, exact state/pixel roundtrip, deterministic replay,
rewind, and real SDL/ANGLE window resizing through 32:9. Qualified paths have zero
primary and neighbor interpreter fallback. This does not establish complete game
coverage. Remaining work includes cross-border weapon/enemy interaction, companion
and scripted-event cases, actual rod/era transitions, death/retry and the remaining
boss/miniboss/linked finale checks. Early builds may pause briefly while preparing
new neighboring rooms or committing an original room-entry transition.

## Playtest and diagnostics

The prepared build contains `Play.cmd` / `Play.ps1`, six current-build locations, including the connected house/fairy fountain,
a local Pass/Fail/Deferred notebook, infinite-health/weak-enemy controls and normal
window/audio defaults. These fixtures bypass opening-story control locks and grant
a sword/shield; they are independent of user saves and do not prove story progress.
Use Resume in the selector, then the game window. Arrows move, Z/X are A/B,
Enter is Start, Right Shift is Select, Esc opens settings, F5/F8 save/load.

The normal TCP debug server supports native warp requests (`oracle_teleport`),
player positioning, enemy inspection/damage, game/modal state and world state.
`oracle_world` reports private-neighbor fallback counts as well as rooms/ticks/
handoffs/failures. `oracle_world_hash` covers serialized room state. `oracle_view` reports the
presentation, native room dimensions and wide camera; `sprites=0` provides a
background-only comparison for paused pixel checks.
`window_size` exercises Fit without moving or activating the desktop window.
Use `GBRECOMP_DEBUG_PORT` and isolated `GBRECOMP_STATE_DIR` per instance.

Reproducible tools in `tools/`: `qualify_handoff.py`, `qualify_world_areas.py`,
`qualify_world_portal.py`, `qualify_world_state.py`, `qualify_corners.py`, `qualify_menu_return.py`,
`qualify_owner_followup.py`, `measure_portals.py`, `measure_world.py`,
`generate_encounters.py`, `qualify_encounters.py`, `prepare_playtest.py`.
Each uses TCP input/observations/screenshots and records results in its explicit
`--out` directory. Automated runs are muted; owner playtests use normal audio.
Review individual failures and prerequisite bypasses before counting a check.

Central tracking: `beads-erwo.6.1` (native/boss audit),
`beads-erwo.6.2` (seamless), `beads-erwo.1.16` (framework),
related to optimization campaign `beads-2wy8.1`. Evidence and frozen A/B binaries
are retained outside delivery folders under `G:/Temp/Codex/oracles-20261027`.

Era/season interaction e0 is drawn once near the top-right, eight pixels from the
viewport's right edge. Its native lifetime and variant remain, with a fixed screen position through
camera movement and Fit resizing. Dialogue retains live primary speaker/camera updates
and plain black side margins. Prepared outdoor groups survive door round trips;
real quest/season changes still invalidate affected room state.

Doorways present the native blank/reveal transition across the full Fit viewport.
The destination becomes visible while the native columns open, rather than holding
the old scene until control returns. Palette fades use the source RGB555 component
offsets and separate background/sprite palette masks. `qualify_transitions.py`
checks real door entry/exit at two widths, snapshots during the reveal, native
fade-out/fade-in and every step's host time. Native loader requests are recorded as
prerequisite bypasses; these checks do not prove story or boss completion.

The tracked `scripts/Play.ps1` is the portable playtest selector. `-InitialCase`
selects a prepared setup; `-ResumeState` restores a private current-build checkpoint
without adding it to the public fixture list or release archive. After owner-reported
fixes, the agent closes and reopens both games for the owner, with normal audio.

## Full overworld atlases

[Spring](docs/assets/seamless-atlas-spring.png),
[summer](docs/assets/seamless-atlas-summer.png),
[autumn](docs/assets/seamless-atlas-autumn.png) and
[winter](docs/assets/seamless-atlas-winter.png) each cover all 256 room slots
at 2560 by 2048 pixels. [Compare the four seasons](docs/assets/seamless-atlas-seasons-overview.png).
[Subrosia](docs/assets/seamless-atlas-subrosia.png) covers 88 rooms at
1760 by 1024 pixels. These are captures from the compiled game's native room
loader, reconstructed from its metatiles, VRAM, palettes and sprite data.
Link and the screen-space season indicator are excluded from individual rooms.
All five complete captures ran with strict native execution and no fallback.

Natzu uses Ricky's landscape consistently across panels; fixed regional tilesets
retain the native loader's selection. Story flags remain those of the isolated
input fixture. Room DA uses spawn 11 to avoid immediately entering its automatic
indoor warp. The raw room grid includes original placeholder layouts.
[Provenance](docs/assets/atlas-provenance.json) records image hashes, binary
identities and fixture prerequisites. This is visual room coverage; it does
not establish every room's mechanics or simultaneous full-world simulation.

With Pillow installed and the reference prepared, reproduce from a current-build
fixture using `python tools/render_atlas.py --game . --exe "<build>/Oracle_of_Seasons.exe" --state "<playtest>/fixtures/0.state" --out "<capture-output>" --cache "<room-cache>"`.
Use `--world seasons-summer` or another panel name to select worlds. The tool
checkpoints each room and row for interrupted-run recovery. Cache hits retain
the original producing binary's identity; use a new cache after behavior changes.

The atlas sweep exposed nested and ROM-variant WLA label discovery omissions.
The importer now resolves the original scoped labels; preparation explicitly
selects ROM_SEASONS and excludes ROM_AGES. Regeneration covers 9,983 verified
source function entries, including the formerly missing Onox-barrier cutscene path.
