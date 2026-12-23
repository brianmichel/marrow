# Measuring scheduling budgets

## Protocol

Use a fixed, bounded set of fresh-process CLI calls in disposable homes. Time
wall latency with a monotonic clock, including spawn, transport, locks, sync,
validation and output. Report nearest-rank p50 and p95 of 20 observations,
not throughput or a steady-state load test. Fail the run on unexpected exits,
wrong placements, missing results or incorrect transfer counts. No latency
assertions on shared hardware. Do not flush OS caches or change host settings.

- Measure the built binary, process-cold `--help` (not cold disk) and a fresh
  local join through receiving the first useful output with `attach`. This is
  **after** download. No resident daemon exists; separately sample the idle
  loopback UI without a browser. Do not treat this as a daemon measurement.
- Compare local `plan` (a conservative end-to-end proxy for the scheduling
  budget) with `schedule` through acceptance and through successful `attach`.
  Use 0, 256 and 2,048 completed records, then let history grow by 20 real
  attempts at each size. Synthetic records exercise admission reads, not the
  full disk footprint. Completion includes the follower's 100 ms polling.
- Use a private transport shim and distinct real worker homes on the same host,
  not real network endpoints. Measure a 64-member fleet and the same fleet
  with eight delayed failures. Treat silence as unavailable, never as cached
  authority. Verify the complete candidate order, reasons and deterministic
  winner, including ties. Bound sleeps; do not extrapolate simulated delays to
  actual SSH or WAN performance.
- Compare cold and warm managed inputs on a separate worker. Check receipt
  counts and bytes against actual store requests and verify command output.
  Count distinct file payloads, not base64 expansion or protocol overhead.

## Reproduce

On a trusted checkout with the pinned dependencies fetched, Python 3, `ps`
and a local filesystem, run the [harness](../../tests/budgets.py) once per
binary on the same idle machine. Example from the repository root, without
switching branches or needing any registered machines:

```sh
baseline=$(mktemp -d)
git archive 48333d3138832c395bd54454c6e7801106e00115 package.blood package.lock src | tar xf - -C "$baseline"
mise exec -- sh -c 'cd "$1" && blood pkg fetch && blood build -o ./before' sh "$baseline"
mise exec -- blood build -o ./marrow
python3 -u tests/budgets.py "$baseline/before"
python3 -u tests/budgets.py ./marrow
```

Remove the temporary baseline checkout after comparing results. The harness
uses its own temporary homes, never invokes Apple Containers and stops its own
idle UI. Per-CLI timeout: 30 seconds. `PATH` during the fleet and cache tests
contains only the fixture directory. Workers execute absolute command paths.

## Local history, 2026-12-23

Apple M5 Pro, 18 CPUs, 64 GiB, macOS 27.2.1 ARM64, Python 3.15.3,
Blood 0.0.19. Repeat the build above with `bf3fd74` in place of `48333d3`.
Use the current harness for both binaries, baseline first:

```sh
python3 -u tests/budgets.py --local "$baseline/before"
python3 -u tests/budgets.py --local ./marrow
cp src/scheduler_bench.blood "$baseline/src/"
mise exec -- sh -c 'cd "$1" && blood bench -k local_decision --samples 20' sh "$baseline"
mise exec -- blood bench -k local_decision --samples 20
```

**Pure decision, nanoseconds per iteration.** Blood's `-O3` benchmark
reported median / p95 **42.61 / 47.57** before and **40.70 / 43.43** after.
[One eligible local offer](../../src/scheduler_bench.blood), alternating
zero and one active of two slots, no files or requirements. Each iteration
runs `evaluate` and `choose` with locality, consuming the winning alias.
Batched iterations, not individual request tails. The scheduler itself did
not change. This excludes observation, transport, plan serialization and
persistence. **The 1 ms end-to-end local scheduling target is still unmet.**

**CLI, milliseconds p50 / p95.** Twenty samples per row. `--local` skips UI,
shim and transfer tests. The first three histories start with copies of a
real successful record only. The fourth adds a six-byte log and empty `work`
per record. The fifth substitutes eight synthetic v3 Cancel-only records
among 256, exercising re-sync. Each plan observes the starting size; schedule
then grows it by one each time. Outside the timed calls, compare the probe's
storage totals and every receipt with the serial `storage` command. Verify
`ready` on attach. No cache clearing or concurrent scheduling here.

