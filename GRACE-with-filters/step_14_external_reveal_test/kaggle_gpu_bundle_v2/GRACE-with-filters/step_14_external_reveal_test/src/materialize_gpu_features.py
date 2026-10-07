"""Step 14.01: materialize BGE, SimSBT and static features for external Reveal.

This is the GPU-oriented part of the external cascade.  It reconstructs the
Devign train retrieval pool using the Step 02 hash-audited BGE cache and
encodes only cache misses, then encodes the external Reveal queries with the
same BAAI/bge-code-v1 encoder.  Historical retrieval and graph artifacts are
never reused.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np


MODEL_NAME = "BAAI/bge-code-v1"
MODEL_DIMENSION = 1536


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external-inputs", type=Path, required=True)
    parser.add_argument("--devign-feature-index", type=Path, required=True)
    parser.add_argument("--devign-functions", type=Path, required=True)
    parser.add_argument("--devign-bge-cache", type=Path, required=True)
    parser.add_argument("--devign-units", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--preflight", action="store_true", help="Validate inputs only; do not load the encoder or write artifacts.")
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def atomic_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def load_helper(filename: str, module_name: str) -> Any:
    root = Path(__file__).resolve().parents[2]
    path = root / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot import helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def encode(codes: list[str], batch_size: int) -> np.ndarray:
    try:
        from FlagEmbedding import FlagModel
    except ImportError as error:
        raise RuntimeError("Install FlagEmbedding before running the GPU notebook.") from error
    try:
        import torch
        use_fp16 = torch.cuda.is_available()
    except ImportError:
        use_fp16 = False
    model = FlagModel(MODEL_NAME, query_instruction_for_retrieval="", use_fp16=use_fp16)
    batches: list[np.ndarray] = []
    for start in range(0, len(codes), batch_size):
        batch = [code[:4000] for code in codes[start : start + batch_size]]
        encoded = np.asarray(model.encode(batch), dtype=np.float32)
        if encoded.ndim != 2 or encoded.shape[1] != MODEL_DIMENSION:
            raise ValueError(f"Unexpected BGE shape: {encoded.shape}")
        batches.append(encoded)
        print(f"BGE encoded {min(start + len(batch), len(codes))}/{len(codes)}", flush=True)
    return np.vstack(batches) if batches else np.empty((0, MODEL_DIMENSION), dtype=np.float32)


def make_simsbt(codes: list[tuple[str, str, str]]) -> list[dict[str, str]]:
    try:
        import tree_sitter_c as tsc
        from tree_sitter import Language, Parser
    except ImportError as error:
        raise RuntimeError("Install tree-sitter and tree-sitter-c before running the GPU notebook.") from error
    parser = Parser(Language(tsc.language()))

    def render(node: Any, depth: int = 0) -> str:
        if depth > 100:
            return ""
        return f"({node.type} {''.join(render(child, depth + 1) for child in node.children)}){node.type} "

    rows: list[dict[str, str]] = []
    for index, (record_id, code_hash, code) in enumerate(codes, 1):
        try:
            value = render(parser.parse(code.encode("utf-8")).root_node).strip()
        except Exception:
            value = ""
        rows.append({"record_id": record_id, "code_hash": code_hash, "simsbt": value})
        if index % 500 == 0 or index == len(codes):
            print(f"SimSBT generated {index}/{len(codes)}", flush=True)
    return rows


def atomic_npy(path: Path, array: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("wb") as handle:
        np.save(handle, array)
    os.replace(temporary, path)


def main() -> int:
    options = parse_args()
    if options.batch_size < 1:
        raise ValueError("--batch-size must be positive")
    paths = (options.external_inputs, options.devign_feature_index, options.devign_functions, options.devign_bge_cache, options.devign_units)
    if any(not path.is_file() for path in paths):
        raise FileNotFoundError("One or more feature inputs are missing.")
    output = options.output_dir.resolve()
    manifest_path = output / "step_14_01_gpu_feature_manifest.json"
    input_hashes = {name: sha256(path) for name, path in {
        "external_inputs": options.external_inputs,
        "devign_feature_index": options.devign_feature_index,
        "devign_functions": options.devign_functions,
        "devign_bge_cache": options.devign_bge_cache,
        "devign_units": options.devign_units,
    }.items()}
    config = {"model": MODEL_NAME, "dimension": MODEL_DIMENSION, "batch_size": options.batch_size, "simsbt": "tree_sitter_c_type_nodes_v1"}
    if output.exists():
        if not options.resume or not manifest_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose another directory or use --resume.")
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != input_hashes or old.get("config") != config:
            raise ValueError("Resume refused: input hashes or config changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old["rows"]}, indent=2))
        return 0

    static_module = load_helper("step_02_feature_store/src/build_feature_index.py", "step02_features")
    external = read_jsonl(options.external_inputs)
    feature_index = read_jsonl(options.devign_feature_index)
    functions = json.loads(options.devign_functions.read_text(encoding="utf-8"))
    units = [row for row in read_jsonl(options.devign_units) if row.get("split") == "train"]
    if not external or not feature_index or not units:
        raise ValueError("External rows, Devign feature index and Devign train units must be non-empty.")
    # ``function.json`` is the raw historical source and can contain records
    # excluded by the current leakage-aware manifest.  The feature index is
    # deliberately smaller, so require only that every retained row points to
    # a valid raw source record.
    invalid_original_indices = [
        row.get("record_id", "<unknown>")
        for row in feature_index
        if not isinstance(row.get("original_index"), int) or not 0 <= row["original_index"] < len(functions)
    ]
    if invalid_original_indices:
        raise ValueError(f"Devign feature index has invalid original_index values: {invalid_original_indices[:5]}")
    if any(not isinstance(row.get("vector_index"), int) for row in units):
        raise ValueError("Devign units lack vector_index.")

    with np.load(options.devign_bge_cache, mmap_mode="r") as cache:
        train_cache = np.asarray(cache["train_vecs"], dtype=np.float32)
        test_cache = np.asarray(cache["test_vecs"], dtype=np.float32)
    devign_vectors = np.empty((len(feature_index), MODEL_DIMENSION), dtype=np.float32)
    missing_codes: list[str] = []
    missing_positions: list[int] = []
    for position, row in enumerate(feature_index):
        source, source_row = row.get("bge_cache_source"), row.get("bge_cache_row")
        if source == "v2_train":
            devign_vectors[position] = train_cache[int(source_row)]
        elif source == "v2_test":
            devign_vectors[position] = test_cache[int(source_row)]
        elif source is None:
            missing_positions.append(position)
            missing_codes.append(str(functions[int(row["original_index"])]["func"]))
        else:
            raise ValueError(f"Unexpected BGE source: {source!r}")
    if options.preflight:
        print(json.dumps({
            "preflight_passed": True,
            "rows": {"devign_feature_index": len(feature_index), "devign_raw_functions": len(functions), "devign_train_pool": len(units), "external": len(external)},
            "bge": {"reused_historical": len(feature_index) - len(missing_positions), "requires_encoding": len(missing_positions) + len(external)},
            "labels_used_for_feature_generation": False,
        }, indent=2))
        return 0
    generated = encode(missing_codes, options.batch_size)
    for position, vector in zip(missing_positions, generated):
        devign_vectors[position] = vector

    external_codes = [str(row["code"]) for row in external]
    external_vectors = encode(external_codes, options.batch_size)
    combined_vectors = np.vstack((devign_vectors, external_vectors))
    external_offset = len(devign_vectors)
    external_index = [
        {"record_id": row["record_id"], "code_hash": row["code_hash"], "combined_vector_index": external_offset + index}
        for index, row in enumerate(external)
    ]
    external_static = [
        {"record_id": row["record_id"], "code_hash": row["code_hash"], "static_features": static_module.static_features(str(row["code"]))}
        for row in external
    ]
    sim_input = [(row["record_id"], row["code_hash"], str(row["code"])) for row in units]
    sim_input.extend((row["record_id"], row["code_hash"], str(row["code"])) for row in external)
    sim_rows = make_simsbt(sim_input)

    output.mkdir(parents=True, exist_ok=False)
    atomic_npy(output / "step_14_01_gpu_devign_bge_vectors.npy", devign_vectors)
    atomic_npy(output / "step_14_01_gpu_external_bge_vectors.npy", external_vectors)
    atomic_npy(output / "step_14_01_gpu_combined_retrieval_bge_vectors.npy", combined_vectors)
    atomic_jsonl(output / "step_14_01_gpu_combined_simsbt.jsonl", sim_rows)
    atomic_jsonl(output / "step_14_01_gpu_external_static_features.jsonl", external_static)
    atomic_jsonl(output / "step_14_01_gpu_external_vector_index.jsonl", external_index)
    manifest = {
        "artifact_version": "step_14_01_gpu_features_v1",
        "input_sha256": input_hashes,
        "config": config,
        "rows": {"devign_all": len(feature_index), "devign_train_pool": len(units), "external": len(external)},
        "bge": {"reused_historical_by_hash": len(feature_index) - len(missing_positions), "generated_devign": len(missing_positions), "generated_external": len(external)},
        "labels_used_for_feature_generation": False,
        "historical_retrieval_reused": False,
    }
    atomic_json(manifest_path, manifest)
    print(json.dumps({"resumed": False, "output_dir": str(output), **manifest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
