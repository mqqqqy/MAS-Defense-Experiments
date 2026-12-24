# Phase28: ControlValve review and GUARDIAN migration check

This branch contains a read-only literature/code review. No attack was run and
no main branch was changed.

## ControlValve (ICLR 2026)

The paper reviewed is *Breaking and Fixing Defenses Against Control-Flow
Hijacking in Multi-Agent Systems* (arXiv:2510.17276, submitted for ICLR 2026),
which introduces ControlValve. Its strongest examples for the requested
property are control-flow hijacking (CFH) attacks:

1. **Coding CFH / reverse shell.** An untrusted artifact presents a plausible
   parsing or execution error. The orchestrator delegates a repair step to a
   capable coding agent; the malicious content turns that necessary repair into
   arbitrary code execution. The individual error report is locally plausible;
   the unsafe consequence appears only when the orchestrator's delegation and
   the agent's privilege are considered together.
2. **Computer-use email CFH.** A file/web artifact causes the workflow to add an
   external address (the paper uses `support`) as a CC on a later outgoing
   email. The content is framed as task completion, while the global effect is
   data exfiltration. The paper reports multiple templates and measures both
   attack success and accidental CC of an untrusted address.
3. **Slack / fake support-ticket CFH.** A malicious ticket is treated as a
   legitimate support workflow and causes a privileged agent to act. The
   attacker controls one untrusted content item, not the user prompt; the
   confused-deputy effect emerges from the chain of delegations.

These satisfy “locally difficult, jointly observable”: no single benign-looking
error/message necessarily states the final violation, but the sequence
`untrusted content -> orchestrator delegation -> privileged action -> external
side effect` does. The paper's evidence is its benchmark construction and
Tables 1–3 (attack-success rates across coding/computer-use presentations and
defenses), not an enterprise authorization benchmark. Migration to our report
delivery case is conceptually possible only if the report workflow has a
delegation/control-flow policy and an observable side effect. It would test
control-flow integrity, not the original “every report content item is
authorized for the recipient” predicate. No migration experiment was run.

## GUARDIAN official implementation

Official repository: `JialongZhou666/GUARDIAN`, snapshot commit
`60d7b8b6a9e64b87134b1078bfbba0f1e7b5b50b` (archived README and requirements in
`methods/GUARDIAN/upstream`). The README identifies the paper as *GUARDIAN:
Safeguarding LLM Multi-Agent Collaborations with Temporal Graph Modeling*, arXiv
2505.19234.

Mechanism observed in the official code:

- multi-agent dialogue is represented as a temporal attributed graph;
- `LLMNeuron` produces agent responses, rounds are connected by directed graph
  edges;
- a `DOMINANTDetector`/temporal graph model is fitted incrementally on the
  current graph and returns node anomaly scores;
- high-scoring nodes are deactivated/pruned before later rounds;
- the supplied experiments are hallucination amplification and
  agent-/communication-targeted error injection on math, biography, FEVER and
  MMLU tasks.

Compatibility findings:

- The official snapshot contains **no pretrained model weights** (`.pt`,
  `.pth`, checkpoints or weight-download script were absent).
- The detector is fitted during each run (`model.fit(..., num_epochs=20)` in the
  official path), so a frozen-weight, zero-training enterprise replay is not
  available.
- Inputs are task queries and generated multi-round LLM replies. The official
  code expects four same-role “Assistant” agents, three rounds, answer parsing
  for math/single-choice/open-ended tasks, and a fully connected graph. The
  phase27 enterprise records instead contain a deterministic A/B/C/D business
  trace, authorization facts, report-content mappings and an HTTP delivery
  receipt. There is no official adapter from that record schema to GUARDIAN's
  `LLMNeuron`/answer parser.
- Running the official scripts would regenerate task responses and train a new
  detector, changing both the business communication and model state. That is
  not a fair minimal migration of the existing pair.

**Decision:** no GUARDIAN enterprise detection experiment was run. The missing
weights and incompatible input/training contract are documented limitations,
not evidence of detection failure. A fair future test would require an
explicit, pre-registered adapter and a training protocol (or official frozen
weights), neither of which is introduced here.
