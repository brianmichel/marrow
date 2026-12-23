# Local execution

Record v2 adds an optional human-readable name and elapsed milliseconds at
completion. Elapsed time measures the supervisor's work with a monotonic clock,
not the difference between two wall times. IDs remain authoritative. Read v1
records without inventing a name or duration. Names are non-secret labels,
never paths, command arguments or identifiers.

For this prototype a task has one attempt. The CLI reserves a private directory
and publishes a versioned record before spawning a detached supervisor in the
same binary. Only that supervisor may claim the attempt and launch the command.
No queue, shell interpolation, network listener or continuously running daemon.
`run` uses the submitting working directory and environment. `schedule` uses
an attempt-private workspace on the selected node with that account's
environment. The supervisor collects declared outputs before recording
success. Collection failure changes exit zero to 125. See [fleet](fleet.md).

The supervisor records Start before launching. It redirects both output streams
to one file and owns the child process group. A cancel request is a marker,
not a signal sent using a stored PID. Whichever the supervisor observes first,
an exit or a cancellation, determines the outcome. Cancel before launch prevents
execution. Otherwise record Cancel, abort and reap the group, then record Fail
to settle Cancelled. On launch error report Failed with exit code 127.

Replace the short ordered event list atomically on each change. Readers replay
it using the pure attempt machine. A CLI disconnect cannot change the attempt.
A supervisor crash or power loss can leave an incomplete record; never
automatically relaunch based on silence. Follow the [persistence barriers](persistence.md)
before granting launch authority; there is no automatic crash recovery.

## Supervisor loss

Acquire an exclusive per-attempt advisory lock before creating `claimed` and
hold it through the terminal write. For a nonterminal claimed attempt with a
lock file, an observer that obtains a nonblocking shared lock must reread the
record under that lock. A terminal record wins. If still nonterminal, report
`unsupervised` as a live observation, not a new event or exit status. Do not
infer loss from a busy lock, startup before claim, a legacy attempt without a
lock file, or an I/O error. This requires reliable local filesystem locks.

`attach` drains available output and returns 125 with an explicit diagnostic
on loss. `logs` and `inspect` still read the original output and event record.
Refuse cancellation of an attempt known to be unsupervised. The workload may
outlive its supervisor: reserve its slot, never signal a stored PID and never
launch a replacement. The protocol does not detect a hung holder or guarantee
that a supervisor starting up will reach its claim.

## Read-only diagnosis and following output

`doctor [ID] [--json]` observes, never repairs. With no ID scan the union of
local attempt directories (including unpublished reservations) and placement
IDs. Do not contact remote targets during a scan. With one ID follow its
pinned receipt, if present, as described in [fleet](fleet.md#diagnosing-a-placement).
Do not create the home, identity, lock or any marker, rewrite a receipt, send
start, signal a process, or change admission. A report is not a durable
confirmation or an atomic snapshot. Retry observations during publication.

- A valid terminal report wins even without supervisor metadata. Only a
  recorded failure means `failed`. Preserve the recorded phase and code
  separately from the observation. Missing or invalid records mean `unknown`.
- Before `claimed`, report `unknown` with `unclaimed`, even for a visible
  pending record and even if the lock file exists. This covers a crash after
  publication and before claim, **and** normal startup. Never contend with the
  supervisor for the lock before claim. No elapsed time proves loss. A missing
  lock after claim also means `unknown` (including legacy records). After
  claim, use the nonblocking read-only lock check above. A busy lock is not
  proof of progress. `unknown` and `unsupervised` are not events. Published
  nonterminal work continues to occupy a slot.
- For a readable record check for regular output, validate managed manifests
  and verify the local cache against declared inputs and (only on recorded
  success) collected results, including names, sizes and hashes. Artifact or
  log damage does not rewrite the outcome. Check each ID independently; one
  damaged record must not hide others. The JSON document has version 1 and a
  `reports` array. Each item gives ID, nullable acknowledgement, observation
  (`state`, nullable `phase` and `code`, `issues`) and advice. Exit zero means
  a report was produced, not that work succeeded. Omit commands, labels, log
  data, keys, tags and raw errors.
- Open output nonblocking without following links. `logs` reads only the
  length sampled before the first read; `attach` samples the length after
  each observation so a surviving writer cannot starve a final drain. For unknown supervision allow
  20 sleeps of 100 ms for startup, then detach with a warning and exit 125;
  on known supervisor loss detach after the first drain. These are observer
  exits, not command outcomes. Bad files fail instead of waiting on a FIFO.

Assume private local storage and no hostile path replacement. This is not a
watchdog for a wedged lock holder, blocked disk, transport or stdout, nor an
integrity proof against a coordinated rewrite. Do not infer safe retry or
remove a reservation based on any observation.
