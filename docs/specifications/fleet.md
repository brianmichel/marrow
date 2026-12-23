# Fleet protocols 1–5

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

## Concurrent inventory

Under the controller lock, `health`, `nodes`, `plan` and a fresh `schedule` may
probe up to eight roster entries concurrently. This is a per-refresh bound,
including any SSH algorithm query, not a global quota across controllers.
Use one independent exchange per member; start its transport budget when
served, not while waiting for a permit. Keep the existing per-exchange limits.
A timeout, invalid reply or resource error yields `unavailable` for that
member only. Do not retry, reuse a saved offer or stop at the first success.
Wait for all probes, preserving roster order in snapshots and decisions,
then score the same way regardless of completion order. An empty roster
produces an empty snapshot and no winner.

Assume trusted transports that can be invoked independently. Replies can
arrive in any order; load can change during or after a refresh. No atomic
cross-node snapshot, overall latency bound or promised degree of parallelism.
Only observation overlaps. No new persisted data format.

### Pinned inventory and health

Use fleet request **v5** `probe` with the registered identity and otherwise
v3 probe fields for all registered members. Only explicit `join` uses an
unpinned v3 probe; reject duplicate aliases and endpoints before that call.
Legacy v1/v3 probes can still initialize state, so upgrade workers first and
use matching controllers. No probe fallback. Keep v3 starts. Missing homes,
locks or IDs must not be created by a pinned probe. Read the existing ID under
its lock, with the usual sync barriers, including for pinned attempt access.
Compare before inspection. Take the existing shared admission lock for the
same capability and usage checks as placement. Never repair corrupt evidence.

A v5 probe returns either a v1 reply with one validated offer including
storage, or just one `issue`: `invalid_identity` (including read or sync
failure), `identity_mismatch`, or `invalid_inventory` (including admission,
policy or history errors). No raw worker error or unpinned load. Bad replies
and failed exchanges withhold the offer. Persist only the existing
`unavailable` candidate on failure, not a new decision format.

`marrow health [--json]` takes a shared lock on the existing controller,
validates the roster before contact and reports one current probe per member,
including drained members. No home or roster means empty. Reject an invalid
roster or missing lock on a registered fleet. Use the backup reader's 8 MiB
per-file and 256-member bounds for roster and inventory. Do not write a
snapshot, enroll, start, reconcile, release capacity or change policy. As
with diagnosis, assume intact private storage and trusted transports, not
hostile changes, coordinated corruption or cloned identities.

JSON **version 1**: `version`, `inventory` (`absent`, `ok`, `invalid`),
`ready` (count), `nodes` (roster order). Each row has `alias`, `drained`
(current controller policy), `current` and nullable `last`. Both samples
have `observed_ms` (controller Unix milliseconds), `state`, `issue` (empty
if none), and nullable `active` and `slots`. Current time is completion of
that exchange, successful or not. Last is from the **last saved inventory**
(`nodes`, `plan`, fresh `schedule`), timed at batch completion. Require the
same alias, target and pin. Reevaluate for an empty managed task using the
policy at observation, not old program requirements. A saved failure means
only `unavailable`, not necessarily offline. Absent, unmatched or damaged
history yields null last, never a replacement for a current result.

- `ready`, `drained`, `full` and `storage_limit` follow placement precedence
  with no requested program or files. Load is present only on matching,
  validated offers. Legacy saved offers may lack storage evidence.
- `offline` / `transport_unavailable` includes timeout, connection failure
  or an incompatible worker rejecting v5. Silence is not death.
- `replaced` / `identity_mismatch` means a different ID, not proof of why.
  `unhealthy` with `invalid_identity`, `invalid_inventory` or `invalid_exchange`
  indicates unusable evidence, not a diagnosis of permanent corruption.
  Failures take precedence over drain; the separate policy bit remains visible.

Exit 0 with at least one ready node and no offline, replaced or unhealthy
members or invalid inventory. Exit 2 with the same report on degradation or
no capacity (including empty). Exit 1 on command/controller error, no usable
report. Ignore additional JSON fields within v1. Wall clocks can move;
observations are neither leases nor freshness guarantees. This is not an
integrity scan, execution result or continuous monitor.

### Local placement cost and failure assumptions

