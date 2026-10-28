"""Pixel checks for stale border sprites, wide menus, portals and large rooms."""
import argparse
import json
from pathlib import Path
import time
from PIL import Image, ImageChops
from oracle_qa import Session

p=argparse.ArgumentParser(description=__doc__)
for name in ['game','exe','out','fixtures']:p.add_argument('--'+name,type=Path,required=True)
a=p.parse_args()
ages='Ages' in str(a.game.resolve())
report=dict(borders=[],menus=[],portals=[])
with Session(a.game,a.exe,a.out,strict=True,benchmark=True) as s:
    def step(n=1):
        s.call('step',count=n)
        end=time.monotonic()+30
        while time.monotonic()<end:
            if s.call('run_status')['paused']:return
            time.sleep(.005)
        raise TimeoutError('Single-frame input did not pause')
    def capture(name):
        path=s.out/(name+'.png')
        shot=s.call('screenshot',path=str(path),recompose=1)
        return Image.open(path).convert('RGB'),s.call('oracle_view'),shot
    def check_room_void(name, room_width):
        # Compare complete output pixels, including actors, with the expected
        # source room bounds. Resizing must not change the room's own pixels.
        reference=None
        snapshot=s.out/(name+'-void.state')
        s.call('save_state',path=str(snapshot))
        for width in [256,336,512]:
            s.call('load_state',path=str(snapshot))
            s.call('oracle_world',width=width)
            step()
            image,view,shot=capture(f'{name}-void-{width}')
            assert shot['width']==width,shot
            assert view['presentation']=='interior' and view['room_width']==room_width,view
            left=(width-room_width)//2
            outside=[image.getpixel((x,y)) for y in range(16,144)
                     for x in list(range(left))+list(range(left+room_width,width))]
            errors=sum(p!=(0,0,0) for p in outside)
            inside=image.crop((left,16,left+room_width,144)).tobytes()
            same=reference is None or reference==inside
            reference=inside
            report.setdefault('interior_void',[]).append(dict(room=name,width=width,
                room_width=room_width,outside_pixels=len(outside),nonblack_pixels=errors,
                room_pixels_unchanged=same))
            assert errors==0 and same,report['interior_void'][-1]
        s.call('load_state',path=str(snapshot))
        s.call('oracle_world',width=256)
        step()
        return capture(name+'-void-restored')
    def load(index=0,width=256):
        s.call('pause');s.call('set_input',buttons='-')
        s.call('load_state',path=str(a.fixtures/f'{index}.state'))
        s.call('oracle_world',reset=1,width=width);s.call('oracle_cheats',invulnerable=1)
        s.call('continue');s.advance(16);s.call('pause')
    # The old room must contain exactly its background once Link has left.
    # Compare actual composited pixels with the same paused native terrain,
    # in an empty border region, rather than trusting a sprite counter.
    cases=[(0,0,0x56,'R',149,88),(1,0,0x88,'U',88,19)] if ages else [(1,0,0x56,'R',149,88)]
    if ages:cases.append((3,1,0x88,'R',149,72))
    for index,group,room,button,x,y in cases:
        load(index)
        state=s.call('oracle_state')
        if (state['group'],state['room'])!=(group,room):
            s.call('continue');s.call('oracle_teleport',group=group,room=room,x=80,y=72)
            s.advance(180);s.call('pause')
        s.call('oracle_position',x=x,y=y);s.call('set_input',buttons=button)
        row=dict(group=group,room=room,button=button,frames=[])
        for frame in range(36):
            step();image,view,_=capture(f'border-{group}-{room:02x}-{button}-{frame:02}')
            row['frames'].append(dict(state=s.call('oracle_state'),view=view))
        s.call('set_input',buttons='-')
        image,view,_=capture(f'border-{group}-{room:02x}-{button}-final')
        s.call('oracle_view',sprites=0)
        background,_,_=capture(f'border-{group}-{room:02x}-{button}-background')
        s.call('oracle_view',sprites=1)
        ox=(room&15)*160-view['camera_x'];oy=(room>>4)*128-view['camera_y']+16
        roi=(ox+152,oy+y-16,ox+160,oy+y) if button=='R' else (ox+x-8,oy,ox+x+8,oy+8)
        roi=tuple(map(int,roi));diff=ImageChops.difference(image.crop(roi),background.crop(roi))
        row['old_border_roi']=roi;row['stale_pixels']=sum(v!=(0,0,0) for v in diff.get_flattened_data())
        row['arrived']=row['frames'][-1]['state']['room']==room+(1 if button=='R' else -16)
        row['single_link']=all(t['view']['drawn_link']==1 for t in row['frames'] if t['view']['presentation']=='overworld')
        report['borders'].append(row)
        (s.out/'corners-partial.json').write_text(json.dumps(report,indent=2))
        assert row['arrived'] and row['stale_pixels']==0 and row['single_link'],{k:row[k] for k in ['group','room','arrived','stale_pixels','single_link']}
    for width in [256,336,512]:
        load(0,width);s.call('continue');s.press('S',8,100);s.call('pause')
        image,view,shot=capture(f'menu-{width}')
        before=s.call('oracle_world');step(20);after=s.call('oracle_world')
        black=sum(image.getpixel((x,80))==(0,0,0) for x in range(width))
        row=dict(width=width,view=view,pixel_width=shot['width'],black_pixels_midrow=black,
                 frozen=before['ticks']==after['ticks'])
        report['menus'].append(row)
        assert view['presentation']=='menu' and shot['width']==width and black==0 and row['frozen'],row
        s.call('continue');s.press('S',8,100);s.call('pause')
        assert capture(f'menu-resume-{width}')[1]['presentation']=='overworld'
    # Physically use the actual entrance and exit. Sample the entering frames.
    load(0)
    room=0x56 if ages else 0x88
    layout=s.peek('wRoomLayout',128)
    warp_ids=([0xdc,0xdd,0xde,0xdf,0xed,0xee,0xef] if ages else [0xe6,0xe7,0xe8,0xe9,0xea,0xed,0xee,0xef])
    entrances=[(x,y) for y in range(8) for x in range(10) if layout[y*16+x] in warp_ids]
    assert entrances,'No actual entrance tile in fixture'
    outside=s.out/'outside.state';s.call('save_state',path=str(outside))
    attempts=[]
    for candidate,(x,y) in enumerate(entrances):
        s.call('load_state',path=str(outside))
        s.call('oracle_position',x=x*16+8,y=min(120,y*16+24));s.call('press',buttons='U',frames=32)
        row=dict(frames=[],tile=[x,y])
        for frame in range(100):
            step()
            if frame%4==0:
                _,view,shot=capture(f'house-{candidate}-entry-{frame:03}')
                assert shot['width']==256,shot
            else:view=s.call('oracle_view')
            row['frames'].append(view)
            assert view['presentation']!='native',view
        state=s.call('oracle_state');attempts.append(dict(tile=[x,y],state=state))
        if state['group']>=2:break
    report['entrance_attempts']=attempts
    row['entered']=s.call('oracle_state');assert row['entered']['group']>=2,row
    _,row['inside'],_=capture('house-inside')
    check_room_void('house',160)
    s.call('save_state',path=str(s.out/'house.state'))
    s.call('continue');s.dismiss_dialogue();s.call('pause');s.call('press',buttons='D',frames=100)
    row['exit_frames']=[]
    for frame in range(200):
        step()
        if frame%8==0:_,view,_=capture(f'house-exit-{frame:03}')
        else:view=s.call('oracle_view')
        row['exit_frames'].append(view)
        assert view['presentation']!='native',view
    row['exited']=s.call('oracle_state');_,row['outside'],_=capture('house-exited')
    assert row['exited']['group']==0 and row['exited']['room']==room and row['outside']['presentation']=='overworld',row
    report['portals'].append(row)
    # Source-known real room, not unused 4:00 (which is genuinely blank).
    load(0);s.call('continue')
    s.call('oracle_teleport',group=4,room=0x12 if ages else 0x0b,x=120,y=88)
    s.advance(180);s.dismiss_dialogue();s.advance(16);s.call('pause')
    image,view,_=capture('large-interior')
    report['large']=view
    assert view['presentation']=='interior' and view['room_width']==240,view
    # A wide camera exposes both sides of the full 240px layout simultaneously.
    assert view['camera_x']==-8 and len(set(image.get_flattened_data()))>10,view
    image,view,_=check_room_void('large-interior',240)
    s.call('save_state',path=str(s.out/'large.state'))
    before=s.call('oracle_world_hash')['hash'];before_pixels=image.tobytes()
    s.call('load_state',path=str(s.out/'large.state'))
    image,_,_=capture('large-restored')
    report['interior_roundtrip']=before==s.call('oracle_world_hash')['hash'] and image.tobytes()==before_pixels
    assert report['interior_roundtrip']
    report['world']=s.call('oracle_world')
    assert not report['world']['failures'] and not report['world']['neighbor_fallbacks'],report['world']
    (s.out/'corners.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k not in ['borders','portals']}),flush=True)
