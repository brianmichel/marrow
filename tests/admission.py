"""Exercise real worker admission and stale requests in one disposable two-CPU-or-larger home."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def check(binary, home):
    def cli(*args, request=None, code=0):
        p = subprocess.run([binary, *args], env=dict(os.environ, MARROW_HOME=str(home)),
                           input=json.dumps(request).encode() if request else None,
                           capture_output=True, timeout=15)
        assert p.returncode == code, (args, p)
        return p.stdout.decode().strip()

    def node():
        return json.loads(cli('nodes', '--json'))['nodes'][0]

    def stop(task):
        cli('cancel', task)
        cli('attach', task, code=130)

    assert cli('capacity') == 'auto'
    cli('capacity', '1048576')
    cli('join', 'here', 'local', '--slots', '1')
    assert node()['slots'] == 1
    cli('leave', 'here')
    cli('join', 'here', 'local')
    row = node()
    assert row['slots'] == row['offer']['cpus'] >= 2, row
    assert cli('capacity', '2') == '2'
    for invalid in ('0', '-1', '1.5', '1048577', '18446744073709551616'):
        cli('capacity', invalid, code=1)
    cli('__request', request=dict(version=1, args=['capacity', 'auto']), code=1)
    assert cli('capacity') == '2'

    # Exercise both halves of a large listing through real probes and starts.
    records = []
    for i in range(257):
        directory = home / f'2-{1000+i}'
        directory.mkdir()
        path = directory / 'attempt.json'
        path.write_text(json.dumps(dict(version=i % 3 + 1, program='true', events=['Start', 'Succeed'], code=0)))
        records.append(path)
    for path in (records[0], records[-1]):
        path.write_text(json.dumps(dict(version=3, program='true', events=[], code=None)))
        (path.parent / 'output').write_bytes(b'log')
    busy = node()
    assert busy['reason'] == 'full' and busy['offer']['active'] == 2
    assert busy['offer']['storage'] == json.loads(cli('storage'))
    assert busy['offer']['storage']['reserved_bytes'] == 2 * (8 * 1024**2 - 3)
    good = records[2].read_bytes()
    for path in (records[0], records[-1]):
        path.write_bytes(b'{')
    request = dict(version=3, op='start', id='1-9', identity=row['offer']['identity'], dispatch='a' * 48, args=['true'])
    for path in (records[0], records[-1]):
        assert node()['reason'] == 'unavailable'
        denied = subprocess.run([binary, '__fleet'], env=dict(os.environ, MARROW_HOME=str(home)),
                                input=json.dumps(request).encode(), capture_output=True, timeout=15)
        assert denied.returncode == 1 and os.fsencode(path) in denied.stderr and not (home / '1-9').exists(), denied
        path.write_bytes(good)
    assert node()['offer']['active'] == 0
    print('HISTORY two pending records counted; ordered errors in either half blocked offers and starts')

    with (home / 'admission.lock').open('r') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        start_time = time.monotonic()
        down = json.loads(cli('schedule', '--key', 'stalled', '--', 'true', code=1))
        assert 9.5 <= time.monotonic() - start_time < 14
        assert down['selected'] is None and down['candidates'][0]['reason'] == 'unavailable'
        cli('lookup', 'stalled', code=1)
        fcntl.flock(lock, fcntl.LOCK_SH)
        # A probe can finish but its start must wait. Grow a retained workspace
        # after the key is visible; admission must not trust the previous scan.
        work = records[-1].parent / 'work'
        work.mkdir()
        args = ['schedule', '--key', 'pressure', '--', 'true']
        with subprocess.Popen([binary, *args], env=dict(os.environ, MARROW_HOME=str(home)),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as pending:
            try:
                for _ in range(500):
                    if list((home / 'submissions').glob('*.json')):
                        break
                    time.sleep(.01)
                task = cli('lookup', 'pressure')
                assert pending.poll() is None and not (home / task).exists()
                with (work / 'pad').open('xb') as pad:
                    pad.truncate(1024**3)
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)
            out, err = pending.communicate(timeout=15)
            assert pending.returncode == 1 and not out and b'unconfirmed' in err, (out, err)
        assert not (home / task).exists() and not json.loads(cli('explain', task))['acknowledged']
        (work / 'pad').unlink()
        assert cli(*args) == task and not (home / task).exists()
    print('LOCAL stalled probe timed out; pressure after binding blocked start, replay did not launch')

    first = cli('schedule', '--', 'sleep', '45')
    original = cli('explain', first)
    stale = json.loads(cli('plan', '--', 'true'))['candidates'][0]
    assert stale['reason'] == 'eligible' and stale['slots'] == stale['offer']['ceiling'] == 2
    assert stale['offer']['active'] == 1
    cli('capacity', '1')
    start = dict(op='start', identity=stale['offer']['identity'], args=['true'])
    for version in (1, 2, 3):
        start.update(version=version, id=f'1-{version}')
        if version != 1:
            start.update(dispatch='a' * 48, limit=1048576)
        cli('__fleet', request=start, code=1)
        assert not (home / start['id']).exists()
    assert cli('explain', first) == original
    assert json.loads(cli('schedule', '--', 'true', code=1))['selected'] is None
    print('STALE lowering after probe blocked managed starts v1–3 without changing the original receipt')

    cli('capacity', '2')
    second = cli('schedule', '--', 'sleep', '45')
    cli('capacity', '1')
    assert node()['offer']['active'] == 2
    manual = cli('run', '--', 'sleep', '45')
    assert node()['offer']['active'] == 3
    stop(first)
    stop(second)
    row = node()
    assert row['reason'] == 'full' and row['slots'] == row['offer']['active'] == 1
    stop(manual)
    assert node()['reason'] == 'eligible'
    cli('capacity', 'auto')
    assert cli('capacity') == 'auto' and node()['slots'] == row['offer']['cpus']
    print('LOWER accepted work preserved; explicit run bypassed but counted; terminal attempts freed slots')

    policy = home / 'capacity.json'
    for bad in ('{', '{"version":1}', '{"version":2,"ceiling":0}', '{"version":1,"ceiling":1048577}'):
        policy.write_text(bad)
        cli('capacity', code=1)
        cli('capacity', 'auto', code=1)
        assert policy.read_text() == bad and node()['reason'] == 'unavailable'
        cli('__fleet', request=start, code=1)
        assert not (home / start['id']).exists()
    assert json.loads(cli('inspect', first))['code'] == 130
    print('POLICY corrupt, incomplete, unknown and out-of-range records blocked edits, offers and starts')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O')
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1] if len(sys.argv) > 1 else './marrow').resolve(), Path(tmp))
