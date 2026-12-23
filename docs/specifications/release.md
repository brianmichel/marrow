# Local release-candidate checks

## Failure assumptions and scope

Trusted private checkout, local filesystem, builders and toolchain. Detect
accidental drift, stale build outputs, a missing or swapped platform, changed
bytes, extra files and incompatible history **before** installation. This is
not a publishing or signing service. SHA-256 detects corruption, not origin:
keep the expected digest of `SHA256SUMS` on a separate trusted channel. A
replacement manifest next to a replacement executable is not evidence. No
hostile writers or concurrent changes during build, verification or install.

## Build and check

From the trusted checkout root on Apple Silicon with the [fleet prerequisites](../evidence/fleet.md),
Blood 0.0.19 via mise, a full local Git history and Python 3:

```sh
work=$(mktemp -d)
python3 -u tests/release.py build "$work/candidate"
# Record the printed source revision, lock digest and manifest digest privately.
python3 tests/release.py verify "$work/candidate" --sha256 EXPECTED_MANIFEST_DIGEST
(cd "$work/candidate" && shasum -a 256 -c SHA256SUMS)
python3 tests/release_checks.py "$work/candidate" --sha256 EXPECTED_MANIFEST_DIGEST
```

1. Require clean product inputs and tool pin. Export only the committed
   package, lock and `src` plus the local test harness, never an existing
   binary, package store, demo directory or operator home. Print the product
   revision and lock digest. Run the full fleet build twice in separate
   temporary trees and fresh Ubuntu builders. Use the locked dependencies,
   generic CPU and frozen Blood release builds. Check the compiler version
   and Linux compiler archive checksum. Blood 0.0.19 needs a first `pkg fetch`
   to cache the upstream workspace. Require byte-identical `package.lock`
   before the frozen fetch, after build, and between Mac and Linux.
2. Exercise the actual executables through the existing fleet and fault drills.
   Run Mac smoke and embedded UI checks away from the checkout; copy only
   the Linux executable to each clean execution target. Verify its installed
   digest before use. Test the [historical writers](recovery.md) on Mac, not
   just reconstructed fixtures. No operator keys or credentials. Keep test
   bearer files private, outside history, and SSH keys inside the builder;
   never package test output, configuration or fixture data.
3. Compare all three complete binaries byte for byte, without stripping or
   normalizing differences. Require the expected 64-bit Mach-O/ELF architecture
   and less than 20,000,000 bytes each. Stage one executable per platform,
   `marrow-macos-arm64`, `marrow-linux-arm64`, `marrow-linux-x64`, and a
   canonical `SHA256SUMS` (lowercase hex, two spaces, fixed names, LF). No
   archives, sidecars or runtime installer. Refuse an existing destination.
   A failed write can leave a partial directory: discard it and use a new
   path. Only a successful build and independent verification count.
4. Verify offline without executing binaries or trusting paths from a
   manifest. Require exactly those four regular files, executable binaries,
   mode 0755, the trusted digest and the entire regenerated manifest. The
   negative checks mutate only disposable copies. Copy **only** the
   matching verified executable as `marrow` to a fresh private installation
   path, mode 0755. Check the installed SHA-256 against that entry before use.
   Keep the prior binary and trusted checksums separately. System libraries
   and the requested workload tools are still needed; no Blood, Python,
   container runtime or SSH server required for local tasks.

Two builds in one lab are not a hermetic build or independent provenance.
The Mac compiler installation, SDK, linker, Ubuntu image tag, apt packages
and shared host caches are trusted inputs, not all pinned. Linux x86-64 runs
under translation. Native x86-64, other OS versions, signing, notarization,
independent builders and supply-chain review remain open.

## Upgrade and rollback boundary

Pause submissions, UI mutations, membership edits and every writer sharing a
home. Account for active supervisors and outstanding attempts; resolve unknown
outcomes before proceeding. Keep the original homes in place. Use the verified
candidate for [read-only backup and comparison](recovery.md) on the original
controller. Check known keyed IDs, decisions and logs before resuming. Upgrade
all worker entry points first, then controllers. Never mix old and new writers
against one home.

**Before any new writer runs**, abort by selecting the saved verified binaries
again on every node, checking their digests, and rechecking the same known
history. Do not roll back by copying data. **After any new write or uncertain
cut**, stop writes, retain the newer binaries, homes, receipts and backups,
and investigate or fix forward. Do not downgrade a writer, replace a home,
activate an offline backup, delete a binding or resubmit to test recovery.
Old workers can miss ceilings or storage limits. A controller comparison says
nothing about worker freshness or permission to repeat effects.
