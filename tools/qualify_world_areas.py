"""Source-derived border traversal, modal and aspect checks through TCP."""
import argparse
import json
from pathlib import Path
from oracle_qa import Session
ap=argparse.ArgumentParser(description=__doc__)
for name in ['game','exe','out','state']:ap.add_argument('--'+name,type=Path,required=True)
a=ap.parse_args()
ages='Ages' in str(a.game.resolve())
cases=[(0,0x88),(0,0x56),(0,0xc8),(0,0x34)]
cases += [(1,r) for r in ([0x88,0x56,0xc8,0x34] if ages else [0x22,0x45,0x57,0x69])]
results=[]
with Session(a.game,a.exe,a.out,strict=False) as s:
    for case,(group,room) in enumerate(cases):
        record=dict(group=group,room=room,exits=[])
        try:
            s.batch([dict(cmd='load_state',path=str(a.state)),dict(cmd='oracle_world',reset=1)])
            flags=s.peek('wGlobalFlags',5)
            s.poke(s.address('wGlobalFlags')+1,flags[1]|4)
            s.poke(s.address('wGlobalFlags')+4,flags[4]|2)
            s.call('oracle_cheats',invulnerable=1)
            s.call('oracle_teleport',group=group,room=room,x=80,y=72)
            s.advance(180);s.dismiss_dialogue();s.advance(60)
            state=s.call('oracle_state');record['loaded']=state
            if state['group']!=group or state['room']!=room:
                raise RuntimeError('Native loader selected a different destination')
            s.shot(f'{case:02}-area')
            baseline=s.out/f'{case:02}-area.state'
            s.call('save_state',path=str(baseline))
            collisions=s.peek('wRoomCollisions',128)
            edge=[[(x,0) for x in range(1,9)],[(9,y) for y in range(1,7)],
                  [(x,7) for x in range(1,9)],[(0,y) for y in range(1,7)]]
            for direction,tiles in enumerate(edge):
                choices=[(x,y) for x,y in tiles if collisions[y*16+x]==0]
                if not choices:continue
                tx,ty=choices[len(choices)//2]
                x=tx*16+8;y=ty*16+8
                if direction==0:y=20
                if direction==1:x=140
                if direction==2:y=108
                if direction==3:x=20
                expected=room+[-16,1,16,-1][direction]
                s.batch([dict(cmd='load_state',path=str(baseline)),dict(cmd='oracle_position',x=x,y=y)])
                before=s.call('oracle_world')
                s.press(['U','R','D','L'][direction],55,8)
                after=s.call('oracle_state');world=s.call('oracle_world')
                passed=after['group']==group and after['room']==expected and world['handoffs']>before['handoffs']
                record['exits'].append(dict(direction=direction,expected=expected,passed=passed,state=after,world=world))
                s.shot(f'{case:02}-exit-{direction}')
            s.call('load_state',path=str(baseline))
            for width in [160,256,336,512]:
                s.call('oracle_world',width=width);s.advance(4)
                s.shot(f'{case:02}-width-{width}')
                record.setdefault('widths',[]).append(s.call('oracle_world'))
            s.press('S',8,120)
            menu=s.call('oracle_state')
            before=s.call('oracle_world');s.advance(30);after=s.call('oracle_world')
            record['pause']=dict(state=menu,frozen=before['ticks']==after['ticks'])
            s.shot(f'{case:02}-menu')
            s.press('S',8,150)
            record['resume']=s.call('oracle_state');record['world']=s.call('oracle_world')
            s.shot(f'{case:02}-resume')
        except Exception as error:
            record['error']=str(error)
        results.append(record)
        (s.out/'areas.json').write_text(json.dumps(results,indent=2))
        print(json.dumps(record),flush=True)
