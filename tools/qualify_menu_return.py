"""Exercise real menu cancellation, save/continue, save/quit and file reload."""
import argparse
import json
from pathlib import Path
from oracle_qa import Session

p = argparse.ArgumentParser(description=__doc__)
for name in ['game', 'exe', 'out', 'state']:
    p.add_argument('--' + name, type=Path, required=True)
a = p.parse_args()
report = {}
with Session(a.game, a.exe, a.out, strict=True, benchmark=True) as s:
    s.call('pause')
    s.call('load_state', path=str(a.state))
    s.call('oracle_world', reset=1, width=256)
    s.call('continue')
    s.advance(16)

    def view(name):
        s.call('pause')
        s.call('screenshot', path=str(s.out / (name + '.png')), recompose=1)
        result = dict(state=s.state(), view=s.call('oracle_view'))
        report[name] = result
        s.call('continue')
        return result

    for buttons, menu, close in [('S', 1, 'S'), ('T', 2, 'B'), ('ST', 3, 'B')]:
        s.press(buttons, 8, 120)
        opened = view(f'cancel-menu-{menu}')
        assert opened['state']['wOpenedMenuType'] == menu, opened
        assert opened['view']['presentation'] == 'menu', opened
        s.press(close, 2, 120)
        resumed = view(f'cancel-resume-{menu}')
        assert not resumed['state']['wOpenedMenuType'], resumed
        assert resumed['view']['presentation'] in ['overworld', 'interior'], resumed

    s.press('ST', 8, 120)
    s.press('D', 2, 10)
    assert s.peek('wSaveQuitMenu.cursorIndex')[0] == 1
    s.press('A', 2, 180)
    continued = view('save-continue')
    assert continued['view']['presentation'] in ['overworld', 'interior'], continued
    assert not continued['state']['wOpenedMenuType'], continued

    s.press('ST', 8, 120)
    s.press('D', 2, 10)
    s.press('D', 2, 10)
    assert s.peek('wSaveQuitMenu.cursorIndex')[0] == 2
    s.press('A', 2, 300)
    quit = view('save-quit')
    assert quit['state']['wGameState'] != 2, quit
    assert quit['view']['presentation'] == 'native', quit
    # Navigate the original title/file menus; no success flags or SRAM edits.
    for attempt in range(10):
        if s.peek('wGameState')[0] == 2:
            break
        s.press('S' if attempt < 2 else 'A', 2, 180)
    s.dismiss_dialogue()
    s.advance(180)
    reloaded = view('file-reloaded')
    assert reloaded['state']['wGameState'] == 2, reloaded
    assert reloaded['view']['presentation'] in ['overworld', 'interior', 'dialog'], reloaded
    report['world'] = s.call('oracle_world')
    assert not report['world']['failures'] and not report['world']['neighbor_fallbacks']
    (s.out / 'menus.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)
