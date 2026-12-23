"""Black-box fleet demo. Uses disposable Apple containers and isolated controller homes."""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / 'marrow'


def run(*args, ok=True, timeout=90, **kwargs):
    p = subprocess.run(args, capture_output=True, timeout=timeout, **kwargs)
    if (p.returncode == 0) != ok:
        raise AssertionError(f'{args[:6]}: exit {p.returncode}, {p.stderr[:500]!r}, {p.stdout[:800]!r}')
    return p.stdout


def build(suffix, release_compiler):
    """Compile all three targets without installing a cross toolchain on the Mac."""
    compiler = [release_compiler] if release_compiler else ['mise', 'exec', '--', 'blood']
    flags = ['--release', '--frozen'] if release_compiler else []
    lock = (ROOT / 'package.lock').read_bytes()

    def blood(*args):
        env = dict(os.environ, BLOOD_CPU='generic') if release_compiler else None
        print(run(*compiler, *args, cwd=ROOT, env=env).decode().strip())

    # Blood 0.0.19 needs the upstream workspace cached before --frozen works.
    blood('pkg', 'fetch')
    assert (ROOT / 'package.lock').read_bytes() == lock, 'Mac fetch changed package.lock'
    blood('pkg', 'fetch', '--frozen')
    blood('check')
    blood('lint', *sorted(path.relative_to(ROOT) for path in ROOT.glob('src/*.blood')))
    blood('test', '--engine', 'native')
    blood('build', *flags, '-o', './marrow')
    assert (ROOT / 'package.lock').read_bytes() == lock, 'Mac lock drift'
    print(run('python3', ROOT / 'tests/submissions.py').decode().strip())
    print(run('python3', ROOT / 'tests/recovery.py', BIN).decode().strip())
    print(run('python3', ROOT / 'tests/environment.py', BIN).decode().strip())
    print(run('python3', ROOT / 'tests/transport.py', BIN).decode().strip())
    print(run('python3', ROOT / 'tests/admission.py', BIN).decode().strip())
    print(run('python3', ROOT / 'tests/doctor.py', BIN).decode().strip())
    print(run('python3', ROOT / 'tests/health.py', BIN).decode().strip())
    print(run('python3', ROOT / 'tests/persistence.py', BIN).decode().strip())
    print(run('python3', ROOT / 'tests/storage.py', BIN).decode().strip())
    name = 'marrow-builder-' + suffix
    tools = ROOT / '.tools'
    tools.mkdir(exist_ok=True)
    run('container', 'run', '-d', '--name', name, '--arch', 'arm64', '--cpus', '2', '--memory', '4G', 'ubuntu:24.04', 'sleep', '1800')
    try:
        def execute(*args, **kw):
            flags = ['-i'] if 'input' in kw else []
            return run('container', 'exec', *flags, '-w', '/work', name, *args, timeout=300, **kw)

        print('BUILD installing Linux compiler and x86-64 sysroot in', name, flush=True)
        run('container', 'exec', name, 'mkdir', '/work', '/blood')
        # Do not let package installation start a system SSH service.
        execute('sh', '-c', 'printf "#!/bin/sh\\nexit 101\\n" > /usr/sbin/policy-rc.d && chmod 755 /usr/sbin/policy-rc.d')
        execute('apt-get', 'update', '-qq')
        execute('env', 'DEBIAN_FRONTEND=noninteractive', 'apt-get', 'install', '-yqq', '--no-install-recommends',
                'clang', 'git', 'curl', 'ca-certificates', 'libc6-dev', 'lld', 'gcc-x86-64-linux-gnu',
                'libc6-dev-amd64-cross', 'openssh-server', 'procps', 'python3', 'strace')
        url = 'https://github.com/anomalyco/blood/releases/download/v0.0.19/blood-0.0.19-linux-arm64.tar.gz'
        checksum = '248d179c4d42c238a05ab8508b5de2c9ee32782290532274e8056393e46d1e90'
        execute('curl', '-fsSL', '--retry', '3', url, '-o', '/tmp/blood.tar.gz')
        execute('sha256sum', '-c', '-', input=f'{checksum}  /tmp/blood.tar.gz\n'.encode())
        execute('tar', 'xzf', '/tmp/blood.tar.gz', '-C', '/blood')
        for item in ('package.blood', 'package.lock', 'src', 'tests'):
            run('container', 'cp', ROOT / item, f'{name}:/work/{item}')
        assert execute('/blood/blood', '--version').startswith(b'blood 0.0.19 ')
        execute('/blood/blood', 'pkg', 'fetch')
        assert execute('cat', 'package.lock') == lock, 'Linux fetch changed package.lock'
        execute('/blood/blood', 'pkg', 'fetch', '--frozen')
        execute('/blood/blood', 'check')
        print(execute('sh', '-c', '/blood/blood lint src/*.blood').decode().strip())
        print(execute('/blood/blood', 'test', '--engine', 'native').decode().strip())
        for arch, target in [('arm64', []), ('x64', ['--target', 'linux-x64'])]:
            execute('env', 'BLOOD_CPU=generic', '/blood/blood', 'build', *flags, *target, '-o', f'./marrow-{arch}')
        assert execute('cat', 'package.lock') == lock, 'Linux lock drift'
        for test in ('smoke', 'ui', 'supervision'):
            print(execute('sh', f'tests/{test}.sh', './marrow-arm64').decode().strip())
        print(execute('python3', 'tests/transport.py', './marrow-arm64').decode().strip())
        print(execute('python3', 'tests/admission.py', './marrow-arm64').decode().strip())
        print(execute('python3', 'tests/doctor.py', './marrow-arm64').decode().strip())
        print(execute('python3', 'tests/health.py', './marrow-arm64').decode().strip())
        print(execute('python3', 'tests/recovery.py', './marrow-arm64').decode().strip())
        print(execute('python3', 'tests/environment.py', './marrow-arm64').decode().strip())
        print(execute('python3', 'tests/storage.py', './marrow-arm64').decode().strip())
        print(execute('python3', 'tests/persistence.py', './marrow-arm64', '--trace').decode().strip())
        print(execute('sh', 'tests/loopback.sh', name).decode().strip())
        for arch in ('arm64', 'x64'):
            run('container', 'cp', f'{name}:/work/marrow-{arch}', tools / f'marrow-linux-{arch}')
    finally:
        remove(name)


