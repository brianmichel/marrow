#!/bin/sh
# Kill only the detached supervisor of our own throwaway task, not its workload.
set -eu
bin=${1:-./marrow}
MARROW_HOME=$(mktemp -d)
export MARROW_HOME
trap 'rm -rf "$MARROW_HOME"' EXIT
"$bin" capacity 1
"$bin" join here local
id=$("$bin" schedule --key crash -- sh -c '
    echo "$PPID" > "$MARROW_HOME/parent"
    while [ ! -e "$MARROW_HOME/proceed" ] && [ -d "$MARROW_HOME" ]; do sleep 0.1; done
    echo survived
')
i=0
until test -s "$MARROW_HOME/parent"; do
    i=$((i+1)); test "$i" -lt 50; sleep 0.1
done
read -r supervisor < "$MARROW_HOME/parent"
case "$supervisor" in ''|*[!0-9]*|0|1) exit 1;; esac
ps -p "$supervisor" -o command= | grep -F "${bin##*/} __supervise $id " >/dev/null
"$bin" status "$id" | grep -q running
kill -KILL "$supervisor"
i=0
until "$bin" status "$id" | grep -q unsupervised; do
    i=$((i+1)); test "$i" -lt 30; sleep 0.1
done
"$bin" history | grep "$id" | grep -q unsupervised
"$bin" doctor "$id" --json | grep -q '"state":"unsupervised"'
"$bin" inspect "$id" | grep -q '"events":\["Start"\]'
"$bin" nodes | grep -q full
if "$bin" cancel "$id" 2>/dev/null; then exit 1; fi
test ! -e "$MARROW_HOME/$id/cancel"
# The process survived loss of its supervisor. Never infer a terminal outcome.
touch "$MARROW_HOME/proceed"
i=0
until "$bin" logs "$id" | grep -q survived; do
    i=$((i+1)); test "$i" -lt 30; sleep 0.1
done
code=0
"$bin" attach "$id" > "$MARROW_HOME/out" 2> "$MARROW_HOME/err" || code=$?
test "$code" -eq 125
grep -q survived "$MARROW_HOME/out"
grep -q 'supervisor lost' "$MARROW_HOME/err"
"$bin" status "$id" | grep -q unsupervised
printf 'Supervisor loss detected; surviving work not relaunched, cancelled or marked terminal.\n'
