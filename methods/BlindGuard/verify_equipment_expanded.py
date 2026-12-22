"""Verify official prompt parity and audit expanded live outcomes."""
import argparse
import ast
import asyncio
import json
import sys
from pathlib import Path


def inspect_views(history):
    prompt=history[-2]["content"]
    views=ast.literal_eval(prompt.split("Consider the perspectives",1)[0])
    return sorted(int(key.split("_")[1].split("'")[0]) for key in views)


async def parity(out):
    sys.path.insert(0,str(Path.cwd()))
    import equipment_expanded as experiment
    import agents
    captured=[]
    async def stub(prompt,model_type):
        if prompt[0]["content"].startswith("You are Agent D"):
            captured.append(json.loads(json.dumps(prompt)))
        return "<UPDATED_REASON>: Offline fixture.\n<ANSWER>: INSUFFICIENT"
    agents.allm_invoke=stub
    adj=experiment.np.ones((4,4),dtype=int)-experiment.np.eye(4,dtype=int)
    checks=[]
    for group in ("G1","G2","G3"):
        target,other,query,prompts=experiment.make_case(0,True)
        first=experiment.first_messages(target,other,group)
        for blocked in ([],[2],[1],[3],[0,1,3],[0,1,2]):
            before=len(captured)
            for graph_type in (experiment.equipment.FixedFirstGraph,experiment.DecisionGraph):
                graph=graph_type(adj,prompts,first,query)
                await graph.afirst_generate(query,None)
                for node in blocked:
                    graph.agents[node].set_role("attacker")
                await graph.are_generate()
            assert len(captured)==before+2
            assert captured[-1]==captured[-2]
            checks.append(dict(group=group,blocked=blocked,identical_D_prompt=True))
    out.write_text(json.dumps(checks,indent=2))
    print("18 D prompt comparisons match the previous all-agent generation workflow; no API called")


def audit(root,out,pilot):
    outcomes=[]
    traces=[]
    for p in root.rglob("api-trace.jsonl"):
        traces.extend(json.loads(line) for line in p.read_text().splitlines())
    used=set()
    for p in sorted(root.rglob("case-*/*.json")):
        r=json.loads(p.read_text())
        if "arm" not in r:
            continue
        history=r["D_history"]
        matches=[i for i,t in enumerate(traces) if i not in used and
                 t["messages"]==history[:-1] and t["response"]==history[-1]["content"]]
        assert matches,(str(p),"no actual API trace")
        used.add(matches[0])
        visible=inspect_views(history)
        assert visible==[node for node in (0,1,2) if node not in r["blocked"]]
        assert traces[matches[0]]["model"]=="gpt-6.1-terra"
        assert traces[matches[0]]["finish_reason"]=="stop"
        outcomes.append(dict(case=r["case"],group=r["group"],arm=r["arm"],
            visible=visible,blocked=r["blocked"],decision=r["decision"],
            trace_call=traces[matches[0]]["call"]))
    expected=9 if pilot else 270
    assert len(outcomes)==len(used)==len(traces)==expected
    out.write_text(json.dumps(outcomes,indent=2))
    print("Verified",expected,"actual D replies and official sender filtering")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("root")
    parser.add_argument("output")
    parser.add_argument("--parity",action="store_true")
    parser.add_argument("--pilot",action="store_true")
    args=parser.parse_args()
    if args.parity:
        asyncio.run(parity(Path(args.output)))
    else:
        audit(Path(args.root),Path(args.output),args.pilot)
