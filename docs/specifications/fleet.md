# Fleet protocol 1

## Membership and observations

One controller serializes registry changes and placement with an exclusive file
lock. Join probes an explicit target (local, Apple container or SSH) and pins a
random 192-bit identity in that target's private home. Alias, endpoint and ID
must be unique. The identity detects replacement; it does not authenticate a
machine. Trust and authentication are inherited from the local account or
target transport. A clone of a node must not reuse its private state.

Drain excludes new work; resume restores eligibility. Leave revokes placement
without killing existing attempts. History uses pinned receipts, not an alias
lookup. A changed identity fails closed. Nodes are probed on demand; silence is
unavailability, not removal. A snapshot is evidence of a past observation,
not a heartbeat or a reservation. The UI may read saved observations only.

## Deterministic placement

Probe each node for OS, architecture, CPU count, available tools, active
attempts and verified input hits. Keep arguments local until placement. Reject
unreachable, replaced, drained, full, incompatible or missing-tool candidates.
Each task consumes one admission slot. Slots are a concurrency limit, not CPU
isolation. A managed launch rechecks capabilities, remaining slots and input
integrity under the target admission lock before reserving a fresh attempt
directory. Manual local tasks count toward load but bypass fleet admission.

Locality: prefer fewer missing bytes, then lower utilization (active / slots).
Spread: reverse those criteria. Resolve ties by lexical alias, independent of
probe order. Save each candidate's reasons, quantities, policy, input digests
and winning member before dispatch. Plan must not transfer or launch. On lost
receipt keep the controller-generated ID and pinned destination. Never try a
second winner automatically. The target's exclusive directory creation fences
duplicate launches for one ID, not repeated user submissions.

## Data transfer

The versioned fleet exchange uses one bounded JSON request over the existing
trusted transport. Binary payloads are base64, one file per transfer. A manifest
has at most 16 inputs and 16 outputs, at most 8 MiB per file. Only flat portable
names are accepted. An input is a regular file, not a symlink; cache its bytes
by SHA-256 at the controller. Transfer missing digests only. Receivers recompute
both size and digest before atomic publication, including when repairing corrupt
cache entries. Revalidate each input on materialization. Workspaces contain
private copies, never writable links into the store. Only a declared input
used as ./PROGRAM is made executable.

The supervisor captures declared outputs only after exit zero and before
publishing success. A missing, oversized or symlink output fails collection.
Fetch requires a successful attempt and a declared output, verifies returned
bytes and creates a new destination (never overwrites). This is not a sandbox:
workloads run with the target user's authority. No automatic deletion, quotas,
replication, directory transfer or promise of fsync on power loss.
