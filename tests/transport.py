"""Drive both wire entry points and a disposable SSH shim. No network or real keys."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time


SHIM = r'''#!/usr/bin/env python3
import atexit, json, os, pathlib, subprocess, sys, time
mode = os.environ['MODE']
home = pathlib.Path(os.environ['MARROW_HOME'])
if sys.argv[1:] == ['-Q', 'kex']:
    print('curve25519-sha256')
    if mode == 'classical': sys.exit(0)
    print('sntrup761x25519-sha512@openssh.com', flush=True)
    if mode == 'exit': sys.exit(1)
    if mode == 'flood': print('x' * 65536)
    if mode == 'stall': time.sleep(15)
    sys.exit(0)
with (home / 'calls').open('a') as f: print(json.dumps(sys.argv[1:]), file=f)
if mode == 'reject': sys.exit(255)
if mode == 'hang':
    os.close(1)
    time.sleep(20)
body = sys.stdin.buffer.read()
req = json.loads(body)
if mode == 'error':
    sys.stderr.buffer.write(b'private-fixture' * 65536)
    sys.exit(1)
remote = dict(os.environ, MARROW_HOME=str(home / 'remote'))
if mode.startswith('fleet-'):
    alias = sys.argv[-2]
    remote['MARROW_HOME'] = str(home / alias)
    def trace(event):
        with (home / 'events').open('a') as f: print(event, alias, file=f)
    if mode == 'fleet-down': sys.exit(255)
    if mode == 'fleet-mixed' and req.get('op') == 'probe':
        trace('begin')
        atexit.register(trace, 'end')
        time.sleep(0.35 if alias == 'n04' else 0.08)
        if alias == 'n00': sys.exit(255)
        mode = {'n01': 'utf8', 'n02': 'hit'}.get(alias, mode)
    if req.get('op') == 'start': trace('start')
p = subprocess.run([os.environ['BIN'], sys.argv[-1].split()[-1]], input=body, env=remote, stdout=subprocess.PIPE)
if p.returncode or 'op' not in req:
    sys.stdout.buffer.write(p.stdout)
    sys.exit(p.returncode)
reply = json.loads(p.stdout)
if mode == 'version': del reply['version']
if mode == 'mixed': reply['data'] = 'private-fixture'
if mode == 'host': reply['offer']['host'] = 'private-fixture\x1b'
if mode == 'hit': reply['offer']['hits'] = ['a' * 64]
if mode == 'cap': reply['offer']['capabilities'].append('tool:../bad')
if mode == 'executable': del reply['offer']['executable']
if mode == 'storage': reply['offer']['storage']['remaining_bytes'] += 1
if mode == 'no-storage': del reply['offer']['storage']
if mode == 'mixed-issue': reply['issue'] = 'invalid_identity'
if mode == 'storage-version': reply['offer']['storage']['version'] = 2
if mode == 'issue': reply['observation']['issues'] = ['private-fixture']
if mode == 'foreign': reply['observation']['issues'] = ['missing_input:private-fixture']
if mode == 'contradict': reply['observation']['issues'] = ['identity_mismatch']
if mode == 'lost' and req['op'] == 'start': reply['offer'] = {'bad': 1}
out = json.dumps(reply).encode()
if mode == 'utf8': out = out.replace(b'"host": "', b'"host": "\xff')
if mode in ('exact', 'over'): out = out.ljust(65536 + (mode == 'over'))
sys.stdout.buffer.write(out)
'''


def check(binary, home):
    shim = home / 'ssh'
    shim.write_text(SHIM)
    shim.chmod(0o700)
    env = dict(os.environ, MARROW_HOME=str(home), PATH=str(home) + os.pathsep + os.environ['PATH'], BIN=str(binary))

    def cli(*args, mode='normal', code=0, body=None):
        p = subprocess.run([binary, *args], capture_output=True, input=body, env=dict(env, MODE=mode), timeout=14)
        assert p.returncode == code, (args, mode, p.returncode, p.stderr[:200])
        assert b'private-fixture' not in p.stderr + p.stdout
        return p.stdout.strip()

    req = b'{"version":1,"args":["history"]}'
    assert b'ATTEMPT' in cli('__request', body=req.ljust(65536))
    for body in (req.ljust(65537), req[:-1], req + b'\xff', b'{"version":2,"args":["status","../1-1"]}'):
        cli('__request', body=body, code=1)
    probe = dict(version=3, op='probe')
    for extra in (dict(op='hidden'), dict(args=['sh', 'extra']), dict(args=['\x00']), dict(requirements=['x\n']),
                  dict(limit=1), dict(version=1, op='store'), dict(dispatch='a' * 48)):
        cli('__fleet', body=json.dumps(dict(probe, **extra)).encode(), code=1)
    assert not (home / 'node-id-v1').exists()
    print('INPUT exact 64 KiB, oversize, incomplete, malformed and mixed requests before identity creation')

    calls = home / 'calls'
    for mode in ('classical', 'exit', 'flood', 'stall'):
        start = time.monotonic()
        cli('on', 'ssh:lab', 'history', mode=mode, code=1)
        if mode == 'stall': assert 4.5 <= time.monotonic() - start < 10
        assert not calls.exists()
    cli('on', 'ssh:lab', 'history', mode='reject', code=255)
    args, = map(json.loads, calls.read_text().splitlines())
    assert args[-3:] == ['--', 'lab', 'marrow __request']
    assert [x for x in args if 'KexAlgorithms' in x] == ['-oKexAlgorithms=sntrup761x25519-sha512@openssh.com']
    for option in ('StrictHostKeyChecking=yes', 'ControlPath=none', 'ForwardAgent=no', 'ForwardX11=no',
                   'BatchMode=yes', 'VerifyHostKeyDNS=no', 'UpdateHostKeys=no', 'PermitLocalCommand=no', 'ClearAllForwardings=yes'):
        assert '-o' + option in args
    print('SSH failed, oversized, stalled and classical-only queries blocked; no fallback after rejection')

    join = ('join', 'lab', 'ssh:lab')
    for mode in ('error', 'version', 'mixed', 'host', 'hit', 'cap', 'executable', 'storage', 'storage-version',
                 'utf8', 'over', 'hang'):
        start = time.monotonic()
        cli(*join, mode=mode, code=1)
        if mode == 'hang': assert 9.5 <= time.monotonic() - start < 14
        assert not (home / 'fleet.json').exists()
    cli(*join, mode='exact')
    print('PROBE reply boundary, closed-pipe stall, invalid metadata and UTF-8, noisy stderr never enrolled')

    for mode in ('version', 'mixed-issue', 'no-storage', 'cap', 'storage', 'utf8', 'over', 'reject', 'hang'):
        start = time.monotonic()
        row, = json.loads(cli('health', '--json', mode=mode, code=2))['nodes']
        if mode == 'hang': assert 9.5 <= time.monotonic() - start < 14
        state = 'offline' if mode in ('hang', 'reject') else 'unhealthy'
        assert row['current']['state'] == state and row['current']['slots'] is None and row['last'] is None
    assert not (home / 'inventory.json').exists()
    print('HEALTH unusable exchanges withheld load; stalled and rejected transports offline')

    command = ('schedule', '--key', 'lost', '--', 'true', 'private-fixture')
    cli(*command, mode='lost', code=1)
    task = cli('lookup', 'lost').decode()
    path = home / 'placements' / (task + '.json')
    assert not json.loads(path.read_bytes())['acknowledged']
    assert cli(*command) == task.encode()
    cli('attach', task)
    for mode in ('issue', 'foreign', 'contradict'):
        assert b'invalid_exchange' in cli('doctor', task, '--json', mode=mode)
    cli('reconcile', task)
    assert json.loads(path.read_bytes())['acknowledged']
    for saved in home.rglob('*.json'):
        assert b'private-fixture' not in saved.read_bytes()
    before = calls.read_bytes()
    entry = json.loads(path.read_bytes())
    entry['plan']['selected']['identity'] = ''
    path.write_text(json.dumps(entry))
    for verb in ('inspect', 'logs', 'cancel', 'status', 'attach', 'reconcile'):
        cli(verb, task, code=1)
    assert b'invalid_receipt' in cli('doctor', task, '--json')
    assert calls.read_bytes() == before
    print('PIN malformed acknowledgement unconfirmed, unknown issue withheld, missing identity never routed')

    # A slow winner and independent failures in a roster larger than the probe limit.
    fleet = home / 'inventory'
    env['MARROW_HOME'] = str(fleet)
    assert json.loads(cli('nodes', '--json'))['nodes'] == []
    assert json.loads(cli('plan', '--', 'true', code=1))['selected'] is None
    aliases = [f'n{i:02}' for i in range(12)]
    for alias in aliases:
        cli('join', alias, 'ssh:' + alias, mode='fleet-good')
    cli('drain', 'n03')
    task = cli('schedule', '--', 'true', mode='fleet-mixed').decode()
    cli('attach', task, mode='fleet-good')
    events = (fleet / 'events').read_text().splitlines()
    assert events.pop() == 'start n04', events
    active, seen, peak = set(), set(), 0
    for line in events:
        event, alias = line.split()
        if event == 'begin':
            assert alias not in seen
            seen.add(alias)
            active.add(alias)
            peak = max(peak, len(active))
        else:
            assert event == 'end'
            active.remove(alias)
    assert not active and seen == set(aliases) and 2 <= peak <= 8, events
    plan = json.loads(cli('explain', task))['plan']
    assert plan['selected']['alias'] == 'n04'
    assert plan['candidates'] == json.loads((fleet / 'inventory.json').read_bytes())['nodes']
    assert [row['member']['alias'] for row in plan['candidates']] == aliases
    assert [row['reason'] for row in plan['candidates']] == ['unavailable'] * 3 + ['drained'] + ['eligible'] * 8
    down = json.loads(cli('schedule', '--', 'true', mode='fleet-down', code=1))
    assert down['selected'] is None and [row['reason'] for row in down['candidates']] == ['unavailable'] * 12
    assert len(cli('placements').splitlines()) == 1
    print(f'INVENTORY empty, 12 probes (peak {peak}), ordered evidence, one start, no stale fallback')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', nargs='?', default='./marrow', type=Path)
    with tempfile.TemporaryDirectory() as tmp:
        check(parser.parse_args().binary.resolve(), Path(tmp))
