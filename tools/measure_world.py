"""Matched single-game throughput samples; presentation package is explicit."""
import argparse
import json
from pathlib import Path
import time
from oracle_qa import Session
ap=argparse.ArgumentParser(description=__doc__)
for name in ['game','exe','out','state']:ap.add_argument('--'+name,type=Path,required=True)
ap.add_argument('--package',required=True)
a=ap.parse_args()
report=dict(package=a.package,samples=[])
with Session(a.game,a.exe,a.out,strict=True,benchmark=True) as s:
    report.update(s.report)
    s.batch([dict(cmd='load_state',path=str(a.state)),dict(cmd='oracle_world',reset=1)])
    for width in [256,512]:
        s.call('oracle_world',width=width);s.advance(90)
        for trial in range(3):
            start=s.call('run_status')['guest_frame'];clock=time.perf_counter()
            s.advance(120)
            end=s.call('run_status')['guest_frame'];elapsed=time.perf_counter()-clock
            report['samples'].append(dict(width=width,trial=trial,frames=end-start,seconds=elapsed,fps=(end-start)/elapsed,world=s.call('oracle_world')))
        s.shot(f'width-{width}')
    (s.out/'measurements.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report),flush=True)
