# One execution attempt

An attempt starts **Pending**. Apply events in committed order, not wall-clock
order. Every cell below is the next state. An unchanged state is a no-op and
must not trigger another launch or stop request.

| State | Start | Cancel | Succeed | Fail |
| --- | --- | --- | --- | --- |
| Pending | Running | Cancelled | Pending | Pending |
| Running | Running | Cancelling | Succeeded | Failed |
| Cancelling | Cancelling | Cancelling | Cancelled | Cancelled |
| Succeeded | Succeeded | Succeeded | Succeeded | Succeeded |
| Failed | Failed | Failed | Failed | Failed |
| Cancelled | Cancelled | Cancelled | Cancelled | Cancelled |

- **Start** grants permission to execute. Running includes launch in progress;
  a failed launch reports Fail.
- **Cancel** before Start prevents execution. After Start it requests a stop,
  but cannot establish that the process has stopped.
- **Succeed** and **Fail** are final reports for this attempt. If Cancel won
  the race, either report confirms termination and records Cancelled. If the
  report won, a later Cancel cannot rewrite the outcome. Cancellation does
  not undo external side effects.

## Safety and limits

Terminal states never change. No attempt succeeds without starting. Once
cancellation is accepted, success is unreachable. Repeated events are idempotent.

The model assumes a single attempt and ordered, correctly attributed events.
It makes no progress guarantee: an unreachable executor can leave an attempt
Cancelling indefinitely. Silence is not a final report. Retry policy, fencing
stale reports from other attempts, persistence, and process supervision require
separate models.
