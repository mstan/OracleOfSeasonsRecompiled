"""Native connected-house traversal, screen overlays and fairy dialogue."""
import argparse
import json
from pathlib import Path
import time
from PIL import Image, ImageChops
from oracle_qa import Session

p=argparse.ArgumentParser(description=__doc__)
for name in ['game','exe','out','fixtures']:p.add_argument('--'+name,type=Path,required=True)
a=p.parse_args();ages='Ages' in str(a.game);report={}
with Session(a.game,a.exe,a.out,benchmark=True) as s:
    def step(n=1):
        s.call('step',count=n)
        end=time.monotonic()+30
        while not s.call('run_status')['paused']:
            if time.monotonic()>end:raise TimeoutError('native step')
            time.sleep(.002)
    def image(name):
        path=s.out/(name+'.png');s.call('screenshot',path=str(path),recompose=1)
        return Image.open(path).convert('RGB'),s.call('oracle_view')
    def fixture():
        s.call('pause');s.call('load_state',path=str(a.fixtures/'0.state'))
        s.call('oracle_world',width=256);s.call('oracle_view',hud=1,sprites=1)
        s.call('continue');s.advance(12);s.call('pause')
    if ages:
        fixture();s.call('continue');s.call('oracle_teleport',group=3,room=0xf8,x=80,y=88)
        s.advance(180);s.dismiss_dialogue();s.call('pause')
        s.call('save_state',path=str(s.out/'joined.state'))
        report['house_widths']=[]
        for width in [256,336,512]:
            s.call('oracle_world',width=width);step()
            shot,view=image(f'joined-{width}')
            assert view['interior_rooms']==2 and view['scene_width']==320,view
            if width>=320:
                left=(width-320)//2
                assert all(shot.getpixel((x,y))==(0,0,0) for y in range(16,144)
                           for x in list(range(left))+list(range(left+320,width)))
            report['house_widths'].append(view)
        s.call('oracle_world',width=256);s.call('oracle_position',x=149,y=88);step()
        report['traversal']=[]
        for button,frames,expected in [('R',80,0xf9),('L',100,0xf8)]:
            s.call('press',buttons=button,frames=frames)
            views=[]
            for frame in range(frames+10):
                step();_,view=image(f'house-{button}-{frame:03}');views.append(view)
            state=s.call('oracle_state');assert state['room']==expected,state
            assert all(v['interior_rooms']==2 and v['drawn_link']==1 and v['presentation'] in ['interior','transition'] for v in views)
            jumps=[abs(b['camera_x']-a['camera_x']) for a,b in zip(views,views[1:])]
            assert max(jumps)<=2,jumps
            report['traversal'].append(dict(button=button,state=state,max_camera_step=max(jumps),views=views))
        s.call('continue');s.press('S',8,100);s.call('pause')
        assert image('joined-menu')[1]['presentation']=='menu'
        before=s.call('oracle_world');step(12);after=s.call('oracle_world')
        assert before['ticks']==after['ticks']
        s.call('continue');s.press('S',8,100);s.call('pause')
        assert image('joined-resume')[1]['interior_rooms']==2
        s.call('oracle_position',x=80,y=104);s.call('press',buttons='D',frames=70);step(140)
        state=s.call('oracle_state');assert state['group']==0 and state['room']==0x57,state
        report['actual_house_exit']=state
    # Spawn only the source's temporary e0 indicator in a free interaction
    # slot, then execute its original native initializer and animation.
    fixture()
    slot=next(0xd040+i*0x100 for i in range(1,16) if not s.peek(0xd040+i*0x100)[0])
    s.poke(slot,bytes([1,0xe0])+bytes(62));step(26)
    hud_state=s.out/'hud.state';s.call('save_state',path=str(hud_state))
    samples=[]
    for x in [80,120]:
        s.call('load_state',path=str(hud_state));s.call('oracle_position',x=x,y=72);step()
        s.call('oracle_view',hud=1);on,view=image(f'hud-{x}-on')
        s.call('oracle_view',hud=0);off,_=image(f'hud-{x}-off')
        diff=ImageChops.difference(on,off);box=diff.getbbox()
        assert view['hud_overlays']==1 and box and box[3]<=48 and box[2]-box[0]<=40,(view,box)
        samples.append((on,diff,box))
    assert samples[0][2]==samples[1][2],[v[2] for v in samples]
    for y in range(144):
        for x in range(256):
            if any(v[1].getpixel((x,y))!=(0,0,0) for v in samples):
                assert samples[0][0].getpixel((x,y))==samples[1][0].getpixel((x,y)),(x,y)
    report['hud_anchor']=dict(box=samples[0][2],same_pixels_while_camera_moves=True,
        prerequisite='spawn source e0 interaction in a free slot; no gameplay-result flags changed')
    s.call('oracle_view',hud=1)
    if not ages:
        fixture();s.call('continue')
        s.call('oracle_teleport',group=5,room=0x0a,x=120,y=104);s.advance(180);s.call('pause')
        state=s.call('oracle_state');assert state['text'],state
        report['dialog_widths']=[]
        for width in [256,336,512]:
            s.call('oracle_world',width=width);step()
            shot,view=image(f'fairy-dialog-{width}')
            assert view['presentation']=='dialog',view
            left=(width-160)//2
            assert all(shot.getpixel((x,y))==(0,0,0) for y in range(96,144)
                       for x in list(range(left))+list(range(left+160,width)))
            report['dialog_widths'].append(view)
        s.call('continue');s.dismiss_dialogue();s.wait_playable();s.call('pause')
        report['dialog_resumed']=s.call('oracle_control')
        assert not report['dialog_resumed']['disabled_objects'],report['dialog_resumed']
        image('fairy-resumed')
        s.call('save_state',path=str(s.out/'fairy-resume.state'))
    report['world']=s.call('oracle_world')
    assert not report['world']['failures'] and not report['world']['neighbor_fallbacks'],report['world']
    (s.out/'followup.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!='traversal'}),flush=True)
