"""Muted TCP qualification of the current seamless-world build."""
import argparse
import json
from pathlib import Path
from oracle_qa import Session

ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--game',type=Path,required=True)
ap.add_argument('--exe',type=Path,required=True)
ap.add_argument('--out',type=Path,required=True)
ap.add_argument('--state',type=Path)
args=ap.parse_args()
with Session(args.game,args.exe,args.out,strict=False) as s:
    if args.state:
        s.call('load_state',path=str(args.state))
    else:
        s.advance(1500)
        for i in range(3):s.press('S',2,60)
        s.press('A',2,60);s.press('A',2,60)
        s.press('S',2,100);s.press('A',2,100)
        for i in range(10):s.press('S',2,90);s.press('A',2,90)
    print(s.call('oracle_state'),flush=True)
    print(s.call('oracle_world'),flush=True)
    s.shot('starting')
    # Use native loader for an ordinary field; source global prerequisites only
    # bypass the opening rescue/cutscene. No room result flags are set.
    s.dismiss_dialogue()
    intro=s.peek('wGlobalFlags',5)
    s.poke(s.address('wGlobalFlags')+1,intro[1]|4)
    s.poke(s.address('wGlobalFlags')+4,intro[4]|2)
    s.call('oracle_cheats',invulnerable=1)
    s.call('oracle_teleport',group=0,room=0x88,x=80,y=72)
    s.advance(200)
    print(s.call('oracle_state'),flush=True)
    print(s.call('oracle_world',width=256),flush=True)
    s.advance(20);s.shot('field-256')
    s.call('save_state',path=str(s.out/'field.state'))
    s.press('R',160,20)
    s.shot('right')
    print(s.call('oracle_state'),flush=True)
    print(s.call('oracle_world'),flush=True)
    s.press('S',2,50);s.shot('pause')
    paused=s.call('oracle_world')
    s.advance(30)
    print({'pause_before':paused,'pause_after':s.call('oracle_world')},flush=True)
    s.press('S',2,50);s.shot('resume')
    s.call('load_state',path=str(s.out/'field.state'))
    s.advance(20);s.shot('restored')
    print(s.call('oracle_world'),flush=True)
