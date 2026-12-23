#!/bin/sh
# Use only with a disposable, trusted target. Requires Marrow on its PATH.
set -eu
target=${1:?pass container:NAME or ssh:ALIAS}
bin=${2:-./marrow}
remote() { "$bin" on "$target" "$@"; }

id=$(remote run --name 'Literal arguments' -- /usr/bin/printf '%s|%s|%s' 'two words' '$HOME; *' '雪')
test "$(remote attach "$id")" = 'two words|$HOME; *|雪'
remote inspect "$id" | grep -q '"name":"Literal arguments"'
remote status "$id" | grep -q succeeded
remote history | grep -q "$id"

id=$(remote run -- /bin/sh -c 'exit 7')
code=0
remote attach "$id" || code=$?
test "$code" = 7

id=$(remote demo)
remote cancel "$id"
code=0
remote attach "$id" >/dev/null || code=$?
test "$code" = 130
remote status "$id" | grep -q cancelled
printf 'Marrow target smoke test passed: %s\n' "$target"
