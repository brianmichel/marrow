# Contended dispatch and recovery drill

## Protocol and failure assumptions

Exercise the [fleet](../specifications/fleet.md), [persistence](../specifications/persistence.md)
and [controller recovery](../specifications/recovery.md) contracts together. No
new wire format, storage format or recovery policy. Use only a disposable
private directory, separate controller homes A and B, and one worker home
capped at one. All three use the same binary on the same platform. Replace
only the transport with a local shim; assume intact private storage, working
locks and a responsive OS. Use synthetic data and commands only.

- Keep the homes across 64 rounds. In each, submit three identical keyed
  requests per controller, with different keys across controllers and rounds.
  Stop the two start messages at a barrier **after** both controllers have
  observed an idle worker and published bindings. Let both through, or drop
  one before delivery. Hold the accepted workload open until both calls end;
  one worker must never accept both starts. Lose the successful reply on
  selected rounds. Distinguish actual rejection at admission from transport
  loss; neither permits automatic retry. Count start messages and effects
  separately, not just successful client exits.
- Check the [submission model](../../src/submission_tests.blood) and
  [worker admission model](../../src/scheduler_tests.blood) predictions:
  repeated identical requests yield the bound ID even on the losing side;
  conflicting intent fails. Only the worker's matching attempt can confirm.
  Race duplicate reconciliations with backup. The shared lock should yield
  a whole cut from before or after acknowledgement; compare only after
  quiescing writes. Replay offline without a home. Never activate a copy.
- Alternate cancellation and successful completion. Check terminal evidence,
  fetched data or refusal, and slot reuse. Keep per-command timeouts and a
  finite workload wait. Abort on a missing barrier, unexpected exit, extra
  launch or inconsistent decision. Log round and fault choice for replay;
  a repeat need not yield the same winner.

This samples real processes and filesystem interleavings, not an enumeration
of schedules or proof of durability. No hostile writers, actual volume
exhaustion, network timing, independent machines or power loss. Never infer
nonexecution from a missing response outside the controlled fixture.

## Repeat

```sh
# One host, Python 3, built Marrow, no network or container runtime:
python3 -u tests/soak.py ./marrow --rounds 4   # one complete fault cycle
python3 -u tests/soak.py ./marrow              # 64 rounds

# Apple Silicon with Apple Containers running, translation and network:
python3 -u tests/fleet.py --build
python3 -u tests/fleet.py --soak
```

The [fleet harness](../../tests/fleet.py) also accepts `--build --soak`.
With `--soak` it runs the [drill](../../tests/soak.py) on the Mac, runs the
ordinary cross-platform demo in disposable Ubuntu 24.04 targets, then
installs Python 3 in those targets for two independent local drills. Each
uses new homes, **not** the worker state from the demo. No new listener.
Linux targets each have two vCPUs and 512 MiB. The harness allows 600 s per
drill, six concurrent CLI callers, 30 s per CLI, 10 s for the start barrier
and at most 299 workload sleeps of 100 ms. A standalone run permits only
4, 16 or 64 rounds. Run without Python optimization; assertions are required.

## Observed 2026-12-23

Product inputs `8b00f57`, mise Blood 0.0.19, disposable source export on
Apple Silicon. `--build` passed in 168.4 s, including 34 native tests each on
macOS and Linux ARM64, Linux ARM64 sync cuts and supervisor loss checks. A
separate `--soak` with those binaries passed in 236.5 s including ordinary
fleet tests, setup and teardown. No reproducible product failure.

| Platform | Drill time | Round p50 / p95 | Stale racing cuts | Final file bytes |
| --- | ---: | ---: | ---: | ---: |
| macOS 27.2.1 ARM64 | 43.72 s | 676 / 776 ms | 11 | 12,080,446 |
| Linux ARM64 | 16.55 s | 257 / 282 ms | 8 | 11,856,245 |
| Linux x86-64 **translated** | 130.83 s | 2,013 / 2,219 ms | 18 | 11,865,223 |

Per platform, across 64 rounds:

- 384 initial client submissions, 128 distinct bindings and 128 start
  messages. Exactly 32 dropped before delivery, 32 rejected as full, 64
  accepted. All 48 lost acceptance replies were reconciled; both concurrent
  confirmations of each losing ID failed. Losing IDs remained bound and
  diagnosed as orphaned. All 128 additional identical submissions returned
  their IDs and 128 changed requests failed. No additional start or effect.
- All 256 backups (two per binding) replayed the matching intent and
  recovered the expected receipt without creating a home. The 48 initial
  pre-confirmation cuts went stale. Of 128 backups racing reconciliation,
  the stale counts above were byte-identical to their initial cuts and
  rejected by `verify-backup`; every other racing cut matched the live
  controller. These counts depend on process scheduling, not a target ratio.
- Exactly 64 worker attempts and 64 marker writes. All 32 cancellations
  returned 130 and prevented fetch; 32 completions returned zero with exact
  4 KiB fetches. The 32 warm rounds reported zero bytes sent. Final diagnosis
  matched all accepted IDs with no issues. Separate Mac fixture mutations
  (duplicate start trace, extra marker, suppressed clean reply) each tripped
  the corresponding assertion in round zero.

Times are monotonic nearest-rank samples of **whole rounds**, including
Python, fault injection, deliberate waits and backup checks on growing
histories. The drill total includes final worker diagnosis; file bytes
sum final regular file sizes, not peak disk or memory. Not comparable
to a scheduler latency budget. Still no native x86-64 evidence, long-lived
resource pressure, hung storage, real partitions or failover testing.
