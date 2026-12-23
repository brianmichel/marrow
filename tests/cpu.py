"""Exercise Linux CPU discovery only inside fresh, single-use Apple Containers."""
import json
from pathlib import Path
import subprocess
import sys


# Run as PID 1 with no bind mounts. Never exec into an existing container or
# run this shell on the host. Only the new container's subtree is delegated.
DRILL = r'''
test $$ = 1
test "$(cat /proc/self/cgroup)" = '0::/'
cat > /usr/local/bin/marrow
chmod 755 /usr/local/bin/marrow
MARROW_HOME=$(mktemp -d)
export MARROW_HOME
cd /sys/fs/cgroup
test "$(cat cpu.max)" = '400000 100000'
mkdir -p team/worker
echo $$ > team/worker/cgroup.procs
test "$(cat /proc/self/cgroup)" = '0::/team/worker'
marrow join here local >/dev/null
# A disabled controller leaves an empty file, not a line with a newline.
test ! -e team/worker/cpu.max
marrow nodes --json
echo +cpu > cgroup.subtree_control
echo '350000 100000' > team/cpu.max
marrow nodes --json
echo +cpu > team/cgroup.subtree_control
marrow nodes --json
taskset -c 1,3 marrow nodes --json
taskset -c 2 marrow nodes --json
echo '400000 200000' > team/worker/cpu.max
marrow nodes --json
id=$(marrow schedule -- sleep 45)
marrow explain "$id" > /tmp/original
marrow plan -- true

# Reduce a limit while a worker is waiting on admission.lock, after its
# initial Blood CPU sample. A stale offer is not authority.
identity=$(cat "$MARROW_HOME/node-id-v1")
for cut in 1 2; do
    exec 9>"$MARROW_HOME/admission.lock"
    flock -x 9
    printf '{"version":3,"op":"start","id":"1-%s","identity":"%s","dispatch":"%048d","limit":1048576,"args":["true"]}' "$cut" "$identity" "$cut" > /tmp/start
    marrow __fleet </tmp/start 9>&- 2>/tmp/error &
    pid=$!
    for i in $(seq 1 100); do
        if readlink /proc/$pid/fd/* | grep -Fxq "$MARROW_HOME/admission.lock"; then break; fi
        test "$i" -lt 100
        sleep .02
    done
    if test "$cut" = 1; then taskset -pc 2 "$pid" >/dev/null; else echo '50000 100000' > team/cpu.max; fi
    flock -u 9
    if wait "$pid"; then exit 1; fi
    grep -q 'admission changed: full' /tmp/error
    test ! -e "$MARROW_HOME/1-$cut"
done
marrow nodes --json
test "$(marrow explain "$id")" = "$(cat /tmp/original)"
echo 'max 100000' > team/cpu.max
marrow nodes --json
next=$(marrow schedule -- true)
marrow attach "$next"
marrow cancel "$id"
marrow attach "$id" || test $? = 130
mkdir 'team/unsupported name'
echo $$ > 'team/unsupported name/cgroup.procs'
marrow nodes --json
'''


def check(binary, arch):
    result = subprocess.run(['container', 'run', '--rm', '-i', '--arch', arch, '--cpus', '4',
                             'ubuntu:24.04', 'sh', '-ec', DRILL], input=binary.read_bytes(),
                            capture_output=True, timeout=60)
    assert result.returncode == 0, (result.stderr[-1000:], result.stdout[-1000:])
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    stale, = [row['candidates'][0] for row in rows if 'candidates' in row]
    assert stale['reason'] == 'eligible' and stale['slots'] == 2 and stale['offer']['active'] == 1, stale
    nodes = [row['nodes'][0] for row in rows if 'nodes' in row]
    assert [node['offer']['cpus'] for node in nodes] == [4, 3, 3, 2, 1, 2, 1, 2, 1], nodes
    assert all(node['slots'] == node['offer']['cpus'] for node in nodes)
    assert [node['reason'] for node in nodes[-3:]] == ['full', 'eligible', 'eligible']
    assert [node['offer']['active'] for node in nodes[-3:]] == [1, 1, 0]
    print(f'CPU {arch}: root, ancestor, affinity and leaf limits; two stale starts refused; recovery accepted')


if __name__ == '__main__':
    if sys.platform != 'darwin' or not __debug__:
        raise SystemExit('Requires macOS, Apple Containers and enabled assertions')
    for arch, name in [('arm64', 'arm64'), ('amd64', 'x64')]:
        check(Path(__file__).resolve().parents[1] / '.tools' / f'marrow-linux-{name}', arch)
