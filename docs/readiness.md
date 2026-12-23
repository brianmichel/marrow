# Release gates

**Status: trusted lab only.** A passing smoke suite is not clearance to run
untrusted agents, production secrets or irreplaceable work. Keep each gate
open until the linked evidence covers its failure modes. Changes to the
protocol or runtime require rerunning relevant checks.

| Gate | Evidence so far | Still required |
| --- | --- | --- |
| Dispatch and recovery | [Fleet run](evidence/fleet.md), [submission faults](../tests/submissions.py), [handoff model](../src/target_tests.blood), [startup and supervisor loss](#read-only-diagnosis), [dispatch sync cuts](#dispatch-sync-cuts) | Recovery after startup loss, hung supervisors, power-loss ordering, verified backup and restore, safe operator reconciliation |
| Placement and capacity | [Bounded scheduler](../src/scheduler_tests.blood), [worker ceilings and stale probes](#worker-admission) | Resource pressure, changing CPU quotas, sustained contention and scale tests |
| Replicated control | [Authority boundary](adr/0002-fleet-authority.md) | Model partitions, terms, quorum changes and restart; implement and test replicated state, snapshots and fencing before HA claims |
| Execution and storage | [Verified transfer](specifications/fleet.md), [bounded logs and objects](#bounded-logs-and-objects), [dispatch faults](#dispatch-sync-cuts) | Isolation, aggregate history and workspace limits, retention that preserves live attempts and submission bindings, sustained volume exhaustion and recovery |
| Identity and delegation | Pinned node and dispatch IDs, loopback access controls, [SSH lab transport](specifications/target.md) | Reviewed post-quantum authentication and transport, enrollment, revocation and least-authority agent grants; never substitute random tags for authentication |
| Operations | Local CLI, [diagnosis](#read-only-diagnosis) and [dashboard](specifications/monitor.md) | Fleet health monitoring, clean upgrade/rollback and recovery drills |
| Release and performance | Native Apple Silicon and Linux ARM64, translated Linux x86-64 | Native x86-64 evidence, reproducible build and provenance checks, sustained fault and load runs against [budgets](architecture.md) |

## Minimum checkpoint checks

From a trusted checkout after `mise install` and `mise exec -- blood pkg fetch`:

```sh
mise exec -- blood check
mise exec -- blood lint src/*.blood
mise exec -- blood test --engine native
mise exec -- blood build -o ./marrow
sh tests/smoke.sh ./marrow
sh tests/supervision.sh ./marrow
sh tests/ui.sh ./marrow
python3 tests/submissions.py
python3 tests/doctor.py
python3 tests/admission.py  # requires at least two available CPUs
python3 tests/persistence.py
python3 tests/storage.py
python3 -u tests/fleet.py --build
git diff --check
```

The full fleet harness requires Apple Containers, x86 translation and network
access. Its output identifies the exact binaries tested. Use disposable state;
never corrupt, stop or replace an operator's nodes to exercise a failure path.
Do not report skipped gates as passing. Record the platform, workload, failure
injection, expected result, observed result and remaining limits for each drill.

## Bounded logs and objects

2026-12-23, Blood 0.0.19: [attempt v3 and pipe lifecycle](specifications/local.md#bounded-capture),
[object admission](specifications/fleet.md#object-admission).
`python3 -u tests/fleet.py --build` passed on Apple Silicon macOS 27.2.1,
Ubuntu 24.04 ARM64 and translated Linux x86-64. Both native platforms passed
18 Blood tests. The [bounded checks](../src/persistence_tests.blood) compared
125 two-chunk traces (capacity 0–4, lengths 1–5) to the expected prefix and
first overflow, and 64 object charge cases through the largest unsigned size.

- On both native platforms [CLI tests](../tests/storage.py) retained exactly
  8 MiB of binary output. One excess byte across stdout and stderr stopped a
  command with a pending sleep, kept the prefix, reported `log_limit` and
  prevented collection and fetch. Collection failure at exactly 8 MiB did not
  extend the log. Ordinary exit 125 carried no issue. A larger legacy log was
  readable and a supervisor refused to overwrite it or launch. The [translated
  worker](../tests/fleet.py) returned the same overflow prefix and diagnosis.
- Early EOF and an inherited open pipe both allowed cancellation. After
  [supervisor SIGKILL](../tests/supervision.sh) the earlier prefix remained,
  a surviving command wrote a separate marker and the slot stayed reserved.
  Unlike the earlier direct-file test below, later stdout is not guaranteed.
- A 4 KiB child-only file limit yielded a visible partial log and `log_io`,
  no published input, and a failed partial fetch that a second fetch could
  not overwrite. A sparse abandoned sibling left one 64 KiB charge available:
  one of two concurrent worker stores succeeded. Further input and collection
  failed, with earlier objects, logs, key bindings and verified fetch intact.
- On Linux ARM64 [strace](../tests/persistence.py) injected ENOSPC at each
  of five flushes: log, object file and directory, results file and directory.
  Every case reported failure 125 and `log_no_space` or `artifact_no_space`,
  including after rename. The terminal record itself had room in these cases.

These are per-attempt log and per-home logical object bounds, not quotas on
all disk use. Admission scans the object directory on each miss. No retention
or automatic reclamation. No test filled a real volume, blocked I/O indefinitely,
exhausted inodes, tested a hostile writer or proved durability across power
loss. Native x86-64, sustained pressure and safe recovery remain open.

## Read-only diagnosis

2026-12-23, Blood 0.0.19: [observation rules](specifications/local.md#read-only-diagnosis-and-following-output)
and [worker request v4](specifications/fleet.md#diagnosing-a-placement).
`python3 -u tests/fleet.py --build` passed on Apple Silicon macOS 27.2.1,
Ubuntu 24.04 ARM64 and translated Linux x86-64. Both native platforms passed
16 Blood tests. The [observation table](../src/monitor.blood) compared all
six phases with four evidence cases (unclaimed, missing lock, busy, released).
All 24 combinations preserved events and codes; terminal reports won.

- Linux ARM64 [fault injection](../tests/persistence.py) killed the accepting
  worker at the directory flush after pending rename and before supervisor
  spawn. As expected, no claim or workload effect appeared. `doctor` reported
  `unknown` / `pending` / `unclaimed`, `attach` detached and the node stayed
  full. On both native platforms, [killing a claimed supervisor](../tests/supervision.sh)
  produced `unsupervised` and surviving output, not `failed` or a free slot.
- On both native platforms [CLI tests](../tests/doctor.py) checked exit 125
  for unclaimed and legacy lockless attempts and exit 7 for recorded failure.
  FIFO and symlink logs and FIFO records failed promptly. A malformed receipt
  and a partial reservation did not hide readable records. Missing inputs,
  same-size damaged or absent outputs and invalid or missing results were
  reported separately from success. Report reads left names, inode numbers,
  sizes and modification times unchanged. On macOS a pipe reader paused after
  output began, appended to a 1 MiB log and resumed: `logs` and unsupervised
  `attach` each drained exactly the initial MiB and exited 0 and 125 respectively.
- On macOS the [transport shim](../tests/submissions.py) dropped start before
  and after delivery and changed a dispatch tag. Diagnosis distinguished an
  orphaned receipt, matching record and unverified dispatch without acknowledging
  any. On the [translated worker](../tests/fleet.py), a damaged cache appeared
  in both input and output findings. Stop, restart, missing identity and changed
  identity produced offline, success, invalid identity and identity mismatch
  respectively. Diagnosis did not regenerate the missing identity.
- With a separate Mac transport shim, a controller from `4452344` scheduled
  and attached through a new worker. A new controller diagnosed that receipt.
  Malformed, wrong-ID and phase/code-inconsistent replies yielded `unknown`
  with `invalid_exchange`, not a command outcome.

These are point observations, not recovery. Startup can finish after an observer
leaves. No hung-holder detection, deadline on blocked I/O, concurrent hostile
changes, full-home integrity audit, physical power-loss test or native x86-64
coverage. Scans verify referenced objects and may be expensive for long histories.

## Worker admission

2026-12-23, Blood 0.0.19: [protocol and upgrade order](specifications/fleet.md#worker-owned-admission).
`python3 -u tests/fleet.py --build` passed on Apple Silicon macOS 27.2.1,
Ubuntu 24.04 ARM64 and translated Linux x86-64. Both native platforms passed
15 Blood tests. The [model](../src/scheduler_tests.blood) checked 48 states
and 432 transitions: two CPUs, controller limits 1 and 4, one outstanding
eligible probe each, ceilings auto/1/2, zero to three active attempts including
manual work. The scheduler's offer and admission decisions matched the expected
limits across probes, starts, edits and completions. The model assumes the
lock serializes starts and edits; it does not verify filesystem locking.

- On both native platforms [CLI tests](../tests/admission.py) probed with one
  of two slots busy, then lowered to one. As expected, v1–3 starts with no
  limit or a high limit created no attempt. Lowering below two accepted sleeps
  preserved both; a manual third start still counted until cancellation. The
  original receipt stayed unchanged. Invalid policies blocked offers, starts
  and edits, not inspection. [Supervisor loss](../tests/supervision.sh) kept
  the worker's one slot occupied without a controller cap.
- On Linux ARM64 [sync fault injection](../tests/persistence.py) left the old
  ceiling after pre-rename `ENOSPC` and the new setting visible after directory
  `EIO`. A failed file or directory re-sync withheld the offer or start.
- Two independent Mac controller homes (limits 2 and automatic) raced for a
  two-CPU [Linux x86-64 worker](../tests/fleet.py) capped at one. One sleep
  was accepted, the next plan chose ARM64 and the cap survived a worker restart.
- On macOS, a disposable transport shim paired the current build with a build
  from `f30e6ea`. The older worker rejected a new probe and, when substituted
  after a successful probe, rejected start without a reservation. The older
  controller could start and cancel on a new worker but not exceed its cap.

These checks assume intact private state and matching worker binaries sharing
one home. They do not cover hostile writers, separate homes on one machine,
physical power loss, native x86-64 or sustained contention. The ceiling limits
managed admission, not CPU, memory, descendant processes or operator actions.

## Dispatch sync cuts

2026-12-23, Blood 0.0.19: [ordering rules](specifications/persistence.md),
[writer tests](../src/persistence_tests.blood) and
[CLI fault harness](../tests/persistence.py). `blood show` confirmed that
`std.sys.Fs.write_atomic` is rename-only. `std.sys.Fs.write_durable` with
`.Stable` flushes the staging file before close and rename, then calls
`sync_dir_os`. `std.os.sync_dir_bytes` accepts `EINVAL` and `ENOTSUP`;
[Marrow](../src/persistence.blood) instead checks a directory descriptor
with the same stable flush. `std.os.sync` uses `fsync` on Linux; on macOS
`std.fcntl_or_fsync` tries `F_FULLFSYNC`, falling back to `fsync` when
unsupported. This is the OS contract, not proof of physical persistence.

- macOS 27.2.1 arm64 and Ubuntu 24.04 arm64: 14 native Blood tests passed
  on each, including injected pre-rename `ENOSPC` and post-rename `ENOTSUP`.
  As expected, the former preserved the old record, the latter left the new
  record visible and both failed. A child-only 16-byte file limit prevented
  publication and execution; a subsequent fresh submission ran once.
- `python3 -u tests/fleet.py --build` ran the additional `--trace` cases in
  the disposable Linux ARM64 builder. `strace` injected faults in one Marrow
  process at a time, not its descendants. Each observed `fsync` path prefix
  matched the expected sequence for one key, one local destination, one
  attempt and a shell command appending to a private marker.
- `ENOSPC` at each of nine controller barriers, `EINVAL` at the placement
  directory and `SIGKILL` at the two binding barriers: no start before the
  binding flush succeeded. Before rename, retry could submit once; after
  rename, replay returned the inert binding. Both acknowledgement faults
  reported failure after acceptance; recovery found exactly one launch.
  Failed re-flushes blocked lookup and keyed replay.
- Node ID creation and recovery errors withheld the offer and preserved the
  ID. `EIO` at ten worker admission barriers prevented launch. Reserved IDs
  rejected duplicate start, and confirmation required a flushable matching
  record. Five supervisor cuts covered claim, Start and terminal publication:
  no command before the Start barriers, no second launch after any cut.
- The full fleet run passed on the Mac and both Linux architectures; Linux
  x86-64 was translated, not native. This bounded check does not cover all
  interleavings, real volume exhaustion, device failures, physical power loss
  or repairing an accepted attempt stranded before supervisor claim.
