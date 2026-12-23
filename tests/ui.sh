#!/bin/sh
# Run the local HTTP boundary checks with curl and a private throwaway history.
set +x
set -eu
umask 077
bin=${1:-./marrow}
private=$(mktemp -d)
export MARROW_HOME="$private/history"
mkdir "$MARROW_HOME"
id=
"$bin" ui > "$private/link" &
server=$!
cleanup() {
    if [ -n "${id:-}" ]; then "$bin" cancel "$id" || :; fi
    kill "$server" 2>/dev/null || :
    wait "$server" 2>/dev/null || :
    rm -rf "$private"
}
trap cleanup EXIT
i=0
until grep -Eq '^http://127\.0\.0\.1:[0-9]+/#[a-f0-9]{48}$' "$private/link"; do
    i=$((i + 1))
    test "$i" -lt 50
    sleep 0.1
done
base=$(sed -n '/^http:/s|/#.*||p' "$private/link")
sed -n '/^http:/s/.*#//p' "$private/link" > "$private/token"
sed 's/^/Authorization: Bearer /' "$private/token" > "$private/auth"
# Never put a bearer in arguments, shell traces, history, or curl's user config.
no_bearer() {
    result=0
    grep -Frqf "$private/token" "$1" || result=$?
    test "$result" = 1
}
request() {
    status=$(curl -q -sS --noproxy '*' --max-time 5 -D "$private/headers" -o "$private/reply" -w '%{http_code}' "$@") || exit 1
    no_bearer "$private/headers" || exit 1
    no_bearer "$private/reply" || exit 1
    printf %s "$status"
}
auth() { request -H "@$private/auth" "$@"; }
post() { auth -H "Origin: $base" -X POST "$@"; }

test "$(request "$base/")" = 200
grep -qi '^Cache-Control: no-store' "$private/headers"
grep -q 'Task monitor' "$private/reply"
grep -Fq "history.replaceState(null, '', location.pathname)" "$private/reply"
grep -Fq "redirect:'error'" "$private/reply"
test "$(request "$base/attempts")" = 403
test "$(request "$base/node")" = 403
test "$(request "$base/fleet")" = 403
"$bin" join here local
scheduled=$("$bin" schedule --key private-key --name 'UI placement' -- true private-argument)
"$bin" attach "$scheduled"
"$bin" drain here
# The current drain must not rewrite the historical observation or leak either tag.
test "$(auth "$base/fleet")" = 200
grep -q '"alias":"here"' "$private/reply"
grep -q '"drained":true' "$private/reply"
grep -q '"state":"ready"' "$private/reply"
grep -q '"remaining_bytes"' "$private/reply"
grep -q "$scheduled" "$private/reply"
if grep -Eq 'private-argument|private-key|"(identity|dispatch|args|intent)"|[a-f0-9]{48}' "$private/reply"; then exit 1; fi
# One unreadable receipt and a broken sample must not hide the good receipt or block the server.
printf '{' > "$MARROW_HOME/placements/1-9.json"
rm "$MARROW_HOME/inventory.json"
mkfifo "$MARROW_HOME/inventory.json"
test "$(auth "$base/fleet")" = 200
grep -q '"inventory":"invalid"' "$private/reply"
grep -q '"unreadable":1' "$private/reply"
grep -q '"capacity":null' "$private/reply"
grep -q "$scheduled" "$private/reply"
rm "$MARROW_HOME/inventory.json" "$MARROW_HOME/placements/1-9.json"
test "$(auth "$base/node")" = 200
grep -q '"hostname"' "$private/reply"
test "$(auth -H 'Host: example.org' "$base/attempts")" = 403
test "$(auth -H 'Origin: https://example.org' -X POST "$base/demo")" = 403
test "$(post "$base/demo")" = 201
id=$(tr -d '"' < "$private/reply")
test "$(auth "$base/attempts")" = 200
grep -q "$id" "$private/reply"
if grep -Eq 'private-argument|private-key|[a-f0-9]{48}' "$private/reply"; then exit 1; fi
test "$(auth "$base/logs/not-an-id")" = 400
test "$(auth "$base/logs/$id")" = 200
test "$(post "$base/cancel/$id")" = 202
code=0
"$bin" attach "$id" >/dev/null || code=$?
test "$code" = 130
"$bin" status "$id" | grep -q cancelled
# Simulate a claimed attempt after the supervisor lock has been released.
lost="$MARROW_HOME/1-1"
mkdir -p "$lost/claimed"
touch "$lost/supervisor.lock" "$lost/output"
printf '%s' '{"version":2,"program":"true","events":["Start"],"code":null}' > "$lost/attempt.json"
test "$(auth "$base/attempts")" = 200
grep -q '"state":"unsupervised"' "$private/reply"
grep -q 'Check the node for surviving work' "$private/reply"
test "$(post "$base/cancel/1-1")" = 409
test ! -e "$lost/cancel"
no_bearer "$MARROW_HOME"
printf 'Marrow management UI smoke test passed.\n'
