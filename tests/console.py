"""Exercise the real console on a 66 × 14 pseudo-terminal and a private history."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time


def controlling_tty():
    os.setsid()
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


def drill(binary, home):
    env = dict(os.environ, MARROW_HOME=str(home))
    for args in [('join', 'here', 'local', '--slots', '1'), ('capacity', '2'), ('nodes',), ('drain', 'here')]:
        subprocess.check_output([binary, *args], env=env, timeout=10)
    for i, events in enumerate([['Start', 'Fail'], []], 1):
        directory = home / f'{i}-1'
        directory.mkdir()
        record = dict(version=3, program='true', events=events, code=125 if events else None,
                      issue='log_limit' if events else '')
        (directory / 'attempt.json').write_text(json.dumps(record))
        (directory / 'output').write_bytes(b'hello\x1b]2;control\x07')

    def snapshot():
        return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None) for p in home.rglob('*')}

    def step(key, *expected):
        if key:
            os.write(master, key)
        data = b''
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and select.select([master], [], [], 2)[0]:
            chunk = os.read(master, 65536)
            assert chunk and b'\x1b]' not in chunk
            data += chunk
            if all(part in data for part in expected):
                return
        raise AssertionError((key, expected))

    before = snapshot()
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 14, 66, 0, 0))
    proc = subprocess.Popen([binary, 'console'], env=env, stdin=slave, stdout=slave, stderr=slave, preexec_fn=controlling_tty)
    os.close(slave)
    try:
        step(b'', b'Not claimed yet', b'f fleet', b'hello ]2;control ')
        step(b'c', b'Cancel 2-1?')
        step(b'f', b'FLEET', b'drained', b'ready', b'0/1', b'worker 2', b'controller 1', b'Budget: 1024')
        step(b'd', b'read only')
        step(b'f', b'LOCAL')
        step(b'y', b'LOCAL')
        step(b'j', b'Log stopped at 8 MiB')
        step(b'f', b'FLEET')
        step(b'f', b'Log stopped at 8 MiB')
        step(b'\x1b[A', b'Not claimed yet')
        assert before == snapshot()
        (home / '1-1' / 'attempt.json').write_text('{')
        before = snapshot()
        step(b'', b'Cannot read attempts')
        step(b'f', b'FLEET')
        step(b'q', b'\x1b[?1049l')  # drain the terminal restore before waiting
        assert proc.wait(timeout=3) == 0
    finally:
        os.close(master)
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=3)
    assert before == snapshot()
    print('Console: selection, pressure, read-only fleet, confirmation reset and terminal restore passed.')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O; assertions are required.')
    with tempfile.TemporaryDirectory() as tmp:
        drill(sys.argv[1] if len(sys.argv) > 1 else './marrow', Path(tmp))
