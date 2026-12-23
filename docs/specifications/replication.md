# Replicated control: bounded safety experiments

**Test protocol only.** No server, new CLI command, disk format or upgrade
path. [Fleet membership](../adr/0002-fleet-authority.md) still grants no vote.
This checks small parts of a possible Raft design, not Raft or failover.

## Failure and trust boundary

Assume one operator-created cluster ID, authenticated, non-Byzantine members,
unique stable identities and intact local storage. Bootstrap **once** on an
explicitly fresh home with one voter A. Persist identity and configuration
before voting. Restart in that configuration, never bootstrap from absence,
timeout or an unreadable record. Lost media, a rolled-back home or an unknown
version requires operator recovery, not a new election from empty history.
A crash loses leadership and local reply tracking; term, vote and log survive.
Packets already sent can outlive either endpoint.
A failed durability barrier earns no reply; stop that voter on ambiguous I/O.
A lost reply is not a negative result. No clock, lease expiry or progress bound.

Joining, leaving, sleeping or draining an execution target does not change
quorum. A target can execute a committed grant but cannot vote, originate a
control entry, elect itself or replace missing voters. A future voting change
needs caught-up authenticated replicas and a separately verified transition
requiring both old and new majorities. The three-voter case below **starts**
with A, B and C already configured; it is not a transition from one. Loss of
A alone in the first case, or any two voters in the second, stops new grants.
Keep existing work and key bindings; never infer failure or migrate from silence.

## What a commit means

Order versioned control entries by index, with a term and cluster identity.
Replicate voting configuration, execution membership and policy revisions,
intent and submission fingerprints, placement explanation and pinned attempt
and dispatch identities, execution grants, cancellation and lifecycle evidence.
Use only non-secret metadata. Raw arguments, credentials, live probes, log
bytes, workspaces, artifacts and checkpoints are not consensus entries. Commit
references (digest, size, retention policy) where needed, not a claim that the
bytes remain available. Verify bytes separately. Losing a cache or a log must
not rewrite a placement, turn success into failure or authorize a retry.

Commit before acknowledging or dispatching; replay only the committed prefix,
in order, with no external effects. A new leader must establish current-term
commitment before issuing authority based on inherited history. An old leader's
local role, a previously collected majority or a responding target is not
fresh authority. A target must require authenticated evidence of a committed
grant, durably fence lower observed terms and deduplicate by attempt and
dispatch identity. A partitioned target cannot know the latest term: an
already sent valid grant may still execute. Term changes neither revoke such
work nor authorize a second launch. Reconcile late evidence against the
original identity through the current leader. No exactly-once effects.

## Finite cuts

1. **Election and replication.** Start with empty durable logs, term zero.
   In term 1 A can campaign; in term 2 A or B can campaign. C votes only;
   passive T never votes. Each campaign needs a higher local term, a durable
   self-vote and a strict configured majority. Advance term and clear the old
   vote and role even on a denied higher-term request. Grant at most one vote
   per term, only to a log at least as current by last term then length.
   Restart one voter at any boundary, discarding its role but not its vote.

   A round delivers to the initiator and any subset of the others; omissions
   model loss, sleep or partition and can change every round. In a round
   process affirmative replies before higher-term refusals; the latter also
   depose the sender. No delayed packets within a round. An elected leader
   appends locally and sends its full bounded history. Reject lower terms;
   otherwise replace a conflicting suffix, retaining matching entries. Term 1
   proposes binding X. Term 2 proposes conflicting Y if empty, otherwise
   retains X and appends a term-2 barrier. Repetition resends the same history.
   Minority writes survive, but only a fresh durable majority for that
   current-term history certifies its prefix. Track this fact even if the
   client never receives the reply. A certificate must not regress, change a
   binding or come from a stale minority after a newer majority. No follower
   reads, commit-index propagation, snapshots, concurrent RPCs or liveness.

2. **Committed replay.** Separately assume correct commit evidence. One key,
   one passive destination, two possible placements X and Y. Model version 1
   entries with consecutive one-based indices: bind X in term 1 or Y in term
   2; optionally fence inherited X in term 2; finish the bound attempt through
   the current term only. Reject gaps, duplicates at the next index, conflicting
   bindings, unknown versions, stale writers and foreign results. Only an
   identical already-applied entry at its original index is a replay. Restart
   rebuilds from the committed prefix, never the speculative tail. This is
   metadata reduction, not target-side enforcement or a storage implementation.

Use exhaustive finite exploration and an independent oracle for each cut.
Report named action traces on disagreement and keep counterexamples as
executable regression sequences. Neither cut alone verifies their composition.

## Asynchronous cut and local snapshots

