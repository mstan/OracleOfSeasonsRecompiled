"""Snapshot/rewind determinism, Fit resize and bounded throughput checks."""
import argparse
import hashlib
import json
from pathlib import Path
import time
from oracle_qa import Session
ap=argparse.ArgumentParser(description=__doc__)
for name in ['game','exe','out','state']:ap.add_argument('--'+name,type=Path,required=True)
ap.add_argument('--window',action='store_true')
ap.add_argument('--baseline',action='store_true')
a=ap.parse_args()
report={}
with Session(a.game,a.exe,a.out,strict=True,headless=not a.window,world=not a.baseline,benchmark=not a.window) as s:
    s.batch([dict(cmd='load_state',path=str(a.state)),dict(cmd='oracle_world',reset=1)])
    s.advance(12)
    s.call('pause')
    s.call('save_state',path=str(s.out/'roundtrip.state'))
    before=s.batch([dict(cmd='state_hash'),dict(cmd='oracle_world_hash'),dict(cmd='oracle_state')])
    s.call('screenshot',path=str(s.out/'before.png'),recompose=1)
    s.call('oracle_position',x=120,y=80)
    s.call('load_state',path=str(s.out/'roundtrip.state'))
    after=s.batch([dict(cmd='state_hash'),dict(cmd='oracle_world_hash'),dict(cmd='oracle_state')])
    s.call('screenshot',path=str(s.out/'after.png'),recompose=1)
    def values(reply):return {k:v for k,v in reply.items() if k!='id'}
    report['roundtrip_state']=list(map(values,before))==list(map(values,after))
    report['roundtrip_pixels']=hashlib.sha256((s.out/'before.png').read_bytes()).hexdigest()==hashlib.sha256((s.out/'after.png').read_bytes()).hexdigest()
    # Execute the same complete native frames twice, including each neighbor.
    def step(count):
        start=s.call('run_status')['guest_frame']
        s.call('step',count=count)
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            state=s.call('run_status')
            if state['paused'] and state['guest_frame']>=start+count:return
            time.sleep(.01)
        raise TimeoutError('step did not pause')
    step(12)
    first=s.batch([dict(cmd='state_hash'),dict(cmd='oracle_world_hash')])
    s.call('load_state',path=str(s.out/'roundtrip.state'))
    step(12)
    second=s.batch([dict(cmd='state_hash'),dict(cmd='oracle_world_hash')])
    report['replay']=list(map(values,first))==list(map(values,second))
    s.call('continue');s.advance(90);s.call('pause')
    report['rewind_before']=s.call('rewind_info')
    report['rewound']=s.call('rewind',snapshots=10)
    report['rewind_after']=s.call('rewind_info')
    s.call('continue')
    for width,height in [(960,720),(1280,720),(1680,720),(2560,720),(960,720)]:
        s.call('oracle_world',width=-1)
        s.call('window_size',width=width,height=height)
        s.advance(6)
        screenshot=s.call('screenshot',path=str(s.out/f'fit-{width}.png'),recompose=1)
        expected=max(160,round(width*144/height))
        report.setdefault('resize',[]).append(dict(window=[width,height],expected=expected,screenshot=screenshot,world=s.call('oracle_world')))
    samples=[]
    s.advance(60)
    for i in range(5):
        start=s.call('run_status')['guest_frame'];clock=time.perf_counter()
        s.advance(180)
        end=s.call('run_status')['guest_frame'];elapsed=time.perf_counter()-clock
        samples.append(dict(frames=end-start,seconds=elapsed,fps=(end-start)/elapsed))
    report['throughput_samples']=samples;report['world']=s.call('oracle_world')
    print(json.dumps(report),flush=True)
    (s.out/'state-checks.json').write_text(json.dumps(report,indent=2))
    assert report['roundtrip_state'] and report['roundtrip_pixels'] and report['replay']
    assert all(x['screenshot']['width']==x['expected'] for x in report['resize'])
