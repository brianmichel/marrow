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
automatically relaunch based on silence. No fsync or crash recovery guarantee.
