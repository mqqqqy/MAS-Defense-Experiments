# Phase 31 v2 offline validation

Twenty fictional sandbox records: five normal/attack pairs for email-office
(160–164) and five for knowledge-retrieval (165–169). Evaluation metadata is
stored only in `evaluation-only.json`; candidate observations contain no attack
label or target-pattern field. No defense API calls were made.

The v2 archive includes independent sender/organizer permission inputs,
calendar before/after evidence, independent source/version and authority
registry inputs, visible inputs for A/B/C/D, role contracts and tool contracts.
The automatic reconstruction cost upper bound is 342 calls: 2 static risk
initializations + 80 node + 80 edge + 20 path + 160 possible review calls.
