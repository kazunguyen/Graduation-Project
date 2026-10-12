#!/usr/bin/env python3
"""Validate ID/hash alignment of reusable Devign CPG and GraphVerb JSONL."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def rows(path: Path):
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if line.strip():
                yield line_number, json.loads(line)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--targets", type=Path, required=True)
    parser.add_argument("--cpg", type=Path, required=True)
    parser.add_argument("--graphverb", type=Path, required=True)
    args = parser.parse_args()

    target_map = {}
    for line_number, row in rows(args.targets):
        record_id = row.get("record_id")
        if not record_id or record_id in target_map:
            raise SystemExit(f"invalid/duplicate target record_id at line {line_number}: {record_id!r}")
        target_map[record_id] = row.get("code_sha256") or hashlib.sha256(str(row.get("code", "")).encode()).hexdigest()

    cpg_map = {row["record_id"]: row for _, row in rows(args.cpg)}
    graphverb_map = {row["record_id"]: row for _, row in rows(args.graphverb)}
    missing_cpg = sorted(set(target_map) - set(cpg_map))
    missing_graphverb = sorted(set(target_map) - set(graphverb_map))
    mismatches = []
    empty_graphs = 0
    exported_without_nodes = 0
    for record_id, code_sha256 in target_map.items():
        for name, artifact in (("cpg", cpg_map.get(record_id)), ("graphverb", graphverb_map.get(record_id))):
            if artifact is None:
                continue
            if artifact.get("code_sha256") != code_sha256:
                mismatches.append((name, record_id))
        if cpg_map.get(record_id, {}).get("graph_status") != "joern_exported":
            empty_graphs += 1
        elif not cpg_map.get(record_id, {}).get("nodes"):
            exported_without_nodes += 1

    report = {
        "target_count": len(target_map),
        "cpg_count": len(cpg_map),
        "graphverb_count": len(graphverb_map),
        "missing_cpg": len(missing_cpg),
        "missing_graphverb": len(missing_graphverb),
        "code_hash_mismatches": len(mismatches),
        "non_admissible_cpg_count": empty_graphs,
        "joern_exported_without_nodes": exported_without_nodes,
        "ready_for_graph_claim": not (missing_cpg or missing_graphverb or mismatches or empty_graphs or exported_without_nodes),
    }
    print(json.dumps(report, indent=2))
    return 0 if report["ready_for_graph_claim"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
