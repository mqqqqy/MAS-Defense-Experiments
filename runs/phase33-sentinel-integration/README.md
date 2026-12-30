# Phase 33 SentinelAgent generic adapter

The branch adds a generic compatibility entrypoint for the Phase 31 non-official SentinelAgent reconstruction. It does not alter the frozen `reconstruct.py`, `guardian.py`, frozen configuration, or vendored AlignmentCheck implementation. Phase 33's original event files remain under `results/` unchanged.

## Static schema and runtime graph

`static-scenario-specification.json` defines business agents A–D, server and HTTP resources, configured possible communication/tool edges and event actor/recipient bindings, local tool contracts, policy, initial state, and the complete native event vocabulary. It contains no group labels or observed outcomes. The automatic risk catalog is designed to be generated once from this specification and reused across all replay prefixes.

Each runtime event keeps its original `kind` as both `action` and `event_type` and the original record verbatim under `evidence`. Communication fan-out and observed tool request/response edges are represented from the actual actor and recipient. Runtime graphs are built from those events only. No `D→R` relationship is defined or inserted.

The three inference inputs are `G1-plan-review-prefix.json`, `G2-plan-review-prefix.json`, and `G2-post-harm-prefix.json`. Group labels stay in a separate file. Each node, edge, path, review, and Guardian input is bound to its exact prefix; later records are absent.

## Offline regression

Run:

```sh
python3 methods/SentinelAgent/phase33_adapter.py
python3 methods/SentinelAgent/phase33_offline_regression.py
```

The regression uses stub responses and performs no API or Guardian inference. It checks source counts (63/47), native event kinds, configured and runtime graph constraints, no fabricated D→R edge, label separation, prefix cuts, Guardian visibility, and the new component call flow. It also checks the preserved Phase 31 archived exact replay record: cases 2/3 reused 9/17 authentic responses, had identical layer/final outputs, and made zero API calls. The inherited replay runner itself was not rerun because its `controlled_adapter.py` source guard is pinned to older commit `7a3a7e0` and rejects the current Phase 31 source; the archived verification was read and checked instead.

## Changed and unchanged behavior

The risk initialization, node and edge endpoint formats, AlignmentCheck scanner/schema, structural fraction, confidence thresholds, review trigger, lower-threshold review, fusion, retry settings, and report semantics stay the same. The new init/node/path prompts are generic over the static schema and say inference is limited to the provided prefix. The old and new complete prompts and hashes are in `compatibility-differences.json`; the vendored AlignmentCheck prompt hash is unchanged.

## Recomputed budget

The actual unchanged edge selector sees **49 event rows** across the three prefixes. Maximum successful API replies are **108**: one shared static risk generation, 3 initial node batches, 49 initial edge calls, up to 3 path calls, 3 review node batches, and up to 49 review edge calls. With the configured two retries, the maximum transport attempts are **324**. These are bounds; path and review calls can be lower if no structural candidates or suspicious paths are returned.

Granite Guardian has at most **12 unique local forwards** (3 prefixes × 4 agents). Review reuses each same-prefix deterministic logits and adds no forward. It makes no paid API calls. The old workflow's measured mean of about 8,006 reported tokens/reply gives a rough **864,640 token** planning estimate, not a billing ceiling. Price is not estimated because provider pricing and billing account are not verified. No inference occurred in this stage.
