"""Derive encounter destinations and physical approach routes from the disassembly.

This is an inventory, not a pass list. Object prerequisites and linked-game
controllers still need explicit runtime observations in the qualification log.
"""
import argparse
import json
from pathlib import Path
import re


def catalog(source, game):
    symbols = {}
    for line in (source/(game+'.sym')).read_text().splitlines():
        match=re.fullmatch(r'([\da-fA-F]+):([\da-fA-F]+)\s+(\S+)',line)
        if match:symbols[match[3]]=(int(match[1],16),int(match[2],16))
    rom=(source/(game+'.gbc')).read_bytes()
    bank,addr=symbols['tilesetData']
    tileset_base=bank*0x4000+addr%0x4000
    names = {}
    for path in [source/'constants/common/enemies.s', source/f'constants/{game}/enemies.s']:
        names.update({int(value,16): name for name,value in re.findall(r'\.define\s+(ENEMY_\w+)\s+\$([\da-fA-F]+)',path.read_text())})
    layouts, pending, current = {}, [], None
    for line in (source/f'data/{game}/dungeonLayouts.s').read_text().splitlines():
        match = re.match(r'(dungeon[\da-f]{2}Layout):',line)
        if match:
            pending.append(match[1]);current=None
        elif line.strip().startswith('.db'):
            if current is None:
                current=[]
                for name in pending:layouts[name]=current
                pending=[]
            current.extend(int(value,16) for value in re.findall(r'\$([\da-fA-F]+)',line.split(';')[0]))
    groups = {}
    label = None
    for line in (source/f'data/{game}/dungeonData.s').read_text().splitlines():
        match = re.match(r'dungeonData([\da-f]{2}):',line)
        if match:label=int(match[1],16)
        match = re.search(r'm_DungeonData\s+>wGroup([45])RoomFlags,.*?(dungeon[\da-f]{2}Layout)',line)
        if match:groups[label]=(int(match[1]),match[2])
    rows=[]
    for path in sorted((source/f'objects/{game}').glob('*.s')):
        room=None
        for number,line in enumerate(path.read_text().splitlines(),1):
            match=re.match(r'group([0-7])Map([\da-f]{2})\w*:',line)
            if match:room=(int(match[1]),int(match[2],16))
            elif re.match(r'\w+:',line):room=None
            match=re.search(r'obj_(SpecificEnemyA|SpecificEnemyB|RandomEnemy)\s+(.*)',line)
            if not match or not room:continue
            values=[int(value,16) for value in re.findall(r'\$([\da-fA-F]+)',match[2])]
            offset=0 if match[1]=='SpecificEnemyB' or (match[1]=='SpecificEnemyA' and len(values)==4) else 1
            if len(values)<=offset:continue
            enemy=values[offset]
            if enemy<0x70 and enemy not in (1,2,3,4,6,7):continue
            row=dict(group=room[0],room=room[1],enemy=enemy,name=names.get(enemy,hex(enemy)),
                     source=f'{path.relative_to(source).as_posix()}:{number}',approaches=[])
            indices=(source/f'rooms/{game}/group{room[0]}Tilesets.bin').read_bytes()
            tileset=tileset_base+indices[room[1]]*8
            if rom[tileset]==0xff:
                pointer=rom[tileset+1]|(rom[tileset+2]<<8)
                tileset=bank*0x4000+pointer%0x4000
            layout_group=rom[tileset+6]
            row['layout_group']=layout_group
            layout_file=source/f'rooms/{game}/large/room{layout_group:02x}{room[1]:02x}.bin'
            stride,width=16,15
            if not layout_file.exists():
                layout_file=source/f'rooms/{game}/small/room{layout_group:02x}{room[1]:02x}.bin'
                stride,width=10,10
            if layout_file.exists():
                tiles=layout_file.read_bytes();height=len(tiles)//stride
                # Shutter directions are defined in doorController.s; enter
                # from a neighbor rather than bypassing its closing sequence.
                doors=[]
                for y in range(height):
                    if tiles[y*stride]==0x7b:doors.append(('R',-1,0,width*16-24,y*16+8))
                for x in range(width):
                    if tiles[(height-1)*stride+x]==0x7a:doors.append(('U',0,1,x*16+8,24))
                for y in range(height):
                    if tiles[y*stride+width-1]==0x79:doors.append(('L',1,0,24,y*16+8))
                for x in range(width):
                    if tiles[x]==0x78:doors.append(('D',0,-1,x*16+8,height*16-24))
                for dungeon,(group,layout) in groups.items():
                    if group!=room[0]:continue
                    cells=layouts[layout]
                    for index,value in enumerate(cells):
                        if value!=room[1]:continue
                        for button,dx,dy,x,y in doors:
                            nx,ny=index%8+dx,(index%64)//8+dy
                            if not 0<=nx<8 or not 0<=ny<8:continue
                            neighbor=cells[(index//64)*64+ny*8+nx]
                            if neighbor and neighbor!=value:
                                row['approaches'].append(dict(dungeon=dungeon,room=neighbor,button=button,x=x,y=y))
            rows.append(row)
    return rows


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--game',choices=['ages','seasons'],required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    rows=catalog(args.source,args.game)
    args.out.write_text(json.dumps(rows,indent=2))
    print(json.dumps(dict(encounters=len(rows),with_approaches=sum(bool(row['approaches']) for row in rows))))
