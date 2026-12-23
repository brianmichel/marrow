# Targeted execution, protocols 1–3 (experimental)

`marrow on container:NAME …` or `marrow on ssh:ALIAS …` invokes a fresh
`marrow __request` process using Apple Containers or OpenSSH. This is an
explicit placement, not a scheduler or a cluster. No Marrow listener is opened.
The target needs the matching binary in PATH. Use only trusted targets: both
transports run as the account they normally use, and raw output is forwarded.

The interactive exception is `on TARGET console`: allocate a terminal and run
only the fixed `marrow console` command. All keystrokes go to that console;
it does not accept additional command arguments. No browser API is tunneled.

Each noninteractive invocation sends a single versioned JSON document on stdin (UTF-8, at
most 64 KiB, EOF terminates it). It contains the original argument vector,
not a shell string. Reject malformed requests, unknown versions, embedded
NULs, nesting, hidden commands and interactive servers before dispatch. The
only permitted operations are run, demo, history, inspect, logs, attach,
status and cancel. The target owns its environment, working directory, record,
output and supervisor. The client inherits stdout/stderr and returns the
transport's exit code. Neither side stores a second copy of command arguments.

Direct `on` uses version 1. Legacy scheduled attempts use version 2 with the
node identity from the placement receipt. Version 3 checks both the node and
the dispatch tag in the target's attempt directory before inspecting, streaming
or cancelling. Reject any mismatch before accessing the attempt. A received command executes locally, never via
another controller's receipt. Discovery, staging, managed launches and output
fetches use the separate [fleet protocol](fleet.md) via `marrow __fleet`.

## Failure model

A request crosses three boundaries: send, target commit, receipt. Explore
loss before each and after receipt. Disconnect before commit may leave no
attempt; after commit it cannot revoke the target's launch. Missing receipt
means unknown, not failed. Never automatically retry. Use history on the
same target to reconcile. A second manual submission is new work and may
repeat side effects. A transport error (including SSH exit 255) can be
indistinguishable from a command exit; inspect the remote record.

SSH requires a known host and noninteractive authentication, a fresh session,
and hybrid post-quantum key exchange. Host and user signatures are still
those of the SSH installation and may be classical. This is an experimental
bridge for trusted labs, **not** production post-quantum identity, delegated
authority, membership, consensus, or an excuse to enable a public endpoint.
