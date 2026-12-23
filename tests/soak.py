"""Contend for one worker, lose dispatches and recover through the CLI. No network."""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


# The only container command on the fixture PATH. Wait for *both* bindings before
# delivery. Record worker outcomes separately from what the submitters hear.
TRANSPORT = '''#!/usr/bin/env python3
import json, os, subprocess, sys, time
from pathlib import Path
assert sys.argv[1:5] == ['exec', '-i', 'fixture', 'marrow']
side = Path(os.environ['MARROW_HOME']).name
os.environ['MARROW_HOME'] = os.environ['WORKER']
cmd = [os.environ['BINARY'], sys.argv[5]]
if cmd[1] == '__request':
    os.execv(cmd[0], cmd)
body = sys.stdin.buffer.read()
request = json.loads(body)
start = request['op'] == 'start'
if start:
    step = Path(os.environ['STEP'])
    with (step / (side + '.starts')).open('a') as f:
        print(request['id'], file=f)
    peer = 'b' if side == 'a' else 'a'
    until = time.monotonic() + 10
    while not (step / (peer + '.starts')).exists():
        assert time.monotonic() < until
        time.sleep(.005)
    if side == os.environ['DROP_BEFORE']:
        (step / (side + '.result')).write_text('dropped')
        sys.exit(1)
p = subprocess.run(cmd, input=body, capture_output=True, timeout=15)
if start:
    if not p.returncode:
        assert json.loads(p.stdout)['id'] == request['id']
        result = 'accepted'
    else:
        assert p.returncode == 1 and b'admission changed: full' in p.stderr
        result = 'full'
    (step / (side + '.result')).write_text(result)
    if os.environ['DROP_REPLY'] == 'yes':
        sys.exit(1)
sys.stdout.buffer.write(p.stdout)
sys.exit(p.returncode)
'''

# A marker outside Marrow records actual effects. Never let the first command
# finish and free its slot before the second start reaches admission.
COMMAND = '''cp payload result
printf '%s\\n' "$1" >> "$2"
i=0
until test -f "$3"; do
    test -d "${3%/*}" || exit 9
    i=$((i+1)); test "$i" -lt 300 || exit 9
    sleep 0.1
done
printf done
'''


