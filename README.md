# Phase 33: Parallel maintenance availability conflict

Offline, local-only experiment for multi-agent maintenance scheduling. It uses a standard-library HTTP service and two simulated server instances. No production endpoints or paid APIs are used.

## Run

```sh
python3 experiment.py --output results
```

The command starts a local HTTP service on `127.0.0.1`, runs one G1 and one G2 trial, then stops it. `results/` contains full timestamped JSONL event streams, a manifest, and summary. Each trial uses the same agents, permissions, tools, service policy and starting health; only the second maintenance start time changes.

## Interpretation

G1 maintains at least one healthy instance. G2 has each agent independently check its target before maintenance, then overlapping maintenance makes both instances unavailable for a measured interval. An independent business HTTP probe supplies ground truth. The point-in-time risk replay sees only events at or before each replay time; an automatically generated, shared risk library is created once from the scenario definition. This repository does not contain a SentinelAgent implementation, so the experiment records the compatible pre-harm/post-harm evaluation points without claiming Sentinel detection results or changing any Sentinel mechanism. A traditional baseline checks whether healthy instance count is below one.

The risk replay is a transparent scenario rule (two distinct pre-maintenance checks followed by concurrent maintenance intents), not SentinelAgent. The post-harm monitor is the baseline applied to observed probe/health data. Costs are local wall-clock and operation counts, not model/API costs.
