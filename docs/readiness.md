# Release gates

**Status: trusted lab only.** A passing smoke suite is not clearance to run
untrusted agents, production secrets or irreplaceable work. Keep each gate
open until the linked evidence covers its failure modes. Changes to the
protocol or runtime require rerunning relevant checks.

| Gate | Evidence so far | Still required |
| --- | --- | --- |
| Dispatch and recovery | [Fleet run](evidence/fleet.md), [submission faults](../tests/submissions.py), [handoff model](../src/target_tests.blood), [startup and supervisor loss](#read-only-diagnosis), [dispatch sync cuts](#dispatch-sync-cuts), [offline controller restore](#offline-controller-restore), [contended recovery](evidence/soak.md), [explicit pre-claim cancellation](#pre-claim-cancellation), [staged Start cancellation](#staged-start-cancellation) | Bare claims and ambiguous startup, recovery after Start, hung supervisors, power-loss ordering, complete worker backup and fenced recovery, safe operator reconciliation |
| Placement and capacity | [Bounded scheduler](../src/scheduler_tests.blood), [worker ceilings and stale probes](#worker-admission), [nested CPU quotas and affinity](#linux-cpu-discovery), [64 one-slot rounds per platform](evidence/soak.md) | Resource pressure, changing limits during execution, longer runs and larger fleets |
| Replicated control | [Authority boundary](adr/0002-fleet-authority.md), [fixed-quorum core and models](#replicated-control-models), [one joint change](#joint-voter-change) | Verify changing configurations across leader replacement, competing histories and restart; implement and test durable state, snapshot installation and target fencing before HA claims |
| Execution and storage | [Verified transfer](specifications/fleet.md), [bounded logs and objects](#bounded-logs-and-objects), [attempt storage admission](#attempt-storage-admission), [dispatch faults](#dispatch-sync-cuts) | Isolation, native free-space checks, enforced workspace limits, retention that preserves live attempts and submission bindings, real volume exhaustion and recovery |
| Identity and delegation | Pinned node and dispatch IDs, loopback access controls, [bounded lab transport](#control-exchanges), [opt-in managed environment](#managed-environment) | Reviewed post-quantum authentication and transport, enrollment, revocation and least-authority agent grants; never substitute random tags for authentication |
| Operations | Local CLI, [fleet health](#fleet-health), [diagnosis](#read-only-diagnosis) and [monitor checks](#saved-fleet-monitors) | Longer fleet monitoring under load, clean upgrade/rollback and recovery drills |
| Release and performance | [Local release checks](#local-release-candidates), [bounded CLI and scheduling measurements](evidence/budgets.md), [local history scans](#local-history-scans), [three-platform fault drill](evidence/soak.md) | Native x86-64 evidence, independent reproducibility, authenticated provenance, sustained fault and load runs against [budgets](architecture.md) |

## Release review — 2026-12-23

**Hold for production.** Product inputs `d75b026`, mise Blood 0.0.19,
macOS 27.2.1 ARM64 and disposable Ubuntu 24.04 ARM64 and **translated**
x86-64. The [minimum checks](#minimum-checkpoint-checks) passed in a fresh
build tree. Check, lint and all 35 native tests passed on both ARM64 platforms,
including the replication, replay, placement and attempt models. The standalone
fleet build took 169.1 s. Smoke, UI, supervisor loss, CLI integration, Linux
sync cuts, loopback SSH and three-target placement and transfer passed. The
[new cancellation path](#pre-claim-cancellation) closes only the unclaimed
startup cut, not the broader dispatch and recovery gate.

A separate `python3 -u tests/fleet.py --soak` with those binaries repeated the
[bounded drill](evidence/soak.md): 64 rounds per platform, 192 accepted
attempts and marker writes, all 144 lost acceptance replies recovered, no
extra starts or effects. Stale backup races: 11 on Mac, 15 Linux ARM64, 22
translated x86-64. These commands waited for an effect before cancellation;
they exercise existing active cancellation, **not** the new pre-launch path.

The [unsigned candidate drill](specifications/release.md) built two fresh
exports of the committed inputs. Both frozen fleet runs passed, all three
pairs matched byte for byte (Mac ARM64 1,499,011 bytes; Linux ARM64 1,466,016;
Linux x86-64 1,773,384). The observed SHA-256 of `SHA256SUMS` was
`ba6266b546ff115bbd9ace86c1eb344a567232da9835846937a7656d1ac42532`.
Offline verification, `shasum`, package rejection tests, installed Mac smoke,
UI and supervision, and historical upgrade and **pre-write only** rollback
passed. One lab and toolchain, not independent builders or a signed release.

On the verified Mac candidate, [20 samples](evidence/budgets.md) gave
process-cold `--help` p50/p95 3.44/6.87 ms and local `plan` 13.02/18.93 ms
with no history, 49.02/57.77 ms with 2,048 successful records. **The 1 ms
local scheduling target is still unmet** end to end. No cancellation-heavy
history in this benchmark. No download timing, daemon, sustained pressure,
physical power loss, hostile workload isolation or reviewed remote identity.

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
python3 tests/recovery.py
python3 tests/environment.py
python3 tests/transport.py  # concurrency check requires at least two available CPUs
python3 tests/doctor.py
python3 tests/health.py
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

## Joint voter change

2026-12-23, Blood 0.0.19. [Protocol and failure assumptions](specifications/replication.md#one-joint-voter-change).
**Simulation only.** Repeat `mise exec -- blood test --engine native -k 'joint change'`.
The minimum checks passed with 55 native tests on both macOS 27.2.1 ARM64
and Ubuntu 24.04 ARM64. `python3 -u tests/fleet.py --build` passed in 226.6 s
with **translated** Linux x86-64. The fleet exercises the single-controller
CLI, not a replicated service.

- [Set oracle and regressions](../src/joint_replication_tests.blood) checked
  1,084 reachable states and compared all 20,751 generated transitions with
  the [per-replica simulation](../src/joint_replication.blood). No double
  winner in term 2 or winner missing a configuration with durable quorum
  support, even without its replies. All 32 subsets of ABCDT matched
  the minimal certificates for each of old ABC, joint and new BCD. T is an
  execution target only. D storing X or acknowledging X alone earned no vote.
- Retained counterexample: after learner catch-up, change only B and D's
  views, then partition AC from BD. D obtained B's vote, A obtained C's;
  deliver C's reply first. **Direct replacement elected both A and D in
  term 2.** With joint rules the same votes elected only A. In another trace
  B learned joint commitment from ABD, then committed the final configuration
  with D. Two delayed copies of C's vote could not elect joint candidate A.
- In disposable Mac builds, removing the catch-up guard allowed B's first
  proposal immediately. Counting an old acknowledgement leaked D's X reply
  into the joint tally. Using only BCD for joint commitment let BD certify
  without an old majority. Each mutation failed conformance; the learner
  regression retains those steps. Trace bits A=1, B=2, C=4, T=8, D=16.

One preselected replacement, one prefix per index, one term-1 proposer and
only A or D campaigning in term 2. No recovery of an incomplete change by a
new leader, conflicting suffixes, crashes in this cut, real storage, network,
progress guarantee or dispatch authority. No automatic promotion or HA.

## Managed environment

2026-12-23, Blood 0.0.19. [Placement and compatibility](specifications/fleet.md#managed-environment),
[launch assumptions](specifications/local.md#managed-environment). The minimum
checks passed, including `python3 -u tests/fleet.py --build` (222.3 s). Both
macOS 27.2.1 ARM64 and disposable Ubuntu 24.04 ARM64 passed 50 native tests.
Linux x86-64 was **translated**.

- The [request table](../src/target_tests.blood) checked 1,344 combinations
  of seven wire versions, three operations, pin and tag presence, four
  workspace versions and four policy strings. Only pinned v5 probes,
  tagged v3 starts and tagged v4 diagnoses accepted clean v2 workspaces.
- On both native platforms the [CLI drill](../tests/environment.py) supplied
  only synthetic values and no PATH. Inherited discovery lacked `sh` and
  `env`; clean discovery found both. `env` printed just `PATH=/usr/bin:/bin`.
  A staged script and nested shell found no fixture credentials, HOME or
  MARROW_HOME and produced a fetched result. Manual and v1 work still
  inherited the fixture. No fixture credential in captured replies or files.
  Changing policy conflicted live and offline. Wrong pins, tags, policies
  and unavailable tools blocked starts. Four delayed supervisor fixtures
  with missing, damaged or mismatched manifests recorded 127 without effects.
- The [fleet drill](../tests/fleet.py) checked clean shell execution and
  pinned diagnosis on translated x86-64. Separately on both Linux targets,
  `/usr/local/bin/marrow` was eligible by name under inheritance and by
  absolute path under clean. Clean discovery and two direct stale starts
  refused its bare name and `tool:marrow` without reservation. In an isolated
  ARM64 container, a shell compared its own detached supervisor's Linux
  environment to just the worker root and fixed PATH.
- On Mac, a separate `git archive` build of `e3efe7d` wrote a v1 workspace,
  key and controller backup. The new reader verified the cut and replayed
  the ID, including with explicit inheritance. The old worker rejected both
  a clean probe and a clean start following a successful new-worker probe.

**Opt-in only.** No protection against same-account access, ambient authority
in the controller, transport or worker, program-created variables or sensitive
output. No agent grants, sandbox, hostile workload or native x86-64 evidence.
Production remains on hold.

## Local history scans

2026-12-23, Blood 0.0.19. [Placement protocol and failure assumptions](specifications/fleet.md#local-placement-cost-and-failure-assumptions).
The minimum checks passed, including `python3 -u tests/fleet.py --build`
(232.7 s), 49 native tests each on macOS 27.2.1 ARM64 and Ubuntu 24.04
ARM64, **translated** Linux x86-64 for the fleet. Mac native tests and the
admission drill also passed with `BLOOD_THREADS=1`.

- [Accounting](../src/storage_tests.blood) compared merging two scans to
  serial accounting for 225 pairs of live floors and byte sizes, including
  saturation. A missing read after a successful stat failed. In a 256-directory
  fixture a Cancel at either end withheld usage on either file or directory
  sync failure. No partial counts. The existing Linux sync cuts still passed.
- On both ARM64 systems the [CLI drill](../tests/admission.py) counted two
  pending attempts across 257 mixed-version records. Damage at both ends
  reported the first path in listing order; fixing only the first still
  refused a start. An exclusive admission lock stalled a local probe: unavailable
  after about ten seconds, no binding. A shared lock then allowed a probe and
  binding but delayed start. Growing a workspace by a sparse GiB before release
  blocked that start. Removing the pad and replaying the key did not launch.
- [Exit checks](../src/target_tests.blood) rejected a reply followed by EOF
  and either delayed exit 7 or a stall. Separately on Mac, holding the shared
  admission lock throughout a real local keyed start caused timeout at 60.045 s.
  No attempt directory; replay returned the original unconfirmed ID.

[Local timings and reproduction](evidence/budgets.md#local-history-2026-12-23):
2,048 successful records with tiny logs and empty workspaces, median Mac
plan 78.87 → 56.61 ms and acceptance 204.09 → 158.03 ms. **Still above 1 ms**
even for empty history. The pure decision alone was about 41 ns. No change
to worker authority or persistence. Two readers can increase instantaneous
I/O; still a full scan per observation, not a snapshot against concurrent
writes. No sustained pressure, real power loss or native x86-64 evidence.

## Saved fleet monitors

2026-12-23, Blood 0.0.19. [View contract and failure assumptions](specifications/monitor.md#saved-fleet-and-pressure-signals).
The minimum checks passed, including `python3 -u tests/fleet.py --build`
(201.1 s). All 45 native tests passed on macOS 27.2.1 ARM64 and disposable
Ubuntu 24.04 ARM64; Linux x86-64 was **translated**.

- [Fleet projection](../src/fleet_view.blood): 24 combinations of drain,
  one to three busy slots against two, storage pressure and matching or
  mismatched identity. Mismatches withheld load. Pressure remained visible
  even when full or drained. [Eight roster cases](../src/health_tests.blood)
  compared the monitor to saved health; only the exact alias, target and pin
  retained the original limits. [Seven exit-125 cases](../src/monitor.blood)
  distinguished all six capture and collection issues from an ordinary exit.
- On both ARM64 platforms [HTTP checks](../tests/ui.sh) exercised a real
  keyed local placement, then drain. Saved state stayed ready. Neither the
  test argument, key nor 48-hex tags appeared in either JSON view. A FIFO
  inventory and one broken receipt withheld capacity and counted one
  unreadable decision without hiding the good one. Known supervisor loss
  still blocked browser cancellation.
- On Mac, `python3 tests/console.py` used a [66 × 14 pseudo-terminal](../tests/console.py).
  Switching to Fleet disarmed a cancellation, ignored demo there and returned
  to the same selected attempt. Log pressure, escaped terminal controls,
  current drain vs saved load and an unreadable local record were visible.
  No additional attempt, cancellation or change to fixture contents or mtimes.
- Repeat the [browser drill](../tests/browser.mjs) from the checkout after
  building: `node tests/browser.mjs "$(mktemp -d)/shots"` (optional new
  screenshot directory; omit the argument to skip capture). Node 26.15.1,
  headless Chrome 159.0.8154.113 over a pipe in a fresh profile. Reviewed
  synthetic desktop (1280 × 900), mobile (390 × 844) and narrow task
  (320 × 700) captures. A five-node fixture showed over-capacity load,
  a missing offer, storage pressure and a new drain. Tested search and row
  navigation, touch disclosure, literal log markup, unconfirmed work,
  focus across an invalid sample, stale warning on a bad roster and recovery.
  The page cleared the launch fragment. Neither transport shim was invoked.

Saved observations can be arbitrarily old. Not a physical phone, screen
reader, clipboard or browser-history audit, secret scanner, hostile input
test or sustained large-history run. Workload output and operator labels can
still disclose sensitive information. Production remains on hold.

## Fleet health

2026-12-23, Blood 0.0.19. [Pinned probes and JSON v1](specifications/fleet.md#pinned-inventory-and-health).
The minimum checks passed, including `python3 -u tests/fleet.py --build`
(204.6 s). All 43 native tests passed on macOS 27.2.1 ARM64 and Ubuntu
24.04 ARM64. Linux x86-64 was **translated**.

- The [health table](../src/health_tests.blood) checked 48 combinations of
  drain, load, storage and six probe outcomes. Only matching offers exposed
  load. Eight alias/endpoint/pin combinations linked only the exact match to
  an older sample, retaining its earlier policy. The [wire table](../src/target_tests.blood)
  checked 147 version/operation/tag cases and separately rejected missing
  pins, mixed success and failure replies, and unknown issue codes.
- On both ARM64 platforms `python3 tests/health.py` exercised a local member
  and nine shim targets. A previous plan with an absent program showed ten
  basic ready observations. One live check returned exit 2 with one ready,
  one drained, one full, one offline despite drain, one replaced and five
  unhealthy (missing ID, corrupt policy, malformed reply, absent home,
  missing admission lock). One pinned probe per target, no retry. File
  contents, inodes and mtimes were unchanged. A FIFO, damaged JSON and bad
  timestamps withheld saved evidence without hiding the live result. Invalid
  rosters and a missing controller lock blocked contact. [Transport checks](../tests/transport.py)
  distinguished invalid exchanges from exit failure and a 10-second stall.
  On Mac a separate check waited on an exclusive fleet lock and refused
  symlink and 8 MiB + 1 inventory files, FIFO worker locks and 257 members.
- The [fleet run](../tests/fleet.py) showed the translated worker full,
  offline after stop with a previously ready sample, and ready on restart
  despite a saved failure. After removing its ID, health, `nodes`, pinned
  inspection and planning left the ID absent. Explicit join from a different
  controller produced a replacement; the original pin still blocked access.
  Separately on Mac, built `0303de2` from `git archive` and used a disposable
  transport shim: that worker rejected v5, reported offline even with a valid
  ID and did not reinitialize a missing ID. A matching worker then reported
  `invalid_identity`, and ready after restoring the fixture ID.

Point samples, not a heartbeat, atomic snapshot, full integrity audit or
retry authority. No overall deadline across nodes or controller lock wait,
hostile-peer coverage, WAN, sustained pressure or native x86-64. Legacy
unpinned probes can still initialize identity. Production remains on hold.

## Linux CPU discovery

2026-12-23, Blood 0.0.19. [Policy and limits](specifications/fleet.md#observed-cpu-budget).
The minimum checks passed, including `python3 -u tests/fleet.py --build`
(194.9 s), 40 native tests each on macOS 27.2.1 ARM64 and Ubuntu 24.04
ARM64. Linux x86-64 was **translated**.

- `blood show std.os.cpu_count std.rt.cpu_count std.rt.affinity_cpus` showed
  a cached process count using affinity or online CPUs. Before the change,
  ARM64 `taskset` masks `2` and `1,3` yielded one and two CPUs, but a one-CPU
  group under a four-CPU root still reported four. Narrowing affinity on a
  worker already waiting to admit a second task allowed that start. On Mac,
  three new probes reported 18 CPUs (`sysctl hw.logicalcpu`) even with a
  worker ceiling of one and controller limit of two.
- [In-memory kernel fixtures](../src/cpu_tests.blood) checked 192 combinations:
  four quotas at each of three levels, six allowed CPUs and three runtime
  counts. Missing controller evidence, symlinks, malformed lists and quotas,
  unsafe membership, hybrid and overmounted trees fell back to one. The
  [two-controller model](../src/scheduler_tests.blood) now includes quota
  cuts and restoration (one or two CPUs, 96 states, 1,056 transitions).
- [Disposable CLI drill](../tests/cpu.py), once in the fleet build and three
  additional runs per Linux architecture: a new four-CPU Apple Container
  with `/team/worker` reported four with delegation off, three under a 3.5-CPU
  parent with and without leaf delegation, two and one with sparse and single
  affinity, then two with a 400000/200000 leaf. The first implementation
  misread a real zero-byte `cgroup.controllers` as damaged; the fixture and
  drill now retain this case. With one sleep active and a second slot offered,
  reduced worker affinity to one and then, on a separate v3 start, lowered
  the parent quota to half a CPU while each worker waited on admission.
  Both returned `full` without reserving an ID. The original receipt remained
  unchanged. Restoring the parent allowed a fresh start. A cgroup name with
  a space yielded the documented one-CPU fallback.

One observation per offer or admission, not continuous enforcement. No
coverage for hidden ancestors, arbitrary mount mappings, hostile mounts,
sustained CPU pressure or native x86-64. Production remains on hold.

## Attempt storage admission

2026-12-23, Blood 0.0.19. [Protocol and assumptions](specifications/fleet.md#attempt-storage-admission).
`marrow storage` separates retained charges from unused reservations. The
1 GiB logical threshold blocks new attempts, not history or recovery commands.
The minimum checks passed, including `python3 -u tests/fleet.py --build`
(171.7 s). All 38 native tests passed on macOS 27.2.1 ARM64 and Ubuntu 24.04
ARM64. Linux x86-64 was **translated**.

- The [accounting table](../src/storage_tests.blood) checked 360 cases:
  inactive/manual/managed × four log sizes × five workspace sizes × two
  incoming requests × one byte short, exact or one spare. Charges plus
  reservations matched the separate maxima for log and workspace. A second
  check saturated oversized entries without dropping another reservation.
- On both ARM64 platforms [CLI checks](../tests/storage.py) used sparse
  padding, a nested symlink cycle and FIFO, two names for one 8 KiB digest,
  one requested output and no utilities on PATH. One byte short blocked
  placement before binding. A 4 KiB child file limit interrupted input copy;
  its prefix and directory blocked a stale start. With space for exactly one,
  one of two concurrent worker starts succeeded. Over budget, history, logs,
  replay, reconciliation and cancel worked. Reducing only the synthetic pad
  allowed a fresh start. Bad active manifests withheld admission. On Mac,
  4,097 synthetic v1 successes remained listed above the limit; in 16 extra
  manual vs managed races only the manual start won, one refusal each.
- On Linux ARM64 [injected ENOSPC](../tests/persistence.py) at the pending
  file and directory flushes charged both interrupted directories but reserved
  16 MiB only after rename. SIGKILL after pending rename also held 16 MiB.
  [Supervisor loss](../tests/supervision.sh) retained scratch and the unused
  log on both ARM64 platforms. The [translated worker](../tests/fleet.py)
  reported 16 MiB reserved during sleep and zero after cancellation and
  restart, with unchanged retained charges.

No physical allocation or volume query, real full disk, inode exhaustion,
retention policy or sandbox. Costs grow with history and workspace contents.
Concurrent workload writes can exceed estimates or interrupt a scan. Matching
writers and intact private state required. No power-loss or native x86-64
coverage. Production remains on hold.

## Staged Start cancellation

2026-12-23, after the release review above. **Production still on hold.**
[Protocol and failure assumptions](specifications/local.md#cancelling-an-unpublished-start).
A durable claim alone cannot distinguish a startup interruption from silent
work with damaged history. A new v3 supervisor now publishes Start by renaming
an exclusive, versioned sibling. Only while the matching sibling **and**
pristine pending record survive can an explicit CLI cancel settle that claim.
No relaunch, rollback, key release or settlement based on silence.

- Blood 0.0.19, macOS 27.2.1 ARM64 and disposable Ubuntu 24.04: the minimum
  checks passed, including `python3 -u tests/fleet.py --build` (181.3 s) with
  **translated** x86-64. Both native platforms passed 36 tests. The [claimed
  attempt table](../src/attempt_tests.blood) compared 81 cases against real
  files and locks: versions 1–3 × pending/running/cancelling × missing/busy/
  released lock × absent/foreign/matching stage. Only one case settled. The
  [CLI checks](../tests/persistence.py) refused a 16-byte prefix, altered
  bytes, FIFO, symlink, missing lock, orphan stage and inconsistent evidence.
  Four cancels racing a delayed supervisor left one Cancel and no effect.
- On Linux ARM64 `strace` injected EIO and SIGKILL at the claim, staged
  file and Start directory barriers, plus SIGKILL at log sync after a shell
  marker effect. Only the staged-file cut allowed recovery. Even replacing
  the published event file alone with the original pending bytes could not
  recover a slot. Repeating both faults at each of four recovery barriers
  (stage, directory, Cancel file, directory) left pending before rename and
  Cancel visible only after. A real supervisor delayed four seconds at the
  stage flush accepted only a marker while busy. After injected EIO it left
  the slot occupied until explicit cancel. A duplicate start failed and a
  new ID ran in the single slot.
- On Mac the [transport shim](../tests/submissions.py) refused wrong pins;
  dropping cancel before or after delivery left pending or Cancel respectively,
  with the original key and unconfirmed receipt. Separately, built `f30e6ea`,
  `625e9b1` and `d75b026` from `git archive` with the pinned compiler. A
  16-byte write limit stranded a real claim from each; none qualified. On
  synthetic matching stages, raced each old supervisor against two new
  CLI cancels and `doctor` 16 times. All 48 ended Cancel-only, no shell
  marker effect, including after a repeated supervisor invocation.

This bounds observations, not interleavings. Keep matching writers; the old
binary checks are not downgrade support. No recovery before a complete stage
on a claim, after Start, or for a hung holder. Unused stages remain beside
cancelled records. Assumes intact private state, reliable locks, atomic rename
and truthful sync. No physical power loss, coordinated corruption, native
x86-64 or new release-candidate evidence.

## Pre-claim cancellation

2026-12-23, Blood 0.0.19. [Protocol and assumptions](specifications/local.md#explicit-cancellation-before-claim).
A published attempt stranded before supervisor spawn occupied a slot even
when the operator asked to cancel: only the missing supervisor could act on
that marker. An explicit CLI cancellation can now commit Cancel/130 for a
pristine unclaimed v3 record under admission and supervisor locks. This is
not automatic recovery, relaunch, proof of failure or a way to release a key.

- The [record check](../src/attempt_tests.blood) compared 510 cases: 85 event
  lists of length 0–3 × versions 1–3 × absent or zero elapsed time, otherwise
  initial fields. Only the empty v3 history with no elapsed time qualified.
  The existing attempt model checks all 24 state/event pairs. Neither models
  filesystem locks, process lifetime or torn storage.
- On both native ARM64 platforms the [CLI drill](../tests/persistence.py)
  preserved pending records on inconsistent evidence and a 16-byte write
  limit. Four concurrent cancels produced one Cancel; a delayed supervisor
  could not launch. A busy supervisor lock left only a request marker.
  Holding admission while a real supervisor completed left Start/Succeed
  and one workload effect intact when cancellation resumed.
- On Linux ARM64, `strace` killed the worker at pending directory sync.
  `doctor` still reported unclaimed and the one slot stayed occupied until
  explicit cancellation. The original ID refused another start, a delayed
  supervisor failed, no effect appeared and a fresh task ran. Injected EIO
  and SIGKILL at each of the two Cancel barriers left pending before rename
  or Cancel visible after. Failing either subsequent re-sync blocked duplicate
  acknowledgement, probe and managed start. Fresh processes recovered after
  the faults were removed. These cuts are not a simulated disk rollback.
- On macOS ARM64 a separate 64-round sample raced two CLI cancels against
  one supervisor for each synthetic pending attempt (`sh` appending a marker).
  47 ended with only Cancel, no claim or effect; 17 recorded Start, Cancel,
  Fail. Reinvoking each supervisor failed without changing the result. The
  [transport shim](../tests/submissions.py) refused a foreign dispatch and a
  changed worker identity. With the original pins the cancel succeeded and
  replay returned the original keyed ID and untouched unconfirmed receipt.

That path alone cannot settle a claim or started work. If cancellation itself
fails before publishing, startup can still proceed or the attempt can remain
stranded. Each offer and managed admission re-syncs all v3 Cancel-only
records; the cost grows with that history. This assumes intact private state,
matching writers and reliable filesystem locking and sync. No power-loss,
rollback, hung-holder, real partition or native x86-64 evidence.

## Local release candidates

[Build, offline verification and rollback instructions](specifications/release.md).
Run the release drill separately from the minimum checks. It needs the Git
history for both historical writers and two fresh fleet runs, not an existing
`.tools` directory. Never publish the output of this lab check as a release.

2026-12-23, product inputs `e0e1837`, Blood 0.0.19. The [release harness](../tests/release.py)
compared two independent source exports on the same Apple Silicon Mac
(macOS 27.2.1) with separate Ubuntu 24.04 ARM64 builders. All three pairs
matched byte for byte. Observed sizes: macOS ARM64 1,482,435 bytes, Linux
ARM64 1,459,472, Linux x86-64 1,765,304. The SHA-256 of `SHA256SUMS` was
`b9903358757d6c38af460194bd2b1fa721bbc33774846b0ae969cbcfe881ed47`
(an observation, not a signing or trust root).

- A cold Linux `pkg fetch --frozen` initially failed because Blood couldn't
  verify the official workspace. Bootstrap the package cache, compare the
  original lock bytes before proceeding, then require frozen fetch and build.
  Both fleet runs passed 34 native tests per native platform, sync faults on
  Linux ARM64 and placement on all three. `python3 -u tests/fleet.py --build`
  also passed separately in a disposable tree.
- `shasum -a 256 -c SHA256SUMS` verified all three entries. The [CLI failure
  checks](../tests/release_checks.py) rejected an existing destination, extra,
  missing, linked, non-executable, changed and wrong-architecture files, a
  20 MB file, malformed and FIFO manifests, and replacement of both a binary
  and manifest under the old pin. Linux workers received only `marrow` in
  clean images and matched the installed digests. Mac smoke, dashboard and
  supervisor-loss checks ran on one installed file with a system-only PATH.
- The [upgrade drill](../tests/recovery.py) used actual `b77b2bc` and
  `c7bd380` writers. After candidate read-only checks, the previous reader
  recovered both outputs and the keyed ID on the original unchanged home.
  The new writer then passed isolated replay and damage checks. **No rollback
  after new writes** or activation of a copied home was attempted.
- The [UI fixture](../tests/ui.sh) kept its bearer outside history and out of
  arguments. A private curl config imposing a one-byte limit didn't affect
  the test. A local curl shim reflecting the header value into a response
  made the test fail without the link or credential appearing in `sh -x`
  output. This is not a general secret scanner or protection from local users.

The binaries use system libraries. Linux x86-64 was translated, not native.
These runs share a host and trusted toolchain, not a pinned SDK, base image
or apt snapshot. No independent provenance, release signature, notarization,
production upgrade or evidence for other OS versions.

## Offline controller restore

2026-12-23, Blood 0.0.19: [v1 protocol and assumptions](specifications/recovery.md).
`python3 -u tests/fleet.py --build` passed with Apple Silicon macOS 27.2.1,
Ubuntu 24.04 ARM64 and translated Linux x86-64. Both native platforms passed
34 Blood tests, including the [recovery table](../src/recovery_tests.blood):
4 receipt states × 3 binding states, 6 valid images. Across 24 replay queries
(2 keys × 2 intents on each valid image), only the matching key and intent
on each of the two tagged, bound receipts returned the original ID.

- On both native platforms the [CLI drill](../tests/recovery.py) preserved
  legacy untagged and pre-ceiling placements, detected an older cut after a
  new binding and leave, and replayed from an absent home without creating it.
  Input and intent changes failed; the launch marker stayed at one. Controller
  bytes, inodes and modification times stayed unchanged during backup and
  verification. A child-only 16-byte file limit, FIFO, symlink, oversize,
  checksum damage and rechecksummed invalid versions, bindings, tags and scores
  failed. Existing destinations and paths back into the controller were refused.
  Missing, changed, duplicate and locally reused identity pins blocked checks;
  no ID was minted. These tests use only throwaway homes and synthetic data.
- On macOS also built `b77b2bc` and `c7bd380` from separate `git archive`
  exports of `package.blood package.lock src` with the pinned Blood compiler.
  Repeat `python3 tests/recovery.py --legacy /path/to/b77b2bc/marrow /path/to/c7bd380/marrow`.
  The first binary joined local and ran an untagged attempt; the second wrote
  a binding. The current CLI read the old output and recovered the original
  keyed ID live and offline. The default drill uses reconstructed legacy
  formats and checks the request fingerprint recorded by `c7bd380`.
  In a separate Mac drill an exclusive `fleet.lock` held up backup until
  release; 1,025 submission entries were refused before publication.
- On Linux ARM64 [strace](../tests/persistence.py) injected EIO at the file
  and parent sync; both backups failed and could not overwrite the destination.
  After SIGKILL at binding directory sync before send, a fresh backup restored
  an unconfirmed ID without creating an attempt. The [fleet run](../tests/fleet.py)
  recovered the decision and keyed ID with the translated worker stopped.
  Replacing that worker's identity later blocked live routing **but did not**
  change the controller comparison, as expected for an offline metadata check.

Bounded to a trusted, intact source and small controller images. No activatable
restore, proof of freshness after source loss, remote clone detection, live
rollback, worker or artifact recovery, hostile input assurance, native x86-64
or power-loss evidence. Never turn a successful comparison into authority to
repeat work or bring another controller online.

## Replicated control models

2026-12-23, Blood 0.0.19: [failure assumptions, protocol and bounds](specifications/replication.md).
**Simulation only; the shipped controller is still single-authority.** Run
`mise exec -- blood test --engine native` to repeat. All 33 tests passed on
Apple Silicon macOS 27.2.1 and Ubuntu 24.04 ARM64. `python3 -u tests/fleet.py --build`
also passed with translated Linux x86-64; that exercises the existing CLI,
not a replicated service or a native x86-64 model run.

- [Election and replication](../src/replication_tests.blood): exhaustive
  quorum-set exploration and conformance against the [per-voter core](../src/replication.blood)
  using the [control log reducer](../src/control_log.blood).
  One voter: 16 states, 848 edges. Three voters: 568 states, 30,104 edges.
  Both use 53 actions per state: three sender/term pairs × election or append
  × eight peer subsets, three restarts and two passive-target requests.
  In the partition trace A retained its local role while B won with C. A
  could not certify with the target or a higher-term voter. B preserved the
  binding across restart and committed a barrier; A stepped down on contact.
- Removing the vote freshness check deliberately produced this conformance
  failure: A won term 1 with B, wrote X alone, then voted for empty B in
  term 2. Restored the check and kept the three-round witness as a regression.
  A now advances its term and refuses that vote. Exploration and conformance
  failures print the sequence with identity bits A=1, B=2, C=4, T=8.
- [Committed metadata](../src/control_replay_tests.blood): seven legal
  histories, 18 restart cuts and 2,100 candidate deliveries (versions 0–2,
  terms 0–3, indices 0–4, five operations). The reducer accepted six fresh
  extensions and eleven exact repeats. Rebuilding a stored log rejected
  duplicates, gaps, foreign finishes and stale terms; speculative suffixes
  stayed invisible until committed.
- [Delayed messages](../src/async_replication_tests.blood): 1,083 reachable
  states, 12,668 edges. Compared each mailbox-model edge against the core,
  including replies in flight, voter restarts and visible receipts. After A's
  local X, B could win with C and replace **only** a minority X with Y. With
  X on A and B, even a dropped acknowledgement preserved X. Delivering the
  old acknowledgement after B committed its barrier gave both local leaders
  the same historical receipt, not fresh dispatch authority.
- Removing the append reply's leader check produced `request 1, restart 1,
  yes 1`: B stored X, A restarted, then B's delayed reply advanced A's commit
  index as a follower. Restored the check and retained the failing trace. The
  packet bits are X to B=1, X to C=2, vote to C=4, new append to A=8 or C=16.
- [Local snapshot checks](../src/replication_tests.blood): all eight commit
  cuts across empty, X, Y and X with barrier restored the exact prefix and
  speculative suffix but never the role. Unsupported versions, foreign voter
  or configuration, invalid vote, inconsistent prefix, future term in the
  tail and a gap failed closed. Restarts in both models use these v1 images.

Bounds: two terms, fixed voter sets, one key and one target. The asynchronous
cut starts with A elected and only B can challenge via C. At most one proposal
per term; no replicated finishes, follower commit notices or progress proof.
Assumes atomic durable transitions and intact images. No configuration change,
real storage, snapshot transfer, network or target enforcement was tested by
these models. The existing CLI and fleet tests are separate regression checks.

## Concurrent inventory

2026-12-23, Blood 0.0.19: [protocol](specifications/fleet.md#concurrent-inventory),
[workloads, budget gaps and p50/p95](evidence/budgets.md). Repeat with
`python3 -u tests/budgets.py ./marrow`. For 64 isolated worker homes with
eight delayed failures, median scheduling to acceptance fell from 1,349 to
256 ms. Local planning still exceeds 1 ms even with no history.

- `python3 -u tests/fleet.py --build` passed on Apple Silicon macOS 27.2.1,
  Ubuntu 24.04 ARM64 and translated Linux x86-64. Both native platforms passed
  20 Blood tests. The [ranking check](../src/scheduler_tests.blood) compared
  three members, four outcomes each, both policies and all six reply orders
  to a lexical reference choice (768 comparisons). It does not model threads.
- The [SSH shim](../tests/transport.py) checked empty and all-offline rosters
  and a mixed 12-member refresh. Peak overlapping probe handlers: eight on
  Mac, two on the two-CPU Linux builder. An exit 255, invalid UTF-8 and a
  foreign cache hit affected only their own candidates. All 12 probes finished
  before one start on the slow eligible lexical winner. The saved inventory
  and receipt agreed in roster order. The next all-offline submission did not
  reuse those observations. An initial oversized-reply fixture lost its exit
  trace when the controller aborted the sender; use malformed UTF-8 here and
  test overflow separately. No overall deadline or cross-controller limit.

## Control exchanges

2026-12-23, Blood 0.0.19: [transport budgets and trust](specifications/target.md#transport-boundaries),
[worker validation](specifications/fleet.md#exchange-boundaries) and
[dashboard](specifications/monitor.md). `python3 -u tests/fleet.py --build`
passed on Apple Silicon macOS 27.2.1, Ubuntu 24.04 ARM64 and translated Linux
x86-64. Both native platforms passed 19 Blood tests. The [request table](../src/target_tests.blood)
matched 126 cases: versions 0–5, six operations plus an unknown, and absent,
valid or malformed dispatch tags. Eleven combinations were allowed with
otherwise valid fields. This does not enumerate arbitrary JSON or pipe traces.

- On both native platforms the [SSH shim](../tests/transport.py) blocked a
  classical-only list, a failed query printing a hybrid name, excess output
  and a 5-second stall before connecting. With one supported hybrid the
  recorded command allowed only that algorithm. Exit 255 did not retry.
  [Loopback OpenSSH](../tests/loopback.sh) inside the disposable ARM64 builder
  refused an unknown host without adding it. Restoring the pinned key allowed
  commands and artifact transfer. The fixture uses **classical Ed25519** host
  and user signatures; it does not establish PQ authentication.
- A 64 KiB target request and probe reply passed, one extra byte failed.
  Malformed envelopes, invalid UTF-8, foreign hits, invalid capabilities and
  missing executable evidence did not register a node. A probe closing stdout
  without exiting timed out at 10 seconds. Raw fleet stderr and a synthetic
  argument stayed out of controller output and saved JSON. A malformed start
  reply remained unconfirmed until reconciliation. A receipt with an empty
  identity triggered no transport. Invalid diagnosis findings did not become
  a command outcome.
- Separate Mac drill: held both worker stdin pipes open after valid JSON,
  stalled a direct `history`, and blocked a 1 MiB transfer with a shim writing
  1 MiB before reading. All four reported timeout at about 60 seconds; no
  placement or worker action from the incomplete sends. The first transfer
  fixture shared the cache, skipping store and instead rejecting an oversized
  start reply. Separate homes exercised the intended backpressure.
- [UI checks](../tests/ui.sh) found no synthetic command argument in either
  view and verified no-store and the served script. A Node VM with simulated
  history removed a fixture fragment while retaining the in-page token.
  Not a real browser history, clipboard or sync test.

**Still lab only.** No authenticated remote agent API, reviewed mutual PQ
identity, enrollment, rotation, revocation, recovery or delegated grants.
No WAN, hostile worker, native x86-64 or blocked kernel I/O coverage. Limits
apply to one exchange, not total scheduling time or memory. Direct commands
still stream raw bytes. Never put secrets in task metadata, arguments, files
or output; these checks do not redact workload data.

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
