"""Native doorway curtains and palette fades, including every host step cost."""
import argparse,json,time
from pathlib import Path
from PIL import Image,ImageChops
from oracle_qa import Session
p=argparse.ArgumentParser(description=__doc__)
for n in ['game','exe','out','fixtures']:p.add_argument('--'+n,type=Path,required=True)
a=p.parse_args();ages='Ages' in str(a.game);report={}
with Session(a.game,a.exe,a.out,benchmark=True) as s:
 def step(n=1):
  start=time.perf_counter();s.call('step',count=n)
  end=time.monotonic()+30
  while not s.call('run_status')['paused']:
   if time.monotonic()>end:raise TimeoutError('native frame')
   time.sleep(.001)
  return (time.perf_counter()-start)*1000
 def shot(name):
  path=s.out/(name+'.png');s.call('screenshot',path=str(path),recompose=1)
  return Image.open(path).convert('RGB')
 def fixture(width):
  s.call('pause');s.call('load_state',path=str(a.fixtures/'0.state'))
  s.call('oracle_world',width=width);step(30)
 report['doors']=[]
 for width in [256,512]:
  fixture(width)
  s.call('oracle_position',x=136 if ages else 56,y=56 if ages else 40)
  for direction,frames in [('U',100),('D',170)]:
   s.call('press',buttons=direction,frames=32 if direction=='U' else 100)
   samples=[];curtains=[]
   for f in range(frames):
    cost=step();state=s.call('oracle_state');view=s.call('oracle_view')
    screen=s.peek('wScreenTransitionState',22)
    samples.append(dict(frame=f,host_step_ms=cost,state=state,view=view,screen=screen.hex(),world=s.call('oracle_world')))
    if state['scroll']==2 and screen[0]==1 and screen[1]==2 and screen[15] in [3,9,19]:
     assert view['scene_group']==state['group'] and view['scene_room']==state['room'],view
     assert view['presentation']=='curtain',view
     im=shot(f'door-{width}-{direction}-{screen[15]}')
     left=width//2-(screen[15]//2)*width//20
     right=width//2+((screen[15]+1)//2)*width//20
     fill=im.getpixel((0,0))
     assert all(im.getpixel((x,y))==fill for y in range(16,144) for x in list(range(max(0,left)))+list(range(min(width,right),width)))
     curtains.append(screen[15])
     if screen[15]==9:
      checkpoint=s.out/'opening.state';s.call('save_state',path=str(checkpoint))
      before=s.call('state_hash')['hash'];step(3);s.call('load_state',path=str(checkpoint))
      assert before==s.call('state_hash')['hash']
      assert not ImageChops.difference(im,shot(f'opening-restored-{width}-{direction}')).getbbox()
   assert curtains==[3,9,19],curtains
   after=s.call('oracle_state')
   assert after['group']==(2 if ages else 3) if direction=='U' else after['group']==0,after
   report['doors'].append(dict(width=width,direction=direction,samples=samples,max_step_ms=max(v['host_step_ms'] for v in samples)))
 # Request the original game's fadeout warp path, not direct room mutation.
 # This is a loader prerequisite; no completion/result flags are written.
 fixture(256);before=shot('fade-before')
 s.poke('wWarpDestGroup',[0x80,0x88 if ages else 0x56,0x84,0x55,3])
 report['fade_prerequisite']='native warp loader request, transition2=3; no success flags'
 report['fade']=[];out_offsets=set();in_offsets=set()
 for f in range(180):
  cost=step();mode=s.peek('wPaletteThread_mode')[0]
  offset=s.peek(s.symbols['wThreadStateBuffer']+31)[0]
  row=dict(frame=f,mode=mode,offset=offset,host_step_ms=cost,state=s.call('oracle_state'),view=s.call('oracle_view'))
  if mode in [1,2,7] and offset in [4,12,20,28]:
   im=shot(f'fade-{mode}-{offset}')
   if mode==1:
    expected=before.copy()
    for y in range(16,144):
     for x in range(256):
      expected.putpixel((x,y),tuple(min(31,round(v*31/255)+offset)*255//31 for v in before.getpixel((x,y))))
    mismatch=sum(im.getpixel((x,y))!=expected.getpixel((x,y)) for y in range(16,144) for x in range(256))
    assert mismatch==0,(mode,offset,mismatch)
    row['exact_rgb555_fade_pixels']=256*128;out_offsets.add(offset)
   else:in_offsets.add(offset)
  report['fade'].append(row)
 assert out_offsets=={4,12,20,28},out_offsets
 assert in_offsets=={4,12,20,28},in_offsets
 assert s.call('oracle_state')['group']==0
 world=s.call('oracle_world');assert not world['failures'] and not world['neighbor_fallbacks'],world
 report['world']=world
 (s.out/'transitions.json').write_text(json.dumps(report,indent=2))
 print(json.dumps(dict(doors=[{k:v for k,v in d.items() if k!='samples'} for d in report['doors']],fade_out=sorted(out_offsets),fade_in=sorted(in_offsets),world=world)),flush=True)
