# Local console and management UI

Both monitors read version 1–3 records in newest-first order and derive phase
from events. A refresh never changes a selection by position: actions target
the exact ID the operator confirmed. Read failures must not look like successful
completion. Output is untrusted text, not terminal control codes or markup.
Only read the last 16 KiB per preview. The original CLI still streams raw bytes.

The browser server binds IPv4 loopback on an ephemeral port. Require the exact
Host, an OS-random per-process bearer credential on every data and mutation
route, and the local Origin on POST. No CORS, external assets, arbitrary paths
or remote command submission. Never put credentials in a query, log or record.
The launch link carries the credential in the fragment; treat it as sensitive.
Stopping the server revokes it. This is a trusted single-user local tool, not
a cluster API or a substitute for remote authentication.

## Saved fleet and pressure signals

The authenticated `GET /fleet` route and console fleet view read local files
only. No probes, transport, enrollment, reconciliation or policy changes, even
for a local member. Commands shown are for the operator's terminal. The page
connection indicator is about the local dashboard, **not** fleet health.

- Return a view (v1), never serialize a receipt, offer or registration into the
  browser response. Show aliases, endpoint and policy, saved capacity, and
  decision explanations, not identity or dispatch tags, submission bindings,
  credentials, environment or argument vectors. As elsewhere, assume non-secret
  labels, programs, host and file metadata. Log previews can contain sensitive
  workload output and are not redacted.
- Read the current roster and use [health's saved sample rules](fleet.md#pinned-inventory-and-health),
  including alias/endpoint/pin match, batch time, empty managed task and the
  policy **at observation**. Keep today's drain flag separate. No extrapolation
  from missing evidence. Show saved active/slots even above capacity; distinguish
  CPU budget, worker and controller caps, and logical attempt budget (charged,
  reserved and remaining, not volume space). Missing legacy storage stays
  unknown. Report insufficient storage even when drain or load takes priority.
- Missing inventory is not a failed probe. Invalid inventory withholds samples
  but not the roster or placements. Report unreadable receipts among the newest
  32 IDs, not as accepted or unconfirmed. Acceptance is acknowledgement, not
  success; unconfirmed work may already have effects. Check the original ID,
  never suggest retrying. Validate before projecting. Assume trusted intact
  private files and atomic replacement; reads can straddle changes, clocks can
  move, and a failed refresh can leave stale data. No new persistence format.
- Surface [v3 capture and collection issues](local.md#bounded-capture) separately
  from command exit 125. Unknown supervision and lost claims are not outcomes.
  Neither UI performs startup recovery: local cancellation remains marker-only.
  The console fleet view has no task actions; switching views clears confirmation.

Display [supervisor loss](local.md#supervisor-loss) as `unsupervised`, not a
terminal state. Before claim or without lock evidence display `unknown` rather
than inferring failure or progress. Suppress cancellation controls and reject
cancellation with HTTP 409 if an observer finds a claimed attempt without its
supervisor.

Cancel is an idempotent request, not a completion report. Recheck the record
before writing its marker. A demo action starts only a fixed local sample.
Interruption of either UI must leave supervised tasks running.

Read the launch fragment into page memory, then replace the current history
entry with the bare path before fetching data. Never save the bearer in browser
storage, follow API redirects or cache the launch page. Reloading requires
reopening the private link. This cannot erase terminal scrollback, clipboard,
prior browser sync or logs a workload wrote. Keep the link out of task output.
