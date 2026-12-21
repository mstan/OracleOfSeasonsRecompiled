# The Legend of Zelda: Oracle of Seasons Recompiled

> [!WARNING]
> **Early preview — playtesters wanted**
>
> This game boots and appears to run well, but hasn’t been fully tested from start to finish.
>
> Build from source or [join RAID](https://discord.gg/Ad9BwSzctP) to request a playtest build.

Explore Holodrum as Link and change the seasons to open new paths. See paths across room boundaries and follow the action as the camera scrolls from one area to the next.

| Snow beside the water | Across the bridge | Choosing a save file |
|:---:|:---:|:---:|
| ![Snow beside the water](docs/screenshots/snow.png) | ![Across the bridge](docs/screenshots/bridge.png) | ![Choosing a save file](docs/screenshots/file.png) |

## Features

| Available | Feature | What it adds |
|:---:|---|---|
| ☑ | **Seamless rooms** | See adjacent outdoor areas as you walk between them. |
| ☑ | **Adaptive widescreen** | **Fit to screen** follows your window. Use Mods to adjust the visibility of closed rooms. |
| ☑ | **Display options** | Choose a palette, screen effect and frame border. |

## Getting started

Build from source with your own game image. Use Git, Python 3.11 or later, CMake 3.24+, Ninja, MinGW-w64 GCC, SDL2 and OpenGL development files on Windows. Keep the recursive checkout clean and on the default branch. Put your cartridge files outside the checkout.

Clone with submodules, then replace the example paths with your own.

```sh
git clone --recurse-submodules https://github.com/mstan/OracleOfSeasonsRecompiled.git
cd OracleOfSeasonsRecompiled
python gbcllr/tools/title.py --manifest games.json --rom "seasons=../seasons.gbc" --build-dir ../build-seasons --quality optimized --jobs 8
```

Open **gbcllr-run.exe** in the build folder, select your cartridge and choose **Play**. No boot ROM is required.

### Which ROM?

Use the original Oracle of Seasons cartridge. Compare your file with the SHA-256 in [games.json](games.json) or the table in Build details and references.

The launcher can bring in an older `Oracle_of_Seasons.sav` once, keeping the original and any current progress intact. Use **Import** to bring it back after clearing a save.

## Controls

Under **Mods > Adaptive Widescreen > Camera**, set the starting zoom or edit bindings. Flick the right stick up or down, scroll the wheel, or press = or -. Reset with a left flick, middle click or number-row 0.

Move with the arrow keys. **Z / X** act as A / B and **Enter / Right Shift** as Start / Select. **Esc** opens settings and Mods. Hold **Tab** for double speed. You can rebind controls in the launcher.

## Reporting problems

[Open an issue](https://github.com/mstan/OracleOfSeasonsRecompiled/issues) with the commit you built, operating system, active mods and steps to reproduce the problem. Include where you were in the game, what you expected and what happened. Please leave game images and firmware out of attachments.

<details>
<summary>Build details and references</summary>

| Cartridge | SHA-256 |
|---|---|
| The Legend of Zelda: Oracle of Seasons | `862a51368fb30539279d336b3fe193b43876d2cb15c87a36f5da517804ab3971` |

Keep native saves in your cartridge profile. Save states are specific to the build that made them.

</details>

## License

The [gbcllr engine](https://github.com/mstan/gbcllr) has its own license. Third-party components retain their own licenses. Game images and game data belong to their respective rights holders and are excluded from the source distribution.

---

<p align="center">
  <sub><b>R.A.I.D. — Retro AI Development</b> · a Discord for AI-assisted retro reverse-engineering, decomp &amp; recomp</sub>
</p>

<p align="center">
  <a href="https://discord.gg/Ad9BwSzctP"><img src=".github/raid-discord.png" alt="Join the Retro AI Development (R.A.I.D.) Discord" width="200"></a>
</p>