Even with a single local member, keep the timed `__fleet` exchanges. A
synchronous worker can block on an identity or admission lock or in filesystem
I/O. A scoped task timeout that still joins the blocked task is not a
substitute. Use the same typed worker, process environment, request and reply
checks as before. After EOF a short initial wait can catch prompt local
worker exit before the ordinary exit poll. Require EOF **and** successful
exit within the original 10-second probe or 60-second start budget. Neither
wait renews the deadline. Abort on exchange failure; do not try again in
process.

Each scan still validates every published record, including older versions,
and samples logs and workspaces only after the corresponding record. Under
the existing lock a single metadata lookup can check both presence and type;
only a missing name means absent. A failed read after observing a file is
an error. No cross-scan cache, skipped Cancel barriers or assumption that
terminal workspaces stop changing. A managed start always makes a separate
observation under exclusive admission, even immediately after a local probe.
No persistence or wire change.

At 256 or more home entries a worker may split its one directory listing
in two under the same lock. The halves visit disjoint attempts; independent checks
and Cancel re-syncs can overlap. Join both before returning, prefer the first
error in listing order, and combine only complete counts with saturating
byte totals. Never sum remaining capacity. At most two readers per worker
exchange (16 across one eight-probe refresh), not a host-wide limit. Use the
serial scan for small listings and single-CPU workers; resample CPU evidence
at the normal admission point regardless of scan width.

## Worker-owned admission

