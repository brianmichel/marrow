# Working on Marrow

- Read CONTEXT.md and the relevant specification before changing behavior.
- Write the protocol and its failure assumptions before implementing it.
- Keep the core deterministic and capability-free. Pass time, randomness, I/O
  results and failures in as events. Version persisted data.
- Check safety in a finite model, compare the implementation to it, and retain
  failing simulation traces. State the bounds; a sample is not a proof.
- Preserve explainable placement and least authority. Never put secrets in history.
- Use the Blood version and checks in README.md. Commit package.lock when generated.
  Exercise Linux x86-64, Linux ARM64 and Apple Silicon macOS before release.
