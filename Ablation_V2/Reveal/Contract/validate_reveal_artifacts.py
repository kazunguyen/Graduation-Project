#!/usr/bin/env python3
"""Validate target/label/CPG/GraphVerb joins for the frozen ReVeal cohort."""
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
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--cpg", type=Path)
    parser.add_argument("--graphverb", type=Path)
    args = parser.parse_args()

    target_map = {}
    for line_number, row in rows(args.targets):
        record_id = row.get("record_id")
        if not record_id or record_id in target_map:
            raise SystemExit(f"invalid/duplicate target record_id at line {line_number}: {record_id!r}")
        digest = row.get("code_sha256") or hashlib.sha256(str(row.get("code", "")).encode()).hexdigest()
        target_map[record_id] = digest

    label_rows = {row["record_id"]: row for _, row in rows(args.labels)}
    report = {
        "target_count": len(target_map),
        "label_count": len(label_rows),
        "label_id_mismatch_count": len(set(target_map) ^ set(label_rows)),
        "cpg_count": None,
        "graphverb_count": None,
        "missing_cpg": None,
        "missing_graphverb": None,
        "code_hash_mismatches": 0,
        "joern_exported_count": 0,
        "nonempty_node_count": 0,
        "nonempty_edge_count": 0,
        "ready_for_graph_claim": False,
    }
    mismatches = []
    for record_id, digest in target_map.items():
        label = label_rows.get(record_id)
        if label and label.get("code_sha256") and label["code_sha256"] != digest:
            mismatches.append(("label", record_id))

    cpg_map = {}
    if args.cpg:
        cpg_map = {row["record_id"]: row for _, row in rows(args.cpg)}
        report["cpg_count"] = len(cpg_map)
        report["missing_cpg"] = len(set(target_map) - set(cpg_map))
        for record_id, digest in target_map.items():
            graph = cpg_map.get(record_id)
            if graph is None:
                continue
            if graph.get("code_sha256") != digest:
                mismatches.append(("cpg", record_id))
            if graph.get("graph_status") == "joern_exported":
                report["joern_exported_count"] += 1
            if graph.get("nodes"):
                report["nonempty_node_count"] += 1
            if graph.get("edges"):
                report["nonempty_edge_count"] += 1

    graphverb_map = {}
    if args.graphverb:
        graphverb_map = {row["record_id"]: row for _, row in rows(args.graphverb)}
        report["graphverb_count"] = len(graphverb_map)
        report["missing_graphverb"] = len(set(target_map) - set(graphverb_map))
        for record_id, digest in target_map.items():
            item = graphverb_map.get(record_id)
            if item is not None and item.get("code_sha256") != digest:
                mismatches.append(("graphverb", record_id))

    report["code_hash_mismatches"] = len(mismatches)
    report["ready_for_graph_claim"] = bool(args.cpg and args.graphverb) and not (
        report["missing_cpg"] or report["missing_graphverb"] or mismatches
        or report["nonempty_node_count"] != len(target_map)
        or report["nonempty_edge_count"] != len(target_map)
    )
    print(json.dumps(report, indent=2))
    return 0 if report["label_id_mismatch_count"] == 0 and not mismatches else 2


if __name__ == "__main__":
    raise SystemExit(main())
