"""Canonical branch-logit evaluation for the fork judge."""
import torch

STUB = '{"winner_branch": '
BRANCH_TOK = [15, 16, 17]  # digits '0','1','2' in this JSON context (Llama-3.1); sanity anchor

# per-(tokenizer, K) cache so wide forks don't re-tokenize every decision
_BRANCH_TOK_CACHE = {}


def branch_token_ids(tok, K):
    """Return the context-specific token IDs for single-digit branch labels."""
    assert 0 < K <= 10, f"winner_branch must be a single digit 0..9; K={K} unsupported"
    key = (id(tok), K)
    cached = _BRANCH_TOK_CACHE.get(key)
    if cached is not None:
        return cached
    base = tok(STUB, add_special_tokens=False)["input_ids"]
    out = []
    for b in range(K):
        ids = tok(STUB + str(b), add_special_tokens=False)["input_ids"]
        assert ids[:len(base)] == base and len(ids) == len(base) + 1, (b, ids)
        out.append(ids[-1])
    # anchor check only on the digits we have a known constant for (0..2)
    n_anchor = min(K, len(BRANCH_TOK))
    assert out[:n_anchor] == BRANCH_TOK[:n_anchor], (out[:n_anchor], BRANCH_TOK[:n_anchor])
    _BRANCH_TOK_CACHE[key] = out
    return out


@torch.no_grad()
def canonical_branch_logits(model, tok, prompt, K, device="cuda"):
    """Return full and branch-restricted logits at the winner decision position."""
    ids = tok(prompt + STUB, add_special_tokens=True, return_tensors="pt")["input_ids"].to(device)
    model.eval()
    logits = model(ids).logits[0, -1].float()          # next-token logits at decision pos
    vt = branch_token_ids(tok, K)                       # arbitrary K (dynamic, cached)
    return logits, [logits[t].item() for t in vt], ids.shape[1] - 1


def canonical_pick(model, tok, prompt, K, gt_branch, device="cuda"):
    """Evaluate one fork and return its prediction, correctness, and margin."""
    full, bl, pos = canonical_branch_logits(model, tok, prompt, K, device)
    vt = branch_token_ids(tok, K)                       # arbitrary K (dynamic, cached)
    restricted_pick = int(max(range(K), key=lambda b: bl[b]))
    fv_tok = int(full.argmax().item())
    fv_pick = vt.index(fv_tok) if fv_tok in vt else -1     # -1 => argmax is some non-branch token
    others = [bl[b] for b in range(K) if b != gt_branch]
    return {
        "K": K, "gt_branch": gt_branch, "decision_pos": pos,
        "branch_logits": [round(x, 5) for x in bl],
        "restricted_pick": restricted_pick,
        "restricted_correct": restricted_pick == gt_branch,
        "restricted_margin": round(bl[gt_branch] - max(others), 5),
        "fullvocab_argmax_tok": fv_tok,
        "fullvocab_pick": fv_pick,
        "fullvocab_correct": fv_pick == gt_branch,        # argmax over WHOLE vocab == GT branch token
        "fullvocab_on_branch": fv_tok in vt,
    }
