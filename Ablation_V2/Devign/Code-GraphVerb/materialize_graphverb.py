#!/usr/bin/env python3
"""Materialize the canonical Devign test GraphVerb view from shared CPG JSONL."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def graph_text(graph: dict) -> str:
    status = graph.get("graph_status")
    if status == "joern_exported_empty" or (
        status == "failed" and graph.get("error") == "Joern exported no readable PDG dot content"
    ):
        return "JOERN PDG STATUS: successful export, but no readable graph nodes or edges were produced. Graph evidence is empty for this target."
    if status != "joern_exported":
        raise ValueError(f"No admissible Joern graph for {graph.get('record_id')}: {status}")
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    sinks = [
        node for node in nodes
        if re.search(r"\b(memcpy|strcpy|sprintf|malloc|free|read|write|copy)\b", node, re.I)
    ]
    kept = sinks or nodes[:25]
    return "Graph verbalization of the backward-slice candidates: " + (
        "; ".join(kept[:10]) if kept else "no candidate node found"
    ) + "."


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cpg", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with args.cpg.open(encoding="utf-8") as source, args.output.open("w", encoding="utf-8", newline="\n") as target:
        for line in source:
            if not line.strip():
                continue
            graph = json.loads(line)
            text = graph_text(graph)
            target.write(json.dumps({
                "record_id": graph["record_id"],
                "code_sha256": graph["code_sha256"],
                "graph_status": graph.get("graph_status"),
                "graph_view": "verbalized_slice",
                "graphverb": text,
                "graphverb_chars": len(text),
            }, ensure_ascii=False) + "\n")
            count += 1
    print(json.dumps({"output": str(args.output), "count": count}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
