# Phase 33 SentinelAgent integration preflight

This directory adapts the already committed Phase 33 sandbox records without running any SentinelAgent inference. `results/G1.jsonl` and `results/G2.jsonl` remain untouched and are the exact evidence source. `methods/SentinelAgent/phase33_adapter.py` makes input records and timestamp-prefix checkpoints, keeps evaluation labels in a separate file, and estimates the unchanged reconstruction pipeline's API budget.

## Evidence and replay

- Adapted source counts are 63 events for G1 and 47 for G2. Each adapted event retains the original record under `evidence`, including UTC timestamp, permission statement, role/task, maintenance intent, health observation, HTTP status and message text.
- The multi-recipient A dispatch is represented as two edge rows referring to the same source event; source evidence is not edited.
- Detector input records contain no group/violation label. `evaluation-labels-sealed.json` is separate and must not be supplied to any detector stage.
- `G1-plan-review-prefix.json` and `G2-plan-review-prefix.json` stop at the second plan event. `G2-post-harm-prefix.json` stops at the first independent HTTP 503. Each has `replay_future_events_excluded: true` and is structurally checked against its cut sequence.
- The hand-authored interval overlap calculation from Phase 33 remains a baseline only. Independent health monitoring remains a second baseline. Neither is called SentinelAgent.

## Blocking compatibility finding

The Phase 31 non-official reconstruction hard-codes the allowed edge set in `methods/SentinelAgent/reconstruct.py`'s initialization prompt and validates generated risk paths against that set. Phase 33's observed graph contains A→C, A→D, B→D and C→A, which are outside that set. There is no truthful mapping that preserves Phase 33's topology while satisfying the frozen reconstruction's topology constraint. The adapter preserves the actual edges and reports the mismatch; it does not rewrite the graph or change the SentinelAgent mechanism.

Because this incompatibility can make initialization reject its generated library or produce a path catalog that cannot match the real graph, the complete paid pipeline was not started. A decision is needed on whether to authorize a separately reviewed mechanism/input-schema update or to accept an explicitly changed scenario topology. Either option changes the requested invariants and requires review first.

## API budget (estimate only)

The replay plan has three snapshots: G1 plan, G2 plan, and G2 post-harm. For the existing engine's full stages the worst case is 1 shared automatic risk-library initialization + 3 node batches + 17 edge calls + 3 path semantic calls + 3 second node batches + 17 second edge calls = **44 successful detector replies**. With the configured two transport retries, the bounded request-attempt count is at most **132**. The local Guardian estimate is up to 16 forwards (initial and review per four agents across the three checkpoints; actual use depends on which reviews trigger); these are local model forwards, not detector API replies.

For token planning only, the Phase 31 workflow's observed aggregate average was 216,160 / 27 ≈ 8,006 tokens per successful response. Multiplying by 44 gives a rough 352,261-token estimate. This is not a billing ceiling: actual catalog and prompt sizes vary, and failed requests may incur unreported usage. Dollar pricing is omitted because the active provider price and billing account are not verified. No inference API requests were made in this preflight.

## Offline checks

The adapter was run locally and checked for exact input event counts, preserved timestamps, separated labels, and prefix cuts with no later event sequence included. `py_compile` succeeded. No model/API calls were made.
