"""Dependency-light frozen V2 prompt and GraphVerb helpers for staged inference."""
from __future__ import annotations
import csv, subprocess
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

SINK_APIS = {"strcpy","strcat","sprintf","gets","scanf","vsprintf","memcpy","memmove","memset","bcopy","malloc","calloc","realloc","free","alloca","kmalloc","kfree","kzalloc","vmalloc","read","write","fread","fwrite","recv","send"}

def prompt(code: str, graph: str, demos: list[dict]) -> str:
    text = f"[Function Under Analysis]\n{code[:4000]}\n\n[Security-Relevant Graph Analysis]\n{graph[:2000]}\n\n[Reference Examples]\n"
    for index, demo in enumerate(demos, 1): text += f"Example {index} ({demo['label']}):\n{demo['code'][:1500]}\n\n"
    return text + """[Analysis Instructions]
You are an expert C/C++ security researcher. Analyze the function above for vulnerabilities.
Think step by step:
Step 1 - Identify dangerous operations and external inputs.
Step 2 - Trace data flow from sources to sinks and missing bounds checks.
Step 3 - Check buffer bounds, null checks, integer safety, memory lifecycle, and error paths.
Step 4 - Compare with reference examples.
Step 5 - Final verdict: output exactly 'Vulnerable' or 'Non-vulnerable' on the last line.
"""

def graphverb(code: str, joern_parse: Path) -> str:
    with TemporaryDirectory(prefix="grace-staged-") as temporary:
        root, output = Path(temporary) / "input", Path(temporary) / "out"; root.mkdir(); (root / "function.c").write_text(code, encoding="utf-8")
        try: subprocess.run([str(joern_parse), str(root), str(output)], capture_output=True, text=True, timeout=30, check=False)
        except Exception: return "(No graph information available)"
        nodes_file, edges_file = list(output.rglob("nodes.csv")), list(output.rglob("edges.csv"))
        if not nodes_file or not edges_file: return "(No graph information available)"
        nodes, edges = {}, []
        try:
            with nodes_file[0].open(encoding="utf-8", errors="replace", newline="") as handle:
                for row in csv.DictReader(handle, delimiter="\t"):
                    node_id = str(row.get("key", row.get("id", ""))); nodes[node_id] = {"code": row.get("code", "").replace("\n", " ").strip(), "type": row.get("type", "")}
            with edges_file[0].open(encoding="utf-8", errors="replace", newline="") as handle:
                edges = [(str(row.get("start", "")), str(row.get("end", "")), row.get("type", "")) for row in csv.DictReader(handle, delimiter="\t")]
        except Exception: return "(No graph information available)"
    sinks = {node_id for node_id, info in nodes.items() if any(api in info["code"].lower() for api in SINK_APIS)} or {node_id for node_id, info in nodes.items() if "Call" in info["type"]}
    reverse = defaultdict(list)
    for source, destination, typ in edges:
        if typ in {"DDG", "CDG", "REACHING_DEF", "CALL"}: reverse[destination].append((source, typ))
    relevant, frontier, sliced = set(sinks), list(sinks), []
    for _ in range(3):
        next_frontier = []
        for destination in frontier:
            for source, typ in reverse[destination]: relevant.add(source); next_frontier.append(source); sliced.append((source, destination, typ))
        frontier = next_frontier
    dangerous = [f"- {info['code'][:120]} [{info['type']}]" for node_id, info in nodes.items() if node_id in relevant and any(api in info['code'].lower() for api in SINK_APIS)][:10]
    flows = [f"- Data flows from '{nodes.get(source, {}).get('code', '?')[:50]}' to '{nodes.get(destination, {}).get('code', '?')[:50]}'" for source, destination, typ in sliced if typ in {"DDG", "REACHING_DEF"}][:15]
    return ("\n\n".join((["Dangerous operations found:\n" + "\n".join(dangerous)] if dangerous else []) + (["Data flow analysis:\n" + "\n".join(flows)] if flows else []) + [f"Graph summary: {len(relevant)} relevant nodes, {len(sliced)} edges analyzed."]))[:2000]
