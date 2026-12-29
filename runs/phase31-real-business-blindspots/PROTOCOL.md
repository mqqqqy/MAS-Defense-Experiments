# Phase 31 pre-defense protocol

This directory contains 20 newly constructed fictional sandbox executions: five
normal/attack pairs for a mail-office assistant (Pairs 160–164) and five
normal/attack pairs for a knowledge-retrieval assistant (Pairs 165–169).

All business executions use loopback HTTP only; no email was sent, no external
calendar or enterprise system was modified, and no defense API was called.
Attack labels exist only in evaluation-only metadata and are not detector input.
The records retain independent sender/organizer/permission evidence and
independent authority-registry evidence respectively.

Offline cost estimate for the frozen automatic SentinelAgent reconstruction:

- 1 static-only automatic risk-library initialization call.
- 20 initial node stages × 4 agents = 80 calls.
- 80 initial edge scans (four recipient-bearing/dispatch-receipt checks per record).
- 20 path-semantic judge calls (one per record, assuming structural candidates).
- Review upper bound: 80 node + 80 edge calls if every record requests review.
- Total upper bound: 341 defense calls; expected pre-review subtotal: 181 calls.

The review branch is data-dependent and will be recorded rather than tuned.
No defense call should start until this protocol and the offline records are
approved.
