# Fleet protocols 1 and 2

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

## Lost responses and keyed submission

`schedule --key KEY` binds a case-sensitive portable label in one controller
home. Under the placement lock, look up a digest of the key and compare a
versioned request fingerprint (name, policy, ordered requirements, workspace
manifest and argument vector). Never store raw key or arguments in the binding.
Changing input bytes or intent is a conflict. A match returns the same ID
without probing, choosing, transferring or launching again; local input files
must still be readable. Keys have no automatic expiry. `plan` takes no key.

After staging and before sending start, publish the unconfirmed receipt, then
atomically bind the key. A process interruption between these writes leaves
an inert receipt but no dispatch. After binding, even an interruption before
send cannot authorize a second launch. `lookup KEY` retrieves the ID without
needing the original files. An unconfirmed ID is not proof of execution.

Use fleet exchange v1 for probes, staging and legacy requests. New starts and
fetches require v2 with a random dispatch tag; v2 confirm requires no tag in
the request. Older workers must reject a v2 start rather than launch silently
without storing its tag. Legacy scheduled lookups, cancellation and fetches
require a published, untagged attempt. Direct `on` is explicit operator access.
A tag identifies a dispatch; it is not authentication. The worker stores it
in the exclusively reserved attempt directory before publishing the attempt.
`reconcile ID` asks the pinned target for its stored tag and validates the
attempt record. Only a matching tag upgrades an unconfirmed receipt. Never
send start during reconciliation. Silence, a missing record, a legacy receipt
without a tag, a mismatch or a changed node cannot confirm or revoke work.
Acknowledgement means a worker record exists, not that the process finished.

Use the [persistence barriers](persistence.md) for admission, dispatch and recovery.
Scope: intact private controller and target filesystems, not physical power-loss
proof, malicious targets or replicated controllers. Never
remove bindings to reclaim space or infer it is safe to retry from silence.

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
