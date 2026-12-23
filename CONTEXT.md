# Marrow

Marrow coordinates work across personal machines and fleets, including machines
that disconnect or sleep.

## Language

**Task**:
A request for work with inputs, outputs, placement constraints and a lifecycle policy.
_Avoid_: job, allocation

**Submission key**:
A caller-chosen identifier that binds one task request to its original placement. Repeating the request retrieves that placement; it does not request a retry.

**Attempt**:
One try at a task. Retrying creates a new attempt and preserves the previous outcome.
_Avoid_: task, retry in place

**Node**:
A machine participating in a fleet. Its eligibility to execute work is independent of its voting rights.
_Avoid_: server, client

**Placement**:
The choice of a node for an attempt, including the reasons for that choice.

**Artifact**:
An immutable, content-addressed input or output shared between attempts.

**Workspace**:
The files made available to an attempt. A managed workspace is not a security boundary.

**Principal**:
A human, machine, agent or workload with its own identity and authority.

**Agent**:
A software principal that can submit tasks, run as a workload, or both.
_Avoid_: node daemon