Keep the same one-key language and fixed voter sets. Each local transition is
atomic, including its durable changes, **before** any output is available.
Crashing before that boundary leaves the previous state and no new packet;
after it the packet may or may not arrive. The simulator supplies authenticated
sender and destination identities, not a wire parser. No Byzantine messages,
identity reuse, concurrent campaigns by one voter in a term or term wraparound.

- Split a round into campaign or proposal, request delivery and reply delivery.
  A candidate needs its own durable vote and, for three voters, one distinct
  configured peer. A leader uses the same threshold for a current-term append.
  Each term has at most one immutable proposal. Send the complete short log;
  compare actual last term and index for elections. Reject a rewrite of a known
  committed prefix. Match replies by destination, term, kind and proposal end;
  higher terms depose even on refusal. Restart clears both candidate and leader
  roles. No queued reply can revive either. No follower commit propagation.
- Count durable copies separately from the leader learning of commitment. A
  delayed positive reply may confirm an **earlier** majority after another
  leader has won. That is evidence for the same historical binding, not a new
  grant, a linearizable read or proof the receiver still leads. Never discard a
  longer committed prefix on that account. Expose the original receipt only
  after locally learning a current-term commitment; do not dispatch anything.
- In the three-voter interleaving start after A won term 1 with B and wrote X
  locally. Deliver X to B and C independently. B may campaign once in term 2
  with C, then send Y or X plus a barrier to A and C. Delay, omit or duplicate
  requests and replies across all these steps, including across voter crashes.
  Retain sent packets for redelivery. Check that a durable X majority cannot
  turn into Y, even with no receipt, and that a learned commitment always has
  matching durable support. This is one election topology, not general Raft.
- A local version 1 image replaces the known committed prefix with its last
  index and reduced view (including last term), retaining the speculative tail
  separately, plus voter identity, fixed configuration, current term and vote.
  In this cut the only replicated histories are empty, X, Y and X plus a
  barrier; each view identifies its prefix uniquely. Reconstruct it and check
  the entire suffix before returning a follower. Reject unknown versions,
  mismatched configuration or identity, inconsistent views, invalid votes and
  malformed logs. Never use a speculative entry as a receipt. The standalone
  replay language also includes finishes; these are not replicated here.
  Assume an intact image from this very voter and cluster, not a transfer,
  rollback defense, repair of missing media or an atomic file implementation.

These fixed-set cuts do not verify evidence transport, media barriers,
membership changes, target fencing or the running CLI.

## One joint voter change

A separate simulation, **not** a change to the fixed-set protocol, snapshots
or execution roster. Keep the failure assumptions above. Assume one authorized
replacement, unique identities and one immutable term-1 history. The only
prefixes are empty, the committed binding X (index 1, old ABC), X followed by
J (index 2, joint ABC and BCD), and that prefix followed by N (index 3, new
BCD). The index therefore identifies the exact prefix in this cut. B already
leads term 1; ABC have X. D is a designated, initially empty learner. T is an
execution member only, **not** D. No health event initiates a change.

- Deliver X to D and separately return the durable acknowledgement. Neither
  step makes D a voter. B can propose J only after both. Append one entry at
  a time, never skip or roll back. Each replica uses the latest configuration
  **in its own log**, including uncommitted entries. No global phase switch.
- A majority means two distinct members of three. For both elections and
  commitment, J needs a majority of **each** set. An overlap member counts
  in both: BC suffices even though it is only half the union; AB and BD each
  fall short. Only after B learns J's commitment can it append N. N uses BCD
  alone. Start a fresh tally for each index; old replies cannot commit the
  next entry. A replica with N excludes A even if A has not heard about the
  change.
- A and D may each campaign once in term 2. Persist a self-vote before
  sending. For this conservative cut require candidate and elector eligible
  in both views; an eligible higher-term request deposes B even if the
  candidate's prefix is too short. Grant only for a prefix at least as long
  and at most one candidate per term. A candidate may count each matching
  reply once. Term 2 cannot append here; it blocks further local term-1
  writes. An isolated B can still think it leads.
- Independently delay, omit or repeat individual appends, vote requests and
  positive replies, including after B steps down. Already sent messages
  survive. Durable prefixes and votes identify the available replies because
  appends are sequential and each campaign has a single immutable request.
  A term-2 recipient refuses term-1 appends. Refusals are dropped;
  ignoring them models a sender that never learns the higher term. Assume
  atomic durable steps. No failed media, crashes, competing histories,
  further changes, term-2 proposals, liveness or service authorization.

Check at most one term-2 winner and that it includes every configuration
with durable quorum support, **even if replies are lost**. Check B cannot
learn a commitment without that support. As a negative control, let B and D
switch directly to BCD after catch-up while A and C remain on ABC. Partition
AC from BD. C can vote for A and B for D in the same term, producing two
winners even with perfect single voting. Replay those delayed votes with J:
BD alone must neither commit J nor elect D.
