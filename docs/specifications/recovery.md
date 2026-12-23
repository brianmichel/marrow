# Single-authority controller recovery v1

Failure model: one trusted private controller home, an intact local filesystem
with the [dispatch persistence assumptions](persistence.md), and a trusted
operator choosing a new file in a stable private directory outside all homes.
Expect interrupted writes, accidental changes, stale copies and mixed versions.
No hostile writers, authentication of backups, rollback counter, quorum,
remote clone detection or exactly-once effects. A valid older cut can omit an
accepted key. **Never activate a copy**, discard newer bindings, copy node IDs
or infer nonexecution from a missing key. Keep the original authority stopped
for an upgrade drill; quiesce other clients before comparing cuts.

## Backup and upgrade comparison

`marrow backup FILE` takes the existing controller `fleet.lock` shared, without
creating state. Require a roster, take every published receipt and binding in
lexical filename order, and reject unexpected entries (including staging debris)
in either record directory. Absence of either directory means empty, as on
older homes. Reject symlinks, non-files, invalid versions, inconsistent names,
duplicate grants (alias, endpoint or identity), invalid saved decisions and
dangling or multiply assigned bindings. Recompute candidate and selection
from recorded offers, not a new inventory. Legacy v1 receipts have no tag and
cannot back a key. v2 receipts with a tag can be unbound or unconfirmed. An
absent offer ceiling means zero. Preserve the historical destination even
after leave. Require the existing local node ID for a local grant or selected
local receipt; reject changed pins and current remote grants sharing that ID.
Never probe, mint an identity, reconcile or read workload state.

The v1 file is the lowercase SHA-256 of the payload, LF, then the exact UTF-8
Blood JSON encoding of `{version:1, roster, placements, submissions}`. Placements
are receipts and submissions are `{digest, binding}` (key digest, not raw key).
Normalize known fields and legacy defaults; omit source formatting and unknown
fields. Require a canonical round trip on restore. Limit source records together
and the whole file separately to 8 MiB; at most 1,024 receipts, 1,024 bindings and
256 members per roster or plan. These are small-fleet limits, not heap quotas.
Create exclusively, mode 0600, sync file and parent, then read and verify the
result. An error can leave a partial or complete file. Never overwrite, remove
or use that file as evidence of a completed backup; retry with a new name.
Keep copies private: node pins, dispatch tags, digests and task metadata are
sensitive. The digest detects accidental corruption; it is not a signature.

`marrow verify-backup FILE` requires a valid image and an identical normalized
cut of the current controller using the same checks and lock. This can detect
changes since backup, not data already missing at capture, a replaced original
with identical records, or a stale image without the original for comparison.
No worker attempts, supervision, logs, artifacts, capacity, node credentials or
inventory are restored. The drill checks controller compatibility, **not**
permission to downgrade writers or resume from a possibly stale image.

## Isolated restore

`marrow restore FILE` reconstructs and checks the entire index in memory and
reports counts, including unconfirmed placements. No home access or mutation,
no new controller directory, no transport, no live targets. Optional queries:
`lookup KEY`, `explain ID`, or `schedule --key KEY ... -- PROGRAM [ARGS...]`.
The last is replay only: read the supplied input files to compute the same
versioned request fingerprint without caching. Only an exact match yields the
original ID; missing keys, different intent, unsupported operations or an
invalid image fail closed. A historical ID says nothing about execution. An
archive cannot become a controller or worker by pointing `MARROW_HOME` at it.

Finite check: enumerate absent, legacy, tagged unconfirmed and tagged accepted
receipt cuts, absent/present/dangling bindings, and exact versus conflicting
replays.
Compare outcome to the rule that only a bound tagged receipt can answer a
matching replay. This does not model filesystem races or arbitrary JSON.
