"""Build or verify an unsigned, local three-platform Marrow candidate. Never publishes."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
INPUTS = ('package.blood', 'package.lock', 'src')
WRITERS = ('b77b2bcf23a96cbdbc8aa9cd6effe141890b96ee', 'c7bd3809f68df289cf899d292fbdb836aae854cd')
BINARIES = {
    'marrow-linux-arm64': '.tools/marrow-linux-arm64',
    'marrow-linux-x64': '.tools/marrow-linux-x64',
    'marrow-macos-arm64': 'marrow',
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def binary(path, name):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not 64 <= info.st_size < 20_000_000:
        raise ValueError(f'{name}: expected regular binary under 20 MB')
    data = path.read_bytes()
    # Check thin arm64 Mach-O MH_EXECUTE or little-endian 64-bit Linux PIE e_machine.
    if name == 'marrow-macos-arm64':
        valid = data[:8] == bytes.fromhex('cffaedfe 0c000001') and data[12:16] == bytes.fromhex('02000000')
    else:
        machine = 183 if name == 'marrow-linux-arm64' else 62
        valid = data[:7] == b'\x7fELF\x02\x01\x01' and data[16:20] == bytes([3, 0, machine, 0])
    if not valid:
        raise ValueError(f'{name}: unexpected platform header')
    return data


def checksums(directory):
    lines = []
    for name in BINARIES:
        path = directory / name
        data = binary(path, name)
        if stat.S_IMODE(path.lstat().st_mode) != 0o755:
            raise ValueError(f'{name}: expected mode 0755')
        lines.append(f'{digest(data)}  {name}\n')
    return ''.join(lines).encode()


def verify(directory, expected):
    if not stat.S_ISDIR(directory.lstat().st_mode) or set(os.listdir(directory)) != {*BINARIES, 'SHA256SUMS'}:
        raise ValueError('expected exactly three binaries and SHA256SUMS')
    path = directory / 'SHA256SUMS'
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > 1024:
        raise ValueError('invalid manifest file')
    manifest = path.read_bytes()
    if digest(manifest) != expected:
        raise ValueError('manifest does not match trusted digest')
    if manifest != checksums(directory):
        raise ValueError('manifest does not match canonical binary checksums')


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def export(revision, directory):
    directory.mkdir()
    archive = git('archive', '--format=tar', revision, '--', *INPUTS)
    subprocess.run(['tar', '-xf', '-'], cwd=directory, input=archive, check=True)


def compatibility(tmp, compiler, candidate):
    # Keep historical writers out of the installation and exercise only disposable homes.
    writers = []
    for revision in WRITERS:
        tree = tmp / revision
        export(revision, tree)
        for command in [('pkg', 'fetch', '--frozen'), ('check',), ('build', '--release', '--frozen', '-o', './marrow')]:
            subprocess.run([compiler, *command], cwd=tree, check=True)
        writers.append(tree / 'marrow')
    subprocess.run([sys.executable, ROOT / 'tests/recovery.py', candidate, '--legacy', *writers], cwd=tmp, check=True)


def build(destination):
    if os.path.lexists(destination):
        raise ValueError('destination must not exist')
    if git('status', '--porcelain', '--untracked-files=all', '--', 'mise.toml', *INPUTS):
        raise ValueError('commit product inputs and mise.toml first')
    revision = git('rev-parse', 'HEAD').decode().strip()
    for writer in WRITERS:
        try:
            git('cat-file', '-e', writer)
        except subprocess.CalledProcessError:
            raise ValueError(f'full Git history required: missing fixture {writer}') from None
    compiler = Path(subprocess.check_output(['mise', 'which', 'blood'], cwd=ROOT, text=True).strip())
    version = subprocess.check_output([compiler, '--version'], text=True).strip()
    if not version.startswith('blood 0.0.19 '):
        raise ValueError('expected mise Blood 0.0.19')
    print('SOURCE', revision, 'package.lock', digest((ROOT / 'package.lock').read_bytes()))
    print('COMPILER', version, 'sha256', digest(compiler.read_bytes()))
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        os.environ['MARROW_HOME'] = str(tmp / 'unused-home')
        trees = [tmp / 'first', tmp / 'second']
        for tree in trees:
            export(revision, tree)
            # Only tracked harness paths, not arbitrary test data, caches or local credentials.
            (tree / 'tests').mkdir()
            for item in git('ls-files', '--', 'tests/*.py', 'tests/*.sh').decode().splitlines():
                shutil.copyfile(ROOT / item, tree / item)
            print('FLEET', tree.name, 'generic --release --frozen')
            subprocess.run([sys.executable, '-u', 'tests/fleet.py', '--build', '--release-compiler', compiler],
                           cwd=tree, check=True)
        install = tmp / 'install'
        install.mkdir()
        for name, relative in BINARIES.items():
            first, second = [binary(tree / relative, name) for tree in trees]
            if first != second:
                raise ValueError(f'{name}: rebuild differs: {digest(first)} != {digest(second)}')
            print('REPRODUCED', name, len(first), digest(first))
            (install / name).write_bytes(first)
            (install / name).chmod(0o755)
        manifest = checksums(install)
        (install / 'SHA256SUMS').write_bytes(manifest)
        # Rehearse installing just one executable, with no developer PATH or package files.
        local = tmp / 'local'
        local.mkdir()
        candidate = local / 'marrow'
        packaged = install / 'marrow-macos-arm64'
        shutil.copy(packaged, candidate)
        if candidate.read_bytes() != packaged.read_bytes():
            raise ValueError('Mac installation drift')
        env = dict(PATH='/usr/bin:/bin:/usr/sbin:/sbin', HOME=str(tmp), MARROW_HOME=str(tmp / 'unused-home'))
        for test in ('smoke', 'ui', 'supervision'):
            subprocess.run(['sh', ROOT / f'tests/{test}.sh', candidate], cwd=local, env=env, check=True)
        compatibility(tmp, compiler, candidate)
        verify(install, digest(manifest))
        shutil.copytree(install, destination)
        verify(destination, digest(manifest))
        print('REPRODUCED SHA256SUMS', digest(manifest))


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without Python -O; fleet assertions are required.')
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('build').add_argument('directory', type=Path)
    check = commands.add_parser('verify')
    check.add_argument('directory', type=Path)
    check.add_argument('--sha256', required=True, help='independently trusted SHA-256 of SHA256SUMS')
    args = parser.parse_args()
    try:
        if args.command == 'build':
            build(args.directory)
        else:
            verify(args.directory, args.sha256)
            print('VERIFIED SHA256SUMS', args.sha256)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f'release: {error}')
