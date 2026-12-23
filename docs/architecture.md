# Marrow design targets

These are goals, not implemented features. Build in Blood, including the
simulator. Ship one binary per OS/architecture. No required database, container
runtime, external control plane, or configuration file.

## Start local, grow a fleet

The first command starts a persistent single-node daemon on demand. A task
outlives its submitting CLI or agent. Reattach to output, inspect the recorded
placement decision, or retry as a new attempt. An idempotency key lets a client
resubmit after losing a response without creating another task.

Use the same typed task representation for the CLI and API. Start with simple
task dependencies, host networking and service discovery. Defer a declarative
file format and optional Rune UI until the execution model works.

## Make scheduling measurable

Filter nodes by hard constraints, including a named destination if supplied.
Discover hardware and software capabilities with user-controlled advertisement.
Score eligible nodes for an explicit objective: completion time, locality,
energy or cost. Break ties deterministically. Record the inputs, policy version,
rejections and winning score so historical explanations survive fleet changes.

First experiment: a fast cold node versus a slower node holding the input.
Vary artifact size, queue depth, bandwidth and sleep schedules. Compare against
bin packing, spreading and a pinned Nomad configuration on identical workloads.
Report end-to-end p50/p95 completion time, queue time, bytes transferred and
starvation. Count staging and retries, not just scheduler CPU time. A faster
placement decision is of little use if the selected node spends minutes copying data.

## Separate decisions from data

- Replicate membership, policies, task intent, placements, leases and lifecycle
  events through Raft. Rebuild state from versioned snapshots and ordered events.
  Keep large artifacts, logs and checkpoints outside the consensus log with
  explicit retention and durability policies.
- Start with one voter. Admit authenticated nodes as non-voters, catch them up,
  and promote stable candidates through safe membership changes. Allow operator
  overrides. Never replace a missing quorum through automatic promotion.
- Treat health and capacity as observations. Expect sleeping laptops, partitions,
  power changes and stale reports. Support waiting for a node, draining on battery
  and resuming eligible work on reconnect. Offline execution needs explicit
  authority. Lost contact is not proof of death.
- Let tasks choose failure policy. Default to waiting when effects may be unsafe
  to repeat. Fence stale results by attempt identity; never promise exactly-once
  external effects. Support workload-defined checkpoints rather than assuming
  live migration.

## Execution and authority

Native executables first, with content-addressed transfer of declared inputs
and outputs. Default to managed workspaces; host access requires explicit grants.
Investigate WASM for portable sandboxing and GPU APIs as placement capabilities.

Agents can submit work and run as workloads. Give humans, nodes, agents and
workloads distinct identities. Use mutual authentication, automatic enrollment
and rotation, short-lived scoped grants, revocation and auditable delegation.
Child grants must never exceed the parent's authority. Keep secrets out of
arguments, artifacts and replay records. Minimize user-managed keys, not identity checks.

Require reviewed post-quantum protection for both key establishment and
authentication before trusting a remote deployment. Document any classical
dependencies in enrollment, recovery and signing. Do not invent cryptography.
[Blood's unaudited crypto and TLS](https://github.com/anomalyco/blood/blob/v0.0.19/.github/SECURITY.md)
are a production blocker, not a reason to weaken the requirement.

## Order of work

1. Specify and check one attempt. Compare the pure transition function to the model.
2. Simulate duplicate submissions, stale attempts, partitions and restart from an
   event log. Keep failing seeds and traces as regression tests.
3. Supervise one real local process, record output and reconnect after the CLI exits.
4. Model remote execution, membership and consensus before implementing them.

Initial budgets to measure on named hardware: binary under 20 MB, idle memory
under 15 MB, idle CPU under 0.1%, cold start under 50 ms, local scheduling under
1 ms, and under 30 seconds from download to first useful task.
