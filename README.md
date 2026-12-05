# The Legend of Zelda: Oracle of Seasons

This title uses the pinned [gbcllr engine](https://github.com/mstan/gbcllr) for its launcher, native execution, input, audio, saves, mods and packaging. The title repository contains identity and presentation data only.

## Build

Clone with `git clone --recurse-submodules https://github.com/mstan/OracleOfSeasonsRecompiled.git`. Install Python 3.11 or later, CMake, Ninja, GCC or Clang and SDL2. On Windows use MinGW. Supply the original cartridge matching `games.json`:

```sh
python gbcllr/tools/title.py --manifest games.json --rom seasons=/owned/seasons.gbc --build-dir build --quality quick --jobs 8
```

Run `build/gbcllr-run` (`.exe` on Windows), choose the original cartridge in the launcher, then Play. No cartridge, firmware, generated game code or private runtime is committed. HLE is the default. A quick build is for development; optimized packages are produced by the engine packager from qualified source.

## Play

Arrow keys move, Z is A, X is B, Enter is Start, and Right Shift is Select. Esc opens the shared menu. Hold Tab for 2x turbo; controls can be rebound. Older launcher control preferences start fresh. Palette, screen effect, frame border and the optional FPS counter are under Mods.

The existing native room-data and room-ownership services are selected in games.json. Adaptive widescreen defaults to Fit to screen; the Mods page also offers closed-room visibility. This source-only migration has not received a new gameplay qualification or player release.

The shared launcher adopts an old `Oracle_of_Seasons.sav` once, from the former save layout, without replacing an existing native save. Clear then starts fresh; Import can bring a save in again. Original saves remain untouched.

Older releases and their build instructions refer to the previous implementation. This source revision does not claim new Linux, Steam Deck or multiplayer qualification.
