# Marrow

Marrow is an experimental task orchestrator written in [Blood](https://github.com/anomalyco/blood).
The goal: run work on your own machines, disconnect, and come back to a durable
record of what ran, where, why, and with which inputs and outputs.

**Status:** local execution for trusted commands, with detached supervision,
combined logs, cancellation, a terminal console and a loopback-only web UI.
No remote execution yet.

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

## Try the monitors

```sh
./marrow console
```

Press **d** to start a real 20-second sample. Use **↑/↓** or **k/j** to select
an attempt, **c** then **y** to cancel it, and **q** to leave. Use a terminal
at least 66 columns by 14 rows. Redirected output falls back to `history`.

In another terminal, with the same `MARROW_HOME`:

```sh
./marrow ui
```

Open the private link it prints. Search by program or ID, filter by state,
inspect lifecycle events, pause the output tail, start a demo, or cancel an
attempt. Both monitors preview the last 16 KiB; `logs` prints the full output.
Neither monitor must stay open for tasks to run.

The [dashboard](docs/specifications/monitor.md) and all assets ship inside the
binary. It listens on a random port on `127.0.0.1`. Anyone with the link and
local access can read logs and cancel work. Do not share it or forward the port.
Ctrl-C stops the server and invalidates the link. Arbitrary commands can only
be submitted through the CLI.

## Submit your own command

```sh
id=$(./marrow run -- /bin/sh -c 'for i in 1 2 3 4 5; do echo "tick $i"; sleep 1; done')
./marrow history
./marrow attach "$id"
./marrow inspect "$id"
```

`run` prints an ID and returns immediately. Interrupt `attach` with Ctrl-C to
disconnect without stopping the task. From a different terminal, use `history`
to find the ID, `logs ID` for a snapshot, or `attach ID` to stream from the
beginning and return the command's exit code. `cancel ID` requests a hard stop
of the process group. Check `status ID` for the outcome.

The [local supervisor](docs/specifications/local.md) runs the exact argument
vector in the submitting directory with your environment and no stdin. This is
**not a sandbox**. Use an explicit shell for pipelines. The private history
root defaults to `~/.marrow`; override it with an absolute `MARROW_HOME`.
Records store the executable name, not arguments or environment. Logs can still
contain sensitive data and are not rotated. If a supervisor crashes, the last
record may be stale and `attach` may wait indefinitely; use Ctrl-C to detach.

## Verify

```sh
mise exec -- blood test
mise exec -- blood check
mise exec -- blood lint src/*.blood
sh tests/smoke.sh ./marrow
sh tests/ui.sh ./marrow  # requires curl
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
- [Why the core is deterministic](docs/adr/0001-deterministic-core.md)

Licensed under [Apache-2.0](LICENSE).
