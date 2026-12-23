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

## Results, 2026-12-23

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
