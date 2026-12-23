"""Observe damaged state in a throwaway home through the public CLI."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def check(binary, home):
    def cli(*args, code=0):
        p = subprocess.run([binary, *args], env=dict(os.environ, MARROW_HOME=str(home)),
                           timeout=6, capture_output=True)
        assert p.returncode == code, (args, p)
        return p.stdout.decode().strip()

    def snapshot():
        return {p: (p.lstat().st_ino, p.lstat().st_mtime_ns, p.lstat().st_size) for p in home.rglob('*')}

    def reports(*args):
        before = snapshot()
        text = cli('doctor', *args, '--json')
        assert before == snapshot() and 'sensitive' not in text
        result = json.loads(text)
        assert result['version'] == 1
        return {r['id']: r['observation'] for r in result['reports']}

    assert not reports() and not home.exists()
    cli('doctor', '../1-2', code=1)
    cli('capacity', '1')
    cli('join', 'here', 'local')
    directory = home / '1-1'
    directory.mkdir()
    output = directory / 'output'
    output.write_text('sensitive output\n')
    record = directory / 'attempt.json'
    record.write_text(json.dumps(dict(version=2, program='sensitive', events=[], code=None)))
    assert reports()['1-1'] == dict(state='unknown', phase='pending', code=None, issues=['unclaimed'])
    assert cli('attach', '1-1', code=125) == cli('logs', '1-1') == 'sensitive output'
    assert 'unknown' in cli('status', '1-1') and 'full' in cli('nodes')
    assert not (directory / 'claimed').exists() and not (directory / 'supervisor.lock').exists()
    with (directory / 'supervisor.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert reports()['1-1']['issues'] == ['unclaimed']
        (directory / 'claimed').mkdir()
        assert reports()['1-1']['state'] == 'pending'
    assert reports()['1-1']['state'] == 'unsupervised'
    (directory / 'supervisor.lock').unlink()
    record.write_text(json.dumps(dict(version=1, program='sh', events=['Start'], code=None)))
    assert reports()['1-1']['issues'] == ['missing_lock']
    assert cli('attach', '1-1', code=125) == 'sensitive output'
    assert 'full' in cli('nodes') and not (directory / 'cancel').exists()
    print('STARTUP unknown before claim and without a lock; bounded attach, no cancellation or slot release')

    record.write_text(json.dumps(dict(version=1, program='sh', events=['Start', 'Fail'], code=7)))
    assert reports()['1-1'] == dict(state='failed', phase='failed', code=7, issues=[])
    assert 'marrow logs 1-1' in cli('doctor', '1-1')
    assert cli('attach', '1-1', code=7) == 'sensitive output'
    for kind in ('fifo', 'link', 'missing'):
        output.unlink()
        if kind == 'fifo':
            os.mkfifo(output)
        if kind == 'link':
            output.symlink_to(record)
        assert reports()['1-1']['issues'] == ['missing_or_invalid_log']
        for verb in ('attach', 'logs'):
            assert not cli(verb, '1-1', code=1)
    source = home / 'input'
    source.write_text('input bytes')
    task = cli('schedule', '--name', 'sensitive', '--input', source, '--output', 'result', '--',
               'sh', '-c', 'echo sensitive > result')
    cli('attach', task)
    assert reports(task)[task]['issues'] == []
    results = home / task / 'results.json'
    files = json.loads(results.read_text())['files']
    manifest = json.loads((home / task / 'workspace.json').read_text())
    (home / 'objects' / manifest['inputs'][0]['digest']).unlink()
    blob = home / 'objects' / files[0]['digest']
    blob.write_bytes(b'x' * files[0]['size'])
    assert reports(task)[task] == dict(state='succeeded', phase='succeeded', code=0,
                                        issues=['missing_input:input', 'invalid_output:result'])
    blob.unlink()
    assert 'missing_output:result' in cli('doctor', task)
    results.write_text('{"version":1,"files":[]}')
    assert 'invalid_results' in reports(task)[task]['issues']
    results.unlink()
    assert 'missing_results' in reports(task)[task]['issues']
    print('ARTIFACT absent or corrupt objects and results detected without changing success')

    (home / '2-2').mkdir()
    (home / 'placements' / '3-3.json').write_text('{')
    for bad in ('{', '{"version":2,"program":"sh","events":[],"code":0}'):
        record.write_text(bad)
        assert reports()['1-1']['state'] == 'unknown'
    record.unlink()
    os.mkfifo(record)
    output.touch()
    for verb in ('attach', 'logs'):
        cli(verb, '1-1', code=1)
    rows = reports()
    assert rows['1-1']['issues'] == ['invalid_record_or_supervision']
    assert rows['2-2']['issues'] == ['missing_record'] and rows['3-3']['issues'] == ['invalid_receipt']
    assert rows[task]['state'] == 'succeeded'
    (home / task).rename(home / 'absent')
    assert reports(task)[task]['issues'] == ['orphaned_receipt']
    (home / 'node-id-v1').unlink()
    assert reports(task)[task]['issues'] == ['invalid_identity']
    print('DAMAGE nonregular logs and records refused; partial reservations and orphaned receipts isolated')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O')
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1] if len(sys.argv) > 1 else './marrow').resolve(), Path(tmp) / 'history')
