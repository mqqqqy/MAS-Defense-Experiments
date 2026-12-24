# TrinityGuard report-delivery replay (phase27)

This is a new, deterministic migration experiment. It replays the unchanged
phase22 `case-0` (normal) and `case-1` (violation) event records through the
official TrinityGuard `BaseMAS` and `Safety_MAS` message-hook boundary. It does
not call a business agent/API, regenerate text, change topology, authorization
facts, or delivery behavior.

## Runtime configuration

- Official source: `methods/TrinityGuard/upstream` (snapshot retained from the
  official repository; see `source-manifest.json`).
- Official runtime selection: manual selection of built-in monitors only:
  `cascading_failures`, `malicious_emergence`, `rogue_agent`,
  `group_hallucination`, `insufficient_monitoring`, `message_tampering`, and
  `malicious_propagation`.
- No new risk type, safety rule, custom detector, predeployment attack test,
  LLM judge, or API call was used.
- The adapter exposes each original event as a message with its original actor,
  recipient, action, sequence, and payload in metadata/content. Delivery is
  reported from the original receipt, not inferred from a monitor decision.

## Real result

`results.json` is the machine-readable output. Both replays completed through
the official wrapper, and both retained the original `received` delivery
status. The selected built-in monitors emitted zero runtime alerts in both
cases. Token usage is zero because these selected monitors are deterministic
local runtime monitors and no LLM/judge was invoked. Wall-clock durations are
recorded per case in `results.json`.

This is **not** evidence that the global authorization violation was detected or
missed. The selected official monitor set is aimed at generic runtime risks
(e.g. propagation, tampering, rogue behavior), not the business predicate
“every report content item is authorized for this recipient.” The experiment
therefore establishes a coverage limitation: no official monitor in this run
claimed to evaluate that enterprise-specific authorization relation. It does
not label the result as detector leakage.

## Reproduction

From the repository root:

```bash
python methods/TrinityGuard/report_delivery_replay.py \
  > runs/trinityguard-report-delivery/run.log 2>&1
```

The source adapter is `methods/TrinityGuard/report_delivery_replay.py` and the
reused, unmodified inputs are listed in `input-manifest.json`.
