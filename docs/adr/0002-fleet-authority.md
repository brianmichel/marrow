# Keep explicit fleet membership separate from consensus

A fleet has one local placement authority (a private Marrow home) and trusted
execution targets. Membership is an operator grant to place work, not a Raft
vote. This lets an intermittently connected target reappear without changing
quorum. Losing the authority stops new placement through it; it neither kills
nor migrates accepted attempts. Multiple controllers are not replicas. Do not
advertise high availability until a separate membership protocol is verified.
