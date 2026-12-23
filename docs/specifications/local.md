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
environment by default. The supervisor collects declared outputs before recording
success. Collection failure changes exit zero to 125. See [fleet](fleet.md).

The supervisor records Start before launching. It captures both output streams
through one pipe and owns the child process group. A cancel request is a marker,
not a signal sent using a stored PID. Whichever the supervisor observes first,
an exit or a cancellation, determines the outcome. Cancel before launch prevents
execution. Otherwise record Cancel, abort and reap the group, then record Fail
to settle Cancelled. On launch error report Failed with exit code 127 unless
writing the diagnostic itself fails (capture failure).

Replace the short ordered event list atomically on each change. Readers replay
it using the pure attempt machine. A CLI disconnect cannot change the attempt.
A supervisor crash or power loss can leave an incomplete record; never
automatically relaunch based on silence. Follow the [persistence barriers](persistence.md)
before granting launch authority; there is no automatic crash recovery.

## Managed environment

For [clean workspaces](fleet.md#managed-environment), replace the detached
supervisor's environment with `PATH=/usr/bin:/bin` and `MARROW_HOME` set to
this worker's absolute state root. Use a distinct internal launch verb. The
supervisor checks the persisted workspace policy against the launch mode
and replaces the workload environment with **only** `PATH=/usr/bin:/bin`.
Use Blood's process environment replacement, not shell commands, global
environment edits or a denylist. A missing or inconsistent clean manifest,
failed lookup or spawn error must not launch via inheritance. Retain the
usual Start/Fail and launch error rules. Manual `run`, `demo`, direct `on`
and inherited workspaces keep the previous behavior.

This limits accidental environment inheritance at exec, **not** the account's
authority. The controller, transport and accepting worker retain their own
environments. Programs and shells may create variables, consult account files,
access the network or disclose data in logs and artifacts. Children inherit
what their parent passes on. No secret redaction, filesystem, descriptor or
process isolation, authenticated delegation or untrusted workload support.

## Bounded capture

For new attempts the supervisor is the only log writer. Before launching,
require an empty regular log open for writing. Stream bytes without
text conversion or whole-log buffering. Allow 8 MiB of combined stdout and
stderr per attempt, inclusive. Before each write check the remaining budget;
write at most the fitting prefix. On the first excess byte stop the process
group and fail with 125, even if the leader already exited zero. Do not collect
outputs. Never rotate or rewrite a prefix. Supervisor launch and collection
diagnostics must fit in full or stay out of the file. No independent writer
may append to it. Check writes, stable file sync and close before success.

Require both pipe EOF and child exit for normal completion. Check cancellation
between bounded reads, during idle waits and after early EOF. A descendant
holding a pipe open can keep an attempt running until cancellation. A hard
stop can discard bytes still in transit; warn readers after cancellation of
started work. Loss of the supervisor closes the reader: further writes can
raise SIGPIPE. Already stored bytes remain, but
neither a complete stream nor termination can be inferred. Workloads requiring
seekable stdout or outliving the supervisor with working stdout are unsupported.

Record v3 adds `issue` (empty normally). Only a recorded failure with code 125
may carry `log_limit`, `log_no_space`, `log_io`, `artifact_limit`,
`artifact_no_space` or `collection_failed`. Distinguish these from commands
returning 125. Report the issue in `inspect`, `doctor` and on stderr for
`logs` and `attach`, never by overwriting command bytes. A capture error
aborts the group. If even the terminal record cannot be written, normal
supervisor-loss rules apply; absence of a diagnosis never establishes success.
Read v1–2 records and their logs as before, without imposing a read limit.
Use matching writers; older supervisors and already running commands retain
the old behavior. This bounds one log, not aggregate history, external files,
processes escaping the group, blocked I/O or a hostile same-account writer.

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
Refuse cancellation of unsupervised work except for the [unpublished
Start](#cancelling-an-unpublished-start) cut below. The workload may outlive
its supervisor: reserve its slot, never signal a stored PID and never launch
a replacement. The protocol does not detect a hung holder or guarantee
that a supervisor starting up will reach its claim.

## Explicit cancellation before claim

`marrow cancel ID` can settle a published, **unclaimed** v3 attempt even if
its submitter died before spawning the supervisor. This is a competing
Cancel event, not a judgment about supervisor liveness. A scheduled command
still goes through the original identity and dispatch checks. No changes to
receipts, keys, reservations or the wire format. Dashboard and console
requests remain marker-only. Diagnosis never triggers cancellation.

Assume the [persistence contract](persistence.md), matching writers and no
rollback, deletion, out-of-band changes or broken locks. A v3 supervisor
must take `supervisor.lock` exclusively **before** reading the record, claim
exclusively and persist Start before any workload effect. Hence an intact
initial record under that lock is positive evidence of no launch. A delayed
supervisor must reject a terminal record, even if it was spawned earlier.

1. For a pending v3 CLI cancellation take the existing admission lock
   exclusively, then try the per-attempt exclusive supervisor lock without
   waiting. Admission serializes with the submitter's spawn-error write,
   duplicate cancels, probes and managed starts. Supervisors never need
   admission. If the supervisor lock is busy, use the normal marker path;
   Start may already have won. Other lock errors fail the operation.
2. Under both locks reread the record. Only settle the exact current v3
   initial encoding: valid program and optional name, empty events, no code,
   elapsed time or issue. Require no claim, an empty regular log and no
   results or staged Start. Refuse inconsistent evidence. A terminal record
   wins; never turn an observed Start, a bare claim, damaged record, legacy
   format or a timeout into a terminal cancellation. Legacy and active requests
   retain their marker semantics; known loss after Start remains an error.
3. Persist the existing v3 `[Cancel]`, code 130, before releasing the locks.
   On failure before rename the attempt can remain pending (a racing
   supervisor may have failed to take the lock), or still start later. A
   failure after rename can leave the terminal outcome visible. Repeating
   cancel and counting this slot as available require a successful re-sync
   of such a record and its directory. A failed re-sync withholds admission.
   No result of `cancel` alone proves that Start lost: inspect events.

The bounded check covers event sequences up to length three and both race
winners at the CLI boundary. It assumes serialized publication, not a proof
of kernel locking, stable storage, workload termination or progress.

## Cancelling an unpublished Start

The old `claimed` directory alone is **not** evidence of nonexecution. A
silent workload with a damaged or reverted event file can look just like
an interrupted startup. Do not recover historical claims. For new v3
attempts use the actual rename source as positive, single-use evidence:

1. Under the exclusive supervisor lock, require no `start-v1.json` sibling
   before claiming. Exclusively create `claimed`, sync the attempt directory
   and handle any early cancel marker as before. Only then exclusively create
   `start-v1.json` (0600), containing exactly the v3 record with Start added.
   Stable-sync and close it. This is staging, **not** an event or authority.
2. Atomically rename that sibling over `attempt.json` and sync the directory
   before launch. Publication consumes the witness in the same operation.
   Never recreate, resume or promote an abandoned stage. No other writer,
   including the submitter's spawn-error path, uses that name. Earlier
   supervisors either reject v3 or take the same lock and cannot pass the
   existing exclusive claim. Older v1–2 attempts retain their previous path.
3. Only explicit CLI cancellation can use the witness. Apply the same pins,
   admission and supervisor locks, reread and pristine-record checks as above.
   Require the existing lock, an empty claim directory, empty regular log,
   no results, and an exact regular staged Start derived from this pending
   record. Any existing cancel marker must be an empty regular file. Re-sync
   the stage and its directory before persisting Cancel/130.
   Retain the claim and unused stage. Duplicate cancel and managed admission
   re-sync the Cancel record as above. A lost reply changes neither the key
   nor the placement. Busy supervisors still own their launch/stop decision.

Crash before staging, short or wrong stage, missing lock, or **any** visible
Start (including a failed directory sync before launch): no such settlement.
A crash with complete stage but failed file sync needs successful re-sync;
any barrier failure stops that operation. Assume the same storage and lock
contract as above, including atomic rename and no rollback. An isolated
reversion of the record after Start cannot restore the consumed stage. This
is not protection from fabricated evidence, coordinated damage, lost writes
on lying storage, hostile changes or replaying an old whole directory. Never
manufacture a stage, remove a claim or infer retry authority from a cancel.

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
