"""Check independent CLI retries and drop real worker responses at the transport boundary."""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import tempfile

BIN = Path(__file__).resolve().parents[1] / 'marrow'


def check(home):
    env = dict(os.environ, MARROW_HOME=str(home))

    def cli(*args, ok=True):
        p = subprocess.run([BIN, *args], env=env, capture_output=True, timeout=20)
        if (p.returncode == 0) != ok:
            raise AssertionError((args[:2], p.returncode, p.stdout, p.stderr))
        return p.stdout.decode().strip()

    def receipt(task):
        return json.loads(cli('explain', task))

    cli('join', 'here', 'local')
    source = home / 'input.txt'
    source.write_text('original')
    launches = home / 'launches'
    key = 'opaque-client-91'
    command = ['schedule', '--key', key, '--input', source, '--', 'sh', '-c',
               'echo once >> "$1"; cat input.txt', 'sh', launches, 'private-argument']
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        ids = list(pool.map(lambda _: cli(*command), range(6)))
    task = cli('lookup', key)
    assert ids == [task] * 6 and cli('attach', task) == 'original'
    assert launches.read_text() == 'once\n'
    cli('drain', 'here')
    assert cli(*command) == task
    cli(*command[:-1], 'another-argument', ok=False)
    cli('schedule', '--key', key, '--policy', 'spread', *command[3:], ok=False)
    source.write_text('different')
    cli(*command, ok=False)
    source.unlink()
    assert cli('lookup', key) == task
    cli('lookup', '../bad', ok=False)
    cli('plan', '--key', 'bad', '--', 'true', ok=False)
    cli('schedule', '--key', 'x', '--key', 'y', '--', 'true', ok=False)
    assert len(cli('placements').splitlines()) == 1
    for path in [*home.glob('placements/*'), *home.glob('submissions/*')]:
        assert key not in path.name and key not in path.read_text() and 'private-argument' not in path.read_text()
    print('KEY six concurrent clients, one launch; conflict rejected; offline lookup without original inputs')

    # Replace only the transport. Both ends still run the real binary, with separate private homes.
    transport = home / 'container'
    transport.write_text('''#!/usr/bin/env python3
import json, os, subprocess, sys
body = sys.stdin.buffer.read()
request = json.loads(body)
if request.get('op') == 'probe':
    assert request['version'] == (5 if request.get('identity') else 3)
if request.get('op') == 'start':
    assert request['version'] == 3
mode = os.environ.get('DROP') if request.get('op') == 'start' or request.get('args', [])[:1] == ['cancel'] else None
if mode in ('before', 'claimed'): sys.exit(1)
if mode == 'mismatch':
    request['dispatch'] = '0' * 48
    body = json.dumps(request).encode()
remote = dict(os.environ, MARROW_HOME=os.environ['MARROW_HOME'] + '/remote')
p = subprocess.run([os.environ['MARROW_BIN'], sys.argv[-1]], input=body, env=remote, stdout=subprocess.PIPE)
if mode: sys.exit(1)
sys.stdout.buffer.write(p.stdout)
sys.exit(p.returncode)
''')
    transport.chmod(0o700)
    env.update(PATH=str(home) + os.pathsep + env['PATH'], MARROW_BIN=str(BIN))
    cli('join', 'remote', 'container:test')
    for mode in ['before', 'after', 'mismatch', 'claimed']:
        env['DROP'] = mode
        request = ['schedule', '--key', mode, '--', 'sh', '-c', 'echo once >> "$1"', 'sh', launches]
        cli(*request, ok=False)
        task = cli('lookup', mode)
        assert not receipt(task)['acknowledged']
        del env['DROP']
        assert cli(*request) == task
        if mode == 'after':
            cli('attach', task)
        if mode == 'mismatch':
            cli('on', 'container:test', 'attach', task)
            for verb in ['attach', 'inspect', 'cancel', 'logs', 'status']:
                cli(verb, task, ok=False)
        scan = json.loads(cli('doctor', '--json'))['reports']
        assert next(r for r in scan if r['id'] == task)['observation']['issues'] == ['remote_not_checked']
        report, = json.loads(cli('doctor', task, '--json'))['reports']
        assert not report['acknowledged'] and not receipt(task)['acknowledged']
        assert report['observation']['issues'] == {'before': ['orphaned_receipt'], 'claimed': ['orphaned_receipt'], 'after': [],
                                                    'mismatch': ['unverified_dispatch']}[mode]
        cli('reconcile', task, ok=mode == 'after')
        assert receipt(task)['acknowledged'] == (mode == 'after')
        if mode == 'after':
            cli('reconcile', task)
        if mode in ('before', 'claimed'):
            # Model a later reservation stranded before spawn or during Start staging.
            original = receipt(task)
            directory = home / 'remote' / task
            directory.mkdir()
            (directory / 'attempt.json').write_text('{"version":3,"program":"sh","events":[],"code":null,"name":null,"elapsed_ms":null,"issue":""}')
            (directory / 'output').touch()
            (directory / 'workspace.json').write_text(json.dumps(original['plan']['workspace']))
            if mode == 'claimed':
                (directory / 'claimed').mkdir()
                (directory / 'supervisor.lock').touch()
                initial = (directory / 'attempt.json').read_text()
                (directory / 'start-v1.json').write_text(initial.replace('"events":[]', '"events":["Start"]'))
            tag = directory / 'dispatch.json'
            tag.write_text(json.dumps('0' * 48))
            cli('cancel', task, ok=False)
            tag.write_text(json.dumps(original['dispatch']))
            identity = directory.parent / 'node-id-v1'
            pin = identity.read_text()
            identity.write_text('0' * 48)
            cli('cancel', task, ok=False)
            identity.write_text(pin)
            assert (directory / 'supervisor.lock').exists() == (mode == 'claimed')
            assert not json.loads(cli('inspect', task))['events']
            if mode == 'claimed':
                for drop in ('before', 'after'):
                    env['DROP'] = drop
                    cli('cancel', task, ok=False)
                    del env['DROP']
                    assert json.loads(cli('inspect', task))['events'] == ([] if drop == 'before' else ['Cancel'])
                print('CLAIM lost cancel request and lost cancel response distinguished by pinned inspection')
            cli('cancel', task)
            assert json.loads(cli('inspect', task))['events'] == ['Cancel']
            assert cli('lookup', mode) == cli(*request) == task and receipt(task) == original
            print('PIN cancellation required the original identity and dispatch, retained key and unconfirmed receipt')
    assert launches.read_text() == 'once\n' * 3
    assert len(cli('placements').splitlines()) == 5
    print('RECOVERY lost reply confirmed; missing dispatch and mismatched tag never confirmed or relaunched')

    # An old receipt for the same ID must not override a new target's tag.
    cli('resume', 'here')
    for alias in ['here', 'remote']:
        other = 'remote' if alias == 'here' else 'here'
        cli('drain', other)
        task = cli('schedule', '--output', 'result', '--', 'sh', '-c', 'echo ok > result')
        cli('attach', task)
        legacy = receipt(task)
        legacy['version'] = 1
        del legacy['dispatch']
        for candidate in legacy['plan']['candidates']:
            if candidate['offer']:
                del candidate['offer']['ceiling']
        (home / 'placements' / (task + '.json')).write_text(json.dumps(legacy))
        dest = home / (alias + '.txt')
        cli('cancel', task, ok=False)
        cli('inspect', task, ok=False)
        cli('fetch', task, 'result', dest, ok=False)
        if alias == 'remote':
            cli('on', 'container:test', 'inspect', task)
        node = home if alias == 'here' else home / 'remote'
        (node / task / 'dispatch.json').unlink()
        cli('inspect', task)
        cli('fetch', task, 'result', dest)
        assert dest.read_text() == 'ok\n'
        cli('resume', other)
    print('LEGACY untagged receipts rejected for tagged attempts; direct commands and legacy attempts still work')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O')
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