`marrow capacity` reads this worker home's policy; `capacity N` (1–1048576)
sets a ceiling and `capacity auto` restores CPU-based admission. Only the
local CLI edits it, not `join`, `on`, or a fleet request. The worker reports
`offer.cpus` (the [observed CPU budget](#observed-cpu-budget)) and
`offer.ceiling` separately. Zero means automatic. The candidate's `slots` is
the minimum of CPUs, a nonzero ceiling and a nonzero controller `--slots`.
The controller can restrict its own placements, never increase worker capacity.
The stored offer in an older plan or snapshot can omit `ceiling`; preserve
its original CPU-based interpretation. Never use a saved offer as authority.

Serialize edits, managed admission and local attempt publication with the
worker home's `admission.lock`; probes take the shared lock. A probe reserves
nothing. Under the exclusive lock **every** fleet start (including v1 and v2)
rereads policy and counts all published nonterminal attempts, including local,
pending and unsupervised work. Require active < effective slots before
reserving; hold through pending publication. A stale start can fail even
after staging and binding. Do not replan or redispatch. Lowering the ceiling
preserves accepted work, even above the new limit; only terminal outcomes
free slots. Explicit operator `run` and `demo` (including direct `on`) still
bypass the check and may push load above the ceiling. This is admission for
managed attempts in one trusted home, not a process quota or access control.

Use v5 for registered probes and v3 for tagged starts, so a legacy worker cannot silently
ignore a ceiling, even if downgraded between probe and start. Upgrade workers
first; never run an old writer against configured state. A v3 start uses the
v2 dispatch tag and receipt format. Legacy controllers may plan against CPUs
alone but cannot exceed a new worker's ceiling.

## Observed CPU budget

Use Blood's process CPU count on macOS. On Linux this count normally reflects
initial affinity but may be cached or fall back to online CPUs. Under the
admission lock, for **each** probe and managed start, cap it by both the
current `/proc/self/status` `Cpus_allowed_list` count and every visible
cgroup v2 `cpu.max` from the mount root through the worker's own group.
`max` imposes no cap. For each finite quota take whole CPUs (quota divided
by period, rounded down), with a minimum of one slot for fractional nodes.
Never change CPU reporting based on load, worker ceiling or controller cap.
No wire or record change; older decisions keep the original observation.

Support a single unified `/proc/self/cgroup` membership and the conventional
`/sys/fs/cgroup` cgroup2 mount rooted at `/` according to `/proc/self/mountinfo`.
Do not open mount paths from that file. Reject overmounts within the tree,
relative or dot components, control or space characters, symlinks and paths
deeper than 64 components. The global root may lack `cpu.max`; below it,
accept absence only where `cgroup.controllers` does not advertise CPU.
Use **one CPU**, not the host count, on unsupported layouts (including v1
or hybrid), malformed or unreadable evidence, or observed membership change.

Assume genuine kernel files, stable mounts and matching writers. A cgroup
namespace can hide ancestors. Reads are bounded point samples, not atomic
with migration, policy edits or launch. A reduction visible at admission
can refuse a stale start, never revokes accepted work and never triggers a
retry. This does not measure contention, enforce CPU consumption or provide
isolation. Different workers sharing a home may have different limits.

## Attempt storage admission

Each matching worker enforces a **logical 1 GiB admission budget** for attempt
history and workspaces in one home. This is separate from object admission.
Under `admission.lock` scan all attempt ID directories, including unpublished
reservations. Probes and local `marrow storage` take the shared lock. Every
start (including v1–3, explicit `run` and demos) checks under the exclusive
lock before creating the directory and holds it through pending publication.
Offers never reserve capacity. No deletion, history truncation, retry, new
launch authority or change to cancellation, confirmation or keyed replay.

- Charge 256 KiB per directory for control metadata (a fixed allowance, not
  a measurement), the logical log length and the tree below `work`. Charge
  each tree entry at least 4 KiB, including directories and special files;
  count hard-linked names independently and never follow symlinks. A partial
  materialization remains charged after interruption. Without a published
  record no supervisor can start, so there is no future-write reservation.
- For each nonterminal record, even pending or unsupervised, reserve enough
  to bring its log to 8 MiB. For managed work also top up the **aggregate**
  workspace to the requested envelope: every input copy (minimum 4 KiB per
  name, even on cache hits), 8 MiB per declared output and 8 MiB scratch.
  Count only the gap, never subtract excess from another reservation. A new
  start needs the entire allowance, log and applicable envelope. Equality
  fits. Observe the record before sampling files; an intervening completion
  can conservatively retain a reservation. Re-sync prelaunch Cancel as for
  slot admission. A terminal outcome releases only unused headroom.
- Refuse accounting failures, including an unreadable tree, invalid UTF-8
  within it, malformed records or inconsistent active manifests. Active
  managed manifests must include a supported version, its environment policy
  and both file lists (v1 omits the policy). A racing workspace change can
  fail a scan. Recompute from disk after interruption;
  no separate reservation file to expire. `storage` reports JSON v1 in bytes:
  `budget_bytes`, `charged_bytes`, `reserved_bytes`, `remaining_bytes` (zero
  when over). Sums saturate rather than wrap. New offers embed that versioned
  observation as `storage`; insufficient capacity yields `storage_limit`.
  Missing storage in historical offers retains the old slot-only evaluation.
  Upgrade **all** writers: old workers do not enforce this limit.

Assume private intact local state with the persistence and locking contract
above, and trusted workloads without hostile path replacement. Scans cost
history plus tree size, are not atomic with running commands and cannot
constrain actual growth. The envelope is neither a quota nor a sandbox.
Controller records, cache, manual working directories and other writers are
outside this budget. No volume free-space or inode test: ENOSPC can still
prevent even an outcome write. Keep evidence and investigate before retry.

## Deterministic placement

Probe each node for OS, architecture, CPU count, available tools, active
attempts and verified input hits. Keep arguments local until placement. Reject
unreachable, replaced, drained, full, incompatible or missing-tool candidates.
Each task consumes one admission slot. Slots are a concurrency limit, not CPU
isolation. A managed launch rechecks capabilities, remaining slots and input
integrity under the target admission lock before reserving a fresh attempt
directory. Manual local tasks count toward load and bypass fleet slot
admission, but still require attempt storage.

Locality: prefer fewer missing bytes, then lower utilization (active / slots).
Spread: reverse those criteria. Resolve ties by lexical alias, independent of
probe order. Save each candidate's reasons, quantities, policy, input digests
and winning member before dispatch. Plan must not transfer or launch. On lost
receipt keep the controller-generated ID and pinned destination. Never try a
second winner automatically. The target's exclusive directory creation fences
duplicate launches for one ID, not repeated user submissions.

## Managed environment

`plan` and `schedule` accept one `--env clean|inherit`. Omitted or `inherit`
keeps the worker account environment and **exact** workspace v1 encoding.
`clean` requests a v2 workspace with `environment: "clean"`. This policy
carries no variable names or values in the exchange or history.
The manifest already participates in the ordered submission fingerprint,
receipt, offline replay and diagnosis. Switching policies conflicts on the
same key. Do not change the fingerprint for any v1 workspace.

Only v5 pinned probes, v3 tagged starts and v4 tagged diagnoses may carry
v2 workspaces. Require the version and policy to agree; reject unknown
policies, v2 with no policy, or a nonempty policy on v1. An older worker
rejects the unknown manifest version even if substituted between probe and
start. No fallback to inheritance, unpinned requests or redispatch. A failed
probe withholds the offer; a failed start can leave an unconfirmed binding.
Use matching writers; this is not permission to downgrade a worker home.

At probe and again under admission, evaluate **both** `tool:` capabilities
and the program against the requested environment. For clean work, resolve
bare names only in `/usr/bin:/bin` in order, using the same executable check
as for absolute paths. Never search the worker's ambient PATH or workspace.
Absolute executables and declared `./NAME` inputs remain explicit choices.
At [launch](local.md#managed-environment) use an absolute path, not a spawn
routine's implicit search. Availability is a point observation, not a pin
on executable content or an interpreter check. Assume trusted system paths,
programs, transport and worker account as well as intact private state.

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

Use fleet exchange v1 for staging and legacy requests. Tagged fetches use
v2; v2 confirm requires no tag in the request. Legacy scheduled lookups,
cancellation and fetches require a published, untagged attempt. Direct `on`
is explicit operator access.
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
workloads run with the target user's authority. No automatic deletion,
replication, directory transfer or physical power-loss guarantee.

### Object admission

On both controller and worker serialize all object publications (including
plan, transfer, collection, repair and fetch) under `objects.lock` in that
home. Reuse a verified hit without writing. For a miss, reserve the new
object against a fixed 1 GiB budget by scanning `objects` under the lock;
charge every regular entry and the incoming sibling its logical size or
64 KiB, whichever is larger. This caps small-file counts as well as payload.
Count abandoned staging files and the old copy during repair. Reject unreadable
accounting or nonregular entries and refuse excess before staging. Keep the
lock through stable publication. Never evict. After a crash recompute, don't
rely on an in-memory reservation. Existing homes at or above budget retain
read access and verified hits; no new object fits. Upgrade all writers first.

No reservation across a manifest or before execution. An earlier object can
remain after a later failure. A rejected input or transfer stops that operation;
a failed local cache insertion stops fetch before destination creation. Report
a failed destination write; the exclusively created destination may be partial,
never overwrite it. A failed output publication or results write prevents
success and fetch. Distinguish admission refusal from ENOSPC and from a failed
command. This is a logical object budget, not free-space prediction, a quota on
workspaces, history or user files, or protection from arbitrary workload writes.
Assume one private home with intact locks and no outside changes as in
[persistence](persistence.md).

## Diagnosing a placement

A controller scan leaves remote receipts `unknown` (`remote_not_checked`).
Only explicit `doctor ID` may query a remote worker. Use fleet request v4,
`op=diagnose`, ID, pinned identity, dispatch tag (empty only for legacy) and
planned workspace, with the probe transport budget. Return the ID and a typed
observation in the fleet reply. Do not probe, use a cached inventory, create
identity or route again. A local placement uses the same checks in process.
Validate identity and dispatch before disclosing attempt state. An empty tag
cannot match a tagged record. A missing reservation on the pinned worker
means an orphaned receipt **at observation**, not proof that start was never
sent. A mismatched identity/tag or damaged evidence means `unknown`, not an
outcome. No usable connection (`offline`, including transport failure or an
older worker rejecting v4) is distinct from both a missing attempt and a
recorded failure. Never automatically reconcile, release a slot or redispatch.
This adds no persisted format. Both ends must run a matching build.

## Exchange boundaries

Apply the [target assumptions](target.md#transport-boundaries). One invocation
per exchange. Limit the request and fetch reply to 12 MiB each, other replies
to 64 KiB. A conforming worker consumes the request before replying. Never
buffer arbitrary subprocess output while writing, never relay its stderr, and
require EOF, successful exit and strict UTF-8 before decoding. Allow 10 seconds
for probe or diagnosis and 60 seconds for other operations including transfer.
On overflow, timeout or invalid evidence fail closed. Preserve an unconfirmed
binding if start may have been sent. No retry or fallback. Do not interpret an
error as a remote command outcome.

Check known request fields for the operation and version before identity
creation or admission: no foreign fields with non-default values, extra probe
arguments, malformed tags, oversized slot limits, invalid names, arguments,
requirements or manifests. Require a versioned reply with just the expected
payload kind. Check offer dimensions, printable host, portable capabilities
and unique hits drawn from the requested inputs before persisting an offer.
Only admit known diagnosis issue codes and findings for declared files. Check
artifact metadata and expected encoded length before decoding, then verify the
bytes as before. For v5 probes validate the [pinned reply](#pinned-inventory-and-health)
before using any offer. This is semantic validation after typed JSON
decoding, not canonical JSON, a heap quota, or authentication. Metadata
including labels, program paths, hostnames and filenames must be non-secret.
