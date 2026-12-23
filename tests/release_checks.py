"""Exercise release.py through its CLI on throwaway copies; never execute the candidates."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

RELEASE = Path(__file__).with_name('release.py')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(source, expected, tmp):
    def cli(*args, error=None):
        p = subprocess.run([sys.executable, RELEASE, *args], capture_output=True, timeout=5, text=True)
        if error is None:
            assert p.returncode == 0 and expected in p.stdout, p
        else:
            assert p.returncode == 1 and error in p.stderr and not p.stdout, p

    def verify(directory, pin=expected, error=None):
        cli('verify', directory, '--sha256', pin, error=error)

    verify(source)
    directory = tmp / 'copy'
    shutil.copytree(source, directory)
    cli('build', directory, error='destination must not exist')
    verify(directory)
    sums = directory / 'SHA256SUMS'
    original = sums.read_bytes()
    mac = directory / 'marrow-macos-arm64'
    saved = mac.read_bytes()
    extra = directory / 'auth'
    extra.write_text('synthetic fixture')
    verify(directory, error='expected exactly')
    extra.unlink()
    mac.unlink()
    verify(directory, error='expected exactly')
    mac.symlink_to(source / mac.name)
    verify(directory, error='expected regular binary')
    mac.unlink()
    mac.write_bytes(saved)
    mac.chmod(0o644)
    verify(directory, error='expected mode')
    mac.chmod(0o755)
    changed = saved[:-1] + bytes([saved[-1] ^ 1])
    mac.write_bytes(changed)
    verify(directory, error='canonical binary checksums')
    sums.write_bytes(original.replace(sha(saved).encode(), sha(changed).encode()))
    verify(directory, error='trusted digest')
    mac.write_bytes(saved)
    print('PACKAGE missing, extra, linked, non-executable, changed and jointly replaced files refused')

    for malformed in (original[:-1], original + original, original.replace(b'marrow-linux-x64', b'../marrow-linux-x64')):
        sums.write_bytes(malformed)
        verify(directory, sha(malformed), error='canonical binary checksums')
    sums.unlink()
    os.mkfifo(sums)
    verify(directory, error='invalid manifest file')
    sums.unlink()
    sums.write_bytes(original)
    for name in ('marrow-linux-arm64', 'marrow-linux-x64'):
        other = directory / name
        replacement = other.read_bytes()
        mac.write_bytes(replacement)
        sums.write_bytes(original.replace(sha(saved).encode(), sha(replacement).encode()))
        verify(directory, sha(sums.read_bytes()), error='unexpected platform header')
    mac.write_bytes(saved)
    sums.write_bytes(original)
    arm = directory / 'marrow-linux-arm64'
    x64 = directory / 'marrow-linux-x64'
    arm.write_bytes(x64.read_bytes())
    verify(directory, error='unexpected platform header')
    with arm.open('wb') as f:
        f.truncate(20_000_000)
    verify(directory, error='under 20 MB')
    verify(source)
    print('MANIFEST truncation, duplicates, traversal, FIFO, wrong platforms and size boundary refused')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(args.directory.absolute(), args.sha256, Path(tmp))
