"""Map the old ReVeal test-only Joern text cache to the pinned test cohort.

Only fills currently empty test graph cards. Existing whole-CPG cards are
preserved. Legacy cards explicitly record that the original node IDs were not
retained in the source cache.
"""
from __future__ import annotations

import collections
import hashlib
import json
import pickle
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PROJECT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from import_legacy_joern_cache import BuiltinsOnlyUnpickler, parse_edges, normalized_nodes
from reproduction_pipeline import fingerprint, read_graph_feature, write_graph_feature, write_json


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def load_pickle(path: Path) -> Any:
    with path.open("rb") as stream:
        return BuiltinsOnlyUnpickler(stream).load()


def import_reveal_test(cache_root: Path, manifest_path: Path) -> dict:
    processed_path = PROJECT / "Reveal_grace_enhanced" / "reveal_test_processed.json"
    old_cache_path = PROJECT / "GRACE-with-filters" / "features" / "cpg" / "reveal" / "v2_step3_cpg.pkl"
    targets_path = PROJECT / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "01_target_manifest" / "output" / "v5_reveal_test_full" / "targets.jsonl"
    current_graphs_path = PROJECT / "Ablation_V2" / "Reveal" / "Code-CPG" / "reveal_test_full" / "graphs.jsonl"
    for path in (processed_path, old_cache_path, targets_path, current_graphs_path):
        if not path.is_file():
            raise FileNotFoundError(path)

    old_rows = json.loads(processed_path.read_text(encoding="utf-8"))
    with_targets = [json.loads(line) for line in targets_path.read_text(encoding="utf-8").splitlines() if line]
    current_graphs = [json.loads(line) for line in current_graphs_path.read_text(encoding="utf-8").splitlines() if line]
    old_cache = load_pickle(old_cache_path)
    for key in ("test_node_list", "test_edge_list"):
        if len(old_cache.get(key, [])) != len(old_rows):
            raise ValueError(f"Legacy cache length mismatch for {key}")

    old_hashes = [sha256_text(row["func"]) for row in old_rows]
    target_hashes = [row["code_sha256"] for row in with_targets]
    if len(old_hashes) != len(target_hashes) or old_hashes != target_hashes:
        raise ValueError("Old ReVeal cache cohort/order does not exactly match the pinned target manifest")

    grouped: dict[str, list[dict]] = collections.defaultdict(list)
    for position, code_hash in enumerate(old_hashes):
        node_text = normalized_nodes(str(old_cache["test_node_list"][position]))
        edge_text = str(old_cache["test_edge_list"][position])
        edges = parse_edges(edge_text)
        if node_text.strip() and edges:
            # Extract only Joern-style CamelCase node labels. The flattened old
            # serializer did not preserve node IDs or an ID-to-edge mapping.
            node_types = re.findall(r"(?<![A-Za-z0-9_])([A-Z][A-Za-z0-9_]*)\s*\(", node_text)
            grouped[code_hash].append({
                "position": position,
                "node_text": node_text,
                "edge_text": edge_text,
                "edges": edges,
                "node_types": node_types,
            })

    current_empty = {row["code_sha256"] for row in current_graphs if row.get("graph_status") != "joern_exported"}
    ambiguous = []
    imported = preserved_v3 = reused_legacy = no_legacy_graph = 0
    for code_hash in sorted(current_empty):
        candidates = grouped.get(code_hash, [])
        if not candidates:
            no_legacy_graph += 1
            continue
        signatures = {
            (r["node_text"], tuple(sorted(collections.Counter((e["src"], e["dst"], e["label"]) for e in r["edges"]).items())), tuple(r["node_types"]))
            for r in candidates
        }
        if len(signatures) != 1:
            ambiguous.append(code_hash)
            continue
        chosen = min(candidates, key=lambda row: row["position"])
        card = cache_root / code_hash
        feature_path = card / "features.json.gz"
        if feature_path.is_file():
            existing = read_graph_feature(feature_path)
            if existing.get("code_sha256") != code_hash:
                raise ValueError(f"Existing feature card hash mismatch: {feature_path}")
            if existing.get("schema") == "joern_whole_graph_v3":
                preserved_v3 += 1
                continue
            if existing.get("schema") == "joern_legacy_text_v1":
                reused_legacy += 1
                continue
            raise ValueError(f"Unknown existing graph card schema: {existing.get('schema')!r}")
        nodes = [{"id": f"legacy-ast-{i}", "type": kind, "code": ""} for i, kind in enumerate(chosen["node_types"])]
        if not nodes:
            nodes = [{"id": "legacy-node-text", "type": "LEGACY_SERIALIZED_NODE_TEXT", "code": chosen["node_text"][:8192]}]
        feature = {
            "schema": "joern_legacy_text_v1",
            "code_sha256": code_hash,
            "nodes": nodes,
            "edges": chosen["edges"],
            "simsbt": chosen["node_types"],
            "ast_edge_tokens": chosen["edge_text"].split(),
            "edge_types": dict(collections.Counter(edge["label"] for edge in chosen["edges"])),
            "simsbt_method": "legacy_reveal_flattened_joern_node_type_prefix_v1",
            "graph_status": "legacy_joern_text_mapped",
            "exported_node_count": len(nodes),
            "exported_edge_count": len(chosen["edges"]),
            "legacy_node_ids_available": False,
            "legacy_provenance": {
                "source_cache": str(old_cache_path),
                "source_cache_sha256": sha256_file(old_cache_path),
                "source_processed_data": str(processed_path),
                "source_processed_data_sha256": sha256_file(processed_path),
                "source_code_sha256": code_hash,
                "legacy_split": "test",
                "legacy_split_position": chosen["position"],
                "duplicate_policy": "require identical serialized node text, edge multiset, and extracted node types",
            },
        }
        feature["feature_sha256"] = fingerprint(feature)
        write_graph_feature(feature_path, feature)
        imported += 1

    report = {
        "schema": "legacy_reveal_test_joern_import_v1",
        "status": "complete",
        "dataset": "reveal",
        "split": "test",
        "join_key": "exact SHA-256 of UTF-8 function code",
        "cohort_check": "all 2274 old processed rows match pinned target code_sha256 in exact order",
        "cache_root": str(cache_root),
        "source_cache": str(old_cache_path),
        "source_cache_sha256": sha256_file(old_cache_path),
        "source_processed_data": str(processed_path),
        "source_processed_data_sha256": sha256_file(processed_path),
        "canonical_test_rows": len(with_targets),
        "current_empty_graph_rows": len(current_empty),
        "old_cache_nonempty_node_rows": sum(bool(v) for v in old_cache["test_node_list"]),
        "old_cache_nonempty_edge_rows": sum(bool(v) for v in old_cache["test_edge_list"]),
        "imported_fallback_cards": imported,
        "existing_v3_cards_preserved": preserved_v3,
        "existing_legacy_cards_reused": reused_legacy,
        "no_legacy_graph_for_current_empty_rows": no_legacy_graph,
        "ambiguous_duplicate_hashes_skipped": ambiguous,
        "feature_note": "Fallback text graph only; legacy cache omitted original node IDs and node-to-edge mapping. Imported only where current whole-CPG test graph is empty.",
    }
    write_json(manifest_path, report)
    return report


if __name__ == "__main__":
    cache_root = HERE / "shared_cache" / "joern"
    manifest_path = HERE / "shared_cache" / "legacy_reveal_test_import_manifest.json"
    result = import_reveal_test(cache_root, manifest_path)
    print(json.dumps(result, indent=2, ensure_ascii=False))