| Starting history | Plan before → after | Acceptance before → after | Through attach before → after |
| --- | --- | --- | --- |
| Empty | 12.92 / 15.97 → 13.33 / 19.34 | 77.73 / 91.38 → 74.98 / 95.62 | 189.18 / 197.26 → 191.70 / 209.21 |
| 256 | 17.65 / 18.52 → 16.12 / 19.36 | 80.30 / 91.09 → 77.39 / 86.41 | 193.59 / 203.94 → 191.50 / 204.22 |
| 2,048 | 46.95 / 50.59 → 36.70 / 50.36 | 143.03 / 159.84 → 118.39 / 132.84 | 254.20 / 271.40 → 234.79 / 245.67 |
| 2,048 with logs and work | 78.87 / 89.95 → 56.61 / 61.58 | 204.09 / 222.12 → 158.03 / 168.18 | 316.99 / 333.51 → 271.73 / 283.06 |
| 256 including eight Cancels | 17.82 / 27.42 → 15.68 / 27.58 | 83.04 / 97.05 → 73.39 / 80.55 | 198.74 / 218.84 → 188.59 / 200.40 |

**Why two readers:** a separate interleaved 20-pair Mac experiment on the
2,048 log/work fixture measured median plan 77.87 ms before, 71.90 with
redundant metadata checks removed, 56.46 with two readers. In the final
comparison above, median plan fell 28% and acceptance 23% on that fixture.
This is still linear in history and tree size. Keep the [worker subprocesses](../specifications/fleet.md#local-placement-cost-and-failure-assumptions):
a task cancellation cannot interrupt arbitrary synchronous worker I/O.

Additional checks with alternating binary order on the same throwaway home:

- Some small-history tails above got worse. In 100 more Mac pairs, empty
  plan was 12.91 / 17.08 → 12.73 / 16.40; with 256 logs and workspaces
  20.53 / 25.73 → 18.66 / 24.06. No clear empty-history improvement.
  With 2,048 logs and workspaces, 20 pairs with `BLOOD_THREADS=1` gave
  78.54 / 93.73 → 72.64 / 81.97. Twenty batches of eight concurrent
  `__fleet` v5 probes against that same history with default thread settings
  took 247.83 / 257.75 → 199.35 / 209.06 per batch. Replies matched.
- Separate check in fresh two-CPU Ubuntu 24.04 ARM64 Apple Containers using
  the previous fleet binary and this build. Shell `date +%s%N` around
  `taskset` + `plan` (wall clock, not the Python monotonic harness), 100
  pairs, byte-identical plans. An intermediate build showed a 10 ms exit
  poll tail on two CPUs (2,048 logs/work p95 9.80 → 16.44). Blood's
  `io_wait_within_posix` can sleep up to `RUN_EXIT_POLL_NS` after pipe EOF.
  With a single 100 µs initial wait, a fresh run gave 9.68 / 10.62 →
  6.18 / 6.80 on two CPUs and 20.20 / 22.94 → 9.01 / 10.48 pinned to one.
  Empty on two CPUs was 0.88 / 0.98 → 0.89 / 0.99. Timing varies with exit
  races and host load; this is not evidence of a general sub-ms budget.

Mac SHA-256 before `c29f9fb6fe3f9afe49874d838f26910c714df09896f931c850428f65996ec76c`,
after `157ce4af4a4f1ef44628a2e20f35f394791db03484fc39829b8af429d3323a41`.
Linux ARM64 spot check before `6fcf1d1f1f6cebb7621e00563c5d30a13d0bfea20f91cf1e336288268b5fbb4a`,
after `74a6a54ca689753c2fb9e1137d023723066d38c45764916b17d497d495e408c7`.
No sustained load, spinning disk, physical fleet, large workspace trees or
bounds across controllers. See [safety checks](../readiness.md#local-history-scans).

## Concurrent inventory results, 2026-12-23

Apple M5 Pro, 18 CPUs, 64 GiB, macOS 27.2.1 arm64, Python 3.15.3,
Blood 0.0.19. One serial run per binary, baseline first. **Milliseconds,
p50 / p95**. Acceptance ends at `schedule` exit; completion ends at `attach`
exit with verified output. `plan` times are separate, not added to scheduling.

| Workload | Sequential (48333d3) | [Bounded concurrent probes](../specifications/fleet.md#concurrent-inventory) |
| --- | ---: | ---: |
| Cold CLI | 5.16 / 6.78 | 5.53 / 7.06 |
| Join to first `echo ready` output | 226.35 / 251.46 | 212.71 / 235.12 |
| Local plan, 0 records | 13.78 / 29.24 | 12.95 / 28.15 |
| Local acceptance, 0–19 | 90.85 / 108.51 | 79.56 / 96.44 |
| Local completion, 0–19 | 186.25 / 219.69 | 195.53 / 214.27 |
| Local plan, 256 | 19.87 / 26.71 | 16.17 / 19.05 |
| Local acceptance, 256–275 | 86.33 / 101.84 | 87.41 / 125.37 |
| Local completion, 256–275 | 199.74 / 217.72 | 198.86 / 214.30 |
| Local plan, 2,048 | 44.06 / 52.94 | 43.35 / 56.68 |
| Local acceptance, 2,048–2,067 | 143.25 / 160.54 | 143.53 / 160.37 |
| Local completion, 2,048–2,067 | 260.84 / 283.00 | 260.07 / 280.60 |
| 64 healthy, plan | 336.97 / 459.89 | 85.72 / 100.23 |
| 64 healthy, acceptance | 390.98 / 467.74 | 137.60 / 156.47 |
| 64 healthy, completion | 518.11 / 595.48 | 255.66 / 278.89 |
| 56 healthy + 8 stale, plan | 1,243.94 / 2,161.10 | 189.94 / 205.30 |
| 56 healthy + 8 stale, acceptance | 1,348.60 / 2,269.21 | 256.47 / 278.10 |
| 56 healthy + 8 stale, completion | 1,457.00 / 2,407.97 | 381.80 / 406.33 |
| Cache miss, acceptance | 183.32 / 194.48 | 147.29 / 175.76 |
| Cache hit, acceptance | 133.01 / 139.83 | 105.25 / 122.41 |
| Cache miss, completion | 306.39 / 334.17 | 266.11 / 293.98 |
| Cache hit, completion | 248.30 / 276.40 | 226.58 / 238.23 |

**Why probes first:** even without launching, 64 sequential probes took
337 ms at the median. Making the last eight workers sleep 100 ms and fail
added 907 ms. In contrast, adding 2,048 terminal records cost about 30 ms
per local plan. Overlapping at most eight independent observations cut the
stale fleet's median acceptance time by 81%. Every recorded plan matched the
preceding dry run, including all rejection reasons. With reverse registration
order the winner was `node00`, then `node08` when `node00`–`node07` failed.
A separate Mac drill closed stdout on two transports then slept 30 seconds:
both timed out and the healthy third worker won in 10.009 seconds total.

**Transfers:** in both builds, 20 distinct 256 KiB payloads, each under two
input names. Across cold submissions, 20 stores / 5,242,880 bytes; across the
20 immediate repeats, **zero stores / zero bytes**. The shim captured worker
requests on disk in this case only. Receipts agreed, and `cat` of the second
copy returned the original bytes. These single-worker timings and the local
variations (including worse 256-record acceptance p95) are not evidence of
speedup from concurrency. One run with only 20 samples has noisy tails.

**[Architecture budgets](../architecture.md):** binary size went from
1,399,267 to 1,432,755 bytes (under 20 MB); process-cold p95 was under 50 ms.
Idle loopback UI RSS was 2,880 then 2,896 KiB, with no `ps` CPU-time increase
observed over 12 seconds per build after one second settling. Coarse counter
resolution, no browser and no daemon: not proof of a sustained <0.1% CPU or
<15 MB daemon budget. Download and installation were not timed, so the 30 s
onboarding target remains open. The **1 ms local scheduling goal is unmet**
end to end. This is not a measurement of the pure comparator. Probe and
admission still each scan and validate all attempt records. No queue or
retries in this serial workload; no starvation, sustained contention, WAN,
physical 64-node fleet or aggregate resource guarantees.

Tested Mac binary SHA-256 (identifiers, not reproducible-build claims; the
baseline rebuilt from the temporary archive had a different hash):

```text
before 0f5d97264e7f9c455937206915f9e24ce1e41b9d3c90900e8589128c2ce51783
after  34a333df9f7e840dae9d2b31edd23237caf6ca71d43af705042a4296dcc5f3a8
```
