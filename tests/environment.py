"""Managed launch profiles, using only a synthetic environment and a private home."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def check(binary, tmp):
    home = tmp / 'worker'
    # No ambient PATH. Tool discovery must use the requested launch profile.
    marker = 'synthetic-credential-fixture'
    env = dict(MARROW_HOME=str(home), HOME=str(tmp), SSH_AUTH_SOCK=marker,
               AWS_SESSION_TOKEN=marker, MARROW_TEST_VALUE=marker)

    def cli(*args, code=0, request=None):
        body = json.dumps(request).encode() if request else None
        result = subprocess.run([binary, *args], cwd=tmp, env=env, input=body, capture_output=True, timeout=15)
        assert marker.encode() not in result.stdout + result.stderr
        assert result.returncode == code, (args, result.returncode, result.stderr)
        return result.stdout.decode().strip()

    cli('join', 'here', 'local')
    for bad in (['--env', 'unknown'], ['--env', ''], ['--env', 'clean', '--env', 'inherit']):
        cli('schedule', *bad, '--', '/bin/sh', code=1)
    cli('run', '--env', 'clean', '--', '/bin/sh', code=2)
    args = ['--require', 'tool:sh', '--', 'env']
    legacy = json.loads(cli('plan', *args, code=1))
    assert legacy['candidates'][0]['reason'] == 'missing tool:sh'
    assert not legacy['candidates'][0]['offer']['executable']
    clean = ['--env', 'clean']
    plan = json.loads(cli('plan', *clean, *args))
    work = dict(version=2, environment='clean', inputs=[], outputs=[])
    assert plan['workspace'] == work and plan['selected']['alias'] == 'here'
    assert not cli('placements')
    key = ['schedule', '--key', 'exact']
    task = cli(*key, *clean, *args)
    assert cli('attach', task) == 'PATH=/usr/bin:/bin'
    assert json.loads(cli('explain', task))['plan']['workspace'] == work
    assert json.loads((home / task / 'workspace.json').read_bytes()) == work
    assert json.loads(cli('doctor', task, '--json'))['reports'][0]['observation']['issues'] == []
    print('ENV clean probe and launch with no ambient PATH; only the fixed PATH reached env')

    script = tmp / 'probe'
    absent = 'test -z "${MARROW_HOME+x}${HOME+x}${SSH_AUTH_SOCK+x}${AWS_SESSION_TOKEN+x}${MARROW_TEST_VALUE+x}"'
    script.write_text(f"#!/bin/sh\nset -eu\n{absent}\nsh -c '{absent} && printf child' > result\n")
    staged = cli('schedule', *clean, '--input', script, '--output', 'result', '--', './probe')
    cli('attach', staged)
    cli('fetch', staged, 'result', tmp / 'result')
    assert (tmp / 'result').read_text() == 'child'
    inherited = ['--', '/bin/sh', '-c', 'test -n "$MARROW_HOME" && test -n "$AWS_SESSION_TOKEN" && printf inherited']
    original = cli('schedule', '--key', 'old', *inherited)
    assert cli('attach', original) == cli('attach', cli('run', *inherited)) == 'inherited'
    assert cli('schedule', '--key', 'old', '--env', 'inherit', *inherited) == original
    cli('schedule', '--key', 'old', *clean, *inherited, code=1)
    cut = tmp / 'backup'
    cli('backup', cut)
    for prefix in ([], ['restore', cut]):
        assert cli(*prefix, *key, *clean, *args) == task
        cli(*prefix, *key, *args, code=1)
    assert len(cli('placements').splitlines()) == 3
    assert all(marker.encode() not in p.read_bytes() for p in tmp.rglob('*') if p.is_file())
    print('ENV staged script and subprocess, fetched output, v1 and manual inheritance, live and offline key conflicts')

    identity = plan['selected']['identity']
    start = dict(op='start', version=3, id='1-2', identity=identity, dispatch='a' * 48,
                 workspace=work, args=['/bin/sh', '-c', 'exit 1'])
    for change in (dict(identity='b' * 48), dict(dispatch=''), dict(version=2),
                   dict(workspace=dict(work, version=1)), dict(workspace=dict(work, environment='')),
                   dict(requirements=['tool:absent-marrow-tool']), dict(args=['./undeclared'])):
        cli('__fleet', request=dict(start, **change), code=1)
        assert not (home / '1-2').exists()
    active = cli('schedule', *clean, '--', '/bin/sleep', '15')
    assert json.loads(cli('storage'))['reserved_bytes'] == 16 * 1024**2
    cli('cancel', active)
    cli('attach', active, code=130)
    assert json.loads(cli('storage'))['reserved_bytes'] == 0
    print('ENV pin, tag, profile, missing tool and executable checked before reservation; clean cancellation released capacity')

    # Synthetic delayed supervisors must not turn damaged or mismatched evidence into inherited work.
    for i, manifest in enumerate([None, dict(version=1, inputs=[], outputs=[]), dict(version=2), work]):
        ident = f'2-{i}'
        directory = home / ident
        (directory / 'work').mkdir(parents=True)
        (directory / 'output').touch()
        record = dict(version=3, program='/bin/sh', events=[], code=None)
        (directory / 'attempt.json').write_text(json.dumps(record))
        if manifest is not None:
            (directory / 'workspace.json').write_text(json.dumps(manifest))
        verb = '__supervise' if manifest == work else '__supervise-clean'
        cli(verb, ident, '/bin/sh', '-c', 'printf ran > "$1"', 'sh', tmp / 'effect')
        assert json.loads(cli('inspect', ident))['code'] == 127 and not (tmp / 'effect').exists()
    print('ENV missing, malformed and wrong-mode launch evidence did not execute the command')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O')
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1] if len(sys.argv) > 1 else './marrow').resolve(), Path(tmp))
