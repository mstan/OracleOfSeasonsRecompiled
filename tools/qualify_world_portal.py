"""Physical entrance/exit and menu checks, using original warp tiles."""
import argparse
import json
from pathlib import Path
from oracle_qa import Session
ap=argparse.ArgumentParser(description=__doc__)
for name in ['game','exe','out','state']:ap.add_argument('--'+name,type=Path,required=True)
a=ap.parse_args()
ages='Ages' in str(a.game.resolve())
report={}
with Session(a.game,a.exe,a.out,strict=False) as s:
    s.batch([dict(cmd='load_state',path=str(a.state)),dict(cmd='oracle_world',reset=1)])
    flags=s.peek('wGlobalFlags',5)
    s.batch([dict(cmd='write_ram',addr=f'{s.address("wGlobalFlags")+1:04x}',hex=f'{flags[1]|4:02x}'),
             dict(cmd='write_ram',addr=f'{s.address("wGlobalFlags")+4:04x}',hex=f'{flags[4]|2:02x}'),
             dict(cmd='oracle_teleport',group=0,room=0x56 if ages else 0x88,x=80,y=72)])
    s.advance(240)
    report['loaded']=s.call('oracle_state');report['control_before']=s.call('oracle_control')
    print(report,flush=True)
    # The fixture bypasses the still-unfinished opening story sequence's
    # control lock, separately from the menu/door result being tested.
    for name in ['wMenuDisabled','wDisableLinkCollisionsAndMenu']:
        if s.peek(name)[0]:s.poke(name,0);report.setdefault('prerequisite_bypasses',[]).append(name)
    s.press('S',8,120)
    report['menu_open']=s.call('oracle_state');before=s.call('oracle_world');s.advance(30);after=s.call('oracle_world')
    report['pause_frozen']=before['ticks']==after['ticks']
    s.shot('menu')
    s.press('S',8,150);report['menu_closed']=s.call('oracle_state');s.shot('resumed')
    baseline=s.out/'outside.state';s.call('save_state',path=str(baseline))
    layout=s.peek('wRoomLayout',128)
    warps=[(x,y,layout[y*16+x]) for y in range(8) for x in range(10) if layout[y*16+x] in ([0xdc,0xdd,0xde,0xdf,0xed,0xee,0xef] if ages else [0xe6,0xe7,0xe8,0xe9,0xea,0xed,0xee,0xef])]
    report['entrance_tiles']=warps
    for x,y,tile in warps:
        s.batch([dict(cmd='load_state',path=str(baseline)),dict(cmd='oracle_position',x=x*16+8,y=min(120,y*16+24))])
        s.press('U',32,120)
        state=s.call('oracle_state')
        report['entered']=state
        if state['group']>=2:
            s.shot('inside');s.dismiss_dialogue();s.advance(40)
            s.press('D',100,120)
            report['exited']=s.call('oracle_state');report['world_after']=s.call('oracle_world');s.shot('outside-again')
            break
    print(json.dumps(report),flush=True)
    (s.out/'portal.json').write_text(json.dumps(report,indent=2))