def remove(name):
    subprocess.run(['container', 'stop', name], capture_output=True, timeout=30)
    run('container', 'rm', name)


def fleet(tmp, arm, x86):
    home = tmp / 'controller'

    def cli(*args, ok=True, where=home, data=None):
        return run(BIN, *args, ok=ok, env=dict(os.environ, MARROW_HOME=str(where)), input=data)

    def schedule(*args, **kwargs):
        return cli('schedule', *args, **kwargs).decode().strip()

    def decision(task):
        return json.loads(cli('explain', task))

    def observation(task):
        report, = json.loads(cli('doctor', task, '--json'))['reports']
        assert report['id'] == task
        return report['observation']

    def plan(*args, **kwargs):
        return json.loads(cli('plan', *args, **kwargs))

    def nodes():
        return {row['member']['alias']: row for row in json.loads(cli('nodes', '--json'))['nodes']}

    def health(ok=True):
        report = json.loads(cli('health', '--json', ok=ok))
        assert report['version'] == 1 and report['inventory'] == 'ok'
        return {row['alias']: row for row in report['nodes']}

    def wait(task, code=0):
        output = cli('attach', task, ok=code == 0)
        record = json.loads(cli('inspect', task))
        assert record['code'] == code, record
        return output

    cli('join', 'mac', 'local')
    cli('join', 'arm', 'container:' + arm, '--slots', '2')
    cli('join', 'x86', 'container:' + x86, '--slots', '2')
    cli('join', 'duplicate', 'container:' + arm, ok=False)
    cli('join', 'arm', 'local', ok=False)
    seen = nodes()
    assert set(seen) == {'mac', 'arm', 'x86'}
    for alias, arch in [('arm', 'arm64'), ('x86', 'x86_64')]:
        offer = seen[alias]['offer']
        assert {'linux', arch, 'tool:sh'} <= set(offer['capabilities']), offer
        assert offer['cpus'] == 2, offer
        print(f'DISCOVER {alias}: {offer["capabilities"]}, CPUs={offer["cpus"]}, slots={seen[alias]["slots"]}')
    assert {'macos', 'arm64'} <= set(seen['mac']['offer']['capabilities'])
    failed = plan('--require', 'tool:does-not-exist-marrow', '--', 'uname', ok=False)
    assert failed['selected'] is None
    assert not cli('placements')
    assert plan('--require', 'linux,tool:tr', '--', 'uname')['selected']['alias'] == 'arm'
    assert not cli('placements')
    print('PLAN duplicate aliases/endpoints rejected; missing tool rejected; lexical tie = arm; no launch')

    clean = schedule('--env', 'clean', '--require', 'linux,x86_64,tool:sh', '--', 'sh', '-c',
                     'test -z "${HOME+x}${MARROW_HOME+x}" && sh -c \'printf %s "$PATH"\'')
    assert wait(clean) == b'/usr/bin:/bin'
    assert decision(clean)['plan']['selected']['alias'] == 'x86' and observation(clean)['issues'] == []
    print('ENV translated worker and nested shell used the clean managed profile')

    # Replay one complete wire request with the same ID. Observe only one accepted execution.
    replay_id = f'{time.time_ns()}-42'
    request = dict(version=1, op='start', identity=seen['arm']['offer']['identity'], id=replay_id,
                   args=['/usr/bin/printf', 'accepted once'])
    body = json.dumps(request).encode()
    invoke = ('container', 'exec', '-i', arm, 'marrow', '__fleet')
    assert json.loads(run(*invoke, input=body))['id'] == replay_id
    run(*invoke, input=body, ok=False)
    assert cli('on', 'container:' + arm, 'attach', replay_id) == b'accepted once'
    print('REPLAY same dispatch ID rejected on second delivery; original output intact')

    source = tmp / 'payload.bin'
    source.write_bytes(bytes(range(256)) * 4096)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    script = tmp / 'transform.sh'
    script.write_text('#!/bin/sh\nset -eu\ncp payload.bin result.bin\nprintf mutated > payload.bin\nuname -m\n')
    inputs = ['--input', source, '--input', script, '--output', 'result.bin', '--', './transform.sh']
    cold_args = ['--key', 'transform-1', '--require', 'linux,x86_64', '--name', 'Transform', *inputs]
    cold = schedule(*cold_args)
    assert wait(cold).strip() == b'x86_64'
    receipt = decision(cold)
    assert receipt['plan']['selected']['alias'] == 'x86' and receipt['acknowledged']
    assert receipt['transferred'] == source.stat().st_size + script.stat().st_size
    assert receipt['plan']['workspace']['inputs'][0]['digest'] == digest
    dest = tmp / 'returned.bin'
    cli('fetch', cold, 'result.bin', dest)
    assert dest.read_bytes() == source.read_bytes()
    dest.write_bytes(b'do not overwrite')
    cli('fetch', cold, 'result.bin', dest, ok=False)
    assert dest.read_bytes() == b'do not overwrite'
    cli('fetch', cold, 'payload.bin', tmp / 'stolen', ok=False)
    print(f'TRANSFER {cold} -> x86, {receipt["transferred"]} bytes; fetched SHA-256 {digest}')
    warm = schedule('--require', 'linux', *inputs)
    assert wait(warm).strip() == b'x86_64'
    assert decision(warm)['transferred'] == 0
    cli('fetch', warm, 'result.bin', tmp / 'warm.bin')
    assert (tmp / 'warm.bin').read_bytes() == source.read_bytes()
    print(f'CACHE {warm} -> x86, 0 bytes; mutation of previous workspace did not alter cached input')

    # Damage exactly the cache in our ephemeral target, never the operator state.
    broken = tmp / 'broken'
    broken.write_bytes(b'not the requested data')
    run('container', 'cp', broken, f'{x86}:/root/.marrow/objects/{digest}')
    cli('fetch', warm, 'result.bin', tmp / 'corrupt', ok=False)
    assert not (tmp / 'corrupt').exists()
    assert observation(warm)['issues'] == ['invalid_input:payload.bin', 'invalid_output:result.bin']
    repaired = schedule('--require', 'linux,x86_64', *inputs)
    assert wait(repaired).strip() == b'x86_64'
    assert decision(repaired)['transferred'] == source.stat().st_size
    print('REPAIR corrupt output refused; missing digest repaired, script not retransmitted')

    bad = tmp / 'link'
    bad.symlink_to(source)
    cli('schedule', '--input', bad, '--', 'true', ok=False)
    cli('schedule', '--input', source, '--input', source, '--', 'true', ok=False)
    cli('schedule', '--output', '../escape', '--', 'true', ok=False)
    large = tmp / 'large'
    with large.open('wb') as f:
        f.truncate(8388609)
    cli('schedule', '--input', large, '--', 'true', ok=False)
    with large.open('r+b') as f:
        f.truncate(8388608)
    boundary = schedule('--require', 'linux,arm64', '--input', large, '--output', 'copy', '--', 'cp', 'large', 'copy')
    wait(boundary)
    cli('fetch', boundary, 'copy', tmp / 'copy')
    assert (tmp / 'copy').read_bytes() == large.read_bytes()
    for cmd in [['true'], ['ln', '-s', '/etc/hosts', 'missing']]:
        task = schedule('--require', 'linux,arm64', '--output', 'missing', '--', *cmd)
        assert b'collecting outputs' in wait(task, 125)
    print('SAFETY rejects symlinks, traversal, duplicate names, oversized inputs, missing outputs and overwrite')
    noisy = schedule('--require', 'linux,x86_64', '--', 'head', '-c', '8388609', '/dev/zero')
    assert wait(noisy, 125) == bytes(8388608)
    assert observation(noisy)['issues'] == ['log_limit']
    print('OUTPUT translated worker retained 8 MiB and reported excess through pinned diagnosis')

    # The second controller has its own lock. Admission must still be atomic at x86.
    other = tmp / 'second'
    run('container', 'exec', x86, 'marrow', 'capacity', '1')
    cli('join', 'x86', 'container:' + x86, where=other)
    assert nodes()['x86']['slots'] == 1
    def race(path):
        return subprocess.run([BIN, 'schedule', '--require', 'linux,x86_64', '--', 'sleep', '45'],
                              env=dict(os.environ, MARROW_HOME=str(path)), capture_output=True, timeout=45)
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        results = list(pool.map(race, [home, other]))
    assert sum(r.returncode == 0 for r in results) == 1, results
    winner = next(i for i, r in enumerate(results) if not r.returncode)
    running = results[winner].stdout.decode().strip()
    owner = [home, other][winner]
    busy = nodes()['x86']
    assert busy['reason'] == 'full' and busy['offer']['active'] == busy['offer']['ceiling'] == 1
    assert busy['offer']['storage']['reserved_bytes'] == 16 * 1024**2
    assert health()['x86']['current']['state'] == 'full'
    assert plan('--require', 'linux', *inputs)['selected']['alias'] == 'arm'
    cli('cancel', running, where=owner)
    cli('attach', running, ok=False, where=owner)
    assert json.loads(cli('inspect', running, where=owner))['code'] == 130
    print('ADMISSION controller caps 2 and auto, worker ceiling 1: one launch, overflow planned elsewhere, cancelled remotely')

    a = schedule('--require', 'linux,arm64', '--input', source, '--', 'sleep', '45')
    a_only = tmp / 'new.txt'
    a_only.write_text('only on arm')
    wait(schedule('--require', 'linux,arm64', '--input', a_only, '--', 'true'))
    # arm has a warm cache but is busier; policies should disagree.
    cmd = ['--require', 'linux', '--input', a_only, '--', 'cat', 'new.txt']
    assert plan(*cmd)['selected']['alias'] == 'arm'
    assert plan('--policy', 'spread', *cmd)['selected']['alias'] == 'x86'
    cli('drain', 'arm')
    assert plan(*cmd)['selected']['alias'] == 'x86'
    assert json.loads(cli('inspect', a))['code'] is None
    cli('leave', 'arm')
    assert 'arm' not in nodes()
    cli('cancel', a)
    wait(a, 130)
    cli('join', 'arm', 'container:' + arm)
    cli('drain', 'arm'); cli('resume', 'arm')
    print('POLICY locality -> warm arm; spread -> idle x86; drain -> x86; leave preserves receipt routing')

    run('container', 'stop', x86)
    down = health(ok=False)
    assert down['x86']['current']['state'] == 'offline' and down['x86']['last']['state'] == 'ready'
    assert down['arm']['current']['state'] == down['mac']['current']['state'] == 'ready'
    assert nodes()['x86']['reason'] == 'unavailable'
    assert observation(cold)['state'] == 'offline'
    assert schedule(*cold_args) == cold
    assert cli('lookup', 'transform-1').decode().strip() == cold
    archive, isolated = tmp / 'cut', tmp / 'absent'
    cli('backup', archive)
    assert cli('restore', archive, 'schedule', *cold_args, where=isolated).decode().strip() == cold
    assert json.loads(cli('restore', archive, 'explain', cold, where=isolated)) == receipt
    assert not isolated.exists()
    print('KEY original ID returned live and from isolated restore while destination offline')
    assert plan('--require', 'linux', *inputs)['selected']['alias'] == 'arm'
    run('container', 'start', x86)
    back = health()['x86']
    assert back['last']['state'] == 'unavailable' and back['current']['state'] == 'ready'
    restarted = nodes()['x86']
    assert restarted['reason'] == 'eligible' and restarted['slots'] == 1
    assert restarted['offer']['storage']['reserved_bytes'] == 0
    assert restarted['offer']['storage']['charged_bytes'] == busy['offer']['storage']['charged_bytes']
    assert observation(cold)['state'] == 'succeeded'
    assert decision(cold) == receipt
    run('container', 'exec', x86, 'mv', '/root/.marrow/node-id-v1', '/root/retired-id')
    assert observation(cold)['issues'] == ['invalid_identity']
    assert health(ok=False)['x86']['current']['issue'] == 'invalid_identity'
    assert nodes()['x86']['reason'] == 'unavailable'
    cli('inspect', cold, ok=False)
    assert plan('--require', 'linux,x86_64', '--', 'uname', ok=False)['selected'] is None
    run('container', 'exec', x86, 'test', '!', '-e', '/root/.marrow/node-id-v1')
    # Only deliberate enrollment from a fresh controller may create a replacement ID.
    cli('join', 'new', 'container:' + x86, where=tmp / 'replacement')
    assert health(ok=False)['x86']['current']['state'] == 'replaced'
    assert observation(cold)['issues'] == ['identity_mismatch']
    cli('inspect', cold, ok=False)
    assert plan('--require', 'linux,x86_64', '--', 'uname', ok=False)['selected'] is None
    # Even a matching controller cut is not evidence of a live worker's identity.
    cli('verify-backup', archive)
    print('HEALTH stop and restart distinguished from saved probes; missing ID untouched; explicit replacement fenced')
    local = schedule('--require', 'macos', '--input', source, '--', 'wc', '-c', 'payload.bin')
    assert b'1048576' in wait(local)
    assert decision(local)['plan']['selected']['alias'] == 'mac'
    print('PASS all three execution targets, verified managed local workspace')


