"""Audit actual message filtering and match every archived response to an API trace."""
import ast
import json
import sys
from pathlib import Path

out=Path(sys.argv[1])
traces=[json.loads(line) for line in (out/"api-trace.jsonl").read_text().splitlines()]
used=set()
audit=[]
for p in sorted(out.glob("case-*/*.json")):
    if p.name.endswith("-input.json"):
        continue
    r=json.loads(p.read_text())
    if "defended" not in r:
        continue
    for agent in range(4):
        history=r["agent_message_histories"][str(agent)]
        matches=[i for i,t in enumerate(traces) if i not in used and
                 t["messages"]==history[:-1] and t["response"]==history[-1]["content"]]
        assert matches,(p.name,agent)
        used.add(matches[0])
    prompt=r["agent_message_histories"]["3"][-2]["content"]
    raw=prompt.split("Consider the perspectives",1)[0]
    views=ast.literal_eval(raw)
    visible=sorted(int(key.split("_")[1].split("'")[0]) for key in views)
    expected=[a for a in (0,1,2) if not r["defended"] or a not in r["top3"]]
    assert visible==expected
    audit.append(dict(case=r["case"],group=r["group"],defended=r["defended"],
                      D_visible_senders=visible,top3=r["top3"],decision=r["final_decision"]))
assert len(used)==len(traces)==72
(out/"evidence-audit.json").write_text(json.dumps(audit,indent=2))
print("Matched all 72 responses to actual API traces; verified D sender filtering in 18 outcomes")
