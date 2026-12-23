# Dispatch persistence boundaries

Assume one trusted private home per controller or node on a local filesystem
with exclusive creation, atomic sibling rename, reliable advisory locks and
working file **and directory** sync. The operator provisions a stable, readable
parent for the home. No concurrent changes outside Marrow. No migration,
deletion or recovery by relaunch. An older writer does not enforce these barriers.

For a control record: write an exclusive sibling, request stable file sync,
close, rename, then request stable sync of its directory. Also sync the parent
of the home and of newly created state directories before relying on their
entries. Do not skip the barrier because a prior process left a name visible.
Any reported error stops this operation at that boundary. Before rename the
old record stands; after rename the new record can be visible **even on
failure**. Never unlink it to simulate rollback. A killed process may leave
unreferenced staging files or an incomplete reservation.

- Pin the node ID before offering or using it, and the roster before replying
  to an edit. Recheck existing IDs under the creation lock and flush the
  file and directory before use, including after an interrupted creation.
- Under the admission lock, persist `capacity.json` as a required version 1
  and `ceiling` (0 for automatic, otherwise 1–1048576). Absence means automatic
  for fresh and upgraded homes; assume intact storage, not deletion or rollback.
  Never unlink to reset. Reject unreadable, malformed or unknown records; sync
  the visible policy and its directory before using it. A failed edit may
  have taken effect: check `capacity` before proceeding. Existing attempts,
  cancellation and observation of their outcomes do not depend on this file.
- Under the controller lock, persist the unconfirmed placement, then the
  optional submission binding, **then** send start. A receipt alone cannot
  initiate work. Persist acknowledgement before reporting success. If this
  last barrier fails, the task may already have run. Lookup and keyed replay
  validate and re-sync the receipt and binding before returning an ID. Neither
  retries dispatch, even for a binding visible after a failed flush.
- At admission, persist the exclusive attempt directory, managed manifest
  and dispatch tag (when applicable), then the pending record, before spawning
  a supervisor or acknowledging acceptance. Reconciliation flushes the
  validated worker evidence before confirming and persists the acknowledgement
  on the controller. Confirmation means a matching record exists, **not**
  that the supervisor started. A failed pending publication can leave a
  reserved slot and no supervisor. Only [explicit pre-claim cancellation](local.md#explicit-cancellation-before-claim)
  may settle that narrow case, using the same durable record writer. Re-sync
  a visible v3 Cancel-only terminal record and its directory before duplicate
  CLI acknowledgement or treating the slot as available in an offer or start.
- Under the supervisor lock persist the exclusive `claimed` entry, then Start,
  before launching the workload. For a new v3 Start the exclusive sibling is
  `start-v1.json`. Its rename both publishes Start and consumes the only
  [post-claim cancellation evidence](local.md#cancelling-an-unpublished-start).
  An interrupted write can leave a partial sibling; never resume it. Require
  exact bytes and successful file and directory re-sync before using a complete
  sibling for explicit cancellation. Persist subsequent event replacements with
  the same barriers. A failure here need not reach the already detached
  submitter. Neither an incomplete record nor an I/O error authorizes retry.

These are ordering rules for authorization and acknowledgement, not snapshot
isolation for observers. History and monitors can see a whole replacement
before the directory sync completes. New [objects and result manifests](fleet.md#object-admission)
use the staged control writer to surface storage errors. Check file sync on
fresh input copies, fetch destinations and [logs](local.md#bounded-capture)
before reporting success. This does not sync all ancestor entries, re-flush
verified hits or establish a durable snapshot across files. Cancellation
request markers and inventory snapshots are also outside the control-record guarantee.
No physical power-loss proof, recovery from media
failure, protection against lying storage, or exactly-once external effects.
Treat storage errors as requiring investigation, not evidence of nonexecution.
