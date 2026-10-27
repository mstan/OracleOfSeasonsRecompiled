"""Accelerated encounter probes; preserve failures and bypasses individually."""
import argparse
import json
from pathlib import Path
from oracle_qa import Session


def run(session, cases, state):
    results=[]
    session.report['encounters']=results
    session.call('savestate_load',path=str(state))
    global_intro=session.peek(session.address('wGlobalFlags')+1)[0]|4
    pregame_intro=session.peek(session.address('wGlobalFlags')+4)[0]|2
    for index,case in enumerate(cases):
        result=dict(case=case,passed=False,bypasses=['story intro','equipment and keys','weapon damage prerequisites'])
        results.append(result)
        print('START',index,case['name'],flush=True)
        try:
            setup=[dict(cmd='savestate_load',path=str(state)),dict(cmd='clear_input'),
                   dict(cmd='write_ram',addr=f'{session.address("wGlobalFlags")+1:04x}',val=f'{global_intro:02x}'),
                   dict(cmd='write_ram',addr=f'{session.address("wGlobalFlags")+4:04x}',val=f'{pregame_intro:02x}')]
            for name,value in [('wLinkMaxHealth',80),('wLinkHealth',80),('wSwordLevel',3),('wInventoryA',5),('wInventoryB',3),
                               ('wObtainedTreasureFlags',[0xff]*4),('wDungeonBossKeys',[0xff]*2),('wDungeonSmallKeys',[9]*16)]:
                setup.append(dict(cmd='write_ram',addr=f'{session.address(name):04x}',hex=bytes(value if isinstance(value,list) else [value]).hex()))
            setup.append(dict(cmd='oracle_cheats',invulnerable=1,weak_enemies=0))
            approaches=case['approaches'] or [None]
            for attempt,approach in enumerate(approaches):
                room=approach['room'] if approach else case['room']
                x,y=(approach['x'],approach['y']) if approach else (80,72)
                warp=dict(cmd='oracle_teleport',group=case['group'],room=room,x=x,y=y)
                if not attempt:session.batch(setup+[warp])
                else:
                    session.dismiss_dialogue()
                    session.call(**warp)
                session.advance(180)
                if approach:session.press(approach['button'],150,120)
                current=session.call('oracle_state')
                if current['group']==case['group'] and current['room']==case['room']:
                    break
            result['entry']=current
            if current['group']!=case['group'] or current['room']!=case['room']:
                raise RuntimeError('Prepared approach did not reach the intended room')
            result['actors_before']=session.call('oracle_actors')['enemies']
            session.advance(180)
            session.wait_playable()
            session.advance(120)
            result['actors_active']=session.call('oracle_actors')['enemies']
            result['active_image']=session.shot(f'{index:02d}-active')
            target=[e for e in result['actors_active'] if e['id']==case['enemy'] and e['state']>=8]
            if not target:
                raise RuntimeError('Encounter did not activate; do not count spawner placement as a pass')
            session.call('savestate_save',path=str(session.out/f'{index:02d}-active.state'))
            flags='wGroup4RoomFlags' if case['group']==4 else 'wGroup5RoomFlags' if case['group']==5 else None
            if flags:result['room_flag_before']=session.peek(session.address(flags)+case['room'])[0]
            # Let native attacks run before the QA lethal damage. No quest,
            # completion, reward or room-clear flag is written by this probe.
            session.advance(120)
            for phase in range(5):
                actors=session.call('oracle_actors')['enemies']
                for enemy in actors:
                    if phase==0 and enemy['id']==case['enemy'] and enemy['state']>=8 and enemy['health']:
                        try:session.call('oracle_damage',slot=enemy['slot'],amount=255)
                        except RuntimeError as error:
                            if 'enemy slot is empty' not in str(error):raise
                session.advance(phase*30+200)
                session.dismiss_dialogue()
            session.advance(180)
            result['aftermath']=session.call('oracle_state')
            result['actors_after']=session.call('oracle_actors')['enemies']
            result['after_image']=session.shot(f'{index:02d}-after')
            if flags:result['room_flag_after']=session.peek(session.address(flags)+case['room'])[0]
            result['defeat_flow']=not any(e['id']==case['enemy'] for e in result['actors_after']) and result['aftermath']['enemies']==0
            result['exit_verified']=False
            if result['defeat_flow'] and approach:
                button=approach['button']
                # Use the source-derived doorway's other side. Its actual
                # collision/warp code, rather than a teleport, performs exit.
                x,y={'R':(24,approach['y']),'L':(216,approach['y']),'U':(approach['x'],152),'D':(approach['x'],24)}[button]
                session.call('oracle_position',x=x,y=y)
                session.press({'R':'L','L':'R','U':'D','D':'U'}[button],160,90)
                result['exit']=session.call('oracle_state')
                result['exit_verified']=result['exit']['room']==approach['room'] and result['exit']['group']==case['group']
                session.shot(f'{index:02d}-exit')
            result['passed']=result['defeat_flow'] and result['exit_verified']
        except (RuntimeError,TimeoutError) as error:
            result['error']=str(error)
            session.shot(f'{index:02d}-incomplete')
        (session.out/'encounters.json').write_text(json.dumps(results,indent=2))
        print('RESULT',index,case['name'],result.get('defeat_flow'),result.get('exit_verified'),result.get('error'),flush=True)
    return results


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for field in ['game','exe','out','catalog','state']:parser.add_argument('--'+field,type=Path,required=True)
    parser.add_argument('--first',type=int,default=0)
    parser.add_argument('--count',type=int)
    args=parser.parse_args()
    cases=json.loads(args.catalog.read_text())[args.first:]
    if args.count is not None:cases=cases[:args.count]
    with Session(args.game,args.exe,args.out,strict=False) as session:
        session.advance(450)
        run(session,cases,args.state)
