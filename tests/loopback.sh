#!/bin/sh
# Internal tests/fleet.py fixture, only inside its disposable Ubuntu builder.
set -eu
case "${1:-}" in marrow-builder-????????) ;; *) exit 2 ;; esac
test "$(hostname)" = "$1" && test -x /work/marrow-arm64 || exit 2
mkdir -p /run/sshd
mkdir -m 700 /root/test-ssh
cd /root/test-ssh
cp /work/marrow-arm64 /usr/local/bin/marrow
ssh-keygen -q -t ed25519 -N '' -f client
ssh-keygen -q -t ed25519 -N '' -f host
printf '[127.0.0.1]:2271 %s\n' "$(cut -d' ' -f1,2 host.pub)" > trusted
printf '%s\n' 'Host loop-test' ' Hostname 127.0.0.1' ' Port 2271' ' User root' ' IdentitiesOnly yes' \
    ' IdentityFile /root/test-ssh/client' ' UserKnownHostsFile /root/test-ssh/trusted' > client.conf
printf '#!/bin/sh\nexec /usr/bin/ssh -F /root/test-ssh/client.conf "$@"\n' > ssh
chmod 700 ssh
printf '%s\n' 'ListenAddress 127.0.0.1' 'Port 2271' 'PidFile /root/test-ssh/pid' \
    'HostKey /root/test-ssh/host' 'AuthorizedKeysFile /root/test-ssh/client.pub' \
    'PermitRootLogin prohibit-password' 'PasswordAuthentication no' 'KbdInteractiveAuthentication no' \
    'DisableForwarding yes' 'UsePAM yes' > server.conf
/usr/sbin/sshd -f /root/test-ssh/server.conf
trap 'read -r server < pid; kill "$server"' EXIT
export PATH=/root/test-ssh:/usr/local/bin:/usr/bin:/bin
export MARROW_HOME=/tmp/control-fleet
mv trusted pinned
if marrow join loop ssh:loop-test 2>/dev/null; then exit 1; fi
test ! -e trusted
test ! -e "$MARROW_HOME/fleet.json"
mv pinned trusted
marrow join loop ssh:loop-test
marrow nodes
printf 'a trusted SSH round trip\n' > input.txt
id=$(marrow schedule --require linux,arm64 --input input.txt --output result.txt -- cp input.txt result.txt)
marrow attach "$id"
marrow fetch "$id" result.txt result.txt
cmp input.txt result.txt
marrow inspect "$id"
sh /work/tests/target.sh ssh:loop-test /usr/local/bin/marrow
printf 'SSH managed artifact round trip passed\n'
