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

## Transport boundaries

Trust the local account, PATH, SSH configuration, known hosts and selected
worker. A subprocess can fail, stall, print diagnostics instead of a reply,
or keep pipes open. Treat connection setup, writing, EOF and child exit as
fallible. Use monotonic budgets, not a fresh timeout per chunk:

- Read one request through EOF in at most 60 seconds on either worker entry
  point. Reject incomplete, oversized or non-UTF-8 documents before dispatch.
- Give `ssh -Q kex` a separate 5 seconds and 64 KiB of UTF-8 stdout. Require
  success and at least one exact supported hybrid name. Pass **only** the
  intersection as `KexAlgorithms`; no defaults, classical retry, shared
  connection, agent/X11 forwarding or local command. No automatic host key
  enrollment or updates. A query is not evidence of the negotiated session.
- Allow 60 seconds for a noninteractive target command. `attach` and terminal
  `console` are intentionally long-lived; bound sending the attach request,
  not following its output. Keep direct stdout and stderr raw. A deadline
  stops the local transport, **not** necessarily a remote command. Check the
  record before acting. These aren't bounds on OS stalls, local storage or
  the total time to visit multiple targets.

A pinned request must never degrade to direct access. Validate the receipt's
node ID, workspace and eligible selected member before routing, including for
legacy placements. Validate attempt IDs, versions and tag shapes before worker
identity access. These checks detect inconsistent records, not coordinated
rewrites or a dishonest peer.

Hybrid key exchange alone does not provide post-quantum **authentication**.
The lab still relies on OpenSSH, trusted configuration and classical host and
user keys. The Apple container and local paths inherit operator authority;
neither is a secure remote channel. No production agent access until reviewed
mutual PQ authentication and transport, enrollment, rotation, revocation,
recovery and scoped grants exist. Do not substitute Blood's unaudited TLS,
random IDs, the dashboard bearer or a classical-only key exchange.
