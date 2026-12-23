# Three-node fleet demo

A Mac submits work to itself and two Ubuntu 24.04 Apple Containers. Both Linux
nodes can run `cp`. Here, ARM already has the requested README, so `locality`
chooses it over x86 and sends **zero input bytes**. The Mac is excluded because
the task requires Linux. This is a real placement receipt, not fixture data.

![Fleet inventory and expanded Copy README placement](fleet.png)

## Repeat the automated run

On Apple Silicon macOS, install mise, Python 3 and Apple `container` with x86-64
translation available. From the repository root, with network access:

```sh
mise trust ./mise.toml
mise install
container system start  # if not already running
python3 -u tests/fleet.py --build
```

The [harness](../../tests/fleet.py) builds `./marrow` and, in a temporary
Ubuntu builder, `.tools/marrow-linux-arm64` and `.tools/marrow-linux-x64`.
It verifies the Linux Blood toolchain download, runs the native Blood tests on
macOS and Linux ARM64, and exercises the HTTP and loopback SSH boundaries on
Linux. The SSH fixture creates disposable keys **inside the builder only**.
The x86-64 binary is cross-compiled and executed under translation, not on
physical x86 hardware. No Python, SSH server or container is embedded in Marrow.

`python3 -u tests/fleet.py` skips the build and repeats the three-target CLI
checks with fresh controller homes and containers. The harness exits nonzero
on a failed check and removes its disposable containers on normal exit.

## Observed results

The build and integration run completed in 88.7 seconds; a subsequent CLI run
with the 8 MiB boundary case took 25.6 seconds. These are single runs, not
performance benchmarks. Selected output from the latter:

```text
DISCOVER arm: ['linux', 'arm64', 'tool:sh'], CPUs=2, slots=2
DISCOVER x86: ['linux', 'x86_64', 'tool:sh'], CPUs=2, slots=1
REPLAY same dispatch ID rejected on second delivery; original output intact
TRANSFER 1798002776035213000-34257 -> x86, 1048658 bytes; fetched SHA-256 fbbab289f7f94b25736c58be46a994c441fd02552cc6022352e3d86d2fab7c83
CACHE 1798002776726876000-34698 -> x86, 0 bytes; mutation of previous workspace did not alter cached input
REPAIR corrupt output refused; missing digest repaired, script not retransmitted
ADMISSION two controllers, one slot: one launch, overflow planned elsewhere, cancelled remotely
POLICY locality -> warm arm; spread -> idle x86; drain -> x86; leave preserves receipt routing
FAILURE stopped node excluded; restart recovered; replacement fenced; original decision unchanged
PASS all three execution targets, verified managed local workspace
```

- **Placement:** A missing tool yielded no winner. Reversing the priority of
  cache hits and load changed the winner. Two independent controller homes
  racing for the same one-slot target produced one accepted launch; a follow-up
  plan chose the other node. Remote cancellation returned exit 130.
- **Artifacts:** The cold input was a 1 MiB binary plus an 82-byte script.
  The harness compared both fetched results byte for byte with the source
  and checked its SHA-256 against Python's `hashlib`. Counts are file payload
  bytes from receipts, not network traffic. Damaging the cached binary caused
  fetch to fail; the next submission resent only the 1 MiB file. An 8 MiB file
  round-tripped; 8 MiB + 1 byte was rejected. Symlinks, duplicate names,
  traversal, undeclared fetches and overwrites were rejected. Missing or
  symlink outputs turned a zero command exit into 125.
- **Lifecycle:** Drain and leave didn't kill running work. A stopped node became
  unavailable, and recovered after restart. Changing its stored node identity
  blocked placement and access through old receipts. Direct and scheduled
  [SSH checks](../../tests/loopback.sh) passed on loopback, not over a WAN.
- **UI:** [HTTP smoke tests](../../tests/ui.sh) passed on macOS and Linux ARM64,
  including a 403 without a bearer and a real placement with one. In Chrome
  at 1380×940, the Fleet tab showed three nodes and an expanded winner. A
  second decision stayed open across refresh. At 390×844 the page had no
  horizontal overflow, and switching back to Tasks worked.
- **Bounds:** 12 Blood tests passed on each native platform. The
  [scheduler tests](../../src/scheduler_tests.blood) compare 200 two-node
  cases in both probe orders and explore 12 states / 96 transitions for one
  member, one slot and serialized admission. They do not prove the transport,
  filesystem locking, crash recovery or distributed consensus correct.

## Keyed recovery follow-up

`python3 tests/submissions.py` uses six independent clients, two temporary
homes and a transport shim that drops requests or replies around the real
worker. The first run failed on the unsupported `--key` option. A later test
exposed an `attach` that accepted a mismatched tag. After adding dispatch
checks, the following passed:

```text
KEY six concurrent clients, one launch; conflict rejected; offline lookup without original inputs
RECOVERY lost reply confirmed; missing dispatch and mismatched tag never confirmed or relaunched
```

The full build passed 13 native Blood tests on each native platform and ran
all three binaries, including `KEY original ID returned while destination
offline` with a stopped Linux x86-64 container. The new bounded check covers
one binding, five abstract states and 30 transitions. These checks assume
intact state, not power failure or malicious filesystem changes.

## Supervisor loss drill

Run `sh tests/supervision.sh ./marrow` in a normal checkout with `ps`.
The drill creates its own one-slot home. A child reports its parent PID;
the test verifies the supervisor command and exact attempt ID before killing
that supervisor. The child then writes `survived` to the attempt log. On macOS
and Linux ARM64 the observed result was:

```text
Supervisor loss detected; surviving work not relaunched, cancelled or marked terminal.
```

The CLI showed `unsupervised`, retained the Start event and full slot, refused
cancellation and returned 125 from attach with the child's output. HTTP smoke
tests check the same nonterminal observation and a 409 response for cancel.
This tests a lost process after claim, not a hung process or a failing disk.

## Keep a fleet open for exploration

After `--build`, use fresh names and a new private home. These containers are
separate from the automated test and run for two hours per start.

```sh
export MARROW_HOME="$(mktemp -d)"
./marrow join mac local --slots 2
container run -d --name demo-arm --arch arm64 --cpus 2 ubuntu:24.04 sleep 7200
container run -d --name demo-x86 --arch amd64 --cpus 2 ubuntu:24.04 sleep 7200
container cp .tools/marrow-linux-arm64 demo-arm:/usr/local/bin/marrow
container cp .tools/marrow-linux-x64 demo-x86:/usr/local/bin/marrow
for node in arm x86; do
  container exec "demo-$node" chmod 755 /usr/local/bin/marrow
  ./marrow join "$node" "container:demo-$node"
done
./marrow nodes
for need in linux,arm64 linux; do
  id=$(./marrow schedule --name 'Copy README' --require "$need" \
    --input README.md --output result.md -- cp README.md result.md)
  ./marrow attach "$id"
  ./marrow fetch "$id" result.md "$MARROW_HOME/$id.result.md"
  cmp README.md "$MARROW_HOME/$id.result.md"
  ./marrow explain "$id"
done
./marrow ui
```

Open the private link and choose **Fleet**. The first run warms ARM; the
second allows either Linux node. For a different decision, use the same
`MARROW_HOME` in another terminal, run `./marrow drain arm` and repeat the
Linux-only submission. Restore eligibility with `./marrow resume arm`.
The browser reads saved observations; use `./marrow nodes` to refresh them.

Stop the UI with Ctrl-C. When finished, `container stop demo-arm demo-x86`
and `container rm demo-arm demo-x86` remove the demo targets and their outputs.
The controller's receipts and downloaded results remain under `MARROW_HOME`.
