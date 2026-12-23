"""Bounded storage faults against the real CLI. --trace requires native Linux strace."""
import argparse
import json
import os
from pathlib import Path
import re
import resource
import signal
import subprocess
import tempfile


def limited_file():
    # Only the child gets a tiny file limit. Never exhaust the host filesystem.
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (16, 16))


def check(binary, tmp, trace):
    def cli(home, *args, request=None, ok=True, limit=False, cut=0, error='ENOSPC', diagnostic=None, handled=False):
        command = [binary, *args]
        if cut:
            # Trace only this process. Do not inject into probes, supervisors or workloads.
            fault = 'signal=SIGKILL' if error == 'SIGKILL' else 'error=' + error
            command = ['strace', '-q', '-y', '-o', tmp / 'trace', '-e', 'trace=fsync',
                       '-e', f'inject=fsync:{fault}:when={cut}', *command]
        p = subprocess.run(command, capture_output=True, env=dict(os.environ, MARROW_HOME=str(home)),
                           input=json.dumps(request).encode() if request else None,
                           preexec_fn=limited_file if limit else None, timeout=15)
        if cut:
            log = (tmp / 'trace').read_text()
            assert not p.stdout, (command, log, p)
            if error == 'SIGKILL':
                assert p.returncode == -signal.SIGKILL, p
            else:
                assert f'= -1 {error} ' in log and p.returncode == (0 if handled else 1), (log, p)
            if diagnostic:
                assert diagnostic in p.stderr, p
            # Compare each actual fsync prefix to the model below, including descriptor paths.
            paths = re.findall(r'fsync\(\d+<([^>]+)>', log)
            return [str(Path(path).relative_to(tmp)) for path in paths]
        assert (p.returncode == 0) == ok, (command, p)
        return p.stdout.decode().strip()

    command = ['sh', '-c', 'echo ran >> "$MARROW_HOME/effects"']
    home = tmp / 'limited'
    assert not cli(home, 'run', '--', *command, ok=False, limit=True)
    assert not list(home.glob('*/attempt.json')) and not (home / 'effects').exists()
    task = cli(home, 'run', '--', *command)
    cli(home, 'attach', task)
    assert (home / 'effects').read_text() == 'ran\n'
    print('WRITE file limit: no partial attempt or launch; fresh submission recovered')
    if not trace:
        return

    def fail_at(home, model, n, *args, **kw):
        paths = cli(home, *args, cut=n, **kw)
        expected = [pattern.replace('@', home.name) for pattern in model[:n]]
        assert len(paths) == n and all(re.fullmatch(pat, path) for pat, path in zip(expected, paths)), (paths, expected)

    # Each staged file is synced before rename. A directory sync error leaves the name visible.
    receipt = r'@/placements/\.\d+-\d+\.json\.blood-tmp-.*'
    binding = r'@/submissions/\.[a-f0-9]{64}\.json\.blood-tmp-.*'
    controller = [r'\.', '@', receipt, '@/placements', '@', binding, '@/submissions', receipt, '@/placements']
    schedule = ['schedule', '--key', 'one', '--', *command]
    for n, error in [(i, 'ENOSPC') for i in range(1, 10)] + [(4, 'EINVAL'), (6, 'SIGKILL'), (7, 'SIGKILL')]:
        home = tmp / f'controller-{n}-{error}'
        cli(home, 'join', 'here', 'local')
        fail_at(home, controller, n, *schedule, error=error,
                diagnostic=b'acknowledgement storage failed' if n > 7 else None)
        assert len(cli(home, 'placements').splitlines()) == int(n >= 4)
        if n == 7:
            recovery = [r'\.', '@', r'@/placements/\d+-\d+\.json', '@/placements',
                        r'@/submissions/[a-f0-9]{64}\.json', '@/submissions']
            fail_at(home, recovery, 4, 'lookup', 'one', error='EIO')
            fail_at(home, recovery, 6, *schedule, error='EIO')
        task = cli(home, 'lookup', 'one', ok=n >= 7)
        if n <= 7:
            assert not list(home.glob('*/attempt.json')) and not (home / 'effects').exists()
        if n == 6:
            task = cli(home, *schedule)
            cli(home, 'attach', task)
            assert (home / 'effects').read_text() == 'ran\n'
        elif n == 7:
            assert cli(home, *schedule) == task
            cli(home, 'reconcile', task, ok=False)
            assert not list(home.glob('*/attempt.json'))
        elif n > 7:
            cli(home, 'attach', task)
            assert json.loads(cli(home, 'explain', task))['acknowledged'] == (n == 9)
            assert cli(home, 'reconcile', task) == cli(home, *schedule) == task
            assert (home / 'effects').read_text() == 'ran\n'
    print('CONTROLLER nine sync cuts, unsupported directory sync and two SIGKILL cuts; no redispatch')

    home = tmp / 'controller-7-SIGKILL'
    task = cli(home, 'lookup', 'one')
    for n in (1, 2):
        filename = f'cut-{n}'
        fail_at(home, [filename, r'\.'], n, 'backup', tmp / filename, error='EIO')
        cli(home, 'backup', tmp / filename, ok=False)
    archive = tmp / 'clean-cut'
    cli(home, 'backup', archive)
    assert '1 unconfirmed' in cli(home, 'restore', archive)
    assert cli(home, 'restore', archive, *schedule) == task
    assert not list(home.glob('*/attempt.json')) and not (home / 'effects').exists()
    print('BACKUP file and directory EIO surfaced; isolated replay of pre-send binding did not launch')

    probe = dict(version=1, op='probe')
    home = tmp / 'identity'
    fail_at(home, [r'\.', r'@/\.node-id-v1\.blood-tmp-.*', '@'], 3, '__fleet', request=probe)
    saved = (home / 'node-id-v1').read_text()
    fail_at(home, [r'\.', '@/node-id-v1', '@'], 3, '__fleet', request=probe, error='EIO')
    assert json.loads(cli(home, '__fleet', request=probe))['offer']['identity'] == saved

    home = tmp / 'capacity'
    cli(home, 'capacity', '1')
    edit = [r'\.', '@/capacity.json', '@', r'@/\.capacity\.json\.blood-tmp-.*', '@']
    fail_at(home, edit, 4, 'capacity', 'auto')
    assert cli(home, 'capacity') == '1'
    fail_at(home, edit, 5, 'capacity', 'auto', error='EIO')
    identity = json.loads(cli(home, '__fleet', request=probe))['offer']['identity']
    assert cli(home, 'capacity') == 'auto'
    recovery = [r'\.', '@/node-id-v1', '@', '@/capacity.json', '@']
    start = dict(version=3, op='start', id='1-2', identity=identity, dispatch='a' * 48, args=command)
    fail_at(home, recovery, 4, '__fleet', request=probe, error='EIO')
    fail_at(home, recovery, 5, '__fleet', request=start, error='EIO')
    assert not (home / '1-2').exists()
    print('CAPACITY failed edit before/after rename; failed recovery barriers withheld probe and admission')

    attempt = '@/1-2'
    pending = attempt + r'/\.attempt\.json\.blood-tmp-.*'
    worker = [r'\.', '@/node-id-v1', '@', r'\.', '@', attempt + r'/\.workspace\.json\.blood-tmp-.*',
              attempt, attempt + r'/\.dispatch\.json\.blood-tmp-.*', attempt,
              attempt + r'/\.output\.blood-tmp-.*', attempt, pending, attempt]
    for n in range(4, 14):
        home = tmp / f'worker-{n}'
        identity = json.loads(cli(home, '__fleet', request=probe))['offer']['identity']
        start = dict(version=2, op='start', id='1-2', identity=identity, dispatch='a' * 48, args=command)
        fail_at(home, worker, n, '__fleet', request=start, error='EIO')
        assert (home / '1-2/dispatch.json').exists() == (n >= 9)
        assert (home / '1-2/attempt.json').exists() == (n == 13)
        assert not (home / '1-2/claimed').exists() and not (home / 'effects').exists()
        if n >= 5:
            cli(home, '__fleet', request=start, ok=False)
        confirm = dict(version=2, op='confirm', id='1-2', identity=identity)
        if n == 13:
            recovery = worker[:3] + ['@', attempt + '/dispatch.json', attempt + '/attempt.json', attempt]
            fail_at(home, recovery, 7, '__fleet', request=confirm, error='EIO')
        reply = cli(home, '__fleet', request=confirm, ok=n == 13)
        if reply:
            assert json.loads(reply)['dispatch'] == start['dispatch']
    print('WORKER node ID creation and recovery; ten admission cuts; reservation fenced, no launch')

    # Kill the accepting process after pending rename, before supervisor spawn.
    home = tmp / 'worker-killed'
    cli(home, 'capacity', '1')
    cli(home, 'join', 'here', 'local')
    start['identity'] = (home / 'node-id-v1').read_text()
    fail_at(home, worker[:3] + ['@/capacity.json', '@'] + worker[3:], 15, '__fleet', request=start, error='SIGKILL')
    obs = json.loads(cli(home, 'doctor', '--json'))['reports'][0]['observation']
    assert obs == dict(state='unknown', phase='pending', code=None, issues=['unclaimed']), obs
    cli(home, 'attach', '1-2', ok=False)
    assert 'full' in cli(home, 'nodes')
    assert not (home / 'effects').exists() and not (home / '1-2/claimed').exists()
    print('STARTUP SIGKILL after pending rename: no launch; unknown, bounded attach and slot retained')

    def reserved(home):
        home.mkdir(mode=0o700)
        directory = home / '1-2'
        directory.mkdir()
        (directory / 'output').touch()
        (directory / 'attempt.json').write_text(json.dumps(dict(version=2, program='sh', events=[], code=None)))
        return directory

    supervisor = [attempt, pending, attempt, attempt + '/output']
    for n in (1, 2, 3, 5, 6):
        home = tmp / f'supervisor-{n}'
        reserved(home)
        fail_at(home, supervisor + [pending, attempt], n, '__supervise', '1-2', *command)
        assert (home / 'effects').exists() == (n >= 4)
        record = json.loads(cli(home, 'inspect', '1-2'))
        assert record['events'] == ([] if n <= 2 else ['Start'] if n <= 5 else ['Start', 'Succeed'])
        cli(home, '__supervise', '1-2', *command, ok=False)
        if n <= 3:
            assert not (home / 'effects').exists()
        else:
            assert (home / 'effects').read_text() == 'ran\n'
    print('SUPERVISOR five claim, Start and completion cuts; no launch before barriers, no relaunch')

    collection = supervisor + [r'@/objects/\.[a-f0-9]{64}\.blood-tmp-.*', '@/objects',
                               attempt + r'/\.results\.json\.blood-tmp-.*', attempt]
    for n in range(4, 9):
        home = tmp / f'collection-{n}'
        directory = reserved(home)
        (directory / 'work').mkdir()
        (directory / 'workspace.json').write_text(json.dumps(dict(version=1, outputs=['result'])))
        # The detached supervisor handles these faults by publishing Fail, not by failing its CLI.
        paths = cli(home, '__supervise', '1-2', 'sh', '-c', 'echo log; echo content >result', cut=n, handled=True)
        assert all(re.fullmatch(p.replace('@', home.name), path) for p, path in zip(collection[:n], paths)), paths
        assert paths[-1] == f'{home.name}/1-2' and len(paths) >= n + 2, paths
        issue = 'log_no_space' if n == 4 else 'artifact_no_space'
        obs = json.loads(cli(home, 'doctor', '1-2', '--json'))['reports'][0]['observation']
        assert obs == dict(state='failed', phase='failed', code=125, issues=[issue]), obs
        assert (directory / 'results.json').exists() == (n == 8)
        assert cli(home, 'attach', '1-2', ok=False).startswith('log')
    print('STORAGE ENOSPC at log, object and results flushes: recorded failure, never success')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path, nargs='?', default=Path('./marrow'))
    parser.add_argument('--trace', action='store_true')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(options.binary.resolve(), Path(tmp), options.trace)
