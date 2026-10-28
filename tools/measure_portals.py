"""Matched native door workloads, retaining every frame's host latency."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import time
from oracle_qa import Session

p=argparse.ArgumentParser(description=__doc__)
for name in ['game','exe','out','fixtures']:p.add_argument('--'+name,type=Path,required=True)
p.add_argument('--package',required=True)
a=p.parse_args()
ages='Ages' in str(a.game)
report=dict(package=a.package,host=platform.uname()._asdict(),cpus=os.cpu_count(),trials=[])
report['game_head']=subprocess.check_output(['git','-C',str(a.game),'rev-parse','HEAD'],text=True).strip()
patch=subprocess.check_output(['git','-C',str(a.game),'diff','HEAD'])
report['patch_sha256']=hashlib.sha256(patch).hexdigest()
with Session(a.game,a.exe,a.out,benchmark=True) as s:
    report.update(s.report)
    (s.out/'source.patch').write_bytes(patch)
    def step():
        clock=time.perf_counter()
        s.call('step',count=1)
        while not s.call('run_status')['paused']:time.sleep(.001)
        return (time.perf_counter()-clock)*1000
    for width in [256,512]:
        s.call('pause');s.call('load_state',path=str(a.fixtures/'0.state'))
        s.call('oracle_world',width=width);s.call('oracle_cheats',invulnerable=1)
        s.call('continue');s.advance(90);s.call('pause')
        outside=s.out/f'outside-{width}.state';s.call('save_state',path=str(outside))
        for trial in range(3):
            s.call('load_state',path=str(outside))
            s.call('oracle_position',x=136 if ages else 56,y=56 if ages else 40)
            s.call('press',buttons='U',frames=32)
            entry=[step() for _ in range(100)]
            entered=s.call('oracle_state');assert entered['group']>=2,entered
            s.call('continue');s.dismiss_dialogue();s.call('pause')
            s.call('press',buttons='D',frames=100)
            exit=[step() for _ in range(200)]
            exited=s.call('oracle_state');world=s.call('oracle_world')
            assert exited['group']==0 and exited['room']==(0x56 if ages else 0x88),exited
            row=dict(width=width,trial=trial,entry_ms=entry,exit_ms=exit,
                     entered=entered,exited=exited,world=world)
            report['trials'].append(row)
            (s.out/'portals.json').write_text(json.dumps(report,indent=2))
            print(json.dumps(dict(width=width,trial=trial,entry_max=max(entry),exit_max=max(exit),
                entry_total=sum(entry),exit_total=sum(exit))),flush=True)
            assert not world['failures'] and not world['neighbor_fallbacks'],world
