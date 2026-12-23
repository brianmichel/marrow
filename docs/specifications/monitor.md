# Local console and management UI

Both monitors read version 1 and 2 records in newest-first order and derive phase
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

The authenticated `GET /fleet` route reads local membership, the last saved
probe results and up to 32 placement receipts. It never contacts a target.
An accepted placement means the target acknowledged dispatch, not that the
command succeeded. Task controls operate only on local attempts.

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
