"""Audit rendered graph lists in existing ablation prompts; never call an LLM."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import yaml

HERE = Path(__file__).resolve().parent
GRAD = HERE.parent


def file_hash(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()


def count_graph(prompt):
    if "### GRAPH CONTEXT" not in prompt or "### REFERENCE EXAMPLES" not in prompt:
        raise ValueError("Unknown contract template; cannot assert graph budget")
    graph=prompt.split("### GRAPH CONTEXT",1)[1].split("### REFERENCE EXAMPLES",1)[0].strip()
    nodes=edges=0
    mode=None
    recognized=False
    for line in graph.splitlines():
        text=line.strip()
        if text in {"SLICE NODES:","NODES:"} or text.startswith("NODES ("):
            mode="nodes"
            recognized=True
        elif text in {"SLICE EDGES:","EDGES:"}:
            mode="edges"
            recognized=True
        elif text=="SINK NODES:":
            mode="sink"
        elif text.startswith("- "):
            nodes+=mode=="nodes"
            edges+=mode=="edges"
        elif mode=="nodes" and " | " in text:
            nodes+=1
        elif mode=="edges" and " -> " in text:
            edges+=1
    unavailable=not graph or "GRAPH UNAVAILABLE" in graph or "JOERN PDG STATUS" in graph
    if not recognized and not unavailable:
        raise ValueError("Unknown graph serialization; cannot assert graph budget")
    return nodes,edges


def audit():
    contract_path=HERE/"evaluation_contract.yaml"
    contract=yaml.safe_load(contract_path.read_text(encoding="utf-8"))
    caps=contract["prompt_context_policy"]["truncation_policy"]
    records=[]
    for dataset in ("Devign","Reveal"):
        for path in sorted((GRAD/"Ablation_V2"/dataset/"Ablations").glob("*/test/prompts/prompts.jsonl")):
            count=over_nodes=over_edges=max_nodes=max_edges=0
            with path.open(encoding="utf-8") as f:
                for line in f:
                    if not line.strip(): continue
                    nodes,edges=count_graph(json.loads(line)["prompt"])
                    count+=1
                    max_nodes,max_edges=max(max_nodes,nodes),max(max_edges,edges)
                    over_nodes+=nodes>caps["graph_nodes_max"]
                    over_edges+=edges>caps["graph_edges_max"]
            records.append({"dataset":dataset.lower(),"arm":path.parents[2].name,"path":str(path.relative_to(GRAD)),"prompt_file_sha256":file_hash(path),"prompt_count":count,"rendered_nodes_max":max_nodes,"rendered_edges_max":max_edges,"prompts_over_node_cap":over_nodes,"prompts_over_edge_cap":over_edges})
    return {"contract_revision":contract.get("contract_revision",contract["contract_version"]),"contract_sha256":file_hash(contract_path),"graph_nodes_max":caps["graph_nodes_max"],"graph_edges_max":caps["graph_edges_max"],"counting_scope":"explicit graph node/edge lists after prompt rendering; sink summaries excluded","arms":records,"all_recorded_prompts_within_caps":bool(records) and not any(r["prompts_over_node_cap"] or r["prompts_over_edge_cap"] for r in records)}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report",type=Path,default=HERE/"graph_budget_audit.json")
    args=p.parse_args()
    report=audit()
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="arms"},ensure_ascii=False,indent=2))
    for row in report["arms"]:
        print(row["dataset"],row["arm"],row["prompt_count"],row["rendered_nodes_max"],row["rendered_edges_max"])
