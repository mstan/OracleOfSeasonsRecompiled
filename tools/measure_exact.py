"""Throughput of identical fixed-count native workloads, with state hashes."""
import argparse
import json
from pathlib import Path
import time
from oracle_qa import Session
p=argparse.ArgumentParser(description=__doc__)
for name in ['game','exe','out','state']:p.add_argument('--'+name,type=Path,required=True)
p.add_argument('--package',required=True)
a=p.parse_args();report=dict(package=a.package,samples=[])
with Session(a.game,a.exe,a.out,benchmark=True) as s:
    report.update(s.report)
    def step(n):
        before=s.call('run_status')['guest_frame'];clock=time.perf_counter()
        s.call('step',count=n)
        while not s.call('run_status')['paused']:time.sleep(.001)
        seconds=time.perf_counter()-clock
        after=s.call('run_status')['guest_frame'];assert after-before==n,(before,after,n)
        return dict(frames=n,seconds=seconds,fps=n/seconds)
    s.call('pause');s.call('set_input',buttons='-')
    for width in [256,512]:
        s.call('load_state',path=str(a.state));s.call('oracle_world',reset=1,width=width)
        s.call('oracle_cheats',invulnerable=1,weak_enemies=1)
        step(90)
        for trial in range(3):
            sample=step(180);sample.update(width=width,trial=trial,
                state_hash=s.call('state_hash')['hash'],world_hash=s.call('oracle_world_hash')['hash'])
            report['samples'].append(sample)
        s.call('screenshot',path=str(s.out/f'width-{width}.png'),recompose=1)
    report['world']=s.call('oracle_world')
    assert not report['world']['failures'] and not report['world']['neighbor_fallbacks'],report['world']
    (s.out/'measurements.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report),flush=True)
