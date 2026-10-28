"""Oracle game QA through the normal, free-running TCP debug surface.

Uses symbol-derived addresses, isolated saves and muted output. Teleporting
requests the game's real warp loader; it does not write boss completion flags.
"""
from pathlib import Path
import hashlib
import json
import os
import socket
import subprocess
import time


class Session:
    def __init__(self, game, exe, out, reference=None, strict=True, headless=True, world=True, benchmark=False):
        self.game, self.exe, self.out = Path(game).resolve(), Path(exe).resolve(), Path(out).resolve()
        self.strict = strict
        self.headless, self.world, self.benchmark = headless, world, benchmark
        self.reference = Path(reference or self.game / 'reference/disassembly.json')
        self.info = json.loads(self.reference.read_text())
        self.symbols = {k: v['addr'] for k, v in self.info['labels'].items()}
        self.symbols.update(self.info['definitions'])
        # The disassembly defines these aliases relative to its thread buffer.
        self.symbols.update(wGameState=self.symbols['wThreadStateBuffer'] + 14,
                            wCutsceneIndex=self.symbols['wThreadStateBuffer'] + 15)
        self.transcript, self.ident = [], 0
        self.report = dict(rom_sha256=self.info['rom_sha256'], exe_sha256=hashlib.sha256(self.exe.read_bytes()).hexdigest())

    def __enter__(self):
        self.out.mkdir(parents=True, exist_ok=False)
        roms = list((self.game / 'roms').glob('*.gbc'))
        if len(roms) != 1:
            raise ValueError('Expected one input ROM')
        self.rom = roms[0]
        if hashlib.sha256(self.rom.read_bytes()).hexdigest() != self.info['rom_sha256']:
            raise ValueError('Imported symbols belong to another ROM')
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        env = {k: v for k, v in os.environ.items() if not k.startswith(('GBRECOMP_', 'ORACLE_'))}
        env.update(GBRECOMP_STATE_DIR=str(self.out), GBRECOMP_ROM_PATH=str(self.rom),
                   GBRECOMP_ASSET_DIR=str(self.exe.parent), GBRECOMP_HEADLESS=str(int(self.headless)),
                   GBRECOMP_WINDOW_HIDDEN='1', ORACLE_WORLD=str(int(self.world)),
                   GBRECOMP_NO_LAUNCHER='1', GBRECOMP_DEBUG_PORT=str(port),
                   GBRECOMP_STRICT_STATIC=str(int(self.strict)),
                   SDL_AUDIODRIVER='dummy')
        # Discovery runs remain accurately counted. A caller can require strict
        # execution by setting .strict before entering the session.
        if os.name == 'nt':
            env['PATH'] = 'C:/msys64/mingw64/bin;' + env['PATH']
        self.log = (self.out / 'process.log').open('wb')
        bios = self.game.parent / 'gb-recompiled/boot_roms/cgb_boot.bin'
        argv=[str(self.exe), '--boot-rom', str(bios), '--limit-frames', '1000000', '--report-interpreter-hotspots']
        if self.benchmark:argv.append('--benchmark')
        self.process = subprocess.Popen(argv, cwd=self.out, env=env,
                                        stdout=self.log, stderr=subprocess.STDOUT,
                                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        try:
            deadline = time.monotonic() + 45
            while True:
                try:
                    self.sock = socket.create_connection(('127.0.0.1', port), timeout=1)
                    break
                except OSError:
                    if self.process.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError('Game did not start; see process.log')
                    time.sleep(.05)
            self.sock.settimeout(20)
            self.stream = self.sock.makefile('rwb')
            self.report['capabilities'] = self.call('capabilities')
            return self
        except BaseException:
            if self.process.poll() is None:
                self.process.terminate()
                self.process.wait(timeout=15)
            self.log.close()
            raise

    def __exit__(self, kind, value, trace):
        try:
            if self.process.poll() is None:
                self.report['misses'] = self.call('misses')
                self.call('quit')
                self.process.wait(timeout=15)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            self.report['shutdown_error'] = str(error)
        finally:
            if self.process.poll() is None:
                self.process.terminate()
                self.process.wait(timeout=15)
            try:
                self.stream.close()
            except OSError:
                pass
            self.sock.close()
            self.log.close()
            self.report.update(exit_code=self.process.returncode, error=str(value) if value else None)
            (self.out / 'result.json').write_text(json.dumps(self.report, indent=2))
            (self.out / 'tcp.json').write_text(json.dumps(self.transcript, indent=2))

    def call(self, cmd, **args):
        return self.batch([dict(cmd=cmd,**args)])[0]

    def batch(self, commands):
        requests=[]
        for command in commands:
            self.ident += 1
            requests.append(dict(command,id=self.ident))
        pending={request['id']:request for request in requests}
        responses={}
        self.stream.write((''.join(json.dumps(request)+'\n' for request in requests)).encode())
        self.stream.flush()
        while pending:
            line = self.stream.readline()
            if not line:
                raise RuntimeError('Debug server disconnected')
            reply = json.loads(line)
            ident=reply.get('id')
            if ident in pending:
                self.transcript.append(dict(request=pending.pop(ident), response=reply))
                responses[ident]=reply
        ordered=[responses[request['id']] for request in requests]
        for reply in ordered:
            if not reply.get('ok'):raise RuntimeError(reply)
        return ordered

    def advance(self, frames):
        target = self.call('run_status')['guest_frame'] + frames
        deadline = time.monotonic() + max(20, frames / 20)
        while time.monotonic() < deadline:
            result = self.call('run_status')
            if result['guest_frame'] >= target:
                return result
            time.sleep(.025)
        raise TimeoutError(f'Game did not reach frame {target}')

    def address(self, name):
        return self.symbols[name] if isinstance(name, str) else name

    def poke(self, name, value):
        address=self.address(name)
        request=dict(cmd='write_ram',addr=f'{address:04x}',hex=bytes(value if isinstance(value, (list, bytes)) else [value]).hex())
        if 0xd000<=address<0xe000:
            # Symbols refer to physical WRAM bank 1, while write_ram uses the
            # guest's live SVBK mapping. Pause before temporarily selecting it
            # so no guest instruction can run with our temporary bank.
            paused=self.call('run_status')['paused']
            if not paused:self.call('pause')
            bank=self.peek(0xff70)[0]
            try:
                reply=self.batch([dict(cmd='write_ram',addr='ff70',hex='01'),request,
                                 dict(cmd='write_ram',addr='ff70',hex=f'{bank:02x}')])[1]
            finally:
                if not paused:self.call('continue')
            return reply
        return self.batch([request])[0]

    def peek(self, name, size=1):
        r = self.call('peek', addr=f'{self.address(name):04x}', len=size, wram_bank=1)
        return bytes.fromhex(r['hex'])

    def state(self):
        names = ['wGameState', 'wCutsceneIndex', 'wActiveGroup', 'wActiveRoom', 'wRoomStateModifier',
                 'wScrollMode', 'wScreenTransitionState', 'wOpenedMenuType', 'wMenuLoadState', 'wMenuActiveState',
                 'wTextIsActive', 'w1Link.state', 'w1Link.xh', 'w1Link.yh', 'wLinkHealth']
        return {name: self.peek(name)[0] for name in names}

    def press(self, buttons, frames=2, settle=10):
        self.call('press', buttons=buttons, frames=frames)
        self.advance(frames + settle)

    def shot(self, name):
        return self.call('screenshot', path=str(self.out / (name + '.png')))

    def dismiss_dialogue(self):
        for attempt in range(100):
            state=self.call('oracle_state')
            if not state['text']:
                return state
            self.press('A',2,8)
        raise RuntimeError('Dialogue did not close within the bounded input route')

    def wait_playable(self, frames=2400):
        for attempt in range(frames//20):
            state=self.dismiss_dialogue()
            disabled=self.peek('wDisabledObjects')[0]
            menu_disabled=self.peek('wMenuDisabled')[0]
            if not disabled and not menu_disabled and not state['text']:
                self.advance(30)
                return self.call('oracle_state')
            self.advance(20)
        raise RuntimeError('Encounter prelude did not return control to Link')

    def teleport(self, group, room, x=80, y=72):
        before = self.state()
        if before['wGameState'] != 2 or before['wOpenedMenuType'] or before['wTextIsActive']:
            raise RuntimeError(f'Teleport requires ordinary gameplay: {before}')
        self.poke('wWarpDestGroup', [0x80 | group, room, 0x84, (y & 0xf0) | (x >> 4), 1])
        self.advance(180)
        after = self.state()
        if after['wActiveGroup'] != group or after['wActiveRoom'] != room:
            raise RuntimeError(f'Warp failed: {after}')
        return after
