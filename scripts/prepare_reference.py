#!/usr/bin/env python3
"""Build the pinned upstream disassembly and import byte-verified annotations.

Requires WLA-DX 10.6, make, PyYAML, Pillow and pypng. On Windows use the
MSYS2 make/bash toolchain. Reference ROMs and generated metadata stay ignored.
"""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source', type=Path)
    ap.add_argument('--wla-bin', type=Path)
    ap.add_argument('--skip-build', action='store_true')
    args = ap.parse_args()
    game = Path(__file__).resolve().parents[1]
    lock = json.loads((game / 'reference.lock.json').read_text())
    source = (args.source or game / 'reference/source').resolve()
    if not source.exists():
        subprocess.run(['git', 'clone', lock['repository'], str(source)], check=True)
        subprocess.run(['git', '-C', str(source), 'checkout', '--detach', lock['commit']], check=True)
    head = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
    if head != lock['commit']:
        raise RuntimeError(f'Reference must be pinned at {lock["commit"]}; found {head}')
    roms = list((game / 'roms').glob('*.gbc'))
    if len(roms) != 1 or hashlib.sha256(roms[0].read_bytes()).hexdigest() != lock['rom_sha256']:
        raise RuntimeError('Expected the verified US input ROM')
    if not args.skip_build:
        env = dict(os.environ)
        if args.wla_bin:
            env['PATH'] = str(args.wla_bin.resolve()) + os.pathsep + env['PATH']
        command = ['make', '-j4', lock['game'], 'PYTHON=' + sys.executable.replace('\\', '/')]
        if os.name == 'nt':
            # bash invokes make directly with an argument array. No string-built
            # shell command or Windows drive path is passed to an MSYS shim.
            command = ['C:/msys64/usr/bin/bash.exe', '-c', 'exec make "$@"', 'make',
                       '-j4', lock['game'], 'PYTHON=' + sys.executable.replace('\\', '/')]
            env['PATH'] = (str(args.wla_bin.resolve()) + ';' if args.wla_bin else '') + 'C:/msys64/usr/bin;C:/msys64/mingw64/bin;' + env['PATH']
        subprocess.run(command, cwd=source, env=env, check=True)
    importer = game.parent / 'gb-recompiled/tools/import_wla_disassembly.py'
    command = [sys.executable, str(importer), '--source', str(source), '--symbols', str(source / (lock['game'] + '.sym')),
               '--reference-rom', str(source / (lock['game'] + '.gbc')), '--rom', str(roms[0]),
               '--out', str(game / 'reference'), '--exclude', lock['exclude'],
               '--define', 'ROM_'+lock['game'].upper(),
               '--undefine', 'ROM_'+('SEASONS' if lock['game']=='ages' else 'AGES')]
    for i in range(1, 7):
        command.extend(['--data-section', 'AudioData' + str(i)])
    subprocess.run(command, check=True)
    metadata = json.loads((game / 'reference/disassembly.json').read_text())
    names = ['wThreadStateBuffer', 'wActiveGroup', 'wActiveRoom', 'wRoomStateModifier', 'wRoomIsLarge',
             'wScrollMode', 'wScreenTransitionState', 'wMenuLoadState', 'wMenuActiveState', 'wTextIsActive',
             'w1Link.state', 'w1Link.xh', 'w1Link.yh', 'w1Link.invincibilityCounter', 'wLinkHealth',
             'wLinkMaxHealth', 'wGlobalFlags', 'wInventoryA', 'wInventoryB', 'wSwordLevel', 'wObtainedTreasureFlags',
             'wWarpDestGroup', 'wWarpDestRoom', 'wWarpDestPos', 'wWarpTransition', 'wWarpTransition2',
             'wRoomLayout', 'wRoomCollisions', 'wNumEnemies', 'wDisabledObjects', 'wPaletteThread_mode',
             'wRoomWidth', 'wRoomHeight', 'wNumBombs', 'wSeedSatchelLevel', 'wTilesetFlags',
             'wGameKeysPressed', 'wGameKeysJustPressed', 'wScreenTransitionDirection',
             'wScreenTransitionBoundaryX', 'wScreenTransitionBoundaryY', 'wLinkLocalRespawnX',
             'wLinkLocalRespawnY', 'screenTransitionState2', 'screenTransitionState2@transitionUp',
             'getNextActiveRoom', 'wOpenedMenuType', 'wLoadedObjectGfxIndex', 'wLoadedTreeGfxActive',
             'wEnemyIDToLoadExtraGfx', 'wInteractionIDToLoadExtraGfx', 'wChangedTileQueueHead',
             'wChangedTileQueueTail', 'wAnimationQueueHead', 'wAnimationQueueTail', 'wMinimapGroup',
             'wMinimapRoom', 'wGroup0RoomFlags', 'wGroup1RoomFlags', 'wMenuDisabled',
             'wDisableLinkCollisionsAndMenu', 'wLinkDeathTrigger', 'wActiveMusic', 'wActiveMusic2',
             'hCameraX', 'hCameraY', 'w1Link.visible', 'w1Link.zh', 'w1Link.oamFlags',
             'w1Link.oamTileIndexBase', 'w1Link.oamDataAddress', 'BASE_OAM_DATA_BANK']
    header = ['#pragma once', '#define OS_AGES ' + str(int(lock['game'] == 'ages'))]
    for name in names:
        header.append(f'#define OS_{name.replace(".", "_").replace("@", "_")} 0x{metadata["labels"].get(name, {}).get("addr", metadata["definitions"].get(name, -1)):04x}')
        if header[-1].endswith('0x-001'):
            raise ValueError(f'Missing source symbol: {name}')
    constants = (source / 'constants/common/other.s').read_text()
    for name in ['OVERWORLD_WIDTH', 'OVERWORLD_HEIGHT']:
        values = re.findall(r'\.define\s+' + name + r'\s+(\d+)', constants)
        if len(values) != 2:
            raise ValueError('Unexpected source map dimensions: ' + name)
        header.append('#define OS_' + name + ' ' + values[int(lock['game'] == 'seasons')])
    (game / 'reference/oracle_symbols.h').write_text('\n'.join(header) + '\n')


if __name__ == '__main__':
    main()
