"""Materialize leakage-safe BGE and SimSBT artifacts for the pre-filter."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import pickle
import re
import sys
from pathlib import Path
from typing import Any, Iterable

import numpy as np


MODEL_NAME = "BAAI/bge-code-v1"
MODEL_DIMENSION = 1536
NORMALIZER_VERSION = "c_cpp_comment_preserving_v1"
SIMSBT_VERSION = "tree_sitter_c_type_nodes_v1"


def normalize_code(code: str) -> str:
    """Use exactly the Step 01 comment-preserving C/C++ normalizer."""
    output: list[str] = []
    index = 0
    state = "normal"
    while index < len(code):
        char = code[index]
        next_char = code[index + 1] if index + 1 < len(code) else ""
        if state == "normal":
            if char == "/" and next_char == "/":
                state, index = "line_comment", index + 2
                continue
            if char == "/" and next_char == "*":
                state, index = "block_comment", index + 2
                continue
            output.append(char)
            if char == '"':
                state = "string"
            elif char == "'":
                state = "character"
        elif state == "line_comment":
            if char in "\r\n":
                output.append(" ")
                state = "normal"
        elif state == "block_comment":
            if char == "*" and next_char == "/":
                output.append(" ")
                index += 1
                state = "normal"
        else:
            output.append(char)
            if char == "\\" and index + 1 < len(code):
                index += 1
                output.append(code[index])
            elif (state == "string" and char == '"') or (state == "character" and char == "'"):
                state = "normal"
        index += 1
    return re.sub(r"\s+", " ", "".join(output)).strip()


def code_hash(code: str) -> str:
    return hashlib.sha256(normalize_code(code).encode("utf-8")).hexdigest()


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_jsonl_atomic(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(temporary, path)


def write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_args() -> argparse.Namespace:
    step_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=step_root / "input" / "devign")
    parser.add_argument("--output-dir", type=Path, default=step_root / "output")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Audit inputs and write only the plan.")
    mode.add_argument("--execute", action="store_true", help="Build BGE and SimSBT artifacts.")
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--verify-hashes", action="store_true", help="Re-hash all raw and historical code; useful for an independent audit.")
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def dependency_status() -> dict[str, bool]:
    return {
        "FlagEmbedding": importlib.util.find_spec("FlagEmbedding") is not None,
        "tree_sitter": importlib.util.find_spec("tree_sitter") is not None,
        "tree_sitter_c": importlib.util.find_spec("tree_sitter_c") is not None,
    }


def validate_inputs(input_dir: Path) -> dict[str, Path]:
    paths = {
        "raw": input_dir / "function.json",
        "manifest": input_dir / "manifest.jsonl",
        "feature_index": input_dir / "feature_index.jsonl",
        "old_split": input_dir / "v2_step2_data.pkl",
        "old_bge": input_dir / "v2_step5_bge.npz",
    }
    missing = [name for name, path in paths.items() if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Missing Step 03 input files: {missing}")
    return paths


def load_and_validate(paths: dict[str, Path], verify_hashes: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any], Any]:
    raw_records = json.loads(paths["raw"].read_text(encoding="utf-8"))
    manifest = load_jsonl(paths["manifest"])
    index = load_jsonl(paths["feature_index"])
    if len(manifest) != len(index):
        raise ValueError("Manifest and feature index have different row counts.")
    for manifest_row, index_row in zip(manifest, index):
        for field in ("record_id", "original_index", "code_hash", "split", "target"):
            if manifest_row[field] != index_row[field]:
                raise ValueError(f"Feature index mismatch for {manifest_row['record_id']}, field={field}")
        if not 0 <= manifest_row["original_index"] < len(raw_records):
            raise IndexError(f"Invalid original_index for {manifest_row['record_id']}")
        if verify_hashes and code_hash(raw_records[manifest_row["original_index"]]["func"]) != manifest_row["code_hash"]:
            raise ValueError(f"Raw source hash mismatch for {manifest_row['record_id']}")

    old_split = pickle.load(paths["old_split"].open("rb"))
    required = {"train_code_list", "test_code_list"}
    if not required.issubset(old_split):
        raise ValueError(f"Old split lacks keys: {sorted(required.difference(old_split))}")
    with np.load(paths["old_bge"], mmap_mode="r") as bge_archive:
        # NPZ members are compressed; materialize each one once rather than
        # triggering decompression again for every manifest row.
        old_bge = {
            "train_vecs": np.asarray(bge_archive["train_vecs"], dtype=np.float32),
            "test_vecs": np.asarray(bge_archive["test_vecs"], dtype=np.float32),
        }
    if len(old_bge["train_vecs"]) != len(old_split["train_code_list"]):
        raise ValueError("Historical train BGE matrix does not align with its code list.")
    if len(old_bge["test_vecs"]) != len(old_split["test_code_list"]):
        raise ValueError("Historical test BGE matrix does not align with its code list.")
    if old_bge["train_vecs"].shape[1] != MODEL_DIMENSION:
        raise ValueError(f"Expected {MODEL_DIMENSION}-d BGE vectors, found {old_bge['train_vecs'].shape[1]}.")
    return raw_records, manifest, index, old_split, old_bge


def cache_reference_is_valid(row: dict[str, Any], old_hashes: dict[str, list[str]] | None, old_bge: Any) -> bool:
    source, cache_row = row["bge_cache_source"], row["bge_cache_row"]
    if source is None:
        return False
    if not isinstance(cache_row, int) or cache_row < 0:
        return False
    if source == "v2_train":
        if cache_row >= len(old_bge["train_vecs"]):
            return False
        return old_hashes is None or (cache_row < len(old_hashes["v2_train"]) and old_hashes["v2_train"][cache_row] == row["code_hash"])
    if source == "v2_test":
        if cache_row >= len(old_bge["test_vecs"]):
            return False
        return old_hashes is None or (cache_row < len(old_hashes["v2_test"]) and old_hashes["v2_test"][cache_row] == row["code_hash"])
    raise ValueError(f"Unknown BGE cache source: {source}")


def vector_from_cache(row: dict[str, Any], old_bge: Any) -> np.ndarray:
    if row["bge_cache_source"] == "v2_train":
        return np.asarray(old_bge["train_vecs"][row["bge_cache_row"]], dtype=np.float32)
    return np.asarray(old_bge["test_vecs"][row["bge_cache_row"]], dtype=np.float32)


def build_simsbt_parser() -> Any:
    try:
        import tree_sitter_c as tsc
        from tree_sitter import Language, Parser
    except ImportError as error:
        raise RuntimeError("Missing tree-sitter dependencies. Install Step 03 requirements first.") from error
    language = Language(tsc.language())
    return Parser(language)


def sim_sbt(code: str, parser: Any) -> str:
    try:
        tree = parser.parse(code.encode("utf-8"))
    except Exception:
        return ""

    def visit(node: Any, depth: int = 0) -> str:
        if depth > 100:
            return ""
        children = "".join(visit(child, depth + 1) for child in node.children)
        return f"({node.type} {children}){node.type} "

    return visit(tree.root_node).strip()


def encode_missing_bge(codes: list[str], batch_size: int) -> np.ndarray:
    try:
        from FlagEmbedding import FlagModel
    except ImportError as error:
        raise RuntimeError("Missing FlagEmbedding. Install Step 03 requirements first.") from error
    if not codes:
        return np.empty((0, MODEL_DIMENSION), dtype=np.float32)
    try:
        import torch
        use_fp16 = torch.cuda.is_available()
    except ImportError:
        use_fp16 = False
    model = FlagModel(MODEL_NAME, query_instruction_for_retrieval="", use_fp16=use_fp16)
    encoded: list[np.ndarray] = []
    for start in range(0, len(codes), batch_size):
        batch = [code[:4000] for code in codes[start : start + batch_size]]
        vectors = np.asarray(model.encode(batch), dtype=np.float32)
        if vectors.ndim != 2 or vectors.shape[1] != MODEL_DIMENSION:
            raise ValueError(f"Unexpected encoder shape: {vectors.shape}")
        encoded.append(vectors)
        print(f"BGE encoded {min(start + len(batch), len(codes))}/{len(codes)} missing records", flush=True)
    return np.vstack(encoded)


def materialize_bge(index: list[dict[str, Any]], raw: list[dict[str, Any]], old_bge: Any, output_path: Path, batch_size: int) -> dict[str, int]:
    missing_positions = [position for position, row in enumerate(index) if row["bge_cache_source"] is None]
    missing_codes = [raw[index[position]["original_index"]]["func"] for position in missing_positions]
    generated = encode_missing_bge(missing_codes, batch_size)
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    matrix = np.lib.format.open_memmap(temporary, mode="w+", dtype=np.float32, shape=(len(index), MODEL_DIMENSION))
    generated_offset = 0
    reused = 0
    for position, row in enumerate(index):
        if row["bge_cache_source"] is None:
            matrix[position] = generated[generated_offset]
            generated_offset += 1
        else:
            matrix[position] = vector_from_cache(row, old_bge)
            reused += 1
    matrix.flush()
    del matrix
    os.replace(temporary, output_path)
    return {"reused": reused, "generated": len(missing_positions)}


def materialize_simsbt(index: list[dict[str, Any]], raw: list[dict[str, Any]], output_path: Path) -> dict[str, int]:
    parser = build_simsbt_parser()
    rows: list[dict[str, Any]] = []
    nonempty = 0
    for position, row in enumerate(index, start=1):
        sequence = sim_sbt(raw[row["original_index"]]["func"], parser)
        nonempty += bool(sequence)
        rows.append({"record_id": row["record_id"], "code_hash": row["code_hash"], "simsbt": sequence})
        if position % 500 == 0 or position == len(index):
            print(f"SimSBT generated {position}/{len(index)} records", flush=True)
    write_jsonl_atomic(output_path, rows)
    return {"generated": len(rows), "nonempty": nonempty}


def main() -> int:
    args = parse_args()
    if args.batch_size <= 0:
        raise ValueError("--batch-size must be positive")
    input_dir, output_dir = args.input_dir.resolve(), args.output_dir.resolve()
    artifact_dir, report_dir = output_dir / "artifacts", output_dir / "reports"
    paths = validate_inputs(input_dir)
    raw, manifest, index, old_split, old_bge = load_and_validate(paths, args.verify_hashes)

    old_hashes = {
        "v2_train": [code_hash(code) for code in old_split["train_code_list"]],
        "v2_test": [code_hash(code) for code in old_split["test_code_list"]],
    } if args.verify_hashes else None
    invalid_references = [row["record_id"] for row in index if not cache_reference_is_valid(row, old_hashes, old_bge) and row["bge_cache_source"] is not None]
    if invalid_references:
        raise ValueError(f"Invalid BGE cache references (first 5): {invalid_references[:5]}")
    reused_bge = sum(row["bge_cache_source"] is not None for row in index)
    plan = {
        "dataset": "devign",
        "manifest_records": len(manifest),
        "bge": {"model": MODEL_NAME, "dimension": MODEL_DIMENSION, "reusable": reused_bge, "to_encode": len(index) - reused_bge},
        "simsbt": {"version": SIMSBT_VERSION, "reusable": 0, "to_generate": len(index)},
        "cpg": {"action": "deferred_until_post_routing", "reason": "Joern work is needed only for records sent to GRACE."},
        "dependencies": dependency_status(),
        "hash_reverification": args.verify_hashes,
        "normalizer_version": NORMALIZER_VERSION,
        "inputs_sha256": {name: sha256_file(path) for name, path in paths.items() if name in {"manifest", "feature_index"}},
    }
    report_dir.mkdir(parents=True, exist_ok=True)
    write_json_atomic(report_dir / "materialization_plan.json", plan)
    print(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True))
    if args.dry_run:
        return 0

    required_outputs = [artifact_dir / "manifest_order.jsonl", artifact_dir / "bge_vectors.npy", artifact_dir / "simsbt.jsonl", report_dir / "materialization_summary.json"]
    if any(path.exists() for path in required_outputs) and not args.overwrite:
        raise FileExistsError("Step 03 output exists. Pass --overwrite to regenerate it.")
    status = dependency_status()
    missing_dependencies = [name for name, present in status.items() if not present]
    if missing_dependencies:
        raise RuntimeError(f"Cannot execute; missing dependencies: {', '.join(missing_dependencies)}")

    artifact_dir.mkdir(parents=True, exist_ok=True)
    bge_stats = materialize_bge(index, raw, old_bge, artifact_dir / "bge_vectors.npy", args.batch_size)
    sbt_stats = materialize_simsbt(index, raw, artifact_dir / "simsbt.jsonl")
    write_jsonl_atomic(
        artifact_dir / "manifest_order.jsonl",
        ({key: row[key] for key in ("record_id", "code_hash", "split", "target")} for row in manifest),
    )
    summary = {
        **plan,
        "execution": {"bge": bge_stats, "simsbt": sbt_stats, "labels_used_for_feature_generation": False},
    }
    write_json_atomic(report_dir / "materialization_summary.json", summary)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Step 03 failed: {error}", file=sys.stderr)
        raise
