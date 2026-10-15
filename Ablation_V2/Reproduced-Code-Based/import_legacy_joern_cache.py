"""Import the old Paper-Based Devign Joern text cache by source-code hash.

The imported card schema is intentionally marked legacy: the old notebooks
discarded node IDs and did not persist native Joern CPG binaries.  Cards are
shared by the Reproduced-Code-Based and Reproduced-Paper-Based pipelines.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pickle
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
from reproduction_pipeline import file_hash, fingerprint, read_graph_feature, write_graph_feature, write_json


class BuiltinsOnlyUnpickler(pickle.Unpickler):
    """Read the expected dict/list/string legacy cache without loading globals."""
    def find_class(self, module: str, name: str) -> Any:
        raise pickle.UnpicklingError(f"Global object is not allowed: {module}.{name}")


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def code_of(row: dict) -> str:
    for key in ("func", "function", "code", "processed_func"):
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def parse_edges(value: str) -> list[dict]:
    result = []
    for token in value.split():
        match = re.fullmatch(r"([^\s\[\]]+)->([^\s\[\]]+)\[([^\]]+)\]", token)
        if not match:
            raise ValueError(f"Unrecognized legacy Joern edge token: {token[:120]!r}")
        result.append({"src": match.group(1), "dst": match.group(2), "label": match.group(3)})
    return result


def parse_simsbt(value: str) -> list[str]:
    # The old paper notebook serialized a node type on each opening paren.
    return re.findall(r"\(\s*([^\s()]+)", value)


def cache_rows(repo: Path) -> tuple[list[dict], dict, dict]:
    run = repo / "runs" / "v1-devign"
    source_path = run / "function.json"
    cache_path = run / "joern_cache.pkl"
    if not source_path.is_file() or not cache_path.is_file():
        raise FileNotFoundError("Expected function.json and joern_cache.pkl under runs/v1-devign")
    rows = json.loads(source_path.read_text(encoding="utf-8"))
    indices = list(range(len(rows)))
    random.Random(42).shuffle(indices)
    n_train, n_val = int(len(rows) * .8), int(len(rows) * .1)
    split_rows = {
        "train": [rows[i] for i in indices[:n_train]],
        "validation": [rows[i] for i in indices[n_train:n_train + n_val]],
        "test": [rows[i] for i in indices[n_train + n_val:]],
    }
    with cache_path.open("rb") as stream:
        cache = BuiltinsOnlyUnpickler(stream).load()
    for split in ("train", "test"):
        expected = len(split_rows[split])
        for suffix in ("node", "edge", "sbt"):
            key = f"{split}_{suffix}_list"
            if not isinstance(cache.get(key), list) or len(cache[key]) != expected:
                raise ValueError(f"Legacy cache order/length mismatch for {key}: expected {expected}")
    return split_rows, cache, {
        "function_json": str(source_path),
        "function_json_sha256": file_hash(source_path),
        "joern_cache": str(cache_path),
        "source_cache_sha256": file_hash(cache_path),
    }


def normalized_nodes(value: str) -> str:
    # Remove only worker-specific filenames that were embedded in Joern's
    # synthetic File node. All graph content remains unchanged.
    return re.sub(r"_joern_tmp_\d+/func_\d+\.c", "<SOURCE_FILE>", value)


def import_cache(repo: Path, cache_root: Path, manifest_path: Path) -> dict:
    split_rows, cache, source = cache_rows(repo)
    grouped: dict[str, list[dict]] = defaultdict(list)
    for split in ("train", "test"):
        for position, row in enumerate(split_rows[split]):
            code = code_of(row)
            if not code:
                continue
            node_text = normalized_nodes(str(cache[f"{split}_node_list"][position]))
            edge_text = str(cache[f"{split}_edge_list"][position])
            sbt_text = str(cache[f"{split}_sbt_list"][position])
            edges = parse_edges(edge_text)
            simsbt = parse_simsbt(sbt_text)
            if not node_text.strip() or not edges:
                continue
            code_hash = sha256_text(code)
            grouped[code_hash].append({
                "code": code,
                "nodes_text": node_text,
                "edges_text": edge_text,
                "edges": edges,
                "simsbt": simsbt,
                "split": split,
                "position": position,
            })

    cache_root.mkdir(parents=True, exist_ok=True)
    imported = existing_v3 = existing_legacy = conflicts = 0
    duplicate_hashes = 0
    conflict_hashes = []
    for code_hash, rows in grouped.items():
        if len(rows) > 1:
            duplicate_hashes += 1
        # Same code may appear more than once. Edge row order varied in seven
        # duplicate pairs, so compare edge sets; choose a deterministic first
        # row for those structurally identical duplicates. Do not guess when
        # the same code has genuinely different graph edges or SimSBT.
        signatures = {
            (r["nodes_text"], tuple(sorted(Counter((e["src"], e["dst"], e["label"]) for e in r["edges"]).items())), tuple(r["simsbt"]))
            for r in rows
        }
        if len(signatures) != 1:
            conflicts += 1
            conflict_hashes.append(code_hash)
            continue
        chosen = sorted(rows, key=lambda r: (r["split"], r["position"]))[0]
        card = cache_root / code_hash
        feature_path = card / "features.json.gz"
        if feature_path.is_file():
            old = read_graph_feature(feature_path)
            if old.get("code_sha256") != code_hash:
                raise ValueError(f"Existing feature card has wrong code hash: {feature_path}")
            if old.get("schema") == "joern_whole_graph_v3":
                existing_v3 += 1
                continue
            if old.get("schema") == "joern_legacy_text_v1":
                existing_legacy += 1
                continue
            raise ValueError(f"Unknown existing graph card schema: {old.get('schema')!r}")

        # The old CSV serializer omitted node IDs. SimSBT preserves the AST
        # type prefix used by the Paper method; the full edge endpoint strings
        # remain available for the Code method. Mark the missing ID mapping in
        # every card and prompt rendering rather than fabricating it.
        nodes = [{"id": f"legacy-ast-{i}", "type": kind, "code": ""} for i, kind in enumerate(chosen["simsbt"])]
        if not nodes:
            nodes = [{"id": "legacy-node-text", "type": "LEGACY_SERIALIZED_NODE_TEXT", "code": chosen["nodes_text"][:8192]}]
        edges = chosen["edges"]
        feature = {
            "schema": "joern_legacy_text_v1",
            "code_sha256": code_hash,
            "nodes": nodes,
            "edges": edges,
            "simsbt": chosen["simsbt"],
            "ast_edge_tokens": chosen["edges_text"].split(),
            "edge_types": dict(Counter(edge["label"] for edge in edges)),
            "simsbt_method": "legacy_paper_joern_simsbt_open_node_preorder",
            "graph_status": "legacy_joern_text_mapped",
            "exported_node_count": len(nodes),
            "exported_edge_count": len(edges),
            "legacy_node_ids_available": False,
            "legacy_provenance": {
                **source,
                "legacy_split": chosen["split"],
                "legacy_split_position": chosen["position"],
                "source_code_sha256": code_hash,
                "duplicate_policy": "identical node text, edge set, and SimSBT; first train/test row chosen deterministically",
            },
        }
        feature["feature_sha256"] = fingerprint(feature)
        write_graph_feature(feature_path, feature)
        imported += 1
        if imported % 250 == 0:
            print(f"Imported legacy Devign graph cards: {imported}", flush=True)

    report = {
        "schema": "legacy_joern_import_v1",
        "status": "complete",
        "dataset": "devign",
        "cache_root": str(cache_root),
        "legacy_source": source,
        "old_split_rows": {k: len(v) for k, v in split_rows.items()},
        "unique_nonempty_code_hashes": len(grouped),
        "imported_cards": imported,
        "existing_v3_cards_preserved": existing_v3,
        "existing_legacy_cards_reused": existing_legacy,
        "duplicate_source_hashes": duplicate_hashes,
        "ambiguous_graph_hashes_skipped_for_reparse": conflict_hashes,
        "ambiguous_graph_hash_count": conflicts,
        "feature_schema_note": "Legacy serialized Joern node/edge text and SimSBT; no native CPG binary or node ID mapping was present in the source cache.",
    }
    write_json(manifest_path, report)
    return report


def split_coverage(report: dict, root: Path) -> dict:
    """Measure code-hash coverage against the pinned canonical Devign splits."""
    import pyarrow.parquet as pq
    data_dir = root / "Graduation-Project" / "Grace-with-filters-v2" / "[CONTRACT]" / "datasets"
    manifest = json.loads((data_dir / "dataset_manifest.json").read_text(encoding="utf-8"))
    cache_root = Path(report["cache_root"])
    covered_hashes = {p.name for p in cache_root.iterdir() if p.is_dir() and (p / "features.json.gz").is_file()}
    coverage = {}
    for entry in manifest["files"]:
        if entry["dataset"] != "devign":
            continue
        parquet_path = data_dir / entry["path"]
        if file_hash(parquet_path) != entry["sha256"]:
            raise ValueError(f"Pinned canonical parquet hash mismatch: {parquet_path}")
        hashes = []
        for batch in pq.ParquetFile(parquet_path).iter_batches(batch_size=512, columns=["func"], use_threads=False):
            hashes.extend(sha256_text(str(row["func"])) for row in batch.to_pylist())
        hit = sum(code_hash in covered_hashes for code_hash in hashes)
        coverage[entry["split"]] = {"rows": len(hashes), "mapped_code_rows": hit, "coverage": hit / len(hashes) if hashes else 0.0}
    report["canonical_contract_dataset_manifest_sha256"] = file_hash(data_dir / "dataset_manifest.json")
    report["canonical_split_coverage"] = coverage
    report["cache_key"] = "exact UTF-8 SHA-256 of canonical function source; order independent"
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--legacy-repo", type=Path, default=None)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    legacy_repo = args.legacy_repo or Path(os.environ.get("GRACE_LEGACY_PAPER_ROOT", r"D:\JUNIOR\LabThayTho\Grace-Paper-Based"))
    cache_root = args.root / "Graduation-Project" / "Ablation_V2" / "Reproduced-Code-Based" / "shared_cache" / "joern"
    manifest_path = args.root / "Graduation-Project" / "Ablation_V2" / "Reproduced-Code-Based" / "shared_cache" / "legacy_devign_import_manifest.json"
    report = import_cache(legacy_repo, cache_root, manifest_path)
    report = split_coverage(report, args.root)
    write_json(manifest_path, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
