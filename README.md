# Marrow

Marrow is an experimental task orchestrator written in [Blood](https://github.com/anomalyco/blood).
The goal: run work on your own machines, disconnect, and come back to a durable
record of what ran, where, why, and with which inputs and outputs.

**Status:** a deterministic lifecycle for one execution attempt and an executable
model for checking it. No daemon, network, or process execution yet.

## Check the model

[mise](https://mise.jdx.dev/) installs the Blood toolchain pinned in
[`mise.toml`](mise.toml) from upstream GitHub releases. From the repository root:

```sh
mise trust ./mise.toml
mise install
mise exec -- blood pkg fetch
mise exec -- blood test
mise exec -- blood check
mise exec -- blood lint
```

With mise activated in your shell, you can omit `mise exec --`.
`blood pkg fetch` installs the `verify` test dependency pinned in `package.lock`.
The [model](src/attempt_tests.blood) enumerates all four events in each of six
reachable states. A conformance test compares the [core](src/attempt.blood)
against that model, including duplicate events and cancellation races.
This check covers only the [single-attempt specification](docs/specifications/attempt.md).

## Direction

One binary per platform, one task model from a laptop to a fleet. Start with
native execution on Apple Silicon macOS and Linux x86-64/ARM64. Broaden Linux
architecture coverage as Blood supports it. Keep the CLI and typed API usable
without authoring configuration files or installing external services.

- [Vocabulary](CONTEXT.md)
- [Architecture and milestones](docs/architecture.md)
- [Why the core is deterministic](docs/adr/0001-deterministic-core.md)

Licensed under [Apache-2.0](LICENSE).
