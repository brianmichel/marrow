#!/bin/sh
# Run the local HTTP boundary checks with curl and a private throwaway history.
set -eu
bin=${1:-./marrow}
MARROW_HOME=$(mktemp -d)
export MARROW_HOME
"$bin" ui > "$MARROW_HOME/link" &
server=$!
cleanup() {
    if [ -n "${id:-}" ]; then "$bin" cancel "$id" || :; fi
    kill "$server" 2>/dev/null || :
    wait "$server" 2>/dev/null || :
    rm -rf "$MARROW_HOME"
}
trap cleanup EXIT
i=0
until grep -q '^http://127.0.0.1:' "$MARROW_HOME/link"; do
    i=$((i + 1))
    test "$i" -lt 50
    sleep 0.1
done
link=$(grep '^http:' "$MARROW_HOME/link")
base=${link%/#*}
printf 'Authorization: Bearer %s\n' "${link#*#}" > "$MARROW_HOME/auth"
request() {
    curl -sS --noproxy '*' --max-time 5 -o "$MARROW_HOME/reply" -w '%{http_code}' "$@"
}
auth() { request -H "@$MARROW_HOME/auth" "$@"; }
post() { auth -H "Origin: $base" -X POST "$@"; }

test "$(request -D "$MARROW_HOME/headers" "$base/")" = 200
grep -qi '^Cache-Control: no-store' "$MARROW_HOME/headers"
grep -q 'Task monitor' "$MARROW_HOME/reply"
grep -Fq "history.replaceState(null, '', location.pathname)" "$MARROW_HOME/reply"
grep -Fq "redirect:'error'" "$MARROW_HOME/reply"
test "$(request "$base/attempts")" = 403
test "$(request "$base/node")" = 403
test "$(request "$base/fleet")" = 403
"$bin" join here local
scheduled=$("$bin" schedule --name 'UI placement' -- true private-argument)
"$bin" attach "$scheduled"
test "$(auth "$base/fleet")" = 200
grep -q '"alias":"here"' "$MARROW_HOME/reply"
grep -q "$scheduled" "$MARROW_HOME/reply"
if grep -q private-argument "$MARROW_HOME/reply"; then exit 1; fi
test "$(auth "$base/node")" = 200
grep -q '"hostname"' "$MARROW_HOME/reply"
test "$(auth -H 'Host: example.org' "$base/attempts")" = 403
test "$(auth -H 'Origin: https://example.org' -X POST "$base/demo")" = 403
test "$(post "$base/demo")" = 201
id=$(tr -d '"' < "$MARROW_HOME/reply")
test "$(auth "$base/attempts")" = 200
grep -q "$id" "$MARROW_HOME/reply"
if grep -q private-argument "$MARROW_HOME/reply"; then exit 1; fi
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
grep -q '"state":"unsupervised"' "$MARROW_HOME/reply"
test "$(post "$base/cancel/1-1")" = 409
test ! -e "$lost/cancel"
printf 'Marrow management UI smoke test passed.\n'
