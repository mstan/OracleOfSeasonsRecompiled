"""Create disposable, current-build owner fixtures with native room loading."""
import argparse
import json
from pathlib import Path
from oracle_qa import Session
p=argparse.ArgumentParser(description=__doc__)
for name in ['game','exe','out','state','fixtures']:p.add_argument('--'+name,type=Path,required=True)
a=p.parse_args()
ages='Ages' in str(a.game.resolve())
a.fixtures.mkdir(parents=True,exist_ok=False)
cases=([(0,0x56,'Present village: doors and menus'),(0,0x88,'Present field: borders'),
        (1,0x56,'Past village: doors and borders'),(1,0x88,'Past field: borders')] if ages else
       [(0,0x88,'Horon village: doors and menus'),(0,0x56,'Holodrum field: borders'),
        (1,0x22,'Subrosia north: borders'),(1,0x57,'Subrosia south: borders')])
cases.append((2 if ages else 3, 0x0e if ages else 0x80,
              'East-side house: viewport, menu and exit'))
cases.append((3,0xf8,'Two-part village house: seamless interior') if ages else
             (5,0x0a,'Fairy fountain: dialogue and return'))
result=[]
with Session(a.game,a.exe,a.out,strict=True,benchmark=True) as s:
    for index,(group,room,name) in enumerate(cases):
        s.batch([dict(cmd='load_state',path=str(a.state)),dict(cmd='oracle_world',reset=1,width=-1)])
        flags=s.peek('wGlobalFlags',5)
        s.poke(s.address('wGlobalFlags')+1,flags[1]|4)
        s.poke(s.address('wGlobalFlags')+4,flags[4]|2)
        # Explicit fixture prerequisites: opening control locks and equipment.
        # No boss, puzzle, chest or room-clear result bits are set.
        for k,v in [('wMenuDisabled',0),('wDisableLinkCollisionsAndMenu',0),
                    ('wLinkMaxHealth',80),('wLinkHealth',80),('wSwordLevel',3),
                    ('wInventoryA',5),('wInventoryB',3)]:s.poke(k,v)
        treasure=s.peek('wObtainedTreasureFlags')[0];s.poke('wObtainedTreasureFlags',treasure|0x28)
        s.call('oracle_cheats',invulnerable=1,weak_enemies=1)
        x,y=(80,88) if ages and (group,room)==(3,0xf8) else (120,104) if not ages and (group,room)==(5,0x0a) else (80,72)
        s.call('oracle_teleport',group=group,room=room,x=x,y=y)
        s.advance(180);s.dismiss_dialogue();s.wait_playable();s.advance(12)
        state=s.call('oracle_state');world=s.call('oracle_world')
        assert state['group']==group and state['room']==room and state['link']['state']==1,(name,state)
        assert world['live'] and not world['failures'] and not world['neighbor_fallbacks'],world
        s.call('pause')
        filename=f'{index}.state';s.call('save_state',path=str(a.fixtures/filename))
        s.shot(f'{index}-ready')
        result.append(dict(name=name,file=filename,group=group,room=room))
        s.call('continue')
    (a.fixtures/'scenarios.json').write_text(json.dumps(result,indent=2))
    (a.fixtures/'identity.json').write_text(json.dumps(s.report,indent=2))
