"""Bounded storage faults against the real CLI. --trace requires native Linux strace."""
import argparse
import concurrent.futures
import fcntl
import json
import os
from pathlib import Path
import re
import resource
import signal
import subprocess
import tempfile
import time


def limited_file():
    # Only the child gets a tiny file limit. Never exhaust the host filesystem.
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (16, 16))


def pending_attempt(home):
    directory = home / '1-2'
    directory.mkdir()
    (directory / 'output').touch()
    record = directory / 'attempt.json'
    record.write_text('{"version":3,"program":"sh","events":[],"code":null,"name":"test","elapsed_ms":null,"issue":""}')
    return record


def cancel_checks(binary, tmp, cli, command):
    supervisor = ['__supervise', '1-2', *command]
    home = tmp / 'cancel'
    cli(home, 'capacity', '1')
    cli(home, 'join', 'here', 'local')
    record = pending_attempt(home)
    initial = record.read_text()
    assert 'full' in cli(home, 'nodes')
    for change in [dict(version=2), dict(events=['Fail']), dict(elapsed_ms=0), dict(code=0), dict(name=''),
                   dict(program=''), dict(extra=True), dict(issue='log_io'), dict(events=['Start'])]:
        record.write_text(json.dumps(dict(json.loads(initial), **change), separators=(',', ':')))
        before = record.read_bytes()
        # Legacy or already started requests can leave markers, never a new terminal record.
        marker = record.parent / 'cancel'
        cli(home, 'cancel', '1-2', ok=change in [dict(version=2), dict(events=['Start'])])
        assert record.read_bytes() == before
        if marker.exists():
            marker.unlink()
    record.write_text(initial)
    for name in ['output', 'results.json', 'supervisor.lock']:
        path = record.parent / name
        path.write_text('unexpected')
        cli(home, 'cancel', '1-2', ok=False)
        assert record.read_text() == initial
        path.unlink()
    cli(home, 'cancel', '1-2', ok=False)  # absent log
    (record.parent / 'output').touch()
    lock = record.parent / 'supervisor.lock'
    lock.unlink(missing_ok=True)
    lock.symlink_to(record)
    cli(home, 'cancel', '1-2', ok=False)
    lock.unlink()
    lock.touch()
    claim = record.parent / 'claimed'
    claim.mkdir()
    cli(home, 'cancel', '1-2', ok=False)
    assert 'full' in cli(home, 'nodes') and record.read_text() == initial
    claim.rmdir()
    cli(home, 'cancel', '1-2', limit=True, ok=False)
    assert 'full' in cli(home, 'nodes') and record.read_text() == initial
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: cli(home, 'cancel', '1-2'), range(4)))
    assert json.loads(cli(home, 'inspect', '1-2')) == dict(json.loads(initial), events=['Cancel'], code=130)
    cli(home, *supervisor, ok=False)
    assert 'eligible' in cli(home, 'nodes') and not claim.exists() and not (home / 'effects').exists()
    print('CANCEL ambiguous evidence refused; four cancels, one Cancel, delayed supervisor fenced')

    home = tmp / 'busy'
    cli(home, 'capacity', '1')
    record = pending_attempt(home)
    with (record.parent / 'supervisor.lock').open('w') as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        cli(home, 'cancel', '1-2')
        assert record.read_text() == initial and (record.parent / 'cancel').exists()
    cli(home, *supervisor)
    assert (record.parent / 'claimed').exists() and not (home / 'effects').exists()
    assert json.loads(record.read_text())['events'] == ['Cancel']

    home = tmp / 'start-wins'
    cli(home, 'capacity', '1')
    record = pending_attempt(home)
    with (home / 'admission.lock').open('r') as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with subprocess.Popen([binary, 'cancel', '1-2'], env=dict(os.environ, MARROW_HOME=str(home))) as cancel:
            try:
                try:
                    cancel.wait(timeout=.2)
                    raise AssertionError('cancellation bypassed admission')
                except subprocess.TimeoutExpired:
                    pass
                cli(home, *supervisor)
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
            assert cancel.wait(timeout=5) == 0
    assert json.loads(record.read_text())['events'] == ['Start', 'Succeed']
    assert (home / 'effects').read_text() == 'ran\n'
    print('RACE busy supervisor retained launch decision; Start won during admission wait, no stale overwrite')


