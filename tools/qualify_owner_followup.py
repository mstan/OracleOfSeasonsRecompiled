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
    # Let a physical doorway return spawn the source's e0 indicator. Direct
    # injection into a paused, mid-instruction native object loop is racy.
    fixture()
    s.call('oracle_position',x=136 if ages else 56,y=56 if ages else 40)
    s.call('press',buttons='U',frames=32);step(100)
    s.call('press',buttons='D',frames=100);step(85)
    assert s.call('oracle_state')['group']==0
    hud_state=s.out/'hud.state';s.call('save_state',path=str(hud_state))
    samples=[]
    for width,x in [(w,x) for w in [192,256,336,512] for x in [80,120]]:
        s.call('load_state',path=str(hud_state));s.call('oracle_position',x=x,y=72)
        s.call('oracle_world',width=width);step()
        s.call('oracle_view',hud=1);on,view=image(f'hud-{width}-{x}-on')
        s.call('oracle_view',hud=0);off,_=image(f'hud-{width}-{x}-off')
        diff=ImageChops.difference(on,off);box=diff.getbbox()
        assert view['hud_overlays']==1 and box and box[3]<=48 and box[2]-box[0]<=40,(view,box)
        assert width-12<=box[2]<=width-8,(width,box)
        # A colored edge pixel can match the terrain beneath it. Compare
        # the union of differences within one fixed screen-relative box.
        crop=(width-48,16,width,48)
        samples.append((on.crop(crop),diff.crop(crop),width-box[2]))
    assert len({v[2] for v in samples})==1,[v[2] for v in samples]
    for y in range(samples[0][0].height):
        for x in range(samples[0][0].width):
            if any(v[1].getpixel((x,y))!=(0,0,0) for v in samples):
                assert len({v[0].getpixel((x,y)) for v in samples})==1,(x,y)
    s.call('load_state',path=str(hud_state));s.call('oracle_world',width=256)
    boxes=[]
    for frame in range(64):
        step();s.call('oracle_view',hud=1);on,view=image(f'hud-animation-{frame}-on')
        s.call('oracle_view',hud=0);off,_=image(f'hud-animation-{frame}-off')
        box=ImageChops.difference(on,off).getbbox()
        if box:boxes.append(box)
    # Difference bounds can lose an edge row when its opaque color matches
    # the animated terrain beneath it; they must stay within the fixed box.
    assert all(216<=b[0]<=217 and 247<=b[2]<=248 and 18<=b[1]<=19 and 33<=b[3]<=34 for b in boxes) and len(boxes)>20,boxes
    report['hud_anchor']=dict(right_inset=samples[0][2],same_pixels_while_camera_moves=True,
        widths=[192,256,336,512],stationary_through_native_lifetime=True,
        prerequisite='physical native house entry and exit spawns the indicator; no injected object or gameplay-result flags')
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
