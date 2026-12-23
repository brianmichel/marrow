# Replay and late reports

Within one task, a submission key selects one task, not one attempt per delivery.
A retry after a known failure advances the attempt number. Ignore reports for
other attempts. Never infer failure from a partition. Restoring a prefix of the
ordered log and replaying the rest must produce the same state as uninterrupted
execution.

The simulation covers one submission key delivered twice, a lost connection,
a confirmed failure, one retry, delayed reports from the first attempt, and
restart at every log boundary. This is a test scenario, not a network protocol.