def claim_checks(tmp, cli, command):
    home = tmp / 'claim'
    supervisor = ['__supervise', '1-2', *command]
    cli(home, 'capacity', '1')
    cli(home, 'join', 'here', 'local')
    record = pending_attempt(home)
    directory = record.parent
    initial = record.read_text()
    start = initial.replace('"events":[]', '"events":["Start"]')
    stage = directory / 'start-v1.json'
    claim = directory / 'claimed'
    lock = directory / 'supervisor.lock'

    # A real failed exclusive write leaves only a prefix after claim.
    cli(home, *supervisor, limit=True, ok=False)
    assert claim.is_dir() and stage.read_text() == start[:16]
    for text in (start[:16], start + ' ', start.replace('test', 'else'), initial):
        stage.write_text(text)
        cli(home, 'cancel', '1-2', ok=False)
    stage.unlink()
    os.mkfifo(stage)
    cli(home, 'cancel', '1-2', ok=False)
    stage.unlink()
    copy = home / 'copy'
    copy.write_text(start)
    stage.symlink_to(copy)
    cli(home, 'cancel', '1-2', ok=False)
    stage.unlink()
    stage.write_text(start)
    lock.unlink()
    cli(home, *supervisor, ok=False)
    cli(home, 'cancel', '1-2', ok=False)
    assert not lock.exists()
    lock.touch()
    for path in (claim / 'unexpected', directory / 'cancel', directory / 'results.json'):
        path.write_text('unexpected')
        cli(home, 'cancel', '1-2', ok=False)
        path.unlink()
    claim.rmdir()
    cli(home, *supervisor, ok=False)
    cli(home, 'cancel', '1-2', ok=False)
    assert not claim.exists()
    claim.mkdir()
    cli(home, 'cancel', '1-2', limit=True, ok=False)
    assert record.read_text() == initial and 'full' in cli(home, 'nodes')
    assert 'unpublished Start' in cli(home, 'doctor', '1-2')
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        delayed = pool.submit(cli, home, *supervisor, ok=False)
        list(pool.map(lambda _: cli(home, 'cancel', '1-2'), range(4)))
        delayed.result()
    assert json.loads(cli(home, 'inspect', '1-2')) == dict(json.loads(initial), events=['Cancel'], code=130)
    assert stage.read_text() == start and claim.is_dir() and not (home / 'effects').exists()
    assert 'eligible' in cli(home, 'nodes')
    print('CLAIM short stage, inconsistent files and failed Cancel withheld release; delayed supervisor fenced')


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
    cancel_checks(binary, tmp, cli, command)
    claim_checks(tmp, cli, command)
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

    # ENOSPC either side of pending rename: retain metadata on both cuts,
    # reserve future writes only for the published attempt, never relaunch.
    for n in (12, 13):
        home = tmp / f'no-space-{n}'
        identity = json.loads(cli(home, '__fleet', request=probe))['offer']['identity']
        request = dict(start, identity=identity)
        fail_at(home, worker, n, '__fleet', request=request, error='ENOSPC')
        storage = json.loads(cli(home, 'storage'))
        assert storage['charged_bytes'] == 256 * 1024
        assert storage['reserved_bytes'] == (16 * 1024**2 if n == 13 else 0)
        cli(home, '__fleet', request=request, ok=False)
        if n == 13:
            cli(home, 'cancel', '1-2')
        assert json.loads(cli(home, 'storage'))['reserved_bytes'] == 0
        cli(home, '__fleet', request=dict(request, id='2-2', args=['true']))
        cli(home, 'attach', '2-2')
        assert not (home / 'effects').exists()
    print('SPACE pending ENOSPC retained both directories; only published attempt held log and scratch')

    # Use the last real reservation (pending, no spawn). Hold its sole supervisor
    # in the staged file flush: a busy lock permits a marker, not settlement.
    home = tmp / 'worker-13'
    supervise = ['__supervise', '1-2', *command]
    stage = attempt + '/start-v1.json'
    sibling = home / '1-2/start-v1.json'
    cli(home, 'capacity', '1')
    with subprocess.Popen(['strace', '-q', '-y', '-o', tmp / 'trace', '-e', 'trace=fsync',
                           '-e', 'inject=fsync:error=EIO:delay_enter=4s:when=2', binary, *supervise],
                          env=dict(os.environ, MARROW_HOME=str(home)), stderr=subprocess.PIPE) as holder:
        for _ in range(200):
            if sibling.exists():
                break
            time.sleep(.01)
        assert sibling.exists() and holder.poll() is None
        cli(home, 'cancel', '1-2')
        assert (home / '1-2/cancel').exists() and not json.loads(cli(home, 'inspect', '1-2'))['events']
        assert holder.wait(timeout=8) == 1 and '= -1 EIO' in (tmp / 'trace').read_text()
    assert json.loads(cli(home, '__fleet', request=probe))['offer']['active'] == 1
    cli(home, 'cancel', '1-2')
    cli(home, *supervise, ok=False)
    cli(home, '__fleet', request=start, ok=False)
    assert json.loads(cli(home, 'inspect', '1-2'))['events'] == ['Cancel'] and not (home / 'effects').exists()
    other = dict(start, id='2-2', args=['true'])
    cli(home, '__fleet', request=other)
    cli(home, 'attach', '2-2')
    print('CLAIM delayed stage EIO: busy lock left only a marker; explicit cancel after loss freed one slot')

    for error in ('EIO', 'SIGKILL'):
        for n in range(1, 4 if error == 'EIO' else 5):
            home = tmp / f'claim-{error}-{n}'
            cli(home, 'capacity', '1')
            record = pending_attempt(home)
            initial = record.read_text()
            fail_at(home, [attempt, stage, attempt, attempt + '/output'], n, *supervise, error=error)
            assert (record.parent / 'start-v1.json').exists() == (n == 2)
            assert json.loads(record.read_text())['events'] == ([] if n <= 2 else ['Start'])
            assert (home / 'effects').exists() == (n == 4)
            cli(home, *supervise, ok=False)
            if n != 2:
                cli(home, 'cancel', '1-2', ok=False)
                if n >= 3:
                    # Even an isolated reversion to exact pending cannot restore the consumed sibling.
                    record.write_text(initial)
                    cli(home, 'cancel', '1-2', ok=False)
                assert json.loads(cli(home, '__fleet', request=probe))['offer']['active'] == 1
                continue
            for cut in range(1, 5):
                fail_at(home, [stage, attempt, pending, attempt], cut, 'cancel', '1-2', error=error)
                assert json.loads(record.read_text())['events'] == (['Cancel'] if cut == 4 else [])
            cli(home, 'cancel', '1-2')
            cli(home, *supervise, ok=False)
            assert not (home / 'effects').exists() and json.loads(cli(home, '__fleet', request=probe))['offer']['active'] == 0
    print('CLAIM seven supervisor and eight recovery cuts; bare claims and published Start remained blocked')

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
    assert json.loads(cli(home, 'storage'))['reserved_bytes'] == 16 * 1024**2
    print('STARTUP SIGKILL after pending rename: no launch; unknown, bounded attach, slot and storage retained')

    cli(home, 'cancel', '1-2')
    assert 'eligible' in cli(home, 'nodes')
    cli(home, '__supervise', '1-2', *command, ok=False)
    cli(home, '__fleet', request=start, ok=False)
    cli(home, 'cancel', '1-2')
    assert json.loads(cli(home, 'inspect', '1-2'))['events'] == ['Cancel']
    assert not (home / 'effects').exists() and not (home / '1-2/claimed').exists()
    other = cli(home, 'schedule', '--', 'true')
    cli(home, 'attach', other)
    print('RECOVER explicit cancellation after SIGKILL freed one slot without launch or ID reuse')

    for error in ('EIO', 'SIGKILL'):
        for n in (1, 2):
            home = tmp / f'cancel-{error}-{n}'
            identity = json.loads(cli(home, '__fleet', request=probe))['offer']['identity']
            record = pending_attempt(home)
            fail_at(home, [pending, attempt], n, 'cancel', '1-2', error=error)
            if n == 1:
                assert not json.loads(record.read_text())['events']
                assert json.loads(cli(home, '__fleet', request=probe))['offer']['active'] == 1
            else:
                assert json.loads(record.read_text())['events'] == ['Cancel']
                resync = [attempt + '/attempt.json', attempt]
                fresh = dict(start, identity=identity, id='2-2')
                for cut in (1, 2):
                    fail_at(home, resync, cut, 'cancel', '1-2', error='EIO')
                    for request in [probe, fresh]:
                        fail_at(home, worker[:3] + resync, 3 + cut, '__fleet', request=request, error='EIO')
                assert not (home / '2-2').exists()
            cli(home, 'cancel', '1-2')
            assert json.loads(cli(home, '__fleet', request=probe))['offer']['active'] == 0
            cli(home, '__supervise', '1-2', *command, ok=False)
            assert not (home / 'effects').exists()
    print('CANCEL EIO and SIGKILL around rename; failed file or directory re-sync withheld success, probe and start')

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