def soak(containers):
    # Install test dependencies only after exercising the unmodified worker images.
    script = ROOT / 'tests/soak.py'
    for name in containers:
        print('SOAK', name, flush=True)
        run('container', 'cp', script, name + ':/tmp/soak.py')
        run('container', 'exec', name, 'apt-get', 'update', '-qq', timeout=120)
        run('container', 'exec', name, 'env', 'DEBIAN_FRONTEND=noninteractive', 'apt-get', 'install',
            '-yqq', '--no-install-recommends', 'python3', timeout=120)
        subprocess.run(['container', 'exec', name, 'python3', '-u', '/tmp/soak.py', '/usr/local/bin/marrow'],
                       check=True, timeout=600)


def main():
    if not __debug__:
        raise SystemExit('Run without Python -O; assertions are required.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', action='store_true', help='build the Mac and both Linux binaries first')
    parser.add_argument('--soak', action='store_true', help='run the 64-round recovery drill on each platform (needs network)')
    parser.add_argument('--release-compiler', type=Path, help='mise-resolved Blood for frozen release exports (tests/release.py)')
    options = parser.parse_args()
    if options.release_compiler and not options.build:
        parser.error('--release-compiler requires --build')
    started = time.monotonic()
    suffix = secrets.token_hex(4)
    if options.build:
        build(suffix, options.release_compiler)
        print(run('python3', ROOT / 'tests/cpu.py', timeout=150).decode().strip())
    for binary in (BIN, ROOT / '.tools/marrow-linux-arm64', ROOT / '.tools/marrow-linux-x64'):
        if not binary.is_file():
            raise SystemExit('Missing binary. Use python3 tests/fleet.py --build first.')
        print('BINARY', binary.name, hashlib.sha256(binary.read_bytes()).hexdigest())
    if options.soak:
        subprocess.run(['python3', '-u', ROOT / 'tests/soak.py', BIN], check=True, timeout=600)
    containers = []
    try:
        for arch, artifact in [('arm64', 'arm64'), ('amd64', 'x64')]:
            name = f'marrow-test-{arch}-{suffix}'
            run('container', 'run', '-d', '--name', name, '--arch', arch, '--cpus', '2', '--memory', '512M', 'ubuntu:24.04', 'sleep', '900')
            containers.append(name)
            binary = ROOT / '.tools' / f'marrow-linux-{artifact}'
            run('container', 'cp', binary, f'{name}:/usr/local/bin/marrow')
            run('container', 'exec', name, 'chmod', '755', '/usr/local/bin/marrow')
            installed = run('container', 'exec', name, 'sha256sum', '/usr/local/bin/marrow')
            assert installed.split()[0].decode() == hashlib.sha256(binary.read_bytes()).hexdigest(), 'installed binary drift'
        with tempfile.TemporaryDirectory() as tmp:
            fleet(Path(tmp), *containers)
        if options.soak:
            soak(containers)
    finally:
        for name in containers:
            remove(name)
    print(f'Finished in {time.monotonic()-started:.1f}s; disposable targets removed')


if __name__ == '__main__':
    main()
