"""Bounded CLI measurements; see docs/evidence/budgets.md. No remote connections."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import time


SAMPLES = 20
# The only 'container' on the fixture PATH. All workers run the tested binary.
SHIM = '''#!/bin/sh
set -eu
[ "$#" = 5 ] && [ "$1" = exec ] && [ "$2" = -i ] && [ "$4" = marrow ] || exit 2
export MARROW_HOME="$FIXTURE/$3"
case "$3" in
    node0[0-7]) if [ -f "$FIXTURE/stale" ]; then /bin/sleep 0.1; exit 1; fi ;;
    cache) if [ "$5" = __fleet ]; then
        file="$FIXTURE/requests/$$.json"
        /bin/cat > "$file"
        exec < "$file"
    fi ;;
esac
exec "$BINARY" "$5"
'''


def report(label, times):
    ordered = sorted(times)
    assert len(ordered) == SAMPLES
    p50, p95 = (ordered[(SAMPLES * p + 99) // 100 - 1] / 1e6 for p in (50, 95))
    print(f'{label:34s} {p50:9.3f} {p95:9.3f}')


def idle_ui(binary, env):
    def sample():
        rss, cpu = subprocess.check_output(['ps', '-p', str(ui.pid), '-o', 'rss=,time='], timeout=5).split()
        seconds = 0.0
        for part in cpu.split(b':'):
            seconds = seconds * 60 + float(part)
        return int(rss), seconds

    with subprocess.Popen([binary, 'ui'], env=env, stdout=subprocess.PIPE) as ui:
        try:
            time.sleep(1)
            assert ui.poll() is None
            rss, cpu = sample()
            start = time.monotonic()
            time.sleep(12)
            end_rss, end_cpu = sample()
            elapsed = time.monotonic() - start
            print(f'idle UI: RSS {rss} -> {end_rss} KiB, CPU {100*(end_cpu-cpu)/elapsed:.3f}% over {elapsed:.2f}s')
        finally:
            ui.terminate()
            try:
                out, _ = ui.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                ui.kill()
                raise
        assert b'http://127.0.0.1:' in out


def measure(binary, tmp, local):
    print(platform.platform(), platform.machine(), platform.python_version(), 'CPUs:', os.cpu_count())
    print(binary.stat().st_size, 'bytes, SHA-256', hashlib.sha256(binary.read_bytes()).hexdigest())
    env = dict(os.environ, MARROW_HOME=str(tmp / 'ui'))
    if not local:
        idle_ui(binary, env)

    def cli(*args):
        return subprocess.run([binary, *args], env=env, capture_output=True, timeout=30, check=True).stdout

    def timed(*args):
        start = time.monotonic_ns()
        result = cli(*args)
        return result, time.monotonic_ns() - start

    print(f'{SAMPLES} samples, milliseconds                   p50       p95')
    cold, first = [], []
    command = ('--', '/bin/echo', 'ready')
    for i in range(SAMPLES):
        env['MARROW_HOME'] = str(tmp / f'first{i}')
        text, duration = timed('--help')
        assert b'marrow schedule' in text
        cold.append(duration)
        start = time.monotonic_ns()
        cli('join', 'here', 'local')
        task = cli('schedule', *command).strip()
        assert cli('attach', task) == b'ready\n'
        first.append(time.monotonic_ns() - start)
    report('cold --help', cold)
    report('first join to output', first)
    record = cli('inspect', task)
    assert json.loads(record)['code'] == 0

    histories = [('local', n) for n in (0, 256, 2048)]
    if local:
        histories.extend([('work', 2048), ('8 cancels', 256)])
        cancelled = json.dumps(dict(json.loads(record), events=['Cancel'], code=130, elapsed_ms=None)).encode()
    for label, count in histories:
        home = tmp / f'{label}{count}'
        env['MARROW_HOME'] = str(home)
        cli('join', 'here', 'local')
        for i in range(count):
            attempt = home / f'1-{i}'
            attempt.mkdir(mode=0o700)
            cancel = label == '8 cancels' and i < 8
            (attempt / 'attempt.json').write_bytes(cancelled if cancel else record)
            if label == 'work':
                (attempt / 'output').write_bytes(b'ready\n')
                (attempt / 'work').mkdir()
        if local:
            usage = json.loads(cli('storage'))
            assert usage['charged_bytes'] == count * (262144 + (6 if label == 'work' else 0))
            assert usage['reserved_bytes'] == 0
        plans, accepted, complete = [], [], []
        for _ in range(SAMPLES):
            raw, duration = timed('plan', *command)
            plan = json.loads(raw)
            assert plan['selected']['alias'] == 'here' and plan['candidates'][0]['offer']['active'] == 0
            if local:
                assert plan['candidates'][0]['offer']['storage'] == usage
            plans.append(duration)
        for _ in range(SAMPLES):
            start = time.monotonic_ns()
            task, duration = timed('schedule', *command)
            accepted.append(duration)
            assert cli('attach', task.strip()) == b'ready\n'
            complete.append(time.monotonic_ns() - start)
            if local:
                entry = json.loads(cli('explain', task.strip()))
                assert entry['acknowledged'] and entry['plan']['selected'] == plan['selected']
                offer = entry['plan']['candidates'][0]['offer']
                assert offer['active'] == 0 and offer['storage'] == usage
                usage = json.loads(cli('storage'))
        report(f'{label} plan {count}', plans)
        report(f'{label} schedule {count}..{count+SAMPLES-1}', accepted)
        report(f'{label} through attach {count}..{count+SAMPLES-1}', complete)

    if local:
        return
    shim = tmp / 'container'
    shim.write_text(SHIM)
    shim.chmod(0o700)
    env.update(PATH=str(tmp), FIXTURE=str(tmp), BINARY=str(binary), MARROW_HOME=str(tmp / 'fleet'))
    aliases = [f'node{i:02}' for i in reversed(range(64))]
    for alias in aliases:
        cli('join', alias, 'container:' + alias)
    for stale in (0, 8):
        if stale:
            (tmp / 'stale').touch()
        plans, accepted, complete = [], [], []
        for _ in range(SAMPLES):
            raw, duration = timed('plan', *command)
            plan = json.loads(raw)
            assert plan['selected']['alias'] == aliases[-1-stale]
            assert [c['member']['alias'] for c in plan['candidates']] == aliases
            assert [c['reason'] for c in plan['candidates']] == ['eligible'] * (64-stale) + ['unavailable'] * stale
            plans.append(duration)
            start = time.monotonic_ns()
            task, duration = timed('schedule', *command)
            accepted.append(duration)
            assert cli('attach', task.strip()) == b'ready\n'
            complete.append(time.monotonic_ns() - start)
            assert json.loads(cli('explain', task.strip()))['plan'] == plan
        report(f'plan 64 workers, {stale} stale', plans)
        report(f'schedule 64 workers, {stale} stale', accepted)
        report(f'through attach 64 workers, {stale} stale', complete)

    env['MARROW_HOME'] = str(tmp / 'transfer')
    requests = tmp / 'requests'
    requests.mkdir()
    cli('join', 'worker', 'container:cache')
    a, b = tmp / 'a', tmp / 'b'
    cold, warm, cold_done, warm_done = [], [], [], []
    for i in range(SAMPLES):
        data = bytes([i]) * 262144
        a.write_bytes(data)
        b.write_bytes(data)
        for times, done, expected in ((cold, cold_done, 1), (warm, warm_done, 0)):
            for path in requests.iterdir():
                path.unlink()
            start = time.monotonic_ns()
            task, duration = timed('schedule', '--input', a, '--input', b, '--', '/bin/cat', 'b')
            assert cli('attach', task.strip()) == data
            done.append(time.monotonic_ns() - start)
            receipt = json.loads(cli('explain', task.strip()))
            requests_sent = [json.loads(p.read_bytes()) for p in requests.iterdir()]
            stores = [req['file']['size'] for req in requests_sent if req['op'] == 'store']
            assert stores == [len(data)] * expected
            assert receipt['transferred'] == sum(stores)
            assert receipt['plan']['candidates'][0]['missing_files'] == expected
            times.append(duration)
    report('schedule cold, 1 store/262144 B', cold)
    report('schedule warm, 0 stores/0 B', warm)
    report('through attach cold', cold_done)
    report('through attach warm', warm_done)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path, nargs='?', default='./marrow')
    parser.add_argument('--local', action='store_true', help='only local CLI, including workspace and Cancel history')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as root:
        measure(options.binary.resolve(), Path(root), options.local)
