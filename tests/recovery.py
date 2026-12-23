"""Offline controller restore. Optional --legacy takes b77b2bc and c7bd380 binaries in order."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import tempfile


def partial_write():
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (16, 16))


def snapshot(home):
    return {p: (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in [home, *home.rglob('*')]}


def drill(tmp, binary, legacy):
    home, offline = tmp / 'controller', tmp / 'no-home'
    archive, earlier = tmp / 'backup', tmp / 'earlier'

    def cli(*args, where=home, exe=binary, ok=True, limit=False):
        p = subprocess.run([exe, *args], capture_output=True, timeout=15, cwd=tmp,
                           env=dict(os.environ, MARROW_HOME=str(where)), preexec_fn=partial_write if limit else None)
        assert p.returncode == (0 if ok else 1), (args, p)
        assert ok or not p.stdout, (args, p)
        return p.stdout.decode().strip()

    def restore(*query, path=archive, **kwargs):
        return cli('restore', path, *query, where=offline, **kwargs)

    cli('backup', archive, ok=False)
    assert not home.exists() and not archive.exists()
    first, keyed = legacy or (binary, binary)
    cli('join', 'here', 'local', exe=first)
    old = cli('schedule', '--', 'echo', 'old', exe=first)
    assert cli('attach', old, exe=first) == 'old'
    request = ['schedule', '--key', 'old-binding', '--', 'echo', 'keyed']
    bound = cli(*request, exe=keyed)
    assert cli('attach', bound, exe=keyed) == 'keyed'
    if not legacy:
        # Match both historical writers when the actual old binaries aren't available.
        for task in (old, bound):
            path = home / 'placements' / (task + '.json')
            entry = json.loads(path.read_bytes())
            del entry['plan']['candidates'][0]['offer']['ceiling']
            del entry['plan']['candidates'][0]['offer']['storage']
            if task == old:
                entry['version'] = 1
                del entry['dispatch']
                (home / task / 'dispatch.json').unlink()
            path.write_text(json.dumps(entry))
    saved, = (home / 'submissions').glob('*.json')
    # Recorded by c7bd380 for the exact argv above; catches fingerprint drift.
    assert json.loads(saved.read_bytes())['intent'] == '59b12a5b24f7dee7fa05738cc66ddbed53115db3a199ec74a3b7034ec0ff2814'
    before = snapshot(home)
    cli('backup', earlier)
    cli('verify-backup', earlier)
    assert restore(*request, path=earlier) == bound
    assert snapshot(home) == before
    if legacy:
        # Abort before a candidate write: select the previous binary, never a copied home.
        assert cli('lookup', 'old-binding', exe=keyed) == bound
        assert cli('attach', old, exe=keyed) == 'old' and cli('attach', bound, exe=keyed) == 'keyed'
        assert snapshot(home) == before
        print('ROLLBACK previous reader recovered both outputs and the binding before any new write')
    assert cli(*request) == bound and cli('attach', old) == 'old'
    assert json.loads(cli('explain', old))['version'] == 1
    print('UPGRADE', 'historical writers' if legacy else 'legacy formats', 'untagged history and keyed replay preserved')

    source = tmp / 'input.txt'
    source.write_text('private sample')
    effects = tmp / 'effects'
    new = ['schedule', '--key', 'client-91', '--input', source, '--output', 'out', '--policy', 'spread',
           '--name', 'copy', '--', 'sh', '-c', 'echo once >> "$1"; cp input.txt out', 'sh', effects, 'private-arg']
    task = cli(*new)
    cli('attach', task)
    cli('leave', 'here')
    cli('verify-backup', earlier, ok=False)
    restore('lookup', 'client-91', path=earlier, ok=False)
    before = snapshot(home)
    cli('backup', 'backup')  # relative to cwd, not MARROW_HOME
    cli('verify-backup', archive)
    original = archive.read_bytes()
    assert archive.stat().st_mode & 0o777 == 0o600
    assert all(value not in original for value in (b'private sample', b'private-arg', b'client-91', b'old-binding'))
    assert '3 placements, 0 unconfirmed, 2 bindings' in restore()
    for ident in (task, old, bound):
        assert restore('explain', ident) == cli('explain', ident)
    assert restore(*new) == task and restore(*request) == bound
    restore(*new[:-1], 'different', ok=False)
    source.write_text('changed')
    restore(*new, ok=False)
    source.unlink()
    assert restore('lookup', 'client-91') == task
    for query in (['lookup', 'Client-91'], ['schedule', '--', 'true'], ['schedule', '--key', 'new', '--', 'true'],
                  ['reconcile', task], ['cancel', task], ['join', 'alias', 'local']):
        restore(*query, ok=False)
    assert not offline.exists() and effects.read_text() == 'once\n'
    cli('join', 'clone', 'local', where=archive, ok=False)
    cli('backup', archive, ok=False)
    alias = tmp / 'alias'
    alias.symlink_to(home)
    cli('backup', alias / 'placements' / '1-1.json', ok=False)
    assert archive.read_bytes() == original and snapshot(home) == before
    print('ISOLATION stale cut detected; offline replay after leave, no home, clone, overwrite or second effect')

    bad = tmp / 'bad'
    cli('backup', bad, ok=False, limit=True)
    assert bad.stat().st_size == 16
    restore(path=bad, ok=False)
    bad.unlink()
    bad.symlink_to(archive)
    restore(path=bad, ok=False)
    bad.unlink()
    os.mkfifo(bad)
    restore(path=bad, ok=False)
    bad.unlink()
    with bad.open('wb') as f:
        f.truncate(8388609)
    restore(path=bad, ok=False)
    for data in [original[:-1], original + b'x', b'\xff' * 65, original.replace(b'keyed', b'other') + b'\n']:
        bad.write_bytes(data)
        restore('lookup', 'old-binding', path=bad, ok=False)
    # Exercise validation beyond the checksum with well-formed but inconsistent images.
    for fault in ('version', 'duplicate', 'dangling', 'legacy', 'candidate', 'tag', 'duplicate-key'):
        image = json.loads(original.split(b'\n', 1)[1])
        placement = next(p for p in image['placements'] if p['id'] == task)
        if fault == 'version': image['version'] = 2
        if fault == 'duplicate': image['placements'].append(placement)
        if fault == 'dangling': image['submissions'][0]['binding']['id'] = '0-0'
        if fault == 'legacy': image['submissions'][0]['binding']['id'] = old
        if fault == 'candidate': placement['plan']['candidates'][0]['slots'] += 1
        if fault == 'tag': placement['dispatch'] = ''
        if fault == 'duplicate-key': image['submissions'].append(image['submissions'][0])
        payload = json.dumps(image, separators=(',', ':'), ensure_ascii=False).encode()
        bad.write_bytes(hashlib.sha256(payload).hexdigest().encode() + b'\n' + payload)
        restore('lookup', 'old-binding', path=bad, ok=False)
    print('DAMAGE short write, symlink, FIFO, excess, checksum, schema, binding and placement faults rejected')

    pin, fleet = home / 'node-id-v1', home / 'fleet.json'
    identity = pin.read_text()
    pin.unlink()
    cli('verify-backup', archive, ok=False)
    assert not pin.exists()
    pin.write_text('a' * 48)
    cli('backup', tmp / 'refused', ok=False)
    assert pin.read_text() == 'a' * 48
    pin.write_text(identity)
    member = dict(alias='another', target='ssh:another', identity=identity)
    for path, value in [(fleet, dict(version=1, members=[member])),
                        (fleet, dict(version=1, members=[dict(member, identity='b' * 48),
                                                         dict(member, alias='copy', target='ssh:copy', identity='b' * 48)])),
                        (fleet, dict(members=[])), (saved, dict(version=2, id=bound, intent='0' * 64))]:
        content = path.read_bytes()
        path.write_text(json.dumps(value))
        cli('backup', tmp / 'refused', ok=False)
        path.write_bytes(content)
    extra = home / 'submissions' / '.unfinished'
    extra.touch()
    cli('backup', tmp / 'refused', ok=False)
    assert not (tmp / 'refused').exists()
    extra.unlink()
    cli('verify-backup', archive)
    assert archive.read_bytes() == original and effects.read_text() == 'once\n'
    print('IDENTITY missing, changed, cloned and duplicate pins rejected without regeneration; clean cut reverified')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path, nargs='?', default=Path(__file__).resolve().parents[1] / 'marrow')
    parser.add_argument('--legacy', type=Path, nargs=2)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        drill(Path(tmp), args.binary.resolve(), [p.resolve() for p in args.legacy] if args.legacy else None)
