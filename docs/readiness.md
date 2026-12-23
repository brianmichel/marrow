# Release gates

**Status: trusted lab only.** A passing smoke suite is not clearance to run
untrusted agents, production secrets or irreplaceable work. Keep each gate
open until the linked evidence covers its failure modes. Changes to the
protocol or runtime require rerunning relevant checks.

| Gate | Evidence so far | Still required |
| --- | --- | --- |
| Dispatch and recovery | [Fleet run](evidence/fleet.md), [submission faults](../tests/submissions.py), [handoff model](../src/target_tests.blood), [supervisor loss after claim](../tests/supervision.sh) | Startup loss, hung supervisors, power-loss ordering, verified backup and restore, safe operator reconciliation |
| Placement and capacity | [Bounded scheduler](../src/scheduler_tests.blood), two-controller race | Stable node-owned capacity, stale observations, resource pressure and scale tests |
| Replicated control | [Authority boundary](adr/0002-fleet-authority.md) | Model partitions, terms, quorum changes and restart; implement and test replicated state, snapshots and fencing before HA claims |
| Execution and storage | [Verified transfer](specifications/fleet.md) | Isolation, bounded output and disk usage, retention that preserves live attempts and submission bindings, disk-full tests |
| Identity and delegation | Pinned node and dispatch IDs, loopback access controls, [SSH lab transport](specifications/target.md) | Reviewed post-quantum authentication and transport, enrollment, revocation and least-authority agent grants; never substitute random tags for authentication |
| Operations | Local CLI and [dashboard](specifications/monitor.md) | Health diagnostics, failure reporting, clean upgrade/rollback and recovery drills |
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
python3 -u tests/fleet.py --build
git diff --check
```

The full fleet harness requires Apple Containers, x86 translation and network
access. Its output identifies the exact binaries tested. Use disposable state;
never corrupt, stop or replace an operator's nodes to exercise a failure path.
Do not report skipped gates as passing. Record the platform, workload, failure
injection, expected result, observed result and remaining limits for each drill.
