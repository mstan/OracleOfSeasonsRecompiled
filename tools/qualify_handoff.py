"""Small strict-native gate for a seamless playtest handoff."""
import argparse
import json
from pathlib import Path
from oracle_qa import Session

p=argparse.ArgumentParser(description=__doc__)
for name in ['game','exe','out','state']:p.add_argument('--'+name,type=Path,required=True)
a=p.parse_args()
ages='Ages' in str(a.game.resolve())
report=[]
with Session(a.game,a.exe,a.out,strict=True,benchmark=True) as s:
    for group,room in [(0,0x88),(0,0x56),(1,0x88 if ages else 0x22)]:
        s.batch([dict(cmd='load_state',path=str(a.state)),dict(cmd='oracle_world',reset=1,width=256)])
        flags=s.peek('wGlobalFlags',5)
        s.poke(s.address('wGlobalFlags')+1,flags[1]|4)
        s.poke(s.address('wGlobalFlags')+4,flags[4]|2)
        for name in ['wMenuDisabled','wDisableLinkCollisionsAndMenu']:s.poke(name,0)
        s.call('oracle_cheats',invulnerable=1)
        s.call('oracle_teleport',group=group,room=room,x=80,y=72)
        s.advance(180);s.dismiss_dialogue();s.wait_playable();s.advance(12)
        base=s.out/f'{group}-{room:02x}.state';s.call('save_state',path=str(base))
        row=dict(group=group,room=room,exits=[])
        collisions=s.peek('wRoomCollisions',128)
        edges=[[(x,0) for x in range(1,9)],[(9,y) for y in range(1,7)],
               [(x,7) for x in range(1,9)],[(0,y) for y in range(1,7)]]
        for direction,edge in enumerate(edges):
            free=[(x,y) for x,y in edge if collisions[y*16+x]==0]
            if not free:continue
            tx,ty=free[len(free)//2];x,y=tx*16+8,ty*16+8
            if direction==0:y=20
            if direction==1:x=140
            if direction==2:y=108
            if direction==3:x=20
            s.batch([dict(cmd='load_state',path=str(base)),dict(cmd='oracle_position',x=x,y=y)])
            before=s.call('oracle_world');s.press(['U','R','D','L'][direction],45,8)
            state=s.call('oracle_state');world=s.call('oracle_world')
            row['exits'].append(dict(direction=direction,state=state,world=world,
                passed=state['group']==group and state['room']==room+[-16,1,16,-1][direction] and world['handoffs']>before['handoffs']))
            s.shot(f'{group}-{room:02x}-exit-{direction}')
        s.call('load_state',path=str(base));s.press('S',8,100)
        row['menu']=s.call('oracle_state');before=s.call('oracle_world');s.advance(30)
        row['pause_frozen']=before['ticks']==s.call('oracle_world')['ticks']
        s.press('S',8,100);row['resume']=s.call('oracle_state');row['world']=s.call('oracle_world')
        s.shot(f'{group}-{room:02x}-resumed')
        report.append(row)
        (s.out/'handoff.json').write_text(json.dumps(report,indent=2))
        print(json.dumps(row),flush=True)
    assert all(x['pause_frozen'] and x['menu']['menu'] and not x['resume']['menu'] for x in report)
    assert all(not x['world']['failures'] and not x['world']['neighbor_fallbacks'] for x in report)
    assert all(e['passed'] for x in report for e in x['exits'])