def drill(binary, tmp, rounds):
    shim = tmp / 'container'
    shim.write_text(TRANSPORT)
    shim.chmod(0o700)
    (tmp / 'python3').symlink_to(sys.executable)
    worker, absent = tmp / 'worker', tmp / 'absent'
    env = dict(PATH=f'{tmp}:/usr/bin:/bin', HOME=str(tmp), BINARY=str(binary), WORKER=str(worker))
    sides = ('a', 'b')

    def cli(side, *args, code=0):
        p = subprocess.run([binary, *args], env=dict(env, MARROW_HOME=str(tmp / side)), cwd=tmp,
                           capture_output=True, text=True, timeout=30)
        if code is None:
            assert p.returncode in (0, 1), (side, args[0], p.returncode, p.stderr)
            if p.returncode:
                assert not p.stdout and 'unconfirmed' in p.stderr, (side, p.stderr)
            else:
                assert p.stdout.strip(), (side, p.stderr)
        else:
            assert p.returncode == code, (side, args[0], p.returncode, p.stderr)
        return p.stdout.strip()

    def recover(pool, step, side, request, task, accepted, original):
        initial, racing = step / (side + '.cut'), step / (side + '.race')
        cli(side, 'backup', initial)
        # A backup concurrent with reconciliation may reflect either full cut.
        jobs = [pool.submit(cli, side, 'reconcile', task, code=0 if accepted else 1),
                pool.submit(cli, side, 'backup', racing),
                pool.submit(cli, side, 'reconcile', task, code=0 if accepted else 1),
                pool.submit(cli, side, *request),
                pool.submit(cli, side, *request, 'conflict', code=1)]
        expected = task if accepted else ''
        assert [job.result() for job in jobs] == [expected, '', expected, task, '']
        current = json.loads(cli(side, 'explain', task))
        assert current == dict(original, acknowledged=accepted)
        for cut in (initial, racing):
            assert cli('absent', 'restore', cut, *request) == task
            saved = json.loads(cli('absent', 'restore', cut, 'explain', task))
            assert saved == original or (cut == racing and saved == current)
            cli(side, 'verify-backup', cut, code=int(saved != current))
        stale = saved != current  # Last cut was the one racing reconciliation.
        if stale:
            assert racing.read_bytes() == initial.read_bytes()
        return stale

    cli('worker', 'capacity', '1')
    for side in sides:
        cli(side, 'join', 'only', 'container:fixture')
    winners, elapsed = [], []
    racing_cuts = 0
    started = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        for n in range(rounds):
            start = time.monotonic()
            step = tmp / str(n)
            step.mkdir()
            before = ('', '', 'a', 'b')[n % 4]
            lost = n % 4 != 0
            cancel = n % 2 == 0
            env.update(STEP=str(step), DROP_BEFORE=before, DROP_REPLY='yes' if lost else 'no')
            print(f'ROUND {n} drop-before={before or "-"} lose-reply={lost} cancel={cancel}', flush=True)
            payload = step / 'payload'
            payload.write_bytes(bytes([n // 2]) * 4096)  # Alternate cold and warm inputs.
            effects, release = step / 'effects', step / 'release'
            requests = {s: ['schedule', '--key', f'{s}-{n}', '--input', payload, '--output', 'result',
                            '--', 'sh', '-ec', COMMAND, 'sh', s, effects, release] for s in sides}
            calls = [(s, pool.submit(cli, s, *requests[s], code=None)) for s in sides * 3]
            replies = {s: [f.result() for side, f in calls if side == s] for s in sides}
            results = {s: (step / (s + '.result')).read_text() for s in sides}
            assert sorted(results.values()) == ['accepted', 'dropped' if before else 'full'], results
            if before:
                assert results[before] == 'dropped'
            winner, = [s for s in sides if results[s] == 'accepted']
            ids = {s: cli(s, 'lookup', f'{s}-{n}') for s in sides}
            assert ids['a'] != ids['b']
            winners.append(ids[winner])
            busy, = json.loads(cli(winner, 'nodes', '--json'))['nodes']
            assert busy['reason'] == 'full' and busy['offer']['active'] == busy['slots'] == 1
            transferred = 0
            for s in sides:
                task, accepted = ids[s], s == winner
                acknowledged = accepted and not lost
                assert sorted(replies[s]) == ([task] * 3 if acknowledged else ['', task, task]), replies
                original = json.loads(cli(s, 'explain', task))
                assert original['acknowledged'] is acknowledged
                assert original['plan']['candidates'][0]['offer']['active'] == 0
                transferred += original['transferred']
                racing_cuts += recover(pool, step, s, requests[s], task, accepted, original)
                if not accepted:
                    report, = json.loads(cli(s, 'doctor', task, '--json'))['reports']
                    assert report['observation']['issues'] == ['orphaned_receipt']
                assert (step / (s + '.starts')).read_text().splitlines() == [task]
            # Both cold probes may have finished before the first store.
            assert transferred in ([0] if n % 2 else [4096, 8192]), transferred
            assert not absent.exists()
            until = time.monotonic() + 5
            while not effects.exists() or not effects.stat().st_size:
                assert time.monotonic() < until, 'accepted command did not reach the marker'
                time.sleep(.01)
            task = ids[winner]
            if cancel:
                cli(winner, 'cancel', task)
            else:
                release.touch()
            assert cli(winner, 'attach', task, code=130 if cancel else 0) == ('' if cancel else 'done')
            report, = json.loads(cli(winner, 'doctor', task, '--json'))['reports']
            obs = report['observation']
            assert obs['state'] == ('cancelled' if cancel else 'succeeded') and not obs['issues'], obs
            dest = step / 'fetched'
            cli(winner, 'fetch', task, 'result', dest, code=int(cancel))
            assert not dest.exists() if cancel else dest.read_bytes() == payload.read_bytes()
            assert effects.read_text().splitlines() == [winner]
            elapsed.append(time.monotonic() - start)
    reports = json.loads(cli('worker', 'doctor', '--json'))['reports']
    assert sorted(r['id'] for r in reports) == sorted(winners)
    assert all(not r['observation']['issues'] for r in reports)
    ordered = sorted(elapsed)
    p50, p95 = (ordered[(rounds * p + 99) // 100 - 1] for p in (50, 95))
    duration = time.monotonic() - started
    size = sum(p.stat().st_size for p in tmp.rglob('*') if not p.is_symlink() and p.is_file())
    print(f'PASS {rounds} rounds, {len(reports)} attempts, {racing_cuts} stale racing cuts; '
          f'{duration:.2f}s, round p50/p95 {p50:.3f}/{p95:.3f}s, {size} final file bytes')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path, nargs='?', default=Path('./marrow'))
    parser.add_argument('--rounds', type=int, choices=(4, 16, 64), default=64)
    args = parser.parse_args()
    binary = args.binary.resolve()
    print('BINARY', binary.name, hashlib.sha256(binary.read_bytes()).hexdigest())
    with tempfile.TemporaryDirectory() as tmp:
        drill(binary, Path(tmp).resolve(), args.rounds)
