# Marrow

Marrow is an experimental task orchestrator written in [Blood](https://github.com/anomalyco/blood).
The goal: run work on your own machines, disconnect, and come back to a durable
record of what ran, where, why, and with which inputs and outputs.

**Status:** schedule trusted commands across a Mac and Linux machines, or pick
a target explicitly. Marrow checks capabilities and load, transfers missing
inputs, and saves the placement decision. Each target owns its processes,
logs and outputs. One controller, no replication or automatic failover yet.

## Build and run

[mise](https://mise.jdx.dev/) installs the Blood toolchain pinned in
[`mise.toml`](mise.toml) from upstream GitHub releases. From the repository root:

```sh
mise trust ./mise.toml
mise install
mise exec -- blood pkg fetch
mise exec -- blood build -o ./marrow
```

With mise activated in your shell, you can omit `mise exec --`.

For an unsigned local candidate, use the [release checks and rollback guide](docs/specifications/release.md).
They build each platform twice and verify one executable per target. Keep the
manifest digest separately; checksums alone do not authenticate a download.

## Schedule your first task

Start with just this machine. No server, container or configuration file needed.
Run `join` once per node. This example uses a fresh private controller directory.

```sh
export MARROW_HOME="$(mktemp -d)"
./marrow join here local --slots 2
./marrow nodes
./marrow plan --require tool:cp --input README.md --output result.md -- cp README.md result.md
id=$(./marrow schedule --name 'Copy README' --require tool:cp \
  --input README.md --output result.md -- cp README.md result.md)
./marrow attach "$id"
./marrow fetch "$id" result.md "$MARROW_HOME/$id.result.md"
cmp README.md "$MARROW_HOME/$id.result.md"
./marrow explain "$id"
```

`plan` probes nodes and caches inputs locally without transferring or launching.
`schedule` probes again and runs in a fresh directory, **not a sandbox**.
Each refresh probes up to eight nodes concurrently and waits for all results.
A slow node can still delay placement; the first reply does not win. Repeat
`--input PATH` and `--output NAME` for up to 16 files each, 8 MiB per file.
Use distinct flat names (letters, digits, `.`, `_`, `-`). `fetch` verifies
content and refuses to overwrite an existing destination. A storage error can
leave a partial destination; check the exit status and use a new path to retry.

### Limit environment inheritance

By default, managed tasks inherit the **worker account's environment**,
which can include credentials. To start a task with **only** `PATH=/usr/bin:/bin`:

```sh
./marrow plan --env clean --require tool:sh -- sh -c 'uname -m'
id=$(./marrow schedule --env clean --require tool:sh -- sh -c 'uname -m')
./marrow attach "$id"
```

`--env clean` also limits bare program and `tool:` lookup to those directories.
Absolute paths and declared `./PROGRAM` inputs still work. `--env inherit`
is the default; `run` and direct `on` are unchanged. Changing the policy
conflicts on an existing submission key. Upgrade workers first: an older
worker rejects the clean workspace. Marrow never falls back to inheritance.

This prevents accidental inheritance, **not** access to files, network or
other processes as the same user. Programs can set their own variables.
Keep secrets out of arguments, files and logs. See the [launch boundary](docs/specifications/local.md#managed-environment).

### Add machines

To grow the fleet, install a matching `marrow` on each [target](#run-on-a-target),
then register it with `./marrow join arm container:marrow-lab` or
`./marrow join builder ssh:my-host`. Try `--require linux,arm64,tool:git`.
All requirements must match. By default `--policy locality` minimizes missing
input bytes, then busy slots as a fraction of capacity. `--policy spread`
reverses those priorities. Ties go to the first alias alphabetically.

On the worker, run `marrow capacity 2` to cap managed work at two slots in
that `MARROW_HOME`, across all controllers. `marrow capacity` shows the
setting; `marrow capacity auto` restores the CPU-based default. `join --slots`
can only lower the number available to one controller. On Linux, `offer.cpus`
reflects worker affinity and the tightest visible cgroup v2 quota, rounded
down to at least one CPU. [Unsupported or unreadable layouts](docs/specifications/fleet.md#observed-cpu-budget)
fall back to one. The worker checks again at admission. Lowering capacity
never stops accepted work. Explicit `run` and `demo` still count toward load
and can bypass the slot limit, **not** the [storage check](#storage-limits).
Upgrade workers before controllers.

- `nodes --json` refreshes inventory. `drain ALIAS` stops new placements,
  `resume ALIAS` restores them, and `leave ALIAS` removes the member.
- `placements` lists scheduled IDs. `attach`, `logs`, `inspect`, `status` and
  `cancel` follow the recorded destination even after `leave`. `history` stays local.
- An **unconfirmed** dispatch might have started. Inspect the ID before retrying.
  A new submission can repeat side effects.

### Check fleet health

```sh
./marrow health           # compare live checks with the last saved inventory
./marrow health --json    # version 1, including on exit 2
```

`health` contacts each registered member once, including drained nodes. It
never updates the dashboard snapshot, enrolls a worker or starts a task.
Upgrade workers first: an older worker rejecting the pinned probe can look
`offline`. Use `nodes` to save a new observation.

Read `nodes[].current.state` and `issue` first. `ready`, `drained`, `full`
and `storage_limit` describe capacity for an empty managed task, not a
reservation. `offline` means no usable connection, `replaced` means a
different node ID, and `unhealthy` means unusable identity, inventory or
reply evidence. Check the worker and transport; none proves a task failed.
`drained` is also a separate policy flag, even offline.

`current.observed_ms` is when this check finished, in controller Unix
milliseconds. `last` is the previous **saved** observation from `nodes`,
`plan` or a fresh `schedule`, or null. It is never used to fill missing load.
Exit **0** means at least one ready and no reported faults. **2** means
no ready nodes, a failed check or damaged saved inventory; keep the report.
**1** means command or controller error. See the [JSON contract and limits](docs/specifications/fleet.md#pinned-inventory-and-health).
Repeat a ten-member failure demo without network access using
`python3 tests/health.py ./marrow`.

### Recover a lost response

Choose a unique submission key **before** sending work that must not run twice:

```sh
./marrow schedule --key report-001 -- uname -a
id=$(./marrow lookup report-001)
./marrow reconcile "$id"
./marrow status "$id"
```

Within one controller home, repeating the same keyed submission returns the
original ID even if the target is offline. It does **not** indicate success or
redispatch the work. Changing the request, including input contents, is an
error. `lookup` needs neither the inputs nor the network. Use a case-sensitive
portable filename as the key (up to 128 bytes), not a secret. Bindings persist.

`reconcile` checks an unconfirmed dispatch against the original node's stored
attempt and dispatch tag. It never launches a process. If the controller died
just before dispatch, the binding may remain unconfirmed forever. Investigate
before using a fresh key. This protects against duplicate client submissions,
not lost disks, multiple independent controllers or repeated external effects.
Upgrade workers before scheduling with a newer controller; legacy placements
remain readable but lack dispatch tags.

Use a local filesystem that supports file and directory sync. A storage error
can leave a visible binding or an accepted task even when `schedule` exits
nonzero. Check `lookup` and `reconcile` before considering another submission.
See [dispatch persistence and its limits](docs/specifications/persistence.md).

See the [three-node demo and measured results](docs/evidence/fleet.md) and
[fleet protocol](docs/specifications/fleet.md).

### Verify controller history across an upgrade

Pause submissions and membership edits. From the **one original controller**,
use a new file in a private directory outside all Marrow homes:

```sh
cut=$(mktemp -d)/controller.marrow
./marrow backup "$cut"
./marrow restore "$cut"                            # verify and count records in memory
./marrow restore "$cut" lookup report-001          # if previously submitted
./marrow restore "$cut" schedule --key report-001 -- uname -a
./marrow verify-backup "$cut"                      # compare before resuming writes
```

Use the candidate binary for read-only checks of an older home. `restore` is
**offline only**: it can also `explain ID`. Keyed replay reads any supplied
input files but never launches or caches work. Missing or conflicting keys
fail. The backup contains sensitive roster, decision and binding metadata,
not worker state, logs or artifacts. A stale file can omit accepted work;
never start a second controller from a copy or clone a node identity. If
verification fails, preserve both sides and investigate. See the [format,
8 MiB limit and recovery assumptions](docs/specifications/recovery.md).

## Diagnose incomplete work

```sh
./marrow doctor                # local history and receipts; no remote calls
./marrow doctor "$id" --json   # follow this placement to its pinned worker
```

`doctor` checks the record, supervision, log file, workspace and cached
artifacts without changing Marrow state. It never starts, cancels, confirms
or frees work. Remote checks need a matching worker. A scan leaves remote
receipts `remote_not_checked`; use an explicit ID to check one.

- **unknown**: evidence is missing or inconsistent. `unclaimed` may be normal
  startup or a crash before claim. `orphaned_receipt` means no attempt directory
  was found on the pinned worker. Recheck the node and storage before acting.
- **unsupervised**: the supervisor lock was released after claim without a
  terminal record. Check for surviving work and effects on the node. If the
  recorded phase is `pending`, see the narrow cancellation case below.
- **offline**: no usable connection. Check transport and worker version.
- **failed**: a failure was recorded. Review `logs` and `inspect`.

Only the last of these establishes failure. Missing artifacts don't change a
recorded success. Read `reports[].observation` in [JSON version 1](docs/specifications/local.md#read-only-diagnosis-and-following-output)
for `state`, recorded `phase`, `code` and `issues`. Exit zero means the report
was produced, not that the work succeeded. A new submission can repeat effects.

## Try the monitors

```sh
./marrow console
```

Press **d** to start a real 20-second sample. Use **↑/↓** or **k/j** to select
an attempt, **c** then **y** to request cancellation, **f** to toggle the
read-only fleet view and **q** to leave. Use a terminal at least 66 columns by
14 rows. Redirected output falls back to `history`.

In another terminal, with the same `MARROW_HOME`:

```sh
./marrow ui
```

Open the private link it prints. Press **/** to search by task name, program or
ID, then **↑/↓** or **j/k** to navigate. Filter by state, inspect events or JSON,
pause and copy output, start a demo or cancel an attempt. The outcome strip
shows up to 32 recent attempts, newest on the right. Both monitors preview
the last 16 KiB; `logs` prints the full retained log.

Press **f** in the browser for **Fleet**. Use the same navigation keys and
**Enter** to expand a node or one of the last 32 placement decisions. Press
**t** for local tasks. Neither monitor must stay open.

**Fleet reads saved data only.** Compare current drain policy with the state,
busy slots, CPU budget, worker limit, controller cap and attempt space **at the
last sample**. A node can have been ready then and be drained now. The local
connection light does not mean a worker is online. Run `./marrow health` in a
terminal to check now or `./marrow nodes` to save a new sample. Investigate
unconfirmed placements with `./marrow doctor ID` before resubmitting. Monitor
cancellation only requests a stop; [startup recovery](#submit-your-own-command)
requires the CLI.

The [dashboard](docs/specifications/monitor.md) and all assets ship inside the
binary. It listens on a random port on `127.0.0.1`. Anyone with the link and
local access can read logs and cancel work. The page removes the fragment
from the current history entry; reopen the private link after refreshing.
Do not share it, capture it in task logs or forward the port. Ctrl-C stops the
server and invalidates the link. Arbitrary commands can only be submitted
through the CLI.

## Submit your own command

```sh
id=$(./marrow run --name 'Five ticks' -- /bin/sh -c 'for i in 1 2 3 4 5; do echo "tick $i"; sleep 1; done')
./marrow history
./marrow attach "$id"
./marrow inspect "$id"
```

`run` prints an ID and returns immediately. Interrupt `attach` with Ctrl-C to
disconnect without stopping the task. From a different terminal, use `history`
to find the ID, `logs ID` for a snapshot, or `attach ID` to stream from the
beginning and return the command's exit code. `cancel ID` requests a hard stop
of the process group. Check `status ID` for the outcome.

To **cancel**, not retry, use `marrow cancel ID` on the original controller
and check `marrow inspect ID`. Matching workers can settle two startup cuts:

- `unclaimed`: an intact v3 attempt can be [cancelled before claim](docs/specifications/local.md#explicit-cancellation-before-claim)
  even if its supervisor never starts.
- `unsupervised` with recorded phase `pending`: only if the new supervisor
  left an exact [unpublished Start](docs/specifications/local.md#cancelling-an-unpublished-start).
  A bare claim, older writer or partial write is not enough. Never edit the
  directory to make a cancellation pass.

Look for exactly `["Cancel"]` and exit 130. A `Start` means work may already
have had effects. On storage errors or a lost response, check the worker
before repeating `cancel`; the change may be visible despite the error. No
key is released.

The [local supervisor](docs/specifications/local.md) runs the exact argument
vector in the submitting directory with your environment and no stdin. This is
**not a sandbox**. Use an explicit shell for pipelines. The private history
root defaults to `~/.marrow`; override it with an absolute `MARROW_HOME`.
Records store the executable, optional task name (up to 80 bytes), lifecycle
and timing, not arguments or environment. Don't put secrets in task names.
Logs can still contain sensitive data and are not rotated. If a supervisor dies,
its output pipe closes. Work can survive, but further writes can fail or kill
the writer. After claim, `status` and both monitors show **unsupervised**.
`attach` drains available output, warns and exits 125. The workload may still
be running. After Start, Marrow keeps its slot reserved and refuses cancellation
on known supervisor loss. Before claim or without lock
evidence, `attach` allows about two seconds for startup, then warns and exits
125 if supervision is still **unknown**. A hung lock holder can still leave
`attach` waiting; Ctrl-C detaches. Use `doctor ID` to investigate.

### Storage limits

On the worker, `marrow storage` reports the **1 GiB logical attempt budget**
for this `MARROW_HOME`. `charged_bytes` includes retained logs, workspaces
and 256 KiB per attempt directory, even after an interrupted start.
`reserved_bytes` is unused headroom for unfinished work. `remaining_bytes`
is available for admission, **not** free space on the volume.

- Every start needs room for its metadata and an 8 MiB log. Managed starts
  also need 8 MiB scratch, each input copy (at least 4 KiB per name) and
  8 MiB per declared output. `nodes --json` and `plan` show `offer.storage`;
  `storage_limit` means the request would not fit. The worker checks again
  before accepting. Completion releases only unused headroom. Nothing is
  evicted; history, cancellation and keyed lookup remain available.
- New attempts can write **8 MiB combined stdout and stderr**. The next byte
  stops the group, keeps the prefix and fails the attempt with code 125 and
  `log_limit`. No outputs are collected. `logs` and `attach` warn on stderr;
  `inspect` and `doctor` distinguish this from a command returning 125. A
  descendant keeping the output pipe open can delay completion; use `cancel`
  for a hard stop. Cancellation can lose output still in transit.
- Each home admits **1 GiB of cached artifacts**, charging at least 64 KiB per
  file, including staging and the old copy during repair. Verified hits still
  work when full. Marrow refuses new objects with `artifact_limit` rather
  than evicting old ones.
  A task can finish its command but fail collecting outputs. Check `doctor ID`
  and storage before acting; resubmission can repeat side effects.

Upgrade all writers first. [Attempt admission](docs/specifications/fleet.md#attempt-storage-admission)
scans history and workspaces. It is **not a quota or sandbox**: commands can
exceed the estimate, and retained data alone can block further starts. No
automatic reclamation. Keep monitoring physical free space; even with the
[log](docs/specifications/local.md#bounded-capture) and separate
[object](docs/specifications/fleet.md#object-admission) limits a full volume
can prevent recording failure. Never assume incomplete work is safe to repeat.

## Run on a target

Install a matching build of Marrow on the target's PATH. Prefix a command
with `on container:NAME` (Apple Containers) or `on ssh:ALIAS` (OpenSSH):

```sh
target=container:marrow-lab
id=$(./marrow on "$target" run --name 'Remote inventory' -- uname -a)
./marrow on "$target" attach "$id"
./marrow on "$target" inspect "$id"
./marrow on "$target" console
```

`history`, `demo`, `status`, `logs` and `cancel` work the same way. The
console runs on the target through its terminal. The web dashboard stays
local. Commands use the target's account, environment and working directory;
local files aren't copied. Keep the target running. A lost response doesn't
mean the command failed: check target history before resubmitting.

For a disposable Apple Containers target, with a Linux ARM64 build available:

```sh
container run -d --name marrow-lab --arch arm64 ubuntu:24.04 sleep 3600
container cp .tools/marrow-linux-arm64 marrow-lab:/usr/local/bin/marrow
container exec marrow-lab chmod 755 /usr/local/bin/marrow
# Run the commands above. Remove the target and its history when done:
container stop marrow-lab
container rm marrow-lab
```

**SSH is an experimental lab bridge.** Use a known host with noninteractive
login, trusted local SSH configuration and a client/server pair supporting
hybrid key exchange. Marrow refuses classical-only exchange. Host and user
signatures can still be classical. This is not production post-quantum
identity or delegated agent access.

Allow 5 seconds for SSH algorithm discovery, then 10 seconds per fleet probe
or diagnosis and 60 seconds per other exchange. Following `attach` output and
interactive `console` have no total timeout. A transport timeout can leave
work running. Check `doctor`, `lookup` and `reconcile` before retrying.
Fleet calls suppress raw transport stderr; check the trusted target directly
for details. `on` streams raw output, including diagnostics. See [the protocol
and failure model](docs/specifications/target.md).

## Verify

```sh
mise exec -- blood test --engine native
mise exec -- blood check
mise exec -- blood lint src/*.blood
sh tests/smoke.sh ./marrow
sh tests/supervision.sh ./marrow  # kills only its own throwaway supervisor
sh tests/ui.sh ./marrow  # requires curl
python3 tests/console.py # local pseudo-terminal
node tests/browser.mjs   # optional headless Chrome drill; set CHROME to the executable outside macOS
python3 tests/submissions.py  # concurrent clients and lost responses
python3 tests/recovery.py     # legacy controller upgrade and isolated replay
python3 tests/environment.py  # synthetic credentials, child processes and keyed environment policy
python3 tests/transport.py    # SSH policy, reply limits and concurrent probes; requires two CPUs
python3 tests/doctor.py       # missing evidence, damaged files and bounded attach
python3 tests/health.py       # disposable mixed fleet, pinned probes and partial failures
python3 tests/admission.py    # worker limits and stale starts; requires at least two CPUs
python3 tests/persistence.py  # isolated file-size limit; Linux sync faults run in fleet --build
python3 tests/storage.py      # bounded output, partial writes and concurrent attempt/object admission
python3 -u tests/budgets.py   # optional: bounded timings, disposable workers, no remote connections
python3 -u tests/soak.py ./marrow --rounds 4  # optional: local fault and recovery cycle, no network
# Optional, on a running disposable target:
sh tests/target.sh container:marrow-lab ./marrow
# Apple Silicon, Apple container running, x86 translation, Python 3 and network:
python3 tests/fleet.py --build  # build all three binaries and run in disposable containers
python3 tests/fleet.py          # repeat fleet checks with existing binaries
python3 -u tests/fleet.py --soak  # optional: 64 rounds per platform, existing binaries and network
# Optional full-history release drill, new private destination only:
work=$(mktemp -d)
python3 -u tests/release.py build "$work/candidate"
python3 tests/release.py verify "$work/candidate" --sha256 EXPECTED_MANIFEST_DIGEST
```

`blood pkg fetch` installs Blood's `http` and `verify` packages and their locked dependencies.
The [model](src/attempt_tests.blood) enumerates all four events in each of six
reachable states. A conformance test compares the [core](src/attempt.blood)
against that model, including duplicate events and cancellation races.
This check covers only the [single-attempt specification](docs/specifications/attempt.md).
The [replay scenario](docs/specifications/replay.md) separately simulates a
partition and a stale result after a retry; it is not a distributed implementation.

## Direction

One binary per platform, one task model from a laptop to a fleet. Start with
native execution on Apple Silicon macOS and Linux x86-64/ARM64. Broaden Linux
architecture coverage as Blood supports it. Keep the CLI and typed API usable
without authoring configuration files or installing external services.

- [Vocabulary](CONTEXT.md)
- [Architecture and milestones](docs/architecture.md)
- [Release gates and verification commands](docs/readiness.md)
- [CLI and scheduling measurements](docs/evidence/budgets.md)
- [Contended dispatch and recovery drill](docs/evidence/soak.md)
- [Why the core is deterministic](docs/adr/0001-deterministic-core.md)
- [Why fleet membership is separate from consensus](docs/adr/0002-fleet-authority.md)

Licensed under [Apache-2.0](LICENSE).
