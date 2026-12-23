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

Cancel is an idempotent request, not a completion report. Recheck the record
before writing its marker. A demo action starts only a fixed local sample.
Interruption of either UI must leave supervised tasks running.
