#!/bin/sh
# Exercise separate CLI processes against one isolated local history.
set -eu
bin=${1:-./marrow}
MARROW_HOME=$(mktemp -d)
export MARROW_HOME
trap 'rm -rf "$MARROW_HOME"' EXIT

id=$("$bin" run --name 'Example command' -- /bin/sh -c 'echo "$1"; sleep 0.2; echo done >&2' sh 'two words; $HOME')
"$bin" attach "$id" > "$MARROW_HOME/attached"
printf '%s\n' 'two words; $HOME' done > "$MARROW_HOME/expected"
cmp "$MARROW_HOME/expected" "$MARROW_HOME/attached"
"$bin" logs "$id" > "$MARROW_HOME/logs"
cmp "$MARROW_HOME/expected" "$MARROW_HOME/logs"
"$bin" status "$id" | grep -q succeeded
"$bin" inspect "$id" | grep -q '"events":\["Start","Succeed"\]'
"$bin" history | grep "$id" | grep -q 'Example command'
"$bin" inspect "$id" | grep -Eq '"elapsed_ms":[0-9]+'
if "$bin" run --name '  ' -- uname 2>/dev/null; then exit 1; fi
if printf '%s' '{"version":1,"args":["__demo"]}' | "$bin" __request 2>/dev/null; then exit 1; fi
if printf '%s' '{"version":2,"args":["history"]}' | "$bin" __request 2>/dev/null; then exit 1; fi

id=$("$bin" run -- /bin/sh -c 'exit 7')
code=0
"$bin" attach "$id" || code=$?
test "$code" = 7
"$bin" cancel "$id"
"$bin" status "$id" | grep -q failed

id=$("$bin" run -- /marrow-missing-command)
code=0
"$bin" attach "$id" > "$MARROW_HOME/error" || code=$?
test "$code" = 127
grep -q 'marrow-missing-command' "$MARROW_HOME/error"

id=$("$bin" run -- /bin/sh -c 'echo started; sleep 10; echo unexpected')
i=0
until "$bin" logs "$id" | grep -q started; do
    i=$((i + 1))
    test "$i" -lt 50
    sleep 0.1
done
"$bin" cancel "$id"
code=0
"$bin" attach "$id" > "$MARROW_HOME/cancelled" || code=$?
test "$code" = 130
test "$("$bin" logs "$id")" = started
"$bin" status "$id" | grep -q cancelled
if "$bin" cancel ../1-2 2>/dev/null; then exit 1; fi
printf 'Marrow local execution smoke test passed.\n'
