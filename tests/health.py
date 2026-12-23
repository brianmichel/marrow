"""Mixed fleet health demo. Only a transport shim, real CLI processes and temporary homes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


SHIM = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path
assert sys.argv[1:3] == ['exec', '-i'] and sys.argv[4:] == ['marrow', '__fleet']
alias = sys.argv[3]
tmp = Path(os.environ['FIXTURE'])
frame = sys.stdin.buffer.read()
req = json.loads(frame)
with (tmp / 'trace').open('a') as f:
    print(alias, req['op'], req['version'], bool(req['identity']), file=f)
if (tmp / 'mixed').exists():
    if alias == 'offline': sys.exit(1)
    if alias == 'malformed':
        print('private-diagnostic', file=sys.stderr)
        print(json.dumps(dict(version=1, issue='private-diagnostic')))
        sys.exit(0)
os.environ['MARROW_HOME'] = str(tmp / alias)
p = subprocess.run([os.environ['BINARY'], '__fleet'], input=frame)
sys.exit(p.returncode)
'''


def demo(binary, tmp):
    shim = tmp / 'container'
    shim.write_text(SHIM)
    shim.chmod(0o700)
    home = tmp / 'controller'
    trace = tmp / 'trace'
    env = dict(os.environ, BINARY=str(binary), FIXTURE=str(tmp), PATH=str(tmp) + os.pathsep + os.environ['PATH'])

    def cli(*args, code=0, where=home):
        p = subprocess.run([binary, *args], env=dict(env, MARROW_HOME=str(where)),
                           capture_output=True, text=True, timeout=20)
        assert p.returncode == code, (args, p)
        assert 'private-diagnostic' not in p.stdout + p.stderr
        return p.stdout.strip()

    def snapshot():
        return {p: (p.lstat().st_ino, p.lstat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in tmp.rglob('*') if p != trace}

    def health(code, inventory, ready):
        before = snapshot()
        start = time.time_ns() // 1000000
        text = cli('health', '--json', code=code)
        end = time.time_ns() // 1000000
        assert before == snapshot() and 'container:' not in text
        report = json.loads(text)
        assert report == dict(version=1, inventory=inventory, ready=ready, nodes=report['nodes']), report
        for row in report['nodes']:
            assert set(row) == {'alias', 'drained', 'current', 'last'}
            assert start <= row['current']['observed_ms'] <= end
        return {node['alias']: node for node in report['nodes']}

    assert not health(2, 'absent', 0) and not home.exists()
    cli('health', '--json', 'extra', code=1)
    assert not home.exists()
    cli('join', 'here', 'local', '--slots', '1')
    assert health(0, 'absent', 1)['here']['last'] is None
    task = cli('schedule', '--', 'true')
    cli('attach', task)
    cli('drain', 'here')
    assert health(2, 'ok', 0)['here']['current']['state'] == 'drained'
    cli('resume', 'here')
    pin = home / 'node-id-v1'
    identity = pin.read_text()
    pin.unlink()
    for args in [('inspect', task), ('join', 'again', 'local'), ('plan', '--', 'true'), ('schedule', '--', 'true')]:
        cli(*args, code=1)
    assert json.loads(cli('nodes', '--json'))['nodes'][0]['reason'] == 'unavailable' and not pin.exists()
    assert health(2, 'ok', 0)['here']['current']['issue'] == 'invalid_identity'
    pin.write_text(identity)
    assert health(0, 'ok', 1)['here']['last']['state'] == 'unavailable'
    print('PIN empty and drained fleet, missing ID never minted, saved failure not reused')

    cache = home / 'inventory.json'
    for malformed in ('{', '{"version":2,"observed_ms":1,"nodes":[]}',
                      '{"version":1,"observed_ms":9223372036854775807,"nodes":[]}'):
        cache.write_text(malformed)
        assert health(2, 'invalid', 1)['here']['last'] is None
    cache.unlink()
    os.mkfifo(cache)
    assert health(2, 'invalid', 1)['here']['last'] is None
    cache.unlink()
    aliases = ['drained', 'busy', 'offline', 'changed', 'missing', 'damaged', 'malformed', 'absent', 'lockless']
    for alias in aliases:
        cli('join', alias, 'container:' + alias, '--slots', '1')
    # Last saved plan required an absent program; basic health has no such requirement.
    cli('plan', '--', '/private-diagnostic-absent-program', code=1)
    saved = json.loads(cache.read_bytes())
    cli('drain', 'drained')
    cli('drain', 'offline')
    (tmp / 'changed/node-id-v1').write_text('a' * 48)
    (tmp / 'missing/node-id-v1').unlink()
    (tmp / 'damaged/capacity.json').write_text('{')
    (tmp / 'lockless/admission.lock').unlink()
    (tmp / 'absent').rename(tmp / 'retired')
    (tmp / 'mixed').touch()
    busy = tmp / 'busy'
    running = cli('run', '--', 'sleep', '45', where=busy)
    try:
        for _ in range(100):
            if 'running' in cli('status', running, where=busy):
                break
            time.sleep(.02)
        else:
            raise AssertionError('fixture did not start')
        trace.write_text('')
        rows = health(2, 'ok', 1)
        assert list(rows) == ['here', *aliases]
        assert sorted(trace.read_text().splitlines()) == sorted(f'{a} probe 5 True' for a in aliases)
        states = ['ready', 'drained', 'full', 'offline', 'replaced'] + ['unhealthy'] * 5
        issues = ['', '', '', 'transport_unavailable', 'identity_mismatch', 'invalid_identity',
                  'invalid_inventory', 'invalid_exchange', 'invalid_identity', 'invalid_inventory']
        for (alias, row), state, issue in zip(rows.items(), states, issues):
            assert row['drained'] == (alias in ('drained', 'offline'))
            assert row['last'] == dict(observed_ms=saved['observed_ms'], state='ready', active=0, slots=1, issue='')
            now = row['current']
            assert now == dict(observed_ms=now['observed_ms'], state=state, issue=issue,
                               active=None if issue else int(alias == 'busy'), slots=None if issue else 1), row
        text = cli('health', code=2)
        assert all(label in text for label in ['CURRENT', 'LAST SAVED', 'full 1/1', 'replaced', 'offline', 'unhealthy'])
        print(text)
    finally:
        cli('cancel', running, where=busy)
        cli('attach', running, code=130, where=busy)
    assert not (tmp / 'absent').exists() and not (tmp / 'missing/node-id-v1').exists()
    assert not (tmp / 'lockless/admission.lock').exists()
    cli('nodes')
    assert not (tmp / 'missing/node-id-v1').exists() and not (tmp / 'absent').exists()
    roster = home / 'fleet.json'
    valid = json.loads(roster.read_bytes())
    trace.write_text('')
    for bad in [dict(version=1), dict(members=[]), dict(version=1, members=valid['members'] * 2)]:
        roster.write_text(json.dumps(bad))
        assert not cli('health', '--json', code=1)
    roster.write_text(json.dumps(valid))
    (home / 'fleet.lock').unlink()
    assert not cli('health', '--json', code=1) and not (home / 'fleet.lock').exists()
    assert not trace.read_text()
    print('MIXED partial evidence without writes or retries; invalid roster or missing lock blocked all contact')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O')
    with tempfile.TemporaryDirectory() as tmp:
        demo(Path(sys.argv[1] if len(sys.argv) > 1 else './marrow').resolve(), Path(tmp))
