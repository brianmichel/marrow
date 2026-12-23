"""Bounded log and artifact pressure; no host volume exhaustion or operator state."""
import base64
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import tempfile
import time


LOG = 8 * 1024 * 1024


def limited():
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (4096, 4096))


def check(binary, home):
    env = dict(os.environ, MARROW_HOME=str(home))

    def cli(*args, code=0, limit=False, warning=b''):
        p = subprocess.run([binary, *args], env=env, capture_output=True, timeout=15,
                           preexec_fn=limited if limit else None)
        assert p.returncode == code and warning in p.stderr, (args, p.returncode, p.stderr)
        return p.stdout

    def start(*args, limit=False):
        return cli(*args, limit=limit).decode().strip()

    def failed(task, issue, warning):
        data = cli('attach', task, code=125, warning=warning)
        assert cli('logs', task, warning=warning) == data
        record = json.loads(cli('inspect', task))
        assert record['version'] == 3 and record['events'] == ['Start', 'Fail'] and record['issue'] == issue, record
        obs = json.loads(cli('doctor', task, '--json'))['reports'][0]['observation']
        assert obs == dict(state='failed', phase='failed', code=125, issues=[issue]), obs
        assert not (home / task / 'results.json').exists()
        return data

    cli('join', 'here', 'local')
    exact = start('run', '--', 'head', '-c', str(LOG), '/dev/zero')
    assert cli('attach', exact) == bytes(LOG)
    noisy = start('schedule', '--key', 'noisy', '--output', 'result', '--', 'sh', '-c',
                  f'echo result > result; printf x; head -c {LOG} /dev/zero >&2; sleep 20')
    assert failed(noisy, 'log_limit', b'8 MiB') == b'x' + bytes(LOG - 1)
    cli('fetch', noisy, 'result', home / 'dest', code=1)
    assert not (home / 'dest').exists()
    # A failed collection must not append its diagnostic past a full log.
    missing = start('schedule', '--output', 'missing', '--', 'head', '-c', str(LOG), '/dev/zero')
    assert failed(missing, 'collection_failed', b'collecting outputs') == bytes(LOG)
    command = start('run', '--', 'sh', '-c', 'exit 125')
    cli('attach', command, code=125)
    assert not json.loads(cli('inspect', command))['issue']
    # A legacy reader keeps the whole log; a pending supervisor must not overwrite that evidence.
    legacy = home / '1-2'
    legacy.mkdir()
    (legacy / 'output').write_bytes(bytes(LOG + 1))
    record = legacy / 'attempt.json'
    record.write_text(json.dumps(dict(version=2, program='sh', events=[], code=None)))
    assert cli('logs', '1-2') == bytes(LOG + 1)
    cli('__supervise', '1-2', 'sh', '-c', 'touch "$MARROW_HOME/unexpected"')
    assert failed('1-2', 'log_io', b'incomplete') == bytes(LOG + 1)
    assert not (home / 'unexpected').exists()
    print('LOG binary boundary, excess stderr, full-log collection, exit 125 and legacy evidence preserved')

    for script in ('exec 1>&- 2>&-; sleep 10', 'sleep 10 & exit 0'):
        task = start('run', '--', 'sh', '-c', 'echo started; ' + script)
        for _ in range(50):
            if cli('logs', task) == b'started\n':
                break
            time.sleep(0.05)
        time.sleep(0.2)
        cli('cancel', task)
        assert cli('attach', task, code=130, warning=b'incomplete') == b'started\n'
    partial = start('run', '--', 'head', '-c', '8192', '/dev/zero', limit=True)
    assert failed(partial, 'log_io', b'incomplete') == bytes(4096)
    source = home / 'source'
    source.write_bytes(bytes(8192))
    cli('plan', '--input', source, '--', 'true', code=1, limit=True)
    objects = home / 'objects'
    assert not list(objects.iterdir())
    print('PRESSURE early EOF and inherited pipes cancellable; file limit exposed partial log and refused object')

    # Charge one existing object, one abandoned sparse sibling and room for just one more object.
    args = ['schedule', '--key', 'saved', '--input', source, '--output', 'copy', '--', 'cp', 'source', 'copy']
    saved = start(*args)
    cli('attach', saved)
    original, = objects.iterdir()
    before = original.stat()
    pad = objects / '.abandoned.blood-tmp-test'
    with pad.open('xb') as f:
        f.truncate(1024**3 - 2 * 65536)
    identity = (home / 'node-id-v1').read_text()

    def store(data):
        file = dict(name='incoming', digest=hashlib.sha256(data).hexdigest(), size=len(data))
        req = dict(version=1, op='store', identity=identity, file=file, data=base64.b64encode(data).decode())
        p = subprocess.run([binary, '__fleet'], input=json.dumps(req).encode(), env=env, capture_output=True, timeout=15)
        if p.returncode:
            assert p.returncode == 1 and b'artifact_limit' in p.stderr and not (objects / file['digest']).exists(), p
        else:
            assert (objects / file['digest']).read_bytes() == data
        return p.returncode

    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(store, [b'one', b'two'])) == [0, 1]
    denied = start('schedule', '--output', 'result', '--', 'sh', '-c', 'echo new >result')
    assert b'collecting outputs' in failed(denied, 'artifact_limit', b'artifact_limit')
    other = home / 'other'
    other.write_bytes(b'new')
    cli('schedule', '--input', other, '--', 'true', code=1, warning=b'artifact_limit')
    assert start(*args) == saved and start('lookup', 'noisy') == noisy
    partial_dest = home / 'partial'
    cli('fetch', saved, 'copy', partial_dest, limit=True, code=1, warning=b'file may be incomplete')
    cli('fetch', saved, 'copy', partial_dest, code=1)
    assert partial_dest.read_bytes() == bytes(4096)
    cli('fetch', saved, 'copy', home / 'dest')
    assert (home / 'dest').read_bytes() == original.read_bytes() == source.read_bytes()
    assert original.stat().st_ino == before.st_ino and original.stat().st_mtime_ns == before.st_mtime_ns
    assert pad.exists() and len(list(objects.iterdir())) == 3 and cli('logs', exact) == bytes(LOG)
    print('OBJECT one of two writers admitted at boundary; no eviction, existing fetch and keyed replay intact')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O')
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1] if len(sys.argv) > 1 else './marrow').resolve(), Path(tmp))
